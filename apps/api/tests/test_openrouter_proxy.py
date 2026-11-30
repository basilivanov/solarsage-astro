# ############################################################################
# AI_HEADER: MODULE_TESTS_OPENROUTER_PROXY
# ROLE: Unit tests for scoped OPENROUTER_PROXY_URL support across OpenRouter HTTP clients.
# DEPENDENCIES: pytest, unittest.mock, httpx, app.core.config, app.services.llm_service, app.services.llm.client
# GRACE_ANCHORS: [TEST_PROXY_SETTINGS, TEST_LLM_SERVICE_PROXY, TEST_LLM_CLIENT_PROXY, TEST_NON_OPENROUTER_ISOLATION]
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-OPENROUTER-PROXY
# purpose: Verify OPENROUTER_PROXY_URL defaults, scoped httpx.AsyncClient proxy/trust_env wiring,
#   and isolation from ALL_PROXY / non-OpenRouter clients.
# owns:
#   - apps/api/tests/test_openrouter_proxy.py
# inputs: Settings overrides, mocked httpx.AsyncClient
# outputs: pytest assertions
# dependencies:
#   - M-CONFIG (Settings)
#   - M-LLM-SERVICE (LLMService)
#   - M-LLM-CLIENT (LLMClient)
#   - M-SOLARSAGE-CLIENT (SolarSageClient)
# side_effects: none (no real network calls)
# emitted_logs: none
# invariants:
#   - empty openrouter_proxy_url passes zero proxy kwargs to httpx.AsyncClient
#   - non-empty openrouter_proxy_url passes proxy=<trimmed_url> and trust_env=False
#   - non-OpenRouter clients (e.g. SolarSageClient) never inherit openrouter_proxy_url
# failure_policy: test failure blocks merge
# non_goals: live network calls to OpenRouter or privoxy
# END_MODULE_CONTRACT: M-TEST-OPENROUTER-PROXY

# START_MODULE_MAP: M-TEST-OPENROUTER-PROXY
# public_entrypoints:
#   - test_openrouter_proxy_url_default_and_env
#   - test_llm_service_no_proxy_passes_zero_extra_kwargs
#   - test_llm_service_with_proxy_passes_proxy_and_trust_env_false
#   - test_llm_client_no_proxy_passes_zero_extra_kwargs
#   - test_llm_client_with_proxy_passes_proxy_and_trust_env_false
#   - test_httpx_async_client_with_explicit_proxy_ignores_socks_all_proxy
#   - test_solarsage_client_does_not_use_openrouter_proxy
# semantic_blocks:
#   - TEST_PROXY_SETTINGS: Settings default and OPENROUTER_PROXY_URL parsing
#   - TEST_LLM_SERVICE_PROXY: LLMService._openrouter_generate proxy wiring
#   - TEST_LLM_CLIENT_PROXY: LLMClient._openrouter_generate proxy wiring
#   - TEST_NON_OPENROUTER_ISOLATION: ALL_PROXY isolation and sidecar client isolation
# owned_tests: (self)
# END_MODULE_MAP: M-TEST-OPENROUTER-PROXY

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.clients.solarsage_client import SolarSageClient
from app.core.config import Settings
from app.services.llm.client import LLMClient
from app.services.llm_service import LLMService


def _make_mock_httpx_client(content: str = "ok") -> MagicMock:
    mock_response = MagicMock()
    mock_response.json = MagicMock(
        return_value={"choices": [{"message": {"content": content}}]}
    )
    mock_response.raise_for_status = MagicMock()

    mock_client = MagicMock()
    mock_client.post = AsyncMock(return_value=mock_response)
    return mock_client


# START_BLOCK: TEST_PROXY_SETTINGS
def test_openrouter_proxy_url_default_and_env() -> None:
    defaults = Settings(_env_file=None)
    assert defaults.openrouter_proxy_url == ""

    configured = Settings(_env_file=None, OPENROUTER_PROXY_URL="http://127.0.0.1:8118")
    assert configured.openrouter_proxy_url == "http://127.0.0.1:8118"
# END_BLOCK: TEST_PROXY_SETTINGS


# START_BLOCK: TEST_LLM_SERVICE_PROXY
@pytest.mark.asyncio
@pytest.mark.parametrize("proxy_value", ["", "   "])
async def test_llm_service_no_proxy_passes_zero_extra_kwargs(
    monkeypatch: pytest.MonkeyPatch,
    proxy_value: str,
) -> None:
    monkeypatch.setattr("app.services.llm_service.settings.openrouter_proxy_url", proxy_value)
    monkeypatch.setattr("app.services.llm_service.settings.openrouter_api_key", "test-key")
    mock_client = _make_mock_httpx_client("ok")

    with patch("app.services.llm_service.httpx.AsyncClient") as mock_class:
        mock_class.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_class.return_value.__aexit__ = AsyncMock(return_value=None)

        result = await LLMService()._openrouter_generate("prompt", 64)

    assert result == "ok"
    mock_class.assert_called_once_with()


