#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 11 — Critic Agent
=======================
Full adversarial review of the generated application using Nemotron chunked analysis.

7 review dimensions (one LLM call each — so each gets full context + targeted focus):
  1. Security       — injection, auth flaws, secrets, OWASP Top 10
  2. Correctness    — logic bugs, missing edge cases, broken flows
  3. API contract   — backend routes match frontend calls, correct HTTP methods/status codes
  4. Database       — schema integrity, missing indexes, N+1 queries, migrations complete
  5. DevOps         — Dockerfile builds correctly, env vars documented, CI/CD complete
  6. Code quality   — naming, complexity, duplication, maintainability
  7. Requirements   — every requirement from WBS is actually implemented

Each dimension produces: status (pass/warn/fail), findings[], recommendations[].
Overall result: pass if 0 fails, warn if any warns, fail if any fails.

Auto-fix loop:
  - For FAIL findings: feed back to the relevant agent's fix function
  - Returns amended generated_files dict with fixes applied
"""

import re
import json
import logging
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass, field, asdict
from datetime import datetime

from backend.core.llm_client import llm_client

logger = logging.getLogger(__name__)

NVIDIA_MODEL = "nvidia/nemotron-3-super-120b-a12b"
FALLBACK_MODEL = "groq/llama-3.3-70b-versatile"

SYSTEM_PROMPT = """You are a principal software architect performing an adversarial code review.

