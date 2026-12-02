from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import pymupdf
from docx import Document as DocxDocument
from docx.document import Document as DocxDocumentType
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
from pptx import Presentation

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".pptx", ".md", ".txt", ".png", ".jpg", ".jpeg", ".webp"}
IMAGE_MIME_MAP = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

MIN_MERGE_CHARS = 80
MAX_SEGMENT_CHARS = 1200


class OCRProvider(Protocol):
    def ocr_image(self, image_bytes: bytes, mime_type: str, context_hint: str = "") -> str: ...


@dataclass
class ParsedSegment:
    segment_code: str
    order_index: int
    location_label: str
    heading: str
    content: str
    is_ocr: bool = False


@dataclass
class ParseResult:
    file_type: str
    total_pages_or_slides: int
    ocr_pages_count: int
    segments: list[ParsedSegment] = field(default_factory=list)


@dataclass
class _RawBlock:
    location_label: str
    heading: str
    content: str
    is_ocr: bool = False


def _clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _split_long_text(text: str, max_chars: int = MAX_SEGMENT_CHARS) -> list[str]:
    if len(text) <= max_chars:
        return [text]

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        if len(para) <= max_chars:
            candidate = f"{current}\n\n{para}".strip() if current else para
            if len(candidate) <= max_chars:
                current = candidate
            else:
                if current:
                    chunks.append(current)
                current = para
        else:
            if current:
                chunks.append(current)
                current = ""
            sentences = re.split(r"(?<=[.!?。])\s+|\n", para)
            buf = ""
            for sent in sentences:
                sent = sent.strip()
                if not sent:
                    continue
                if len(sent) > max_chars:
                    if buf:
                        chunks.append(buf)
                        buf = ""
                    for i in range(0, len(sent), max_chars):
                        chunks.append(sent[i : i + max_chars].strip())
                    continue
                candidate = f"{buf} {sent}".strip() if buf else sent
                if len(candidate) <= max_chars:
                    buf = candidate
                else:
                    if buf:
                        chunks.append(buf)
                    buf = sent
            if buf:
                chunks.append(buf)

    if current:
        chunks.append(current)
    return [c for c in chunks if c]


def normalize_blocks(raw_blocks: list[_RawBlock]) -> list[ParsedSegment]:
    cleaned: list[_RawBlock] = []
    for block in raw_blocks:
        text = _clean_text(block.content)
        if not text:
            continue
        cleaned.append(
            _RawBlock(
                location_label=block.location_label.strip() or "Tài liệu",
                heading=block.heading.strip(),
                content=text,
                is_ocr=block.is_ocr,
            )
        )

    merged: list[_RawBlock] = []
    for block in cleaned:
        if (
            merged
            and merged[-1].location_label == block.location_label
            and merged[-1].heading == block.heading
            and merged[-1].is_ocr == block.is_ocr
            and (len(merged[-1].content) < MIN_MERGE_CHARS or len(block.content) < MIN_MERGE_CHARS)
            and len(merged[-1].content) + len(block.content) + 2 <= MAX_SEGMENT_CHARS
        ):
            merged[-1].content = f"{merged[-1].content}\n\n{block.content}"
        else:
            merged.append(block)

    segments: list[ParsedSegment] = []
    idx = 1
    for block in merged:
        for piece in _split_long_text(block.content, MAX_SEGMENT_CHARS):
            segments.append(
                ParsedSegment(
                    segment_code=f"S{idx}",
                    order_index=idx,
                    location_label=block.location_label,
                    heading=block.heading,
                    content=piece,
                    is_ocr=block.is_ocr,
                )
            )
            idx += 1
    return segments


