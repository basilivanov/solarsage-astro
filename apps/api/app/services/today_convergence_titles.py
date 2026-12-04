# ############################################################################
# AI_HEADER: MODULE_TODAY_CONVERGENCE_TITLES — human titles for deterministic event units.
# ROLE: Adapts normalized snapshot units to the existing localized title builder
#       and returns null when a truthful public title cannot be established.
# ############################################################################

# START_MODULE_CONTRACT: M-TODAY-CONVERGENCE-TITLES
# purpose: Build safe localized titles for Today convergence drilldown events.
# owns:
#   - apps/api/app/services/today_convergence_titles.py
# inputs: normalized factor-unit mappings from a published snapshot.
# outputs: localized title string or None.
# dependencies: focus_title_builder and narrative_sanitizer.
# side_effects: none; pure calculation.
# emitted_logs: none.
# invariants: raw prefixes and machine identifiers never leave this boundary.
# failure_policy: unknown or incomplete drivers return None.
# END_MODULE_CONTRACT: M-TODAY-CONVERGENCE-TITLES

# START_MODULE_MAP: M-TODAY-CONVERGENCE-TITLES
# public_entrypoints:
#   - build_today_convergence_event_title
# semantic_blocks:
#   - DRIVER_ELIGIBILITY: identify a real normalized planet/aspect/structural driver.
#   - TITLE_PROJECTION: localize and sanitize the deterministic title.
# owned_tests:
#   - apps/api/tests/test_today_convergence_titles.py
# END_MODULE_MAP: M-TODAY-CONVERGENCE-TITLES

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.services.focus_title_builder import (
    ANGLE_LABELS_RU,
    LOT_LABELS_RU,
    PLANET_NOMINATIVE_RU,
    build_event_title,
    check_public_title_eligibility,
)
from app.services.narrative_sanitizer import sanitize_narrative_text
from app.services.astro_utils import strip_prefix


_STRUCTURAL_TARGET_TYPES = frozenset({"house", "angle", "lot"})
_SLOW_TECHNIQUES = frozenset({
    "firdar",
    "profection",
    "return",
    "solar_return",
    "lunar_return",
})
_V3_EVENT_CLASSES = frozenset({
    "planetary_station",
    "eclipse_window",
    "figure_completion",
    "annual_profection",
    "monthly_profection",
    "timelord_period_change",
    "solar_return",
    "lunar_return",
})

_FEMININE_TRIGGER_PLANETS = frozenset({"MOON", "VENUS", "LILITH", "SELENA"})
_NEUTER_TRIGGER_PLANETS = frozenset({"SUN"})

_POINT_PREPOSITIONAL_RU: dict[str, tuple[str, str]] = {
    "SUN": ("твоём", "Солнце"),
    "MOON": ("твоей", "Луне"),
    "MERCURY": ("твоём", "Меркурии"),
    "VENUS": ("твоей", "Венере"),
    "MARS": ("твоём", "Марсе"),
    "JUPITER": ("твоём", "Юпитере"),
    "SATURN": ("твоём", "Сатурне"),
    "URANUS": ("твоём", "Уране"),
    "NEPTUNE": ("твоём", "Нептуне"),
    "PLUTO": ("твоём", "Плутоне"),
    "LILITH": ("твоей", "Лилит"),
    "SELENA": ("твоей", "Селене"),
    "NORTH_NODE": ("твоём", "Северном узле"),
    "SOUTH_NODE": ("твоём", "Южном узле"),
    "ASC": ("твоём", "Асценденте"),
    "MC": ("твоём", "Меридиане"),
    "DSC": ("твоём", "Десценденте"),
    "DESC": ("твоём", "Десценденте"),
    "IC": ("твоём", "Надире"),
}


_POINT_ALIASES: dict[str, str] = {
    "NORTHNODE": "NORTH_NODE",
    "NORTH NODE": "NORTH_NODE",
    "SOUTHNODE": "SOUTH_NODE",
    "SOUTH NODE": "SOUTH_NODE",
    "DESC": "DSC",
}


