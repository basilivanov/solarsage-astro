# ############################################################################
# AI_HEADER: TEST_LLM_SERVICE
# ROLE: Unit tests for LLM transport settings, OpenRouter strict schema requests,
#       and configured fallback model forwarding.
# DEPENDENCIES: pytest, unittest.mock, app.services.llm_service, app.services.llm.client
# GRACE_ANCHORS: [TEST_FLASH_STRICT_TRANSPORT]
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-LLM-SERVICE
# purpose: Test LLM transport defaults, strict OpenRouter JSON schema forwarding, and fallback routing.
# owns:
#   - apps/api/tests/test_llm_service.py
# inputs:
#   - Settings configurations and mocked HTTP clients
# outputs:
#   - pytest test results
# dependencies:
#   - pytest, pytest-asyncio
#   - unittest.mock
#   - M-LLM-SERVICE
# invariants:
#   - all tests use mocked HTTP transport (no real API calls)
# failure_policy:
#   - test failure -> CI fails
# non_goals:
#   - no integration tests with real API
# END_MODULE_CONTRACT

# START_MODULE_MAP: M-TEST-LLM-SERVICE
# public_entrypoints:
#   - test_today_narrative_settings_defaults_and_csv_fallbacks
#   - test_openrouter_legacy_body_is_byte_identical
#   - test_openrouter_strict_transport_has_system_models_and_provider_guard
#   - test_generate_text_forwards_model_system_and_models
#   - test_legacy_fallback_uses_configured_openrouter_model
#   - test_legacy_client_fallback_uses_configured_openrouter_model
# semantic_blocks:
#   - TEST_FLASH_STRICT_TRANSPORT: verify transport settings, strict JSON requests, and fallback models
# owned_tests: (self)
# END_MODULE_MAP

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from app.core.config import Settings
from app.services.llm_service import LLMService
from app.services.llm.client import LLMClient


# START_BLOCK: TEST_FLASH_STRICT_TRANSPORT
def test_today_narrative_settings_defaults_and_csv_fallbacks() -> None:
    defaults = Settings(_env_file=None)
    assert defaults.llm_model == "google/gemini-2.5-flash"
    assert defaults.llm_fallback_model == "openai/gpt-4.1-mini"
    assert defaults.today_narrative_model_pregen == "google/gemini-2.5-flash"
    assert defaults.today_narrative_model_ondemand == "google/gemini-2.5-flash"
    assert defaults.today_narrative_fallback_models == [
        "openai/gpt-4.1-mini",
        "google/gemma-4-31b-it",
    ]
    assert defaults.today_narrative_prompt_version == "today-narrative-v7"
    assert defaults.today_narrative_pregen_max_output_tokens == 3000

    configured = Settings(
        _env_file=None,
        TODAY_NARRATIVE_FALLBACK_MODELS="model-a, model-b",
    )
    assert configured.today_narrative_fallback_models == ["model-a", "model-b"]


@pytest.mark.asyncio
async def test_openrouter_legacy_body_is_byte_identical() -> None:
    response = MagicMock()
    response.json = MagicMock(return_value={"choices": [{"message": {"content": "ok"}}]})
    response.raise_for_status = MagicMock()
    client = MagicMock()
    client.post = AsyncMock(return_value=response)

    with patch("app.services.llm_service.httpx.AsyncClient") as mock_class:
        mock_class.return_value.__aenter__ = AsyncMock(return_value=client)
        mock_class.return_value.__aexit__ = AsyncMock(return_value=None)
        await LLMService()._openrouter_generate("prompt", 123)

    assert client.post.call_args.kwargs["json"] == {
        "model": "google/gemini-2.5-flash",
        "messages": [{"role": "user", "content": "prompt"}],
        "max_tokens": 123,
        "reasoning": {"effort": "none"},
    }


@pytest.mark.asyncio
async def test_openrouter_non_gemini_model_omits_reasoning_effort() -> None:
    response = MagicMock()
    response.json = MagicMock(return_value={"choices": [{"message": {"content": "ok"}}]})
    response.raise_for_status = MagicMock()
    client = MagicMock()
    client.post = AsyncMock(return_value=response)

    with patch("app.services.llm_service.httpx.AsyncClient") as mock_class:
        mock_class.return_value.__aenter__ = AsyncMock(return_value=client)
        mock_class.return_value.__aexit__ = AsyncMock(return_value=None)
        await LLMService()._openrouter_generate("prompt", 123, model="openai/gpt-4.1-mini")

    assert client.post.call_args.kwargs["json"] == {
        "model": "openai/gpt-4.1-mini",
        "messages": [{"role": "user", "content": "prompt"}],
        "max_tokens": 123,
    }


