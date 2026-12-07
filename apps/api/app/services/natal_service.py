# ############################################################################
# AI_HEADER: MODULE_NATAL_SERVICE
# ROLE: Natal preview service — builds NatalPreviewRead from cached NatalContext.
# DEPENDENCIES: sqlalchemy, app.schemas.natal, app.services.natal_context_service
# GRACE_ANCHORS: [NATAL_PREVIEW]
# WAVE: W-NATAL-FULL
# ############################################################################

# START_MODULE_CONTRACT: M-NATAL-SERVICE
# purpose: Build natal preview from cached NatalContext via NatalContextService.
#   W-NATAL-FULL: Uses NatalContextService as single source of truth.
# owns:
#   - apps/api/app/services/natal_service.py
# inputs:
#   - user_id: UUID
# outputs:
#   - NatalPreviewRead: structured preview for the natal screen
# dependencies:
#   - M-NATAL-CONTEXT-SERVICE
# side_effects:
#   - may trigger sidecar call on cache miss (via NatalContextService)
# invariants:
#   - never calls sidecar directly; delegates to NatalContextService
#   - never calls transits for preview
# failure_policy:
#   - 409 if profile incomplete
#   - 502 if sidecar unavailable
# non_goals:
#   - no LLM integration (see NatalReportService)
#   - no legacy hardcoded content (removed in W-NATAL-FULL cleanup)
# END_MODULE_CONTRACT: M-NATAL-SERVICE

# START_MODULE_MAP: M-NATAL-SERVICE
# public_entrypoints:
#   - NatalService.get_preview
# semantic_blocks:
#   - NATAL_PREVIEW: build natal preview from cached context
# owned_tests:
#   - apps/api/tests/test_natal_preview.py
# END_MODULE_MAP: M-NATAL-SERVICE

from __future__ import annotations

import math
import uuid
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models import UserProfile
from app.schemas.natal import (
    NatalCalculationStats,
    NatalChapterPreview,
    NatalContextData,
    NatalHighlight,
    NatalPlanetPreview,
    NatalPreviewChart,
    NatalPreviewChartAngle,
    NatalPreviewChartAspect,
    NatalPreviewChartHouse,
    NatalPreviewChartPlanet,
    NatalPreviewMeta,
    NatalPreviewRead,
    NatalSpherePreview,
)

_SPHERE_TITLES = {
    "love": "Отношения",
    "money": "Финансы",
    "career": "Работа и карьера",
    "health": "Здоровье",
    "family": "Дом и семья",
    "self": "Личность",
    "personal": "Личная жизнь",
    "spirituality": "Внутренний путь",
    "work": "Работа и карьера",
    "finance": "Финансы",
    "documents": "Документы и дела",
    "relationships": "Отношения",
    "sport": "Спорт и тонус",
    "communication": "Общение",
    "home_family": "Дом и семья",
    "travel": "Поездки и горизонты",
    "creativity": "Творчество",
    "study": "Учёба и навыки",
    "friends_goals": "Друзья и планы",
}

_SPHERE_TITLES_CAP = {
    "thinking_speech_learning": "Мышление и общение",
    "work_status_achievement": "Работа и карьера",
    "relationships_partnership": "Отношения",
    "body_energy_health": "Здоровье",
    "money_security_resources": "Финансы",
    "home_family_roots": "Дом и семья",
    "inner_background_unconscious": "Внутренний мир",
    "crisis_transformation_control": "Трансформация и сила",
    "meaning_expansion_vector": "Смыслы и развитие",
    "emotions_inner_world": "Эмоции и внутренний мир",
    "family_roots_ancestors": "Дом и семья",
    "creativity_self_expression": "Творчество и самовыражение",
    "spirit_meaning_transformation": "Смыслы и развитие",
}

