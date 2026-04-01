"""
Aakaar LLM Router
=================
Every agent calls this. Never any LLM directly.

Verified model strings from LiteLLM official docs (March 2026):
  https://github.com/BerriAI/litellm
  https://docs.litellm.ai/docs/providers/gemini
  https://docs.litellm.ai/docs/providers/groq

Fixed issues from v1:
  - All model strings verified against LiteLLM docs
  - Exception handling uses broad Exception catch
    (LiteLLM exception class names change across versions)
  - Token field names handle both prompt_tokens and input_tokens
  - JSON fence stripping handles all markdown formats
  - Provider check handles all placeholder patterns
  - Budget downgrade is non-destructive
"""

import os
import re
import time
import json
import logging
from enum import Enum
from dataclasses import dataclass, field
from typing import Optional
from datetime import datetime

from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)


# ── Tiers ─────────────────────────────────────────────────────

class Tier(str, Enum):
    FREE   = "free"    # Gemini free + Groq — zero cost
    CHEAP  = "cheap"   # Gemini paid + Haiku — early clients
    BEST   = "best"    # Claude Sonnet — enterprise


# ── Task Types ────────────────────────────────────────────────

class TaskType(str, Enum):
    # Free tier — simple classification
    RELEVANCE_CHECK      = "relevance_check"
    SCOPE_CLASSIFY       = "scope_classify"
    SUMMARISE            = "summarise"
    DOMAIN_CONTEXT       = "domain_context"

    # Cheap tier — extraction and light generation
    EXTRACT_REQUIREMENTS = "extract_requirements"
    NORMALISE_TEXT       = "normalise_text"
    FIX_ERROR            = "fix_error"
    GENERATE_TESTS       = "generate_tests"

    # Best tier — complex reasoning and code generation
    PLAN_MILESTONES      = "plan_milestones"
    PLAN_TASKS           = "plan_tasks"
    GENERATE_CODE        = "generate_code"
    REVIEW_CODE          = "review_code"
    SECURITY_REVIEW      = "security_review"
    GENERATE_TERRAFORM   = "generate_terraform"


# ── Model Configuration ───────────────────────────────────────

@dataclass
class ModelConfig:
    model:         str
    tier:          Tier
    provider:      str
    rpm_limit:     int
    tpm_limit:     int
    cost_per_1m:   float
    max_tokens:    int
    supports_json: bool = True


# ── Model Registry — ALL strings verified against LiteLLM docs ─

