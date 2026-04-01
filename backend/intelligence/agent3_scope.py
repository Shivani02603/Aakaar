#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 3 — Scope Definer
Full-context, chunked sequential scope definition based on the proven notebook approach.

Key design principles (from full_context_hil_brd_to_wbs_FINAL_v2):
  - Base every decision on the BRD + requirements — never assume or add features
  - Every in-scope item references the requirement ID it satisfies
  - Every out-of-scope decision cites the BRD justification for exclusion
  - Assumptions must be specific and measurable (not vague)
  - Scope matrix is the binding contract for downstream agents (SOW, WBS)
  - Maximum 10 client sign-off questions (prioritised)
  - Primary model: NVIDIA Nemotron Super 120B (1M context, free via NIM API)
"""

import re
import logging
from typing import Dict, Any, List
from dataclasses import dataclass, field, asdict
from datetime import datetime

from backend.core.llm_client import llm_client

logger = logging.getLogger(__name__)

NVIDIA_MODEL = "nvidia/nemotron-3-super-120b-a12b"
FALLBACK_MODEL = "groq/llama-3.3-70b-versatile"

# ── System prompt ─────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are a senior project manager and scope management specialist.

ABSOLUTE RULES:
1. Base ALL decisions strictly on the BRD and requirements — never assume
2. Every in-scope item must reference a requirement ID
3. Every out-of-scope decision needs explicit BRD justification
4. Assumptions must be specific and measurable — never vague
5. This scope matrix is the binding contract for all downstream agents
6. If FEEDBACK is provided, apply it across all scope decisions
7. Format all output as markdown tables"""


# ── Chunk definitions ─────────────────────────────────────────────────────────

CHUNK_IN_SCOPE = {
    "label": "In-Scope Features",
    "instruction": """List all IN-SCOPE features.
| Req ID | Feature/Module | Description | Acceptance Criteria | Owner Role | Phase |
|---|---|---|---|---|---|
Reference exact requirement IDs. Acceptance Criteria: one measurable statement.""",
}

CHUNK_OUT_OF_SCOPE = {
    "label": "Out-of-Scope Items",
    "instruction": """List all OUT-OF-SCOPE features.
| ID | Feature | Reason Excluded | BRD Reference | Future Phase? |
|---|---|---|---|---|
IDs: OOS-001 etc. 'Not in BRD' alone is not sufficient — give business reason.

Then list assumptions:
| ID | Assumption | Basis | Impact if Wrong | Client Confirmation Needed |
|---|---|---|---|---|
IDs: ASM-001 etc. Be specific — not 'client will provide data'.""",
}

CHUNK_RISKS = {
    "label": "Scope Risks and Client Questions",
    "instruction": """Provide:
**Scope Creep Risks:** | Risk | Likelihood (H/M/L) | Impact (H/M/L) | Mitigation |
**Client Sign-off Questions:** Numbered list, max 10. Each with why it matters.""",
}

CHUNKS = [CHUNK_IN_SCOPE, CHUNK_OUT_OF_SCOPE, CHUNK_RISKS]


# ── Dataclasses (backward-compat) ─────────────────────────────────────────────

@dataclass
class InScopeFeature:
    req_id: str
    feature_module: str
    description: str
    acceptance_criteria: str
    owner_role: str
    phase: str
    identified_at: datetime = field(default_factory=datetime.now)


@dataclass
class OutOfScopeItem:
    id: str
    feature: str
    reason_excluded: str
    brd_reference: str
    future_phase: bool
    identified_at: datetime = field(default_factory=datetime.now)


@dataclass
class Assumption:
    id: str
    assumption: str
    basis: str
    impact_if_wrong: str
    client_confirmation_needed: str
    identified_at: datetime = field(default_factory=datetime.now)


@dataclass
class ScopeRisk:
    risk: str
    likelihood: str
    impact: str
    mitigation: str
    identified_at: datetime = field(default_factory=datetime.now)


@dataclass
class SignOffQuestion:
    question: str
    why_it_matters: str
    identified_at: datetime = field(default_factory=datetime.now)


# ── Agent ─────────────────────────────────────────────────────────────────────

