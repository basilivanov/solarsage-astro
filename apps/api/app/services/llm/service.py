# ############################################################################
# AI_HEADER: MODULE_LLM_SERVICE
# ROLE: LLM integration facade — transport and horary answer generation
# DEPENDENCIES: app.services.llm.client, app.services.llm.prompts,
#               app.services.llm.horary
# GRACE_ANCHORS: [HORARY_GENERATION]
# ############################################################################

# START_MODULE_CONTRACT: M-LLM-SERVICE
# purpose: Generate horary astrological text via LLM and expose bounded text
#          generation facade. Composes LLMClient + prompt/horary helpers.
# owns:
#   - apps/api/app/services/llm/service.py
# inputs:
#   - horary question + HoraryAnalysis or raw text prompt
# outputs:
#   - str | None (_generate_text)
#   - dict (horary answer blocks)
# dependencies:
#   - M-LLM-CLIENT (HTTP provider calls)
#   - M-LLM-PROMPTS (boundary rules)
#   - M-LLM-HORARY (horary validation)
# side_effects:
#   - HTTP requests via LLMClient
# invariants:
#   - falls back through providers: OpenRouter → DeepSeek → None
#   - horary generation has 2 retry attempts
# failure_policy:
#   - returns None if all providers fail on _generate_text
#   - raises HoraryGenerationError if horary fails after 2 attempts
# non_goals:
#   - no streaming (MVP uses synchronous generation)
# END_MODULE_CONTRACT: M-LLM-SERVICE

# START_MODULE_MAP: M-LLM-SERVICE
# public_entrypoints:
#   - LLMService
#   - LLMService.generate_horary_answer
# semantic_blocks:
#   - HORARY_GENERATION: generate horary answer
# END_MODULE_MAP: M-LLM-SERVICE

from __future__ import annotations

import json as json_lib

from app.core.logging import log_event, log_block
from app.services.llm.client import LLMClient, HoraryGenerationError
from app.services.llm.prompts import ASTRO_BOUNDARY_RULES
from app.services.llm.horary import _format_evidence, _format_timing, _validate_horary_blocks
from app.services.llm.russian import _PLANET_RU


