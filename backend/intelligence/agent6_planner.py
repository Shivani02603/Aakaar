#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 6 — WBS Planner
Module-per-chunk Work Breakdown Structure based on the proven notebook approach.

Key design principles (from full_context_hil_brd_to_wbs_FINAL_v2):
  - One LLM chunk per in-scope module (dynamic, based on scope matrix)
  - Every task cites its requirement ID (FR-xxx, NFR-xxx, INT-xxx)
  - Every task has one concrete acceptance criterion
  - Task IDs: WBS-{MODULE_ABBREV}-001
  - Task types: Design / Backend / Frontend / Mobile / DevOps / QA / Docs
  - Priorities: Must Have / Should Have / Could Have
  - Story points: Fibonacci (1/2/3/5/8/13)
  - Max 12 tasks per module; effort in working days
  - Final chunk: overall summary, critical path, team allocation, top-5 risks
  - Primary model: NVIDIA Nemotron Super 120B (1M context, free via NIM API)
"""

import re
import logging
from typing import Dict, Any, List
from dataclasses import dataclass, field, asdict
from datetime import datetime

from backend.core.llm_client import llm_client

logger = logging.getLogger(__name__)

NVIDIA_MODEL = "nvidia/nemotron-3-super-120b-a12b"
FALLBACK_MODEL = "groq/llama-3.3-70b-versatile"

# ── System prompt ─────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are a senior project manager creating a Work Breakdown Structure.

ABSOLUTE RULES:
1. Generate tasks ONLY for modules IN SCOPE from the scope matrix — no exceptions
2. If a module is OUT OF SCOPE, return only: 'OUT OF SCOPE — no tasks generated'
3. Every task must cite at least one requirement ID (FR-xxx, NFR-xxx, INT-xxx)
4. Every task must have one acceptance criterion — one line defining done
5. Effort must be realistic for team size and timeline in the BRD
6. Dependencies must use task IDs from the same WBS — no free-text
7. If FEEDBACK is provided, apply it to all tasks"""


# ── Per-module chunk template ─────────────────────────────────────────────────

def make_module_chunk(module_name: str, module_abbrev: str) -> Dict[str, str]:
    abbrev4 = re.sub(r"[^A-Z]", "", module_name.upper())[:4] or module_abbrev
    return {
        "label": f"WBS — {module_name}",
        "module": module_name,
        "abbrev": module_abbrev,
        "instruction": (
            f"Generate WBS for module: **{module_name}**\n\n"
            f"Check: is {module_name} IN SCOPE in the scope matrix?\n"
            f"- OUT OF SCOPE → return: 'OUT OF SCOPE — no tasks generated'\n"
            f"- IN SCOPE → generate the table:\n\n"
            f"| Task ID | Task | Description | Req ID | Type | Effort (days) | Story Points | Priority | Role | Dependencies | Acceptance Criteria |\n"
            f"|---|---|---|---|---|---|---|---|---|---|---|\n\n"
            f"Task IDs: WBS-{abbrev4}-001 format\n"
            f"Type: Design/Backend/Frontend/Mobile/DevOps/QA/Docs\n"
            f"Priority: Must Have/Should Have/Could Have\n"
            f"Story Points: 1/2/3/5/8/13\n"
            f"Max 12 tasks. Concise descriptions.\n"
            f"End with: **Summary: X tasks | Y days | Z story-points**"
        ),
    }


# ── Summary chunk ─────────────────────────────────────────────────────────────

CHUNK_SUMMARY = {
    "label": "Project Summary",
    "instruction": """Based ONLY on WBS sections above:
## Effort Summary
| Module | Tasks | Effort (days) | Story Points | Primary Role |
|---|---|---|---|---|
## Overall Totals
**Total tasks:** | **Total effort (days):** | **Total story points:** | **Duration (weeks):**
## Critical Path
Task ID → Task ID → Task ID  (total: X weeks)
## Milestone to WBS Mapping
| SOW Milestone ID | Milestone | WBS Tasks Included |
|---|---|---|
## Top 5 Delivery Risks
| Risk | Module | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
## Team Allocation
| Role | Headcount | Modules |
|---|---|---|""",
}


# ── Dataclasses (backward-compat) ─────────────────────────────────────────────

@dataclass
class WBSTask:
    id: str
    module: str
    task: str
    description: str
    req_id: str
    type: str
    effort_days: float
    story_points: int
    priority: str
    role: str
    dependencies: List[str]
    acceptance_criterion: str
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class WorkPackage:
    id: str
    name: str
    description: str
    effort_estimate: float
    dependencies: List[str]
    assigned_to: str
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class Task:
    """Kept for backward compatibility with orchestrator."""
    id: str
    work_package_id: str
    agent: str
    title: str
    description: str
    acceptance_criteria: List[str]
    req_ids: List[str]
    domain: str
    depends_on: List[str]
    estimated_effort: float
    priority: str
    created_at: datetime = field(default_factory=datetime.now)


