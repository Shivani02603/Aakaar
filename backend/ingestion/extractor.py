"""
Aakaar Requirements Extractor
==============================
Takes a ParsedDocument and extracts structured requirements.
Makes real LLM calls. Returns validated RTM.

Two-pass approach:
  Pass 1: Extract raw requirements from each section (parallel-ready)
  Pass 2: Cross-reference resolution + deduplication + validation
"""

import json
import logging
import uuid
from dataclasses import dataclass, field
from typing import Optional

from pydantic import BaseModel, Field, field_validator

from backend.ingestion.parser import ParsedDocument, ParsedSection
from router.llm_router import LLMRouter, TaskType, create_router

logger = logging.getLogger(__name__)


# ── Requirement Schema ────────────────────────────────────────

class Requirement(BaseModel):
    """A single validated requirement from the RTM."""

    req_id:               str
    original_text:        str
    normalised_text:      str
    priority:             str                       # MUST / SHOULD / COULD
    scope:                str = "IN_SCOPE"           # IN_SCOPE / PENDING
    complexity:           str = "M"                 # S / M / L / XL
    acceptance_criteria:  list[str]
    source_section:       str = ""
    source_page:          int = 0
    dependencies:         list[str] = Field(default_factory=list)
    ambiguity_flag:       bool = False
    ambiguity_reason:     str = ""

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, v: str) -> str:
        valid = {"MUST", "SHOULD", "COULD"}
        v = v.upper().strip()
        if v not in valid:
            return "SHOULD"   # safe default
        return v

    @field_validator("complexity")
    @classmethod
    def validate_complexity(cls, v: str) -> str:
        valid = {"S", "M", "L", "XL"}
        v = v.upper().strip()
        if v not in valid:
            return "M"
        return v

    @field_validator("scope")
    @classmethod
    def validate_scope(cls, v: str) -> str:
        valid = {"IN_SCOPE", "OUT_SCOPE", "PENDING", "DEFERRED"}
        v = v.upper().strip()
        if v not in valid:
            return "PENDING"
        return v


class RTM(BaseModel):
    """Requirements Traceability Matrix — the locked requirements set."""

    project_id:           str
    document_filename:    str
    requirements:         list[Requirement]
    total_extracted:      int
    in_scope_count:       int
    pending_count:        int
    extraction_model:     str
    warnings:             list[str] = Field(default_factory=list)

    def get_in_scope(self) -> list[Requirement]:
        return [r for r in self.requirements if r.scope == "IN_SCOPE"]

    def get_pending(self) -> list[Requirement]:
        return [r for r in self.requirements if r.scope == "PENDING"]

    def to_planner_input(self) -> list[dict]:
        """Format for Planner agent input."""
        return [r.model_dump() for r in self.get_in_scope()]


# ── Extractor ─────────────────────────────────────────────────

