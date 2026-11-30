# ############################################################################
# AI_HEADER: MODULE_LLM_SERVICE
# ROLE: LLM integration — transport and strict structured horary generation
# DEPENDENCIES: anthropic, httpx, app.core.config
# GRACE_ANCHORS: [LLM_CLIENT, HORARY_NARRATIVE_CONTRACT]
# ############################################################################

# START_MODULE_CONTRACT: M-LLM-SERVICE
# purpose: Provide OpenRouter/Anthropic LLM transport and generate structured horary answers.
# owns:
#   - apps/api/app/services/llm_service.py
# inputs:
#   - prompt text, generation options, or horary question + HoraryAnalysis
# outputs:
#   - str | None (_generate_text / provider helpers)
#   - dict (horary answer blocks)
# dependencies:
#   - M-CONFIG (settings)
#   - anthropic, httpx
# side_effects:
#   - HTTP requests to OpenRouter / Anthropic (optionally routed through
#     settings.openrouter_proxy_url with trust_env=False when configured)
# invariants:
#   - falls back through models: primary OpenRouter → configured fallback → None
#   - OPENROUTER_PROXY_URL affects OpenRouter httpx.AsyncClient calls only
#   - never logs openrouter_api_key or proxy credentials
#   - horary generation has 2 retry attempts
#   - horary: the LLM writes ONLY five narrative strings through
#     provider-enforced Structured Outputs (OpenRouter response_format
#     json_schema strict + provider.require_parameters=true);
#     the backend assembles the public 8 blocks with engine-owned
#     verdict/confidence/testimonies/timing verbatim from the HoraryAnalysis
#     (no LLM-substituted engine fields; unclear timing never exposes the
#     internal hint)
#   - assembled horary blocks are re-validated against the shared public
#     HoraryBlock contract (validate_horary_llm_blocks); malformed output is
#     rejected, never persisted as an unreadable "answered" report
# failure_policy:
#   - returns None if all providers fail on generic transport calls
#   - raises HoraryGenerationError if horary fails after 2 attempts
# non_goals:
#   - no streaming (MVP uses synchronous generation)
# END_MODULE_CONTRACT: M-LLM-SERVICE

# START_MODULE_MAP: M-LLM-SERVICE
# public_entrypoints:
#   - HoraryGenerationError
#   - LLMService
#   - LLMService.generate_horary_answer
# semantic_blocks:
#   - HORARY_NARRATIVE_CONTRACT: strict schema and floor constants for horary
#   - LLM_CLIENT: HTTP client for LLM providers
# owned_tests:
#   - apps/api/tests/test_llm_service.py
#   - apps/api/tests/test_openrouter_proxy.py
#   - apps/api/tests/test_horary_narrative_boundary.py
# END_MODULE_MAP: M-LLM-SERVICE

from __future__ import annotations

import asyncio
import json as json_lib
from typing import Any

import anthropic
import httpx

from app.core.config import settings
from app.core.logging import log_event, log_block
from app.schemas.horary import validate_horary_llm_blocks
from pydantic import ValidationError

# ── Astrological boundary rules ─────────────────────────────────────
# LLM must NOT compute astrology — only interpret pre-computed backend data.

_ASTRO_BOUNDARY_RULES = """
КРИТИЧЕСКИЕ ПРАВИЛА:
- ТЫ НЕ ВЫЧИСЛЯЕШЬ астрологические данные. Ты ТОЛЬКО интерпретируешь готовые расчёты, которые тебе переданы.
- НЕ рассчитывай положения планет, дома, аспекты, орбы, даты и время.
- НЕ придумывай астрологические факты — используй ТОЛЬКО переданные данные.
- Если факта нет во входных данных — не добавляй его.
- Твоя роль — интерпретировать, а не вычислять.
"""

# ── Russian name mappings (no anglicisms) ─────────────────────────────

_PLANET_RU: dict[str, str] = {
    "Sun": "Солнце", "Moon": "Луна",
    "Mercury": "Меркурий", "Venus": "Венера", "Mars": "Марс",
    "Jupiter": "Юпитер", "Saturn": "Сатурн",
    "Uranus": "Уран", "Neptune": "Нептун", "Pluto": "Плутон",
}


# ── LLM Client ──────────────────────────────────────────────────────


