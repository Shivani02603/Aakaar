#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 4B — Stack Identifier
Analyzes requirements to recommend technology stack.
Production-grade implementation with LLM.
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
class StackRecommendation:
    """Technology stack recommendation"""

    layer: str
    technology: str
    version: str
    justification: str
    alternatives: List[str]
    estimated_cost: str
    complexity: str


class StackIdentifierAgent:
    """
    Agent 4B: Stack Identifier
    Recommends technology stack based on requirements.
    Uses cheap model for cost efficiency.
    """

    STACK_SYSTEM_PROMPT = """You are a Tech Lead with 30+ years of experience selecting technology stacks.
Analyze requirements and recommend appropriate technology stack.

For each layer, recommend:
- Primary technology with version
- Justification
- Alternative options
- Estimated cost (free, low, medium, high)
- Complexity (low, medium, high)

Layers: Frontend, Backend, Database, DevOps, External Services

Requirements to analyze:
{requirements}

Return ONLY valid JSON:
{{
    "recommendations": [
        {{
            "layer": "Frontend",
            "technology": "React 18",
            "version": "18.x",
            "justification": "Industry standard, large ecosystem",
            "alternatives": ["Vue.js", "Svelte"],
            "estimated_cost": "free",
            "complexity": "medium"
        }}
    ],
    "total_complexity": "medium",
    "estimated_monthly_cost": "$50-100"
}}"""

    def __init__(self):
        self.recommendations: List[StackRecommendation] = []
        self.total_complexity: str = ""
        self.estimated_cost: str = ""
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

    def identify_stack(
        self, requirements: Dict[str, Any], sow: str = ""
    ) -> Dict[str, Any]:
        """Identify technology stack from requirements."""
        logger.info("Identifying technology stack...")

        reqs_text = json.dumps(requirements)

        response = llm_client.call(
            system_prompt=self.STACK_SYSTEM_PROMPT.format(requirements=reqs_text),
            user_prompt=f"REQUIREMENTS:\n{reqs_text}\n\nSOW:\n{sow}",
            model=llm_vault.get_model("execution")[0],
            max_tokens=2000,
        )

        self._llm_calls.append({"success": response.success, "model": response.model})

        if response.success and response.content:
            data = self._extract_json(response.content)
            if data and isinstance(data, dict):
                for item in data.get("recommendations", []):
                    self.recommendations.append(
                        StackRecommendation(
                            layer=item.get("layer", ""),
                            technology=item.get("technology", ""),
                            version=item.get("version", ""),
                            justification=item.get("justification", ""),
                            alternatives=item.get("alternatives", []),
                            estimated_cost=item.get("estimated_cost", ""),
                            complexity=item.get("complexity", ""),
                        )
                    )
                self.total_complexity = data.get("total_complexity", "")
                self.estimated_cost = data.get("estimated_monthly_cost", "")

        return self._to_dict()

    def _to_dict(self) -> Dict[str, Any]:
        return {
            "stack_recommendations": [asdict(r) for r in self.recommendations],
            "total_complexity": self.total_complexity,
            "estimated_monthly_cost": self.estimated_cost,
            "llm_calls": self._llm_calls,
        }


def identify_stack(requirements: Dict[str, Any], sow: str = "") -> Dict[str, Any]:
    agent = StackIdentifierAgent()
    return agent.identify_stack(requirements, sow)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sample_req = {
        "functional_requirements": [
            {"requirement": "User management"},
            {"requirement": "Product catalog"},
        ]
    }
    result = identify_stack(sample_req)
    print(f"Stack: {len(result['stack_recommendations'])} recommendations")