def _parse_pdf(
    file_path: Path,
    ocr_provider: OCRProvider | None = None,
    max_ocr_pages: int = 30,
) -> ParseResult:
    raw_blocks: list[_RawBlock] = []
    ocr_count = 0

    with pymupdf.open(file_path) as doc:
        total_pages = len(doc)
        for page_idx, page in enumerate(doc, start=1):
            label = f"Trang {page_idx}"
            page_text = _clean_text(page.get_text("text"))

            if len(page_text) >= 40:
                paragraphs = [p.strip() for p in re.split(r"\n{2,}", page_text) if p.strip()]
                if not paragraphs:
                    paragraphs = [page_text]
                for para in paragraphs:
                    raw_blocks.append(
                        _RawBlock(location_label=label, heading="", content=para, is_ocr=False)
                    )
            else:
                if ocr_provider is not None and ocr_count < max_ocr_pages:
                    pix = page.get_pixmap(dpi=160)
                    img_bytes = pix.tobytes("png")
                    ocr_text = _clean_text(
                        ocr_provider.ocr_image(img_bytes, "image/png", context_hint=label)
                    )
                    if ocr_text:
                        ocr_count += 1
                        raw_blocks.append(
                            _RawBlock(location_label=label, heading="", content=ocr_text, is_ocr=True)
                        )
                        continue
                if page_text:
                    raw_blocks.append(
                        _RawBlock(location_label=label, heading="", content=page_text, is_ocr=False)
                    )

    return ParseResult(
        file_type="pdf",
        total_pages_or_slides=total_pages,
        ocr_pages_count=ocr_count,
        segments=normalize_blocks(raw_blocks),
    )


def _iter_docx_items(doc: DocxDocumentType):
    body = doc.element.body
    for child in body.iterchildren():
        if isinstance(child, CT_P):
            yield Paragraph(child, doc)
        elif isinstance(child, CT_Tbl):
            yield Table(child, doc)


def _table_to_markdown(table: Table) -> str:
    rows: list[list[str]] = []
    for row in table.rows:
        cells = [re.sub(r"\s+", " ", cell.text).strip().replace("|", "\\|") for cell in row.cells]
        if any(cells):
            rows.append(cells)
    if not rows:
        return ""
    col_count = max(len(r) for r in rows)
    normalized = [r + [""] * (col_count - len(r)) for r in rows]
    header = "| " + " | ".join(normalized[0]) + " |"
    sep = "| " + " | ".join(["---"] * col_count) + " |"
    body_lines = ["| " + " | ".join(r) + " |" for r in normalized[1:]]
    return "\n".join([header, sep, *body_lines])


def _parse_docx(file_path: Path) -> ParseResult:
    doc = DocxDocument(str(file_path))
    raw_blocks: list[_RawBlock] = []
    current_heading = "Mở đầu"
    section_count = 0

    for item in _iter_docx_items(doc):
        if isinstance(item, Paragraph):
            text = _clean_text(item.text)
            if not text:
                continue
            style_name = (item.style.name if item.style else "") or ""
            if style_name.lower().startswith("heading"):
                current_heading = text[:200]
                section_count += 1
                raw_blocks.append(
                    _RawBlock(
                        location_label=f"Mục: {current_heading[:60]}",
                        heading=current_heading,
                        content=text,
                    )
                )
            else:
                raw_blocks.append(
                    _RawBlock(
                        location_label=f"Mục: {current_heading[:60]}",
                        heading=current_heading,
                        content=text,
                    )
                )
        elif isinstance(item, Table):
            md_table = _table_to_markdown(item)
            if md_table:
                raw_blocks.append(
                    _RawBlock(
                        location_label=f"Mục: {current_heading[:60]}",
                        heading=current_heading,
                        content=md_table,
                    )
                )

    segments = normalize_blocks(raw_blocks)
    return ParseResult(
        file_type="docx",
        total_pages_or_slides=max(1, section_count or len(segments)),
        ocr_pages_count=0,
        segments=segments,
    )


def _pptx_table_to_markdown(table) -> str:
    rows: list[list[str]] = []
    for row in table.rows:
        cells = [re.sub(r"\s+", " ", cell.text).strip().replace("|", "\\|") for cell in row.cells]
        if any(cells):
            rows.append(cells)
    if not rows:
        return ""
    col_count = max(len(r) for r in rows)
    normalized = [r + [""] * (col_count - len(r)) for r in rows]
    header = "| " + " | ".join(normalized[0]) + " |"
    sep = "| " + " | ".join(["---"] * col_count) + " |"
    body_lines = ["| " + " | ".join(r) + " |" for r in normalized[1:]]
    return "\n".join([header, sep, *body_lines])