class HoraryGenerationError(RuntimeError):
    """Raised when structured horary answer generation fails.

    Per docs/FAILURE_HANDLING_CANON.md and W-HORARY-ANSWER-QUALITY-V1,
    the service must mark the question failed and refund the credit
    instead of returning a generic fallback answer.
    """


# START_BLOCK: HORARY_NARRATIVE_CONTRACT
# The LLM writes ONLY the five narrative strings; every engine-owned
# field (verdict/confidence/testimonies/timing) is assembled by the
# backend verbatim from the HoraryAnalysis. Provider-enforced Structured
# Outputs (OpenRouter response_format json_schema, strict=true,
# provider.require_parameters=true) pin the wire shape AND the per-field
# minimum length (regex pattern derived from _HORARY_NARRATIVE_MIN_LENGTH
# — the single source of numbers); the local validator re-checks the
# same floors fail-closed regardless of provider.
_HORARY_NARRATIVE_FIELDS = (
    "lead",
    "significator_paragraph",
    "change_paragraph",
    "advice_callout",
    "final_summary",
)
_HORARY_NARRATIVE_MIN_LENGTH = {
    "lead": 60,
    "significator_paragraph": 60,
    "change_paragraph": 60,
    "advice_callout": 80,
    "final_summary": 60,
}
_HORARY_NARRATIVE_DESCRIPTIONS = {
    "lead": "Одно предложение — главный вывод по вопросу.",
    "significator_paragraph": "Что представляет пользователя и что — тему вопроса.",
    "change_paragraph": "Что может изменить исход.",
    "advice_callout": "Практический совет.",
    "final_summary": "Итоговое резюме.",
}


def _horary_narrative_pattern(field: str) -> str:
    """Newline-safe length pattern derived from the single floor map."""
    return rf"^[\s\S]{{{_HORARY_NARRATIVE_MIN_LENGTH[field]},}}$"


def _build_horary_narrative_json_schema() -> dict:
    """Build the strict schema from the floor map so the provider-enforced
    per-field minimums can never drift from the local validator."""
    return {
        "name": "horary_narrative",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                field: {
                    "type": "string",
                    "pattern": _horary_narrative_pattern(field),
                    "description": (
                        f"{_HORARY_NARRATIVE_DESCRIPTIONS[field]} "
                        f"Минимум {_HORARY_NARRATIVE_MIN_LENGTH[field]} символов."
                    ),
                }
                for field in _HORARY_NARRATIVE_FIELDS
            },
            "required": list(_HORARY_NARRATIVE_FIELDS),
            "additionalProperties": False,
        },
    }


_HORARY_NARRATIVE_JSON_SCHEMA = _build_horary_narrative_json_schema()


def _horary_narrative_requirements_prompt() -> str:
    """Russian length requirements line, derived from the same floor map."""
    parts = ", ".join(
        f"{field} — не короче {_HORARY_NARRATIVE_MIN_LENGTH[field]} символов"
        for field in _HORARY_NARRATIVE_FIELDS
    )
    return f"Требования к длине (строго): {parts}."


# END_BLOCK: HORARY_NARRATIVE_CONTRACT


def _openrouter_client_kwargs() -> dict[str, Any]:
    # START_FUNCTION_CONTRACT: F-M-LLM-SERVICE._openrouter_client_kwargs
    # purpose: Build optional httpx.AsyncClient proxy kwargs strictly for OpenRouter egress.
    # inputs: none (reads settings.openrouter_proxy_url)
    # returns: {"proxy": proxy_url, "trust_env": False} when configured, else {}
    # side_effects: none
    # emitted_logs: none (never logs proxy credentials)
    # error_behavior: treats non-string / blank settings values as unconfigured
    # END_FUNCTION_CONTRACT: F-M-LLM-SERVICE._openrouter_client_kwargs
    raw_proxy = getattr(settings, "openrouter_proxy_url", "")
    proxy_url = raw_proxy.strip() if isinstance(raw_proxy, str) else ""
    if proxy_url:
        return {"proxy": proxy_url, "trust_env": False}
    return {}