def _normalized_key(value: object) -> str:
    if value is None:
        return ""
    clean = strip_prefix(str(value).strip()).upper()
    return _POINT_ALIASES.get(clean, clean)


def _valid_house(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and 1 <= value <= 12:
        return value
    if isinstance(value, str) and value.strip().isdigit():
        parsed = int(value.strip())
        if 1 <= parsed <= 12:
            return parsed
    return None


# START_BLOCK: DRIVER_ELIGIBILITY
def _has_honest_driver(unit: Mapping[str, Any]) -> bool:
    source = _normalized_key(unit.get("source_key"))
    target = _normalized_key(unit.get("target_key"))
    target_type = str(unit.get("target_type") or "").casefold()
    aspect = str(unit.get("aspect_type") or "").strip()
    event_class = str(unit.get("event_class") or "").strip().casefold()
    technique = str(
        unit.get("technique")
        or unit.get("technique_family")
        or unit.get("technique_horizon")
        or ""
    ).casefold()

    source_is_planet = source in PLANET_NOMINATIVE_RU
    target_is_named = (
        target in PLANET_NOMINATIVE_RU
        or target in ANGLE_LABELS_RU
        or target in LOT_LABELS_RU
    )
    house_val = _valid_house(unit.get("profection_house")) or _valid_house(unit.get("house"))
    structural_target = target_type in _STRUCTURAL_TARGET_TYPES and bool(
        target or house_val is not None
    )

    if event_class == "eclipse_window":
        return target_is_named or structural_target or source == "ECLIPSE"
    if event_class == "figure_completion":
        return source_is_planet
    if event_class == "planetary_station":
        return source_is_planet or target_is_named
    if event_class in _V3_EVENT_CLASSES:
        return source_is_planet or target_is_named or (target_type == "house" and house_val is not None)
    if aspect:
        return source_is_planet and (target_is_named or structural_target)
    if technique in _SLOW_TECHNIQUES:
        return source_is_planet or target_is_named
    return source_is_planet or target_is_named or structural_target
# END_BLOCK: DRIVER_ELIGIBILITY


# START_BLOCK: TITLE_PROJECTION
def _v3_native_title(unit: Mapping[str, Any]) -> str | None:
    event_class = str(unit.get("event_class") or "").strip().casefold()
    technique_horizon = str(unit.get("technique_horizon") or unit.get("technique_family") or unit.get("technique") or "").strip().casefold()
    source = _normalized_key(unit.get("source_key"))
    target = _normalized_key(unit.get("target_key"))
    target_type = str(unit.get("target_type") or "").strip().casefold()
    house_val = _valid_house(unit.get("profection_house")) or _valid_house(unit.get("house"))
    if house_val is None and target_type == "house":
        house_val = _valid_house(unit.get("target_key"))

    if event_class == "planetary_station":
        planet = PLANET_NOMINATIVE_RU.get(source) or PLANET_NOMINATIVE_RU.get(target)
        if not planet:
            return None
        direction = str(unit.get("station_direction") or "").strip().casefold()
        if "retro" in direction or direction == "r":
            return f"{planet} разворачивается в ретроградное движение"
        if "direct" in direction or direction == "d":
            return f"{planet} возвращается в прямое движение"
        return f"{planet} останавливается в развороте"

    if event_class == "eclipse_window":
        eclipse_kind = str(unit.get("eclipse_kind") or "").strip().casefold()
        prefix = "Солнечное затмение" if eclipse_kind == "solar" else ("Лунное затмение" if eclipse_kind == "lunar" else "Затмение")
        prep = _POINT_PREPOSITIONAL_RU.get(target)
        if prep is not None:
            poss, noun = prep
            return f"{prefix} на {poss} {noun}"
        if target_type == "house" and house_val is not None:
            return f"{prefix} в твоём {house_val}-м доме"
        return prefix

    if event_class == "figure_completion":
        planet = PLANET_NOMINATIVE_RU.get(source)
        if not planet:
            return None
        adj = "Транзитное" if source in _NEUTER_TRIGGER_PLANETS else ("Транзитная" if source in _FEMININE_TRIGGER_PLANETS else "Транзитный")
        figure_name = str(unit.get("figure_name") or "").strip()
        if figure_name:
            return f"{adj} {planet} достраивает твой {figure_name}"
        return f"{adj} {planet} достраивает аспектную фигуру"

    if event_class == "annual_profection":
        lord = _normalized_key(unit.get("lord_of_year"))
        lord_ru = PLANET_NOMINATIVE_RU.get(lord) or PLANET_NOMINATIVE_RU.get(source) or PLANET_NOMINATIVE_RU.get(target)
        if target_type == "house" and house_val is not None:
            return f"Главная тема года: {house_val}-й дом"
        if lord_ru:
            return f"Главная тема года: {lord_ru} в фокусе"
        if house_val is not None:
            return f"Главная тема года: {house_val}-й дом"
        return None

    if event_class == "timelord_period_change" or technique_horizon == "firdar":
        planet = PLANET_NOMINATIVE_RU.get(source) or PLANET_NOMINATIVE_RU.get(target)
        if planet:
            semantic_lower = str(unit.get("semantic_key") or "").casefold()
            factor_lower = str(unit.get("factor_id") or "").casefold()
            if "firdar_minor" in semantic_lower or "firdar_minor" in factor_lower:
                return f"Подпериод жизни ({planet})"
            if "firdar_major" in semantic_lower or "firdar_major" in factor_lower:
                return f"Большой жизненный этап ({planet})"
            return f"Жизненный этап ({planet})"
        return None

    if event_class == "monthly_profection" or technique_horizon == "profection":
        prefix = "Главная тема месяца" if event_class == "monthly_profection" else "Главная тема года"
        if target_type == "house" and house_val is not None:
            return f"{prefix}: {house_val}-й дом"
        planet = PLANET_NOMINATIVE_RU.get(source) or PLANET_NOMINATIVE_RU.get(target)
        if planet:
            return f"{prefix}: {planet} в фокусе"
        return None

    if event_class in {"solar_return", "lunar_return"} and source not in PLANET_NOMINATIVE_RU and target not in PLANET_NOMINATIVE_RU:
        if target_type == "house" and house_val is not None:
            prefix = "Годовой акцент (Соляр)" if event_class == "solar_return" else "Акцент месяца (Лунар)"
            return f"{prefix}: {house_val}-й дом"
        return None

    return None


def build_today_convergence_event_title(unit: Mapping[str, Any]) -> str | None:
    # START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TITLES.build_today_convergence_event_title
    # purpose: Build one localized title from a normalized factor unit.
    # inputs: unit — snapshot factor unit with normalized source/target/aspect fields.
    # returns: safe human title, or None when the driver is not honest to describe.
    # side_effects: none.
    # emitted_logs: none.
    # error_behavior: malformed/non-mapping input returns None.
    # END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TITLES.build_today_convergence_event_title
    if not isinstance(unit, Mapping) or not _has_honest_driver(unit):
        return None

    native = _v3_native_title(unit)
    if native is not None:
        clean_title = sanitize_narrative_text(native)
    else:
        factor = dict(unit)
        # CanonicalUnit stores the family in technique_horizon; the title builder
        # accepts the older technique/technique_family names as well.
        factor.setdefault("technique", factor.get("technique_horizon"))
        factor.setdefault("technique_family", factor.get("technique_horizon"))
        human_title, _technical_title = build_event_title(factor)
        clean_title = sanitize_narrative_text(human_title)
    if clean_title is None or check_public_title_eligibility(clean_title) is not None:
        return None
    if clean_title.casefold() in {"планета", "планета планета", "жребий"}:
        return None
    return clean_title
# END_BLOCK: TITLE_PROJECTION


__all__ = ["build_today_convergence_event_title"]