class LLMService:

    def __init__(self):
        self.client = LLMClient()

    async def _generate_text(self, prompt: str, max_tokens: int) -> str | None:
        """Generate text with fallback: OpenRouter → DeepSeek → None."""
        return await self.client._generate_text(prompt, max_tokens)

    # ── Horary generation ──────────────────────────────────────────

    async def generate_horary_answer(
        self,
        question_text: str,
        category: str | None,
        analysis,
    ) -> dict:
        # START_FUNCTION_CONTRACT: LLMService.generate_horary_answer
        # purpose: Build a horary LLM prompt from a structured analysis and
        #          parse the response. Returns the validated blocks dict.
        # inputs:
        #   - question_text (str)
        #   - category (str | None)
        #   - analysis (HoraryAnalysis with verdict, confidence, testimonies,
        #     timing, warnings)
        # returns:
        #   - dict with key "blocks" -> list of block dicts
        # side_effects:
        #   - calls external LLM provider (OpenRouter / DeepSeek / Anthropic)
        # emitted_logs:
        #   - warnings on each failed parse attempt
        # error_behavior:
        #   - raises HoraryGenerationError on 2 failed attempts (no fallback)
        # END_FUNCTION_CONTRACT: LLMService.generate_horary_answer
        from app.schemas.horary_analysis import (
            HoraryAnalysis,
        )

        if not isinstance(analysis, HoraryAnalysis):
            raise TypeError("analysis must be a HoraryAnalysis instance")

        verdict = analysis.verdict
        verdict_ru = {"yes": "да", "no": "нет", "maybe": "возможно"}.get(verdict, "возможно")

        evidences_for = [
            _format_evidence(e) for e in analysis.testimonies_for
        ]
        evidences_against = [
            _format_evidence(e) for e in analysis.testimonies_against
        ]
        neutrals = [_format_evidence(e) for e in analysis.neutral_factors]
        warnings = list(analysis.calculation_warnings)

        system_prompt = (
            f"{ASTRO_BOUNDARY_RULES}\n\n"
            "Ты — астролог, отвечающий на хорарный вопрос. Стиль: разговорный, "
            "на «ты», без англицизмов. Планеты и дома называй по-русски.\n\n"
            "КРИТИЧЕСКИ ВАЖНО:\n"
            "- Используй ТОЛЬКО астрологические факты из раздела «СВИДЕТЕЛЬСТВА».\n"
            "- НЕ выдумывай аспекты, дома, орбы, фазы или причины.\n"
            "- Если в свидетельствах чего-то нет — не упоминай это.\n"
            "- Срок реализации (timing) бери ТОЛЬКО из раздела «СРОК ПО КАРТЕ».\n"
            "- Не выдумывай временной диапазон. Если статус timing "
            "«not_enough_evidence», timeRange НЕ указывай.\n"
            "- Все имена планет — на русском, в творительном падеже после «с».\n"
            "- Верни ТОЛЬКО валидный JSON без markdown-обёрток.\n\n"
            "Обязательная структура blocks (порядок важен):\n"
            "1. verdict_card — verdict, confidence 0..1, label (короткая подпись),\n"
            "   confidenceLabel (low|medium|high), confidenceExplanation (1-2 предложения).\n"
            "2. lead — одно предложение, главный вывод.\n"
            "3. paragraph — что представляет пользователя и что — тему вопроса.\n"
            "4. testimonies — prosLabel='Свидетельства «за»',\n"
            "   consLabel='Свидетельства «против»', neutralLabel='Нейтральные факторы'.\n"
            "   В pros/cons/neutral клади [{title, explanation, weight, planets, aspectType, orb}].\n"
            "   Не повторяй pros в cons.\n"
            "5. paragraph — что может изменить исход.\n"
            "6. timing — status: 'known'|'unclear'|'not_enough_evidence'.\n"
            "   timeRange: только если status='known'. text — всегда.\n"
            "7. callout (tone='insight', title='Совет') — практический совет.\n"
            "8. paragraph — итоговое резюме."
        )

        timing_block = _format_timing(analysis.timing)

        user_prompt = (
            f"Вопрос: {question_text}\n"
            f"Категория: {category or 'не указана'}\n"
            f"Вердикт движка: {verdict_ru} ({verdict})\n"
            f"Уровень уверенности движка: {analysis.confidence_label} "
            f"({analysis.confidence_score}/100)\n"
            f"Пояснение движка: {analysis.confidence_explanation}\n"
            f"Задействованные планеты: "
            f"{', '.join(_PLANET_RU.get(p, p) for p in analysis.involved_planets)}\n\n"
            "СВИДЕТЕЛЬСТВА «ЗА»:\n"
            f"{evidences_for or '— нет'}\n\n"
            "СВИДЕТЕЛЬСТВА «ПРОТИВ»:\n"
            f"{evidences_against or '— нет'}\n\n"
            "НЕЙТРАЛЬНЫЕ ФАКТОРЫ:\n"
            f"{neutrals or '— нет'}\n\n"
            f"СРОК ПО КАРТЕ:\n{timing_block}\n\n"
            f"ПРЕДУПРЕЖДЕНИЯ ДВИЖКА:\n"
            f"{chr(10).join(warnings) if warnings else '— нет'}\n\n"
            "Верни ТОЛЬКО валидный JSON со схемой:\n"
            "{\n"
            "  \"blocks\": [\n"
            "    {\"type\": \"verdict_card\", \"verdict\": \"yes|no|maybe\",\n"
            "     \"confidence\": 0.0-1.0, \"label\": \"...\",\n"
            "     \"confidenceLabel\": \"low|medium|high\",\n"
            "     \"confidenceExplanation\": \"...\"},\n"
            "    {\"type\": \"lead\", \"text\": \"...\"},\n"
            "    {\"type\": \"paragraph\", \"text\": \"...\"},\n"
            "    {\"type\": \"testimonies\",\n"
            "     \"prosLabel\": \"...\", \"consLabel\": \"...\", \"neutralLabel\": \"...\",\n"
            "     \"pros\": [{\"title\": \"...\", \"explanation\": \"...\",\n"
            "                \"weight\": 0.0, \"planets\": [\"...\"], \"aspectType\": \"...\", \"orb\": 0.0}],\n"
            "     \"cons\": [{\"title\": \"...\", \"explanation\": \"...\",\n"
            "                \"weight\": 0.0, \"planets\": [\"...\"], \"aspectType\": \"...\", \"orb\": 0.0}],\n"
            "     \"neutral\": [{\"title\": \"...\", \"explanation\": \"...\",\n"
            "                   \"weight\": 0.0, \"planets\": [], \"aspectType\": null, \"orb\": null}]},\n"
            "    {\"type\": \"paragraph\", \"text\": \"...\"},\n"
            "    {\"type\": \"timing\", \"status\": \"known|unclear|not_enough_evidence\",\n"
            "     \"timeRange\": \"...\" | null, \"text\": \"...\"},\n"
            "    {\"type\": \"callout\", \"tone\": \"insight\", \"title\": \"Совет\", \"text\": \"...\"},\n"
            "    {\"type\": \"paragraph\", \"text\": \"...\"}\n"
            "  ]\n"
            "}"
        )

        prompt = f"{system_prompt}\n\n{user_prompt}"

        last_error: Exception | None = None
        for attempt in range(2):
            try:
                text = await self._generate_text(prompt, max_tokens=1800)
                if not text:
                    last_error = HoraryGenerationError("LLM returned empty response")
                    continue
                for marker in ['```json', '```']:
                    if marker in text:
                        text = text.split(marker, 1)[1].rsplit('```', 1)[0].strip()
                        break
                data = json_lib.loads(text)
                if not isinstance(data, dict) or "blocks" not in data:
                    raise HoraryGenerationError("LLM response missing 'blocks'")
                if not isinstance(data["blocks"], list):
                    raise HoraryGenerationError("LLM response 'blocks' is not a list")
                if not _validate_horary_blocks(data["blocks"]):
                    raise HoraryGenerationError("LLM response failed block schema validation")
                return data
            except (json_lib.JSONDecodeError, HoraryGenerationError) as e:
                last_error = e
                with log_block(slice="W-5.1", module="M-LLM-SERVICE", block="HORARY_GENERATION"):
                    log_event(
                        "llm.response_rejected",
                        level="warn",
                        msg=f"[Horary LLM] Attempt {attempt+1} failed: {type(e).__name__}",
                        payload={"reason": "schema_invalid"},
                    )
                continue
            except Exception as e:
                last_error = e
                with log_block(slice="W-5.1", module="M-LLM-SERVICE", block="HORARY_GENERATION"):
                    log_event(
                        "llm.response_rejected",
                        level="warn",
                        msg=f"[Horary LLM] Attempt {attempt+1} error: {type(e).__name__}",
                        payload={"reason": "timeout"},
                    )
                continue

        raise HoraryGenerationError(
            f"horary answer generation failed after 2 attempts: {last_error}"
        )
