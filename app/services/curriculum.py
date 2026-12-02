from __future__ import annotations

from typing import Sequence

from app.schemas import ChunkOutlineOutput, CurriculumOutput, LessonPlan, ModulePlan
from app.services.gemini_client import GeminiClient

SINGLE_PASS_CHAR_LIMIT = 120_000
CHUNK_CHAR_LIMIT = 45_000


class SegmentLike:
    segment_code: str
    location_label: str
    heading: str
    content: str


def _format_segment_catalog(segments: Sequence[SegmentLike]) -> str:
    lines: list[str] = []
    for seg in segments:
        heading_part = f" | {seg.heading}" if seg.heading else ""
        lines.append(f"[{seg.segment_code}] ({seg.location_label}{heading_part}):\n{seg.content}")
    return "\n\n".join(lines)


def _language_label(language: str) -> str:
    return "Tiếng Việt" if language == "vi" else "English"


def validate_and_repair_curriculum(
    curriculum: CurriculumOutput,
    ordered_codes: list[str],
) -> CurriculumOutput:
    valid_set = set(ordered_codes)
    covered: set[str] = set()
    cleaned_modules: list[ModulePlan] = []

    for mod in curriculum.modules:
        cleaned_lessons: list[LessonPlan] = []
        for lesson in mod.lessons:
            seen_local: set[str] = set()
            valid_codes: list[str] = []
            for code in lesson.segment_codes:
                normalized = code.strip().upper().lstrip("[").rstrip("]")
                if normalized in valid_set and normalized not in seen_local:
                    valid_codes.append(normalized)
                    seen_local.add(normalized)
                    covered.add(normalized)

            if valid_codes:
                cleaned_lessons.append(
                    LessonPlan(
                        lesson_title=lesson.lesson_title.strip() or "Bài học",
                        brief_goal=lesson.brief_goal.strip() or "Nắm vững nội dung trọng tâm của phần này.",
                        segment_codes=valid_codes,
                    )
                )
        if cleaned_lessons:
            cleaned_modules.append(
                ModulePlan(
                    module_title=mod.module_title.strip() or f"Chương {len(cleaned_modules) + 1}",
                    lessons=cleaned_lessons,
                )
            )

    missing_codes = [c for c in ordered_codes if c not in covered]
    if missing_codes:
        if not cleaned_modules:
            chunk_size = 8
            lessons = []
            for i in range(0, len(missing_codes), chunk_size):
                batch = missing_codes[i : i + chunk_size]
                lessons.append(
                    LessonPlan(
                        lesson_title=f"Bài {len(lessons) + 1}: Nội dung trọng tâm",
                        brief_goal="Học và hiểu đầy đủ các đoạn kiến thức trong phần này.",
                        segment_codes=batch,
                    )
                )
            cleaned_modules.append(ModulePlan(module_title="Nội dung tài liệu", lessons=lessons))
        else:
            # Append uncovered segments cleanly to a dedicated review/supplementary lesson
            # or merge small leftovers into the last lesson so 100% of the doc is reachable.
            if len(missing_codes) <= 4:
                last_lesson = cleaned_modules[-1].lessons[-1]
                existing = set(last_lesson.segment_codes)
                for code in missing_codes:
                    if code not in existing:
                        last_lesson.segment_codes.append(code)
            else:
                cleaned_modules.append(
                    ModulePlan(
                        module_title="Phần bổ sung & Chi tiết mở rộng",
                        lessons=[
                            LessonPlan(
                                lesson_title="Tổng hợp nội dung bổ sung trong tài liệu",
                                brief_goal="Bao quát các phần còn lại để không bỏ sót kiến thức gốc.",
                                segment_codes=missing_codes,
                            )
                        ],
                    )
                )

    return CurriculumOutput(
        course_title=curriculum.course_title.strip() or "Khóa học từ tài liệu",
        overview=curriculum.overview.strip() or "Lộ trình học tập bám sát nội dung tài liệu gốc.",
        target_audience=curriculum.target_audience.strip() or "Người học muốn nắm chắc tài liệu",
        estimated_minutes=max(10, int(curriculum.estimated_minutes or 30)),
        modules=cleaned_modules,
    )


