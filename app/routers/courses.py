from __future__ import annotations

import json
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Course, Document, User
from app.schemas import CourseOut, LessonSummaryOut, ModuleGroupOut

router = APIRouter(tags=["courses"])


@router.get("/documents/{doc_id}/course", response_model=CourseOut)
def get_document_course(
    doc_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    doc = db.query(Document).filter(Document.id == doc_id, Document.user_id == current_user.id).first()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài liệu.")

    course = (
        db.query(Course)
        .filter(Course.document_id == doc.id, Course.user_id == current_user.id)
        .first()
    )
    if course is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lộ trình học của tài liệu này chưa sẵn sàng.",
        )

    grouped: dict[int, tuple[str, list[LessonSummaryOut]]] = {}
    completed_count = 0
    total_count = len(course.lessons)

    for les in course.lessons:
        if les.is_completed:
            completed_count += 1
        try:
            seg_codes = json.loads(les.segment_codes_json or "[]")
        except json.JSONDecodeError:
            seg_codes = []

        summary = LessonSummaryOut(
            id=les.id,
            module_index=les.module_index,
            module_title=les.module_title,
            lesson_index=les.lesson_index,
            title=les.title,
            brief_goal=les.brief_goal,
            segment_codes=seg_codes,
            teaching_style=les.teaching_style,
            status=les.status,
            is_completed=les.is_completed,
            completed_at=les.completed_at,
        )
        if les.module_index not in grouped:
            grouped[les.module_index] = (les.module_title, [])
        grouped[les.module_index][1].append(summary)

    modules = [
        ModuleGroupOut(
            module_index=m_idx,
            module_title=m_title,
            lessons=lessons,
        )
        for m_idx, (m_title, lessons) in sorted(grouped.items(), key=lambda x: x[0])
    ]

    progress_percent = int(round((completed_count / total_count) * 100)) if total_count > 0 else 0

    return CourseOut(
        id=course.id,
        document_id=course.document_id,
        title=course.title,
        overview=course.overview,
        target_audience=course.target_audience,
        estimated_minutes=course.estimated_minutes,
        language=course.language,
        total_lessons=total_count,
        completed_lessons=completed_count,
        progress_percent=progress_percent,
        modules=modules,
    )
