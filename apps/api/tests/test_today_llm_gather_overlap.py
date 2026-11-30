# ############################################################################
# AI_HEADER: MODULE_TESTS_TEST_TODAY_LLM_GATHER_OVERLAP
# ROLE: Proves LLM fallback budget and cancellation propagation behavior.
# DEPENDENCIES: pytest, pytest-asyncio, unittest.mock
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-TODAY-LLM-GATHER-OVERLAP
# purpose: Preserve the LLM provider fallback/cancellation boundary unit test.
# owns:
#   - apps/api/tests/test_today_llm_gather_overlap.py
# inputs: LLMService unit doubles
# outputs: pytest assertions
# dependencies: application services and unittest.mock
# side_effects: none (all externals mocked)
# emitted_logs: n/a (tests)
# invariants:
#   - CancelledError propagates unmasked.
#   - DeepSeek fallback is skipped when remaining deadline budget < 15s.
# failure_policy: hard assertion failures; no skipped proofs.
# END_MODULE_CONTRACT: M-TEST-TODAY-LLM-GATHER-OVERLAP

from __future__ import annotations

import asyncio

import pytest
from unittest.mock import patch


@pytest.mark.asyncio
async def test_llm_service_fallback_budget_and_cancellation():
    """Verify LLMService fallback budget check (remaining < 15s) and CancelledError propagation (doc 29 §6.3, §6.4)."""
    from app.services.llm_service import LLMService

    service = LLMService()

    # 1. Fallback budget test: remaining < 15s skips DeepSeek fallback
    with patch.object(service, "_openrouter_generate", side_effect=RuntimeError("OpenRouter down")), \
         patch.object(service, "_deepseek_generate", side_effect=RuntimeError("DeepSeek down")) as mock_deepseek:
        import time
        now = time.monotonic()
        # deadline_at is in 10 seconds (remaining = 10s < 15s)
        res = await service._generate_text("test prompt", max_tokens=100, deadline_at=now + 10.0)
        assert res is None
        mock_deepseek.assert_not_called()

    # 2. CancelledError test: CancelledError in provider is re-raised, not swallowed
    with patch.object(service, "_openrouter_generate", side_effect=asyncio.CancelledError()):
        with pytest.raises(asyncio.CancelledError):
            await service._generate_text("test prompt", max_tokens=100)