_PLANET_TITLES = {
    "sun": "Солнце",
    "moon": "Луна",
    "mercury": "Меркурий",
    "venus": "Венера",
    "mars": "Марс",
    "jupiter": "Юпитер",
    "saturn": "Сатурн",
    "uranus": "Уран",
    "neptune": "Нептун",
    "pluto": "Плутон",
    "northnode": "Северный узел",
    "northnodetrue": "Северный узел",
    "northnodemean": "Северный узел",
    "truenode": "Северный узел",
    "meannode": "Северный узел",
    "rahu": "Северный узел",
    "southnode": "Южный узел",
    "southnodetrue": "Южный узел",
    "southnodemean": "Южный узел",
    "ketu": "Южный узел",
    "chiron": "Хирон",
    "lilith": "Лилит",
    "blackmoon": "Лилит",
    "selena": "Селена",
    "whitemoon": "Селена",
}

_SIGN_RU = {
    "Aries": "Овне",
    "Taurus": "Тельце",
    "Gemini": "Близнецах",
    "Cancer": "Раке",
    "Leo": "Льве",
    "Virgo": "Деве",
    "Libra": "Весах",
    "Scorpio": "Скорпионе",
    "Sagittarius": "Стрельце",
    "Capricorn": "Козероге",
    "Aquarius": "Водолее",
    "Pisces": "Рыбах",
}

_SIGN_NOM = {
    "Aries": "Овен",
    "Taurus": "Телец",
    "Gemini": "Близнецы",
    "Cancer": "Рак",
    "Leo": "Лев",
    "Virgo": "Дева",
    "Libra": "Весы",
    "Scorpio": "Скорпион",
    "Sagittarius": "Стрелец",
    "Capricorn": "Козерог",
    "Aquarius": "Водолей",
    "Pisces": "Рыбы",
}

_ELEMENT_RU = {
    "fire": "Огонь",
    "earth": "Земля",
    "air": "Воздух",
    "water": "Вода",
}

_TO_SIGN_NOM_RU: dict[str, str] = {
    **{k.lower(): v for k, v in _SIGN_NOM.items()},
    **{v.lower(): v for v in _SIGN_NOM.values()},
    **{_SIGN_RU[k].lower(): v for k, v in _SIGN_NOM.items()},
}

_TO_IN_SIGN_RU: dict[str, str] = {
    **{k: ("во Льве" if k == "Leo" else f"в {v}") for k, v in _SIGN_RU.items()},
    **{v: ("во Льве" if k == "Leo" else f"в {_SIGN_RU[k]}") for k, v in _SIGN_NOM.items()},
    **{v: ("во Льве" if k == "Leo" else f"в {v}") for k, v in _SIGN_RU.items()},
}


def _in_sign(sign: str) -> str:
    if not sign or sign == "—":
        return "—"
    cleaned = sign.strip()
    mapped = _TO_IN_SIGN_RU.get(cleaned) or _TO_IN_SIGN_RU.get(cleaned.title())
    if mapped:
        return mapped
    return f"во {cleaned}" if cleaned in ("Лев", "Льве") else f"в {cleaned}"


def _pluralize_factor_ru(n: int) -> str:
    mod100 = abs(n) % 100
    mod10 = abs(n) % 10
    if 11 <= mod100 <= 14:
        return "факторов"
    if mod10 == 1:
        return "фактор"
    if 2 <= mod10 <= 4:
        return "фактора"
    return "факторов"


def _gender_forms(gender: str) -> dict[str, str]:
    return {
        "feels": "чувствуешь",
        "manifested": "проявлен" if gender == "male" else "проявлена",
    }


def _normalize_planet_key(name: str | None) -> str:
    return (name or "").strip().lower().replace("_", "").replace("-", "").replace(" ", "")


def _planet_label(name: str | None) -> str:
    raw = (name or "").strip()
    if not raw:
        return "Планета"
    mapped = _PLANET_TITLES.get(_normalize_planet_key(raw))
    if mapped:
        return mapped
    has_cyrillic = any("а" <= ch.lower() <= "я" or ch.lower() == "ё" for ch in raw)
    has_latin = any("a" <= ch.lower() <= "z" for ch in raw)
    if has_cyrillic and not has_latin:
        return raw
    return "Планета"


def _normalize_sphere_key(sphere_id: str | None) -> str:
    return (sphere_id or "").strip().lower().replace("-", "_").replace(" ", "_")


