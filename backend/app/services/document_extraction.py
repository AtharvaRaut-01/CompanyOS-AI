from __future__ import annotations

import codecs
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from docx import Document as WordDocument
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader


ExtractionStatus = Literal["complete", "needs_ocr"]

_TXT_NUMBERED_HEADING = re.compile(
    r"^\d+(?:\.\d+)+\s+[A-Z][\w’'&/-]*"
    r"(?:\s+(?:and|or|of|the|for|to|in|on|with|at|by|from|a|an|"
    r"[A-Z][\w’'&/-]*))*$"
)
_TXT_SECTION_HEADING = re.compile(
    r"^(?i:SECTION)\s+\d+(?:\.\d+)*\s*[:.\-–—]\s*[A-Z][^\n.!?]*[A-Za-z0-9)]$"
)


class DocumentExtractionError(Exception):
    def __init__(
        self,
        code: str,
        safe_message: str,
        *,
        retriable: bool = False,
    ) -> None:
        super().__init__(safe_message)
        self.code = code
        self.safe_message = safe_message
        self.retriable = retriable


@dataclass(frozen=True)
class ExtractedLocation:
    text: str
    page_number: int | None = None
    paragraph_number: int | None = None
    heading: str | None = None
    structural_metadata: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ExtractionResult:
    text: str
    locations: tuple[ExtractedLocation, ...]
    status: ExtractionStatus
    error_code: str | None = None
    error_message: str | None = None


def validate_document_container(path: Path, file_type: str) -> None:
    if file_type == "pdf":
        _validate_pdf_container(path)
    elif file_type == "docx":
        _validate_docx_container(path)
    elif file_type == "txt":
        _validate_utf8(path)
    else:
        raise DocumentExtractionError(
            "unsupported_type",
            "Only PDF, DOCX, and TXT files are supported.",
        )


def extract_document(path: Path, file_type: str) -> ExtractionResult:
    if file_type == "pdf":
        return _extract_pdf(path)
    if file_type == "docx":
        return _extract_docx(path)
    if file_type == "txt":
        return _extract_txt(path)
    raise DocumentExtractionError(
        "unsupported_type",
        "Only PDF, DOCX, and TXT files are supported.",
    )


def _validate_pdf_container(path: Path) -> None:
    try:
        with path.open("rb") as source:
            if source.read(5) != b"%PDF-":
                raise DocumentExtractionError("invalid_pdf", "The PDF file is malformed.")
        reader = PdfReader(str(path), strict=True)
        if reader.is_encrypted:
            raise DocumentExtractionError(
                "encrypted_pdf",
                "Password-protected PDF files are not supported.",
            )
        if not reader.pages:
            raise DocumentExtractionError("empty_pdf", "The PDF contains no pages.")
    except DocumentExtractionError:
        raise
    except Exception as error:
        raise DocumentExtractionError(
            "invalid_pdf",
            "The PDF file is malformed or cannot be read.",
        ) from error


def _validate_docx_container(path: Path) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if (
                len(entries) > 10_000
                or sum(entry.file_size for entry in entries) > 50 * 1024 * 1024
                or any(
                    entry.file_size > 20 * 1024 * 1024
                    or (
                        entry.compress_size > 0
                        and entry.file_size > entry.compress_size * 200
                    )
                    for entry in entries
                )
                or "[Content_Types].xml" not in archive.namelist()
                or "word/document.xml" not in archive.namelist()
                or archive.testzip() is not None
            ):
                raise DocumentExtractionError(
                    "invalid_docx",
                    "The DOCX file is malformed or exceeds safe extraction limits.",
                )
        WordDocument(str(path))
    except DocumentExtractionError:
        raise
    except Exception as error:
        raise DocumentExtractionError(
            "invalid_docx",
            "The DOCX file is malformed or cannot be read.",
        ) from error


def _validate_utf8(path: Path) -> None:
    decoder = codecs.getincrementaldecoder("utf-8-sig")("strict")
    try:
        with path.open("rb") as source:
            while block := source.read(64 * 1024):
                decoder.decode(block)
            decoder.decode(b"", final=True)
    except UnicodeDecodeError as error:
        raise DocumentExtractionError(
            "invalid_encoding",
            "TXT files must use UTF-8 encoding.",
        ) from error


