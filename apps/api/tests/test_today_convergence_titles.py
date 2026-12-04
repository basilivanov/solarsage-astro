# ############################################################################
# AI_HEADER: TEST_TODAY-CONVERGENCE-TITLES — deterministic drilldown title coverage.
# ROLE: Verifies localization, prefix stripping, and honest null behavior for
#       snapshot factor-unit titles.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-TITLES
# purpose: Exercise the public title projection used by Today drilldown events.
# owns:
#   - apps/api/tests/test_today_convergence_titles.py
# inputs: normalized and raw-prefixed factor-unit mappings.
# outputs: localized title or null assertions.
# dependencies: app.services.today_convergence_titles.
# side_effects: none.
# emitted_logs: none.
# invariants: no technical prefixes or generic placeholders reach the title.
# failure_policy: pytest failure on leaked or fabricated driver labels.
# END_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-TITLES

from __future__ import annotations

import pytest

from app.services.today_convergence_titles import build_today_convergence_event_title


def test_aspect_title_localizes_and_strips_raw_prefixes() -> None:
    title = build_today_convergence_event_title(
        {
            "source_key": "Transit_MARS",
            "target_key": "Natal_NEPTUNE",
            "target_type": "natal_planet",
            "aspect_type": "opposition",
        }
    )

    assert title == "Марс напротив твоего Нептуна"
    assert "Transit_" not in title
    assert "Natal_" not in title


@pytest.mark.parametrize(
    ("aspect_type", "expected"),
    [
        ("trine", "Венера в гармонии с твоим жребием Брака"),
        ("opposition", "Венера напротив твоего жребия Брака"),
    ],
)
def test_marriage_lot_aspect_titles_keep_public_declension(
    aspect_type: str,
    expected: str,
) -> None:
    title = build_today_convergence_event_title(
        {
            "factor_id": f"sig:aspect:VENUS:{aspect_type.upper()}:MARRIAGE",
            "source_key": "VENUS",
            "target_key": "MARRIAGE",
            "target_type": "lot",
            "aspect_type": aspect_type,
        }
    )

    assert title == expected


def test_generic_activation_has_no_fabricated_title() -> None:
    assert build_today_convergence_event_title(
        {
            "source_key": "activation-evt-v1",
            "target_key": "",
            "target_type": "",
            "aspect_type": None,
        }
    ) is None


@pytest.mark.parametrize(
    ("target_key", "aspect_type", "expected"),
    [
        ("ASC", "trine", "Солнце в гармонии с твоим Асцендентом"),
        ("ASC", "opposition", "Солнце напротив твоего Асцендента"),
        ("MC", "trine", "Солнце в гармонии с твоим Меридианом"),
        ("IC", "trine", "Солнце в гармонии с твоим Надиром"),
        ("DESC", "trine", "Солнце в гармонии с твоим Десцендентом"),
        ("DSC", "trine", "Солнце в гармонии с твоим Десцендентом"),
    ],
)
def test_real_angle_aspect_units_get_localized_public_titles(
    target_key: str,
    aspect_type: str,
    expected: str,
) -> None:
    title = build_today_convergence_event_title(
        {
            "factor_id": f"sig:aspect:SUN:{aspect_type.upper()}:{target_key}",
            "source_key": "SUN",
            "target_key": target_key,
            "target_type": "angle",
            "aspect_type": aspect_type,
        }
    )

    assert title == expected


@pytest.mark.parametrize(
    ("source_key", "target_key", "aspect_type", "expected"),
    [
        ("LILITH", "VENUS", "conjunction", "Лилит активирует твою Венеру"),
        ("Transit_Lilith", "Natal_Mercury", "square", "Лилит в напряжении с твоим Меркурием"),
        ("SELENA", "MOON", "trine", "Селена в гармонии с твоей Луной"),
        ("Transit_NorthNode", "Natal_Mars", "sextile", "Северный узел в гармонии с твоим Марсом"),
        ("NORTH_NODE", "SUN", "opposition", "Северный узел напротив твоего Солнца"),
        ("Transit_SouthNode", "Natal_Venus", "conjunction", "Южный узел активирует твою Венеру"),
    ],
)
def test_fictional_points_and_nodes_produce_russian_titles(
    source_key: str,
    target_key: str,
    aspect_type: str,
    expected: str,
) -> None:
    title = build_today_convergence_event_title(
        {
            "source_key": source_key,
            "target_key": target_key,
            "target_type": "natal_planet",
            "aspect_type": aspect_type,
        }
    )

    assert title == expected
    assert "Transit_" not in title
    assert "Natal_" not in title