def _sphere_label(sphere_id: str) -> str:
    raw = (sphere_id or "").strip()
    if not raw:
        return "Ключевая сфера"
    normalized = _normalize_sphere_key(raw)
    mapped = _SPHERE_TITLES_CAP.get(normalized) or _SPHERE_TITLES.get(normalized)
    if mapped:
        return mapped
    has_cyrillic = any("а" <= ch.lower() <= "я" or ch.lower() == "ё" for ch in raw)
    has_latin = any("a" <= ch.lower() <= "z" for ch in raw)
    if has_cyrillic and not has_latin:
        return raw
    return "Ключевая сфера"


def _build_spheres(scores, gender: str) -> list[NatalSpherePreview]:
    ranked = sorted(scores.get("sphere_scores", {}).items(), key=lambda item: item[1], reverse=True)
    _sphere_hints = {
        "thinking_speech_learning": "Твой ум активно ищет идеи, живое общение и новые знания.",
        "work_status_achievement": "Здесь заложен твой потенциал роста, статуса и профессионального признания.",
        "relationships_partnership": "Отношения — твоя важная опора и зеркало внутренних сценариев.",
        "body_energy_health": "Телесный тонус, энергия и способность восстанавливаться — твоя фундаментальная опора.",
        "money_security_resources": "Материальная устойчивость, доход и чувство опоры тесно связаны в твоей карте.",
        "home_family_roots": "Дом, близкие и чувство корней формируют твою главную внутреннюю базу.",
        "inner_background_unconscious": "Тонкая интуиция, уединение и глубина чувств дают тебе верную навигацию.",
        "crisis_transformation_control": "У тебя сильный внутренний стержень — способность проходить перемены и обновляться.",
        "meaning_expansion_vector": "Тебя ведут большие смыслы, поиск ориентиров и расширение горизонтов.",
        "work": "Здесь заложен твой потенциал роста, статуса и профессионального признания.",
        "career": "Здесь заложен твой потенциал роста, статуса и профессионального признания.",
        "finance": "Материальная устойчивость, доход и чувство опоры тесно связаны в твоей карте.",
        "money": "Материальная устойчивость, доход и чувство опоры тесно связаны в твоей карте.",
        "documents": "Оформление дел, договоры и порядок в бумагах требуют ясности и внимания.",
        "relationships": "Отношения — твоя важная опора и зеркало внутренних сценариев.",
        "love": "Отношения — твоя важная опора и зеркало внутренних сценариев.",
        "sport": "Телесная активность, движение и регулярный ритм дают тебе прилив сил.",
        "communication": "Диалоги, договорённости и обмен идеями помогают тебе быстрее находить решения.",
        "health": "Телесный тонус, энергия и способность восстанавливаться — твоя фундаментальная опора.",
        "home_family": "Дом, близкие и чувство корней формируют твою главную внутреннюю базу.",
        "family": "Дом, близкие и чувство корней формируют твою главную внутреннюю базу.",
        "travel": "Дороги, смена обстановки и новые впечатления расширяют твои возможности.",
        "creativity": "Творчество и самовыражение — твой естественный способ проявить себя.",
        "study": "Обучение, новые навыки и живой интерес помогают тебе уверенно расти.",
        "friends_goals": "Единомышленники, дружеский круг и долгосрочные цели дают тебе вдохновение.",
        "self": "Личные качества, самоощущение и внутренний вектор особенно выражены в карте.",
        "personal": "Личные желания, близость и внутренний отклик занимают заметное место в карте.",
        "spirituality": "Тонкая интуиция, уединение и глубина чувств дают тебе верную навигацию.",
        "emotions_inner_world": "Внутренний мир, эмоции и интуиция — твоя глубинная навигация.",
        "family_roots_ancestors": "Дом, близкие и чувство корней формируют твою главную внутреннюю базу.",
        "creativity_self_expression": "Творчество и самовыражение — твой естественный способ проявить себя.",
        "spirit_meaning_transformation": "Тебя ведут большие смыслы, поиск ориентиров и расширение горизонтов.",
    }
    result: list[NatalSpherePreview] = []
    for index, (sphere_id, score) in enumerate(ranked[:7], start=1):
        title = _sphere_label(sphere_id)
        normalized = _normalize_sphere_key(sphere_id)
        hint = _sphere_hints.get(normalized, f"Сфера «{title}» заметно выражена в карте.")
        result.append(
            NatalSpherePreview(
                id=sphere_id,
                title=title,
                score=round(float(score), 2),
                rank=index,
                description=hint,
            )
        )
    return result


