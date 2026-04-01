#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 4 — SOW Generator + PDF
Generates formal Statement of Work for client signature.
Production-grade implementation with real LLM integration.
"""

import json
import logging
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field, asdict
from datetime import datetime

from backend.core.llm_client import llm_client
from backend.core.llm_vault import llm_vault

logger = logging.getLogger(__name__)


@dataclass
class Deliverable:
    """Represents a project deliverable"""

    id: str
    name: str
    module: str
    description: str
    format: str
    acceptance_criterion: str
    defined_at: datetime = field(default_factory=datetime.now)


@dataclass
class Milestone:
    """Represents a project milestone"""

    id: str
    name: str
    deliverables: List[str]
    due_week: int
    acceptance_criteria: str
    sign_off: str
    defined_at: datetime = field(default_factory=datetime.now)


@dataclass
class PaymentSchedule:
    """Represents payment schedule"""

    milestone_id: str
    percent_of_budget: float
    payment_trigger: str
    amount: float
    defined_at: datetime = field(default_factory=datetime.now)


class SOWGeneratorAgent:
    """
    Agent 4: SOW Generator + PDF
    Generates formal Statement of Work based on approved scope and requirements.

    Production-grade with:
    - Real LLM calls for SOW generation
    - Structured deliverables
    - Milestone planning
    - Payment schedule
    - RACI matrix
    """

    SOW_SYSTEM_PROMPT = """Create a concise SOW. Be brief - 3-5 items only.

Return ONLY valid JSON:
{
    "project_overview": {"project_name": "Project Name", "objectives": "Brief objectives", "scope_summary": "Brief scope"},
    "objectives": [{"id": "OBJ-001", "description": "Objective description"}],
    "deliverables": [{"id": "DEL-001", "name": "Deliverable name", "module": "Module", "description": "What", "format": "Code", "acceptance_criterion": "Works"}],
    "milestones": [{"id": "MST-001", "name": "Milestone name", "deliverables": ["DEL-001"], "due_week": 1, "acceptance_criteria": "Approved", "sign_off": "Client"}],
    "payment_schedule": [{"milestone_id": "MST-001", "percent_of_budget": 25, "payment_trigger": "Milestone complete", "amount": 2500}],
    "tech_stack": [{"layer": "Frontend", "technology": "React", "justification": "Brief"}],
    "raci_matrix": [],
    "assumptions_dependencies": [],
    "out_of_scope": []
}"""

    def __init__(self):
        self.project_overview: Dict[str, str] = {}
        self.objectives: List[Dict[str, str]] = []
        self.deliverables: List[Deliverable] = []
        self.timeline_phases: List[Dict[str, Any]] = []
        self.milestones: List[Milestone] = []
        self.payment_schedule: List[PaymentSchedule] = []
        self.tech_stack: List[Dict[str, str]] = []
        self.raci_matrix: List[Dict[str, str]] = []
        self.assumptions_dependencies: List[str] = []
        self.out_of_scope_items: List[str] = []

        self.deliverable_counter = 1
        self.milestone_counter = 1
        self.payment_counter = 1

        self._llm_calls: List[Dict[str, Any]] = []

    def _generate_id(self, prefix: str, counter: int) -> str:
        return f"{prefix}-{counter:03d}"

    def _extract_json(self, text: str) -> Optional[Any]:
        if not text:
            return None

        text = text.strip()

        for prefix in ["```json", "```"]:
            if text.startswith(prefix):
                text = text[len(prefix) :]

        if text.endswith("```"):
            text = text[:-3]

        try:
            return json.loads(text.strip())
        except json.JSONDecodeError:
            import re

            # Try to find the full JSON object
            start = text.find("{")
            end = text.rfind("}")
            if start != -1 and end != -1 and end > start:
                json_str = text[start : end + 1]
                # Fix common JSON issues
                json_str = re.sub(r",(\s*[}\]])", r"\1", json_str)
                try:
                    return json.loads(json_str)
                except:
                    pass
        return None

    def generate_sow(
        self,
        brd_text: str,
        requirements_text: str,
        scope_text: str,
        architecture_text: str = "",
        feedback: str = "",
    ) -> Dict[str, Any]:
        """
        Main SOW generation method.

        Args:
            brd_text: Original BRD text
            requirements_text: Extracted requirements
            scope_text: Scope definition
            architecture_text: Architecture (if available)
            feedback: Optional human feedback

        Returns:
            Complete SOW dictionary
        """
        logger.info("Generating Statement of Work...")

        if feedback:
            brd_text = f"{brd_text}\n\n=== HUMAN FEEDBACK ===\n{feedback}"

        combined_input = f"""
BUSINESS REQUIREMENTS DOCUMENT:
{brd_text}

EXTRACTED REQUIREMENTS:
{requirements_text}

SCOPE DEFINITION:
{scope_text}

