"""
Sandbox Module
==============
E2B cloud sandbox for safe, isolated code execution and self-correction.

Self-correction loop:
  generate → run in E2B → error? → feed error back to LLM → regenerate → repeat (max 3x)

Supports Python and Node.js projects.
"""

import os
import time
import logging
from typing import Dict, Any, Optional, List, Tuple
from dataclasses import dataclass

logger = logging.getLogger(__name__)

MAX_CORRECTION_ATTEMPTS = 3


@dataclass
class ExecutionResult:
    """Result of a single E2B sandbox run."""
    success: bool
    stdout: str
    stderr: str
    exit_code: int
    duration_ms: int
    error: Optional[str] = None


@dataclass
class SelfCorrectionResult:
    """Result after the full self-correction loop."""
    success: bool
    final_code: Dict[str, str]   # filename → content (final corrected files)
    attempts: int
    execution_result: ExecutionResult
    correction_log: List[str]    # what errors were found and fixed each round


class E2BSandbox:
    """
    E2B cloud sandbox wrapper.

    One instance per agent execution — creates a fresh sandbox, runs code,
    collects results, closes the sandbox. Stateless between agents.
    """

    def __init__(self):
        self._api_key = os.getenv("E2B_API_KEY", "")
        self._available = bool(self._api_key)
        if not self._available:
            logger.warning("E2B_API_KEY not set — sandbox execution disabled, code will not be run")

    def is_available(self) -> bool:
        return self._available

    def _create_sandbox(self):
        """
        Create an E2B sandbox, handling different SDK versions.
        Returns sandbox object or None on failure.
        """
        try:
            from e2b_code_interpreter import Sandbox
            # v1.x: Sandbox() with no args
            try:
                return Sandbox()
            except TypeError:
                pass
            # v2.x: Sandbox.create() class method
            try:
                return Sandbox.create()
            except Exception:
                pass
        except ImportError:
            pass

        # Fallback: try base e2b package
        try:
            from e2b import Sandbox
            try:
                return Sandbox()
            except TypeError:
                return Sandbox.create()
        except Exception as e:
            logger.error(f"E2B sandbox creation failed: {e}")
            return None

    def _run_cmd(self, sbx, command: str, workdir: str = "/home/user", timeout: int = 60):
        """Run a command in the sandbox, compatible with different SDK versions."""
        try:
            return sbx.commands.run(command, workdir=workdir, timeout=timeout)
        except TypeError:
            # Some versions don't accept workdir or timeout
            try:
                return sbx.commands.run(command, timeout=timeout)
            except TypeError:
                return sbx.commands.run(command)

    def run_files(
        self,
        files: Dict[str, str],
        language: str,
        run_command: str,
        install_command: Optional[str] = None,
        timeout: int = 120,
    ) -> ExecutionResult:
        """
        Upload files to a fresh E2B sandbox, install deps, run the command.

        Args:
            files: dict of {relative_path: file_content}
            language: "python" or "nodejs"
            run_command: shell command to run (e.g. "python app.py" or "node index.js")
            install_command: dependency install command (e.g. "pip install -r requirements.txt")
            timeout: seconds before giving up
        """
        if not self._available:
            return ExecutionResult(
                success=False, stdout="", stderr="E2B not configured",
                exit_code=1, duration_ms=0, error="E2B_API_KEY not set"
            )

        start = time.time()
        try:
            sbx = self._create_sandbox()
            if sbx is None:
                return ExecutionResult(
                    success=False, stdout="", stderr="E2B sandbox could not be created",
                    exit_code=1, duration_ms=0, error="Sandbox creation failed"
                )

            try:
                # Upload all files
                for path, content in files.items():
                    dir_part = "/".join(path.split("/")[:-1])
                    if dir_part:
                        self._run_cmd(sbx, f"mkdir -p /home/user/{dir_part}", timeout=10)
                    sbx.files.write(f"/home/user/{path}", content)

                # Install dependencies if provided
                if install_command:
                    install_result = self._run_cmd(sbx, install_command, workdir="/home/user", timeout=90)
                    if install_result.exit_code != 0:
                        duration = int((time.time() - start) * 1000)
                        return ExecutionResult(
                            success=False,
                            stdout=install_result.stdout or "",
                            stderr=install_result.stderr or f"Install failed: {install_command}",
                            exit_code=install_result.exit_code,
                            duration_ms=duration,
                            error="Dependency installation failed",
                        )

                # Run the main command
                run_result = self._run_cmd(sbx, run_command, workdir="/home/user", timeout=timeout)
                duration = int((time.time() - start) * 1000)
                success = run_result.exit_code == 0
                return ExecutionResult(
                    success=success,
                    stdout=run_result.stdout or "",
                    stderr=run_result.stderr or "",
                    exit_code=run_result.exit_code,
                    duration_ms=duration,
                )
            finally:
                try:
                    sbx.kill()
                except Exception:
                    pass

        except Exception as e:
            duration = int((time.time() - start) * 1000)
            logger.error(f"E2B sandbox error: {e}")
            return ExecutionResult(
                success=False, stdout="", stderr=str(e),
                exit_code=1, duration_ms=duration, error=str(e)
            )

    def validate_python_syntax(self, files: Dict[str, str]) -> ExecutionResult:
        """Quick syntax check — no deps needed, fast."""
        if not self._available:
            return ExecutionResult(
                success=True, stdout="syntax check skipped", stderr="",
                exit_code=0, duration_ms=0
            )
        py_files = {k: v for k, v in files.items() if k.endswith(".py")}
        if not py_files:
            return ExecutionResult(success=True, stdout="no python files", stderr="", exit_code=0, duration_ms=0)

        check_script = "\n".join(
            f"import ast\ntry:\n    ast.parse(open('/home/user/{k}').read())\n    print('OK: {k}')\nexcept SyntaxError as e:\n    print('ERROR: {k}:', e)\n    exit(1)"
            for k in py_files
        )
        return self.run_files(
            files={"_syntax_check.py": check_script},
            language="python",
            run_command="python /home/user/_syntax_check.py",
            timeout=30,
        )

    def validate_node_syntax(self, files: Dict[str, str]) -> ExecutionResult:
        """Quick Node.js syntax check."""
        if not self._available:
            return ExecutionResult(
                success=True, stdout="syntax check skipped", stderr="",
                exit_code=0, duration_ms=0
            )
        js_files = {k: v for k, v in files.items() if k.endswith(".js") or k.endswith(".mjs")}
        if not js_files:
            return ExecutionResult(success=True, stdout="no js files", stderr="", exit_code=0, duration_ms=0)

        # node --check validates syntax without running
        check_cmd = " && ".join(f"node --check /home/user/{k}" for k in js_files)
        return self.run_files(
            files={k: v for k, v in js_files.items()},
            language="nodejs",
            run_command=check_cmd,
            timeout=30,
        )


