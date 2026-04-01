#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Episodic Store Implementation
Records every completed agent action with a semantic embedding.
Retrieves the most relevant past actions by similarity — not recency.
"""

from dataclasses import dataclass
from typing import Optional, List, Dict, Any
import json

# Try to import asyncpg, but allow it to be None for type checking purposes
try:
    import asyncpg

    if asyncpg is not None:
        ASYNCPG_AVAILABLE = True
    else:
        ASYNCPG_AVAILABLE = False
except ImportError:
    # For environments where asyncpg is not available
    asyncpg = None  # type: ignore
    ASYNCPG_AVAILABLE = False


@dataclass
class EpisodicEvent:
    project_id: str
    task_id: str
    agent: str
    domain: str
    title: str
    decision_made: str  # the key implementation choice
    pattern_used: str  # which pattern from semantic memory
    outcome: str  # success | failed | retried
    files_created: List[str]
    req_ids: List[str]
    key_interfaces: Dict[str, Any]  # what other agents need from this task
    # e.g. {"auth_cookie": "access_token",
    #       "error_format": "{error,code,details}"}
    retry_count: int = 0
    created_at: Optional[str] = None


class EpisodicStore:
    """
    Records every completed agent action with a semantic embedding.
    Retrieves the most relevant past actions by similarity — not recency.
    This is how agents remember what happened 15 tasks ago.
    """

    def __init__(self, pool: Any = None):
        self.pool = pool

    async def record(self, event: EpisodicEvent, embedding_fn) -> None:
        """
        Record an episodic event with its semantic embedding
        """
        # If no database connection, skip recording
        if not self.pool or not ASYNCPG_AVAILABLE:
            return

        text = f"{event.title} {event.decision_made} {event.pattern_used}"
        embedding = await embedding_fn(text)

        await self.pool.execute(
            """
            INSERT INTO episodic_memory (
                project_id, task_id, agent, domain, title,
                summary_text, embedding, decision_made, pattern_used,
                outcome, files_created, req_ids, key_interfaces,
                retry_count, created_at
            ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,NOW())
        """,
            event.project_id,
            event.task_id,
            event.agent,
            event.domain,
            event.title,
            text,
            json.dumps(embedding),
            event.decision_made,
            event.pattern_used,
            event.outcome,
            json.dumps(event.files_created),
            json.dumps(event.req_ids),
            json.dumps(event.key_interfaces),
            event.retry_count,
        )

    async def retrieve_relevant(
        self,
        project_id: str,
        current_task: Dict[str, Any],
        token_budget: int,
        min_similarity: float = 0.72,
        embedding_fn=None,
    ) -> List[Dict[str, Any]]:
        """
        Returns past events semantically similar to the current task.
        Only successful outcomes — no failed patterns.
        Capped to token_budget.
        """
        # If no database connection, return empty list
        if not self.pool or not ASYNCPG_AVAILABLE or not embedding_fn:
            return []

        query_text = (
            f"{current_task['title']} {' '.join(current_task.get('req_ids', []))}"
        )
        embedding = await embedding_fn(query_text)

        rows = await self.pool.fetch(
            """
            SELECT title, decision_made, pattern_used,
                   files_created, key_interfaces, domain,
                   1 - (embedding <=> $1::vector) AS similarity
            FROM episodic_memory
            WHERE project_id = $2
              AND outcome = 'success'
              AND 1 - (embedding <=> $1::vector) >= $3
            ORDER BY similarity DESC
            LIMIT 8
        """,
            json.dumps(embedding),
            project_id,
            min_similarity,
        )

        return self._trim_to_budget(rows, token_budget)

    async def get_interfaces(
        self, project_id: str, task_ids: List[str]
    ) -> List[Dict[str, Any]]:
        """
        Returns key_interfaces from specific dependency tasks.
        Used so Agent 9 knows exactly how Agent 8 built the API
        without reading raw Python files.
        """
        # If no database connection, return empty list
        if not self.pool or not ASYNCPG_AVAILABLE:
            return []

        rows = await self.pool.fetch(
            """
            SELECT task_id, title, key_interfaces
            FROM episodic_memory
            WHERE project_id = $1
              AND task_id = ANY($2)
              AND outcome = 'success'
        """,
            project_id,
            task_ids,
        )
        return [dict(r) for r in rows]

    def _trim_to_budget(self, rows: List, budget: int) -> List[Dict[str, Any]]:
        """
        Trim results to fit within token budget
        """
        result, used = [], 0
        for row in rows:
            item = dict(row)
            # Rough token estimation: 4 chars per token
            tokens = len(str(item)) // 4
            if used + tokens > budget:
                break
            result.append(item)
            used += tokens
        return result
