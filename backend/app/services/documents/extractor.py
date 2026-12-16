import re
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median

import pymupdf
from pptx import Presentation

from app.services.documents.ocr import run_ocr_on_image_bytes

CHAPTER_RE = re.compile(
    r"^(chapter|unit|module|week|section|part)\s+[\divx]+[:.\s-]*",
    re.IGNORECASE,
)
NUMBERED_HEADING_RE = re.compile(r"^\d+(\.\d+){0,2}\s+[A-Z].{2,90}$")
MARKDOWN_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+)$")


class DocumentExtractionError(Exception):
    """Raised when a document is corrupted, encrypted, or yields no extractable content."""


@dataclass
class ExtractedChunkData:
    page_or_slide_number: int
    section_heading: str | None
    chunk_index: int
    content: str
    content_type: str = "text"


@dataclass
class ExtractedTopicData:
    name: str
    page_start: int | None
    page_end: int | None
    subtopics: list[str] = field(default_factory=list)


@dataclass
class ExtractedDocumentResult:
    title: str
    page_count: int
    ocr_used: bool
    headings: list[str]
    chapters: list[str]
    topics: list[ExtractedTopicData]
    chunks: list[ExtractedChunkData]
    warnings: list[str]


def _chunk_text(text: str, max_chars: int = 1400, overlap: int = 150) -> list[str]:
    """Split text along paragraph/sentence boundaries into bounded chunks."""
    cleaned = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(start + max_chars, len(cleaned))
        if end < len(cleaned):
            split_pos = cleaned.rfind("\n", start + max_chars // 2, end)
            if split_pos == -1:
                split_pos = cleaned.rfind(". ", start + max_chars // 2, end)
            if split_pos != -1:
                end = split_pos + 1
        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(cleaned):
            break
        start = max(end - overlap, start + 1)
    return chunks


def _dedupe_preserve_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        norm = re.sub(r"\s+", " ", item).strip()
        if not norm or norm.lower() in seen:
            continue
        seen.add(norm.lower())
        out.append(norm[:250])
    return out


def _is_likely_heading(line: str, font_size: float | None = None, body_size: float | None = None) -> bool:
    stripped = line.strip()
    if len(stripped) < 3 or len(stripped) > 120:
        return False
    if stripped.endswith(".") and not NUMBERED_HEADING_RE.match(stripped):
        return False
    if CHAPTER_RE.match(stripped) or NUMBERED_HEADING_RE.match(stripped):
        return True
    if font_size is not None and body_size is not None and body_size > 0:
        if font_size >= body_size * 1.18:
            return True
    return False


def _topics_from_headings(
    page_headings: list[tuple[int, str]],
    total_pages: int,
    fallback_title: str,
) -> tuple[list[str], list[str], list[ExtractedTopicData]]:
    headings = _dedupe_preserve_order([h for _, h in page_headings])
    chapters = [h for h in headings if CHAPTER_RE.match(h)]

    if not page_headings:
        return (
            headings,
            chapters,
            [
                ExtractedTopicData(
                    name=fallback_title[:250],
                    page_start=1,
                    page_end=max(1, total_pages),
                )
            ],
        )

    topics: list[ExtractedTopicData] = []
    seen_names: set[str] = set()
    ordered: list[tuple[int, str]] = []
    for pg, heading in page_headings:
        norm = re.sub(r"\s+", " ", heading).strip()
        if norm and norm.lower() not in seen_names:
            seen_names.add(norm.lower())
            ordered.append((pg, norm[:250]))

    for idx, (pg_start, name) in enumerate(ordered):
        pg_end = ordered[idx + 1][0] if idx + 1 < len(ordered) else max(pg_start, total_pages)
        topics.append(
            ExtractedTopicData(
                name=name,
                page_start=pg_start,
                page_end=max(pg_start, pg_end),
            )
        )
    return headings, chapters, topics


def extract_pdf(file_path: Path, fallback_title: str) -> ExtractedDocumentResult:
    """Extract text, layout headings, chapters, topics, and OCR fallback from a PDF."""
    try:
        doc = pymupdf.open(file_path)
    except Exception as exc:
        raise DocumentExtractionError(f"Unable to open PDF file: {exc}") from exc

    try:
        if doc.needs_pass:
            raise DocumentExtractionError(
                "PDF is password-protected or encrypted and cannot be processed."
            )
        page_count = len(doc)
        if page_count == 0:
            raise DocumentExtractionError("PDF contains zero pages.")

        # First pass: estimate median body font size across pages
        span_sizes: list[float] = []
        for page in doc:
            page_dict = page.get_text("dict")
            for block in page_dict.get("blocks", []):
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        txt = str(span.get("text", "")).strip()
                        size = float(span.get("size", 0))
                        if txt and size > 0:
                            span_sizes.append(size)
        body_font_size = median(span_sizes) if span_sizes else 11.0

        meta_title = (doc.metadata or {}).get("title") or ""
        inferred_title = meta_title.strip()

        page_headings: list[tuple[int, str]] = []
        chunks: list[ExtractedChunkData] = []
        warnings: list[str] = []
        ocr_used = False
        ocr_error_reported = False
        chunk_counter = 0

        for page_idx in range(page_count):
            page_num = page_idx + 1
            page = doc[page_idx]
            page_dict = page.get_text("dict")

            lines_with_sizes: list[tuple[str, float]] = []
            for block in page_dict.get("blocks", []):
                for line in block.get("lines", []):
                    spans = line.get("spans", [])
                    line_text = "".join(str(s.get("text", "")) for s in spans).strip()
                    if line_text:
                        max_size = max((float(s.get("size", 0)) for s in spans), default=body_font_size)
                        lines_with_sizes.append((line_text, max_size))

            raw_text = page.get_text("text").strip()
            content_type = "text"

            # Apply OCR fallback when a page appears scanned or image-only
            if len(raw_text) < 30:
                pix = page.get_pixmap(dpi=200)
                ocr_text, ocr_err = run_ocr_on_image_bytes(pix.tobytes("png"))
                if ocr_text:
                    raw_text = f"{raw_text}\n{ocr_text}".strip() if raw_text else ocr_text
                    content_type = "ocr"
                    ocr_used = True
                elif ocr_err and not ocr_error_reported:
                    warnings.append(f"Page {page_num}: {ocr_err}")
                    ocr_error_reported = True

            current_heading: str | None = None
            if content_type == "text":
                for line_text, font_size in lines_with_sizes:
                    if not inferred_title and page_num == 1 and font_size >= body_font_size * 1.25:
                        inferred_title = line_text[:280]
                    if _is_likely_heading(line_text, font_size, body_font_size):
                        page_headings.append((page_num, line_text))
                        if current_heading is None:
                            current_heading = line_text[:280]
            else:
                for line_text in raw_text.splitlines():
                    if _is_likely_heading(line_text):
                        page_headings.append((page_num, line_text))
                        if current_heading is None:
                            current_heading = line_text[:280]

            for piece in _chunk_text(raw_text):
                chunks.append(
                    ExtractedChunkData(
                        page_or_slide_number=page_num,
                        section_heading=current_heading,
                        chunk_index=chunk_counter,
                        content=piece,
                        content_type=content_type,
                    )
                )
                chunk_counter += 1

        if not chunks:
            detail = warnings[0] if warnings else "No extractable text found in PDF."
            raise DocumentExtractionError(detail)

        title = inferred_title or fallback_title
        headings, chapters, topics = _topics_from_headings(page_headings, page_count, title)

        return ExtractedDocumentResult(
            title=title[:280],
            page_count=page_count,
            ocr_used=ocr_used,
            headings=headings,
            chapters=chapters,
            topics=topics,
            chunks=chunks,
            warnings=warnings,
        )
    finally:
        doc.close()


def extract_pptx(file_path: Path, fallback_title: str) -> ExtractedDocumentResult:
    """Extract slide titles, body text, tables, speaker notes, and topics from a PPTX."""
    try:
        prs = Presentation(str(file_path))
    except Exception as exc:
        raise DocumentExtractionError(f"Unable to open PPTX presentation: {exc}") from exc

    slide_count = len(prs.slides)
    if slide_count == 0:
        raise DocumentExtractionError("PPTX presentation contains zero slides.")

    core_title = (prs.core_properties.title or "").strip() if prs.core_properties else ""
    inferred_title = core_title
    slide_headings: list[tuple[int, str]] = []
    chunks: list[ExtractedChunkData] = []
    chunk_counter = 0

    for idx, slide in enumerate(prs.slides, start=1):
        title_shape = slide.shapes.title
        slide_title = title_shape.text.strip() if title_shape and title_shape.has_text_frame else ""
        if slide_title:
            slide_headings.append((idx, slide_title))
            if idx == 1 and not inferred_title:
                inferred_title = slide_title

        text_parts: list[str] = []
        if slide_title:
            text_parts.append(slide_title)

        for shape in slide.shapes:
            if title_shape is not None and shape == title_shape:
                continue
            if shape.has_text_frame:
                txt = shape.text_frame.text.strip()
                if txt:
                    text_parts.append(txt)
            elif shape.has_table:
                for row in shape.table.rows:
                    row_cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                    if row_cells:
                        text_parts.append(" | ".join(row_cells))

        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                text_parts.append(f"[Speaker Notes] {notes}")

        combined = "\n".join(text_parts).strip()
        for piece in _chunk_text(combined):
            chunks.append(
                ExtractedChunkData(
                    page_or_slide_number=idx,
                    section_heading=slide_title[:280] if slide_title else f"Slide {idx}",
                    chunk_index=chunk_counter,
                    content=piece,
                    content_type="text",
                )
            )
            chunk_counter += 1

    if not chunks:
        raise DocumentExtractionError("PPTX slides contain no extractable text.")

    title = inferred_title or fallback_title
    headings, chapters, topics = _topics_from_headings(slide_headings, slide_count, title)

    return ExtractedDocumentResult(
        title=title[:280],
        page_count=slide_count,
        ocr_used=False,
        headings=headings,
        chapters=chapters,
        topics=topics,
        chunks=chunks,
        warnings=[],
    )


def extract_text_syllabus(file_path: Path, fallback_title: str) -> ExtractedDocumentResult:
    """Extract headings, modules/units, topics, and chunks from TXT or Markdown syllabi."""
    raw_bytes = file_path.read_bytes()
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        text = raw_bytes.decode("latin-1")

    cleaned = text.strip()
    if not cleaned:
        raise DocumentExtractionError("Syllabus text file contains no readable content.")

    lines = cleaned.splitlines()
    inferred_title = ""
    section_headings: list[tuple[int, str]] = []
    current_section_num = 1
    current_heading: str | None = None
    buffer: list[str] = []
    chunks: list[ExtractedChunkData] = []
    chunk_counter = 0

    def _flush_buffer(sec_num: int, heading: str | None) -> None:
        nonlocal chunk_counter
        body = "\n".join(buffer).strip()
        buffer.clear()
        if not body:
            return
        for piece in _chunk_text(body):
            chunks.append(
                ExtractedChunkData(
                    page_or_slide_number=sec_num,
                    section_heading=heading,
                    chunk_index=chunk_counter,
                    content=piece,
                    content_type="text",
                )
            )
            chunk_counter += 1

    for line in lines:
        stripped = line.strip()
        md_match = MARKDOWN_HEADING_RE.match(stripped)
        if md_match:
            heading_text = md_match.group(2).strip()
            if not inferred_title and len(md_match.group(1)) == 1:
                inferred_title = heading_text
            if buffer:
                _flush_buffer(current_section_num, current_heading)
                current_section_num += 1
            current_heading = heading_text[:280]
            section_headings.append((current_section_num, heading_text))
            buffer.append(heading_text)
        elif _is_likely_heading(stripped):
            if not inferred_title and not section_headings:
                inferred_title = stripped
            if buffer:
                _flush_buffer(current_section_num, current_heading)
                current_section_num += 1
            current_heading = stripped[:280]
            section_headings.append((current_section_num, stripped))
            buffer.append(stripped)
        else:
            buffer.append(line)

    _flush_buffer(current_section_num, current_heading)

    if not chunks:
        raise DocumentExtractionError("Syllabus text file contains no extractable sections.")

    title = inferred_title or fallback_title
    headings, chapters, topics = _topics_from_headings(
        section_headings,
        current_section_num,
        title,
    )
    return ExtractedDocumentResult(
        title=title[:280],
        page_count=current_section_num,
        ocr_used=False,
        headings=headings,
        chapters=chapters,
        topics=topics,
        chunks=chunks,
        warnings=[],
    )


def extract_document_content(file_path: Path, extension: str, fallback_title: str) -> ExtractedDocumentResult:
    """Dispatch document extraction by validated file extension."""
    ext = extension.lower()
    if ext == ".pdf":
        return extract_pdf(file_path, fallback_title)
    if ext == ".pptx":
        return extract_pptx(file_path, fallback_title)
    if ext in (".txt", ".md"):
        return extract_text_syllabus(file_path, fallback_title)
    raise DocumentExtractionError(f"Unsupported file extension '{ext}'.")
