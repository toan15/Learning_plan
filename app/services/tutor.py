from __future__ import annotations

import re
from typing import Sequence

from app.schemas import LessonContentOutput, QAAnswerOutput
from app.services.gemini_client import GeminiClient
from app.services.retriever import retrieve_relevant_segments

STYLE_GUIDANCE = {
    "basic": (
        "Phong cách DỄ HIỂU (Cơ bản): Giải thích chậm rãi, trực quan, bẻ nhỏ khái niệm phức tạp "
        "thành từng bước đơn giản cho người mới bắt đầu, nhưng vẫn giữ nguyên tính chính xác của tài liệu."
    ),
    "academic": (
        "Phong cách CHUẨN HỌC THUẬT: Trình bày chặt chẽ, mạch lạc, giữ đúng thuật ngữ chuyên môn, "
        "định nghĩa, công thức và lập luận logic của tài liệu."
    ),
    "exam_prep": (
        "Phong cách ÔN THI NHANH: Cô đọng trọng tâm, nhấn mạnh các công thức/quy tắc dễ nhầm lẫn, "
        "bẫy thường gặp và điểm cốt lõi cần nhớ để làm bài kiểm tra."
    ),
}


def normalize_segment_code(code: str) -> str:
    return re.sub(r"[\[\]\s]", "", code).upper()


def verify_citations(citations: Sequence[str], segment_map: dict[str, object]) -> list[dict]:
    seen: set[str] = set()
    verified: list[dict] = []
    for raw_code in citations:
        code = normalize_segment_code(raw_code)
        if code in seen or code not in segment_map:
            continue
        seen.add(code)
        seg = segment_map[code]
        excerpt = seg.content[:240].strip()
        if len(seg.content) > 240:
            excerpt += "..."
        verified.append(
            {
                "segment_code": code,
                "location_label": seg.location_label,
                "heading": seg.heading or "",
                "excerpt": excerpt,
                "is_ocr": bool(seg.is_ocr),
            }
        )
    return verified


def scrub_inline_citations(markdown_text: str, valid_codes: set[str]) -> str:
    """Remove hallucinated [S999] markers while normalizing multi-code markers like [S1, S2]."""
    if not markdown_text:
        return ""

    pattern = re.compile(r"\[((?:S\d+\s*,\s*)*S\d+)\]", re.IGNORECASE)

    def _replace(match: re.Match) -> str:
        raw_group = match.group(1)
        codes = [normalize_segment_code(c) for c in raw_group.split(",")]
        kept = [c for c in codes if c in valid_codes]
        if not kept:
            return ""
        return " ".join(f"[{c}]" for c in dict.fromkeys(kept))

    cleaned = pattern.sub(_replace, markdown_text)
    cleaned = re.sub(r" {2,}", " ", cleaned)
    return cleaned.strip()


def _extract_inline_codes(text: str) -> list[str]:
    return [normalize_segment_code(m) for m in re.findall(r"\[(S\d+)\]", text, re.IGNORECASE)]