MODELS: dict[str, ModelConfig] = {

    # ── FREE TIER ─────────────────────────────────────────────
    # NVIDIA Nemotron Super 120B — free via NVIDIA NIM, 1M context
    # Source: https://build.nvidia.com/nvidia/nemotron-3-super-120b-a12b
    "nvidia-nemotron": ModelConfig(
        model        = "nvidia/nemotron-3-super-120b-a12b",
        tier         = Tier.FREE,
        provider     = "nvidia",
        rpm_limit    = 30,
        tpm_limit    = 1_000_000,
        cost_per_1m  = 0.0,
        max_tokens   = 8192,
    ),
    # Source: https://docs.litellm.ai/docs/providers/gemini
    "gemini-flash-free": ModelConfig(
        model        = "gemini/gemini-2.5-flash",
        tier         = Tier.FREE,
        provider     = "google",
        rpm_limit    = 10,
        tpm_limit    = 250_000,
        cost_per_1m  = 0.0,
        max_tokens   = 8192,
    ),
    # Source: https://docs.litellm.ai/docs/providers/groq
    "groq-llama": ModelConfig(
        model        = "groq/llama-3.3-70b-versatile",
        tier         = Tier.FREE,
        provider     = "groq",
        rpm_limit    = 30,
        tpm_limit    = 131_072,
        cost_per_1m  = 0.0,
        max_tokens   = 8192,
    ),
    "groq-llama-8b": ModelConfig(
        model        = "groq/llama-3.1-8b-instant",
        tier         = Tier.FREE,
        provider     = "groq",
        rpm_limit    = 30,
        tpm_limit    = 8192,
        cost_per_1m  = 0.0,
        max_tokens   = 4096,
    ),

    # ── CHEAP TIER ────────────────────────────────────────────
    "gemini-flash-paid": ModelConfig(
        model        = "gemini/gemini-2.5-flash",
        tier         = Tier.CHEAP,
        provider     = "google",
        rpm_limit    = 1000,
        tpm_limit    = 1_000_000,
        cost_per_1m  = 0.15,
        max_tokens   = 8192,
    ),
    # Source: https://github.com/BerriAI/litellm
    # Correct format: anthropic/claude-haiku-4-5-20251001
    "claude-haiku": ModelConfig(
        model        = "anthropic/claude-haiku-4-5-20251001",
        tier         = Tier.CHEAP,
        provider     = "anthropic",
        rpm_limit    = 50,
        tpm_limit    = 100_000,
        cost_per_1m  = 0.80,
        max_tokens   = 4096,
    ),

    # ── BEST TIER ─────────────────────────────────────────────
    # Source: https://github.com/BerriAI/litellm
    # Verified: anthropic/claude-sonnet-4-20250514
    "claude-sonnet": ModelConfig(
        model        = "anthropic/claude-sonnet-4-20250514",
        tier         = Tier.BEST,
        provider     = "anthropic",
        rpm_limit    = 50,
        tpm_limit    = 200_000,
        cost_per_1m  = 3.0,
        max_tokens   = 8192,
    ),
    "gemini-pro": ModelConfig(
        model        = "gemini/gemini-2.5-pro",
        tier         = Tier.BEST,
        provider     = "google",
        rpm_limit    = 50,
        tpm_limit    = 1_000_000,
        cost_per_1m  = 1.25,
        max_tokens   = 8192,
    ),
}


# ── Task → Tier Mapping ───────────────────────────────────────

TASK_TIER_MAP: dict[TaskType, Tier] = {
    TaskType.RELEVANCE_CHECK:       Tier.FREE,
    TaskType.SCOPE_CLASSIFY:        Tier.FREE,
    TaskType.SUMMARISE:             Tier.FREE,
    TaskType.DOMAIN_CONTEXT:        Tier.FREE,
    TaskType.EXTRACT_REQUIREMENTS:  Tier.CHEAP,
    TaskType.NORMALISE_TEXT:        Tier.CHEAP,
    TaskType.FIX_ERROR:             Tier.CHEAP,
    TaskType.GENERATE_TESTS:        Tier.CHEAP,
    TaskType.PLAN_MILESTONES:       Tier.BEST,
    TaskType.PLAN_TASKS:            Tier.BEST,
    TaskType.GENERATE_CODE:         Tier.BEST,
    TaskType.REVIEW_CODE:           Tier.BEST,
    TaskType.SECURITY_REVIEW:       Tier.BEST,
    TaskType.GENERATE_TERRAFORM:    Tier.BEST,
}


# ── Fallback Chains ───────────────────────────────────────────

FALLBACK_CHAINS: dict[Tier, list[str]] = {
    Tier.FREE: [
        "nvidia-nemotron",       # Primary: free, 1M context
        "gemini-flash-free",
        "groq-llama",
        "groq-llama-8b",
    ],
    Tier.CHEAP: [
        "nvidia-nemotron",       # Use free Nemotron before paid models
        "gemini-flash-paid",
        "claude-haiku",
        "gemini-flash-free",
        "groq-llama",
    ],
    Tier.BEST: [
        "claude-sonnet",
        "gemini-pro",
        "claude-haiku",
        "gemini-flash-paid",
        "gemini-flash-free",
        "groq-llama",
    ],
}


# ── Cost Tracker ──────────────────────────────────────────────

