"""
Aakaar Document Ingestion
=========================
Parses PDF, Word, Excel, and plain text documents.
Extracts clean structured text with section hierarchy preserved.

Uses Docling for PDF/Word — production-grade document AI.
Falls back to python-docx for Word if Docling unavailable.
"""

import os
import re
import logging
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)


# ── Document Types ────────────────────────────────────────────

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".doc", ".txt", ".md", ".xlsx", ".csv"}


@dataclass
class ParsedSection:
    """A section extracted from the document."""
    heading:    str
    content:    str
    level:      int   # heading level 1-6
    page:       int   # page number (0 if unknown)
    char_start: int   # character position in full text


@dataclass
class ParsedDocument:
    """Complete parsed document ready for requirement extraction."""
    filename:        str
    full_text:       str
    sections:        list[ParsedSection]
    total_pages:     int
    word_count:      int
    doc_type:        str                      # PDF / WORD / TEXT / EXCEL
    parse_method:    str                      # docling / python-docx / plain
    tables:          list[dict] = field(default_factory=list)
    metadata:        dict       = field(default_factory=dict)

    def is_sufficient(self) -> tuple[bool, str]:
        """
        Check if document has enough content for extraction.
        Returns (ok, reason).
        """
        if self.word_count < 50:
            return False, f"Document too short ({self.word_count} words). Minimum 50 required."
        if not self.full_text.strip():
            return False, "Document appears to be empty."
        # Check for functional content
        functional_keywords = [
            "shall", "should", "must", "will", "system",
            "user", "application", "feature", "requirement",
            "function", "display", "allow", "provide", "support"
        ]
        text_lower = self.full_text.lower()
        found = sum(1 for kw in functional_keywords if kw in text_lower)
        if found < 3:
            return False, (
                f"Document does not appear to contain requirements "
                f"(only {found} requirement keywords found)."
            )
        return True, "OK"


# ── Main Parser ───────────────────────────────────────────────