def _build_grounded_lesson_dict(
    output: LessonContentOutput,
    segment_map: dict[str, object],
    teaching_style: str,
) -> dict:
    valid_codes = set(segment_map.keys())

    core_summary = scrub_inline_citations(output.core_summary, valid_codes)
    core_citations = verify_citations(
        _extract_inline_codes(core_summary), segment_map
    )

    sections_data = []
    for sec in output.teaching_sections:
        explanation = scrub_inline_citations(sec.explanation_markdown, valid_codes)
        inline_codes = _extract_inline_codes(explanation)
        verified_sec_cites = verify_citations([*sec.citations, *inline_codes], segment_map)

        example_data = None
        if sec.illustrative_example is not None:
            ex = sec.illustrative_example
            ex_content = scrub_inline_citations(ex.content_markdown, valid_codes)
            ex_cites = verify_citations(
                [*ex.citations, *_extract_inline_codes(ex_content)], segment_map
            )
            example_data = {
                "title": ex.title.strip() or "Ví dụ minh họa",
                "content_markdown": ex_content,
                "is_from_document": bool(ex.is_from_document and ex_cites),
                "citations": ex_cites,
            }

        sections_data.append(
            {
                "heading": sec.heading.strip(),
                "explanation_markdown": explanation,
                "illustrative_example": example_data,
                "citations": verified_sec_cites,
            }
        )

    terms_data = []
    for term in output.key_terms_and_formulas:
        defn = scrub_inline_citations(term.definition, valid_codes)
        cites = verify_citations([*term.citations, *_extract_inline_codes(defn)], segment_map)
        terms_data.append(
            {
                "term": term.term.strip(),
                "definition": defn,
                "citations": cites,
            }
        )

    checks_data = []
    for chk in output.quick_checks:
        explanation = scrub_inline_citations(chk.explanation, valid_codes)
        cites = verify_citations([*chk.citations, *_extract_inline_codes(explanation)], segment_map)
        checks_data.append(
            {
                "question": chk.question.strip(),
                "options": [opt.strip() for opt in chk.options if opt.strip()],
                "correct_answer": chk.correct_answer.strip(),
                "explanation": explanation,
                "citations": cites,
            }
        )

    return {
        "teaching_style": teaching_style,
        "learning_objectives": [obj.strip() for obj in output.learning_objectives if obj.strip()],
        "core_summary": core_summary,
        "core_citations": core_citations,
        "teaching_sections": sections_data,
        "key_terms_and_formulas": terms_data,
        "quick_checks": checks_data,
        "accuracy_notes": output.accuracy_notes.strip(),
    }


def generate_lesson_content(
    lesson_title: str,
    brief_goal: str,
    lesson_segment_codes: list[str],
    all_segments: Sequence,
    gemini_client: GeminiClient,
    teaching_style: str = "academic",
    language: str = "vi",
) -> dict:
    segment_map = {seg.segment_code: seg for seg in all_segments}
    target_set = set(lesson_segment_codes)
    target_segments = [seg for seg in all_segments if seg.segment_code in target_set]

    if not target_segments:
        target_segments = list(all_segments[:6])

    # Include at most 1 preceding and 1 following segment for continuity
    target_indices = [seg.order_index for seg in target_segments]
    min_idx, max_idx = min(target_indices), max(target_indices)
    neighbor_segments = [
        seg
        for seg in all_segments
        if seg.segment_code not in target_set and seg.order_index in {min_idx - 1, max_idx + 1}
    ]

    def _fmt(segs: Sequence) -> str:
        return "\n\n".join(
            f"[{s.segment_code}] ({s.location_label}"
            + (f" | {s.heading}" if s.heading else "")
            + f"):\n{s.content}"
            for s in segs
        )

    style_desc = STYLE_GUIDANCE.get(teaching_style, STYLE_GUIDANCE["academic"])
    lang_label = "Tiếng Việt" if language == "vi" else "English"

    system_instruction = (
        f"Bạn là gia sư AI chuyên giảng dạy chính xác dựa trên tài liệu gốc. Ngôn ngữ giảng: {lang_label}.\n"
        f"{style_desc}\n\n"
        "NGUYÊN TẮC BẮT BUỘC (CHỐNG BỊA KIẾN THỨC):\n"
        "1. Mọi kiến thức, định nghĩa, số liệu, công thức, kết luận phải xuất phát từ các đoạn nguồn [S#] được cung cấp.\n"
        "2. Gắn mã trích dẫn dạng [S1], [S2] ngay trong văn bản và liệt kê vào trường `citations` của từng mục.\n"
        "3. Nếu cần đưa ví dụ trực giác bên ngoài để học viên dễ hiểu hơn, BẮT BUỘC đặt vào `illustrative_example` với `is_from_document = false`.\n"
        "4. Không tự suy diễn sự kiện hoặc trích dẫn mã [S#] không có trong ngữ cảnh.\n"
        "5. Nếu tài liệu gốc thiếu chi tiết hoặc đoạn OCR bị mờ, ghi rõ vào `accuracy_notes`.\n"
        "6. Dùng công thức toán chuẩn LaTeX ($...$ hoặc $$...$$) và Markdown sạch sẽ."
    )

    prompt = (
        f"Bài học: {lesson_title}\n"
        f"Mục tiêu gợi ý: {brief_goal}\n\n"
        f"=== NGUỒN CHÍNH CỦA BÀI HỌC (BẮT BUỘC GIẢNG ĐẦY ĐỦ) ===\n{_fmt(target_segments)}\n\n"
    )
    if neighbor_segments:
        prompt += (
            "=== NGỮ CẢNH LIỀN KỀ (CHỈ THAM KHẢO MẠCH VĂN) ===\n"
            f"{_fmt(neighbor_segments)}\n"
        )

    raw_output = gemini_client.generate_structured(
        system_instruction=system_instruction,
        prompt=prompt,
        response_schema=LessonContentOutput,
        temperature=0.2,
    )
    return _build_grounded_lesson_dict(raw_output, segment_map, teaching_style)