def _build_chapters(gender: str) -> list[NatalChapterPreview]:
    forms = _gender_forms(gender)
    return [
        NatalChapterPreview(
            id="relationships",
            eyebrow="Полный разбор",
            title="Отношения и близость",
            description="Покажем, как в отношениях проявлен твой стиль привязанности и контакта.",
        ),
        NatalChapterPreview(
            id="purpose",
            eyebrow="Полный разбор",
            title="Предназначение и реализация",
            description="Соберём сильные стороны карты в понятный вектор реализации.",
        ),
        NatalChapterPreview(
            id="money",
            eyebrow="Полный разбор",
            title="Деньги и стратегия роста",
            description="Разложим по карте, где легче монетизировать способности и что мешает стабильно расти.",
        ),
        NatalChapterPreview(
            id="career",
            eyebrow="Полный разбор",
            title="Карьера и публичная позиция",
            description=f"Покажем, в какой роли ты ярче всего {forms['manifested']} в работе, статусе и публичной реализации.",
        ),
        NatalChapterPreview(
            id="health",
            eyebrow="Полный разбор",
            title="Здоровье и энергия тела",
            description="Разберём, как у тебя устроены ритм восстановления, запас энергии и телесная устойчивость.",
        ),
        NatalChapterPreview(
            id="family",
            eyebrow="Полный разбор",
            title="Семья и род",
            description="Покажем, как в теме семьи и корней проявлены твои базовые сценарии опоры и близости.",
        ),
        NatalChapterPreview(
            id="creativity",
            eyebrow="Полный разбор",
            title="Творчество и самовыражение",
            description=f"Подсветим, через что ты естественнее всего {forms['manifested']} в творчестве, удовольствии и самоподаче.",
        ),
        NatalChapterPreview(
            id="spiritual_path",
            eyebrow="Полный разбор",
            title="Духовный путь и трансформация",
            description="Разберём, где глубже всего проявляются твой внутренний рост, смысл и точки личной трансформации.",
        ),
    ]


def _build_personal_hook(meta, highlights, spheres, gender: str) -> str:
    by_id = {h.id: h.value for h in highlights}
    asc = by_id.get("asc")
    sun = by_id.get("sun-sign")
    moon = by_id.get("moon-sign")
    top_sphere = spheres[0].title if spheres else None

    asc_in = _in_sign(asc) if asc and asc != "—" else None
    sun_in = _in_sign(sun) if sun and sun != "—" else None
    moon_in = _in_sign(moon) if moon and moon != "—" else None
    is_cosmogram_meta = (
        meta is not None
        and getattr(meta, "asc_sign", None) is None
        and getattr(meta, "birth_time", None) is None
    )

    if asc_in:
        first_sentence = (
            f"Асцендент {asc_in} задаёт то, как тебя считывают люди, "
            f"а Солнце {sun_in} отражает твой внутренний стержень."
            if sun_in
            else f"Асцендент {asc_in} задаёт то, как тебя считывают люди, и твой естественный стиль проявления в мире."
        )
        if top_sphere:
            return (
                f"{first_sentence} Главный акцент карты — сфера «{top_sphere}»: "
                "именно в ней ты естественнее всего раскрываешь свою силу."
            )
        return first_sentence

    if moon_in:
        first_sentence = (
            f"По космограмме Солнце {sun_in} задаёт твой главный вектор, а Луна {moon_in} — "
            "то, как ты переживаешь эмоции и восстанавливаешь силы."
            if sun_in
            else f"По космограмме Луна {moon_in} показывает, как ты переживаешь эмоции и восстанавливаешь силы."
        )
        if top_sphere:
            return (
                f"{first_sentence} Особенно ярко в карте выделяется сфера «{top_sphere}» — "
                "в ней скрыт твой главный ресурс."
            )
        return first_sentence

    if sun_in:
        prefix = f"По космограмме Солнце {sun_in}" if is_cosmogram_meta else f"Солнце {sun_in}"
        if top_sphere:
            return (
                f"{prefix} задаёт твой характер и природный ритм действий. "
                f"Сильнее всего в карте выражена сфера «{top_sphere}» — "
                "именно в ней ты естественнее всего раскрываешь свой потенциал."
            )
        return f"{prefix} задаёт твой характер, ценности и природный ритм действий."

    if top_sphere:
        return (
            f"В твоей карте особенно ярко звучит сфера «{top_sphere}» — "
            "именно в ней сосредоточен твой главный ресурс."
        )
    return "Твоя карта показывает уникальный баланс характера, чувств и природных точек опоры."


