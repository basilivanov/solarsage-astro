# ############################################################################
# AI_HEADER: MODULE_FOCUS_TITLE_BUILDER
# ROLE: Pure service module building human-first event titles and clean technical titles without LLM.
# DEPENDENCIES: app.services.astro_utils
# ############################################################################

# START_MODULE_CONTRACT: M-FOCUS-TITLE-BUILDER
# purpose: Build deterministic human titles ("Марс напротив твоего Нептуна", "Солнце усиливает твой Марс") and technical titles without raw prefixes or machine keys (§2 of C2 TZ), including polarity-aware conjunctions and correctly declined angles and lots.
# owns:
#   - apps/api/app/services/focus_title_builder.py
# inputs: factor (TodayFactor | dict | Any)
# outputs: build_event_title -> tuple[str, str | None]
# dependencies: app.services.astro_utils
# side_effects: none (pure calculation)
# emitted_logs: none
# failure_policy: returns clean human title or falls back to planet/factor label
# END_MODULE_CONTRACT: M-FOCUS-TITLE-BUILDER

# START_MODULE_MAP: M-FOCUS-TITLE-BUILDER
# public_entrypoints:
#   - build_event_title
#   - check_public_title_eligibility
# semantic_blocks:
#   - TITLE_BUILDER: Russian declension, aspect phrasing, house/angle/lot formatting
#   - TITLE_ELIGIBILITY: deterministic check for public title eligibility
# owned_tests:
#   - tests/test_today_focus_title_builder.py
# END_MODULE_MAP: M-FOCUS-TITLE-BUILDER

from __future__ import annotations

from typing import Any
from app.services.astro_utils import strip_prefix

PLANET_NOMINATIVE_RU: dict[str, str] = {
    "SUN": "Солнце",
    "MOON": "Луна",
    "MERCURY": "Меркурий",
    "VENUS": "Венера",
    "MARS": "Марс",
    "JUPITER": "Юпитер",
    "SATURN": "Сатурн",
    "URANUS": "Уран",
    "NEPTUNE": "Нептун",
    "PLUTO": "Плутон",
    "LILITH": "Лилит",
    "SELENA": "Селена",
    "NORTH_NODE": "Северный узел",
    "SOUTH_NODE": "Южный узел",
}

PLANET_INSTRUMENTAL_RU: dict[str, str] = {
    "SUN": "Солнцем",
    "MOON": "Луной",
    "MERCURY": "Меркурием",
    "VENUS": "Венерой",
    "MARS": "Марсом",
    "JUPITER": "Юпитером",
    "SATURN": "Сатурном",
    "URANUS": "Ураном",
    "NEPTUNE": "Нептуном",
    "PLUTO": "Плутоном",
    "LILITH": "Лилит",
    "SELENA": "Селеной",
    "NORTH_NODE": "Северным узлом",
    "SOUTH_NODE": "Южным узлом",
}

PLANET_GENITIVE_RU: dict[str, str] = {
    "SUN": "Солнца",
    "MOON": "Луны",
    "MERCURY": "Меркурия",
    "VENUS": "Венеры",
    "MARS": "Марса",
    "JUPITER": "Юпитера",
    "SATURN": "Сатурна",
    "URANUS": "Урана",
    "NEPTUNE": "Нептуна",
    "PLUTO": "Плутона",
    "LILITH": "Лилит",
    "SELENA": "Селены",
    "NORTH_NODE": "Северного узла",
    "SOUTH_NODE": "Южного узла",
}

PLANET_ACCUSATIVE_RU: dict[str, str] = {
    "SUN": "Солнце",
    "MOON": "Луну",
    "MERCURY": "Меркурий",
    "VENUS": "Венеру",
    "MARS": "Марс",
    "JUPITER": "Юпитер",
    "SATURN": "Сатурн",
    "URANUS": "Уран",
    "NEPTUNE": "Нептун",
    "PLUTO": "Плутон",
    "LILITH": "Лилит",
    "SELENA": "Селену",
    "NORTH_NODE": "Северный узел",
    "SOUTH_NODE": "Южный узел",
}

