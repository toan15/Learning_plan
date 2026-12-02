from __future__ import annotations

import json
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session, sessionmaker

from app.auth import get_current_user
from app.config import get_gemini_api_key, get_runtime_settings, get_settings
from app.database import SessionLocal, get_db
from app.models import Course, Document, DocumentSegment, Lesson, User
from app.schemas import DocumentSummary, SegmentOut
from app.services.curriculum import generate_curriculum
from app.services.gemini_client import GeminiAPIError, GeminiClient
from app.services.parser import SUPPORTED_EXTENSIONS, parse_document
from app.services.storage import LocalFileStorage, StorageService, get_storage_service

router = APIRouter(prefix="/documents", tags=["documents"])


def _build_document_summary(doc: Document) -> DocumentSummary:
    course = doc.course
    total_lessons = len(course.lessons) if course else 0
    completed_lessons = sum(1 for l in course.lessons if l.is_completed) if course else 0
    progress_percent = int(round((completed_lessons / total_lessons) * 100)) if total_lessons > 0 else 0

    return DocumentSummary(
        id=doc.id,
        filename=doc.filename,
        file_type=doc.file_type,
        file_size_bytes=doc.file_size_bytes,
        status=doc.status,
        status_message=doc.status_message or "",
        total_pages_or_slides=doc.total_pages_or_slides,
        total_segments=doc.total_segments,
        ocr_pages_count=doc.ocr_pages_count,
        course_title=course.title if course else None,
        total_lessons=total_lessons,
        completed_lessons=completed_lessons,
        progress_percent=progress_percent,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _get_owned_document(db: Session, doc_id: str, user_id: str) -> Document:
    doc = db.query(Document).filter(Document.id == doc_id, Document.user_id == user_id).first()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài liệu.")
    return doc


def process_document_task(
    doc_id: str,
    user_id: str,
    session_factory: sessionmaker = SessionLocal,
    storage: StorageService | None = None,
) -> None:
    storage_svc = storage or LocalFileStorage()
    settings = get_settings()

    with session_factory() as db:
        doc = db.query(Document).filter(Document.id == doc_id, Document.user_id == user_id).first()
        if doc is None:
            return

        try:
            api_key = get_gemini_api_key(db)
            runtime = get_runtime_settings(db)
            gemini_client = GeminiClient(api_key=api_key, model=runtime["gemini_model"])

            doc.status = "processing"
            doc.status_message = "Đang đọc và tách cấu trúc tài liệu..."
            db.commit()

            local_path = storage_svc.get_local_path(doc.storage_path)
            parse_result = parse_document(
                file_path=local_path,
                ocr_provider=gemini_client,
                max_ocr_pages=settings.MAX_OCR_PAGES,
            )

            # Clear any existing segments before saving (idempotency)
            db.query(DocumentSegment).filter(DocumentSegment.document_id == doc.id).delete()
            db.flush()

            segment_rows: list[DocumentSegment] = []
            for seg in parse_result.segments:
                row = DocumentSegment(
                    document_id=doc.id,
                    segment_code=seg.segment_code,
                    order_index=seg.order_index,
                    location_label=seg.location_label,
                    heading=seg.heading,
                    content=seg.content,
                    is_ocr=seg.is_ocr,
                )
                db.add(row)
                segment_rows.append(row)

            doc.total_pages_or_slides = parse_result.total_pages_or_slides
            doc.total_segments = len(segment_rows)
            doc.ocr_pages_count = parse_result.ocr_pages_count
            doc.status_message = (
                f"Đã trích xuất {len(segment_rows)} đoạn nguồn"
                + (f" (OCR {parse_result.ocr_pages_count} trang)" if parse_result.ocr_pages_count else "")
                + ". Đang phân tích lộ trình bài học..."
            )
            db.commit()

            curriculum = generate_curriculum(
                segments=segment_rows,
                filename=doc.filename,
                gemini_client=gemini_client,
                language=runtime["default_language"],
            )

            # Remove stale course if reprocessing
            existing_course = db.query(Course).filter(Course.document_id == doc.id).first()
            if existing_course is not None:
                db.delete(existing_course)
                db.flush()

            course = Course(
                id=uuid.uuid4().hex,
                user_id=user_id,
                document_id=doc.id,
                title=curriculum.course_title,
                overview=curriculum.overview,
                target_audience=curriculum.target_audience,
                estimated_minutes=curriculum.estimated_minutes,
                language=runtime["default_language"],
            )
            db.add(course)
            db.flush()

            default_style = runtime["default_teaching_style"]
            for m_idx, mod in enumerate(curriculum.modules, start=1):
                for l_idx, les in enumerate(mod.lessons, start=1):
                    lesson = Lesson(
                        id=uuid.uuid4().hex,
                        user_id=user_id,
                        course_id=course.id,
                        module_index=m_idx,
                        module_title=mod.module_title,
                        lesson_index=l_idx,
                        title=les.lesson_title,
                        brief_goal=les.brief_goal,
                        segment_codes_json=json.dumps(les.segment_codes, ensure_ascii=False),
                        teaching_style=default_style,
                        status="pending",
                    )
                    db.add(lesson)

            doc.status = "ready"
            doc.status_message = "Sẵn sàng học tập"
            db.commit()

        except (GeminiAPIError, ValueError) as exc:
            db.rollback()
            doc = db.query(Document).filter(Document.id == doc_id, Document.user_id == user_id).first()
            if doc is not None:
                doc.status = "error"
                doc.status_message = str(exc)
                db.commit()
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            doc = db.query(Document).filter(Document.id == doc_id, Document.user_id == user_id).first()
            if doc is not None:
                doc.status = "error"
                doc.status_message = f"Lỗi xử lý tài liệu: {exc}"
                db.commit()


@router.post("", response_model=DocumentSummary, status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    storage: StorageService = Depends(get_storage_service),
):
    if not file.filename:
        raise HTTPException(status_code=400, detail="Tên file không hợp lệ.")

    ext = Path(file.filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        allowed = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise HTTPException(
            status_code=400,
            detail=f"Định dạng '{ext}' chưa hỗ trợ. Các định dạng hợp lệ: {allowed}",
        )

    if not get_gemini_api_key(db):
        raise HTTPException(
            status_code=400,
            detail="Chưa có GEMINI_API_KEY. Hãy mở Cài đặt để nhập API key trước khi tải tài liệu.",
        )

    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="File tải lên đang rỗng.")

    max_bytes = get_settings().MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"Kích thước file vượt quá giới hạn {get_settings().MAX_UPLOAD_SIZE_MB}MB.",
        )

    doc_id = uuid.uuid4().hex
    storage_path = storage.save(current_user.id, doc_id, file.filename, data)

    doc = Document(
        id=doc_id,
        user_id=current_user.id,
        filename=Path(file.filename).name,
        file_type=ext.lstrip("."),
        storage_path=storage_path,
        file_size_bytes=len(data),
        status="processing",
        status_message="Đã nhận tài liệu, đang xếp hàng phân tích...",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    session_factory = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=db.get_bind(),
        expire_on_commit=False,
    )
    background_tasks.add_task(
        process_document_task,
        doc.id,
        current_user.id,
        session_factory,
        storage,
    )
    return _build_document_summary(doc)


@router.get("", response_model=list[DocumentSummary])
def list_documents(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    docs = (
        db.query(Document)
        .filter(Document.user_id == current_user.id)
        .order_by(Document.created_at.desc())
        .all()
    )
    return [_build_document_summary(d) for d in docs]


@router.get("/{doc_id}", response_model=DocumentSummary)
def get_document(
    doc_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    doc = _get_owned_document(db, doc_id, current_user.id)
    return _build_document_summary(doc)


@router.get("/{doc_id}/segments", response_model=list[SegmentOut])
def get_document_segments(
    doc_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    doc = _get_owned_document(db, doc_id, current_user.id)
    return [
        SegmentOut(
            id=seg.id,
            segment_code=seg.segment_code,
            order_index=seg.order_index,
            location_label=seg.location_label,
            heading=seg.heading,
            content=seg.content,
            is_ocr=seg.is_ocr,
        )
        for seg in doc.segments
    ]


@router.delete("/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    doc_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    storage: StorageService = Depends(get_storage_service),
):
    doc = _get_owned_document(db, doc_id, current_user.id)
    storage_path = doc.storage_path
    db.delete(doc)
    db.commit()
    storage.delete(storage_path)
    return None