class DocumentParser:
    """
    Parses documents into structured text.
    Tries Docling first (best quality), falls back gracefully.
    """

    def parse(self, file_path: str) -> ParsedDocument:
        """
        Parse a document file into structured text.

        Args:
            file_path: Path to the document file

        Returns:
            ParsedDocument with full text and sections

        Raises:
            ValueError: If file type not supported or file unreadable
            FileNotFoundError: If file does not exist
        """
        path = Path(file_path)

        if not path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        ext = path.suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"Unsupported file type: {ext}. "
                f"Supported: {', '.join(SUPPORTED_EXTENSIONS)}"
            )

        # Check file size
        size_mb = path.stat().st_size / (1024 * 1024)
        if size_mb > 50:
            raise ValueError(
                f"File too large: {size_mb:.1f}MB. Maximum 50MB."
            )

        logger.info(f"Parsing document: {path.name} ({size_mb:.2f}MB)")

        if ext == ".pdf":
            return self._parse_pdf(path)
        elif ext in (".docx", ".doc"):
            return self._parse_word(path)
        elif ext in (".txt", ".md"):
            return self._parse_text(path)
        elif ext in (".xlsx", ".csv"):
            return self._parse_spreadsheet(path)
        else:
            raise ValueError(f"No parser for extension: {ext}")

    # ── PDF Parser ────────────────────────────────────────────

    def _parse_pdf(self, path: Path) -> ParsedDocument:
        """Parse PDF using Docling. Falls back to PyPDF2."""
        # Try Docling first — best quality
        try:
            return self._parse_pdf_docling(path)
        except ImportError:
            logger.warning("Docling not installed — falling back to PyPDF2")
        except Exception as e:
            logger.warning(f"Docling failed: {e} — falling back to PyPDF2")

        # Fallback to PyPDF2
        try:
            return self._parse_pdf_pypdf2(path)
        except ImportError:
            raise ImportError(
                "No PDF parser available. Install: pip install docling OR pip install PyPDF2"
            )

    def _parse_pdf_docling(self, path: Path) -> ParsedDocument:
        """Parse PDF using Docling — production quality."""
        from docling.document_converter import DocumentConverter

        converter = DocumentConverter()
        result    = converter.convert(str(path))
        doc       = result.document

        # Extract full text
        full_text = doc.export_to_markdown()

        # Extract sections from markdown structure
        sections  = self._extract_sections_from_markdown(full_text)

        # Extract tables
        tables = []
        for table in getattr(doc, "tables", []):
            try:
                tables.append({
                    "caption": str(getattr(table, "caption", "")),
                    "data":    str(table),
                })
            except Exception:
                pass

        word_count = len(full_text.split())
        pages      = getattr(doc, "num_pages", 0) or len(full_text) // 3000 + 1

        logger.info(
            f"Docling parsed {path.name}: "
            f"{word_count} words, {len(sections)} sections, {pages} pages"
        )

        return ParsedDocument(
            filename     = path.name,
            full_text    = full_text,
            sections     = sections,
            total_pages  = pages,
            word_count   = word_count,
            doc_type     = "PDF",
            parse_method = "docling",
            tables       = tables,
        )

    def _parse_pdf_pypdf2(self, path: Path) -> ParsedDocument:
        """Parse PDF using PyPDF2 — fallback."""
        import PyPDF2

        pages_text = []
        with open(path, "rb") as f:
            reader = PyPDF2.PdfReader(f)
            for page in reader.pages:
                text = page.extract_text()
                if text:
                    pages_text.append(text)

        full_text  = "\n\n".join(pages_text)
        sections   = self._extract_sections_from_text(full_text)
        word_count = len(full_text.split())

        logger.info(
            f"PyPDF2 parsed {path.name}: "
            f"{word_count} words, {len(pages_text)} pages"
        )

        return ParsedDocument(
            filename     = path.name,
            full_text    = full_text,
            sections     = sections,
            total_pages  = len(pages_text),
            word_count   = word_count,
            doc_type     = "PDF",
            parse_method = "pypdf2",
        )

    # ── Word Parser ───────────────────────────────────────────

    def _parse_word(self, path: Path) -> ParsedDocument:
        """Parse Word document using python-docx."""
        try:
            import docx as python_docx
        except ImportError:
            raise ImportError(
                "python-docx not installed. Run: pip install python-docx"
            )

        doc        = python_docx.Document(str(path))
        paragraphs = []
        sections   = []
        char_pos   = 0

        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue

            # Detect heading level from style
            style_name = para.style.name.lower()
            level      = 0
            for i in range(1, 7):
                if f"heading {i}" in style_name:
                    level = i
                    break

            if level > 0:
                sections.append(ParsedSection(
                    heading    = text,
                    content    = "",
                    level      = level,
                    page       = 0,
                    char_start = char_pos,
                ))
            elif sections:
                # Add content to last section
                sections[-1].content += text + "\n"

            paragraphs.append(text)
            char_pos += len(text) + 1

        # Extract tables
        tables = []
        for table in doc.tables:
            rows = []
            for row in table.rows:
                rows.append([cell.text.strip() for cell in row.cells])
            tables.append({"rows": rows})

        full_text  = "\n".join(paragraphs)
        word_count = len(full_text.split())

        logger.info(
            f"python-docx parsed {path.name}: "
            f"{word_count} words, {len(sections)} sections"
        )

        return ParsedDocument(
            filename     = path.name,
            full_text    = full_text,
            sections     = sections,
            total_pages  = 0,
            word_count   = word_count,
            doc_type     = "WORD",
            parse_method = "python-docx",
            tables       = tables,
        )

    # ── Plain Text Parser ─────────────────────────────────────

    def _parse_text(self, path: Path) -> ParsedDocument:
        """Parse plain text or markdown."""
        encodings = ["utf-8", "utf-8-sig", "latin-1", "cp1252"]
        text      = None

        for enc in encodings:
            try:
                text = path.read_text(encoding=enc)
                break
            except UnicodeDecodeError:
                continue

        if text is None:
            raise ValueError(f"Cannot decode {path.name} — try UTF-8 encoding")

        sections   = self._extract_sections_from_markdown(text)
        word_count = len(text.split())

        return ParsedDocument(
            filename     = path.name,
            full_text    = text,
            sections     = sections,
            total_pages  = max(1, len(text) // 3000),
            word_count   = word_count,
            doc_type     = "TEXT",
            parse_method = "plain",
        )

    # ── Spreadsheet Parser ────────────────────────────────────

    def _parse_spreadsheet(self, path: Path) -> ParsedDocument:
        """Parse Excel or CSV — treats rows as requirements."""
        try:
            import openpyxl
        except ImportError:
            raise ImportError(
                "openpyxl not installed. Run: pip install openpyxl"
            )

        wb    = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        rows  = []
        tables = []

        for sheet in wb.worksheets:
            sheet_rows = []
            for row in sheet.iter_rows(values_only=True):
                clean = [str(cell).strip() if cell is not None else "" for cell in row]
                if any(clean):
                    sheet_rows.append(clean)
                    rows.append(" | ".join(clean))
            if sheet_rows:
                tables.append({"sheet": sheet.title, "rows": sheet_rows})

        full_text  = "\n".join(rows)
        word_count = len(full_text.split())

        return ParsedDocument(
            filename     = path.name,
            full_text    = full_text,
            sections     = [ParsedSection(
                heading    = "Requirements",
                content    = full_text,
                level      = 1,
                page       = 0,
                char_start = 0,
            )],
            total_pages  = 1,
            word_count   = word_count,
            doc_type     = "EXCEL",
            parse_method = "openpyxl",
            tables       = tables,
        )

    # ── Section Extractors ────────────────────────────────────

    def _extract_sections_from_markdown(self, text: str) -> list[ParsedSection]:
        """Extract sections from markdown-style headings."""
        sections   = []
        lines      = text.split("\n")
        char_pos   = 0
        current    = None

        for line in lines:
            # Detect markdown heading: # Heading, ## Heading, etc.
            match = re.match(r"^(#{1,6})\s+(.+)$", line.strip())
            if match:
                if current:
                    sections.append(current)
                level = len(match.group(1))
                current = ParsedSection(
                    heading    = match.group(2).strip(),
                    content    = "",
                    level      = level,
                    page       = char_pos // 3000 + 1,
                    char_start = char_pos,
                )
            elif current:
                current.content += line + "\n"

            char_pos += len(line) + 1

        if current:
            sections.append(current)

        # If no markdown headings found — try plain text sections
        if not sections:
            sections = self._extract_sections_from_text(text)

        return sections

    def _extract_sections_from_text(self, text: str) -> list[ParsedSection]:
        """
        Extract sections from plain text.
        Looks for ALL CAPS lines or numbered sections as headings.
        """
        sections  = []
        lines     = text.split("\n")
        char_pos  = 0
        current   = ParsedSection(
            heading    = "Document",
            content    = "",
            level      = 1,
            page       = 1,
            char_start = 0,
        )

        for line in lines:
            stripped = line.strip()

            # Detect section headers: numbered (1. Title) or ALL CAPS
            is_heading = bool(
                re.match(r"^\d+\.?\d*\s+[A-Z]", stripped) or
                (len(stripped) > 3 and stripped.isupper() and len(stripped) < 80) or
                re.match(r"^(Section|Chapter|Part)\s+\d+", stripped, re.IGNORECASE)
            )

            if is_heading and len(stripped) < 100:
                sections.append(current)
                current = ParsedSection(
                    heading    = stripped,
                    content    = "",
                    level      = 1,
                    page       = char_pos // 3000 + 1,
                    char_start = char_pos,
                )
            else:
                current.content += line + "\n"

            char_pos += len(line) + 1

        sections.append(current)

        # Remove empty first section if it has no content
        if sections and not sections[0].content.strip():
            sections = sections[1:]

        return sections or [ParsedSection(
            heading    = "Document Content",
            content    = text,
            level      = 1,
            page       = 1,
            char_start = 0,
        )]