@pytest.mark.asyncio
async def test_llm_service_with_proxy_passes_proxy_and_trust_env_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.services.llm_service.settings.openrouter_proxy_url",
        "  http://127.0.0.1:8118  ",
    )
    monkeypatch.setattr("app.services.llm_service.settings.openrouter_api_key", "test-key")
    mock_client = _make_mock_httpx_client("proxied")

    with patch("app.services.llm_service.httpx.AsyncClient") as mock_class:
        mock_class.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_class.return_value.__aexit__ = AsyncMock(return_value=None)

        result = await LLMService()._openrouter_generate("prompt", 64)

    assert result == "proxied"
    mock_class.assert_called_once_with(
        proxy="http://127.0.0.1:8118",
        trust_env=False,
    )
# END_BLOCK: TEST_LLM_SERVICE_PROXY


# START_BLOCK: TEST_LLM_CLIENT_PROXY
@pytest.mark.asyncio
@pytest.mark.parametrize("proxy_value", ["", "   "])
async def test_llm_client_no_proxy_passes_zero_extra_kwargs(
    monkeypatch: pytest.MonkeyPatch,
    proxy_value: str,
) -> None:
    monkeypatch.setattr("app.services.llm.client.settings.openrouter_proxy_url", proxy_value)
    monkeypatch.setattr("app.services.llm.client.settings.openrouter_api_key", "test-key")
    mock_client = _make_mock_httpx_client("ok")

    with patch("app.services.llm.client.httpx.AsyncClient") as mock_class:
        mock_class.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_class.return_value.__aexit__ = AsyncMock(return_value=None)

        result = await LLMClient()._openrouter_generate("prompt", 64)

    assert result == "ok"
    mock_class.assert_called_once_with()


@pytest.mark.asyncio
async def test_llm_client_with_proxy_passes_proxy_and_trust_env_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.services.llm.client.settings.openrouter_proxy_url",
        "http://127.0.0.1:8118",
    )
    monkeypatch.setattr("app.services.llm.client.settings.openrouter_api_key", "test-key")
    mock_client = _make_mock_httpx_client("proxied-client")

    with patch("app.services.llm.client.httpx.AsyncClient") as mock_class:
        mock_class.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_class.return_value.__aexit__ = AsyncMock(return_value=None)

        result = await LLMClient()._openrouter_generate("prompt", 64)

    assert result == "proxied-client"
    mock_class.assert_called_once_with(
        proxy="http://127.0.0.1:8118",
        trust_env=False,
    )
# END_BLOCK: TEST_LLM_CLIENT_PROXY


# START_BLOCK: TEST_NON_OPENROUTER_ISOLATION
@pytest.mark.asyncio
async def test_httpx_async_client_with_explicit_proxy_ignores_socks_all_proxy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ALL_PROXY", "socks5h://127.0.0.1:1080")
    monkeypatch.setattr(
        "app.services.llm_service.settings.openrouter_proxy_url",
        "http://127.0.0.1:8118",
    )
    monkeypatch.setattr("app.services.llm_service.settings.openrouter_api_key", "test-key")

    mock_client = _make_mock_httpx_client("ok-via-proxy")
    real_async_client = httpx.AsyncClient
    created_kwargs: list[dict[str, object]] = []

    class _CheckingAsyncClient:
        def __init__(self, **kwargs: object) -> None:
            created_kwargs.append(dict(kwargs))
            self._real = real_async_client(**kwargs)

        async def __aenter__(self) -> MagicMock:
            await self._real.__aenter__()
            return mock_client

        async def __aexit__(self, *args: object) -> None:
            await self._real.__aexit__(*args)

    with patch("app.services.llm_service.httpx.AsyncClient", side_effect=_CheckingAsyncClient):
        result = await LLMService()._openrouter_generate("prompt", 64)

    assert result == "ok-via-proxy"
    assert created_kwargs == [{"proxy": "http://127.0.0.1:8118", "trust_env": False}]


@pytest.mark.asyncio
async def test_solarsage_client_does_not_use_openrouter_proxy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.core.config.settings.openrouter_proxy_url",
        "http://127.0.0.1:8118",
    )
    with patch("app.clients.solarsage_client.httpx.AsyncClient") as mock_class:
        SolarSageClient()

    mock_class.assert_called_once_with(base_url="http://127.0.0.1:18091", timeout=30.0)
# END_BLOCK: TEST_NON_OPENROUTER_ISOLATION