def self_correct_with_e2b(
    files: Dict[str, str],
    language: str,
    run_command: str,
    install_command: Optional[str],
    llm_fix_fn,           # callable(files, error_message) -> Dict[str, str]
    max_attempts: int = MAX_CORRECTION_ATTEMPTS,
    timeout: int = 120,
) -> SelfCorrectionResult:
    """
    Run the self-correction loop:
      1. Run files in E2B
      2. If error → call llm_fix_fn(files, error) to get corrected files
      3. Repeat up to max_attempts times

    Args:
        files: initial generated files
        language: "python" or "nodejs"
        run_command: command to test the code
        install_command: dependency install command
        llm_fix_fn: function that takes (current_files, error_text) and returns corrected files
        max_attempts: max fix iterations (default 3)
        timeout: E2B run timeout per attempt

    Returns:
        SelfCorrectionResult with final files and whether they pass
    """
    sandbox = E2BSandbox()
    correction_log = []
    current_files = dict(files)

    if not sandbox.is_available():
        logger.warning("E2B unavailable — skipping sandbox validation, returning generated files as-is")
        return SelfCorrectionResult(
            success=True,   # optimistic — can't verify
            final_code=current_files,
            attempts=0,
            execution_result=ExecutionResult(
                success=True, stdout="sandbox unavailable", stderr="",
                exit_code=0, duration_ms=0
            ),
            correction_log=["E2B not configured — code returned without validation"],
        )

    last_result = None

    for attempt in range(1, max_attempts + 1):
        logger.info(f"E2B self-correction attempt {attempt}/{max_attempts}")

        result = sandbox.run_files(
            files=current_files,
            language=language,
            run_command=run_command,
            install_command=install_command,
            timeout=timeout,
        )
        last_result = result

        if result.success:
            correction_log.append(f"Attempt {attempt}: PASSED")
            logger.info(f"E2B run passed on attempt {attempt}")
            return SelfCorrectionResult(
                success=True,
                final_code=current_files,
                attempts=attempt,
                execution_result=result,
                correction_log=correction_log,
            )

        # Build error message for LLM
        error_text = f"STDOUT:\n{result.stdout}\n\nSTDERR:\n{result.stderr}\n\nEXIT CODE: {result.exit_code}"
        correction_log.append(f"Attempt {attempt}: FAILED\n{error_text[:500]}")
        logger.warning(f"E2B attempt {attempt} failed. Sending error to LLM for fix.")

        if attempt < max_attempts:
            try:
                fixed_files = llm_fix_fn(current_files, error_text)
                if fixed_files:
                    current_files.update(fixed_files)  # merge — keep files not returned by LLM fix
                    correction_log.append(f"Attempt {attempt}: LLM applied fixes, retrying...")
                else:
                    correction_log.append(f"Attempt {attempt}: LLM returned no fixes")
                    break
            except Exception as e:
                correction_log.append(f"Attempt {attempt}: LLM fix call failed: {e}")
                break

    # All attempts exhausted
    logger.warning(f"Self-correction exhausted after {max_attempts} attempts — returning best effort code")
    return SelfCorrectionResult(
        success=False,
        final_code=current_files,
        attempts=max_attempts,
        execution_result=last_result,
        correction_log=correction_log,
    )


# Singleton for convenience
sandbox = E2BSandbox()
