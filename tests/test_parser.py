from __future__ import annotations

from pathlib import Path

import pymupdf
from docx import Document as DocxDocument
from pptx import Presentation

from app.services.parser import parse_document


class FakeOCRProvider:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def ocr_image(self, image_bytes: bytes, mime_type: str, context_hint: str = "") -> str:
        assert len(image_bytes) > 0
        assert mime_type == "image/png"
        self.calls.append(context_hint)
        return "Nội dung OCR từ trang scan: Định luật Newton thứ hai $F = m \\cdot a$."


def test_parse_markdown_preserves_headings_and_code(tmp_path: Path) -> None:
    md_file = tmp_path / "sample.md"
    md_file.write_text(
        "# Chương 1: Giới thiệu\n\n"
        "Python là ngôn ngữ lập trình bậc cao rất phổ biến trong khoa học dữ liệu.\n\n"
        "## 1.1 Ví dụ code\n\n"
        "```python\n"
        "def add(a, b):\n"
        "    return a + b\n"
        "```\n",
        encoding="utf-8",
    )

    result = parse_document(md_file)
    assert result.file_type == "md"
    assert len(result.segments) >= 2
    assert result.segments[0].segment_code == "S1"
    assert "Chương 1" in result.segments[0].heading
    full_text = "\n".join(s.content for s in result.segments)
    assert "def add(a, b):" in full_text


def test_parse_txt(tmp_path: Path) -> None:
    txt_file = tmp_path / "notes.txt"
    txt_file.write_text(
        "Đoạn thứ nhất giải thích về thuật toán tìm kiếm nhị phân trên mảng đã sắp xếp.\n\n"
        "Đoạn thứ hai trình bày độ phức tạp thời gian là O(log n).",
        encoding="utf-8",
    )

    result = parse_document(txt_file)
    assert result.file_type == "txt"
    assert len(result.segments) >= 1
    assert "tìm kiếm nhị phân" in "\n".join(s.content for s in result.segments)


def test_parse_docx_with_headings_and_table(tmp_path: Path) -> None:
    docx_file = tmp_path / "lecture.docx"
    doc = DocxDocument()
    doc.add_heading("Chương 1: Cơ sở dữ liệu", level=1)
    doc.add_paragraph("Hệ quản trị cơ sở dữ liệu quan hệ tổ chức dữ liệu dưới dạng các bảng có khóa chính và khóa ngoại.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Khái niệm"
    table.cell(0, 1).text = "Ý nghĩa"
    table.cell(1, 0).text = "Primary Key"
    table.cell(1, 1).text = "Định danh duy nhất mỗi bản ghi"
    doc.save(str(docx_file))

    result = parse_document(docx_file)
    assert result.file_type == "docx"
    assert len(result.segments) >= 1
    combined = "\n".join(s.content for s in result.segments)
    assert "Primary Key" in combined
    assert "| Khái niệm | Ý nghĩa |" in combined
    assert any("Chương 1" in s.heading for s in result.segments)


def test_parse_pptx_extracts_slides_and_notes(tmp_path: Path) -> None:
    pptx_file = tmp_path / "slides.pptx"
    prs = Presentation()
    slide1 = prs.slides.add_slide(prs.slide_layouts[1])
    slide1.shapes.title.text = "Mạng Nơ-ron Nhân Tạo"
    slide1.placeholders[1].text = "Perceptron là đơn vị tính toán cơ bản nhất gồm trọng số và hàm kích hoạt."
    slide1.notes_slide.notes_text_frame.text = "Nhấn mạnh vai trò của hàm phi tuyến."
    prs.save(str(pptx_file))

    result = parse_document(pptx_file)
    assert result.file_type == "pptx"
    assert result.total_pages_or_slides == 1
    assert result.segments[0].location_label == "Slide 1"
    assert "Mạng Nơ-ron Nhân Tạo" in result.segments[0].content
    assert "Ghi chú diễn giả" in result.segments[0].content


def test_parse_pdf_text_and_ocr_fallback(tmp_path: Path) -> None:
    pdf_file = tmp_path / "mixed.pdf"
    pdf = pymupdf.open()
    page1 = pdf.new_page()
    page1.insert_text(
        (72, 72),
        "Day la trang 1 co van ban selectable day du de kiem tra bo doc PDF cua DocuTutor.",
    )
    page2 = pdf.new_page()
    # Page 2 has only vector graphic (no selectable text), simulating scanned page
    page2.draw_rect(pymupdf.Rect(50, 50, 200, 150), color=(0, 0, 1))
    pdf.save(str(pdf_file))
    pdf.close()

    ocr = FakeOCRProvider()
    result = parse_document(pdf_file, ocr_provider=ocr, max_ocr_pages=5)

    assert result.file_type == "pdf"
    assert result.total_pages_or_slides == 2
    assert result.ocr_pages_count == 1
    assert ocr.calls == ["Trang 2"]

    page1_segs = [s for s in result.segments if s.location_label == "Trang 1"]
    page2_segs = [s for s in result.segments if s.location_label == "Trang 2"]
    assert page1_segs and not page1_segs[0].is_ocr
    assert page2_segs and page2_segs[0].is_ocr
    assert "Newton" in page2_segs[0].content
