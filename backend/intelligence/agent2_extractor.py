#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 2 — Requirements Extractor
Full-context, chunked sequential extraction based on the proven notebook approach.

Key design principles (from full_context_hil_brd_to_wbs_FINAL_v2):
  - Extract ONLY what is explicitly stated in the BRD (never invent)
  - Every requirement cites its source section with exact BRD language
  - Standard IDs: FR-001 (functional), NFR-001 (non-functional),
                   CON-001 (constraints), INT-001 (integrations), GAP-001 (gaps)
  - Five sequential chunks, each receiving the full BRD + all prior chunks
  - Primary model: NVIDIA Nemotron Super 120B (1M context, free)
  - Fallback: Groq Llama 3.3 70B
"""

import re
import json
import logging
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field, asdict
from datetime import datetime

from backend.core.llm_client import llm_client, LLMResponse
from backend.core.llm_vault import llm_vault

logger = logging.getLogger(__name__)

NVIDIA_MODEL = "nvidia/nemotron-3-super-120b-a12b"
FALLBACK_MODEL = "groq/llama-3.3-70b-versatile"

# ── Shared system prompt ──────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are a principal business analyst with 15+ years of experience.

ABSOLUTE RULES:
1. Extract ONLY what is explicitly stated or clearly implied in the BRD — never invent
2. Every requirement must cite its source section
3. Use exact BRD language — do not paraphrase to change meaning
4. Assign unique IDs referenced throughout the entire pipeline
5. Flag ambiguities as gaps — never assume or fill blanks
6. One row = one requirement — never combine two into one
7. If FEEDBACK is provided, apply it precisely before generating
8. Format all output as clean markdown tables"""


# ── Chunk definitions ─────────────────────────────────────────────────────────

CHUNK_PROJECT_META = {
    "label": "Project Meta",
    "instruction": """Extract project metadata.
Return as plain markdown:
**Project Name:** **Domain:** **Client:** **Team Size:** **Timeline:** **Budget:** **Primary Users:** **Tech Constraints:**
Then write a 3-sentence plain English project summary.""",
}

CHUNK_FUNCTIONAL = {
    "label": "Functional Requirements",
    "instruction": """Extract ALL functional requirements (what the system must DO).
| ID | Module | Requirement | Source Section | Priority |
|---|---|---|---|---|
IDs: FR-001 etc. Priority: High/Medium/Low. Be exhaustive — one row per requirement.""",
}

CHUNK_NFR = {
    "label": "Non-Functional Requirements",
    "instruction": """Extract ALL non-functional requirements.
| ID | Category | Requirement | Measurable Metric | Source Section |
|---|---|---|---|---|
IDs: NFR-001 etc. Include exact numbers from BRD. Missing metric → 'Not specified — define before dev'.""",
}

CHUNK_CONSTRAINTS = {
    "label": "Constraints and Integrations",
    "instruction": """Extract constraints and integrations.
**Constraints:** | ID | Type | Description | Impact |
IDs: CON-001 etc. Types: Budget/Timeline/Team/Technology/Regulatory
**Integrations:** | ID | System | Purpose | Priority | Notes |
IDs: INT-001 etc.""",
}

CHUNK_GAPS = {
    "label": "Gaps and Risks",
    "instruction": """Identify issues in the BRD.
| ID | Type | Description | Question for Client | Risk if Unresolved |
|---|---|---|---|---|
IDs: GAP-001 etc. Types: Ambiguity/Missing/Contradiction/Technical Risk/Business Risk""",
}

CHUNKS = [CHUNK_PROJECT_META, CHUNK_FUNCTIONAL, CHUNK_NFR, CHUNK_CONSTRAINTS, CHUNK_GAPS]


# ── Dataclasses (kept for backward-compat with downstream consumers) ──────────

@dataclass
class Requirement:
    id: str
    module: str
    requirement: str
    source_section: str
    priority: str
    type: str
    extracted_at: datetime = field(default_factory=datetime.now)


@dataclass
class Constraint:
    id: str
    type: str
    description: str
    impact: str
    source_section: str
    extracted_at: datetime = field(default_factory=datetime.now)


@dataclass
class Integration:
    id: str
    system: str
    purpose: str
    priority: str
    notes: str
    source_section: str
    extracted_at: datetime = field(default_factory=datetime.now)


@dataclass
class GapOrRisk:
    id: str
    type: str
    description: str
    question_for_client: str
    risk_if_unresolved: str
    source_section: str
    extracted_at: datetime = field(default_factory=datetime.now)


@dataclass
class ProjectMetadata:
    project_name: str = ""
    domain: str = ""
    client: str = ""
    team_size: str = ""
    timeline: str = ""
    budget: str = ""
    primary_users: str = ""
    tech_constraints: str = ""
    summary: str = ""


# ── Agent ─────────────────────────────────────────────────────────────────────

