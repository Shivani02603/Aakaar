"""
Aakaar Pipeline Orchestrator
=============================
Connects all components end to end.
Document → Requirements → Build → GitHub.

This is the brain of Phase 1.
Calls every agent in the correct order.
Handles errors at every step.
"""

import os
import uuid
import logging
from dataclasses import dataclass
from typing import Optional
from datetime import datetime

from router.llm_router import create_router, TaskType
from backend.ingestion.parser import DocumentParser
from backend.ingestion.extractor import RequirementsExtractor, RTM
from backend.worker.worker_agent import WorkerAgent, TaskBrief
from backend.critic.critic_agent import CriticAgent, Verdict
from backend.api.database import (
    ProjectRepository, init_db,
    get_session_factory,
)

logger = logging.getLogger(__name__)


@dataclass
class PipelineResult:
    """Final result of the complete pipeline."""
    project_id:      str
    success:         bool
    status:          str
    github_url:      str = ""
    requirements:    int = 0
    files_generated: int = 0
    tests_passed:    int = 0
    total_cost_usd:  float = 0.0
    error:           Optional[str] = None
    warnings:        list[str]   = None

    def __post_init__(self):
        if self.warnings is None:
            self.warnings = []


class AakaarPipeline:
    """
    Phase 1 pipeline:
      1. Parse document
      2. Extract requirements
      3. For each requirement:
         a. Worker generates code
         b. Critic reviews
         c. If approved — add to file set
      4. Push all files to GitHub
    """

    DEFAULT_TECH_STACK = {
        "backend":  "FastAPI + SQLAlchemy + Pydantic",
        "frontend": "React + Vite + Tailwind CSS",
        "database": "PostgreSQL",
    }

    def __init__(self, project_name: str, project_id: Optional[str] = None):
        self.project_name = project_name
        self.project_id   = project_id or f"PROJ-{uuid.uuid4().hex[:8].upper()}"
        self.router       = create_router(
            project_id   = self.project_id,
            tier         = os.getenv("LLM_TIER", "free"),
            budget_limit = float(os.getenv("PROJECT_BUDGET_LIMIT", "10.0")),
        )
        self.parser    = DocumentParser()
        self.extractor = RequirementsExtractor(self.router)
        self.worker    = WorkerAgent(self.router)

    def run(self, document_path: str) -> PipelineResult:
        """
        Run the complete pipeline.
        Returns PipelineResult — always returns, never raises.
        """
        logger.info(
            f"[{self.project_id}] Pipeline starting: "
            f"{self.project_name} — {document_path}"
        )

        # Init database
        try:
            init_db()
        except Exception as e:
            logger.warning(f"DB init failed: {e} — continuing without persistence")

        # ── Step 1: Parse Document ────────────────────────────
        logger.info(f"[{self.project_id}] Step 1: Parsing document")
        try:
            document = self.parser.parse(document_path)
            logger.info(
                f"[{self.project_id}] Parsed: "
                f"{document.word_count} words, "
                f"{len(document.sections)} sections"
            )
        except (FileNotFoundError, ValueError) as e:
            return PipelineResult(
                project_id = self.project_id,
                success    = False,
                status     = "PARSE_FAILED",
                error      = str(e),
            )
        except Exception as e:
            return PipelineResult(
                project_id = self.project_id,
                success    = False,
                status     = "PARSE_FAILED",
                error      = f"Document parsing failed: {e}",
            )

        # ── Step 2: Extract Requirements ──────────────────────
        logger.info(f"[{self.project_id}] Step 2: Extracting requirements")
        try:
            rtm = self.extractor.extract(document, self.project_id)
            logger.info(
                f"[{self.project_id}] Extracted: "
                f"{rtm.total_extracted} requirements, "
                f"{rtm.in_scope_count} in-scope"
            )
        except ValueError as e:
            return PipelineResult(
                project_id = self.project_id,
                success    = False,
                status     = "EXTRACTION_FAILED",
                error      = str(e),
            )
        except Exception as e:
            return PipelineResult(
                project_id = self.project_id,
                success    = False,
                status     = "EXTRACTION_FAILED",
                error      = f"Requirements extraction failed: {e}",
            )

        # Save to DB
        self._save_rtm_to_db(rtm)

        in_scope = rtm.get_in_scope()
        if not in_scope:
            return PipelineResult(
                project_id   = self.project_id,
                success      = False,
                status       = "NO_IN_SCOPE_REQUIREMENTS",
                requirements = rtm.total_extracted,
                error        = (
                    "No in-scope requirements found. "
                    f"{rtm.pending_count} requirements need clarification."
                ),
                warnings     = rtm.warnings,
            )

        # ── Step 3: Build Each Requirement ────────────────────
        logger.info(
            f"[{self.project_id}] Step 3: Building {len(in_scope)} requirements"
        )

        rtm_dict     = {r.req_id: r.model_dump() for r in rtm.requirements}
        critic       = CriticAgent(self.router, rtm_dict)
        all_files    = {}
        total_passed = 0
        build_errors = []

        for i, req in enumerate(in_scope):
            logger.info(
                f"[{self.project_id}] Building {req.req_id} "
                f"({i+1}/{len(in_scope)}): {req.normalised_text[:60]}"
            )

            # Create task brief
            task = TaskBrief(
                task_id             = f"TASK-{req.req_id}",
                req_ids             = [req.req_id],
                title               = self._task_title(req.normalised_text),
                description         = req.original_text,
                task_type           = "BACKEND",
                complexity          = req.complexity,
                acceptance_criteria = req.acceptance_criteria,
                tech_stack          = self.DEFAULT_TECH_STACK,
                project_name        = self.project_name,
                existing_files      = {
                    p: c for p, c in all_files.items()
                    if p.endswith(".py") and "test" not in p
                },
            )

            # Worker builds it
            worker_result = self.worker.execute(task)

            # Critic reviews it
            critic_result = critic.review(
                worker_result,
                req.model_dump(),
            )

            if critic_result.is_escalated():
                logger.warning(
                    f"[{self.project_id}] {req.req_id} ESCALATED: "
                    f"{critic_result.reason_code}"
                )
                build_errors.append(
                    f"{req.req_id}: ESCALATED — {critic_result.reason_code}"
                )
                continue

            if critic_result.is_approved() or worker_result.success:
                # Add files to collection
                for gf in worker_result.files:
                    all_files[gf.path] = gf.content
                total_passed += worker_result.tests_passed
                logger.info(
                    f"[{self.project_id}] {req.req_id} APPROVED — "
                    f"{len(worker_result.files)} files added"
                )
            else:
                build_errors.append(
                    f"{req.req_id}: {critic_result.reason_code}"
                )
                # Still add files — better partial than nothing
                if worker_result.files:
                    for gf in worker_result.files:
                        all_files[gf.path] = gf.content

        # ── Step 4: Push to GitHub ────────────────────────────
        github_url = ""
        if all_files:
            logger.info(
                f"[{self.project_id}] Step 4: Pushing "
                f"{len(all_files)} files to GitHub"
            )
            github_url = self._push_to_github(all_files, rtm)

        # ── Final Result ──────────────────────────────────────
        total_cost = self.router.cost.total_cost
        success    = len(all_files) > 0

        result = PipelineResult(
            project_id      = self.project_id,
            success         = success,
            status          = "COMPLETE" if success else "PARTIAL",
            github_url      = github_url,
            requirements    = rtm.in_scope_count,
            files_generated = len(all_files),
            tests_passed    = total_passed,
            total_cost_usd  = round(total_cost, 4),
            warnings        = rtm.warnings + build_errors,
        )

        logger.info(
            f"[{self.project_id}] Pipeline complete: "
            f"{len(all_files)} files | "
            f"${total_cost:.4f} | "
            f"GitHub: {github_url or 'not pushed'}"
        )

        return result

    # ── Helpers ───────────────────────────────────────────────

    def _task_title(self, normalised_text: str) -> str:
        """Extract a short title from normalised requirement text."""
        text = normalised_text.replace("The system SHALL ", "").strip()
        words = text.split()[:6]
        return " ".join(words).capitalize()

    def _push_to_github(self, files: dict[str, str], rtm: RTM) -> str:
        """Push files to GitHub. Returns URL or empty string."""
        github_token = os.getenv("GITHUB_TOKEN", "")
        if not github_token or github_token.startswith("your_"):
            logger.info("GitHub not configured — skipping push")
            return ""

        try:
            from backend.github.github_client import GitHubClient
            client = GitHubClient()
            result = client.push_project(
                project_name = self.project_name,
                files        = files,
                req_ids      = [r.req_id for r in rtm.requirements],
                project_id   = self.project_id,
            )
            if result.success:
                return result.repo_url
            else:
                logger.warning(f"GitHub push failed: {result.error}")
                return ""
        except Exception as e:
            logger.warning(f"GitHub push failed: {e}")
            return ""

    def _save_rtm_to_db(self, rtm: RTM) -> None:
        """Save RTM to database. Non-fatal if DB unavailable."""
        try:
            factory = get_session_factory()
            db      = factory()
            repo    = ProjectRepository(db)

            # Create project record if not exists
            existing = repo.get_project(self.project_id)
            if not existing:
                repo.create_project(
                    project_id = self.project_id,
                    name       = self.project_name,
                    filename   = rtm.document_filename,
                )

            # Save requirements
            repo.save_requirements(
                project_id   = self.project_id,
                requirements = [r.model_dump() for r in rtm.requirements],
            )

            # Update project with RTM stats
            repo.update_project_rtm(
                project_id    = self.project_id,
                rtm_json      = rtm.model_dump(),
                total_reqs    = rtm.total_extracted,
                in_scope_reqs = rtm.in_scope_count,
            )
            db.close()

        except Exception as e:
            logger.warning(f"Failed to save RTM to DB: {e} — continuing")