_POINT_ALIASES: dict[str, str] = {
    "NORTHNODE": "NORTH_NODE",
    "NORTH NODE": "NORTH_NODE",
    "SOUTHNODE": "SOUTH_NODE",
    "SOUTH NODE": "SOUTH_NODE",
}

_FEMININE_TARGET_POINTS: frozenset[str] = frozenset({
    "LILITH",
    "SELENA",
    "MOON",
    "VENUS",
})

_CONJUNCTION_VERBS_BY_POLARITY: dict[str, str] = {
    "supportive": "усиливает",
    "tense": "обостряет",
    "mixed": "активирует",
    "neutral": "активирует",
}


def _normalize_point_key(raw: object) -> str:
    clean = strip_prefix(str(raw or "").strip()).upper()
    return _POINT_ALIASES.get(clean, clean)

ASPECT_LABELS_RU: dict[str, str] = {
    "conjunction": "соединение",
    "opposition": "оппозиция",
    "trine": "тригон",
    "square": "квадратура",
    "sextile": "секстиль",
    "quincunx": "квиконс",
    "semi_square": "полуквадрат",
    "sesquisquare": "полутораквадрат",
    "sesqui_quadrate": "полутораквадрат",
    "semi_sextile": "полусекстиль",
}

ANGLE_LABELS_RU: dict[str, str] = {
    "ASC": "Асцендента",
    "MC": "Меридиана",
    "IC": "Надира",
    "DESC": "Десцендента",
    "DSC": "Десцендента",
}

ANGLE_INSTRUMENTAL_RU: dict[str, str] = {
    "ASC": "Асцендентом",
    "MC": "Меридианом",
    "IC": "Надиром",
    "DESC": "Десцендентом",
    "DSC": "Десцендентом",
}

ANGLE_ACCUSATIVE_RU: dict[str, str] = {
    "ASC": "Асцендент",
    "MC": "Меридиан",
    "IC": "Надир",
    "DESC": "Десцендент",
    "DSC": "Десцендент",
}

LOT_LABELS_RU: dict[str, str] = {
    "FORTUNE": "Фортуны",
    "SPIRIT": "Духа",
    "EROS": "Эроса",
    "SCIENCE": "Знания",
    "MARRIAGE": "Брака",
    "NECESSITY": "Необходимости",
    "VICTORY": "Победы",
    "NEMESIS": "Немезиды",
}

LOT_NOMINATIVE_RU: dict[str, str] = {
    key: f"Жребий {label}" for key, label in LOT_LABELS_RU.items()
}

LOT_INSTRUMENTAL_RU: dict[str, str] = {
    key: f"жребием {label}" for key, label in LOT_LABELS_RU.items()
}

LOT_GENITIVE_RU: dict[str, str] = {
    key: f"жребия {label}" for key, label in LOT_LABELS_RU.items()
}

LOT_ACCUSATIVE_RU: dict[str, str] = {
    key: f"жребий {label}" for key, label in LOT_LABELS_RU.items()
}

HOUSE_ORDINAL_RU: dict[int, str] = {
    1: "1-м", 2: "2-м", 3: "3-м", 4: "4-м", 5: "5-м", 6: "6-м",
    7: "7-м", 8: "8-м", 9: "9-м", 10: "10-м", 11: "11-м", 12: "12-м",
}


