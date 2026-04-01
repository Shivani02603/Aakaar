#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 4C — Research Agent
Conducts research across 5 tracks and produces research dossier.
Production-grade with real LLM integration.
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
class ResearchFinding:
    """Research finding"""

    id: str
    track: str
    title: str
    description: str
    source: str
    trust_score: float
    enforcement: str
    created_at: datetime = field(default_factory=datetime.now)


class ResearchAgent:
    """
    Agent 4C: Research Agent
    Conducts research across 5 tracks:
    1. Security CVEs + OWASP
    2. Framework versions + breaking changes
    3. Enterprise patterns
    4. AI patterns (conditional)
    5. Deployment standards
    """

    RESEARCH_SYSTEM_PROMPT = """You are a Senior Research Engineer with 30+ years of experience.
Conduct research on the recommended technology stack and produce a research dossier.

Research Tracks:
1. Security: Known CVEs, OWASP Top 10 considerations
2. Framework: Version compatibility, breaking changes, best practices
3. Enterprise: Scalability patterns, reliability patterns
4. AI: If AI/ML features needed (otherwise skip)
5. Deployment: Docker, CI/CD, cloud best practices

For each finding, include:
- Title
- Description
- Source (URL or reference)
- Trust score (0.0-1.0)
- Enforcement (hard_reject, soft_reject, recommended)

Tech Stack to research:
{tech_stack}

Return ONLY valid JSON:
{{
    "security_findings": [
        {{
            "id": "SEC-001",
            "track": "1",
            "title": "React XSS protection",
            "description": "Enable React's built-in XSS protection",
            "source": "reactjs.org",
            "trust_score": 0.95,
            "enforcement": "recommended"
        }}
    ],
    "framework_findings": [
        {{
            "id": "FWK-001",
            "track": "2",
            "title": "FastAPI version 0.100+",
            "description": "Use latest stable FastAPI",
            "source": "fastapi.tiangolo.com",
            "trust_score": 0.9,
            "enforcement": "hard_reject"
        }}
    ],
    "enterprise_patterns": {{
        "scalability": ["Horizontal scaling with load balancer", "Stateless backend"],
        "reliability": ["Health checks", "Graceful degradation"]
    }},
    "deployment_standards": [
        {{
            "id": "DEP-001",
            "track": "5",
            "title": "Docker best practices",
            "description": "Use multi-stage builds",
            "source": "docker.com",
            "trust_score": 0.95,
            "enforcement": "recommended"
        }}
    ]
}}"""

    def __init__(self):
        self.security_findings: List[ResearchFinding] = []
        self.framework_findings: List[ResearchFinding] = []
        self.enterprise_patterns: Dict[str, Any] = {}
        self.deployment_standards: List[ResearchFinding] = []
        self._llm_calls = []
        self._finding_counter = 1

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
        except:
            import re

            match = re.search(r"\{.*\}", text, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group())
                except:
                    pass
        return None

    def conduct_research(self, tech_stack: Dict[str, Any]) -> Dict[str, Any]:
        """Conduct comprehensive research."""
        logger.info("Conducting research...")

        stack_text = json.dumps(tech_stack)

        response = llm_client.call(
            system_prompt=self.RESEARCH_SYSTEM_PROMPT.format(tech_stack=stack_text),
            user_prompt=f"Research this tech stack:\n{stack_text}",
            model=llm_vault.get_model("execution")[0],
            max_tokens=3500,
        )

        self._llm_calls.append({"success": response.success, "model": response.model})

        if response.success and response.content:
            data = self._extract_json(response.content)
            if data and isinstance(data, dict):
                self._parse_findings(data)

        return self._to_dict()

    def _parse_findings(self, data: Dict[str, Any]) -> None:
        for item in data.get("security_findings", []):
            self.security_findings.append(
                ResearchFinding(
                    id=item.get("id", f"finding-{self._finding_counter}"),
                    track=item.get("track", "1"),
                    title=item.get("title", ""),
                    description=item.get("description", ""),
                    source=item.get("source", ""),
                    trust_score=item.get("trust_score", 0.5),
                    enforcement=item.get("enforcement", "recommended"),
                )
            )
            self._finding_counter += 1

        for item in data.get("framework_findings", []):
            self.framework_findings.append(
                ResearchFinding(
                    id=item.get("id", f"finding-{self._finding_counter}"),
                    track=item.get("track", "2"),
                    title=item.get("title", ""),
                    description=item.get("description", ""),
                    source=item.get("source", ""),
                    trust_score=item.get("trust_score", 0.5),
                    enforcement=item.get("enforcement", "recommended"),
                )
            )
            self._finding_counter += 1

        self.enterprise_patterns = data.get("enterprise_patterns", {})

        for item in data.get("deployment_standards", []):
            self.deployment_standards.append(
                ResearchFinding(
                    id=item.get("id", f"finding-{self._finding_counter}"),
                    track=item.get("track", "5"),
                    title=item.get("title", ""),
                    description=item.get("description", ""),
                    source=item.get("source", ""),
                    trust_score=item.get("trust_score", 0.5),
                    enforcement=item.get("enforcement", "recommended"),
                )
            )
            self._finding_counter += 1

        logger.info(
            f"Research complete: {len(self.security_findings)} security, {len(self.framework_findings)} framework"
        )

    def _to_dict(self) -> Dict[str, Any]:
        return {
            "security_findings": [asdict(f) for f in self.security_findings],
            "framework_findings": [asdict(f) for f in self.framework_findings],
            "enterprise_patterns": self.enterprise_patterns,
            "deployment_standards": [asdict(f) for f in self.deployment_standards],
            "research_stats": {
                "total_findings": len(self.security_findings)
                + len(self.framework_findings)
                + len(self.deployment_standards),
                "llm_calls": self._llm_calls,
            },
        }


def conduct_research(tech_stack: Dict[str, Any]) -> Dict[str, Any]:
    agent = ResearchAgent()
    return agent.conduct_research(tech_stack)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sample_stack = {
        "stack_recommendations": [{"layer": "Backend", "technology": "FastAPI"}]
    }
    result = conduct_research(sample_stack)
    print(f"Research: {result['research_stats']['total_findings']} findings")
