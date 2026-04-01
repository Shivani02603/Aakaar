#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Semantic Store Implementation
Queryable knowledge store.
Populated from Research Dossier (Agent 4D) and Pattern Library (Agent 13).
Agents query for exactly what they need — not receive everything.
"""

from typing import List, Dict, Any, Optional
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


class SemanticStore:
    """
    Queryable knowledge store.
    Populated from Research Dossier (Agent 4D) and Pattern Library (Agent 13).
    Agents query for exactly what they need — not receive everything.
    """

    def __init__(self, pool: Optional[Any] = None):
        self.pool = pool

    async def query(
        self,
        query: str,
        domain: str,
        knowledge_type: str = "all",
        max_results: int = 5,
        min_confidence: float = 0.70,
        embedding_fn=None,
    ) -> List[Dict[str, Any]]:
        """
        Query semantic memory for relevant knowledge
        """
        # If no database connection or no embedding function, return empty list
        if not self.pool or not ASYNCPG_AVAILABLE or not embedding_fn:
            return []

        embedding = await embedding_fn(query)
        rows = await self.pool.fetch(
            """
            SELECT content, knowledge_type, source, confidence,
                   enforcement,
                   1 - (embedding <=> $1::vector) AS similarity
            FROM semantic_memory
            WHERE (domain = $2 OR domain = 'all')
              AND ($3 = 'all' OR knowledge_type = $3)
              AND confidence >= $4
              AND deprecated = FALSE
            ORDER BY similarity DESC, confidence DESC
            LIMIT $5
        """,
            json.dumps(embedding),
            domain,
            knowledge_type,
            min_confidence,
            max_results,
        )
        return [dict(r) for r in rows]

    async def store_from_dossier(
        self, dossier: Dict[str, Any], project_id: str, embedding_fn
    ) -> None:
        """Index entire Research Dossier into semantic memory."""
        # If no database connection or no embedding function, skip storing
        if not self.pool or not ASYNCPG_AVAILABLE or not embedding_fn:
            return

        for finding in dossier.get("security_findings", []):
            await self._index(
                content=(
                    f"{finding['component']}: {finding['description']}. "
                    f"Recommendation: {finding['recommendation']}"
                ),
                domain="security",
                knowledge_type="security",
                source=finding["source"],
                confidence=finding["trust_score"],
                enforcement=finding["enforcement"],
                project_id=project_id,
                embedding_fn=embedding_fn,
            )

        for domain, pattern in dossier.get("enterprise_patterns", {}).items():
            await self._index(
                content=f"{pattern['pattern_name']}: {pattern['implementation']}",
                domain=domain,
                knowledge_type="patterns",
                source=str(pattern["sources"]),
                confidence=pattern["trust_score"],
                enforcement=pattern["enforcement"],
                project_id=project_id,
                embedding_fn=embedding_fn,
            )

        for deprecated in dossier.get("deprecated_patterns_blacklist", []):
            await self._index(
                content=f"NEVER USE: {deprecated}",
                domain="all",
                knowledge_type="anti_pattern",
                source="research_dossier",
                confidence=1.0,
                enforcement="hard_reject",
                project_id=project_id,
                embedding_fn=embedding_fn,
            )

    async def _index(
        self,
        content: str,
        domain: str,
        knowledge_type: str,
        source: str,
        confidence: float,
        enforcement: str,
        project_id: str,
        embedding_fn,
    ) -> None:
        """Internal method to store content in semantic memory"""
        # If no database connection or no embedding function, skip storing
        if not self.pool or not ASYNCPG_AVAILABLE or not embedding_fn:
            return

        embedding = await embedding_fn(content)
        await self.pool.execute(
            """
            INSERT INTO semantic_memory (
                content, domain, knowledge_type, source, confidence,
                enforcement, project_id, embedding, deprecated,
                created_at, verified_at
            ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,FALSE,NOW(),NOW())
            ON CONFLICT (content_hash)
            DO UPDATE SET verified_at=NOW(), confidence=GREATEST(
                semantic_memory.confidence, EXCLUDED.confidence
            )
        """,
            content,
            domain,
            knowledge_type,
            source,
            confidence,
            enforcement,
            project_id,
            json.dumps(embedding),
        )


# For backward compatibility and testing
semantic_store = SemanticStore()