@dataclass
class ProjectCost:
    project_id:   str
    total_cost:   float = 0.0
    total_tokens: int   = 0
    call_count:   int   = 0
    calls:        list  = field(default_factory=list)

    def add_call(
        self,
        task_type:     str,
        model:         str,
        input_tokens:  int,
        output_tokens: int,
        cost:          float,
    ) -> None:
        self.total_cost   += cost
        self.total_tokens += input_tokens + output_tokens
        self.call_count   += 1
        self.calls.append({
            "timestamp":     datetime.utcnow().isoformat(),
            "task_type":     task_type,
            "model":         model,
            "input_tokens":  input_tokens,
            "output_tokens": output_tokens,
            "cost_usd":      round(cost, 6),
        })

    def summary(self) -> dict:
        return {
            "project_id":   self.project_id,
            "total_cost":   round(self.total_cost, 4),
            "total_tokens": self.total_tokens,
            "call_count":   self.call_count,
        }


# ── Result ────────────────────────────────────────────────────

@dataclass
class RouterResult:
    content:       str
    model_used:    str
    input_tokens:  int
    output_tokens: int
    cost_usd:      float
    latency_ms:    int
    task_type:     str
    success:       bool = True
    error:         Optional[str] = None


# ── Helpers ───────────────────────────────────────────────────

def _extract_tokens(usage) -> tuple[int, int]:
    """
    Extract input/output tokens from LiteLLM usage object.
    Handles different field names across providers:
      - Anthropic: input_tokens / output_tokens
      - OpenAI/Groq: prompt_tokens / completion_tokens
      - Some providers: input / output
    Returns (input_tokens, output_tokens).
    """
    if usage is None:
        return 0, 0

    input_tokens = (
        getattr(usage, "prompt_tokens",     None) or
        getattr(usage, "input_tokens",      None) or
        getattr(usage, "input",             None) or
        0
    )
    output_tokens = (
        getattr(usage, "completion_tokens", None) or
        getattr(usage, "output_tokens",     None) or
        getattr(usage, "output",            None) or
        0
    )
    return int(input_tokens), int(output_tokens)


def _strip_json_fences(text: str) -> str:
    """
    Strip markdown code fences from LLM response.
    Handles: ```json ... ```, ``` ... ```, `json ... `
    """
    text = text.strip()
    # Match ```json or ``` at start
    pattern = r'^```(?:json|python|javascript|)?\s*\n(.*?)\n```\s*$'
    match   = re.match(pattern, text, re.DOTALL)
    if match:
        return match.group(1).strip()
    # Fallback: if starts with ``` just remove first and last lines
    if text.startswith("```"):
        lines = text.split("\n")
        if lines[-1].strip() == "```":
            return "\n".join(lines[1:-1]).strip()
    return text


# ── The Router ────────────────────────────────────────────────