def _parse_pptx(file_path: Path) -> ParseResult:
    prs = Presentation(str(file_path))
    raw_blocks: list[_RawBlock] = []
    total_slides = len(prs.slides)

    for slide_idx, slide in enumerate(prs.slides, start=1):
        label = f"Slide {slide_idx}"
        slide_title = ""
        if slide.shapes.title and slide.shapes.title.text:
            slide_title = _clean_text(slide.shapes.title.text)

        parts: list[str] = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                txt = _clean_text(shape.text_frame.text)
                if txt and txt != slide_title:
                    parts.append(txt)
            elif shape.has_table:
                md_table = _pptx_table_to_markdown(shape.table)
                if md_table:
                    parts.append(md_table)

        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = _clean_text(slide.notes_slide.notes_text_frame.text)
            if notes:
                parts.append(f"[Ghi chú diễn giả]: {notes}")

        combined = "\n\n".join(parts).strip()
        if slide_title and combined:
            combined = f"**{slide_title}**\n\n{combined}"
        elif slide_title and not combined:
            combined = slide_title

        if combined:
            raw_blocks.append(
                _RawBlock(
                    location_label=label,
                    heading=slide_title[:200],
                    content=combined,
                )
            )

    return ParseResult(
        file_type="pptx",
        total_pages_or_slides=total_slides,
        ocr_pages_count=0,
        segments=normalize_blocks(raw_blocks),
    )


def _parse_text_or_markdown(file_path: Path, ext: str) -> ParseResult:
    raw = file_path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    lines = raw.split("\n")
    raw_blocks: list[_RawBlock] = []

    current_heading = "Mở đầu"
    buffer: list[str] = []
    in_code_fence = False
    section_count = 0

    def _flush():
        content = _clean_text("\n".join(buffer))
        buffer.clear()
        if content:
            raw_blocks.append(
                _RawBlock(
                    location_label=f"Mục: {current_heading[:60]}",
                    heading=current_heading,
                    content=content,
                )
            )

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code_fence = not in_code_fence
            buffer.append(line)
            continue

        if not in_code_fence:
            heading_match = re.match(r"^(#{1,4})\s+(.+)$", stripped)
            if heading_match:
                _flush()
                current_heading = heading_match.group(2).strip()[:200]
                section_count += 1
                buffer.append(stripped)
                continue
            if stripped == "" and buffer:
                _flush()
                continue

        buffer.append(line)

    _flush()
    segments = normalize_blocks(raw_blocks)
    return ParseResult(
        file_type=ext.lstrip("."),
        total_pages_or_slides=max(1, section_count or len(segments)),
        ocr_pages_count=0,
        segments=segments,
    )


def _parse_image(file_path: Path, ext: str, ocr_provider: OCRProvider | None) -> ParseResult:
    if ocr_provider is None:
        raise ValueError("Cần Gemini API key để đọc nội dung từ file hình ảnh.")

    mime_type = IMAGE_MIME_MAP[ext]
    image_bytes = file_path.read_bytes()
    text = _clean_text(ocr_provider.ocr_image(image_bytes, mime_type, context_hint="Ảnh tài liệu"))
    raw_blocks = (
        [_RawBlock(location_label="Ảnh 1", heading=file_path.stem, content=text, is_ocr=True)]
        if text
        else []
    )
    return ParseResult(
        file_type=ext.lstrip("."),
        total_pages_or_slides=1,
        ocr_pages_count=1 if text else 0,
        segments=normalize_blocks(raw_blocks),
    )


def parse_document(
    file_path: Path,
    ocr_provider: OCRProvider | None = None,
    max_ocr_pages: int = 30,
) -> ParseResult:
    ext = file_path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Định dạng '{ext}' chưa được hỗ trợ.")

    if ext == ".pdf":
        result = _parse_pdf(file_path, ocr_provider=ocr_provider, max_ocr_pages=max_ocr_pages)
    elif ext == ".docx":
        result = _parse_docx(file_path)
    elif ext == ".pptx":
        result = _parse_pptx(file_path)
    elif ext in {".md", ".txt"}:
        result = _parse_text_or_markdown(file_path, ext)
    else:
        result = _parse_image(file_path, ext, ocr_provider=ocr_provider)

    if not result.segments:
        raise ValueError(
            "Không trích xuất được nội dung văn bản từ tài liệu. "
            "Nếu là file scan hoặc ảnh mờ, hãy kiểm tra lại chất lượng ảnh hoặc Gemini API key."
        )
    return result
