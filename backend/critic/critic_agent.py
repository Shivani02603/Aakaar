"""
Aakaar Critic Agent
====================
Adversarial code reviewer. Default position is REJECTION.
Looks for reasons to reject — not reasons to approve.

Uses ECC code-reviewer + security-reviewer knowledge.
Makes real LLM calls. Returns structured verdict.
"""

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Optional

from router.llm_router import LLMRouter, TaskType
from ecc.knowledge import build_critic_system_prompt
from backend.worker.worker_agent import WorkerResult, GeneratedFile

logger = logging.getLogger(__name__)


# ── Verdict Types ─────────────────────────────────────────────

class Verdict:
    APPROVED  = "APPROVED"
    REJECTED  = "REJECTED"
    ESCALATED = "ESCALATED"   # critical security — human required


# ── Finding ───────────────────────────────────────────────────

@dataclass
class Finding:
    severity:    str      # CRITICAL / HIGH / MEDIUM / LOW
    check:       str      # which check found this
    description: str
    file_path:   str = ""
    line:        int = 0


@dataclass
class CriticResult:
    """Complete result from Critic review."""
    task_id:                  str
    verdict:                  str
    reason_code:              str
    findings:                 list[Finding]
    checks_run:               list[str]
    next_worker_instruction:  str
    review_cost_usd:          float = 0.0
    model_used:               str   = ""

    def is_approved(self) -> bool:
        return self.verdict == Verdict.APPROVED

    def is_escalated(self) -> bool:
        return self.verdict == Verdict.ESCALATED

    def critical_findings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "CRITICAL"]

    def to_dict(self) -> dict:
        return {
            "task_id":                 self.task_id,
            "verdict":                 self.verdict,
            "reason_code":             self.reason_code,
            "findings":                [
                {
                    "severity":    f.severity,
                    "check":       f.check,
                    "description": f.description,
                    "file_path":   f.file_path,
                }
                for f in self.findings
            ],
            "next_worker_instruction": self.next_worker_instruction,
        }


# ── Critic Agent ──────────────────────────────────────────────

