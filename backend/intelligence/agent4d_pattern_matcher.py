#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 4D — Pattern Matcher
Matches requirements with patterns from Pattern Library.
Production-grade implementation.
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
class MatchedPattern:
    """Matched pattern from library"""

    pattern_id: str
    name: str
    description: str
    domain: str
    content: str
    confidence: float
    enforcement: str
    match_score: float


class PatternMatcherAgent:
    """
    Agent 4D: Pattern Matcher
    Queries pattern library and matches with requirements.
    Creates unified knowledge base.
    """

    MATCH_SYSTEM_PROMPT = """You are a Pattern Matching Expert with 30+ years of experience.
Match the requirements against known patterns from the pattern library.

Requirements to match:
{requirements}

Pattern Library (sample patterns):
- Authentication: JWT tokens, OAuth2, Session-based
- Database: Repository pattern, Active Record, Unit of Work
- API: RESTful design, GraphQL, WebSocket
- Frontend: Component-based, State management, Server-side rendering
- DevOps: CI/CD pipelines, Containerization, Infrastructure as Code

For each match, provide:
- Pattern ID and name
- Description
- Domain (authentication, database, api, etc.)
- Confidence score (0.0-1.0)
- Enforcement (required, recommended, optional)
- Match score (how well it matches)

Return ONLY valid JSON:
{{
    "matched_patterns": [
        {{
            "pattern_id": "PAT-001",
            "name": "JWT Authentication",
            "description": "JSON Web Token based authentication",
            "domain": "authentication",
            "content": "Use JWT with refresh tokens...",
            "confidence": 0.95,
            "enforcement": "required",
            "match_score": 0.9
        }}
    ],
    "unified_knowledge": {{
        "authentication": "JWT with refresh tokens recommended",
        "database": "Use SQLAlchemy ORM with repository pattern"
    }}
}}"""

    def __init__(self):
        self.matched_patterns: List[MatchedPattern] = []
        self.unified_knowledge: Dict[str, Any] = {}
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

    def match_patterns(
        self, requirements: Dict[str, Any], research_dossier: Dict[str, Any] = None
    ) -> Dict[str, Any]:
        """Match requirements with patterns."""
        logger.info("Matching patterns...")

        reqs_text = json.dumps(requirements)

        response = llm_client.call(
            system_prompt=self.MATCH_SYSTEM_PROMPT.format(requirements=reqs_text),
            user_prompt=f"MATCH:\n{reqs_text}",
            model=llm_vault.get_model("execution")[0],
            max_tokens=2500,
        )

        self._llm_calls.append({"success": response.success, "model": response.model})

        if response.success and response.content:
            data = self._extract_json(response.content)
            if data and isinstance(data, dict):
                for item in data.get("matched_patterns", []):
                    self.matched_patterns.append(
                        MatchedPattern(
                            pattern_id=item.get("pattern_id", ""),
                            name=item.get("name", ""),
                            description=item.get("description", ""),
                            domain=item.get("domain", ""),
                            content=item.get("content", ""),
                            confidence=item.get("confidence", 0.5),
                            enforcement=item.get("enforcement", "recommended"),
                            match_score=item.get("match_score", 0.5),
                        )
                    )
                self.unified_knowledge = data.get("unified_knowledge", {})

        return self._to_dict()

    def _to_dict(self) -> Dict[str, Any]:
        return {
            "matched_patterns": [asdict(p) for p in self.matched_patterns],
            "unified_knowledge": self.unified_knowledge,
            "pattern_stats": {
                "total_matches": len(self.matched_patterns),
                "llm_calls": self._llm_calls,
            },
        }


def match_patterns(
    requirements: Dict[str, Any], research_dossier: Dict[str, Any] = None
) -> Dict[str, Any]:
    agent = PatternMatcherAgent()
    return agent.match_patterns(requirements, research_dossier)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sample_req = {"functional_requirements": [{"requirement": "User authentication"}]}
    result = match_patterns(sample_req)
    print(f"Matched: {result['pattern_stats']['total_matches']} patterns")