def _extract_pdf(path: Path) -> ExtractionResult:
    _validate_pdf_container(path)
    try:
        reader = PdfReader(str(path), strict=True)
        locations: list[ExtractedLocation] = []
        has_pages_without_text = False
        for page_number, page in enumerate(reader.pages, start=1):
            page_text = (page.extract_text() or "").strip()
            if not page_text:
                has_pages_without_text = True
                continue
            locations.append(
                ExtractedLocation(text=page_text, page_number=page_number)
            )
    except Exception as error:
        raise DocumentExtractionError(
            "invalid_pdf",
            "Text could not be extracted from the PDF.",
        ) from error

    if not locations or has_pages_without_text:
        return ExtractionResult(
            text="\n\n".join(location.text for location in locations),
            locations=tuple(locations),
            status="needs_ocr",
            error_code="needs_ocr",
            error_message="This PDF contains pages with no extractable text and requires OCR.",
        )
    return ExtractionResult(
        text="\n\n".join(location.text for location in locations),
        locations=tuple(locations),
        status="complete",
    )


def _extract_docx(path: Path) -> ExtractionResult:
    _validate_docx_container(path)
    try:
        document = WordDocument(str(path))
        locations: list[ExtractedLocation] = []
        current_heading: str | None = None
        paragraph_number = 0

        for element in document.element.body.iterchildren():
            if isinstance(element, CT_P):
                paragraph_number += 1
                paragraph = Paragraph(element, document)
                paragraph_text = paragraph.text.strip()
                if not paragraph_text:
                    continue
                if paragraph.style.name.startswith(("Heading", "Title", "Subtitle")):
                    current_heading = paragraph_text
                locations.append(
                    ExtractedLocation(
                        text=paragraph_text,
                        paragraph_number=paragraph_number,
                        heading=(
                            paragraph_text
                            if paragraph.style.name.startswith(
                                ("Heading", "Title", "Subtitle")
                            )
                            else current_heading
                        ),
                        structural_metadata={"kind": "paragraph"},
                    )
                )
            elif isinstance(element, CT_Tbl):
                paragraph_number += 1
                table = Table(element, document)
                for row_number, row in enumerate(table.rows, start=1):
                    cells = [" ".join(cell.text.split()) for cell in row.cells]
                    row_text = " | ".join(cell for cell in cells if cell)
                    if row_text:
                        locations.append(
                            ExtractedLocation(
                                text=row_text,
                                paragraph_number=paragraph_number,
                                heading=current_heading,
                                structural_metadata={
                                    "kind": "table_row",
                                    "row": row_number,
                                },
                            )
                        )
    except Exception as error:
        raise DocumentExtractionError(
            "invalid_docx",
            "Text could not be extracted from the DOCX file.",
        ) from error

    text = "\n\n".join(location.text for location in locations)
    if not text.strip():
        raise DocumentExtractionError("empty_document", "The DOCX file contains no usable text.")
    return ExtractionResult(text=text, locations=tuple(locations), status="complete")


def _extract_txt(path: Path) -> ExtractionResult:
    _validate_utf8(path)
    try:
        content = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except OSError as error:
        raise DocumentExtractionError(
            "storage_unavailable",
            "The stored document could not be read.",
            retriable=True,
        ) from error

    paragraphs = [
        paragraph.strip()
        for paragraph in re.split(r"\n[ \t]*\n+", content)
        if paragraph.strip()
    ]
    if not paragraphs:
        raise DocumentExtractionError("empty_document", "The TXT file contains no usable text.")

    locations: list[ExtractedLocation] = []
    current_heading: str | None = None
    for index, paragraph in enumerate(paragraphs, start=1):
        if _is_txt_heading(paragraph):
            current_heading = paragraph
        locations.append(
            ExtractedLocation(
                text=paragraph,
                paragraph_number=index,
                heading=current_heading,
            )
        )
    return ExtractionResult(
        text="\n\n".join(location.text for location in locations),
        locations=tuple(locations),
        status="complete",
    )


def _is_txt_heading(text: str) -> bool:
    return bool(
        _TXT_SECTION_HEADING.fullmatch(text)
        or _TXT_NUMBERED_HEADING.fullmatch(text)
    )
