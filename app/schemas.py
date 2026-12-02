from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


# ============================================================
# Gemini Structured Output Schemas
# ============================================================


class LessonPlan(BaseModel):
    lesson_title: str = Field(description="Tên bài học ngắn gọn, rõ trọng tâm")
    brief_goal: str = Field(description="Mục tiêu ngắn gọn của bài học (1-2 câu)")
    segment_codes: list[str] = Field(
        description="Danh sách mã đoạn nguồn chính xác như ['S1', 'S2'] mà bài học này giảng dạy"
    )


class ModulePlan(BaseModel):
    module_title: str = Field(description="Tên chương / chủ đề lớn")
    lessons: list[LessonPlan] = Field(description="Danh sách các bài học trong chương")


class CurriculumOutput(BaseModel):
    course_title: str = Field(description="Tên khóa học tổng quát dựa trên tài liệu")
    overview: str = Field(description="Mô tả tổng quan nội dung tài liệu (2-4 câu)")
    target_audience: str = Field(description="Đối tượng phù hợp với tài liệu này")
    estimated_minutes: int = Field(default=30, description="Ước tính tổng thời gian học (phút)")
    modules: list[ModulePlan] = Field(description="Danh sách các chương theo thứ tự logic của tài liệu")


class OutlineChunkSummary(BaseModel):
    section_title: str
    summary: str
    segment_codes: list[str]


class ChunkOutlineOutput(BaseModel):
    sections: list[OutlineChunkSummary]


class IllustrativeExampleOutput(BaseModel):
    title: str = Field(description="Tiêu đề ngắn cho ví dụ")
    content_markdown: str = Field(description="Nội dung ví dụ minh họa")
    is_from_document: bool = Field(
        description="True nếu ví dụ lấy từ tài liệu gốc, False nếu AI tạo thêm để minh họa"
    )
    citations: list[str] = Field(
        default_factory=list,
        description="Mã đoạn nguồn [S#] nếu ví dụ xuất phát từ tài liệu",
    )


class TeachingSectionOutput(BaseModel):
    heading: str = Field(description="Tiêu đề mục giảng dạy")
    explanation_markdown: str = Field(
        description="Giải thích chi tiết, dễ hiểu bằng Markdown/LaTeX, gắn trích dẫn dạng [S#] ngay trong câu"
    )
    illustrative_example: IllustrativeExampleOutput | None = Field(
        default=None,
        description="Ví dụ minh họa đi kèm (nếu hữu ích)",
    )
    citations: list[str] = Field(
        default_factory=list,
        description="Danh sách các mã đoạn nguồn S# được dùng trong mục này",
    )


class KeyTermOutput(BaseModel):
    term: str = Field(description="Thuật ngữ, khái niệm hoặc công thức trọng tâm")
    definition: str = Field(description="Định nghĩa / giải thích chính xác theo tài liệu")
    citations: list[str] = Field(default_factory=list, description="Mã S# chứng minh")


class QuickCheckOutput(BaseModel):
    question: str = Field(description="Câu hỏi kiểm tra hiểu bài")
    options: list[str] = Field(
        default_factory=list,
        description="Danh sách 4 lựa chọn nếu là trắc nghiệm, hoặc rỗng nếu là câu hỏi tự luận ngắn",
    )
    correct_answer: str = Field(description="Đáp án đúng")
    explanation: str = Field(description="Giải thích ngắn gọn dựa trên tài liệu")
    citations: list[str] = Field(default_factory=list, description="Mã S# dẫn chứng")


class LessonContentOutput(BaseModel):
    learning_objectives: list[str] = Field(description="3 đến 5 mục tiêu cụ thể của bài học")
    core_summary: str = Field(description="Tóm tắt cốt lõi bài học kèm trích dẫn [S#]")
    teaching_sections: list[TeachingSectionOutput] = Field(
        description="Các phần giảng giải chi tiết theo mạch sư phạm"
    )
    key_terms_and_formulas: list[KeyTermOutput] = Field(
        default_factory=list,
        description="Các thuật ngữ, định nghĩa, công thức trọng tâm",
    )
    quick_checks: list[QuickCheckOutput] = Field(
        default_factory=list,
        description="2 đến 3 câu hỏi tự kiểm tra nhanh cuối bài",
    )
    accuracy_notes: str = Field(
        default="",
        description="Ghi chú nếu đoạn tài liệu gốc bị thiếu/mờ hoặc có giới hạn cần lưu ý",
    )


