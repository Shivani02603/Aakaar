"""
Cost Tracker
============
Budget enforcement per project.
Tracks LLM costs and enforces spending limits.
"""

import logging
from typing import Dict, Any, Optional
from dataclasses import dataclass, field
from datetime import datetime
from collections import defaultdict
import json
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class CostEntry:
    """Single cost entry"""

    project_id: str
    agent: str
    model: str
    input_tokens: int
    output_tokens: int
    cost: float
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class ProjectBudget:
    """Budget tracking for a project"""

    limit: float
    spent: float = 0.0
    entries: list = field(default_factory=list)

    @property
    def remaining(self) -> float:
        return max(0, self.limit - self.spent)

    @property
    def percent_used(self) -> float:
        return (self.spent / self.limit * 100) if self.limit > 0 else 0


class CostTracker:
    """
    Tracks LLM costs per project and enforces budget limits.
    """

    def __init__(self, default_limit: float = 25.0):
        self.default_limit = default_limit
        self._budgets: Dict[str, ProjectBudget] = {}
        self._storage_path = Path("./pipeline_state/costs")

    def get_budget(self, project_id: str) -> ProjectBudget:
        """Get or create budget for project."""
        if project_id not in self._budgets:
            from backend.core.config import get_settings

            settings = get_settings()
            self._budgets[project_id] = ProjectBudget(
                limit=settings.project_budget_limit
            )
        return self._budgets[project_id]

    async def track_cost(
        self,
        project_id: str,
        agent: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cost: float,
    ) -> None:
        """Track a cost entry and enforce budget."""
        budget = self.get_budget(project_id)

        entry = CostEntry(
            project_id=project_id,
            agent=agent,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost=cost,
        )

        budget.entries.append(entry)
        budget.spent += cost

        logger.info(
            f"Cost tracked: project={project_id}, agent={agent}, "
            f"cost=${cost:.4f}, total_spent=${budget.spent:.2f}/${budget.limit:.2f}"
        )

        await self._save_entry(entry)

        if budget.spent >= budget.limit:
            logger.warning(
                f"Budget exceeded for project {project_id}: "
                f"${budget.spent:.2f} >= ${budget.limit:.2f}"
            )

    def can_spend(self, project_id: str, estimated_cost: float = 0.01) -> bool:
        """Check if project can afford an estimated cost."""
        budget = self.get_budget(project_id)
        return (budget.spent + estimated_cost) <= budget.limit

    def get_project_stats(self, project_id: str) -> Dict[str, Any]:
        """Get cost statistics for a project."""
        budget = self.get_budget(project_id)

        by_agent = defaultdict(lambda: {"cost": 0.0, "calls": 0})
        by_model = defaultdict(lambda: {"cost": 0.0, "tokens": 0})

        for entry in budget.entries:
            by_agent[entry.agent]["cost"] += entry.cost
            by_agent[entry.agent]["calls"] += 1
            by_model[entry.model]["cost"] += entry.cost
            by_model[entry.model]["tokens"] += entry.input_tokens + entry.output_tokens

        return {
            "project_id": project_id,
            "limit": budget.limit,
            "spent": budget.spent,
            "remaining": budget.remaining,
            "percent_used": budget.percent_used,
            "by_agent": dict(by_agent),
            "by_model": dict(by_model),
            "total_calls": len(budget.entries),
        }

    def get_all_stats(self) -> Dict[str, Any]:
        """Get statistics for all projects."""
        total_spent = sum(b.spent for b in self._budgets.values())
        return {
            "total_projects": len(self._budgets),
            "total_spent": total_spent,
            "projects": {
                pid: {"spent": b.spent, "limit": b.limit}
                for pid, b in self._budgets.items()
            },
        }

    async def _save_entry(self, entry: CostEntry) -> None:
        """Persist cost entry to disk."""
        try:
            self._storage_path.mkdir(parents=True, exist_ok=True)
            file_path = self._storage_path / f"{entry.project_id}.jsonl"
            with open(file_path, "a") as f:
                f.write(
                    json.dumps(
                        {
                            "timestamp": entry.timestamp.isoformat(),
                            "project_id": entry.project_id,
                            "agent": entry.agent,
                            "model": entry.model,
                            "input_tokens": entry.input_tokens,
                            "output_tokens": entry.output_tokens,
                            "cost": entry.cost,
                        }
                    )
                    + "\n"
                )
        except Exception as e:
            logger.warning(f"Failed to save cost entry: {e}")

    async def load_project_costs(self, project_id: str) -> None:
        """Load cost history for a project from disk."""
        file_path = self._storage_path / f"{project_id}.jsonl"
        if not file_path.exists():
            return

        budget = self.get_budget(project_id)
        try:
            with open(file_path) as f:
                for line in f:
                    data = json.loads(line)
                    budget.spent += data.get("cost", 0)
        except Exception as e:
            logger.warning(f"Failed to load cost history: {e}")


cost_tracker = CostTracker()
