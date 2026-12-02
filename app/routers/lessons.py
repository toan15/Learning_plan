from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.config import get_gemini_api_key, get_runtime_settings
from app.database import get_db
from app.models import DocumentSegment, Lesson, LessonQA, User
from app.schemas import (
    LessonDetailOut,
    LessonGenerateRequest,
    LessonProgressRequest,
    LessonQAOut,
    LessonQARequest,
    VerifiedCitation,
)
from app.services.gemini_client import GeminiAPIError, GeminiClient
from app.services.tutor import answer_lesson_question, generate_lesson_content

router = APIRouter(prefix="/lessons", tags=["lessons"])


def _get_owned_lesson(db: Session, lesson_id: str, user_id: str) -> Lesson:
    lesson = db.query(Lesson).filter(Lesson.id == lesson_id, Lesson.user_id == user_id).first()
    if lesson is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy bài học.")
    return lesson


def _parse_json_list(raw: str | None) -> list:
    if not raw:
        return []
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def _serialize_qa(qa: LessonQA) -> LessonQAOut:
    raw_cites = _parse_json_list(qa.citations_json)
    cites = [VerifiedCitation.model_validate(c) for c in raw_cites]
    return LessonQAOut(
        id=qa.id,
        role=qa.role,
        message=qa.message,
        citations=cites,
        is_out_of_scope=qa.is_out_of_scope,
        created_at=qa.created_at,
    )


def _serialize_lesson_detail(lesson: Lesson) -> LessonDetailOut:
    content = None
    if lesson.content_json:
        try:
            content = json.loads(lesson.content_json)
        except json.JSONDecodeError:
            content = None

    return LessonDetailOut(
        id=lesson.id,
        course_id=lesson.course_id,
        document_id=lesson.course.document_id,
        module_index=lesson.module_index,
        module_title=lesson.module_title,
        lesson_index=lesson.lesson_index,
        title=lesson.title,
        brief_goal=lesson.brief_goal,
        segment_codes=_parse_json_list(lesson.segment_codes_json),
        teaching_style=lesson.teaching_style,
        status=lesson.status,
        error_message=lesson.error_message or "",
        is_completed=lesson.is_completed,
        completed_at=lesson.completed_at,
        content=content,
        qa_messages=[_serialize_qa(q) for q in lesson.qa_messages],
    )


@router.get("/{lesson_id}", response_model=LessonDetailOut)
def get_lesson(
    lesson_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    lesson = _get_owned_lesson(db, lesson_id, current_user.id)
    return _serialize_lesson_detail(lesson)


@router.post("/{lesson_id}/generate", response_model=LessonDetailOut)
def generate_lesson(
    lesson_id: str,
    payload: LessonGenerateRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    lesson = _get_owned_lesson(db, lesson_id, current_user.id)
    runtime = get_runtime_settings(db)

    req = payload or LessonGenerateRequest()
    target_style = req.teaching_style or lesson.teaching_style or runtime["default_teaching_style"]
    target_lang = req.language or lesson.course.language or runtime["default_language"]

    if (
        not req.force_regenerate
        and lesson.status == "ready"
        and lesson.content_json
        and lesson.teaching_style == target_style
    ):
        return _serialize_lesson_detail(lesson)

    api_key = get_gemini_api_key(db)
    try:
        gemini_client = GeminiClient(api_key=api_key, model=runtime["gemini_model"])
    except GeminiAPIError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    all_segments = (
        db.query(DocumentSegment)
        .filter(DocumentSegment.document_id == lesson.course.document_id)
        .order_by(DocumentSegment.order_index)
        .all()
    )
    seg_codes = _parse_json_list(lesson.segment_codes_json)

    lesson.status = "generating"
    lesson.error_message = ""
    db.commit()

    try:
        content_dict = generate_lesson_content(
            lesson_title=lesson.title,
            brief_goal=lesson.brief_goal,
            lesson_segment_codes=seg_codes,
            all_segments=all_segments,
            gemini_client=gemini_client,
            teaching_style=target_style,
            language=target_lang,
        )
        lesson.teaching_style = target_style
        lesson.content_json = json.dumps(content_dict, ensure_ascii=False)
        lesson.status = "ready"
        lesson.error_message = ""
        db.commit()
        db.refresh(lesson)
        return _serialize_lesson_detail(lesson)
    except GeminiAPIError as exc:
        lesson.status = "error"
        lesson.error_message = str(exc)
        db.commit()
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        lesson.status = "error"
        lesson.error_message = str(exc)
        db.commit()
        raise HTTPException(status_code=500, detail=f"Không thể tạo bài giảng: {exc}") from exc


@router.patch("/{lesson_id}/progress", response_model=LessonDetailOut)
def update_lesson_progress(
    lesson_id: str,
    payload: LessonProgressRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    lesson = _get_owned_lesson(db, lesson_id, current_user.id)
    lesson.is_completed = payload.is_completed
    lesson.completed_at = datetime.now(timezone.utc) if payload.is_completed else None
    db.commit()
    db.refresh(lesson)
    return _serialize_lesson_detail(lesson)


@router.post("/{lesson_id}/qa", response_model=list[LessonQAOut])
def ask_lesson_qa(
    lesson_id: str,
    payload: LessonQARequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    lesson = _get_owned_lesson(db, lesson_id, current_user.id)
    question_text = payload.question.strip()
    if not question_text:
        raise HTTPException(status_code=400, detail="Câu hỏi không được để trống.")

    runtime = get_runtime_settings(db)
    api_key = get_gemini_api_key(db)
    try:
        gemini_client = GeminiClient(api_key=api_key, model=runtime["gemini_model"])
    except GeminiAPIError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    all_segments = (
        db.query(DocumentSegment)
        .filter(DocumentSegment.document_id == lesson.course.document_id)
        .order_by(DocumentSegment.order_index)
        .all()
    )
    seg_codes = _parse_json_list(lesson.segment_codes_json)
    history = list(lesson.qa_messages)

    try:
        result = answer_lesson_question(
            question=question_text,
            lesson_title=lesson.title,
            lesson_segment_codes=seg_codes,
            all_segments=all_segments,
            history=history,
            gemini_client=gemini_client,
            language=lesson.course.language or runtime["default_language"],
        )
    except GeminiAPIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    user_row = LessonQA(
        user_id=current_user.id,
        lesson_id=lesson.id,
        role="user",
        message=question_text,
        citations_json="[]",
        is_out_of_scope=False,
    )
    assistant_row = LessonQA(
        user_id=current_user.id,
        lesson_id=lesson.id,
        role="assistant",
        message=result["answer_markdown"],
        citations_json=json.dumps(result["citations"], ensure_ascii=False),
        is_out_of_scope=result["is_out_of_scope"],
    )
    db.add(user_row)
    db.add(assistant_row)
    db.commit()
    db.refresh(user_row)
    db.refresh(assistant_row)

    return [_serialize_qa(user_row), _serialize_qa(assistant_row)]