class QAAnswerOutput(BaseModel):
    answer_markdown: str = Field(
        description="Câu trả lời chính xác bám sát tài liệu kèm trích dẫn dạng [S#]"
    )
    citations: list[str] = Field(
        default_factory=list,
        description="Danh sách mã S# làm căn cứ cho câu trả lời",
    )
    is_out_of_scope: bool = Field(
        default=False,
        description="True nếu tài liệu không chứa thông tin để trả lời câu hỏi này",
    )


# ============================================================
# API Request / Response Schemas
# ============================================================


class VerifiedCitation(BaseModel):
    segment_code: str
    location_label: str
    heading: str = ""
    excerpt: str = ""
    is_ocr: bool = False


class DocumentSummary(BaseModel):
    id: str
    filename: str
    file_type: str
    file_size_bytes: int
    status: str
    status_message: str
    total_pages_or_slides: int
    total_segments: int
    ocr_pages_count: int
    course_title: str | None = None
    total_lessons: int = 0
    completed_lessons: int = 0
    progress_percent: int = 0
    created_at: datetime
    updated_at: datetime


class SegmentOut(BaseModel):
    id: int
    segment_code: str
    order_index: int
    location_label: str
    heading: str
    content: str
    is_ocr: bool


class LessonSummaryOut(BaseModel):
    id: str
    module_index: int
    module_title: str
    lesson_index: int
    title: str
    brief_goal: str
    segment_codes: list[str]
    teaching_style: str
    status: str
    is_completed: bool
    completed_at: datetime | None = None


class ModuleGroupOut(BaseModel):
    module_index: int
    module_title: str
    lessons: list[LessonSummaryOut]


class CourseOut(BaseModel):
    id: str
    document_id: str
    title: str
    overview: str
    target_audience: str
    estimated_minutes: int
    language: str
    total_lessons: int
    completed_lessons: int
    progress_percent: int
    modules: list[ModuleGroupOut]


class LessonQAOut(BaseModel):
    id: int
    role: str
    message: str
    citations: list[VerifiedCitation] = Field(default_factory=list)
    is_out_of_scope: bool = False
    created_at: datetime


class LessonDetailOut(BaseModel):
    id: str
    course_id: str
    document_id: str
    module_index: int
    module_title: str
    lesson_index: int
    title: str
    brief_goal: str
    segment_codes: list[str]
    teaching_style: str
    status: str
    error_message: str
    is_completed: bool
    completed_at: datetime | None = None
    content: dict | None = None
    qa_messages: list[LessonQAOut] = Field(default_factory=list)


class LessonGenerateRequest(BaseModel):
    teaching_style: Literal["basic", "academic", "exam_prep"] | None = None
    language: Literal["vi", "en"] | None = None
    force_regenerate: bool = False


class LessonProgressRequest(BaseModel):
    is_completed: bool


class LessonQARequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class SettingsOut(BaseModel):
    has_api_key: bool
    api_key_masked: str
    gemini_model: str
    default_teaching_style: str
    default_language: str
    auth_mode: str
    max_ocr_pages: int


class SettingsUpdateRequest(BaseModel):
    gemini_api_key: str | None = None
    gemini_model: str | None = None
    default_teaching_style: Literal["basic", "academic", "exam_prep"] | None = None
    default_language: Literal["vi", "en"] | None = None


class TestGeminiRequest(BaseModel):
    gemini_api_key: str | None = None
    gemini_model: str | None = None


class TestGeminiResponse(BaseModel):
    ok: bool
    model: str
    message: str
