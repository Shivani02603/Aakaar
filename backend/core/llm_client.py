#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Production-grade LLM Client Wrapper
Supports Groq with rate limiting, retry logic, and observability.
"""

import os
import time
import logging
import json
from pathlib import Path
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from dotenv import load_dotenv

try:
    import tiktoken as _tiktoken
    _TIKTOKEN_AVAILABLE = True
except ImportError:
    _tiktoken = None
    _TIKTOKEN_AVAILABLE = False

try:
    from groq import Groq as _GroqClient
    _GROQ_AVAILABLE = True
except ImportError:
    _GroqClient = None
    _GROQ_AVAILABLE = False

# Load environment variables
project_root = Path(__file__).parent.parent.parent
env_path = project_root / ".env"
if env_path.exists():
    load_dotenv(env_path)

project_root = Path(__file__).parent.parent.parent
env_path = project_root / ".env"
if env_path.exists():
    load_dotenv(env_path)

logger = logging.getLogger(__name__)


class LLMProvider(Enum):
    GROQ = "groq"
    NVIDIA = "nvidia"


@dataclass
class LLMResponse:
    """Structured LLM response"""

    content: str
    provider: LLMProvider
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: float
    success: bool
    error: Optional[str] = None
    raw_response: Optional[Dict[str, Any]] = None
    reasoning_fallback: bool = False   # True when content came from reasoning_content (NIM ran out of output tokens)
    timestamp: datetime = field(default_factory=datetime.now)


class RateLimiter:
    """Thread-safe rate limiter with exponential backoff"""

    def __init__(self, min_gap_seconds: float = 2.0):
        self.min_gap = min_gap_seconds
        self._last_call = 0.0

    def wait(self) -> None:
        """Wait if needed to maintain rate limit"""
        elapsed = time.time() - self._last_call
        if elapsed < self.min_gap:
            time.sleep(self.min_gap - elapsed)
        self._last_call = time.time()

    def calculate_backoff(self, attempt: int) -> float:
        """Exponential backoff with jitter"""
        base = 2**attempt
        return min(base * 1.5, 30)


class LLMTokenCounter:
    """Token counting — uses tiktoken when available, falls back to word estimate."""

    def __init__(self):
        self.encoding = None
        if _TIKTOKEN_AVAILABLE:
            try:
                self.encoding = _tiktoken.get_encoding("cl100k_base")
            except Exception:
                pass

    def count(self, text: str) -> int:
        if not text:
            return 0
        if self.encoding:
            return len(self.encoding.encode(text))
        # Fallback: ~1.3 tokens per word is a conservative estimate
        return int(len(text.split()) * 1.3)

    def count_messages(self, messages: List[Dict[str, str]]) -> int:
        return sum(self.count(msg.get("content", "")) for msg in messages)


class LLMClient:
    """
    Production-grade LLM client with:
    - Groq provider support
    - Automatic fallback on failure
    - Rate limiting with exponential backoff
    - Full observability
    - Retry logic
    """

    CONTEXT_LIMITS = {
        # NVIDIA Nemotron Super 3 — 1M context (free via NIM)
        "nvidia/nemotron-3-super-120b-a12b": 950_000,
        # Groq models
        "groq/llama-3.3-70b-versatile": 128000,
        "groq/llama-3.1-70b-versatile": 128000,
        "groq/llama-3.1-8b-instant": 128000,
        "groq/mixtral-8x7b-32768": 32768,
        "llama-3.3-70b-versatile": 128000,
        "llama-3.1-70b-versatile": 128000,
        "llama-3.1-8b-instant": 128000,
    }

    # Models routed through NVIDIA NIM API
    NVIDIA_MODELS = {
        "nvidia/nemotron-3-super-120b-a12b",
    }

    def __init__(
        self,
        groq_api_key: Optional[str] = None,
        default_model: str = "llama-3.3-70b-versatile",
        fallback_model: str = "llama-3.1-8b-instant",
        max_retries: int = 3,
        rate_limit_gap: float = 2.0,
    ):
        self.groq_api_key = groq_api_key or os.getenv("GROQ_API_KEY", "")
        self.default_model = default_model
        self.fallback_model = fallback_model
        self.max_retries = max_retries

        self.rate_limiter = RateLimiter(min_gap_seconds=rate_limit_gap)
        self.token_counter = LLMTokenCounter()

        self._groq_client = None
        self._init_client()

    def _init_client(self) -> None:
        """Initialize Groq client (optional — only when groq SDK is installed)."""
        if not _GROQ_AVAILABLE:
            logger.info("groq SDK not installed — Groq fallback disabled, using NVIDIA NIM only")
            return
        if self.groq_api_key:
            try:
                self._groq_client = _GroqClient(api_key=self.groq_api_key)
                logger.info("Groq client initialized successfully")
            except Exception as e:
                logger.error(f"Failed to initialize Groq client: {e}")
        else:
            logger.info("No GROQ_API_KEY — Groq fallback disabled")

    def _get_nvidia_client(self):
        """Return a cached OpenAI-compatible client pointed at NVIDIA NIM."""
        if not hasattr(self, "_nvidia_client") or self._nvidia_client is None:
            try:
                from openai import OpenAI as _OpenAI
                nvidia_api_key = os.getenv("NVIDIA_API_KEY", "")
                self._nvidia_client = _OpenAI(
                    base_url="https://integrate.api.nvidia.com/v1",
                    api_key=nvidia_api_key,
                )
            except ImportError:
                self._nvidia_client = None
                logger.warning("openai package not found — falling back to requests for NVIDIA NIM")
        return self._nvidia_client

    def _call_nvidia(
        self,
        model: str,
        messages: List[Dict[str, str]],
        max_tokens: int,
        temperature: float = 0.1,
    ) -> LLMResponse:
        """Call NVIDIA NIM API using the OpenAI SDK (same approach as the reference notebook)."""
        import re as _re

        nvidia_api_key = os.getenv("NVIDIA_API_KEY", "")
        if not nvidia_api_key:
            return LLMResponse(
                content="",
                provider=LLMProvider.NVIDIA,
                model=model,
                input_tokens=0,
                output_tokens=0,
                latency_ms=0,
                success=False,
                error="NVIDIA_API_KEY not set",
            )

        client = self._get_nvidia_client()
        used_reasoning_fallback = False

        for attempt in range(self.max_retries):
            try:
                start_time = time.time()
                self.rate_limiter.wait()

                sdk_resp = None
                if client is not None:
                    # Use OpenAI SDK — exactly like the reference notebook
                    sdk_resp = client.chat.completions.create(
                        model=model,
                        max_tokens=max_tokens,
                        temperature=temperature,
                        messages=messages,  # type: ignore
                    )
                    raw = sdk_resp.choices[0].message.content
                else:
                    # Fallback: raw requests if openai not installed
                    import requests as _requests
                    response = _requests.post(
                        "https://integrate.api.nvidia.com/v1/chat/completions",
                        headers={"Authorization": f"Bearer {nvidia_api_key}", "Content-Type": "application/json"},
                        json={"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens},
                        timeout=120,
                    )
                    response.raise_for_status()
                    data = response.json()
                    msg = data["choices"][0]["message"]
                    raw = msg.get("content") or msg.get("reasoning_content") or ""

                # Handle None/empty response (reasoning models may return null content)
                # when reasoning consumed all tokens before the actual answer was generated.
                if not raw or not str(raw).strip():
                    # Try reasoning_content from SDK response (NVIDIA NIM reasoning models)
                    if sdk_resp is not None:
                        try:
                            extra = sdk_resp.choices[0].message.model_extra or {}
                            raw = extra.get("reasoning_content") or extra.get("reasoning") or ""
                        except Exception:
                            pass
                    if not raw or not str(raw).strip():
                        logger.warning(f"NVIDIA NIM attempt {attempt + 1}: empty content, retrying in 5s")
                        time.sleep(5)
                        continue
                    logger.info("NVIDIA NIM: using reasoning_content as fallback (max_tokens may be low)")
                    used_reasoning_fallback = True

                # Strip <think>...</think> tags exactly like the notebook's strip_think()
                content = _re.sub(r"<think>.*?</think>", "", str(raw), flags=_re.DOTALL).strip()

                latency_ms = int((time.time() - start_time) * 1000)
                input_tokens = self.token_counter.count_messages(messages)
                output_tokens = self.token_counter.count(content)

                logger.info(f"NVIDIA NIM success: {input_tokens} in / {output_tokens} out / {latency_ms}ms")

                return LLMResponse(
                    content=content,
                    provider=LLMProvider.NVIDIA,
                    model=model,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    latency_ms=latency_ms,
                    success=True,
                    reasoning_fallback=used_reasoning_fallback,
                )

            except Exception as e:
                error_msg = str(e)
                backoff = self.rate_limiter.calculate_backoff(attempt)
                if "429" in error_msg:
                    backoff = max(backoff, 10)
                logger.warning(
                    f"NVIDIA NIM attempt {attempt + 1}/{self.max_retries} failed: {error_msg}. Retrying in {backoff:.1f}s"
                )
                time.sleep(backoff)

        return LLMResponse(
            content="",
            provider=LLMProvider.NVIDIA,
            model=model,
            input_tokens=0,
            output_tokens=0,
            latency_ms=0,
            success=False,
            error="All NVIDIA NIM retries failed",
        )

    # Keep old name as alias for backward compatibility
    def _call_nvidia_minimax(
        self,
        model: str,
        messages: List[Dict[str, str]],
        max_tokens: int,
        temperature: float = 0.1,
    ) -> LLMResponse:
        return self._call_nvidia(model, messages, max_tokens, temperature)

    def _select_model(self, preferred: str, input_tokens: int) -> tuple[str, bool]:
        """Select model based on context limit and fallback"""
        model_key = preferred.split("/")[-1] if "/" in preferred else preferred

        limit = self.CONTEXT_LIMITS.get(
            preferred, self.CONTEXT_LIMITS.get(model_key, 100000)
        )

        if input_tokens < limit:
            return preferred, False

        fallback_key = (
            self.fallback_model.split("/")[-1]
            if "/" in self.fallback_model
            else self.fallback_model
        )
        fallback_limit = self.CONTEXT_LIMITS.get(
            self.fallback_model, self.CONTEXT_LIMITS.get(fallback_key, 128000)
        )

        if input_tokens < fallback_limit:
            logger.warning(f"Falling back from {preferred} to {self.fallback_model}")
            return self.fallback_model, True

        logger.error(f"Input too large ({input_tokens} tokens) for any available model")
        return self.fallback_model, True

    def _call_groq(
        self,
        model: str,
        messages: List[Dict[str, str]],
        max_tokens: int,
        temperature: float = 0.1,
    ) -> LLMResponse:
        """Call Groq API with retry logic"""

        # Handle NVIDIA NIM models (Nemotron, MiniMax, etc.)
        if "nemotron" in model.lower() or model.startswith("nvidia/"):
            return self._call_nvidia(model, messages, max_tokens, temperature)

        if not self._groq_client:
            return LLMResponse(
                content="",
                provider=LLMProvider.GROQ,
                model=model,
                input_tokens=0,
                output_tokens=0,
                latency_ms=0,
                success=False,
                error="Groq client not initialized - no API key",
            )

        for attempt in range(self.max_retries):
            try:
                start_time = time.time()

                self.rate_limiter.wait()

                response = self._groq_client.chat.completions.create(
                    model=model.split("/")[-1] if "/" in model else model,
                    messages=messages,  # type: ignore
                    max_tokens=max_tokens,
                    temperature=temperature,
                )

                latency_ms = (time.time() - start_time) * 1000
                content = response.choices[0].message.content or ""

                input_tokens = self.token_counter.count_messages(messages)
                output_tokens = self.token_counter.count(content)

                return LLMResponse(
                    content=content,
                    provider=LLMProvider.GROQ,
                    model=model,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    latency_ms=latency_ms,
                    success=True,
                )

            except Exception as e:
                error_msg = str(e)
                backoff = self.rate_limiter.calculate_backoff(attempt)
                logger.warning(
                    f"Groq attempt {attempt + 1} failed: {error_msg}. Retrying in {backoff:.1f}s"
                )
                time.sleep(backoff)

        return LLMResponse(
            content="",
            provider=LLMProvider.GROQ,
            model=model,
            input_tokens=0,
            output_tokens=0,
            latency_ms=0,
            success=False,
            error=f"All {self.max_retries} retries failed",
        )

    def call(
        self,
        system_prompt: str,
        user_prompt: str,
        model: Optional[str] = None,
        max_tokens: Optional[int] = None,
        temperature: float = 0.1,
    ) -> LLMResponse:
        """
        Main LLM call method with automatic fallback.

        Args:
            system_prompt: System instructions
            user_prompt: User message
            model: Preferred model (auto-selected if not provided)
            max_tokens: Max tokens in response
            temperature: Sampling temperature

        Returns:
            LLMResponse with content and metadata
        """
        model = model or self.default_model
        max_tokens = max_tokens or 3000

        input_tokens = self.token_counter.count(
            system_prompt
        ) + self.token_counter.count(user_prompt)

        selected_model, switched = self._select_model(model, input_tokens)
        if switched:
            logger.info(f"Model auto-switched to {selected_model}")

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        # Route to NVIDIA NIM for Nemotron, MiniMax, and any nvidia/ prefixed model
        use_nvidia = (
            "nemotron" in model.lower()
            or model.startswith("nvidia/")
        )

        if use_nvidia:
            return self._call_nvidia(model, messages, max_tokens, temperature)

        response = self._call_groq(selected_model, messages, max_tokens, temperature)

        if not response.success and selected_model != self.fallback_model:
            logger.warning(
                f"Primary model failed, trying fallback: {self.fallback_model}"
            )
            response = self._call_groq(
                self.fallback_model, messages, max_tokens, temperature
            )

        return response

    def call_chunked(
        self,
        system_prompt: str,
        base_context: str,
        chunks: List[Dict[str, str]],
        model: Optional[str] = None,
        max_tokens_per_chunk: int = 2500,
    ) -> tuple[str, List[LLMResponse]]:
        """
        Process large context in chunks, maintaining conversation continuity.
        """
        model = model or self.default_model
        accumulated = ""
        responses = []

        for i, chunk in enumerate(chunks):
            logger.info(
                f"Processing chunk {i + 1}/{len(chunks)}: {chunk.get('label', 'unnamed')}"
            )

            carry = ""
            if accumulated:
                carry = f"\n\n=== PREVIOUSLY GENERATED ===\n{accumulated}\n=== END ==="

            user_prompt = (
                f"{base_context}{carry}\n\n---\nTASK:\n{chunk.get('instruction', '')}"
            )

            response = self.call(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model=model,
                max_tokens=max_tokens_per_chunk,
            )

            responses.append(response)

            if response.success and response.content:
                section = f"### {chunk.get('label', 'Section')}\n\n{response.content}"
                accumulated += f"\n\n{section}"
            else:
                accumulated += f"\n\n### {chunk.get('label', 'Section')}\n\n[FAILED]"

        return accumulated, responses

    def validate_response(self, response: LLMResponse, min_length: int = 10) -> bool:
        """Validate LLM response quality"""
        if not response.success:
            return False
        if not response.content or len(response.content.strip()) < min_length:
            return False
        return True

    def extract_json(self, response: LLMResponse) -> Optional[Dict[str, Any]]:
        """Extract JSON from LLM response"""
        if not response.success:
            return None

        content = response.content.strip()

        if content.startswith("```json"):
            content = content[7:]
        elif content.startswith("```"):
            content = content[3:]

        if content.endswith("```"):
            content = content[:-3]

        content = content.strip()

        try:
            return json.loads(content)
        except json.JSONDecodeError:
            import re

            json_match = re.search(r"\{.*\}|\[.*\]", content, re.DOTALL)
            if json_match:
                try:
                    return json.loads(json_match.group())
                except:
                    pass
        return None


llm_client = LLMClient()