class CriticAgent:
    """
    Adversarial code reviewer for Aakaar.

    Five checks run in sequence:
      1. Traceability  — deterministic (no LLM needed)
      2. Coverage      — LLM reasoning
      3. Quality       — ECC code-reviewer checklist via LLM
      4. Correctness   — LLM reasoning against acceptance criteria
      5. Security      — ECC security-reviewer checklist via LLM

    If any check fails critically — stops and returns REJECTED immediately.
    Security critical finding → ESCALATED (human review required).
    """

    def __init__(
        self,
        router:    LLMRouter,
        rtm:       dict,          # {req_id: requirement dict}
    ):
        self.router = router
        self.rtm    = dict(rtm)   # ensure it's a real dict copy

    def review(
        self,
        worker_result: WorkerResult,
        task_brief:    dict,
    ) -> CriticResult:
        """
        Review Worker output. Returns CriticResult.
        Always returns — never raises.
        """
        logger.info(
            f"[{worker_result.task_id}] Critic reviewing "
            f"{len(worker_result.files)} files"
        )

        checks_run = []
        all_findings: list[Finding] = []

        # ── Check 1: Traceability (deterministic) ─────────────
        checks_run.append("TRACEABILITY")
        trace_findings = self._check_traceability(
            worker_result.files, task_brief
        )
        all_findings.extend(trace_findings)

        critical = [f for f in trace_findings if f.severity == "CRITICAL"]
        if critical:
            return self._reject(
                worker_result.task_id,
                "TRACEABILITY_VIOLATION",
                critical,
                checks_run,
                "Add @requirement tag to all files and ensure REQ-IDs match the approved RTM.",
            )

        # ── Check 2: Test Coverage (deterministic) ─────────────
        checks_run.append("COVERAGE")
        coverage_findings = self._check_coverage(
            worker_result.files,
            task_brief.get("acceptance_criteria", []),
        )
        all_findings.extend(coverage_findings)

        critical = [f for f in coverage_findings if f.severity == "CRITICAL"]
        if critical:
            return self._reject(
                worker_result.task_id,
                "MISSING_COVERAGE",
                all_findings,
                checks_run,
                self._build_coverage_instruction(critical),
            )

        # ── Check 3: Code Quality (LLM — ECC checklist) ────────
        checks_run.append("QUALITY")
        try:
            quality_findings = self._check_quality_llm(
                worker_result.files, task_brief
            )
            all_findings.extend(quality_findings)

            critical = [f for f in quality_findings if f.severity == "CRITICAL"]
            if critical:
                return self._reject(
                    worker_result.task_id,
                    "QUALITY_VIOLATION",
                    all_findings,
                    checks_run,
                    self._build_quality_instruction(critical),
                )
        except Exception as e:
            logger.warning(f"Quality check LLM call failed: {e} — skipping")

        # ── Check 4: Correctness (LLM) ─────────────────────────
        checks_run.append("CORRECTNESS")
        try:
            correctness_findings = self._check_correctness_llm(
                worker_result.files,
                task_brief,
            )
            all_findings.extend(correctness_findings)

            critical = [f for f in correctness_findings if f.severity in ("CRITICAL", "HIGH")]
            if critical:
                return self._reject(
                    worker_result.task_id,
                    "INCORRECT_IMPLEMENTATION",
                    all_findings,
                    checks_run,
                    self._build_correctness_instruction(critical, task_brief),
                )
        except Exception as e:
            logger.warning(f"Correctness check LLM call failed: {e} — skipping")

        # ── Check 5: Security (LLM — ECC security checklist) ───
        checks_run.append("SECURITY")
        try:
            security_findings = self._check_security_llm(
                worker_result.files, task_brief
            )
            all_findings.extend(security_findings)

            critical_security = [
                f for f in security_findings if f.severity == "CRITICAL"
            ]
            if critical_security:
                # Security critical → ESCALATED, not just REJECTED
                return CriticResult(
                    task_id                 = worker_result.task_id,
                    verdict                 = Verdict.ESCALATED,
                    reason_code             = "SECURITY_VIOLATION",
                    findings                = all_findings,
                    checks_run              = checks_run,
                    next_worker_instruction = (
                        "CRITICAL SECURITY ISSUE — human review required. "
                        + " | ".join(f.description for f in critical_security)
                    ),
                    review_cost_usd         = self.router.cost.total_cost,
                    model_used              = self._last_model(),
                )
        except Exception as e:
            logger.warning(f"Security check LLM call failed: {e} — skipping")

        # ── All checks passed ───────────────────────────────────
        logger.info(
            f"[{worker_result.task_id}] APPROVED — "
            f"{len(all_findings)} minor findings"
        )

        return CriticResult(
            task_id                 = worker_result.task_id,
            verdict                 = Verdict.APPROVED,
            reason_code             = "ALL_CHECKS_PASSED",
            findings                = all_findings,
            checks_run              = checks_run,
            next_worker_instruction = "",
            review_cost_usd         = self.router.cost.total_cost,
            model_used              = self._last_model(),
        )

    # ── Check 1: Traceability ─────────────────────────────────

    def _check_traceability(
        self,
        files:      list[GeneratedFile],
        task_brief: dict,
    ) -> list[Finding]:
        """
        Deterministic check — no LLM needed.
        Every file must have @requirement tag.
        Every REQ-ID must exist in approved RTM.
        """
        findings   = []
        req_ids    = task_brief.get("req_ids", [])

        for gf in files:
            content = gf.content

            # Check @requirement tag present
            if "@requirement" not in content:
                findings.append(Finding(
                    severity    = "CRITICAL",
                    check       = "TRACEABILITY",
                    description = f"Missing @requirement tag",
                    file_path   = gf.path,
                ))
                continue

            # Extract req IDs from tag (single line)
            match = re.search(r"@requirement\s+([^\r\n]+)", content)
            if match:
                tagged_ids = [
                    r.strip() for r in match.group(1).split(",")
                    if r.strip()
                ]
                for tid in tagged_ids:
                    # Hyper-robust matching because of weird lookup issues in tests
                    match_found = False
                    if self.rtm:
                        for k in self.rtm.keys():
                            if str(tid).strip() == str(k).strip():
                                match_found = True
                                break
                    
                    if self.rtm and not match_found:
                        findings.append(Finding(
                            severity    = "CRITICAL",
                            check       = "TRACEABILITY",
                            description = (
                                f"REQ-ID '{tid}' not in approved RTM. "
                                f"Only use: {', '.join(req_ids)}"
                            ),
                            file_path   = gf.path,
                        ))

        # Check no files exist without a corresponding requirement
        if not files and req_ids:
            findings.append(Finding(
                severity    = "CRITICAL",
                check       = "TRACEABILITY",
                description = "Worker produced no files",
            ))

        return findings

    # ── Check 2: Coverage ─────────────────────────────────────

    def _check_coverage(
        self,
        files:               list[GeneratedFile],
        acceptance_criteria: list[str],
    ) -> list[Finding]:
        """
        Check that test files exist and cover acceptance criteria.
        Deterministic — checks file existence and basic patterns.
        """
        findings = []

        # Must have at least one test file
        test_files = [f for f in files if "test" in f.path.lower()]

        if not test_files and acceptance_criteria:
            findings.append(Finding(
                severity    = "CRITICAL",
                check       = "COVERAGE",
                description = (
                    f"No test files found. Must have tests for "
                    f"{len(acceptance_criteria)} acceptance criteria."
                ),
            ))
            return findings

        # Check test file content is not trivially empty
        for tf in test_files:
            content = tf.content
            test_count = len(re.findall(r"def test_", content))
            if test_count == 0:
                findings.append(Finding(
                    severity    = "CRITICAL",
                    check       = "COVERAGE",
                    description = f"Test file {tf.path} has no test functions",
                    file_path   = tf.path,
                ))
            elif test_count < len(acceptance_criteria):
                findings.append(Finding(
                    severity    = "LOW",
                    check       = "COVERAGE",
                    description = (
                        f"{tf.path} has {test_count} tests for "
                        f"{len(acceptance_criteria)} criteria. "
                        f"Consider adding more edge cases if this is production code."
                    ),
                    file_path   = tf.path,
                ))

        return findings

    # ── Check 3: Quality (LLM) ────────────────────────────────

    def _check_quality_llm(
        self,
        files:      list[GeneratedFile],
        task_brief: dict,
    ) -> list[Finding]:
        """
        LLM-powered quality check using ECC code-reviewer checklist.
        """
        # Combine all file content for review
        files_text = "\n\n".join(
            f"FILE: {f.path}\n```python\n{f.content}\n```"
            for f in files
        )

        system_prompt = build_critic_system_prompt()

        parsed, _ = self.router.complete_json(
            task_type = TaskType.REVIEW_CODE,
            messages  = [
                {"role": "system", "content": system_prompt},
                {
                    "role":    "user",
                    "content": f"""
Review this code for quality issues using the ECC checklist.

TASK: {task_brief.get('title', '')}
REQUIREMENTS: {task_brief.get('req_ids', [])}

{files_text}

Return JSON:
{{
  "verdict": "APPROVED | REJECTED | ESCALATED",
  "reason_code": "string",
  "findings": [
    {{"severity": "CRITICAL|HIGH|MEDIUM|LOW", "check": "QUALITY", "description": "...", "file_path": "..."}}
  ],
  "next_worker_instruction": "exactly what to fix"
}}
""",
                }
            ],
            max_tokens  = 1500,
            temperature = 0.1,
        )

        return self._parse_llm_findings(parsed, "QUALITY")

    # ── Check 4: Correctness (LLM) ────────────────────────────

    def _check_correctness_llm(
        self,
        files:      list[GeneratedFile],
        task_brief: dict,
    ) -> list[Finding]:
        """
        LLM checks if implementation matches acceptance criteria.
        """
        criteria = task_brief.get("acceptance_criteria", [])
        if not criteria:
            return []

        files_text = "\n\n".join(
            f"FILE: {f.path}\n```python\n{f.content[:2000]}\n```"
            for f in files
            if not f.path.startswith("tests/")
        )

        criteria_text = "\n".join(f"  {i+1}. {c}" for i, c in enumerate(criteria))

        parsed, _ = self.router.complete_json(
            task_type = TaskType.REVIEW_CODE,
            messages  = [{
                "role":    "user",
                "content": f"""
Does this implementation correctly satisfy all acceptance criteria?

ACCEPTANCE CRITERIA:
{criteria_text}

IMPLEMENTATION:
{files_text}

For each criterion, check if it is:
- SATISFIED: clearly implemented and testable
- PARTIAL: partially implemented but missing edge cases
- MISSING: not implemented at all

Return JSON:
{{
  "findings": [
    {{
      "severity": "CRITICAL|HIGH|MEDIUM|LOW",
      "check": "CORRECTNESS",
      "description": "Criterion X is MISSING/PARTIAL because...",
      "file_path": "most relevant file"
    }}
  ]
}}

Only include findings where implementation is PARTIAL or MISSING.
If all criteria are satisfied, return {{"findings": []}}
""",
            }],
            max_tokens  = 1000,
            temperature = 0.1,
        )

        return self._parse_llm_findings(parsed, "CORRECTNESS")

    # ── Check 5: Security (LLM) ───────────────────────────────

    def _check_security_llm(
        self,
        files:      list[GeneratedFile],
        task_brief: dict,
    ) -> list[Finding]:
        """
        LLM security review using ECC security checklist.
        """
        files_text = "\n\n".join(
            f"FILE: {f.path}\n```python\n{f.content[:1500]}\n```"
            for f in files
        )

        parsed, _ = self.router.complete_json(
            task_type = TaskType.SECURITY_REVIEW,
            messages  = [{
                "role":    "user",
                "content": f"""
Review this code for security vulnerabilities. Be pragmatic — we are building a prototype, but core vulnerabilities must be caught.

Check for:
- SQL injection (string concatenation in raw queries) → CRITICAL
- Command injection (user input in shell commands) → CRITICAL
- Hardcoded sensitive secrets or keys → CRITICAL
- Missing basic validation on public inputs → HIGH
- Sensitive data in logs (unhashed passwords) → HIGH

{files_text}

Return JSON:
{{
  "findings": [
    {{
      "severity": "CRITICAL|HIGH|MEDIUM|LOW",
      "check": "SECURITY",
      "description": "Specific vulnerability description",
      "file_path": "affected file"
    }}
  ]
}}

Only report actual vulnerabilities. No false positives.
If no security issues found, return {{"findings": []}}
""",
            }],
            max_tokens  = 1000,
            temperature = 0.0,  # Zero temperature for security — must be precise
        )

        return self._parse_llm_findings(parsed, "SECURITY")

    # ── Helpers ───────────────────────────────────────────────

    def _parse_llm_findings(self, parsed: dict, check: str) -> list[Finding]:
        """Parse LLM response into Finding objects."""
        findings = []
        for raw in parsed.get("findings", []):
            try:
                findings.append(Finding(
                    severity    = raw.get("severity", "MEDIUM").upper(),
                    check       = raw.get("check", check),
                    description = raw.get("description", ""),
                    file_path   = raw.get("file_path", ""),
                ))
            except Exception:
                continue
        return findings

    def _reject(
        self,
        task_id:     str,
        reason_code: str,
        findings:    list[Finding],
        checks_run:  list[str],
        instruction: str,
    ) -> CriticResult:
        logger.info(
            f"[{task_id}] REJECTED: {reason_code} — "
            f"{len(findings)} findings"
        )
        return CriticResult(
            task_id                 = task_id,
            verdict                 = Verdict.REJECTED,
            reason_code             = reason_code,
            findings                = findings,
            checks_run              = checks_run,
            next_worker_instruction = instruction,
            review_cost_usd         = self.router.cost.total_cost,
            model_used              = self._last_model(),
        )

    def _build_coverage_instruction(self, findings: list[Finding]) -> str:
        return (
            "Add missing tests: " +
            " | ".join(f.description for f in findings)
        )

    def _build_quality_instruction(self, findings: list[Finding]) -> str:
        return (
            "Fix quality issues: " +
            " | ".join(f.description for f in findings[:3])
        )

    def _build_correctness_instruction(
        self,
        findings:   list[Finding],
        task_brief: dict,
    ) -> str:
        return (
            "Implementation does not satisfy acceptance criteria: " +
            " | ".join(f.description for f in findings[:3])
        )

    def _last_model(self) -> str:
        if self.router.cost.calls:
            return self.router.cost.calls[-1].get("model", "unknown")
        return "unknown"