# ── Agent ─────────────────────────────────────────────────────────────────────

class PlannerAgent:
    """
    Agent 6: WBS Planner — module-per-chunk approach.

    Dynamically builds one LLM chunk per in-scope module, giving each chunk
    the full context (BRD + requirements + architecture + all prior WBS sections).
    This ensures cross-module dependency awareness and consistent effort estimation.
    Primary model: NVIDIA Nemotron Super 120B (1M context, free via NIM API).
    """

    def __init__(self):
        self._raw_markdown: str = ""
        self._llm_calls: List[Dict[str, Any]] = []
        self.wbs_tasks: List[WBSTask] = []
        self.work_packages: List[WorkPackage] = []
        self.tasks: List[Task] = []
        self.coverage_matrix: List[Dict[str, Any]] = []

    # ── LLM call ─────────────────────────────────────────────────────────────

    def _call_llm(self, user_prompt: str, max_tokens: int = 3000, label: str = "") -> str:
        for model in (NVIDIA_MODEL, FALLBACK_MODEL):
            response = llm_client.call(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=user_prompt,
                model=model,
                max_tokens=max_tokens,
            )
            self._llm_calls.append({
                "label": label,
                "model": response.model,
                "success": response.success,
                "input_tokens": response.input_tokens,
                "output_tokens": response.output_tokens,
            })
            if response.success and response.content and len(response.content.strip()) > 20:
                return response.content.strip()
            logger.warning(f"[Agent6] {label}: model {model} failed, trying fallback")

        logger.error(f"[Agent6] {label}: all models failed")
        return f"[WBS GENERATION FAILED for {label}]"

    # ── Module extraction ─────────────────────────────────────────────────────

    def _extract_modules(
        self,
        scope: Dict[str, Any],
        architecture: Dict[str, Any],
    ) -> List[Dict[str, str]]:
        """
        Extract in-scope module names using an LLM call against the scope markdown,
        exactly like the reference notebook (Cell 13).
        Falls back to parsing the scope dict if LLM extraction fails.
        """
        import json as _json

        scope_text = scope.get("scope_markdown", "") or _json.dumps(scope, indent=2)

        # LLM-based extraction — same approach as the notebook
        raw = llm_client.call(
            system_prompt=(
                "You extract module names from a scope matrix. "
                "Return ONLY a valid JSON array of strings. "
                "No explanation, no markdown, just the array."
            ),
            user_prompt=(
                "From the scope matrix below, extract names of all IN-SCOPE modules/feature areas.\n"
                "Return ONLY: [\"Module A\", \"Module B\"]\n"
                "Do NOT include out-of-scope items.\n\n"
                f"=== SCOPE MATRIX ===\n{scope_text}\n==="
            ),
            model=NVIDIA_MODEL,
            max_tokens=400,
        )

        module_names: List[str] = []
        if raw.success and raw.content:
            try:
                match = re.search(r"\[.*?\]", raw.content, re.DOTALL)
                if match:
                    module_names = _json.loads(match.group())
            except Exception:
                pass

        # Fallback: parse scope dict directly
        if not module_names:
            seen: set = set()
            for feature in scope.get("in_scope_features", []):
                name = (
                    feature.get("feature_module")
                    or feature.get("feature")
                    or feature.get("name", "")
                ).strip()
                if name and name not in seen:
                    seen.add(name)
                    module_names.append(name)

        # Final fallback
        if not module_names:
            module_names = ["Core Backend", "Frontend UI", "Authentication", "Database", "DevOps"]

        modules = []
        for name in module_names:
            abbrev = self._make_abbrev(name)
            modules.append({"name": name, "abbrev": abbrev})

        logger.info(f"[Agent6] Modules: {[m['name'] for m in modules]}")
        return modules

    @staticmethod
    def _make_abbrev(name: str) -> str:
        """Derive a 2–5 char uppercase abbreviation from a module name."""
        words = re.sub(r"[^a-zA-Z\s]", "", name).split()
        if not words:
            return "MOD"
        if len(words) == 1:
            return words[0][:5].upper()
        # Acronym from first letter of each word
        return "".join(w[0] for w in words)[:5].upper()

    # ── Main method ───────────────────────────────────────────────────────────

    def create_plan(
        self,
        architecture: Dict[str, Any],
        tech_stack: Dict[str, Any],
        requirements: Dict[str, Any],
        scope: Dict[str, Any] = None,
        feedback: str = "",
    ) -> Dict[str, Any]:
        """
        Create full WBS using module-per-chunk approach.

        Each module chunk receives the full base context (BRD summary +
        requirements + architecture + scope matrix) plus all previously
        generated WBS sections, ensuring cross-module consistency.
        """
        logger.info("[Agent6] Starting module-per-chunk WBS generation")
        scope = scope or {}

        # Build base context matching the reference notebook format
        import json
        reqs_text = (
            requirements.get("requirements_markdown", "")
            or json.dumps(requirements, indent=2)
        )
        scope_text = (
            scope.get("scope_markdown", "")
            or json.dumps(scope, indent=2)
        )
        arch_text = json.dumps(architecture, indent=2)

        fb = f"\n\nHUMAN FEEDBACK — apply before generating:\n{feedback}" if feedback else ""
        base_context = (
            f"Scope matrix and architecture are primary inputs.{fb}\n\n"
            f"=== REQUIREMENTS REGISTER ===\n{reqs_text}\n=== END REQUIREMENTS ===\n\n"
            f"=== SCOPE MATRIX ===\n{scope_text}\n=== END SCOPE ===\n\n"
            f"=== ARCHITECTURE ===\n{arch_text}\n=== END ARCHITECTURE ==="
        )

        # Determine modules from scope matrix
        modules = self._extract_modules(scope, architecture)
        logger.info(f"[Agent6] Modules to plan: {[m['name'] for m in modules]}")

        accumulated = ""

        # One chunk per module
        for mod in modules:
            chunk = make_module_chunk(mod["name"], mod["abbrev"])
            carry = ""
            if accumulated:
                carry = (
                    f"\n\n=== PREVIOUSLY GENERATED WBS SECTIONS ===\n"
                    f"{accumulated}\n=== END ==="
                )
            user_prompt = f"{base_context}{carry}\n\n---\nTASK FOR THIS CALL ONLY:\n{chunk['instruction']}"

            logger.info(f"[Agent6] Generating WBS for module: {mod['name']}")
            result = self._call_llm(
                user_prompt=user_prompt,
                max_tokens=3000,
                label=chunk["label"],
            )
            section = f"### {chunk['label']}\n\n{result}"
            accumulated += f"\n\n{section}"

        # Final summary chunk
        summary_prompt = (
            f"{base_context}\n\n=== ALL MODULE WBS SECTIONS ===\n"
            f"{accumulated}\n=== END ===\n\n---\nTASK FOR THIS CALL ONLY:\n{CHUNK_SUMMARY['instruction']}"
        )
        logger.info("[Agent6] Generating overall WBS summary")
        summary_result = self._call_llm(
            user_prompt=summary_prompt,
            max_tokens=3000,
            label=CHUNK_SUMMARY["label"],
        )
        accumulated += f"\n\n### {CHUNK_SUMMARY['label']}\n\n{summary_result}"

        self._raw_markdown = accumulated
        logger.info("[Agent6] WBS generation complete — parsing tasks")
        self._parse_wbs_tasks(modules)
        self._build_compat_structures()

        return self._to_api_dict()

    # ── Parser ────────────────────────────────────────────────────────────────

    def _parse_wbs_tasks(self, modules: List[Dict[str, str]]) -> None:
        """Extract WBSTask rows from all module markdown tables."""
        for mod in modules:
            heading = f"WBS — {mod['name']}"
            pattern = rf"##\s+{re.escape(heading)}.*?\n(.*?)(?=\n##|\Z)"
            match = re.search(pattern, self._raw_markdown, re.DOTALL | re.IGNORECASE)
            if not match:
                continue

            for line in match.group(1).splitlines():
                line = line.strip()
                if not line.startswith("|") or re.match(r"\|[-| ]+\|", line):
                    continue
                cells = [c.strip() for c in line.strip("|").split("|")]
                if not cells or not cells[0].startswith("WBS-"):
                    continue
                if len(cells) < 11:
                    continue

                try:
                    effort = float(re.sub(r"[^\d.]", "", cells[5] or "1") or 1)
                    sp_text = re.sub(r"[^\d]", "", cells[6] or "1")
                    sp = int(sp_text) if sp_text else 1
                    deps_raw = cells[9].strip()
                    deps = (
                        []
                        if deps_raw.lower() in ("none", "-", "")
                        else [d.strip() for d in deps_raw.split(",")]
                    )
                    self.wbs_tasks.append(WBSTask(
                        id=cells[0],
                        module=mod["name"],
                        task=cells[1],
                        description=cells[2],
                        req_id=cells[3],
                        type=cells[4],
                        effort_days=effort,
                        story_points=sp,
                        priority=cells[7],
                        role=cells[8],
                        dependencies=deps,
                        acceptance_criterion=cells[10],
                    ))
                except (ValueError, IndexError) as e:
                    logger.debug(f"[Agent6] Skipping malformed row: {e}")

        logger.info(f"[Agent6] Parsed {len(self.wbs_tasks)} WBS tasks")

    def _build_compat_structures(self) -> None:
        """Build WorkPackage + Task lists for backward compatibility with orchestrator."""
        # Group tasks by module → work packages
        from collections import defaultdict
        by_module: Dict[str, List[WBSTask]] = defaultdict(list)
        for t in self.wbs_tasks:
            by_module[t.module].append(t)

        wp_counter = 1
        for module, tasks in by_module.items():
            total_effort = sum(t.effort_days * 8 for t in tasks)  # days → hours
            wp = WorkPackage(
                id=f"WP-{wp_counter:03d}",
                name=module,
                description=f"All tasks for {module} module",
                effort_estimate=total_effort,
                dependencies=[],
                assigned_to=tasks[0].role if tasks else "Dev",
            )
            self.work_packages.append(wp)

            for wbs_t in tasks:
                self.tasks.append(Task(
                    id=wbs_t.id,
                    work_package_id=wp.id,
                    agent=self._role_to_agent(wbs_t.role),
                    title=wbs_t.task,
                    description=wbs_t.description,
                    acceptance_criteria=[wbs_t.acceptance_criterion],
                    req_ids=[r.strip() for r in wbs_t.req_id.split(",")],
                    domain=wbs_t.type.lower(),
                    depends_on=wbs_t.dependencies,
                    estimated_effort=wbs_t.effort_days * 8,
                    priority=wbs_t.priority,
                ))
            wp_counter += 1

        # Coverage matrix — one entry per unique req_id
        req_task_map: Dict[str, List[str]] = {}
        for t in self.wbs_tasks:
            for rid in [r.strip() for r in t.req_id.split(",")]:
                if rid:
                    req_task_map.setdefault(rid, []).append(t.id)
        self.coverage_matrix = [
            {"req_id": rid, "covered_by_tasks": tids, "coverage_percentage": 100, "status": "full"}
            for rid, tids in req_task_map.items()
        ]

    @staticmethod
    def _role_to_agent(role: str) -> str:
        """Map a human role to an Aakaar agent ID."""
        role_l = role.lower()
        if "devops" in role_l or "infra" in role_l:
            return "agent_10"
        if "qa" in role_l or "test" in role_l:
            return "agent_11"
        if "front" in role_l or "ui" in role_l:
            return "agent_9"
        if "db" in role_l or "database" in role_l or "data" in role_l:
            return "agent_7"
        return "agent_8"  # default: backend

    # ── API dict ──────────────────────────────────────────────────────────────

    def _to_api_dict(self) -> Dict[str, Any]:
        def clean(d):
            return {k: v.isoformat() if isinstance(v, datetime) else v
                    for k, v in d.items()}

        total_effort_hours = sum(t.estimated_effort for t in self.tasks)
        return {
            "wbs_markdown": self._raw_markdown,
            "work_packages": [clean(asdict(w)) for w in self.work_packages],
            "tasks": [clean(asdict(t)) for t in self.tasks],
            "wbs_tasks": [clean(asdict(t)) for t in self.wbs_tasks],
            "coverage_matrix": self.coverage_matrix,
            "plan_stats": {
                "total_work_packages": len(self.work_packages),
                "total_tasks": len(self.tasks),
                "total_effort_hours": total_effort_hours,
                "total_story_points": sum(t.story_points for t in self.wbs_tasks),
                "llm_calls": self._llm_calls,
            },
        }

    def to_markdown(self) -> str:
        return self._raw_markdown