def answer_lesson_question(
    question: str,
    lesson_title: str,
    lesson_segment_codes: list[str],
    all_segments: Sequence,
    history: Sequence,
    gemini_client: GeminiClient,
    language: str = "vi",
) -> dict:
    segment_map = {seg.segment_code: seg for seg in all_segments}
    target_set = set(lesson_segment_codes)
    lesson_segments = [seg for seg in all_segments if seg.segment_code in target_set]
    extra_segments = retrieve_relevant_segments(
        query=question,
        segments=all_segments,
        exclude_codes=target_set,
        top_k=5,
    )

    context_segments = [*lesson_segments, *extra_segments]
    context_text = "\n\n".join(
        f"[{s.segment_code}] ({s.location_label}"
        + (f" | {s.heading}" if s.heading else "")
        + f"):\n{s.content}"
        for s in context_segments
    )

    history_lines = []
    for item in history[-6:]:
        role_label = "Học viên" if item.role == "user" else "Gia sư"
        history_lines.append(f"{role_label}: {item.message}")
    history_text = "\n".join(history_lines)

    lang_label = "Tiếng Việt" if language == "vi" else "English"
    system_instruction = (
        f"Bạn là gia sư AI trả lời câu hỏi bám sát tuyệt đối vào tài liệu đã cung cấp. Ngôn ngữ: {lang_label}.\n"
        "QUY TẮC BẮT BUỘC:\n"
        "1. Chỉ sử dụng thông tin có trong các đoạn nguồn [S#] dưới đây để trả lời và gắn trích dẫn dạng [S#].\n"
        "2. Nếu câu hỏi KHÔNG được đề cập hoặc không đủ căn cứ trong tài liệu, BẮT BUỘC đặt `is_out_of_scope = true` "
        "và trả lời rõ: 'Nội dung này không có trong tài liệu bạn đã tải lên.' (có thể gợi ý nội dung gần nhất nếu có trong tài liệu).\n"
        "3. Tuyệt đối không bịa kiến thức bên ngoài như thể nó nằm trong tài liệu."
    )

    prompt = (
        f"Bài học đang xem: {lesson_title}\n\n"
        + (f"Lịch sử trao đổi gần đây:\n{history_text}\n\n" if history_text else "")
        + f"Câu hỏi của học viên: {question}\n\n"
        + f"=== CÁC ĐOẠN NGUỒN TÀI LIỆU ===\n{context_text}"
    )

    raw_answer = gemini_client.generate_structured(
        system_instruction=system_instruction,
        prompt=prompt,
        response_schema=QAAnswerOutput,
        temperature=0.1,
    )

    valid_codes = set(segment_map.keys())
    clean_answer = scrub_inline_citations(raw_answer.answer_markdown, valid_codes)
    verified_cites = verify_citations(
        [*raw_answer.citations, *_extract_inline_codes(clean_answer)],
        segment_map,
    )

    return {
        "answer_markdown": clean_answer,
        "citations": verified_cites,
        "is_out_of_scope": bool(raw_answer.is_out_of_scope),
    }
