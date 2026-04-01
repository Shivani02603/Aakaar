"""
LLM Vault
=========
Single source of truth for all LLM routing.
Change provider: change .env model string. Zero code changes.
All LLM calls go through LLMRouter which calls this vault.
No agent ever imports a provider SDK directly.
"""

import os
import logging
from typing import Optional, Tuple, Dict, Any
from dataclasses import dataclass
from enum import Enum

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class LLMProvider(str, Enum):
    ANTHROPIC = "anthropic"
    OPENAI = "openai"
    GEMINI = "gemini"
    GROQ = "groq"
    NVIDIA = "nvidia"
    LOCAL = "local"


class LLMTier(str, Enum):
    FREE = "free"
    CHEAP = "cheap"
    BEST = "best"


class LLMVault(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    anthropic_api_key: str = Field(default="", validation_alias="ANTHROPIC_API_KEY")
    openai_api_key: str = Field(default="", validation_alias="OPENAI_API_KEY")
    gemini_api_key: str = Field(default="", validation_alias="GEMINI_API_KEY")
    groq_api_key: str = Field(default="", validation_alias="GROQ_API_KEY")
    nvidia_api_key: str = Field(default="", validation_alias="NVIDIA_API_KEY")

    intelligence_model: str = "nvidia/nemotron-3-super-120b-a12b"
    intelligence_fallback: str = "groq/llama-3.3-70b-versatile"
    execution_model: str = "nvidia/nemotron-3-super-120b-a12b"
    execution_fallback: str = "groq/llama-3.3-70b-versatile"
    critic_model: str = "nvidia/nemotron-3-super-120b-a12b"
    critic_fallback: str = "groq/llama-3.3-70b-versatile"
    cheap_model: str = "groq/llama-3.1-8b-instant"
    cheap_fallback: str = "groq/llama-3.1-8b-instant"
    legal_model: str = "nvidia/nemotron-3-super-120b-a12b"
    legal_fallback: str = "groq/llama-3.3-70b-versatile"

    llm_tier: LLMTier = Field(default=LLMTier.BEST, validation_alias="LLM_TIER")
    budget_limit_usd: float = Field(default=25.0, validation_alias="BUDGET_LIMIT_USD")
    max_retries: int = Field(default=3, validation_alias="MAX_RETRIES")
    request_timeout: int = 120
    min_rpm_gap: float = 2.0

    def get_model(self, role: str) -> Tuple[str, str]:
        """Get model and fallback for a given role."""
        if self.llm_tier == LLMTier.FREE:
            return ("nvidia/nemotron-3-super-120b-a12b", "groq/llama-3.3-70b-versatile")
        if self.llm_tier == LLMTier.CHEAP:
            return ("nvidia/nemotron-3-super-120b-a12b", "groq/llama-3.3-70b-versatile")

        mapping = {
            "intelligence": (self.intelligence_model, self.intelligence_fallback),
            "execution": (self.execution_model, self.execution_fallback),
            "critic": (self.critic_model, self.critic_fallback),
            "cheap": (self.cheap_model, self.cheap_fallback),
            "legal": (self.legal_model, self.legal_fallback),
        }
        return mapping.get(role, (self.cheap_model, self.cheap_fallback))

    def get_provider_from_model(self, model: str) -> Optional[LLMProvider]:
        """Extract provider from model string (e.g., 'anthropic/claude-3.5-sonnet')."""
        if not model or "/" not in model:
            return None
        provider = model.split("/")[0].lower()
        try:
            return LLMProvider(provider)
        except ValueError:
            return None

    def has_provider(self, provider: LLMProvider) -> bool:
        """Check if provider API key is configured."""
        keys = {
            LLMProvider.ANTHROPIC: self.anthropic_api_key,
            LLMProvider.OPENAI: self.openai_api_key,
            LLMProvider.GEMINI: self.gemini_api_key,
            LLMProvider.GROQ: self.groq_api_key,
            LLMProvider.NVIDIA: self.nvidia_api_key,
        }
        return bool(keys.get(provider, ""))

    def get_api_key(self, provider: LLMProvider) -> Optional[str]:
        """Get API key for provider."""
        keys = {
            LLMProvider.ANTHROPIC: self.anthropic_api_key,
            LLMProvider.OPENAI: self.openai_api_key,
            LLMProvider.GEMINI: self.gemini_api_key,
            LLMProvider.GROQ: self.groq_api_key,
            LLMProvider.NVIDIA: self.nvidia_api_key,
        }
        return keys.get(provider) or None

    def get_base_url(self, provider: LLMProvider) -> Optional[str]:
        """Get base URL for provider API."""
        urls = {
            LLMProvider.ANTHROPIC: "https://api.anthropic.com",
            LLMProvider.OPENAI: "https://api.openai.com/v1",
            LLMProvider.GEMINI: "https://generativelanguage.googleapis.com/v1beta",
            LLMProvider.GROQ: "https://api.groq.com/openai/v1",
            LLMProvider.NVIDIA: "https://integrate.api.nvidia.com/v1",
        }
        return urls.get(provider)

    @property
    def is_configured(self) -> bool:
        """Check if at least one provider is configured."""
        return any(
            [
                self.has_provider(LLMProvider.ANTHROPIC),
                self.has_provider(LLMProvider.OPENAI),
                self.has_provider(LLMProvider.GEMINI),
                self.has_provider(LLMProvider.GROQ),
                self.has_provider(LLMProvider.NVIDIA),
            ]
        )


llm_vault = LLMVault()


class LLMRouter:
    """
    Routes LLM calls through LiteLLM with fallback support.
    Tracks costs and enforces budget limits.
    """

    def __init__(self, vault: LLMVault = None):
        self.vault = vault or llm_vault
        self._client = None

    async def complete(
        self,
        messages: list[Dict[str, str]],
        role: str = "execution",
        model: str = None,
        temperature: float = 0.7,
        max_tokens: int = 8192,
        **kwargs,
    ) -> Dict[str, Any]:
        """Make LLM call with automatic fallback and cost tracking."""
        import asyncio
        from backend.core.cost_tracker import cost_tracker

        if model is None:
            model, fallback = self.vault.get_model(role)
        else:
            fallback = None

        primary_provider = self.vault.get_provider_from_model(model)

        for attempt in range(self.vault.max_retries):
            try:
                response = await self._call_provider(
                    provider=primary_provider,
                    model=model,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    **kwargs,
                )

                usage = response.get("usage", {})
                cost = self._calculate_cost(model, usage)

                await cost_tracker.track_cost(
                    project_id=kwargs.get("project_id", "system"),
                    agent=kwargs.get("agent", role),
                    model=model,
                    input_tokens=usage.get("prompt_tokens", 0),
                    output_tokens=usage.get("completion_tokens", 0),
                    cost=cost,
                )

                return response

            except Exception as e:
                logger.warning(f"LLM call failed (attempt {attempt + 1}): {e}")

                if fallback and attempt == self.vault.max_retries - 1:
                    model = fallback
                    fallback = None
                    primary_provider = self.vault.get_provider_from_model(model)
                elif attempt >= self.vault.max_retries - 1:
                    raise

        raise RuntimeError("All LLM retry attempts exhausted")

    async def _call_provider(
        self,
        provider: Optional[LLMProvider],
        model: str,
        messages: list[Dict[str, str]],
        temperature: float,
        max_tokens: int,
        **kwargs,
    ) -> Dict[str, Any]:
        """Call specific provider - delegates to litellm."""
        try:
            import litellm

            litellm.drop_params = True
            litellm.set_verbose = False

            api_key = self.vault.get_api_key(provider) if provider else None
            base_url = self.vault.get_base_url(provider) if provider else None

            response = await litellm.acompletion(
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                api_key=api_key,
                base_url=base_url,
                **kwargs,
            )

            return self._parse_litellm_response(response)

        except ImportError:
            return await self._fallback_completion(
                model, messages, temperature, max_tokens, provider, **kwargs
            )

    async def _fallback_completion(
        self,
        model: str,
        messages: list[Dict[str, str]],
        temperature: float,
        max_tokens: int,
        provider: Optional[LLMProvider],
        **kwargs,
    ) -> Dict[str, Any]:
        """Fallback when litellm is not available."""
        from backend.core.llm_client import llm_client

        prompt = "\n".join([f"{m['role']}: {m['content']}" for m in messages])

        result = await llm_client.generate(
            prompt=prompt,
            system_prompt=messages[0].get("content", "")
            if messages and messages[0].get("role") == "system"
            else None,
            max_tokens=max_tokens,
            temperature=temperature,
        )

        return {
            "content": result["text"],
            "usage": {
                "prompt_tokens": result.get("input_tokens", 0),
                "completion_tokens": result.get("output_tokens", 0),
                "total_tokens": result.get("input_tokens", 0)
                + result.get("output_tokens", 0),
            },
            "model": model,
            "provider": provider.value if provider else "unknown",
        }

    def _parse_litellm_response(self, response) -> Dict[str, Any]:
        """Parse litellm response to standard format."""
        return {
            "content": response.choices[0].message.content,
            "usage": {
                "prompt_tokens": response.usage.prompt_tokens
                if hasattr(response.usage, "prompt_tokens")
                else 0,
                "completion_tokens": response.usage.completion_tokens
                if hasattr(response.usage, "completion_tokens")
                else 0,
                "total_tokens": response.usage.total_tokens
                if hasattr(response.usage, "total_tokens")
                else 0,
            },
            "model": response.model,
            "provider": response._hidden_params.get("model", "unknown")
            if hasattr(response, "_hidden_params")
            else "unknown",
        }

    def _calculate_cost(self, model: str, usage: Dict[str, int]) -> float:
        """Calculate cost based on model and token usage."""
        pricing = {
            "claude-sonnet": {"input": 0.003, "output": 0.015},
            "claude-opus": {"input": 0.015, "output": 0.075},
            "gpt-4o": {"input": 0.0025, "output": 0.01},
            "gpt-4-turbo": {"input": 0.01, "output": 0.03},
            "gemini-1.5-flash": {"input": 0.000075, "output": 0.0003},
            "gemini-1.5-pro": {"input": 0.00125, "output": 0.005},
            "llama-3.3-70b": {"input": 0.0002, "output": 0.0002},
            "llama-3.1-70b": {"input": 0.0002, "output": 0.0004},
            "llama-3.1-8b": {"input": 0.00005, "output": 0.0001},
        }

        model_lower = model.lower()
        for key, prices in pricing.items():
            if key in model_lower:
                input_cost = (usage.get("prompt_tokens", 0) / 1_000_000) * prices[
                    "input"
                ]
                output_cost = (usage.get("completion_tokens", 0) / 1_000_000) * prices[
                    "output"
                ]
                return input_cost + output_cost

        return 0.0


llm_router = LLMRouter()