# ── Convenience function ──────────────────────────────────────────────────────

def create_plan(
    architecture: Dict[str, Any],
    tech_stack: Dict[str, Any],
    requirements: Dict[str, Any],
    scope: Dict[str, Any] = None,
    feedback: str = "",
) -> Dict[str, Any]:
    agent = PlannerAgent()
    return agent.create_plan(architecture, tech_stack, requirements, scope, feedback)


if __name__ == "__main__":
    import sys
    import json

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    sample_scope = {
        "in_scope_features": [
            {"feature_module": "Authentication", "req_id": "FR-001"},
            {"feature_module": "Order Management", "req_id": "FR-002,FR-003"},
            {"feature_module": "Payment Gateway", "req_id": "INT-001"},
            {"feature_module": "DevOps & CI/CD", "req_id": "NFR-001"},
        ]
    }
    sample_reqs = {"requirements_markdown": "FR-001: User login\nFR-002: Order history"}
    sample_arch = {"system_components": []}

    agent = PlannerAgent()
    result = agent.create_plan(sample_arch, {}, sample_reqs, sample_scope)

    print(f"Work packages : {result['plan_stats']['total_work_packages']}")
    print(f"Tasks         : {result['plan_stats']['total_tasks']}")
    print(f"Story points  : {result['plan_stats']['total_story_points']}")
    print(f"Effort (hrs)  : {result['plan_stats']['total_effort_hours']}")
    print("\n" + "=" * 70)
    print(agent.to_markdown()[:3000])