class LLMService:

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
        json_schema: dict | None = None,
        json_object: bool = False,
        deadline_at: float | None = None,
        system: str | None = None,
        model: str | None = None,
        models: list[str] | None = None,
    ) -> str:
        resolved_model = model or settings.llm_model
        body: dict = {
            "model": resolved_model,
            "messages": (
                ([{"role": "system", "content": system}] if system else [])
                + [{"role": "user", "content": prompt}]
            ),
            "max_tokens": max_tokens,
        }
        if resolved_model.startswith("google/gemini-2.5"):
            body["reasoning"] = {"effort": "none"}
        if models is not None:
            body["models"] = list(models)
        if json_schema is not None:
            # Provider-enforced Structured Outputs (Horary narrative,
            # natal report sections and Today concrete advice only;
            # ordinary calls keep the byte-identical body).
            wire_schema = json_schema
            if not {"name", "schema"}.issubset(json_schema):
                wire_schema = {
                    "name": "today_narrative",
                    "strict": True,
                    "schema": json_schema,
                }
            body["response_format"] = {"type": "json_schema", "json_schema": wire_schema}
            body["provider"] = {"require_parameters": True}
        elif json_object:
            # Plain JSON mode for dynamic-key responses (focus narrative):
            # provider Structured Outputs cannot express maps with arbitrary keys.
            body["response_format"] = {"type": "json_object"}

        timeout = 60.0
        if deadline_at is not None:
            import time
            remaining = deadline_at - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Deadline exceeded before request start")
            timeout = min(60.0, remaining)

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
                timeout=timeout,
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            # Structured-output refusal/empty shapes must not crash on
            # .strip() of a non-string; ordinary string content keeps the
            # byte-identical .strip() behavior.
            return content.strip() if isinstance(content, str) else ""

    async def _deepseek_generate(
        self,
        prompt: str,
        max_tokens: int,
        deadline_at: float | None = None,
        *,
        json_schema: dict | None = None,
        json_object: bool = False,
        system: str | None = None,
    ) -> str:
        # Keep the legacy method name for callers/tests, but route the old
        # fallback through the supported OpenRouter model instead of the EOL
        # deprecated direct-provider endpoint.
        return await self._openrouter_generate(
            prompt,
            max_tokens,
            json_schema=json_schema,
            json_object=json_object,
            deadline_at=deadline_at,
            system=system,
            model=settings.llm_fallback_model,
        )

    async def _anthropic_generate(self, prompt: str, max_tokens: int) -> str:
        resp = self.anthropic_client.messages.create(
            model=settings.llm_model,
            max_tokens=max_tokens,
            messages=[{"role": "user", "content": prompt}],
        )
        return resp.content[0].text.strip()

    async def _generate_text(
        self,
        prompt: str,
        max_tokens: int,
        *,
        json_schema: dict | None = None,
        json_object: bool = False,
        deadline_at: float | None = None,
        system: str | None = None,
        model: str | None = None,
        models: list[str] | None = None,
    ) -> str | None:
        """Generate text with fallback: OpenRouter → configured fallback → None.

        json_schema is enforced provider-side via OpenRouter Structured
        Outputs; local validation remains the fail-closed boundary.
        """
        # 1. Primary: OpenRouter
        try:
            return await self._openrouter_generate(
                prompt,
                max_tokens,
                json_schema=json_schema,
                json_object=json_object,
                deadline_at=deadline_at,
                system=system,
                model=model,
                models=models,
            )
        except Exception as e:
            if isinstance(e, asyncio.CancelledError):
                raise
            with log_block(slice="W-5.1", module="M-LLM-SERVICE", block="LLM_CLIENT"):
                log_event(
                    "llm.response_rejected",
                    level="warn",
                    msg=f"[LLM] OpenRouter failed: {type(e).__name__}",
                    payload={"reason": "provider_error", "kind": type(e).__name__},
                )

        # 2. Configured OpenRouter fallback - check remaining budget (>= 15s)
        if deadline_at is not None:
            import time
            remaining = deadline_at - time.monotonic()
            if remaining < 15.0:
                with log_block(slice="W-5.1", module="M-LLM-SERVICE", block="LLM_CLIENT"):
                    log_event(
                        "llm.response_rejected",
                        level="warn",
                        msg=f"[LLM] Skipping configured fallback: remaining budget {remaining:.1f}s < 15.0s threshold",
                        payload={"reason": "insufficient_remaining_budget"},
                    )
                return None

        try:
            return await self._deepseek_generate(
                prompt,
                max_tokens,
                deadline_at=deadline_at,
                json_schema=json_schema,
                json_object=json_object,
                system=system,
            )
        except Exception as e:
            if isinstance(e, asyncio.CancelledError):
                raise
            with log_block(slice="W-5.1", module="M-LLM-SERVICE", block="LLM_CLIENT"):
                log_event(
                    "llm.response_rejected",
                    level="warn",
                    msg=f"[LLM] OpenRouter fallback failed: {type(e).__name__}",
                    payload={"reason": "provider_error", "kind": type(e).__name__},
                )

        return None

    # ── Horary generation ──────────────────────────────────────────


    async def generate_horary_answer(
        self,
        question_text: str,
        category: str | None,
        analysis,
    ) -> dict:
        # START_FUNCTION_CONTRACT: LLMService.generate_horary_answer
        # purpose: Produce the public 8-block horary answer. The LLM writes
        #          ONLY five narrative strings (lead / significator paragraph /
        #          change paragraph / advice callout / final summary) through
        #          provider-enforced Structured Outputs (OpenRouter
        #          response_format json_schema strict + require_parameters);
        #          the backend assembles the 8 blocks in fixed order with ALL
        #          engine-owned fields (verdict, confidence, testimonies,
        #          timing) taken verbatim from the HoraryAnalysis — no
        #          LLM-substituted verdict/evidence/timing ever.
        # inputs:
        #   - question_text (str)
        #   - category (str | None)
        #   - analysis (HoraryAnalysis with verdict, confidence, testimonies,
        #     timing, warnings)
        # returns:
        #   - dict with key "blocks" -> list of 8 block dicts (fixed order)
        # side_effects:
        #   - calls external LLM provider (OpenRouter / configured fallback)
        # emitted_logs:
        #   - llm.response_rejected per rejected attempt with a sanitized
        #     reject code (empty/parse/type/missing/quality/provider); payload
        #     carries only reason=schema_invalid (never raw model/user text)
        # error_behavior:
        #   - raises HoraryGenerationError on 2 failed attempts (no fallback
        #     answer; the service keeps the honest failed/refund path)
        # END_FUNCTION_CONTRACT: LLMService.generate_horary_answer
        from app.schemas.horary_analysis import HoraryAnalysis

        if not isinstance(analysis, HoraryAnalysis):
            raise TypeError("analysis must be a HoraryAnalysis instance")

        verdict = analysis.verdict
        verdict_ru = {"yes": "да", "no": "нет", "maybe": "возможно"}.get(verdict, "возможно")

        evidences_for = [
            self._format_evidence(e) for e in analysis.testimonies_for
        ]
        evidences_against = [
            self._format_evidence(e) for e in analysis.testimonies_against
        ]
        neutrals = [self._format_evidence(e) for e in analysis.neutral_factors]
        warnings = list(analysis.calculation_warnings)

        system_prompt = (
            f"{_ASTRO_BOUNDARY_RULES}\n\n"
            "Ты — астролог, отвечающий на хорарный вопрос. Стиль: разговорный, "
            "на «ты», без англицизмов. Планеты и дома называй по-русски.\n\n"
            "КРИТИЧЕСКИ ВАЖНО:\n"
            "- Используй ТОЛЬКО астрологические факты из раздела «СВИДЕТЕЛЬСТВА».\n"
            "- НЕ выдумывай аспекты, дома, орбы, фазы или причины.\n"
            "- Если в свидетельствах чего-то нет — не упоминай это.\n"
            "- Вердикт, уверенность, свидетельства и срок УЖЕ вычислены движком.\n"
            "- Твоя задача — ТОЛЬКО живой русский narrative для пяти полей JSON.\n"
            "- Все имена планет — на русском, в творительном падеже после «с».\n"
            "- Верни ТОЛЬКО валидный JSON без markdown-обёрток.\n"
        )

        timing_block = self._format_timing(analysis.timing)

        user_prompt = (
            f"Вопрос: {question_text}\n"
            f"Категория: {category or 'не указана'}\n"
            f"Вердикт движка: {verdict_ru} ({verdict})\n"
            f"Уровень уверенности движка (low|medium|high): {analysis.confidence_label} "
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
            "Верни ТОЛЬКО валидный JSON РОВНО с пятью строковыми полями:\n"
            "{\n"
            '  "lead": "одно предложение — главный вывод по вопросу",\n'
            '  "significator_paragraph": "что представляет пользователя и что — тему вопроса",\n'
            '  "change_paragraph": "что может изменить исход",\n'
            '  "advice_callout": "практический совет",\n'
            '  "final_summary": "итоговое резюме"\n'
            "}\n\n"
            f"{_horary_narrative_requirements_prompt()}\n"
            "Не переопределяй и не пересчитывай вердикт, уверенность и срок "
            "движка: narrative только поясняет их, без других чисел, процентов "
            "и иных выводов."
        )

        prompt = f"{system_prompt}\n\n{user_prompt}"

        last_reject_code = "unknown"
        for attempt in range(2):
            try:
                text = await self._generate_text(
                    prompt,
                    max_tokens=1800,
                    json_schema=_HORARY_NARRATIVE_JSON_SCHEMA,
                )
            except Exception as e:
                last_reject_code = "provider"
                self._log_horary_reject(attempt, "provider", type(e).__name__)
                continue
            if not text:
                last_reject_code = "empty"
                self._log_horary_reject(attempt, "empty")
                continue
            for marker in ['```json', '```']:
                if marker in text:
                    text = text.split(marker, 1)[1].rsplit('```', 1)[0].strip()
                    break
            try:
                data = json_lib.loads(text)
            except json_lib.JSONDecodeError:
                last_reject_code = "parse"
                self._log_horary_reject(attempt, "parse")
                continue
            narrative, reject_code = self._validate_horary_narrative(data)
            if narrative is None:
                last_reject_code = reject_code
                self._log_horary_reject(attempt, reject_code)
                continue
            return {"blocks": self._assemble_horary_blocks(analysis, narrative)}

        raise HoraryGenerationError(
            f"horary answer generation failed after 2 attempts: {last_reject_code}"
        )

    @staticmethod
    def _log_horary_reject(attempt: int, code: str, detail: str | None = None) -> None:
        # START_FUNCTION_CONTRACT: F-M-LLM-SERVICE._log_horary_reject
        # purpose: Emit the canonical per-attempt rejection with a sanitized
        #   reject code (empty/parse/type/missing/quality/provider). The msg
        #   distinguishes reject classes without raw model/user content; the
        #   payload stays reason=schema_invalid only.
        # inputs: attempt (0-based), code (sanitized), detail (exception type
        #   name only, never a message).
        # returns: None.
        # side_effects: structured log event.
        # emitted_logs: llm.response_rejected.
        # error_behavior: never raises.
        # END_FUNCTION_CONTRACT: F-M-LLM-SERVICE._log_horary_reject
        suffix = f" ({detail})" if detail else ""
        with log_block(slice="W-5.1", module="M-LLM-SERVICE", block="HORARY_GENERATION"):
            log_event(
                "llm.response_rejected",
                level="warn",
                msg=f"[Horary LLM] Attempt {attempt + 1} rejected: {code}{suffix}",
                payload={"reason": "schema_invalid"},
            )

    @staticmethod
    def _validate_horary_narrative(data) -> tuple[dict | None, str]:
        # START_FUNCTION_CONTRACT: F-M-LLM-SERVICE._validate_horary_narrative
        # purpose: Validate the raw parsed narrative object: it must be a dict
        #   with EXACTLY the five narrative fields, every value a non-blank
        #   string meeting the narrative quality floor. Returns the sanitized
        #   narrative dict plus an empty code, or (None, reject_code) with
        #   code in {type, missing, quality}.
        # inputs: data — parsed JSON value from the LLM response.
        # returns: (narrative | None, reject_code).
        # side_effects: none.
        # emitted_logs: none.
        # error_behavior: never raises.
        # END_FUNCTION_CONTRACT: F-M-LLM-SERVICE._validate_horary_narrative
        if not isinstance(data, dict):
            return None, "type"
        if set(data.keys()) != set(_HORARY_NARRATIVE_FIELDS):
            return None, "missing"
        narrative: dict = {}
        for field_name in _HORARY_NARRATIVE_FIELDS:
            value = data[field_name]
            if not isinstance(value, str):
                return None, "type"
            value = value.strip()
            if len(value) < _HORARY_NARRATIVE_MIN_LENGTH[field_name]:
                return None, "quality"
            narrative[field_name] = value
        return narrative, ""

    @staticmethod
    def _assemble_horary_blocks(analysis, narrative: dict) -> list[dict]:
        # START_FUNCTION_CONTRACT: F-M-LLM-SERVICE._assemble_horary_blocks
        # purpose: Assemble the public 8 horary blocks in fixed order. ALL
        #   engine-owned fields are taken verbatim from the HoraryAnalysis:
        #   verdict/confidence/labels/explanation; testimony
        #   title/explanation/weight/planets/aspectType/orb; timing status.
        #   timeRange is exposed ONLY for status=known so the internal
        #   category hint (e.g. "weeks-months") never leaks when unclear.
        #   timing text is honestly augmented with the computed basis when
        #   the basis is not already part of the text. Assembled blocks are
        #   re-validated against the shared public contract as
        #   defense-in-depth.
        # inputs: analysis (HoraryAnalysis), narrative (validated 5 fields).
        # returns: ordered list of 8 public block dicts.
        # side_effects: none.
        # emitted_logs: none.
        # error_behavior: raises HoraryGenerationError (no raw leak) if the
        #   assembled blocks violate the public contract — an internal bug,
        #   never model input.
        # END_FUNCTION_CONTRACT: F-M-LLM-SERVICE._assemble_horary_blocks
        timing = analysis.timing
        timing_text = timing.text.strip()
        basis = (timing.basis or "").strip()
        if basis and basis.lower() not in timing_text.lower():
            timing_text = f"{timing_text} Основание: {basis}."

        def _testimony(item) -> dict:
            return {
                "title": item.title,
                "explanation": item.explanation,
                "weight": item.weight,
                "planets": list(item.planets_involved),
                "aspectType": item.aspect_type,
                "orb": item.orb,
            }

        blocks = [
            {
                "type": "verdict_card",
                "verdict": analysis.verdict,
                "confidence": analysis.confidence_score / 100.0,
                "label": None,
                "confidenceLabel": analysis.confidence_label,
                "confidenceExplanation": analysis.confidence_explanation,
            },
            {"type": "lead", "text": narrative["lead"]},
            {"type": "paragraph", "text": narrative["significator_paragraph"]},
            {
                "type": "testimonies",
                "prosLabel": "Свидетельства «за»",
                "consLabel": "Свидетельства «против»",
                "neutralLabel": "Нейтральные факторы",
                "pros": [_testimony(e) for e in analysis.testimonies_for],
                "cons": [_testimony(e) for e in analysis.testimonies_against],
                "neutral": [_testimony(e) for e in analysis.neutral_factors],
            },
            {"type": "paragraph", "text": narrative["change_paragraph"]},
            {
                "type": "timing",
                "status": timing.status,
                "timeRange": timing.time_range if timing.status == "known" else None,
                "text": timing_text,
            },
            {
                "type": "callout",
                "tone": "insight",
                "title": "Совет",
                "text": narrative["advice_callout"],
            },
            {"type": "paragraph", "text": narrative["final_summary"]},
        ]
        LLMService._validate_horary_blocks(blocks)
        return blocks

    @staticmethod
    def _format_evidence(item) -> str:
        planets = ", ".join(_PLANET_RU.get(p, p) for p in item.planets_involved)
        aspect = f", аспект {item.aspect_type}" if item.aspect_type else ""
        orb = f", орб {item.orb:.1f}°" if item.orb is not None else ""
        return (
            f"- {item.title}\n"
            f"  {item.explanation}\n"
            f"  (планеты: {planets}{aspect}{orb}, вес: {item.weight:+.2f})"
        )

    @staticmethod
    def _format_timing(timing) -> str:
        range_str = f", диапазон: {timing.time_range}" if timing.time_range else ""
        basis = f"\n  Основание: {timing.basis}" if timing.basis else ""
        return (
            f"Статус: {timing.status}{range_str}\n"
            f"Текст для пользователя: {timing.text}{basis}"
        )

    @staticmethod
    def _validate_horary_blocks(blocks: list) -> bool:
        """Defense-in-depth: validate the ASSEMBLED blocks against the shared
        public HoraryBlock contract (e.g. every testimony item requires
        weight). A violation means an internal assembly bug, never model
        input — the pydantic error text (which embeds input fragments) is
        converted to the domain error WITHOUT chaining, so no raw content
        leaks."""
        if not isinstance(blocks, list):
            raise HoraryGenerationError("assembled blocks must be a list")
        try:
            validate_horary_llm_blocks(blocks)
        except ValidationError:
            raise HoraryGenerationError("assembled blocks failed public schema validation") from None
        return True
