#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 1 — Document Parser
Reads and parses the client Business Requirements Document (BRD)
Supports PDF, DOCX, and TXT formats with validation and error handling.
"""

import os
import re
import logging
from typing import Dict, Any, Optional
from dataclasses import dataclass, field
from datetime import datetime

logger = logging.getLogger(__name__)


@dataclass
class DocumentMetadata:
    """Extracted document metadata"""

    file_name: str
    file_size_bytes: int
    format: str
    page_count: Optional[int] = None
    char_count: int = 0
    word_count: int = 0
    line_count: int = 0
    language_detected: Optional[str] = None
    has_tables: bool = False
    has_images: bool = False
    extraction_time_ms: float = 0.0
    parsed_at: datetime = field(default_factory=datetime.now)


@dataclass
class ParsedDocument:
    """Complete parsed document result"""

    content: str
    metadata: DocumentMetadata
    quality_score: float
    warnings: list = field(default_factory=list)
    errors: list = field(default_factory=list)


class DocumentValidationError(Exception):
    """Raised when document validation fails"""

    pass


class DocumentParserAgent:
    """
    Agent 1: Document Parser
    Responsible for reading and extracting text from BRD files.

    Production-grade implementation with:
    - Multiple format support (PDF, DOCX, TXT, MD)
    - Content validation and quality scoring
    - Comprehensive metadata extraction
    - Error recovery and detailed logging
    """

    MIN_CONTENT_LENGTH = 100
    MIN_WORD_COUNT = 50
    MAX_FILE_SIZE_MB = 50

    QUALITY_THRESHOLDS = {
        "excellent": 0.9,
        "good": 0.7,
        "acceptable": 0.5,
        "poor": 0.0,
    }

    def __init__(self, strict_validation: bool = False):
        self.strict_validation = strict_validation
        self.supported_formats = {".pdf", ".docx", ".txt", ".md", ".rtf"}
        self._converter = None
        # Docling is only initialized lazily when parse_document() is called.
        # parse_raw_text() does not need it, so we skip the slow initialization here.

    def _initialize_converter(self) -> None:
        """Initialize document converter with error handling"""
        try:
            from docling.document_converter import DocumentConverter

            self._converter = DocumentConverter()
            logger.info("Docling converter initialized successfully")
        except ImportError:
            logger.warning("Docling not installed, PDF/DOCX parsing will be limited")
            self._converter = None
        except Exception as e:
            logger.error(f"Failed to initialize docling converter: {e}")
            self._converter = None

    def _get_file_size(self, file_path: str) -> int:
        """Get file size in bytes"""
        return os.path.getsize(file_path)

    def _validate_file(self, file_path: str) -> None:
        """
        Validate file before processing.

        Raises:
            FileNotFoundError: If file doesn't exist
            DocumentValidationError: If file is invalid
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"BRD file not found: {file_path}")

        ext = os.path.splitext(file_path.lower())[1]
        if ext not in self.supported_formats:
            raise DocumentValidationError(
                f"Unsupported file format: {ext}. "
                f"Supported formats: {', '.join(self.supported_formats)}"
            )

        file_size = self._get_file_size(file_path)
        max_size_bytes = self.MAX_FILE_SIZE_MB * 1024 * 1024

        if file_size > max_size_bytes:
            raise DocumentValidationError(
                f"File too large: {file_size / (1024 * 1024):.1f}MB. "
                f"Maximum allowed: {self.MAX_FILE_SIZE_MB}MB"
            )

        if file_size == 0:
            raise DocumentValidationError("File is empty")

    def _count_content_metrics(self, content: str) -> Dict[str, int]:
        """Count words, characters, lines in content"""
        char_count = len(content)
        word_count = len(content.split())
        line_count = len(content.splitlines())
        return {
            "char_count": char_count,
            "word_count": word_count,
            "line_count": line_count,
        }

    def _detect_language(self, content: str) -> Optional[str]:
        """Simple language detection based on common patterns"""
        content_lower = content.lower()

        hindi_indicators = ["कृपया", "धन्यवाद", "प्रोजेक्ट", "आवश्यकता", "डिज़ाइन"]
        if any(word in content_lower for word in hindi_indicators):
            return "hi"

        english_indicators = ["project", "requirements", "design", "system", "client"]
        if any(word in content_lower for word in english_indicators):
            return "en"

        return None

    def _extract_with_docling(self, file_path: str) -> str:
        """Extract text using docling"""
        if not self._converter:
            raise RuntimeError("Docling converter not available")

        try:
            result = self._converter.convert(file_path)
            return result.document.export_to_markdown()
        except Exception as e:
            logger.error(f"Docling extraction failed: {e}")
            raise RuntimeError(f"Failed to parse document with docling: {e}")

    def _extract_text_file(self, file_path: str) -> str:
        """Extract text from plain text file"""
        encodings = ["utf-8", "utf-8-sig", "latin-1", "cp1252"]

        for encoding in encodings:
            try:
                with open(file_path, "r", encoding=encoding) as f:
                    return f.read()
            except UnicodeDecodeError:
                continue

        raise RuntimeError(f"Could not decode file with any supported encoding")

    def _parse_document(self, file_path: str) -> str:
        """Parse document based on format"""
        ext = os.path.splitext(file_path.lower())[1]

        if ext == ".txt" or ext == ".md":
            return self._extract_text_file(file_path)
        elif ext == ".rtf":
            return self._extract_text_file(file_path)
        elif ext in {".pdf", ".docx"}:
            return self._extract_with_docling(file_path)
        else:
            raise DocumentValidationError(f"Unhandled format: {ext}")

    def _calculate_quality_score(
        self, content: str, metadata: DocumentMetadata
    ) -> float:
        """
        Calculate content quality score based on multiple factors.

        Factors:
        - Length adequacy
        - Structure indicators (headings, lists)
        - Content density
        - Language consistency
        """
        score = 0.0
        factors = 0

        if metadata.word_count >= self.MIN_WORD_COUNT:
            score += 0.4
        factors += 1

        heading_pattern = r"^#{1,6}\s+.+|^\*{1,2}.+|^\d+\.\s+.+"
        headings = len(re.findall(heading_pattern, content, re.MULTILINE))
        if headings >= 5:
            score += 0.2
        elif headings >= 2:
            score += 0.1
        factors += 1

        list_pattern = r"^\s*[-*•]\s+|^\s*\d+\.\s+"
        list_items = len(re.findall(list_pattern, content, re.MULTILINE))
        if list_items >= 10:
            score += 0.2
        elif list_items >= 3:
            score += 0.1
        factors += 1

        avg_line_length = metadata.char_count / max(metadata.line_count, 1)
        if 40 <= avg_line_length <= 120:
            score += 0.2
        factors += 1

        if metadata.language_detected:
            score += 0.1
        factors += 1

        return score / factors if factors > 0 else 0.0

    def parse_document(self, file_path: str) -> ParsedDocument:
        """
        Parse the BRD file and return extracted text with metadata.

        Args:
            file_path: Path to the BRD file

        Returns:
            ParsedDocument with content and metadata

        Raises:
            FileNotFoundError: If the file doesn't exist
            DocumentValidationError: If the file format is invalid
            RuntimeError: If parsing fails
        """
        # Initialize Docling lazily — only when we actually need to parse a file
        if self._converter is None:
            self._initialize_converter()

        import time

        start_time = time.time()

        errors = []
        warnings = []

        try:
            self._validate_file(file_path)
        except (FileNotFoundError, DocumentValidationError) as e:
            logger.error(f"Document validation failed: {e}")
            raise

        ext = os.path.splitext(file_path.lower())[1]

        try:
            content = self._parse_document(file_path)
        except Exception as e:
            logger.error(f"Document parsing failed: {e}")
            errors.append(str(e))
            raise RuntimeError(f"Failed to parse document: {e}")

        metrics = self._count_content_metrics(content)
        language = self._detect_language(content)

        metadata = DocumentMetadata(
            file_name=os.path.basename(file_path),
            file_size_bytes=self._get_file_size(file_path),
            format=ext,
            char_count=metrics["char_count"],
            word_count=metrics["word_count"],
            line_count=metrics["line_count"],
            language_detected=language,
            extraction_time_ms=(time.time() - start_time) * 1000,
        )

        quality_score = self._calculate_quality_score(content, metadata)

        if metadata.word_count < self.MIN_WORD_COUNT:
            warnings.append(
                f"Document has fewer than {self.MIN_WORD_COUNT} words. "
                "This may indicate incomplete extraction."
            )

        if quality_score < self.QUALITY_THRESHOLDS["acceptable"]:
            warnings.append(
                f"Quality score ({quality_score:.2f}) is below acceptable threshold. "
                "Manual review recommended."
            )

        if self.strict_validation and warnings:
            for warning in warnings:
                logger.warning(warning)

        logger.info(
            f"Document parsed successfully: {metadata.word_count} words, "
            f"quality score: {quality_score:.2f}"
        )

        return ParsedDocument(
            content=content,
            metadata=metadata,
            quality_score=quality_score,
            warnings=warnings,
            errors=errors,
        )

    def parse_raw_text(
        self, text: str, source_name: str = "raw_input"
    ) -> ParsedDocument:
        """
        Parse raw text input (for when BRD is already extracted).

        Args:
            text: Raw text content
            source_name: Name identifier for the source

        Returns:
            ParsedDocument with content and metadata
        """
        import time

        start_time = time.time()

        if not text or not text.strip():
            raise ValueError("Empty text provided")

        metrics = self._count_content_metrics(text)
        language = self._detect_language(text)

        metadata = DocumentMetadata(
            file_name=source_name,
            file_size_bytes=len(text.encode("utf-8")),
            format=".txt",
            char_count=metrics["char_count"],
            word_count=metrics["word_count"],
            line_count=metrics["line_count"],
            language_detected=language,
            extraction_time_ms=(time.time() - start_time) * 1000,
        )

        quality_score = self._calculate_quality_score(text, metadata)

        warnings = []
        if metadata.word_count < self.MIN_WORD_COUNT:
            warnings.append(f"Document has fewer than {self.MIN_WORD_COUNT} words")

        return ParsedDocument(
            content=text,
            metadata=metadata,
            quality_score=quality_score,
            warnings=warnings,
            errors=[],
        )

    def to_dict(self, parsed: ParsedDocument) -> Dict[str, Any]:
        """Convert ParsedDocument to dictionary"""
        return {
            "content": parsed.content,
            "metadata": {
                "file_name": parsed.metadata.file_name,
                "file_size_bytes": parsed.metadata.file_size_bytes,
                "format": parsed.metadata.format,
                "page_count": parsed.metadata.page_count,
                "char_count": parsed.metadata.char_count,
                "word_count": parsed.metadata.word_count,
                "line_count": parsed.metadata.line_count,
                "language_detected": parsed.metadata.language_detected,
                "has_tables": parsed.metadata.has_tables,
                "has_images": parsed.metadata.has_images,
                "extraction_time_ms": parsed.metadata.extraction_time_ms,
                "parsed_at": parsed.metadata.parsed_at.isoformat(),
            },
            "quality_score": parsed.quality_score,
            "warnings": parsed.warnings,
            "errors": parsed.errors,
        }


