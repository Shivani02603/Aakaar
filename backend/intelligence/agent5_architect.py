#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 5 — Lead Architect
Creates High-Level Design (HLD) and Low-Level Design (LLD) with ADRs.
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
class ADR:
    """Architecture Decision Record"""

    id: str
    title: str
    context: str
    decision: str
    rationale: str
    alternatives: List[str]
    consequences: List[str]
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class SystemComponent:
    """Represents a system component"""

    name: str
    responsibility: str
    technology: str
    req_ids_covered: List[str]
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class TechnologyStackItem:
    """Item in technology stack"""

    layer: str
    technology: str
    justification: str
    req_ids: List[str]
    created_at: datetime = field(default_factory=datetime.now)


class LeadArchitectAgent:
    """
    Agent 5: Lead Architect
    Creates comprehensive architecture with HLD, LLD, and ADRs.

    Production-grade with:
    - Real LLM calls for architecture design
    - System component design
    - ADR creation
    - Technology stack selection with justification
    """

    ARCHITECT_SYSTEM_PROMPT = """Create a concise architecture. Be brief - 3-5 components only.

Return ONLY valid JSON:
{
    "system_components": [{"name": "Component", "responsibility": "What", "technology": "Tech", "req_ids": []}],
    "technology_stack": [{"layer": "Frontend", "technology": "React", "justification": "Brief", "req_ids": []}],
    "adrs": [],
    "security_design": {"auth": "JWT", "encryption": "TLS", "api_security": "Rate limiting"},
    "api_endpoints": []
}"""

    def __init__(self):
        self.system_components: List[SystemComponent] = []
        self.technology_stack: List[TechnologyStackItem] = []
        self.adrs: List[ADR] = []
        self.security_design: Dict[str, str] = {}
        self.api_endpoints: List[Dict[str, str]] = []

        self._llm_calls: List[Dict[str, Any]] = []

    def _extract_json(self, text: str) -> Optional[Any]:
        import logging
        import re

        logger = logging.getLogger(__name__)

        if not text:
            return None
        text = text.strip()

        # Handle markdown code blocks
        for prefix in ["```json", "```"]:
            if text.startswith(prefix):
                text = text[len(prefix) :]
        if text.endswith("```"):
            text = text[:-3]

        text = text.strip()

        # Try to find the JSON object - look for complete object
        # Match from first { to last }
        start = text.find("{")
        end = text.rfind("}")

        if start != -1 and end != -1 and end > start:
            json_str = text[start : end + 1]
            try:
                return json.loads(json_str)
            except json.JSONDecodeError as e:
                # Try to fix common issues
                # Remove trailing commas
                json_str = re.sub(r",(\s*[}\]])", r"\1", json_str)
                try:
                    return json.loads(json_str)
                except:
                    logger.warning(f"JSON parse still failed after cleanup: {e}")
                    pass

        return None
        text = text.strip()

        # Debug: print first 500 chars
        logger.warning(f"SOW raw response (first 500): {text[:500]}")

        for prefix in ["```json", "```"]:
            if text.startswith(prefix):
                text = text[len(prefix) :]
        if text.endswith("```"):
            text = text[:-3]
        try:
            return json.loads(text.strip())
        except Exception as e:
            logger.warning(f"JSON parse failed: {e}")
            import re

            match = re.search(r"\{.*\}", text, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group())
                except:
                    pass
        return None

    def create_architecture(
        self,
        sow_text: str,
        requirements_text: str,
        scope_text: str,
        research_dossier: str = "",
        feedback: str = "",
    ) -> Dict[str, Any]:
        """
        Create system architecture.

        Args:
            sow_text: Statement of Work
            requirements_text: Extracted requirements
            scope_text: Scope definition
            research_dossier: Research from Agent 4C (optional)
            feedback: Human feedback

        Returns:
            Complete architecture dictionary
        """
        logger.info("Creating system architecture...")

        if feedback:
            sow_text = f"{sow_text}\n\n=== FEEDBACK ===\n{feedback}"

        combined = f"""
STATEMENT OF WORK:
{sow_text}

REQUIREMENTS:
{requirements_text}

SCOPE:
{scope_text}

RESEARCH DOSSIER:
{research_dossier}
"""

        response = llm_client.call(
            system_prompt=self.ARCHITECT_SYSTEM_PROMPT,
            user_prompt=combined,
            model=llm_vault.get_model("execution")[0],
            max_tokens=4500,
        )

        self._llm_calls.append(
            {"pass": 1, "success": response.success, "model": response.model}
        )

        if response.success and response.content:
            data = self._extract_json(response.content)
            if data and isinstance(data, dict):
                self._parse_architecture(data)

        return self._to_dict()

    def _parse_architecture(self, data: Dict[str, Any]) -> None:
        for item in data.get("system_components", []):
            self.system_components.append(
                SystemComponent(
                    name=item.get("name", ""),
                    responsibility=item.get("responsibility", ""),
                    technology=item.get("technology", ""),
                    req_ids_covered=item.get("req_ids", []),
                )
            )

        for item in data.get("technology_stack", []):
            self.technology_stack.append(
                TechnologyStackItem(
                    layer=item.get("layer", ""),
                    technology=item.get("technology", ""),
                    justification=item.get("justification", ""),
                    req_ids=item.get("req_ids", []),
                )
            )

        for item in data.get("adrs", []):
            self.adrs.append(
                ADR(
                    id=item.get("id", "ADR-001"),
                    title=item.get("title", ""),
                    context=item.get("context", ""),
                    decision=item.get("decision", ""),
                    rationale=item.get("rationale", ""),
                    alternatives=item.get("alternatives", []),
                    consequences=item.get("consequences", []),
                )
            )

        self.security_design = data.get("security_design", {})
        self.api_endpoints = data.get("api_endpoints", [])

        logger.info(
            f"Architecture created: {len(self.system_components)} components, {len(self.adrs)} ADRs"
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
            "system_components": [
                clean_dict(asdict(c)) for c in self.system_components
            ],
            "technology_stack": [clean_dict(asdict(t)) for t in self.technology_stack],
            "adrs": [clean_dict(asdict(a)) for a in self.adrs],
            "security_design": self.security_design,
            "api_endpoints": self.api_endpoints,
            "architecture_stats": {
                "total_components": len(self.system_components),
                "total_adr": len(self.adrs),
                "llm_calls": self._llm_calls,
            },
        }

    def to_markdown(self) -> str:
        output = []
        output.append("# SYSTEM ARCHITECTURE\n")

        output.append("## Technology Stack\n")
        for t in self.technology_stack:
            output.append(f"- **{t.layer}**: {t.technology} - {t.justification}\n")

        output.append("\n## System Components\n")
        for c in self.system_components:
            output.append(f"### {c.name}\n")
            output.append(f"- **Responsibility**: {c.responsibility}\n")
            output.append(f"- **Technology**: {c.technology}\n")
            output.append(f"- **Covers**: {', '.join(c.req_ids_covered) or 'N/A'}\n\n")

        output.append("## Architecture Decisions\n")
        for a in self.adrs:
            output.append(f"### {a.id}: {a.title}\n")
            output.append(f"**Context**: {a.context}\n\n")
            output.append(f"**Decision**: {a.decision}\n\n")
            output.append(f"**Rationale**: {a.rationale}\n\n")

        return "".join(output)


def create_architecture(
    sow_text: str,
    requirements_text: str,
    scope_text: str,
    research_dossier: str = "",
    feedback: str = "",
) -> Dict[str, Any]:
    agent = LeadArchitectAgent()
    return agent.create_architecture(
        sow_text, requirements_text, scope_text, research_dossier, feedback
    )


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
    )

    sample_sow = (
        "E-Commerce Platform with user auth, product catalog, cart, checkout, payments"
    )
    sample_req = "FREQ-001 to FREQ-005: All core e-commerce features"
    sample_scope = "Full e-commerce platform, web only"

    agent = LeadArchitectAgent()
    result = agent.create_architecture(sample_sow, sample_req, sample_scope)

    print(
        f"\nArchitecture: {result['architecture_stats']['total_components']} components, {result['architecture_stats']['total_adr']} ADRs"
    )
    print(agent.to_markdown())
