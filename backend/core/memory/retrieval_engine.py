#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Memory Retrieval Engine
The single function called before every agent LLM invocation.
Assembles context from all four memory systems.
Prioritises relevance. Respects budget. Never dumps everything.
"""

from typing import Dict, Any, List, Optional, Any
import tiktoken

enc = tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str) -> int:
    return len(enc.encode(str(text)))


# Context budgets for different agents (in tokens)
CONTEXT_BUDGETS = {
    "agent_4b": 8_000,
    "agent_4c": 12_000,
    "agent_4d": 8_000,
    "agent_5": 40_000,
    "agent_6": 30_000,
    "agent_7": 16_000,
    "agent_8": 20_000,
    "agent_8b": 24_000,
    "agent_9": 18_000,
    "agent_10": 14_000,
    "agent_11": 22_000,
    "agent_12": 8_000,
    "agent_13": 16_000,
}


class MemoryRetrievalEngine:
    """
    The single function called before every agent LLM invocation.
    Assembles context from all four memory systems.
    Prioritises relevance. Respects budget. Never dumps everything.
    """

    def __init__(
        self,
        episodic: Optional[Any] = None,
        semantic: Optional[Any] = None,
        procedural: Optional[Any] = None,
        embedding_fn=None,
    ):
        self.episodic = episodic
        self.semantic = semantic
        self.procedural = procedural
        self.embed = embedding_fn

    async def assemble(
        self,
        agent_name: str,
        task: Dict[str, Any],
        state: Dict[str, Any],
        registry=None,
    ) -> Any:  # Returns AssembledContext
        """
        Assemble context from all memory systems for an agent
        """
        # Import here to avoid circular imports
        from .token_budget_manager import TokenBudgetManager, AssembledContext

        try:
            from .procedural_memory import procedural_memory
        except ImportError:
            procedural_memory = None

        # Use provided procedural memory or fall back to global instance
        procedural = self.procedural or procedural_memory

        budget = CONTEXT_BUDGETS.get(agent_name, 16_000)
        slots = TokenBudgetManager(total_budget=budget)
        domain = task.get("domain", "backend")

        # ── LAYER 1: WORKING MEMORY (SACRED) ─────────────────
        slots.add_sacred("task_brief", self._format_task(task))
        if procedural:
            slots.add_sacred("procedural", procedural.get_for_domain(domain))

        # ── LAYER 2: EPISODIC MEMORY (relevance-retrieved) ───
        if self.episodic and state.get("project_id"):
            try:
                episodes = await self.episodic.retrieve_relevant(
                    project_id=state["project_id"],
                    current_task=task,
                    token_budget=slots.remaining(after="sacred") // 3,
                    embedding_fn=self.embed,
                )
                if episodes:
                    slots.add_high("project_history", self._format_episodes(episodes))
            except Exception:
                # If episodic store fails, continue without it
                pass

        # Key interfaces from dependency tasks
        if task.get("depends_on") and self.episodic and state.get("project_id"):
            try:
                interfaces = await self.episodic.get_interfaces(
                    project_id=state["project_id"],
                    task_ids=task["depends_on"],
                )
                if interfaces:
                    slots.add_high(
                        "dependency_interfaces", self._format_interfaces(interfaces)
                    )
            except Exception:
                # If episodic store fails, continue without it
                pass

        # ── LAYER 3: SEMANTIC MEMORY (knowledge-retrieved) ───
        if self.semantic:
            try:
                patterns = await self.semantic.query(
                    query=task["title"],
                    domain=domain,
                    knowledge_type="patterns",
                    max_results=4,
                    min_confidence=0.78,
                    embedding_fn=self.embed,
                )
                if patterns:
                    slots.add_high(
                        "relevant_patterns", self._format_knowledge(patterns)
                    )

                security = await self.semantic.query(
                    query=task["title"],
                    domain="security",
                    knowledge_type="security",
                    max_results=3,
                    min_confidence=0.80,
                    embedding_fn=self.embed,
                )
                if security:
                    slots.add_high(
                        "security_requirements", self._format_knowledge(security)
                    )

                anti = await self.semantic.query(
                    query=domain + " common mistakes deprecated patterns",
                    domain=domain,
                    knowledge_type="anti_pattern",
                    max_results=6,
                    min_confidence=0.88,
                    embedding_fn=self.embed,
                )
                if anti:
                    slots.add_medium("patterns_to_avoid", self._format_anti(anti))
            except Exception:
                # If semantic store fails, continue without it
                pass

        # ── LAYER 4: CONTRACTS (task-specific only) ───────────
        if registry:
            try:
                contracts = registry.get_contracts_for_task(task)
                if contracts:
                    slots.add_high("contracts", self._format_contracts(contracts))
            except Exception:
                # If registry fails, continue without it
                pass

        # ── TECH STACK COMPACT ────────────────────────────────
        slots.add_medium(
            "tech_stack", self._format_stack_compact(state.get("tech_stack", {}))
        )

        return slots.build()

    def _format_task(self, task: Dict[str, Any]) -> str:
        """Format task information for working memory"""
        criteria = "\n".join(f"  - {c}" for c in task.get("acceptance_criteria", []))
        return (
            f"TASK: {task['task_id']} — {task['title']}\n"
            f"FILE: {task['file_path']}\n"
            f"REQUIREMENTS: {', '.join(task.get('req_ids', []))}\n"
            f"ACCEPTANCE CRITERIA:\n{criteria}"
        )

    def _format_episodes(self, episodes: List[Dict[str, Any]]) -> str:
        """Format episodic memories for inclusion in context"""
        if not episodes:
            return ""

        formatted = []
        for episode in episodes:
            formatted.append(
                f"- {episode.get('title', '')}: {episode.get('decision_made', '')}"
            )
        return "\n".join(formatted)

    def _format_interfaces(self, interfaces: List[Dict[str, Any]]) -> str:
        """Format key interfaces from dependency tasks"""
        if not interfaces:
            return ""

        formatted = []
        for interface in interfaces:
            task_id = interface.get("task_id", "")
            title = interface.get("title", "")
            key_interfaces = interface.get("key_interfaces", {})
            formatted.append(f"Task {task_id} ({title}): {key_interfaces}")
        return "\n".join(formatted)

    def _format_knowledge(self, knowledge_items: List[Dict[str, Any]]) -> str:
        """Format knowledge items from semantic memory"""
        if not knowledge_items:
            return ""

        formatted = []
        for item in knowledge_items:
            content = item.get("content", "")
            confidence = item.get("confidence", 0.0)
            formatted.append(f"- {content} (confidence: {confidence:.2f})")
        return "\n".join(formatted)

    def _format_anti(self, anti_patterns: List[Dict[str, Any]]) -> str:
        """Format anti-patterns to avoid"""
        if not anti_patterns:
            return ""

        formatted = []
        for item in anti_patterns:
            content = item.get("content", "")
            confidence = item.get("confidence", 0.0)
            formatted.append(f"- {content} (confidence: {confidence:.2f})")
        return "\n".join(formatted)

    def _format_contracts(self, contracts: List[Dict[str, Any]]) -> str:
        """Format contracts from registry"""
        if not contracts:
            return ""

        formatted = []
        for contract in contracts:
            contract_type = contract.get("type", "Unknown")
            contract_id = contract.get("id", "Unknown")
            formatted.append(f"- {contract_type}: {contract_id}")
        return "\n".join(formatted)

    def _format_stack_compact(self, tech_stack: Dict[str, Any]) -> str:
        """Format technology stack compactly"""
        if not tech_stack:
            return "No technology stack specified"

        formatted = []
        for layer, tech in tech_stack.items():
            formatted.append(f"- {layer}: {tech}")
        return "\n".join(formatted)


# Global instance for easy access
memory_retrieval_engine = MemoryRetrievalEngine()
