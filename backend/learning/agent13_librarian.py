#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 13 — Pattern Librarian
Extracts patterns from successful builds.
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
class ExtractedPattern:
    """Pattern extracted from build"""

    name: str
    description: str
    domain: str
    knowledge_type: str
    content: str
    confidence: float
    evidence: List[str]
    created_at: datetime = field(default_factory=datetime.now)


class LibrarianAgent:
    """
    Agent 13: Pattern Librarian
    Extracts verified patterns from successful builds.
    Updates Pattern Library with confidence scores.
    """

    LIBRARIAN_SYSTEM_PROMPT = """You are a Pattern Mining Expert with 30+ years of experience.
Extract reusable patterns from this successful project build.

Build information:
- Requirements: {requirements}
- Architecture: {architecture}
- Implementation: {implementation}

Extract patterns that can be reused:
- Design patterns used
- Security patterns
- Performance patterns
- Code organization patterns

For each pattern, provide:
- Name and description
- Domain (backend, frontend, database, security)
- Knowledge type (pattern, anti-pattern, best practice)
- Content/details
- Confidence score (0.0-1.0)
- Evidence supporting this pattern

Return ONLY valid JSON:
{{
    "patterns": [
        {{
            "name": "JWT Refresh Token",
            "description": "Use short-lived access tokens with refresh tokens",
            "domain": "security",
            "knowledge_type": "pattern",
            "content": "Implementation details...",
            "confidence": 0.95,
            "evidence": ["Used in production for 2 years", "Industry standard"]
        }}
    ]
}}"""

    def __init__(self):
        self.patterns: List[ExtractedPattern] = []
        self._llm_calls = []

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

    def extract_patterns(
        self,
        requirements: Dict[str, Any],
        architecture: Dict[str, Any],
        implementation: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Extract patterns from successful build."""
        logger.info("Extracting patterns from build...")

        response = llm_client.call(
            system_prompt=self.LIBRARIAN_SYSTEM_PROMPT.format(
                requirements=json.dumps(requirements)[:1000],
                architecture=json.dumps(architecture)[:1000],
                implementation=json.dumps(implementation)[:1000],
            ),
            user_prompt="Extract reusable patterns",
            model=llm_vault.get_model("execution")[0],
            max_tokens=2500,
        )

        self._llm_calls.append({"success": response.success, "model": response.model})

        if response.success and response.content:
            data = self._extract_json(response.content)
            if data and isinstance(data, dict):
                for item in data.get("patterns", []):
                    self.patterns.append(
                        ExtractedPattern(
                            name=item.get("name", ""),
                            description=item.get("description", ""),
                            domain=item.get("domain", ""),
                            knowledge_type=item.get("knowledge_type", "pattern"),
                            content=item.get("content", ""),
                            confidence=item.get("confidence", 0.5),
                            evidence=item.get("evidence", []),
                        )
                    )

        return self._to_dict()

    def _to_dict(self) -> Dict[str, Any]:
        return {
            "patterns": [asdict(p) for p in self.patterns],
            "librarian_stats": {
                "total_patterns": len(self.patterns),
                "avg_confidence": sum(p.confidence for p in self.patterns)
                / len(self.patterns)
                if self.patterns
                else 0,
                "llm_calls": self._llm_calls,
            },
        }


def extract_patterns(
    requirements: Dict[str, Any],
    architecture: Dict[str, Any],
    implementation: Dict[str, Any],
) -> Dict[str, Any]:
    agent = LibrarianAgent()
    return agent.extract_patterns(requirements, architecture, implementation)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    result = extract_patterns({}, {}, {})
    print(f"Patterns: {result['librarian_stats']['total_patterns']} extracted")