class RequirementsExtractor:
    """
    Extracts structured requirements from a ParsedDocument.
    Uses real LLM calls via the router.
    No hardcoded requirements. No dummy data.
    """

    EXTRACT_SYSTEM_PROMPT = """
You are a requirements analyst extracting software requirements
from a business requirements document.

Your job:
1. Read the document section carefully
2. Extract EVERY sentence that describes what a system should do
3. Ignore: company background, project history, glossary definitions,
   general descriptions, and non-functional context

A requirement is a sentence that:
- Describes system behaviour
- Uses words like: shall, should, must, will, allow, provide,
  display, calculate, store, validate, send, receive, process
- Can be tested — you can write a test that verifies it

OUTPUT FORMAT — return ONLY valid JSON:
{
  "requirements": [
    {
      "original_text": "exact text from document",
      "normalised_text": "The system SHALL [verb] [object] [condition]",
      "priority": "MUST | SHOULD | COULD",
      "complexity": "S | M | L | XL",
      "acceptance_criteria": [
        "specific testable criterion 1",
        "specific testable criterion 2"
      ],
      "ambiguous": false,
      "ambiguity_reason": ""
    }
  ]
}

COMPLEXITY GUIDE:
  S  = simple CRUD, basic display, single validation
  M  = moderate logic, multiple conditions, basic integration
  L  = complex business logic, multiple system interactions
  XL = real-time processing, complex algorithms, critical integrations

PRIORITY GUIDE:
  MUST   = core functionality, system fails without it
  SHOULD = important but system works without it
  COULD  = nice to have, low priority

Return ONLY the JSON. No preamble. No explanation.
If no requirements found in this section, return: {"requirements": []}
"""

    CROSS_REFERENCE_PROMPT = """
You are a senior requirements analyst reviewing an extracted set of requirements.

Tasks:
1. Remove exact duplicates (keep the better-written one)
2. Merge near-duplicates that describe the same behaviour
3. Resolve cross-references: if a requirement says "as described in section 3"
   and you can resolve it from context — do so. Otherwise flag as PENDING.
4. Flag requirements that are vague and cannot be implemented without
   clarification — mark ambiguous=true with a specific reason
5. Assign correct complexity based on the full context of all requirements

Return the cleaned, deduplicated, cross-referenced requirements
in the same JSON format.

IMPORTANT: Do NOT add requirements that are not in the input.
Only clean, deduplicate, and resolve what is already there.

Return ONLY valid JSON: {"requirements": [...]}
"""

    def __init__(self, router: LLMRouter):
        self.router = router

    def extract(
        self,
        document:   ParsedDocument,
        project_id: str,
    ) -> RTM:
        """
        Extract all requirements from a parsed document.

        Args:
            document:   ParsedDocument from the parser
            project_id: Project identifier for req IDs

        Returns:
            RTM with all extracted requirements
        """
        ok, reason = document.is_sufficient()
        if not ok:
            raise ValueError(f"Document insufficient for extraction: {reason}")

        logger.info(
            f"[{project_id}] Extracting requirements from "
            f"{document.filename} ({len(document.sections)} sections)"
        )

        # Pass 1: Extract from each section
        all_raw = self._extract_from_sections(document, project_id)

        if not all_raw:
            raise ValueError(
                f"No requirements found in {document.filename}. "
                f"Ensure the document contains system behaviour descriptions."
            )

        logger.info(
            f"[{project_id}] Pass 1 complete: {len(all_raw)} raw requirements"
        )

        # Pass 2: Cross-reference resolution + deduplication
        cleaned = self._cross_reference_pass(all_raw, project_id)

        logger.info(
            f"[{project_id}] Pass 2 complete: {len(cleaned)} cleaned requirements"
        )

        # Assign REQ-IDs and build RTM
        requirements = self._build_rtm_entries(cleaned, document, project_id)
        warnings     = self._generate_warnings(requirements)

        rtm = RTM(
            project_id          = project_id,
            document_filename   = document.filename,
            requirements        = requirements,
            total_extracted     = len(requirements),
            in_scope_count      = sum(1 for r in requirements if r.scope == "IN_SCOPE"),
            pending_count       = sum(1 for r in requirements if r.scope == "PENDING"),
            extraction_model    = self.router.cost.calls[-1]["model"] if self.router.cost.calls else "unknown",
            warnings            = warnings,
        )

        logger.info(
            f"[{project_id}] RTM complete: "
            f"{rtm.total_extracted} total, "
            f"{rtm.in_scope_count} in-scope, "
            f"{rtm.pending_count} pending"
        )

        return rtm

    def _extract_from_sections(
        self,
        document:   ParsedDocument,
        project_id: str,
    ) -> list[dict]:
        """
        Extract requirements from each section.
        Returns flat list of raw requirement dicts.
        """
        all_requirements = []

        # Process sections — skip if too short
        sections_to_process = [
            s for s in document.sections
            if len(s.content.split()) >= 20
        ]

        # If no sections with enough content — use full text
        if not sections_to_process:
            sections_to_process = [
                s for s in document.sections
                if s.content.strip()
            ]

        if not sections_to_process and document.full_text:
            # Last resort: process full text as one chunk
            sections_to_process = [
                ParsedSection(
                    heading    = "Full Document",
                    content    = document.full_text,
                    level      = 1,
                    page       = 1,
                    char_start = 0,
                )
            ]

        for section in sections_to_process:
            try:
                section_reqs = self._extract_from_section(
                    section, project_id
                )
                for req in section_reqs:
                    req["source_section"] = section.heading
                    req["source_page"]    = section.page
                all_requirements.extend(section_reqs)

            except Exception as e:
                logger.warning(
                    f"[{project_id}] Failed to extract from section "
                    f"'{section.heading}': {e}"
                )
                continue

        return all_requirements

    def _extract_from_section(
        self,
        section:    ParsedSection,
        project_id: str,
    ) -> list[dict]:
        """Extract requirements from a single section."""
        content = f"{section.heading}\n\n{section.content}"

        # Fast local relevance check — skip LLM gate which is too aggressive
        # for plain text documents. Any section with functional keywords passes.
        FUNCTIONAL_KW = {
            "shall", "should", "must", "will", "allow", "provide",
            "display", "calculate", "store", "validate", "send",
            "receive", "process", "support", "enable", "require",
            "implement", "generate", "create", "update", "delete",
            "authenticate", "authorize", "notify", "track", "manage",
            "user", "system", "application", "feature", "function",
            "requirement", "login", "register", "upload", "download",
        }
        words_lower = set(content.lower().split())
        has_keywords = bool(words_lower & FUNCTIONAL_KW)
        word_count = len(content.split())

        if word_count < 10 or not has_keywords:
            return []

        # Extract requirements from this section
        try:
            parsed, _ = self.router.complete_json(
                task_type = TaskType.EXTRACT_REQUIREMENTS,
                messages  = [
                    {
                        "role":    "system",
                        "content": self.EXTRACT_SYSTEM_PROMPT,
                    },
                    {
                        "role":    "user",
                        "content": (
                            f"Extract requirements from this section:\n\n"
                            f"SECTION: {section.heading}\n\n"
                            f"{section.content}"
                        ),
                    }
                ],
                max_tokens  = 2000,
                temperature = 0.1,
            )
            return parsed.get("requirements", [])

        except ValueError as e:
            logger.warning(
                f"[{project_id}] Extraction failed for '{section.heading}': {e}"
            )
            return []

    def _cross_reference_pass(
        self,
        raw_requirements: list[dict],
        project_id:       str,
    ) -> list[dict]:
        """
        Pass 2: Remove duplicates, resolve references, flag ambiguities.
        Only runs if there are enough requirements to warrant it.
        """
        if len(raw_requirements) < 3:
            return raw_requirements

        # Process in chunks if too many (LLM context limit)
        if len(raw_requirements) > 40:
            # Split into chunks of 40 and process separately
            chunks  = [raw_requirements[i:i+40] for i in range(0, len(raw_requirements), 40)]
            cleaned = []
            for chunk in chunks:
                cleaned.extend(self._cross_reference_chunk(chunk, project_id))
            return cleaned

        return self._cross_reference_chunk(raw_requirements, project_id)

    def _cross_reference_chunk(
        self,
        requirements: list[dict],
        project_id:   str,
    ) -> list[dict]:
        """Cross-reference a chunk of requirements."""
        try:
            parsed, _ = self.router.complete_json(
                task_type = TaskType.NORMALISE_TEXT,
                messages  = [
                    {
                        "role":    "system",
                        "content": self.CROSS_REFERENCE_PROMPT,
                    },
                    {
                        "role":    "user",
                        "content": (
                            f"Clean and deduplicate these requirements:\n\n"
                            f"{json.dumps(requirements, indent=2)}"
                        ),
                    }
                ],
                max_tokens  = 3000,
                temperature = 0.1,
            )
            return parsed.get("requirements", requirements)

        except (ValueError, Exception) as e:
            logger.warning(
                f"[{project_id}] Cross-reference pass failed: {e} "
                f"— using raw requirements"
            )
            return requirements

    def _build_rtm_entries(
        self,
        raw_requirements: list[dict],
        document:         ParsedDocument,
        project_id:       str,
    ) -> list[Requirement]:
        """
        Convert raw dicts to validated Requirement objects.
        Assigns REQ-IDs. Validates all fields.
        """
        requirements = []
        req_num      = 1

        for raw in raw_requirements:
            original_text = raw.get("original_text", "").strip()
            normalised    = raw.get("normalised_text", "").strip()

            if not original_text or not normalised:
                continue

            # Generate REQ-ID
            prefix = self._get_req_prefix(raw)
            req_id = f"{prefix}-{req_num:03d}"
            req_num += 1

            # Build acceptance criteria
            criteria = raw.get("acceptance_criteria", [])
            if not criteria:
                # Generate basic criterion from normalised text
                criteria = [f"The system implements: {normalised}"]

            # Determine scope
            ambiguous = raw.get("ambiguous", False)
            scope     = "PENDING" if ambiguous else "IN_SCOPE"

            try:
                req = Requirement(
                    req_id              = req_id,
                    original_text       = original_text,
                    normalised_text     = normalised,
                    priority            = raw.get("priority", "SHOULD"),
                    scope               = scope,
                    complexity          = raw.get("complexity", "M"),
                    acceptance_criteria = criteria,
                    source_section      = raw.get("source_section", ""),
                    source_page         = raw.get("source_page", 0),
                    ambiguity_flag      = ambiguous,
                    ambiguity_reason    = raw.get("ambiguity_reason", ""),
                )
                requirements.append(req)

            except Exception as e:
                logger.warning(f"Invalid requirement skipped: {e} — raw: {raw}")
                continue

        return requirements

    def _get_req_prefix(self, raw: dict) -> str:
        """Determine REQ prefix from requirement content."""
        text = (raw.get("original_text", "") + raw.get("normalised_text", "")).lower()

        nfr_keywords = [
            "performance", "security", "availability", "reliability",
            "scalability", "maintainability", "usability", "response time",
            "concurrent", "uptime", "encrypt", "audit", "compliance"
        ]
        if any(kw in text for kw in nfr_keywords):
            return "REQ-NFR"

        return "REQ-F"

    def _generate_warnings(self, requirements: list[Requirement]) -> list[str]:
        """Generate warnings about requirement quality."""
        warnings = []

        if not requirements:
            warnings.append("No requirements extracted — check document format")
            return warnings

        no_criteria = [r for r in requirements if not r.acceptance_criteria]
        if no_criteria:
            warnings.append(
                f"{len(no_criteria)} requirements have no acceptance criteria — "
                f"review before planning"
            )

        pending = [r for r in requirements if r.scope == "PENDING"]
        if pending:
            warnings.append(
                f"{len(pending)} requirements are ambiguous and need clarification "
                f"before they can be implemented"
            )

        musts = [r for r in requirements if r.priority == "MUST"]
        if len(musts) == 0:
            warnings.append(
                "No MUST requirements found — verify priority assignments"
            )

        return warnings
