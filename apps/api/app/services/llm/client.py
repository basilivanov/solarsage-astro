# ############################################################################
# AI_HEADER: MODULE_LLM_CLIENT
# ROLE: LLM HTTP client — OpenRouter and Anthropic providers with a configured
#       OpenRouter fallback model.
# DEPENDENCIES: anthropic, httpx, app.core.config
# GRACE_ANCHORS: [OPENROUTER_CLIENT, FALLBACK_CLIENT, ANTHROPIC_CLIENT, LLM_CLIENT_FALLBACK]
# ############################################################################

# START_MODULE_CONTRACT: M-LLM-CLIENT
# purpose: Provide HTTP/SDK client for LLM providers with fallback chain.
# owns:
#   - apps/api/app/services/llm/client.py
# inputs:
#   - prompt (str), max_tokens (int)
# outputs:
#   - str | None (generated text)
# dependencies:
#   - M-CONFIG (settings)
#   - anthropic, httpx
# side_effects:
#   - HTTP requests to OpenRouter / Anthropic (optionally routed through
#     settings.openrouter_proxy_url with trust_env=False when configured)
# emitted_logs: llm.response_rejected
# invariants:
#   - falls back through models: primary OpenRouter → configured fallback → None
#   - OPENROUTER_PROXY_URL affects OpenRouter httpx.AsyncClient calls only
#   - never logs openrouter_api_key or proxy credentials
# failure_policy:
#   - returns None if all providers fail
#   - raises HoraryGenerationError if horary fails after 2 attempts
# non_goals:
#   - no streaming (MVP uses synchronous generation)
# END_MODULE_CONTRACT: M-LLM-CLIENT

# START_MODULE_MAP: M-LLM-CLIENT
# public_entrypoints:
#   - LLMClient._generate_text
# semantic_blocks:
#   - OPENROUTER_CLIENT: primary provider
#   - FALLBACK_CLIENT: configured OpenRouter fallback model
#   - ANTHROPIC_CLIENT: legacy SDK boundary
#   - LLM_CLIENT_FALLBACK: fallback chain logic
# owned_tests:
#   - apps/api/tests/test_llm_service.py
#   - apps/api/tests/test_openrouter_proxy.py
# END_MODULE_MAP: M-LLM-CLIENT

from __future__ import annotations

from typing import Any

import anthropic
import httpx

from app.core.config import settings
from app.core.logging import log_event, log_block


def _error_reason(exc: Exception) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    if isinstance(exc, httpx.HTTPStatusError):
        return f"http_{exc.response.status_code}"
    return type(exc).__name__


class HoraryGenerationError(RuntimeError):
    """Raised when structured horary answer generation fails.

    Per docs/FAILURE_HANDLING_CANON.md and W-HORARY-ANSWER-QUALITY-V1,
    the service must mark the question failed and refund the credit
    instead of returning a generic fallback answer.
    """


def _openrouter_client_kwargs() -> dict[str, Any]:
    # START_FUNCTION_CONTRACT: F-M-LLM-CLIENT._openrouter_client_kwargs
    # purpose: Build optional httpx.AsyncClient proxy kwargs strictly for OpenRouter egress.
    # inputs: none (reads settings.openrouter_proxy_url)
    # returns: {"proxy": proxy_url, "trust_env": False} when configured, else {}
    # side_effects: none
    # emitted_logs: none (never logs proxy credentials)
    # error_behavior: treats non-string / blank settings values as unconfigured
    # END_FUNCTION_CONTRACT: F-M-LLM-CLIENT._openrouter_client_kwargs
    raw_proxy = getattr(settings, "openrouter_proxy_url", "")
    proxy_url = raw_proxy.strip() if isinstance(raw_proxy, str) else ""
    if proxy_url:
        return {"proxy": proxy_url, "trust_env": False}
    return {}


class LLMClient:

    def __init__(self):
        self.provider = settings.llm_provider

        if self.provider == "anthropic":
            if not settings.anthropic_api_key:
                raise ValueError("ANTHROPIC_API_KEY not set")
            self.anthropic_client = anthropic.Anthropic(
                api_key=settings.anthropic_api_key
            )
        elif self.provider != "openrouter":
            raise ValueError(f"Unknown LLM provider: {self.provider}")

    async def _openrouter_generate(
        self,
        prompt: str,
        max_tokens: int,
        *,
        model: str | None = None,
    ) -> str:
        resolved_model = model or settings.llm_model
        body: dict[str, Any] = {
            "model": resolved_model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
        }
        if resolved_model.startswith("google/gemini-2.5"):
            body["reasoning"] = {"effort": "none"}
        async with httpx.AsyncClient(**_openrouter_client_kwargs()) as client:
            resp = await client.post(
                f"{settings.openrouter_base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.openrouter_api_key}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": settings.openrouter_site_url or "",
                    "X-Title": settings.openrouter_app_name,
                },
                json=body,
                timeout=60.0,
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"].strip()

    async def _deepseek_generate(self, prompt: str, max_tokens: int) -> str:
        # Keep the legacy method name for compatibility; use the supported
        # OpenRouter-owned fallback model.
        return await self._openrouter_generate(
            prompt,
            max_tokens,
            model=settings.llm_fallback_model,
        )

    async def _anthropic_generate(self, prompt: str, max_tokens: int) -> str:
        resp = self.anthropic_client.messages.create(
            model=settings.llm_model,
            max_tokens=max_tokens,
            messages=[{"role": "user", "content": prompt}],
        )
        return resp.content[0].text.strip()

    async def _generate_text(self, prompt: str, max_tokens: int) -> str | None:
        """Generate text with fallback: OpenRouter → configured model → None."""
        try:
            return await self._openrouter_generate(prompt, max_tokens)
        except Exception as e:
            with log_block(slice="W-5.1", module="M-LLM-SERVICE", block="LLM_CLIENT"):
                log_event(
                    "llm.response_rejected",
                    level="warn",
                    msg=f"[LLM] OpenRouter failed: {type(e).__name__}",
                    payload={"reason": _error_reason(e)},
                )

        try:
            return await self._deepseek_generate(prompt, max_tokens)
        except Exception as e:
            with log_block(slice="W-5.1", module="M-LLM-SERVICE", block="LLM_CLIENT"):
                log_event(
                    "llm.response_rejected",
                    level="warn",
                    msg=f"[LLM] OpenRouter fallback failed: {type(e).__name__}",
                    payload={"reason": _error_reason(e)},
                )

        return None
