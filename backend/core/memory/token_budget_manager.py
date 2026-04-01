#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Token Budget Manager
Fills context like a knapsack.
Sacred slots define minimum viable context — always fit.
High priority fills next. Medium fills remainder.
Never exceeds total budget. Never trims sacred.
When high-priority content is too large: truncate, don't skip.
"""

import tiktoken
from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Optional


enc = tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str) -> int:
    return len(enc.encode(str(text)))


@dataclass
class AssembledContext:
    sections: Dict[str, str] = field(default_factory=dict)
    total_tokens: int = 0
    budget: int = 0
    utilisation: float = 0.0

    def to_prompt(self) -> str:
        parts = []
        for key, content in self.sections.items():
            parts.append(f"=== {key.upper().replace('_', ' ')} ===\n{content}")
        return "\n\n".join(parts)


class TokenBudgetManager:
    """
    Fills context like a knapsack.
    Sacred slots define minimum viable context — always fit.
    High priority fills next. Medium fills remainder.
    Never exceeds total budget. Never trims sacred.
    When high-priority content is too large: truncate, don't skip.
    """

    def __init__(self, total_budget: int):
        self.total_budget = total_budget
        self._sacred: List[Tuple[str, str, int]] = []
        self._high: List[Tuple[str, str, int]] = []
        self._medium: List[Tuple[str, str, int]] = []

    def add_sacred(self, key: str, content: str) -> None:
        t = count_tokens(content)
        self._sacred.append((key, content, t))

    def add_high(self, key: str, content: str) -> None:
        if not content or not content.strip():
            return
        t = count_tokens(content)
        self._high.append((key, content, t))

    def add_medium(self, key: str, content: str) -> None:
        if not content or not content.strip():
            return
        t = count_tokens(content)
        self._medium.append((key, content, t))

    def remaining(self, after: str = "sacred") -> int:
        used = sum(t for _, _, t in self._sacred)
        if after in ("high", "medium"):
            used += sum(t for _, _, t in self._high)
        if after == "medium":
            used += sum(t for _, _, t in self._medium)
        return max(0, self.total_budget - used)

    def build(self) -> AssembledContext:
        sections, used = {}, 0

        # Sacred: always
        for key, content, tokens in self._sacred:
            sections[key] = content
            used += tokens

        # High: fill to budget, truncate last item if needed
        for key, content, tokens in self._high:
            if used + tokens <= self.total_budget:
                sections[key] = content
                used += tokens
            else:
                available = self.total_budget - used - 100  # Leave some buffer
                if available > 300:
                    truncated = enc.decode(enc.encode(content)[:available])
                    sections[key] = truncated + "\n[truncated to fit budget]"
                    used = self.total_budget
                break

        # Medium: whatever remains
        for key, content, tokens in self._medium:
            if used + tokens <= self.total_budget:
                sections[key] = content
                used += tokens

        return AssembledContext(
            sections=sections,
            total_tokens=used,
            budget=self.total_budget,
            utilisation=used / self.total_budget if self.total_budget > 0 else 0.0,
        )


# Global instance for easy access
token_budget_manager = TokenBudgetManager(total_budget=16000)  # Default budget