def _build_sales_bullets(gender: str, *, is_cosmogram: bool = False) -> list[str]:
    format_bullet = (
        "8 персональных глав: детальный разбор по космограмме, планетам и аспектам без общих заготовок."
        if is_cosmogram
        else "8 персональных глав: детальный разбор по всем домам, планетам и аспектам твоей карты."
    )
    return [
        format_bullet,
        "Разбор повторяющихся жизненных сценариев и понятные рекомендации для решений на каждый день.",
        "Личная динамика в паре, карьере и финансах — развёрнутые выводы строго по карте без общих шаблонов.",
        "Отчёт сохранится в твоём профиле навсегда — к нему можно вернуться в любой момент.",
    ]


class NatalService:
    """Natal reading service."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_preview(self, user_id: uuid.UUID) -> NatalPreviewRead:
        # START_FUNCTION_CONTRACT: F-M-NATAL-SERVICE.get_preview
        # purpose: Build natal preview from cached NatalContext.
        # inputs: user_id (UUID)
        # returns: NatalPreviewRead with highlights, spheres, planets, chapters
        # side_effects: reads/writes NatalChartCache, calls sidecar on cache miss
        # emitted_logs: none (events emitted by API route handler in natal.py)
        # error_behavior: HTTPException 409 on incomplete profile, 502 on sidecar failure
        # END_FUNCTION_CONTRACT: F-M-NATAL-SERVICE.get_preview
        """Build preview from cached/buildable NatalContext.

        W-NATAL-FULL: Uses NatalContextService as single source of truth.
        No direct SolarSage calls. No transit calls for preview.
        """
        from app.services.natal_context_service import (
            CALCULATION_VERSION,
            ENGINE_VERSION,
            HOUSE_SYSTEM_DEFAULT,
            NatalContextService,
        )
        from app.db.models import NatalChartCache

        context_service = NatalContextService(self.db)

        # get_or_build_natal_context handles profile validation and sidecar calls
        natal_context = await context_service.get_or_build_natal_context(user_id)

        # Load profile for name/city (already validated by context service)
        result = await self.db.execute(
            select(UserProfile).where(UserProfile.user_id == user_id)
        )
        profile = result.scalar_one_or_none()
        gender = profile.gender if profile else "female"
        birth_date = profile.birthday.isoformat() if profile and profile.birthday else ""
        birth_time = profile.birth_time.strftime("%H:%M") if profile and profile.birth_time else None
        birth_city = profile.birth_city if profile else None

        profile_hash = NatalContextService.compute_profile_hash(profile) if profile else ""
        # Resolve current-version cache entry defensively without scalar_one_or_none crashes.
        cache_result = await self.db.execute(
            select(NatalChartCache)
            .where(
                NatalChartCache.user_id == user_id,
                NatalChartCache.profile_hash == profile_hash,
                NatalChartCache.engine_version == ENGINE_VERSION,
                NatalChartCache.calculation_version == CALCULATION_VERSION,
                NatalChartCache.house_system == HOUSE_SYSTEM_DEFAULT,
                NatalChartCache.invalidated_at.is_(None),
            )
            .order_by(NatalChartCache.created_at.desc())
        )
        cache_entry = cache_result.scalars().first()
        # Preview components are built strictly from the natal context below;
        # the cache row only gates regeneration, its payload is not read here.

        # Build preview components from natal context
        asc = next((a for a in natal_context.angles if a.name == "ASC"), None)
        meta = NatalPreviewMeta(
            name=profile.first_name if profile else None,
            birth_date=birth_date,
            birth_time=birth_time,
            birth_city=birth_city,
            house_system=natal_context.house_system,
            asc_sign=asc.sign if asc else None,
            asc_degree=asc.degree if asc else None,
            gender=gender,
        )

        # Build scores dict from context for helper functions
        scores = {
            "sphere_scores": natal_context.sphere_scores,
            "top_signals": natal_context.top_signals,
        }

        highlights = self._build_highlights_from_context(natal_context, gender)
        spheres = _build_spheres(scores, gender)
        planets = self._build_planets_from_context(natal_context, gender)
        chapters = _build_chapters(gender)
        personal_hook = _build_personal_hook(meta, highlights, spheres, gender)
        calculation_stats = self._build_calculation_stats_from_context(natal_context)
        is_cosmogram = (
            natal_context.chart_mode == "cosmogram"
            or calculation_stats.houses_count == 0
        )
        sales_bullets = _build_sales_bullets(gender, is_cosmogram=is_cosmogram)

        # W-NATAL-FULL Wave 4: Check if user has a READY report tied to
        # the CURRENT profile_hash (across cache calculation_version bumps),
        # never from a different birth-data profile_hash.
        full_report_available = False
        if profile_hash:
            from app.db.models import NatalReport
            from app.services.natal_report_service import PROMPT_VERSION, REPORT_SCHEMA_VERSION
            report_result = await self.db.execute(
                select(NatalReport)
                .join(NatalChartCache, NatalReport.natal_context_id == NatalChartCache.id)
                .where(
                    and_(
                        NatalReport.user_id == user_id,
                        NatalChartCache.user_id == user_id,
                        NatalChartCache.profile_hash == profile_hash,
                        NatalReport.status == "READY",
                        NatalReport.prompt_version == PROMPT_VERSION,
                        NatalReport.report_schema_version == REPORT_SCHEMA_VERSION,
                    )
                )
                .order_by(NatalReport.created_at.desc())
            )
            if report_result.scalars().first() is not None:
                full_report_available = True
        elif cache_entry is not None:
            from app.db.models import NatalReport
            from app.services.natal_report_service import PROMPT_VERSION, REPORT_SCHEMA_VERSION
            report_result = await self.db.execute(
                select(NatalReport)
                .where(
                    and_(
                        NatalReport.user_id == user_id,
                        NatalReport.natal_context_id == cache_entry.id,
                        NatalReport.status == "READY",
                        NatalReport.prompt_version == PROMPT_VERSION,
                        NatalReport.report_schema_version == REPORT_SCHEMA_VERSION,
                    )
                )
                .order_by(NatalReport.created_at.desc())
            )
            if report_result.scalars().first() is not None:
                full_report_available = True

        # Price comes from the canonical product catalog (products table),
        # never from a literal here.
        from app.db.models import Product
        from app.services.product_catalog import catalog_by_slug

        price_row = (
            await self.db.execute(
                select(Product).where(Product.slug == "natal_full_report")
            )
        ).scalar_one_or_none()
        catalog = catalog_by_slug("natal_full_report")
        full_report_price = (
            price_row.price_kopecks
            if price_row is not None
            else (catalog.price_kopecks if catalog else 39900)
        )
        # Purchasable ONLY when billing is live, the feature flag is on, an
        # ACTIVE catalog product row exists and no ready report is available
        # for the current context. Anything less must render a disabled
        # honest CTA — never a sale.
        full_report_purchasable = (
            settings.yookassa_enabled
            and settings.natal_report_enabled
            and price_row is not None
            and price_row.is_active
            and not full_report_available
        )

        return NatalPreviewRead(
            meta=meta,
            chart=self._build_chart_from_context(natal_context),
            highlights=highlights,
            spheres=spheres,
            planets=planets,
            chapters=chapters,
            personal_hook=personal_hook,
            calculation_stats=calculation_stats,
            sales_bullets=sales_bullets,
            full_report_available=full_report_available,
            full_report_purchasable=full_report_purchasable,
            full_report_price_kopecks=full_report_price,
        )

    @staticmethod
    def _build_chart_from_context(context: NatalContextData) -> NatalPreviewChart:
        """Expose the deterministic natal chart exactly from NatalContextData."""
        return NatalPreviewChart(
            planets=[
                NatalPreviewChartPlanet(**planet.model_dump())
                for planet in context.planets
            ],
            houses=[
                NatalPreviewChartHouse(**house.model_dump())
                for house in context.houses
            ],
            aspects=[
                NatalPreviewChartAspect(**aspect.model_dump())
                for aspect in context.aspects
            ],
            angles=[
                NatalPreviewChartAngle(**angle.model_dump())
                for angle in context.angles
            ],
            house_system=context.house_system,
        )

    @staticmethod
    def _build_highlights_from_context(context: NatalContextData, gender: str) -> list[NatalHighlight]:
        """Build highlights from NatalContextData instead of raw chart_data."""
        asc = next((a for a in context.angles if a.name == "ASC"), None)
        sun = next((p for p in context.planets if p.name == "Sun"), None)
        moon = next((p for p in context.planets if p.name == "Moon"), None)
        highlights: list[NatalHighlight] = []

        if asc:
            sign = _SIGN_NOM.get(asc.sign) or _SIGN_NOM.get(asc.sign.strip().title(), asc.sign)
            highlights.append(NatalHighlight(
                id="asc", title="Асцендент", value=sign,
                description="Как ты входишь в контакт и проявляешься внешне.",
            ))
        if sun:
            sign = _SIGN_NOM.get(sun.sign) or _SIGN_NOM.get(sun.sign.strip().title(), sun.sign)
            highlights.append(NatalHighlight(
                id="sun-sign", title="Солнце", value=sign,
                description=f"Твой базовый вектор личности: через что ты {_gender_forms(gender)['manifested']} сильнее всего.",
            ))
        if moon:
            sign = _SIGN_NOM.get(moon.sign) or _SIGN_NOM.get(moon.sign.strip().title(), moon.sign)
            highlights.append(NatalHighlight(
                id="moon-sign", title="Луна", value=sign,
                description=f"Эмоциональный отклик: как ты {_gender_forms(gender)['feels']} мир и восстанавливаешься.",
            ))
        if len(highlights) < 3:
            el_scores = [
                ("fire", context.elements_balance.fire),
                ("earth", context.elements_balance.earth),
                ("air", context.elements_balance.air),
                ("water", context.elements_balance.water),
            ]
            max_val = max(val for _, val in el_scores)
            if max_val > 0:
                top_elements = [
                    key for key, val in el_scores if math.isclose(val, max_val, abs_tol=1e-6)
                ]
                if len(top_elements) == 1:
                    el_ru = _ELEMENT_RU[top_elements[0]]
                    highlights.append(NatalHighlight(
                        id="dominant-element",
                        title="Ведущая стихия",
                        value=el_ru,
                        description=f"Преобладающая стихия карты — {el_ru}, она задаёт естественный ритм реакций.",
                    ))
                elif len(top_elements) == 2:
                    el1_ru = _ELEMENT_RU[top_elements[0]]
                    el2_ru = _ELEMENT_RU[top_elements[1]]
                    highlights.append(NatalHighlight(
                        id="dominant-element",
                        title="Баланс стихий",
                        value=f"{el1_ru} и {el2_ru}",
                        description=(
                            f"В карте выражен равный баланс двух ведущих стихий — "
                            f"{el1_ru} и {el2_ru}."
                        ),
                    ))
        return highlights[:3]

    @staticmethod
    def _build_planets_from_context(context: NatalContextData, gender: str) -> list[NatalPlanetPreview]:
        """Build planet previews from NatalContextData."""
        _planet_hints = {
            "sun": "Твоё Солнце показывает базовый вектор личности и главный источник жизненной силы.",
            "moon": "Луна раскрывает эмоциональные потребности, интуицию и способ восстановления.",
            "mercury": "Меркурий определяет стиль мышления, речи и обработки информации.",
            "venus": "Венера показывает твой стиль любви, красоты, ценностей и привязанностей.",
            "mars": "Марс — это твоя воля, активность, инициатива и способ действия.",
            "jupiter": "Юпитер указывает на зоны роста, удачи и естественного расширения.",
            "saturn": "Сатурн показывает твои опоры, границы, ответственность и зоны дисциплины.",
            "uranus": "Уран отвечает за оригинальность, свободу и нестандартные решения.",
            "neptune": "Нептун связан с интуицией, мечтами, вдохновением и размытием границ.",
            "pluto": "Плутон — зона глубинной трансформации, силы и перерождения.",
        }
        planets: list[NatalPlanetPreview] = []
        for planet in context.planets:
            name = planet.name
            label = _planet_label(name)
            sign_raw = (planet.sign or "").strip()
            sign_nom = _TO_SIGN_NOM_RU.get(sign_raw.lower())
            sign_in = _in_sign(sign_nom) if sign_nom else None
            house_text = f"{planet.house} дом" if planet.house is not None else ""
            hint = _planet_hints.get(
                _normalize_planet_key(name),
                f"{label} — важный элемент твоей карты.",
            )
            if sign_in and house_text:
                description = f"{label} {sign_in}, {house_text}. {hint}"
            elif sign_in:
                description = f"{label} {sign_in}. {hint}"
            elif house_text:
                description = f"{label}, {house_text}. {hint}"
            else:
                description = hint
            planets.append(NatalPlanetPreview(
                id=name.lower(),
                name=label,
                sign=sign_nom,
                house=planet.house,
                score=None,
                description=description,
            ))
        return planets

    @staticmethod
    def _build_calculation_stats_from_context(context: NatalContextData) -> NatalCalculationStats:
        """Build calculation stats from NatalContextData."""
        planets_count = len(context.planets)
        houses_count = len(context.houses)
        aspects_count = len(context.aspects)
        spheres_count = len(context.sphere_scores)
        special_points_count = len(context.special_points)
        scoring_factors_count = len(context.top_signals)
        essential_dignity_count = (
            len(context.dignities)
            if context.dignities
            else sum(1 for p in context.planets if p.essential_dignity is not None)
        )
        accidental_strength_count = (
            sum(1 for d in context.dignities if d.accidental_strength is not None)
            if context.dignities
            else sum(1 for p in context.planets if p.accidental_strength is not None)
        )
        dispositor_count = (
            len(context.dispositors)
            if context.dispositors
            else sum(1 for p in context.planets if p.dispositor is not None)
        )
        dignity_factors_count = (
            essential_dignity_count
            + accidental_strength_count
            + dispositor_count
            + len(context.final_dispositors)
            + len(context.mutual_receptions)
            + (1 if context.sect is not None else 0)
            + (2 if context.hemispheres is not None else 0)
        )
        total_factors_count = (
            planets_count + houses_count + aspects_count +
            spheres_count + special_points_count + scoring_factors_count +
            dignity_factors_count
        )
        if total_factors_count >= 350:
            display_label = "350+ факторов карты"
        elif total_factors_count >= 300:
            display_label = "300+ факторов карты"
        elif total_factors_count >= 200:
            display_label = "200+ факторов карты"
        else:
            display_label = f"{total_factors_count} {_pluralize_factor_ru(total_factors_count)} карты"
        return NatalCalculationStats(
            planets_count=planets_count,
            houses_count=houses_count,
            aspects_count=aspects_count,
            spheres_count=spheres_count,
            special_points_count=special_points_count,
            scoring_factors_count=scoring_factors_count,
            dignity_factors_count=dignity_factors_count,
            total_factors_count=total_factors_count,
            display_label=display_label,
        )