def _summarize_large_document(
    segments: Sequence[SegmentLike],
    gemini_client: GeminiClient,
    language: str,
) -> str:
    chunks: list[list[SegmentLike]] = []
    current_chunk: list[SegmentLike] = []
    current_len = 0

    for seg in segments:
        seg_len = len(seg.content) + 40
        if current_chunk and current_len + seg_len > CHUNK_CHAR_LIMIT:
            chunks.append(current_chunk)
            current_chunk = []
            current_len = 0
        current_chunk.append(seg)
        current_len += seg_len
    if current_chunk:
        chunks.append(current_chunk)

    outline_parts: list[str] = []
    sys_inst = (
        f"Bạn là chuyên gia phân tích cấu trúc tài liệu giáo dục. Ngôn ngữ đầu ra: {_language_label(language)}. "
        "Hãy chia đoạn tài liệu sau thành các mục nội dung chính kèm danh sách mã [S#] chính xác."
    )
    for idx, chunk in enumerate(chunks, start=1):
        prompt = (
            f"Đây là phần {idx}/{len(chunks)} của tài liệu. Hãy tóm tắt từng mục và liệt kê chính xác "
            "các mã đoạn nguồn (ví dụ S1, S2...) thuộc mục đó:\n\n"
            + _format_segment_catalog(chunk)
        )
        out = gemini_client.generate_structured(
            system_instruction=sys_inst,
            prompt=prompt,
            response_schema=ChunkOutlineOutput,
            temperature=0.1,
        )
        for sec in out.sections:
            codes_str = ", ".join(sec.segment_codes)
            outline_parts.append(f"- {sec.section_title} [{codes_str}]: {sec.summary}")

    return "\n".join(outline_parts)


def generate_curriculum(
    segments: Sequence[SegmentLike],
    filename: str,
    gemini_client: GeminiClient,
    language: str = "vi",
) -> CurriculumOutput:
    ordered_codes = [seg.segment_code for seg in segments]
    full_catalog = _format_segment_catalog(segments)

    if len(full_catalog) <= SINGLE_PASS_CHAR_LIMIT:
        source_material = full_catalog
    else:
        source_material = (
            "Bản đồ cấu trúc toàn bộ tài liệu (đã gom theo phần):\n\n"
            + _summarize_large_document(segments, gemini_client, language)
        )

    system_instruction = (
        f"Bạn là kiến trúc sư chương trình giảng dạy xuất sắc. Ngôn ngữ đầu ra: {_language_label(language)}.\n"
        "Nhiệm vụ: Phân tích chính xác tài liệu người dùng cung cấp và thiết kế lộ trình học tập theo Chương (Module) -> Bài học (Lesson).\n"
        "QUY TẮC BẮT BUỘC:\n"
        "1. Bám sát 100% cấu trúc và kiến thức có trong tài liệu, không bịa chủ đề ngoài tài liệu.\n"
        "2. Mỗi bài học phải gán danh sách 'segment_codes' gồm đúng các mã S1, S2... có trong tài liệu (ví dụ ['S1', 'S2', 'S3']).\n"
        "3. Sắp xếp các bài học theo tiến trình tự nhiên từ nền tảng đến nâng cao.\n"
        "4. Chia bài học vừa sức (mỗi bài khoảng 2-8 đoạn nguồn), cố gắng bao phủ hết toàn bộ các mã đoạn quan trọng."
    )

    prompt = (
        f"Tên tài liệu: {filename}\n"
        f"Tổng số đoạn nguồn: {len(segments)} (từ {ordered_codes[0]} đến {ordered_codes[-1]}).\n\n"
        f"Nội dung tài liệu đánh số đoạn nguồn:\n\n{source_material}"
    )

    raw_curriculum = gemini_client.generate_structured(
        system_instruction=system_instruction,
        prompt=prompt,
        response_schema=CurriculumOutput,
        temperature=0.2,
    )
    return validate_and_repair_curriculum(raw_curriculum, ordered_codes)