class ScopeDefinerAgent:
    """
    Agent 3: Scope Definer — full-context chunked approach.

    Receives the full BRD plus extracted requirements from Agent 2.
    Runs three sequential chunks, each seeing the complete context plus
    all prior chunk outputs.
    Primary model: NVIDIA Nemotron Super 120B (1M context, free via NIM API).
    """

    def __init__(self):
        self._raw_markdown: str = ""
        self._llm_calls: List[Dict[str, Any]] = []

        self.in_scope_features: List[InScopeFeature] = []
        self.out_of_scope_items: List[OutOfScopeItem] = []
        self.assumptions: List[Assumption] = []
        self.scope_risks: List[ScopeRisk] = []
        self.sign_off_questions: List[SignOffQuestion] = []

    # ── LLM call ─────────────────────────────────────────────────────────────

    def _call_llm(self, user_prompt: str, max_tokens: int = 3000, label: str = "") -> str:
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
            logger.warning(f"[Agent3] {label}: model {model} failed, trying fallback")

        logger.error(f"[Agent3] {label}: all models failed")
        return f"[SCOPE DEFINITION FAILED for {label}]"

    # ── Main method ───────────────────────────────────────────────────────────

    def define_scope(
        self,
        brd_text: str,
        requirements_text: str,
        feedback: str = "",
    ) -> Dict[str, Any]:
        """
        Define project scope using full-context sequential chunking.

        Each chunk receives:
          - Full BRD text
          - Full extracted requirements (Agent 2 output)
          - All prior chunk outputs (carry-forward)
          - Optional human feedback

        Returns a dict compatible with the existing pipeline API.
        """
        logger.info("[Agent3] Starting full-context scope definition")

        # Exact base context format matching the reference notebook
        fb = f"\n\nHUMAN FEEDBACK — apply before generating:\n{feedback}" if feedback else ""
        base_context = (
            f"Read both documents fully before making decisions.{fb}\n\n"
            f"=== COMPLETE BRD ===\n{brd_text}\n=== END BRD ===\n\n"
            f"=== REQUIREMENTS REGISTER ===\n{requirements_text}\n=== END REQUIREMENTS ==="
        )

        accumulated = ""

        for chunk in CHUNKS:
            carry = ""
            if accumulated:
                carry = f"\n\n=== PREVIOUSLY GENERATED SECTIONS ===\n{accumulated}\n=== END ==="

            user_prompt = f"{base_context}{carry}\n\n---\nTASK FOR THIS CALL ONLY:\n{chunk['instruction']}"

            logger.info(f"[Agent3] Defining: {chunk['label']}")
            result = self._call_llm(
                user_prompt=user_prompt,
                max_tokens=3000,
                label=chunk["label"],
            )

            section = f"### {chunk['label']}\n\n{result}"
            accumulated += f"\n\n{section}"

        self._raw_markdown = accumulated
        logger.info("[Agent3] Scope definition complete — parsing structured data")
        self._parse_structured_data()

        return self._to_api_dict()

    # ── Markdown parser ───────────────────────────────────────────────────────

    def _parse_table_rows(self, markdown: str, heading: str) -> List[List[str]]:
        # Matches heading at any # depth (##, ###, etc.) and stops at the next heading.
        # Uses \s*\n to ensure exact heading match (avoids "Constraints" matching "Constraints and Integrations").
        pattern = rf"^#+\s+{re.escape(heading)}\s*\n(.*?)(?=\n#+\s|\Z)"
        match = re.search(pattern, markdown, re.DOTALL | re.IGNORECASE | re.MULTILINE)
        if not match:
            return []
        rows = []
        for line in match.group(1).splitlines():
            line = line.strip()
            if line.startswith("|") and not re.match(r"\|[-| ]+\|", line):
                cells = [c.strip() for c in line.strip("|").split("|")]
                header_words = {"req id", "id", "risk", "assumption", "feature", "question"}
                if any(cells) and cells[0].lower() not in header_words:
                    rows.append(cells)
        return rows

    def _parse_signoff_questions(self, markdown: str) -> List[SignOffQuestion]:
        pattern = r"^#+\s+Client Sign-Off Questions\s*\n(.*?)(?=\n#+\s|\Z)"
        match = re.search(pattern, markdown, re.DOTALL | re.IGNORECASE | re.MULTILINE)
        if not match:
            return []
        questions = []
        for line in match.group(1).splitlines():
            line = line.strip()
            m = re.match(r"^\d+\.\s+(.+?)(?:\s*[—–-]\s*\*?Why it matters:\*?\s*(.+))?$", line)
            if m:
                questions.append(SignOffQuestion(
                    question=m.group(1).strip(),
                    why_it_matters=m.group(2).strip() if m.group(2) else "",
                ))
        return questions

    def _parse_structured_data(self) -> None:
        md = self._raw_markdown

        # In-scope features
        for row in self._parse_table_rows(md, "In-Scope Features"):
            if len(row) >= 6:
                self.in_scope_features.append(InScopeFeature(
                    req_id=row[0], feature_module=row[1], description=row[2],
                    acceptance_criteria=row[3], owner_role=row[4], phase=row[5],
                ))

        # Out-of-scope items
        oos_counter = 1
        for row in self._parse_table_rows(md, "Out-of-Scope Items"):
            if len(row) >= 5:
                self.out_of_scope_items.append(OutOfScopeItem(
                    id=row[0] if row[0].startswith("OOS-") else f"OOS-{oos_counter:03d}",
                    feature=row[1], reason_excluded=row[2], brd_reference=row[3],
                    future_phase=row[4].lower() in ("yes", "true", "y"),
                ))
                oos_counter += 1

        # Assumptions
        asm_counter = 1
        for row in self._parse_table_rows(md, "Assumptions"):
            if len(row) >= 5:
                self.assumptions.append(Assumption(
                    id=row[0] if row[0].startswith("ASM-") else f"ASM-{asm_counter:03d}",
                    assumption=row[1], basis=row[2], impact_if_wrong=row[3],
                    client_confirmation_needed=row[4],
                ))
                asm_counter += 1

        # Risks
        for row in self._parse_table_rows(md, "Scope Risks"):
            if len(row) >= 4:
                self.scope_risks.append(ScopeRisk(
                    risk=row[0], likelihood=row[1], impact=row[2], mitigation=row[3],
                ))

        # Sign-off questions
        self.sign_off_questions = self._parse_signoff_questions(md)

        logger.info(
            f"[Agent3] Parsed — in_scope:{len(self.in_scope_features)} "
            f"oos:{len(self.out_of_scope_items)} assumptions:{len(self.assumptions)} "
            f"risks:{len(self.scope_risks)} questions:{len(self.sign_off_questions)}"
        )

    # ── API dict ──────────────────────────────────────────────────────────────

    def _to_api_dict(self) -> Dict[str, Any]:
        def clean(d):
            return {k: v.isoformat() if isinstance(v, datetime) else v
                    for k, v in d.items()}

        return {
            "scope_markdown": self._raw_markdown,
            "in_scope_features": [clean(asdict(f)) for f in self.in_scope_features],
            "out_of_scope_items": [clean(asdict(i)) for i in self.out_of_scope_items],
            "assumptions": [clean(asdict(a)) for a in self.assumptions],
            "scope_risks": [clean(asdict(r)) for r in self.scope_risks],
            "sign_off_questions": [clean(asdict(q)) for q in self.sign_off_questions],
            "scope_stats": {
                "total_in_scope": len(self.in_scope_features),
                "total_out_of_scope": len(self.out_of_scope_items),
                "total_assumptions": len(self.assumptions),
                "total_risks": len(self.scope_risks),
                "questions_for_signoff": len(self.sign_off_questions),
                "llm_calls": self._llm_calls,
            },
        }

    def to_markdown(self) -> str:
        """Return the full scope markdown."""
        return self._raw_markdown