ABSOLUTE RULES:
1. Review the ACTUAL code shown — do not make assumptions about what might exist
2. Every finding must cite a specific file and line pattern (e.g. 'backend/routers/users.py: no input validation on POST /')
3. Be precise — vague findings like 'improve error handling' are not acceptable
4. Distinguish: FAIL (must fix before delivery), WARN (should fix), INFO (nice to have)
5. Recommendations must be actionable code changes, not general advice
6. Format output as structured markdown — use headers and bullet lists"""


# ── LLM call ──────────────────────────────────────────────────────────────────

def _call_llm(user_prompt: str, label: str = "") -> str:
    # Try Nemotron at 4000 tokens
    response = llm_client.call(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        model=NVIDIA_MODEL,
        max_tokens=4000,
    )
    if response.success and response.content and len(response.content.strip()) > 30:
        if not getattr(response, "reasoning_fallback", False):
            logger.info(f"[Agent11] {label}: success with {NVIDIA_MODEL}")
            return response.content.strip()
        logger.warning(f"[Agent11] {label}: Nemotron reasoning_fallback — retrying with Groq at 6000 tokens")
    else:
        logger.warning(f"[Agent11] {label}: Nemotron failed — trying Groq")

    # Groq fallback at 6000 tokens
    response = llm_client.call(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        model=FALLBACK_MODEL,
        max_tokens=6000,
    )
    if response.success and response.content and len(response.content.strip()) > 30:
        logger.info(f"[Agent11] {label}: success with {FALLBACK_MODEL}")
        return response.content.strip()

    logger.error(f"[Agent11] {label}: all models failed")
    return f"## {label}\n\n**Status: WARN**\n\n- Review generation failed — manual review required"


# ── Context builder ────────────────────────────────────────────────────────────

def _build_review_context(
    all_files: Dict[str, str],
    requirements: Dict[str, Any],
    wbs: Dict[str, Any],
    brd_text: str,
) -> str:
    """
    Build context showing ALL generated files (truncated per file).
    WBS acceptance criteria included for requirements check.
    """
    files_section = []
    for fname, content in all_files.items():
        # Show up to 500 chars per file — enough to spot issues, stays within context
        preview = content[:500] + ("\n...[truncated]" if len(content) > 500 else "")
        files_section.append(f"=== {fname} ===\n{preview}")

    files_str = "\n\n".join(files_section)
    req_str   = json.dumps(requirements.get("functional_requirements", []), default=str, indent=2)[:2000]
    wbs_str   = json.dumps(wbs, default=str, indent=2)[:2000]

    return (
        f"=== ALL GENERATED FILES ===\n{files_str}\n=== END FILES ===\n\n"
        f"=== FUNCTIONAL REQUIREMENTS ===\n{req_str}\n=== END ===\n\n"
        f"=== WBS / ACCEPTANCE CRITERIA ===\n{wbs_str}\n=== END ===\n\n"
        f"=== BRD EXCERPT ===\n{brd_text[:1000]}\n=== END BRD ==="
    )


# ── Review dimensions ──────────────────────────────────────────────────────────

DIMENSIONS = [
    {
        "id": "SEC",
        "name": "Security",
        "focus": (
            "Review ALL generated files for OWASP Top 10 vulnerabilities:\n"
            "- SQL/NoSQL injection (raw queries, unsanitized inputs)\n"
            "- Authentication flaws (weak JWT config, no token expiry, no refresh)\n"
            "- Authorization gaps (missing auth checks on protected routes)\n"
            "- Hardcoded secrets or credentials in code\n"
            "- Insecure CORS configuration (wildcard in production)\n"
            "- Missing input validation / schema validation\n"
            "- Sensitive data exposure in logs or responses\n"
            "For each issue: cite exact file + code pattern + severity (FAIL/WARN/INFO)."
        ),
    },
    {
        "id": "CORRECT",
        "name": "Correctness",
        "focus": (
            "Review ALL generated files for logical correctness:\n"
            "- Missing error handling (bare except, unhandled promise rejections)\n"
            "- Incorrect HTTP status codes (200 for errors, etc.)\n"
            "- Missing null/undefined checks before use\n"
            "- Race conditions in async code\n"
            "- Broken business logic (e.g. forgot to hash password before storing)\n"
            "- Import errors (importing from paths that don't exist in the file tree)\n"
            "For each issue: cite exact file + code pattern + severity."
        ),
    },
    {
        "id": "API",
        "name": "API Contract",
        "focus": (
            "Check that frontend API calls match backend route definitions:\n"
            "- Every URL in frontend/src/api/client.* must exist in backend/routers/* or backend/routes/*\n"
            "- HTTP methods must match (GET vs POST vs PUT vs DELETE)\n"
            "- Request body shapes must match backend Pydantic models or validation schemas\n"
            "- Response shapes must match what frontend expects\n"
            "- Auth headers (Authorization: Bearer ...) sent where backend requires them\n"
            "List each mismatch as FAIL; minor shape differences as WARN."
        ),
    },
    {
        "id": "DB",
        "name": "Database",
        "focus": (
            "Review database layer files:\n"
            "- Schema completeness: every entity in requirements has a table/collection\n"
            "- Missing foreign keys or wrong cascade rules\n"
            "- Missing indexes on fields used in WHERE, JOIN, ORDER BY\n"
            "- N+1 query patterns in route handlers (missing .joinedload / .populate)\n"
            "- Migration file covers all schema changes (nothing left in manual SQL)\n"
            "- Seed data references valid foreign keys\n"
            "Cite exact file + line pattern for each issue."
        ),
    },
    {
        "id": "DEVOPS",
        "name": "DevOps",
        "focus": (
            "Review DevOps configuration files:\n"
            "- Dockerfile base images are not 'latest' tags (should be pinned versions)\n"
            "- docker-compose services start in correct dependency order (healthcheck + depends_on)\n"
            "- All required env vars documented in .env.example\n"
            "- GitHub Actions workflow runs lint + test + build\n"
            "- No hardcoded secrets in docker-compose.yml (use ${VAR} substitution)\n"
            "- Entrypoint script runs migrations before starting app\n"
            "- .dockerignore excludes node_modules, __pycache__, .env\n"
            "Cite exact file + issue + severity for each problem."
        ),
    },
    {
        "id": "QUALITY",
        "name": "Code Quality",
        "focus": (
            "Review ALL generated files for code quality:\n"
            "- Functions > 50 lines that should be split\n"
            "- Duplicate code blocks that should be extracted\n"
            "- Magic strings/numbers without constants\n"
            "- Missing type annotations in Python / TypeScript files\n"
            "- Inconsistent naming conventions (snake_case vs camelCase confusion)\n"
            "- Dead code (imported but unused)\n"
            "- Print/console.log statements that should be logger calls\n"
            "Severity: WARN for most quality issues, FAIL only for blocking issues."
        ),
    },
    {
        "id": "REQ",
        "name": "Requirements Coverage",
        "focus": (
            "Cross-check every Functional Requirement against the generated code:\n"
            "For each FR-XXX in the requirements list:\n"
            "- Is there a backend route implementing it? (cite file)\n"
            "- Is there a frontend page/component for it? (cite file)\n"
            "- Is there a DB table/field supporting it? (cite file)\n"
            "Mark as PASS / PARTIAL / MISSING for each requirement.\n"
            "Any MISSING requirement = FAIL finding."
        ),
    },
]


def _parse_status_from_markdown(markdown: str) -> str:
    """Extract overall status from dimension review markdown."""
    text = markdown.lower()
    fail_count = text.count("**fail**") + text.count("- fail") + text.count(": fail")
    warn_count = text.count("**warn**") + text.count("- warn") + text.count(": warn")
    if fail_count > 0:
        return "fail"
    if warn_count > 0:
        return "warn"
    return "pass"


def _extract_findings(markdown: str) -> List[str]:
    """Extract bullet-point findings from markdown."""
    findings = []
    for line in markdown.splitlines():
        line = line.strip()
        if line.startswith("- ") or line.startswith("* "):
            findings.append(line[2:].strip())
    return findings[:20]  # Cap at 20 findings per dimension


# ── Auto-fix application ───────────────────────────────────────────────────────

def _apply_auto_fixes(
    fail_findings: List[Dict[str, Any]],
    all_files: Dict[str, str],
    base_review_context: str,
) -> Dict[str, str]:
    """
    For critical FAIL findings: ask Nemotron to produce fixed versions of affected files.
    Returns updated files dict (may be same if fix fails).
    """
    if not fail_findings:
        return all_files

    findings_text = "\n".join(
        f"[{f['dimension']}] {finding}"
        for f in fail_findings
        for finding in f["findings"]
    )

    # Which files are mentioned in the findings?
    affected: Dict[str, str] = {}
    for fname, content in all_files.items():
        base = fname.split("/")[-1]
        if base in findings_text or fname in findings_text:
            affected[fname] = content

    if not affected:
        # No specific files identified — pass all backend/DB files
        affected = {k: v for k, v in all_files.items()
                    if any(seg in k for seg in ("backend", "database", "routers", "routes"))}

    files_str = "\n".join(
        f"=== {fname} ===\n{content[:800]}\n=== end ==="
        for fname, content in affected.items()
    )

    prompt = (
        f"{base_review_context}\n\n"
        f"=== CRITICAL FINDINGS TO FIX ===\n{findings_text[:2000]}\n=== END ===\n\n"
        f"=== FILES TO FIX ===\n{files_str}\n=== END ===\n\n"
        "Fix all FAIL-severity issues above. Return corrected files with === filename === headers.\n"
        "Output ONLY corrected file contents, no commentary."
    )
    response = _call_llm(prompt, label="auto_fix")

    # Parse returned files
    pattern = r"===\s*([\w./\-]+)\s*===\s*\n(.*?)(?====\s*[\w./\-]+\s*===|\Z)"
    fixed_files: Dict[str, str] = {}
    for m in re.finditer(pattern, response, re.DOTALL):
        fixed_files[m.group(1).strip()] = m.group(2).strip()

    if fixed_files:
        updated = dict(all_files)
        updated.update(fixed_files)
        logger.info(f"[Agent11] Auto-fixed {len(fixed_files)} files")
        return updated

    return all_files


# ── Main Agent ─────────────────────────────────────────────────────────────────

@dataclass
class DimensionResult:
    id: str
    name: str
    status: str           # pass | warn | fail
    markdown: str
    findings: List[str]
    reviewed_at: datetime = field(default_factory=datetime.now)


class CriticAgent:
    """
    Agent 11: Critic Agent
    Full 7-dimension adversarial review + auto-fix of FAIL findings.
    """

    def __init__(self):
        self._results: List[DimensionResult] = []
        self._final_files: Dict[str, str] = {}

    async def review(
        self,
        architecture: Dict[str, Any] = None,
        requirements: Dict[str, Any] = None,
        wbs: Dict[str, Any] = None,
        brd_text: str = "",
        db_generated_files: Dict[str, str] = None,
        backend_generated_files: Dict[str, str] = None,
        frontend_generated_files: Dict[str, str] = None,
        devops_generated_files: Dict[str, str] = None,
        feedback: str = "",
        # Backward-compat parameters (ignored, use generated_files instead)
        backend_code: str = "",
        frontend_code: str = "",
        database_code: str = "",
    ) -> Dict[str, Any]:
        architecture = architecture or {}
        requirements = requirements or {}
        wbs = wbs or {}
        db_generated_files = db_generated_files or {}
        backend_generated_files = backend_generated_files or {}
        frontend_generated_files = frontend_generated_files or {}
        devops_generated_files = devops_generated_files or {}

        logger.info("[Agent11] Starting adversarial review")

        # Merge all generated files
        all_files: Dict[str, str] = {}
        all_files.update(db_generated_files)
        all_files.update(backend_generated_files)
        all_files.update(frontend_generated_files)
        all_files.update(devops_generated_files)

        if not all_files:
            logger.warning("[Agent11] No generated files provided — returning empty review")
            return self._to_dict()

        base_context = _build_review_context(all_files, requirements, wbs, brd_text)
        fb = f"\n\nHUMAN FEEDBACK:\n{feedback}" if feedback else ""
        accumulated = ""

        # ── 7 review dimensions (sequential, each sees prior results) ─────────
        for dim in DIMENSIONS:
            carry = f"\n\n=== PRIOR REVIEW SECTIONS ===\n{accumulated[-2000:]}\n=== END ===" if accumulated else ""
            prompt = (
                f"{base_context}{fb}{carry}\n\n"
                f"---\n## REVIEW TASK: {dim['name']} ({dim['id']})\n\n{dim['focus']}\n\n"
                "Structure your response:\n"
                f"## {dim['name']} Review\n\n"
                "**Overall Status:** PASS | WARN | FAIL\n\n"
                "**Findings:**\n- (each finding with severity tag)\n\n"
                "**Recommendations:**\n- (actionable fixes)"
            )
            logger.info(f"[Agent11] Reviewing dimension: {dim['name']}")
            result_md = _call_llm(prompt, label=dim["id"])

            status = _parse_status_from_markdown(result_md)
            findings = _extract_findings(result_md)

            self._results.append(DimensionResult(
                id=dim["id"],
                name=dim["name"],
                status=status,
                markdown=result_md,
                findings=findings,
            ))
            accumulated += f"\n\n### {dim['name']}: {status.upper()}\n{result_md[:500]}"

        # ── Auto-fix FAIL dimensions ───────────────────────────────────────────
        fail_dims = [r for r in self._results if r.status == "fail"]
        if fail_dims:
            fail_findings_payload = [
                {"dimension": r.name, "findings": r.findings}
                for r in fail_dims
            ]
            logger.info(f"[Agent11] Attempting auto-fix for {len(fail_dims)} FAIL dimensions")
            all_files = _apply_auto_fixes(fail_findings_payload, all_files, base_context)

        self._final_files = all_files
        logger.info(f"[Agent11] Review complete — {len(self._results)} dimensions checked")
        return self._to_dict()

    def _to_dict(self) -> Dict[str, Any]:
        fail_count = sum(1 for r in self._results if r.status == "fail")
        warn_count = sum(1 for r in self._results if r.status == "warn")

        if fail_count > 0:
            overall = "fail"
        elif warn_count > 0:
            overall = "warn"
        else:
            overall = "pass"

        full_report = "\n\n---\n\n".join(
            f"## {r.name} ({r.id}) — {r.status.upper()}\n\n{r.markdown}"
            for r in self._results
        )

        return {
            "overall_status": overall,
            "generated_files": self._final_files,   # possibly auto-fixed
            "critic_report_markdown": full_report,
            "dimension_results": [
                {
                    "id": r.id,
                    "name": r.name,
                    "status": r.status,
                    "findings": r.findings,
                    "reviewed_at": r.reviewed_at.isoformat(),
                }
                for r in self._results
            ],
            "critic_stats": {
                "total_dimensions": len(self._results),
                "fail_count": fail_count,
                "warn_count": warn_count,
                "pass_count": sum(1 for r in self._results if r.status == "pass"),
            },
            # Backward-compat
            "checks": [],
            "summary": full_report[:500],
        }


# ── Convenience function ───────────────────────────────────────────────────────

async def review(
    architecture: Dict[str, Any] = None,
    requirements: Dict[str, Any] = None,
    wbs: Dict[str, Any] = None,
    brd_text: str = "",
    db_generated_files: Dict[str, str] = None,
    backend_generated_files: Dict[str, str] = None,
    frontend_generated_files: Dict[str, str] = None,
    devops_generated_files: Dict[str, str] = None,
    feedback: str = "",
    # Backward-compat
    backend_code: str = "",
    frontend_code: str = "",
    database_code: str = "",
) -> Dict[str, Any]:
    agent = CriticAgent()
    return await agent.review(
        architecture=architecture or {},
        requirements=requirements or {},
        wbs=wbs or {},
        brd_text=brd_text,
        db_generated_files=db_generated_files or {},
        backend_generated_files=backend_generated_files or {},
        frontend_generated_files=frontend_generated_files or {},
        devops_generated_files=devops_generated_files or {},
        feedback=feedback,
    )


if __name__ == "__main__":
    import asyncio
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    result = asyncio.run(review(
        requirements={"functional_requirements": [{"id": "FR-001", "requirement": "User login"}]},
        backend_generated_files={
            "backend/main.py": "from fastapi import FastAPI\napp = FastAPI()\n@app.get('/health')\ndef health(): return {'status': 'ok'}\n"
        },
        brd_text="Simple app.",
    ))
    print(f"Overall: {result['overall_status']}")
    print(f"Stats: {result['critic_stats']}")