def _get_field(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# START_BLOCK: TITLE_BUILDER
def build_event_title(factor: Any) -> tuple[str, str | None]:
    # START_FUNCTION_CONTRACT: F-M-FOCUS-TITLE-BUILDER.build_event_title
    # purpose: Build deterministic human_title and technical_title for an event without jargon or machine preambles (§2 of C2 TZ).
    # inputs: factor (TodayFactor | dict | Any)
    # returns: (human_title, technical_title)
    # side_effects: none
    # emitted_logs: none
    # error_behavior: returns clean fallback title on unknown formats
    # END_FUNCTION_CONTRACT: F-M-FOCUS-TITLE-BUILDER.build_event_title
    factor_id = str(_get_field(factor, "factor_id") or "")
    src_raw = _get_field(factor, "source_key") or ""
    tgt_raw = _get_field(factor, "target_key") or ""
    target_type = str(_get_field(factor, "target_type") or "").lower()
    tech_family = str(_get_field(factor, "technique_family") or "").lower()
    technique = str(_get_field(factor, "technique") or "").lower()

    src_clean = _normalize_point_key(src_raw)
    tgt_clean = _normalize_point_key(tgt_raw)

    src_nom = PLANET_NOMINATIVE_RU.get(src_clean, src_clean or "Планета")
    tgt_nom = PLANET_NOMINATIVE_RU.get(tgt_clean, tgt_clean)
    # Lot targets without a human label degrade to «жребий» forms, never machine keys
    if target_type == "lot" and tgt_clean not in PLANET_NOMINATIVE_RU:
        tgt_nom = LOT_NOMINATIVE_RU.get(tgt_clean, "жребий")
        tgt_inst = LOT_INSTRUMENTAL_RU.get(tgt_clean, "жребием")
        tgt_gen = LOT_GENITIVE_RU.get(tgt_clean, "жребия")
        tgt_acc = LOT_ACCUSATIVE_RU.get(tgt_clean, "жребий")
    else:
        tgt_inst = ANGLE_INSTRUMENTAL_RU.get(tgt_clean) or PLANET_INSTRUMENTAL_RU.get(tgt_clean, tgt_clean)
        tgt_gen = ANGLE_LABELS_RU.get(tgt_clean) or PLANET_GENITIVE_RU.get(tgt_clean, tgt_clean)
        tgt_acc = ANGLE_ACCUSATIVE_RU.get(tgt_clean) or PLANET_ACCUSATIVE_RU.get(tgt_clean, tgt_nom)

    # 1. Slow layers (firdar / profection / return)
    semantic_lower = str(_get_field(factor, "semantic_key") or "").lower()
    factor_lower = factor_id.lower()
    if tech_family == "firdar" or technique == "firdar":
        if "firdar_minor" in semantic_lower or "firdar_minor" in factor_lower:
            human = f"Подпериод жизни ({src_nom})"
        elif "firdar_major" in semantic_lower or "firdar_major" in factor_lower:
            human = f"Большой жизненный этап ({src_nom})"
        else:
            human = f"Жизненный этап ({src_nom})"
        return human, f"Фирдар {src_nom}"
    if tech_family == "profection" or technique == "profection":
        if "monthly" in technique or "monthly" in semantic_lower or "monthly" in factor_lower:
            human = f"Главная тема месяца: {src_nom} в фокусе"
        else:
            human = f"Главная тема года: {src_nom} в фокусе"
        return human, f"Профекция {src_nom}"
    if tech_family in ("solar_return", "lunar_return") or technique in ("solar_return", "lunar_return", "return"):
        is_solar = "solar" in tech_family or "solar" in technique
        label = "Соляр" if is_solar else "Лунар"
        human_prefix = "Годовой акцент (Соляр)" if is_solar else "Акцент месяца (Лунар)"
        # Angular-planet return factors carry no real source planet (the ledger
        # may even capture "Lunar"/"Solar" from the evidence sentence): the
        # meaningful planet is the TARGET, optionally refined by the house.
        if src_clean not in PLANET_NOMINATIVE_RU and tgt_clean in PLANET_NOMINATIVE_RU:
            house = _get_field(factor, "house")
            house_suffix = f" ({house} дом)" if isinstance(house, int) else ""
            human = f"{human_prefix}: {tgt_nom}"
            return human, f"{label}: {tgt_nom} на углу{house_suffix}"
        human = f"{human_prefix}: {src_nom}"
        return human, f"{label} {src_nom}"

    # 2. Aspect factors
    parts = factor_id.split(":")
    if (len(parts) >= 5 and parts[1] == "aspect") or _get_field(factor, "aspect_type"):
        asp_raw = str(_get_field(factor, "aspect_type") or (parts[3] if len(parts) >= 5 else "")).lower()
        asp_ru = ASPECT_LABELS_RU.get(asp_raw, asp_raw)
        is_fem_target = tgt_clean in _FEMININE_TARGET_POINTS and target_type != "lot"
        poss_gen = "твоей" if is_fem_target else "твоего"
        poss_inst = "твоей" if is_fem_target else "твоим"

        if asp_raw in ("opposition", "square", "quincunx", "semi_square", "sesquisquare", "sesqui_quadrate"):
            if asp_raw == "opposition":
                human = f"{src_nom} напротив {poss_gen} {tgt_gen}"
            else:
                human = f"{src_nom} в напряжении с {poss_inst} {tgt_inst}"
        elif asp_raw in ("trine", "sextile", "semi_sextile"):
            human = f"{src_nom} в гармонии с {poss_inst} {tgt_inst}"
        elif asp_raw == "conjunction":
            polarity = str(_get_field(factor, "polarity") or "").strip().casefold()
            conj_verb = _CONJUNCTION_VERBS_BY_POLARITY.get(polarity, "активирует")
            if is_fem_target:
                poss_acc = "твою"
            elif tgt_clean == "SUN" and target_type != "lot":
                poss_acc = "твоё"
            else:
                poss_acc = "твой"
            human = f"{src_nom} {conj_verb} {poss_acc} {tgt_acc}"
        else:
            human = f"{src_nom} {asp_ru} {tgt_nom}"

        tech = f"{src_nom} {asp_ru} {tgt_nom}"
        return human, tech

    # 3. Angle / Lot / House factors
    if target_type == "angle" or tgt_clean in ANGLE_LABELS_RU:
        angle_ru = ANGLE_LABELS_RU.get(tgt_clean, tgt_clean)
        human = f"{src_nom} у твоего {angle_ru}"
        return human, f"{src_nom} на {tgt_clean}"

    if target_type == "lot" or tgt_clean in LOT_LABELS_RU:
        lot_ru = LOT_LABELS_RU.get(tgt_clean)
        if lot_ru:
            human = f"{src_nom} у Жребия {lot_ru}"
            return human, f"{src_nom} у Жребия {lot_ru}"
        # Lot without a human label: never leak the machine key to users
        return f"{src_nom} у твоего жребия", f"{src_nom} у жребия"

    if target_type == "house" or (len(parts) >= 4 and parts[1] == "house"):
        # House number: the dedicated field, else the target key itself (house factors
        # key their target as the house number), else the semantic id segment.
        house_num_raw = _get_field(factor, "house") or (tgt_raw if target_type == "house" else "") or (parts[3] if len(parts) >= 4 else "")
        try:
            h_int: int | None = int(house_num_raw)
            h_ord = HOUSE_ORDINAL_RU.get(h_int, f"{h_int}-м")
        except (TypeError, ValueError):
            h_int = None
            h_ord = f"{house_num_raw}"

        human = f"{src_nom} в твоём {h_ord} доме"
        prep = "во" if h_int == 2 else "в"
        return human, f"{src_nom} {prep} {h_ord} доме"

    # Default clean fallback
    human = f"{src_nom} {tgt_nom}".strip() or factor_id
    return human, human
# END_BLOCK: TITLE_BUILDER


# START_BLOCK: TITLE_ELIGIBILITY
def check_public_title_eligibility(human_title: str | None) -> str | None:
    # START_FUNCTION_CONTRACT: F-M-FOCUS-TITLE-BUILDER.check_public_title_eligibility
    # purpose: Check deterministic eligibility of human title for public event selection (amendment §3.1 п.5).
    # inputs: human_title (str | None)
    # returns: reason_code (str) if ineligible, or None if eligible
    # side_effects: none
    # emitted_logs: none
    # error_behavior: returns reason code on missing or invalid title
    # END_FUNCTION_CONTRACT: F-M-FOCUS-TITLE-BUILDER.check_public_title_eligibility
    if not human_title or not human_title.strip():
        return "empty_title"

    if any(prefix in human_title for prefix in ("Transit_", "Natal_", "transit_", "natal_")):
        return "machine_key"

    import re
    if re.search(r"\b[A-Z][A-Z0-9_]{2,}\b", human_title):
        return "machine_key"

    return None
# END_BLOCK: TITLE_ELIGIBILITY