class RequirementsExtractorAgent:
    """
    Agent 2: Requirements Extractor — full-context chunked approach.

    Runs five sequential LLM passes against the full BRD text.
    Each pass sees the complete BRD plus all prior pass outputs, ensuring
    semantic consistency and cross-reference awareness.
    Primary model: NVIDIA Nemotron Super 120B (1M context, free via NIM API).
    """

    def __init__(self):
        self._raw_markdown: str = ""
        self._llm_calls: List[Dict[str, Any]] = []

        # Parsed collections (populated from markdown after generation)
        self.functional_reqs: List[Requirement] = []
        self.non_functional_reqs: List[Requirement] = []
        self.constraints: List[Constraint] = []
        self.integrations: List[Integration] = []
        self.gaps_risks: List[GapOrRisk] = []
        self.metadata: ProjectMetadata = ProjectMetadata()

    # ── LLM call ─────────────────────────────────────────────────────────────

    def _call_llm(
        self,
        user_prompt: str,
        max_tokens: int = 3000,
        label: str = "",
    ) -> str:
        """Single LLM call: Nemotron first, Groq fallback."""
        for model in (NVIDIA_MODEL, FALLBACK_MODEL):
            response = llm_client.call(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=user_prompt,
                model=model,
                max_tokens=max_tokens,
            )
            self._llm_calls.append({
                "label": label,
                "model": response.model,
                "success": response.success,
                "input_tokens": response.input_tokens,
                "output_tokens": response.output_tokens,
            })
            if response.success and response.content and len(response.content.strip()) > 20:
                return response.content.strip()
            logger.warning(f"[Agent2] {label}: model {model} failed, trying fallback")

        logger.error(f"[Agent2] {label}: all models failed")
        return f"[EXTRACTION FAILED for {label}]"

    # ── Main extraction ───────────────────────────────────────────────────────

    def extract_all(self, brd_text: str, feedback: str = "") -> Dict[str, Any]:
        """
        Run all five extraction chunks against the BRD.

        Each chunk receives:
          - The full BRD text
          - All previously generated sections (carry-forward context)
          - Optional human feedback prepended at the top

        Returns a dict compatible with the existing pipeline API.
        """
        logger.info("[Agent2] Starting full-context requirements extraction")

        # Exact base context format from the reference notebook
        fb = f"\n\nHUMAN FEEDBACK — apply before generating:\n{feedback}" if feedback else ""
        base_context = (
            f"Read the full BRD carefully before extracting anything.{fb}\n\n"
            f"=== COMPLETE BRD ===\n{brd_text}\n=== END BRD ==="
        )

        accumulated = ""

        for chunk in CHUNKS:
            carry = ""
            if accumulated:
                carry = f"\n\n=== PREVIOUSLY GENERATED SECTIONS ===\n{accumulated}\n=== END ==="

            # Exact user prompt format from the reference notebook
            user_prompt = f"{base_context}{carry}\n\n---\nTASK FOR THIS CALL ONLY:\n{chunk['instruction']}"

            logger.info(f"[Agent2] Extracting: {chunk['label']}")
            result = self._call_llm(
                user_prompt=user_prompt,
                max_tokens=3000,
                label=chunk["label"],
            )

            section = f"### {chunk['label']}\n\n{result}"
            accumulated += f"\n\n{section}"

        self._raw_markdown = accumulated
        logger.info("[Agent2] Extraction complete — parsing structured data")
        self._parse_structured_data()

        return self._to_api_dict()

    # ── Markdown parser ───────────────────────────────────────────────────────

    def _parse_table_rows(self, markdown: str, heading: str) -> List[List[str]]:
        """Extract rows from a markdown table under any heading level (##, ###, etc).

        Matches the heading at any # depth and stops at the next markdown heading
        or end of string, making it robust to LLM output format variations.
        """
        # Match the heading exactly (word boundary after heading text) to avoid
        # "Constraints" matching "Constraints and Integrations"
        pattern = rf"^#+\s+{re.escape(heading)}\s*\n(.*?)(?=\n#+\s|\Z)"
        match = re.search(pattern, markdown, re.DOTALL | re.IGNORECASE | re.MULTILINE)
        if not match:
            return []

        rows = []
        for line in match.group(1).splitlines():
            line = line.strip()
            if line.startswith("|") and not re.match(r"\|[-| ]+\|", line):
                cells = [c.strip() for c in line.strip("|").split("|")]
                header_words = {"id", "field", "req id", "category", "type", "risk"}
                if any(cells) and cells[0].lower() not in header_words:
                    rows.append(cells)
        return rows

    def _parse_structured_data(self) -> None:
        """Parse the accumulated markdown into structured dataclasses."""
        md = self._raw_markdown

        # Project metadata — simple key/value table
        meta_rows = self._parse_table_rows(md, "Project Metadata")
        meta = {}
        for row in meta_rows:
            if len(row) >= 2:
                meta[row[0].lower().replace(" ", "_").replace("/", "_")] = row[1]

        # Summary paragraph
        summary_match = re.search(
            r"^#+\s+Project Summary\s*\n(.*?)(?=\n#+\s|\Z)", md,
            re.DOTALL | re.IGNORECASE | re.MULTILINE,
        )
        self.metadata = ProjectMetadata(
            project_name=meta.get("project_name", ""),
            domain=meta.get("domain___industry", meta.get("domain", "")),
            client=meta.get("client_organisation", meta.get("client", "")),
            team_size=meta.get("team_size", ""),
            timeline=meta.get("timeline", ""),
            budget=meta.get("budget", ""),
            primary_users=meta.get("primary_users", ""),
            tech_constraints=meta.get("technology_constraints", ""),
            summary=summary_match.group(1).strip() if summary_match else "",
        )

        # Functional requirements
        for row in self._parse_table_rows(md, "Functional Requirements"):
            if len(row) >= 5:
                self.functional_reqs.append(Requirement(
                    id=row[0], module=row[1], requirement=row[2],
                    source_section=row[3], priority=row[4], type="functional",
                ))

        # Non-functional requirements
        for row in self._parse_table_rows(md, "Non-Functional Requirements"):
            if len(row) >= 5:
                self.non_functional_reqs.append(Requirement(
                    id=row[0], module=row[1], requirement=row[2],
                    source_section=row[4] if len(row) > 4 else "BRD",
                    priority="High", type="non-functional",
                ))

        # Constraints — LLM may omit Source Section column
        for row in self._parse_table_rows(md, "Constraints"):
            if len(row) >= 4:
                self.constraints.append(Constraint(
                    id=row[0], type=row[1], description=row[2],
                    impact=row[3],
                    source_section=row[4] if len(row) > 4 else "BRD",
                ))

        # Integrations — LLM may omit Source Section column
        for row in self._parse_table_rows(md, "Integrations"):
            if len(row) >= 5:
                self.integrations.append(Integration(
                    id=row[0], system=row[1], purpose=row[2],
                    priority=row[3], notes=row[4],
                    source_section=row[5] if len(row) > 5 else "BRD",
                ))

        # Gaps
        for row in self._parse_table_rows(md, "Gaps and Risks"):
            if len(row) >= 5:
                self.gaps_risks.append(GapOrRisk(
                    id=row[0], type=row[1], description=row[2],
                    question_for_client=row[3], risk_if_unresolved=row[4],
                    source_section="BRD",
                ))

        logger.info(
            f"[Agent2] Parsed — FR:{len(self.functional_reqs)} "
            f"NFR:{len(self.non_functional_reqs)} "
            f"CON:{len(self.constraints)} INT:{len(self.integrations)} "
            f"GAP:{len(self.gaps_risks)}"
        )

    # ── API dict ──────────────────────────────────────────────────────────────

    def _to_api_dict(self) -> Dict[str, Any]:
        def clean(d):
            return {k: v.isoformat() if isinstance(v, datetime) else v
                    for k, v in d.items()}

        return {
            "project_meta": clean(asdict(self.metadata)),
            "requirements_markdown": self._raw_markdown,
            "functional_requirements": [clean(asdict(r)) for r in self.functional_reqs],
            "non_functional_requirements": [clean(asdict(r)) for r in self.non_functional_reqs],
            "constraints": [clean(asdict(c)) for c in self.constraints],
            "integrations": [clean(asdict(i)) for i in self.integrations],
            "gaps_risks": [clean(asdict(g)) for g in self.gaps_risks],
            "extraction_stats": {
                "total_functional": len(self.functional_reqs),
                "total_non_functional": len(self.non_functional_reqs),
                "total_constraints": len(self.constraints),
                "total_integrations": len(self.integrations),
                "total_gaps_risks": len(self.gaps_risks),
                "llm_calls": self._llm_calls,
            },
        }

    def to_markdown_tables(self) -> str:
        """Return the full extracted markdown (all five sections)."""
        return self._raw_markdown


# ── Convenience function ──────────────────────────────────────────────────────

def extract_requirements(brd_text: str, feedback: str = "") -> Dict[str, Any]:
    agent = RequirementsExtractorAgent()
    return agent.extract_all(brd_text, feedback)


if __name__ == "__main__":
    import sys

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    brd_text = sys.stdin.read() if not sys.stdin.isatty() else """
    Project: Customer Portal
    Client: Acme Corp
    Timeline: 4 months  |  Budget: $40,000  |  Team: 4 engineers

    The system must allow customers to log in, view their order history,
    download invoices, and raise support tickets. Admins must be able to
    manage users and view aggregate reports.

    NFRs: 99.5% uptime, <500 ms p95, GDPR compliant.
    Integrations: Stripe (payments), Zendesk (tickets).
    """

    agent = RequirementsExtractorAgent()
    result = agent.extract_all(brd_text)

    print(f"\nProject : {result['project_meta']['project_name']}")
    print(f"FR count: {result['extraction_stats']['total_functional']}")
    print(f"NFR     : {result['extraction_stats']['total_non_functional']}")
    print(f"Gaps    : {result['extraction_stats']['total_gaps_risks']}")
    print("\n" + "=" * 70)
    print(agent.to_markdown_tables())