# ── Convenience function ──────────────────────────────────────────────────────

def define_scope(
    brd_text: str, requirements_text: str, feedback: str = ""
) -> Dict[str, Any]:
    agent = ScopeDefinerAgent()
    return agent.define_scope(brd_text, requirements_text, feedback)


if __name__ == "__main__":
    import sys

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    sample_brd = """
    Project: Customer Portal
    Client: Acme Corp | Timeline: 4 months | Budget: $40,000

    Features: customer login, order history, invoice download, support tickets.
    Admin: user management, aggregate reports.
    NFRs: 99.5% uptime, <500 ms p95, GDPR compliant.
    Integrations: Stripe, Zendesk.
    """

    sample_reqs = """
    FR-001 | Authentication | Customer login with email/password | Section 2.1 | High
    FR-002 | Orders | View order history | Section 2.2 | High
    FR-003 | Invoices | Download PDF invoices | Section 2.3 | Medium
    FR-004 | Support | Raise support tickets | Section 2.4 | Medium
    FR-005 | Admin | Manage users | Section 3.1 | High
    NFR-001 | Reliability | 99.5% uptime | SLA | High
    INT-001 | Stripe | Payment processing | Section 4.1 | High
    INT-002 | Zendesk | Support ticket routing | Section 4.2 | Medium
    """

    agent = ScopeDefinerAgent()
    result = agent.define_scope(sample_brd, sample_reqs)

    print(f"In-scope   : {result['scope_stats']['total_in_scope']}")
    print(f"Out-of-scope: {result['scope_stats']['total_out_of_scope']}")
    print(f"Assumptions : {result['scope_stats']['total_assumptions']}")
    print(f"Risks       : {result['scope_stats']['total_risks']}")
    print(f"Q for client: {result['scope_stats']['questions_for_signoff']}")
    print("\n" + "=" * 70)
    print(agent.to_markdown())