def parse_brd_file(file_path: str, return_dict: bool = False) -> Any:
    """
    Parse a BRD file.

    Args:
        file_path: Path to the BRD file
        return_dict: If True, return dict instead of ParsedDocument

    Returns:
        ParsedDocument or dict depending on return_dict flag
    """
    agent = DocumentParserAgent()
    result = agent.parse_document(file_path)

    if return_dict:
        return agent.to_dict(result)
    return result


if __name__ == "__main__":
    import sys

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    if len(sys.argv) > 1:
        file_path = sys.argv[1]
        try:
            result = parse_brd_file(file_path)
            print(f"✅ Successfully parsed: {result.metadata.file_name}")
            print(f"   Words: {result.metadata.word_count:,}")
            print(f"   Characters: {result.metadata.char_count:,}")
            print(f"   Lines: {result.metadata.line_count:,}")
            print(f"   Quality Score: {result.quality_score:.2f}")
            print(f"   Language: {result.metadata.language_detected or 'unknown'}")
            print(f"   Parse Time: {result.metadata.extraction_time_ms:.0f}ms")

            if result.warnings:
                print(f"\n⚠️  Warnings:")
                for w in result.warnings:
                    print(f"   - {w}")

            print(f"\n📄 First 500 characters:")
            print("-" * 40)
            print(result.content[:500])
        except Exception as e:
            print(f"❌ Error: {e}")
            sys.exit(1)
    else:
        print("Usage: python agent1_doc_parser.py <path_to_brd_file>")
        print("   Or: python agent1_doc_parser.py <path_to_brd_file> --dict")