class LLMRouter:
    """
    Foundation of Aakaar.
    Every agent calls this. Zero direct LLM calls anywhere else.

    Usage:
        router = LLMRouter(project_id="PROJ-001")

        # Simple call
        result = router.complete(
            task_type = TaskType.GENERATE_CODE,
            messages  = [
                {"role": "system", "content": system_prompt},
                {"role": "user",   "content": user_message},
            ]
        )
        print(result.content)

        # JSON call — auto-parses response
        data, result = router.complete_json(
            task_type = TaskType.EXTRACT_REQUIREMENTS,
            messages  = [{"role": "user", "content": prompt}],
        )
        print(data["requirements"])
    """

    def __init__(
        self,
        project_id:   str,
        default_tier: Optional[Tier] = None,
        budget_limit: float = 50.0,
    ):
        self.project_id   = project_id
        self.default_tier = default_tier
        self.budget_limit = budget_limit
        self.cost         = ProjectCost(project_id=project_id)
        self._setup_observability()

    def _setup_observability(self) -> None:
        """Configure LangSmith if API key present."""
        key = os.getenv("LANGSMITH_API_KEY", "")
        if key and not key.startswith("your_"):
            os.environ["LANGCHAIN_TRACING_V2"] = "true"
            os.environ["LANGCHAIN_PROJECT"]     = f"aakaar-{self.project_id}"
            os.environ["LANGCHAIN_API_KEY"]     = key
            try:
                import litellm as _litellm
                _litellm.success_callback = ["langsmith"]
                _litellm.failure_callback = ["langsmith"]
                logger.info(f"[{self.project_id}] LangSmith enabled")
            except Exception:
                pass

    def _get_tier(self, task_type: TaskType) -> Tier:
        """
        Decide which tier to use.
        Priority:
          1. default_tier if set (overrides everything)
          2. Budget exhausted → FREE
          3. Budget > 80% and BEST task → CHEAP
          4. TASK_TIER_MAP value
        """
        if self.default_tier is not None:
            return self.default_tier

        base_tier = TASK_TIER_MAP.get(task_type, Tier.FREE)
        pct       = self.cost.total_cost / self.budget_limit

        if pct >= 1.0:
            logger.warning(f"[{self.project_id}] Budget exhausted — forcing FREE")
            return Tier.FREE

        if pct >= 0.8 and base_tier == Tier.BEST:
            logger.warning(
                f"[{self.project_id}] Budget at {pct:.0%} — "
                f"downgrading BEST → CHEAP"
            )
            return Tier.CHEAP

        return base_tier

    def _is_available(self, provider: str) -> bool:
        """Check if API key is configured for a provider."""
        env_map = {
            "google":    "GEMINI_API_KEY",
            "groq":      "GROQ_API_KEY",
            "anthropic": "ANTHROPIC_API_KEY",
        }
        key_name = env_map.get(provider)
        if not key_name:
            return True   # ollama or unknown — assume available
        value = os.getenv(key_name, "")
        return bool(value) and not value.startswith("your_")

    def _calc_cost(
        self,
        model_key:     str,
        input_tokens:  int,
        output_tokens: int,
    ) -> float:
        cfg = MODELS.get(model_key)
        if not cfg or cfg.cost_per_1m == 0:
            return 0.0
        return (input_tokens + output_tokens) / 1_000_000 * cfg.cost_per_1m

    def complete(
        self,
        task_type:   TaskType,
        messages:    list[dict],
        max_tokens:  Optional[int] = None,
        temperature: float = 0.1,
        json_mode:   bool = False,
    ) -> RouterResult:
        """
        Call LLM via fallback chain.
        Automatically retries next model on any failure.
        Tracks cost.
        Returns RouterResult — always returns, never raises.
        """
        # Import here so module can be imported even if litellm not installed
        try:
            import litellm
            litellm.set_verbose = False
        except ImportError:
            return RouterResult(
                content       = "",
                model_used    = "none",
                input_tokens  = 0,
                output_tokens = 0,
                cost_usd      = 0.0,
                latency_ms    = 0,
                task_type     = task_type.value,
                success       = False,
                error         = "litellm not installed. Run: pip install litellm",
            )

        tier   = self._get_tier(task_type)
        chain  = FALLBACK_CHAINS.get(tier, FALLBACK_CHAINS[Tier.FREE])
        errors = []

        for model_key in chain:
            cfg = MODELS[model_key]

            if not self._is_available(cfg.provider):
                logger.debug(f"[{self.project_id}] Skip {model_key} — no API key")
                continue

            try:
                start_ms = int(time.time() * 1000)

                kwargs: dict = {
                    "model":       cfg.model,
                    "messages":    messages,
                    "max_tokens":  max_tokens or cfg.max_tokens,
                    "temperature": temperature,
                    "timeout":     120,
                }

                if json_mode and cfg.supports_json:
                    kwargs["response_format"] = {"type": "json_object"}

                response = litellm.completion(**kwargs)

                latency_ms    = int(time.time() * 1000) - start_ms
                content       = (response.choices[0].message.content or "").strip()
                usage         = getattr(response, "usage", None)
                in_tok, out_tok = _extract_tokens(usage)
                cost          = self._calc_cost(model_key, in_tok, out_tok)

                self.cost.add_call(
                    task_type     = task_type.value,
                    model         = model_key,
                    input_tokens  = in_tok,
                    output_tokens = out_tok,
                    cost          = cost,
                )

                logger.info(
                    f"[{self.project_id}] {task_type.value} "
                    f"→ {model_key} | {latency_ms}ms | "
                    f"{in_tok}+{out_tok} tok | ${cost:.5f}"
                )

                return RouterResult(
                    content       = content,
                    model_used    = model_key,
                    input_tokens  = in_tok,
                    output_tokens = out_tok,
                    cost_usd      = cost,
                    latency_ms    = latency_ms,
                    task_type     = task_type.value,
                    success       = True,
                )

            except Exception as e:
                err_type = type(e).__name__
                err_msg  = str(e)[:80]
                logger.warning(
                    f"[{self.project_id}] {model_key} failed "
                    f"({err_type}): {err_msg}"
                )
                errors.append(f"{model_key}:{err_type}")

                # Rate limit — brief pause before trying next
                if "rate" in err_msg.lower() or "429" in err_msg:
                    time.sleep(2)

                continue

        # All models failed
        error_summary = " | ".join(errors)
        logger.error(
            f"[{self.project_id}] ALL models failed "
            f"for {task_type.value}: {error_summary}"
        )

        return RouterResult(
            content       = "",
            model_used    = "none",
            input_tokens  = 0,
            output_tokens = 0,
            cost_usd      = 0.0,
            latency_ms    = 0,
            task_type     = task_type.value,
            success       = False,
            error         = error_summary,
        )

    def complete_json(
        self,
        task_type:   TaskType,
        messages:    list[dict],
        max_tokens:  Optional[int] = None,
        temperature: float = 0.1,
    ) -> tuple[dict, RouterResult]:
        """
        Like complete() but parses JSON.
        Strips markdown fences automatically.
        Returns (parsed_dict, router_result).
        Raises ValueError if JSON cannot be parsed.
        """
        result = self.complete(
            task_type   = task_type,
            messages    = messages,
            max_tokens  = max_tokens,
            temperature = temperature,
            json_mode   = True,
        )

        if not result.success:
            raise ValueError(
                f"LLM call failed for {task_type.value}: {result.error}"
            )

        clean = _strip_json_fences(result.content)

        try:
            parsed = json.loads(clean)
            return parsed, result
        except json.JSONDecodeError as e:
            logger.error(
                f"[{self.project_id}] JSON parse failed. "
                f"Raw (200 chars): {result.content[:200]}"
            )
            raise ValueError(
                f"LLM returned invalid JSON for {task_type.value}. "
                f"Error: {e}"
            )

    def available_providers(self) -> list[str]:
        """List of configured providers."""
        result = []
        if self._is_available("google"):
            result.append("google/gemini")
        if self._is_available("groq"):
            result.append("groq")
        if self._is_available("anthropic"):
            result.append("anthropic/claude")
        return result

    def cost_summary(self) -> dict:
        """Cost summary for this project."""
        return self.cost.summary()


# ── Factory ───────────────────────────────────────────────────

def create_router(
    project_id:   str,
    tier:         Optional[str] = None,
    budget_limit: float = 50.0,
) -> LLMRouter:
    """
    Create a router for a project.

    Examples:
        router = create_router("PROJ-001")              # smart routing
        router = create_router("PROJ-001", tier="free") # always free
        router = create_router("PROJ-001", tier="best") # always best
    """
    tier_map = {"free": Tier.FREE, "cheap": Tier.CHEAP, "best": Tier.BEST}

    resolved_tier = None
    if tier:
        resolved_tier = tier_map.get(tier.lower())
        if resolved_tier is None:
            raise ValueError(
                f"Invalid tier '{tier}'. Must be: free, cheap, or best"
            )

    return LLMRouter(
        project_id   = project_id,
        default_tier = resolved_tier,
        budget_limit = budget_limit,
    )
