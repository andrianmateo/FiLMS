"""Pull plain text out of uploaded PDF, DOCX and PPTX modules."""
import os
import re

from django.conf import settings


class ExtractionError(Exception):
    """Raised with a message that is safe to show to the person who uploaded the file."""


def _clean(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _pdf(path):
    import pymupdf

    parts = []
    try:
        with pymupdf.open(path) as doc:
            if doc.needs_pass:
                raise ExtractionError("This PDF is password protected. Remove the password and upload it again.")
            for page in doc:
                parts.append(page.get_text("text"))
    except ExtractionError:
        raise
    except Exception as exc:  # corrupt file
        raise ExtractionError("This PDF could not be read. It may be damaged.") from exc
    return "\n\n".join(parts)


def _docx(path):
    import docx

    try:
        document = docx.Document(path)
    except Exception as exc:
        raise ExtractionError("This Word file could not be read. It may be damaged or not a .docx file.") from exc
    parts = [p.text for p in document.paragraphs if p.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def _pptx(path):
    from pptx import Presentation

    try:
        presentation = Presentation(path)
    except Exception as exc:
        raise ExtractionError("This PowerPoint file could not be read. It may be damaged or not a .pptx file.") from exc
    parts = []
    for number, slide in enumerate(presentation.slides, start=1):
        lines = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                text = "\n".join(p.text for p in shape.text_frame.paragraphs if p.text.strip())
                if text.strip():
                    lines.append(text)
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    cells = [c.text.strip() for c in row.cells if c.text.strip()]
                    if cells:
                        lines.append(" | ".join(cells))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                lines.append(notes)
        if lines:
            parts.append(f"Slide {number}\n" + "\n".join(lines))
    return "\n\n".join(parts)


EXTRACTORS = {".pdf": _pdf, ".docx": _docx, ".pptx": _pptx}


def extract_text(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext not in EXTRACTORS:
        raise ExtractionError("Only PDF, DOCX, and PPTX files are accepted.")
    text = _clean(EXTRACTORS[ext](path))
    if len(text) < settings.MIN_EXTRACTED_CHARS:
        raise ExtractionError(
            "No readable text was found in this file. If it is a scanned document or a set of images, "
            "FiLMS cannot read it. Upload a version that has selectable text."
        )
    return text