@pytest.mark.parametrize(
    ("unit", "expected"),
    [
        (
            {
                "event_class": "planetary_station",
                "source_key": "MERCURY",
                "target_key": "MERCURY",
                "target_type": "natal_planet",
                "station_direction": "retrograde",
            },
            "Меркурий разворачивается в ретроградное движение",
        ),
        (
            {
                "event_class": "planetary_station",
                "source_key": "SATURN",
                "target_key": "SATURN",
                "target_type": "natal_planet",
                "station_direction": "direct",
            },
            "Сатурн возвращается в прямое движение",
        ),
        (
            {
                "event_class": "eclipse_window",
                "source_key": "ECLIPSE",
                "target_key": "SUN",
                "target_type": "natal_planet",
                "eclipse_kind": "solar",
            },
            "Солнечное затмение на твоём Солнце",
        ),
        (
            {
                "event_class": "eclipse_window",
                "source_key": "ECLIPSE",
                "target_key": "MOON",
                "target_type": "natal_planet",
                "eclipse_kind": "lunar",
            },
            "Лунное затмение на твоей Луне",
        ),
        (
            {
                "event_class": "eclipse_window",
                "source_key": "ECLIPSE",
                "target_key": "10",
                "target_type": "house",
                "house": 10,
                "eclipse_kind": "solar",
            },
            "Солнечное затмение в твоём 10-м доме",
        ),
        (
            {
                "event_class": "figure_completion",
                "source_key": "Transit_MARS",
                "target_key": "SUN",
                "target_type": "natal_planet",
                "figure_name": "Большой трин",
            },
            "Транзитный Марс достраивает твой Большой трин",
        ),
        (
            {
                "event_class": "figure_completion",
                "source_key": "VENUS",
                "target_key": "MOON",
                "target_type": "natal_planet",
                "figure_name": "Парус",
            },
            "Транзитная Венера достраивает твой Парус",
        ),
        (
            {
                "event_class": "annual_profection",
                "technique_horizon": "profection",
                "target_key": "10",
                "target_type": "house",
                "profection_house": 10,
                "lord_of_year": "SUN",
            },
            "Главная тема года: 10-й дом",
        ),
        (
            {
                "event_class": "timelord_period_change",
                "technique_horizon": "firdar",
                "source_key": "JUPITER",
                "target_key": "JUPITER",
                "target_type": "natal_planet",
            },
            "Жизненный этап (Юпитер)",
        ),
        (
            {
                "event_class": "timelord_period_change",
                "technique_horizon": "firdar",
                "semantic_key": "firdar_major:sun",
                "source_key": "SUN",
                "target_key": "SUN",
                "target_type": "natal_planet",
            },
            "Большой жизненный этап (Солнце)",
        ),
        (
            {
                "event_class": "timelord_period_change",
                "technique_horizon": "firdar",
                "semantic_key": "firdar_minor:saturn",
                "source_key": "SATURN",
                "target_key": "SATURN",
                "target_type": "natal_planet",
            },
            "Подпериод жизни (Сатурн)",
        ),
        (
            {
                "event_class": "monthly_profection",
                "technique_horizon": "profection",
                "target_key": "5",
                "target_type": "house",
                "house": 5,
            },
            "Главная тема месяца: 5-й дом",
        ),
        (
            {
                "event_class": "solar_return",
                "technique_horizon": "return",
                "source_key": "SOLAR",
                "target_key": "7",
                "target_type": "house",
                "house": 7,
            },
            "Годовой акцент (Соляр): 7-й дом",
        ),
    ],
)
def test_v3_event_classes_produce_natural_russian_titles(unit: dict, expected: str) -> None:
    title = build_today_convergence_event_title(unit)
    assert title == expected


@pytest.mark.parametrize(
    ("source_key", "target_key", "polarity", "expected"),
    [
        ("SUN", "MARS", "supportive", "Солнце усиливает твой Марс"),
        ("SUN", "MARS", "tense", "Солнце обостряет твой Марс"),
        ("SUN", "MARS", "mixed", "Солнце активирует твой Марс"),
        ("SUN", "MARS", "neutral", "Солнце активирует твой Марс"),
        ("MOON", "JUPITER", None, "Луна активирует твой Юпитер"),
        ("VENUS", "SATURN", "supportive", "Венера усиливает твой Сатурн"),
        ("LILITH", "MARS", "tense", "Лилит обостряет твой Марс"),
        ("SELENA", "SUN", "supportive", "Селена усиливает твоё Солнце"),
        ("MERCURY", "LILITH", "mixed", "Меркурий активирует твою Лилит"),
        ("MARS", "JUPITER", "supportive", "Марс усиливает твой Юпитер"),
        ("JUPITER", "SUN", "neutral", "Юпитер активирует твоё Солнце"),
        ("SATURN", "MERCURY", "tense", "Сатурн обостряет твой Меркурий"),
        ("URANUS", "PLUTO", "tense", "Уран обостряет твой Плутон"),
        ("NEPTUNE", "MARS", "mixed", "Нептун активирует твой Марс"),
        ("PLUTO", "SATURN", "tense", "Плутон обостряет твой Сатурн"),
        ("NORTH_NODE", "JUPITER", "supportive", "Северный узел усиливает твой Юпитер"),
        ("SOUTH_NODE", "MARS", None, "Южный узел активирует твой Марс"),
    ],
)
def test_conjunction_titles_reflect_polarity_and_target_accusative(
    source_key: str,
    target_key: str,
    polarity: str | None,
    expected: str,
) -> None:
    unit: dict[str, object] = {
        "source_key": source_key,
        "target_key": target_key,
        "target_type": "natal_planet",
        "aspect_type": "conjunction",
    }
    if polarity is not None:
        unit["polarity"] = polarity
    title = build_today_convergence_event_title(unit)

    assert title == expected
    assert title is not None
    assert not any(bad in title for bad in ("сошёлся", "сошлась", "сошлось"))


@pytest.mark.parametrize(
    ("target_key", "target_type", "polarity", "expected"),
    [
        ("ASC", "angle", "supportive", "Солнце усиливает твой Асцендент"),
        ("ASC", "angle", "tense", "Солнце обостряет твой Асцендент"),
        ("MARRIAGE", "lot", "supportive", "Солнце усиливает твой жребий Брака"),
        ("FORTUNE", "lot", "tense", "Солнце обостряет твой жребий Фортуны"),
    ],
)
def test_conjunction_structural_targets_use_polarity_and_accusative(
    target_key: str,
    target_type: str,
    polarity: str,
    expected: str,
) -> None:
    title = build_today_convergence_event_title(
        {
            "factor_id": f"sig:aspect:SUN:CONJUNCTION:{target_key}",
            "source_key": "SUN",
            "target_key": target_key,
            "target_type": target_type,
            "aspect_type": "conjunction",
            "polarity": polarity,
        }
    )

    assert title == expected