ARCHITECTURE (if available):
{architecture_text}
"""

        response = llm_client.call(
            system_prompt=self.SOW_SYSTEM_PROMPT,
            user_prompt=combined_input,
            model=llm_vault.get_model("execution")[0],
            max_tokens=4000,
        )

        self._llm_calls.append(
            {
                "pass": 1,
                "success": response.success,
                "model": response.model,
            }
        )

        if response.success and response.content:
            data = self._extract_json(response.content)
            if data and isinstance(data, dict):
                self._parse_sow_data(data)
            else:
                logger.warning(
                    f"SOW extraction failed - response: {response.content[:500]}"
                )

        return self._to_dict()

    def _parse_sow_data(self, data: Dict[str, Any]) -> None:
        """Parse SOW data from LLM response"""

        overview = data.get("project_overview", {})
        if overview:
            self.project_overview = {
                "project_name": overview.get("project_name", ""),
                "objectives": overview.get("objectives", ""),
                "scope_summary": overview.get("scope_summary", ""),
            }

        self.objectives = data.get("objectives", [])

        for item in data.get("deliverables", []):
            self.deliverables.append(
                Deliverable(
                    id=item.get(
                        "id", self._generate_id("DEL", self.deliverable_counter)
                    ),
                    name=item.get("name", ""),
                    module=item.get("module", ""),
                    description=item.get("description", ""),
                    format=item.get("format", ""),
                    acceptance_criterion=item.get("acceptance_criterion", ""),
                )
            )
            self.deliverable_counter += 1

        for item in data.get("milestones", []):
            self.milestones.append(
                Milestone(
                    id=item.get("id", self._generate_id("MST", self.milestone_counter)),
                    name=item.get("name", ""),
                    deliverables=item.get("deliverables", []),
                    due_week=item.get("due_week", 1),
                    acceptance_criteria=item.get("acceptance_criteria", ""),
                    sign_off=item.get("sign_off", "Client approval"),
                )
            )
            self.milestone_counter += 1

        for item in data.get("payment_schedule", []):
            self.payment_schedule.append(
                PaymentSchedule(
                    milestone_id=item.get("milestone_id", ""),
                    percent_of_budget=item.get("percent_of_budget", 0),
                    payment_trigger=item.get("payment_trigger", ""),
                    amount=item.get("amount", 0),
                )
            )

        self.tech_stack = data.get("tech_stack", [])
        self.assumptions_dependencies = data.get("assumptions_dependencies", [])
        self.out_of_scope_items = data.get("out_of_scope", [])

        logger.info(
            f"SOW generated: {len(self.deliverables)} deliverables, {len(self.milestones)} milestones"
        )

    def _to_dict(self) -> Dict[str, Any]:
        def clean_dict(d):
            result = {}
            for k, v in d.items():
                if hasattr(v, "isoformat"):
                    result[k] = v.isoformat()
                else:
                    result[k] = v
            return result

        return {
            "project_overview": self.project_overview,
            "objectives": self.objectives,
            "deliverables": [clean_dict(asdict(d)) for d in self.deliverables],
            "milestones": [clean_dict(asdict(m)) for m in self.milestones],
            "payment_schedule": [clean_dict(asdict(p)) for p in self.payment_schedule],
            "tech_stack": self.tech_stack,
            "raci_matrix": self.raci_matrix,
            "assumptions_dependencies": self.assumptions_dependencies,
            "out_of_scope": self.out_of_scope_items,
            "sow_stats": {
                "total_deliverables": len(self.deliverables),
                "total_milestones": len(self.milestones),
                "total_payment_milestones": len(self.payment_schedule),
                "llm_calls": self._llm_calls,
            },
        }

    def to_markdown(self) -> str:
        """Convert SOW to markdown format"""
        output = []

        output.append("# STATEMENT OF WORK\n")

        if self.project_overview:
            output.append("## Project Overview\n")
            for k, v in self.project_overview.items():
                output.append(f"**{k.replace('_', ' ').title()}:** {v}\n")

        output.append("\n## Objectives\n")
        for obj in self.objectives:
            output.append(f"- {obj.get('description', '')}\n")

        output.append("\n## Deliverables\n")
        output.append("| ID | Name | Module | Format | Acceptance Criteria |\n")
        output.append("|----|------|--------|--------|---------------------|\n")
        for d in self.deliverables:
            output.append(
                f"| {d.id} | {d.name} | {d.module} | {d.format} | {d.acceptance_criterion} |\n"
            )

        output.append("\n## Milestones\n")
        output.append("| Milestone | Week | Deliverables | Sign-off |\n")
        output.append("|-----------|------|--------------|----------|\n")
        for m in self.milestones:
            dels = ", ".join(m.deliverables)
            output.append(f"| {m.name} | Week {m.due_week} | {dels} | {m.sign_off} |\n")

        output.append("\n## Payment Schedule\n")
        output.append("| Milestone | Percentage | Amount | Trigger |\n")
        output.append("|-----------|------------|--------|---------|\n")
        for p in self.payment_schedule:
            output.append(
                f"| {p.milestone_id} | {p.percent_of_budget}% | ${p.amount:,.2f} | {p.payment_trigger} |\n"
            )

        output.append("\n## Tech Stack\n")
        for t in self.tech_stack:
            output.append(
                f"- **{t.get('layer', '')}**: {t.get('technology', '')} - {t.get('justification', '')}\n"
            )

        output.append("\n## Out of Scope\n")
        for item in self.out_of_scope_items:
            output.append(f"- {item}\n")

        return "".join(output)


def generate_sow(
    brd_text: str,
    requirements_text: str,
    scope_text: str,
    architecture_text: str = "",
    feedback: str = "",
) -> Dict[str, Any]:
    """Convenience function"""
    agent = SOWGeneratorAgent()
    return agent.generate_sow(
        brd_text, requirements_text, scope_text, architecture_text, feedback
    )


if __name__ == "__main__":
    import sys

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    sample_brd = "E-Commerce Platform - Client needs full e-commerce with payments"
    sample_req = "FREQ-001: User auth, FREQ-002: Product catalog, FREQ-003: Cart, FREQ-004: Checkout"
    sample_scope = "In-scope: All core e-commerce features. Out-of-scope: Mobile app, AI recommendations"

    agent = SOWGeneratorAgent()
    result = agent.generate_sow(sample_brd, sample_req, sample_scope)

    print("\n" + "=" * 60)
    print("SOW GENERATED")
    print("=" * 60)

    print(f"\nDeliverables: {result['sow_stats']['total_deliverables']}")
    print(f"Milestones: {result['sow_stats']['total_milestones']}")

    print(agent.to_markdown())
