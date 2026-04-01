#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Working Memory
In-memory storage for current task context.
"""

import logging
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field
from datetime import datetime
from threading import Lock

logger = logging.getLogger(__name__)


@dataclass
class TaskBrief:
    """Current task context"""

    task_id: str
    title: str
    description: str
    acceptance_criteria: List[str]
    domain: str
    file_path: str
    req_ids: List[str] = field(default_factory=list)
    depends_on: List[str] = field(default_factory=list)


@dataclass
class TechStackCompact:
    """Compressed tech stack for working memory"""

    backend: str = ""
    frontend: str = ""
    database: str = ""
    devops: str = ""


class WorkingMemory:
    """
    In-memory working memory for current task.
    Thread-safe, not persisted.
    Size: ~2,000-4,000 tokens max.
    """

    def __init__(self, max_size: int = 4000):
        self.max_size = max_size
        self._lock = Lock()

        self._task: Optional[TaskBrief] = None
        self._tech_stack: TechStackCompact = TechStackCompact()
        self._context: Dict[str, Any] = {}
        self._history: List[Dict[str, Any]] = []

    def set_task(self, task: Dict[str, Any]) -> None:
        """Set current task"""
        with self._lock:
            self._task = TaskBrief(
                task_id=task.get("id", ""),
                title=task.get("title", ""),
                description=task.get("description", ""),
                acceptance_criteria=task.get("acceptance_criteria", []),
                domain=task.get("domain", "backend"),
                file_path=task.get("file_path", ""),
                req_ids=task.get("req_ids", []),
                depends_on=task.get("depends_on", []),
            )
            logger.info(f"Working memory: task set to {self._task.task_id}")

    def set_tech_stack(self, tech_stack: Dict[str, Any]) -> None:
        """Set tech stack compact"""
        with self._lock:
            stack = tech_stack.get("technology_stack", [])
            for item in stack:
                layer = item.get("layer", "").lower()
                tech = item.get("technology", "")
                if layer == "backend":
                    self._tech_stack.backend = tech
                elif layer == "frontend":
                    self._tech_stack.frontend = tech
                elif layer == "database":
                    self._tech_stack.database = tech
                elif layer == "devops":
                    self._tech_stack.devops = tech

    def set_context(self, key: str, value: Any) -> None:
        """Set context value"""
        with self._lock:
            self._context[key] = value

    def get_context(self, key: str, default: Any = None) -> Any:
        """Get context value"""
        with self._lock:
            return self._context.get(key, default)

    def add_to_history(self, event: Dict[str, Any]) -> None:
        """Add event to history"""
        with self._lock:
            event["timestamp"] = datetime.now().isoformat()
            self._history.append(event)

            if len(self._history) > 20:
                self._history = self._history[-20:]

    def get_task_brief(self) -> str:
        """Get formatted task brief"""
        with self._lock:
            if not self._task:
                return "No task set"

            criteria = "\n".join(f"  - {c}" for c in self._task.acceptance_criteria)

            return f"""
TASK: {self._task.task_id} — {self._task.title}
FILE: {self._task.file_path}
DOMAIN: {self._task.domain}
REQUIREMENTS: {", ".join(self._task.req_ids) or "None"}
ACCEPTANCE CRITERIA:
{criteria}
DEPENDENCIES: {", ".join(self._task.depends_on) or "None"}
""".strip()

    def get_tech_stack_compact(self) -> str:
        """Get formatted tech stack"""
        with self._lock:
            return f"""
TECH STACK:
  Backend: {self._tech_stack.backend or "TBD"}
  Frontend: {self._tech_stack.frontend or "TBD"}
  Database: {self._tech_stack.database or "TBD"}
  DevOps: {self._tech_stack.devops or "TBD"}
""".strip()

    def get_context_summary(self) -> str:
        """Get formatted context summary"""
        with self._lock:
            if not self._context:
                return "No context"

            lines = []
            for key, value in self._context.items():
                if isinstance(value, dict):
                    lines.append(f"{key}: {len(value)} items")
                elif isinstance(value, list):
                    lines.append(f"{key}: {len(value)} items")
                else:
                    lines.append(f"{key}: {str(value)[:50]}")

            return "\n".join(lines)

    def clear(self) -> None:
        """Clear working memory"""
        with self._lock:
            self._task = None
            self._context = {}
            self._history = []
            logger.info("Working memory cleared")

    def get_all(self) -> Dict[str, Any]:
        """Get all working memory as dict"""
        with self._lock:
            return {
                "task": {
                    "task_id": self._task.task_id if self._task else None,
                    "title": self._task.title if self._task else None,
                    "description": self._task.description if self._task else None,
                    "acceptance_criteria": self._task.acceptance_criteria
                    if self._task
                    else [],
                    "domain": self._task.domain if self._task else None,
                    "file_path": self._task.file_path if self._task else None,
                    "req_ids": self._task.req_ids if self._task else [],
                    "depends_on": self._task.depends_on if self._task else [],
                },
                "tech_stack": {
                    "backend": self._tech_stack.backend,
                    "frontend": self._tech_stack.frontend,
                    "database": self._tech_stack.database,
                    "devops": self._tech_stack.devops,
                },
                "context": self._context,
                "history": self._history,
            }

    def estimate_tokens(self) -> int:
        """Estimate token count"""
        with self._lock:
            text = self.get_task_brief() + "\n"
            text += self.get_tech_stack_compact() + "\n"
            text += self.get_context_summary()

            return len(text) // 4


working_memory = WorkingMemory()