@pytest.mark.asyncio
async def test_openrouter_client_sets_reasoning_none_for_gemini_25_only() -> None:
    response = MagicMock()
    response.json = MagicMock(return_value={"choices": [{"message": {"content": "ok"}}]})
    response.raise_for_status = MagicMock()
    client = MagicMock()
    client.post = AsyncMock(return_value=response)

    with patch("app.services.llm.client.httpx.AsyncClient") as mock_class:
        mock_class.return_value.__aenter__ = AsyncMock(return_value=client)
        mock_class.return_value.__aexit__ = AsyncMock(return_value=None)
        await LLMClient()._openrouter_generate("prompt", 123)
        await LLMClient()._openrouter_generate("prompt", 123, model="openai/gpt-4.1-mini")

    assert client.post.call_args_list[0].kwargs["json"] == {
        "model": "google/gemini-2.5-flash",
        "messages": [{"role": "user", "content": "prompt"}],
        "max_tokens": 123,
        "reasoning": {"effort": "none"},
    }
    assert client.post.call_args_list[1].kwargs["json"] == {
        "model": "openai/gpt-4.1-mini",
        "messages": [{"role": "user", "content": "prompt"}],
        "max_tokens": 123,
    }


@pytest.mark.asyncio
async def test_openrouter_strict_transport_has_system_models_and_provider_guard() -> None:
    response_json = {"choices": [{"message": {"content": "{}"}}]}
    response = MagicMock()
    response.json = MagicMock(return_value=response_json)
    response.raise_for_status = MagicMock()
    client = MagicMock()
    client.post = AsyncMock(return_value=response)

    with patch("app.services.llm_service.httpx.AsyncClient") as mock_class:
        mock_class.return_value.__aenter__ = AsyncMock(return_value=client)
        mock_class.return_value.__aexit__ = AsyncMock(return_value=None)
        service = LLMService()
        await service._openrouter_generate(
            "facts",
            3000,
            system="rules",
            model="google/gemini-2.5-flash",
            models=["google/gemini-2.5-flash", "openai/gpt-4.1-mini"],
            json_schema={"type": "object"},
        )

    body = client.post.call_args.kwargs["json"]
    assert body["model"] == "google/gemini-2.5-flash"
    assert body["models"] == ["google/gemini-2.5-flash", "openai/gpt-4.1-mini"]
    assert body["reasoning"] == {"effort": "none"}
    assert body["messages"] == [
        {"role": "system", "content": "rules"},
        {"role": "user", "content": "facts"},
    ]
    assert body["max_tokens"] == 3000
    assert body["provider"] == {"require_parameters": True}
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {
            "name": "today_narrative",
            "strict": True,
            "schema": {"type": "object"},
        },
    }


@pytest.mark.asyncio
async def test_generate_text_forwards_model_system_and_models() -> None:
    service = LLMService()
    with patch.object(service, "_openrouter_generate", new=AsyncMock(return_value="ok")) as primary:
        result = await service._generate_text(
            "facts",
            3000,
            system="rules",
            model="deepseek/deepseek-v4-flash",
            models=["deepseek/deepseek-v4-flash", "google/gemma-4-31b-it"],
        )

    assert result == "ok"
    primary.assert_awaited_once_with(
        "facts",
        3000,
        json_schema=None,
        json_object=False,
        deadline_at=None,
        system="rules",
        model="deepseek/deepseek-v4-flash",
        models=["deepseek/deepseek-v4-flash", "google/gemma-4-31b-it"],
    )


@pytest.mark.asyncio
async def test_legacy_fallback_uses_configured_openrouter_model() -> None:
    service = LLMService()
    with patch("app.services.llm_service.settings.llm_fallback_model", "custom/fallback"):
        with patch.object(service, "_openrouter_generate", new=AsyncMock(return_value="ok")) as fallback:
            result = await service._deepseek_generate("prompt", 100)

    assert result == "ok"
    fallback.assert_awaited_once()
    assert fallback.await_args.kwargs["model"] == "custom/fallback"


@pytest.mark.asyncio
async def test_legacy_client_fallback_uses_configured_openrouter_model() -> None:
    client = LLMClient()
    with patch("app.services.llm.client.settings.llm_fallback_model", "custom/fallback"):
        with patch.object(client, "_openrouter_generate", new=AsyncMock(return_value="ok")) as fallback:
            result = await client._deepseek_generate("prompt", 100)

    assert result == "ok"
    fallback.assert_awaited_once()
    assert fallback.await_args.kwargs["model"] == "custom/fallback"
# END_BLOCK: TEST_FLASH_STRICT_TRANSPORT
