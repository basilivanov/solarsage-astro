# ############################################################################
# AI_HEADER: MODULE_LLM_RUSSIAN
# ROLE: Russian name mappings for planets, aspects, houses, spheres
# DEPENDENCIES: none (pure data)
# GRACE_ANCHORS: [PLANET_RU, ASPECT_RU, HOUSE_RU, SPHERE_RU, PLANET_FN]
# ############################################################################

# START_MODULE_CONTRACT: M-LLM-RUSSIAN
# purpose: Provide Russian translations for astrological entities.
# owns:
#   - apps/api/app/services/llm/russian.py
# inputs:
#   - planet/aspect/house/sphere names (str | int)
# outputs:
#   - Russian-localized strings
# dependencies:
#   - none (pure dict + pure function)
# invariants:
#   - dicts are frozen by convention (no mutation after import)
# failure_policy:
#   - _planet() returns the original string if not found
# END_MODULE_CONTRACT: M-LLM-RUSSIAN

# START_MODULE_MAP: M-LLM-RUSSIAN
# public_entrypoints:
#   - _PLANET_RU
#   - _ASPECT_RU
#   - _HOUSE_RU
#   - _SPHERE_RU
#   - _planet
#   - _planet_inst
#   - _aspect_prep
#   - _house_in_ru
# semantic_blocks: none
# owned_tests: none
# END_MODULE_MAP: M-LLM-RUSSIAN

_PLANET_RU: dict[str, str] = {
    "Sun": "Солнце", "Moon": "Луна",
    "Mercury": "Меркурий", "Venus": "Венера", "Mars": "Марс",
    "Jupiter": "Юпитер", "Saturn": "Сатурн",
    "Uranus": "Уран", "Neptune": "Нептун", "Pluto": "Плутон",
}

_PLANET_INSTRUMENTAL_RU: dict[str, str] = {
    "Sun": "Солнцем", "Moon": "Луной",
    "Mercury": "Меркурием", "Venus": "Венерой", "Mars": "Марсом",
    "Jupiter": "Юпитером", "Saturn": "Сатурном",
    "Uranus": "Ураном", "Neptune": "Нептуном", "Pluto": "Плутоном",
}

_ASPECT_RU: dict[str, str] = {
    "conjunction": "соединение", "opposition": "оппозиция",
    "trine": "трин", "square": "квадратура", "sextile": "секстиль",
}

_ASPECT_PREPOSITIONAL_RU: dict[str, str] = {
    "conjunction": "соединении", "opposition": "оппозиции",
    "trine": "трине", "square": "квадратуре", "sextile": "секстиле",
}

_SPHERE_RU: dict[str, str] = {
    "personal": "личная жизнь", "relationships": "отношения",
    "career": "карьера", "finance": "финансы",
    "health": "здоровье", "creativity": "творчество",
    "spirituality": "духовное развитие",
}

_HOUSE_RU: dict[int, str] = {
    1: "1 дом (личность)", 2: "2 дом (финансы)", 3: "3 дом (общение)",
    4: "4 дом (семья)", 5: "5 дом (творчество)", 6: "6 дом (здоровье)",
    7: "7 дом (партнёрство)", 8: "8 дом (трансформация)", 9: "9 дом (путешествия)",
    10: "10 дом (карьера)", 11: "11 дом (друзья)", 12: "12 дом (подсознание)",
}

_HOUSE_PREP_RU: dict[int, str] = {
    1: "в 1-м доме (личность)", 2: "во 2-м доме (финансы)", 3: "в 3-м доме (общение)",
    4: "в 4-м доме (семья)", 5: "в 5-м доме (творчество)", 6: "в 6-м доме (здоровье)",
    7: "в 7-м доме (партнёрство)", 8: "в 8-м доме (трансформация)", 9: "в 9-м доме (путешествия)",
    10: "в 10-м доме (карьера)", 11: "в 11-м доме (друзья)", 12: "в 12-м доме (подсознание)",
}


def _planet(s: str) -> str:
    """Translate planet name to Russian, or pass through if unknown."""
    return _PLANET_RU.get(s, s)


def _planet_inst(s: str) -> str:
    """Translate planet name to Russian instrumental case, or pass through."""
    return _PLANET_INSTRUMENTAL_RU.get(s, _planet(s))


def _aspect_prep(s: str) -> str:
    """Translate aspect name to Russian prepositional case, or pass through."""
    return _ASPECT_PREPOSITIONAL_RU.get(s, _ASPECT_RU.get(s, s))


def _house_in_ru(house: int | None) -> str:
    """Format house number with preposition and ordinal ending."""
    if house and house in _HOUSE_PREP_RU:
        return _HOUSE_PREP_RU[house]
    prep = "во" if house == 2 else "в"
    return f"{prep} {house}-м доме"
