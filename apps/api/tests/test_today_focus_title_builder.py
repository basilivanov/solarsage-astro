# ############################################################################
# AI_HEADER: MODULE_TESTS_TODAY_FOCUS_TITLE_BUILDER
# ROLE: Unit tests for M-FOCUS-TITLE-BUILDER (Slice C2).
# DEPENDENCIES: pytest, app.services.focus_title_builder
# ############################################################################

import pytest

from app.services.focus_title_builder import build_event_title, check_public_title_eligibility


def test_check_public_title_eligibility():
    """Verify check_public_title_eligibility logic and reason codes."""
    assert check_public_title_eligibility("") == "empty_title"
    assert check_public_title_eligibility("   ") == "empty_title"
    assert check_public_title_eligibility(None) == "empty_title"

    assert check_public_title_eligibility("Transit_Moon square Saturn") == "machine_key"
    assert check_public_title_eligibility("Moon sextile Natal_Mercury") == "machine_key"
    assert check_public_title_eligibility("Луна у твоего NECESSITY") == "machine_key"
    assert check_public_title_eligibility("Марс ANGULAR_PLANET Нептун") == "machine_key"

    assert check_public_title_eligibility("Марс напротив твоего Нептуна") is None
    assert check_public_title_eligibility("Луна в гармонии с твоим Ураном") is None



def test_aspect_title_phrasings_and_declensions():
    """Verify Russian aspect phrasings and instrumental case declensions."""
    # Opposition
    f_opp = {
        "factor_id": "sig:aspect:MARS:OPPOSITION:NEPTUNE",
        "source_key": "MARS",
        "target_key": "NEPTUNE",
        "target_type": "natal_planet",
        "aspect_type": "opposition",
    }
    human, tech = build_event_title(f_opp)
    assert human == "Марс напротив твоего Нептуном" or human == "Марс напротив твоего Нептуна"
    assert tech == "Марс оппозиция Нептун"

    # Square
    f_sq = {
        "factor_id": "sig:aspect:SUN:SQUARE:MOON",
        "source_key": "SUN",
        "target_key": "MOON",
        "target_type": "natal_planet",
        "aspect_type": "square",
    }
    human, tech = build_event_title(f_sq)
    assert human == "Солнце в напряжении с твоей Луной"
    assert tech == "Солнце квадратура Луна"

    # Trine
    f_trine = {
        "factor_id": "sig:aspect:VENUS:TRINE:JUPITER",
        "source_key": "VENUS",
        "target_key": "JUPITER",
        "target_type": "natal_planet",
        "aspect_type": "trine",
    }
    human, tech = build_event_title(f_trine)
    assert human == "Венера в гармонии с твоим Юпитером"
    assert tech == "Венера тригон Юпитер"

    # Conjunction (default neutral/mixed polarity -> активирует)
    f_conj = {
        "factor_id": "sig:aspect:MERCURY:CONJUNCTION:MARS",
        "source_key": "MERCURY",
        "target_key": "MARS",
        "target_type": "natal_planet",
        "aspect_type": "conjunction",
    }
    human, tech = build_event_title(f_conj)
    assert human == "Меркурий активирует твой Марс"
    assert tech == "Меркурий соединение Марс"


@pytest.mark.parametrize(
    ("source_key", "target_key", "target_type", "polarity", "expected_human", "expected_technical"),
    [
        ("SUN", "MARS", "natal_planet", "supportive", "Солнце усиливает твой Марс", "Солнце соединение Марс"),
        ("SUN", "MARS", "natal_planet", "tense", "Солнце обостряет твой Марс", "Солнце соединение Марс"),
        ("SUN", "MARS", "natal_planet", "mixed", "Солнце активирует твой Марс", "Солнце соединение Марс"),
        ("SUN", "MARS", "natal_planet", "neutral", "Солнце активирует твой Марс", "Солнце соединение Марс"),
        ("VENUS", "MOON", "natal_planet", "supportive", "Венера усиливает твою Луну", "Венера соединение Луна"),
        ("SATURN", "SUN", "natal_planet", "tense", "Сатурн обостряет твоё Солнце", "Сатурн соединение Солнце"),
        ("SUN", "ASC", "angle", "supportive", "Солнце усиливает твой Асцендент", "Солнце соединение ASC"),
        ("VENUS", "MARRIAGE", "lot", "supportive", "Венера усиливает твой жребий Брака", "Венера соединение Жребий Брака"),
        ("MARS", "FORTUNE", "lot", "tense", "Марс обостряет твой жребий Фортуны", "Марс соединение Жребий Фортуны"),
    ],
)
def test_conjunction_titles_reflect_polarity_and_accusative_targets(
    source_key: str,
    target_key: str,
    target_type: str,
    polarity: str,
    expected_human: str,
    expected_technical: str,
) -> None:
    human, tech = build_event_title(
        {
            "factor_id": f"sig:aspect:{source_key}:CONJUNCTION:{target_key}",
            "source_key": source_key,
            "target_key": target_key,
            "target_type": target_type,
            "aspect_type": "conjunction",
            "polarity": polarity,
        }
    )

    assert human == expected_human
    assert tech == expected_technical
    assert not any(bad in human for bad in ("сошёлся", "сошлась", "сошлось"))
    assert check_public_title_eligibility(human) is None


@pytest.mark.parametrize(
    ("aspect_type", "expected_human", "expected_technical"),
    [
        (
            "trine",
            "Венера в гармонии с твоим жребием Брака",
            "Венера тригон Жребий Брака",
        ),
        (
            "sextile",
            "Венера в гармонии с твоим жребием Брака",
            "Венера секстиль Жребий Брака",
        ),
        (
            "square",
            "Венера в напряжении с твоим жребием Брака",
            "Венера квадратура Жребий Брака",
        ),
        (
            "conjunction",
            "Венера активирует твой жребий Брака",
            "Венера соединение Жребий Брака",
        ),
        (
            "opposition",
            "Венера напротив твоего жребия Брака",
            "Венера оппозиция Жребий Брака",
        ),
    ],
)
def test_marriage_lot_aspect_titles_use_separate_case_forms(
    aspect_type: str,
    expected_human: str,
    expected_technical: str,
) -> None:
    human, technical = build_event_title(
        {
            "factor_id": f"sig:aspect:VENUS:{aspect_type.upper()}:MARRIAGE",
            "source_key": "VENUS",
            "target_key": "MARRIAGE",
            "target_type": "lot",
            "aspect_type": aspect_type,
        }
    )

    assert human == expected_human
    assert technical == expected_technical


def test_house_angle_lot_titles():
    """Verify house, angle, and lot titles without raw machine keys."""
    # House
    f_house = {
        "factor_id": "sig:house:MARS:10",
        "source_key": "MARS",
        "target_key": "10",
        "target_type": "house",
        "house": 10,
    }
    human, tech = build_event_title(f_house)
    assert human == "Марс в твоём 10-м доме"
    assert tech == "Марс в 10-м доме"

    # House 2 -> preposition "во"
    f_house_2 = {
        "factor_id": "sig:house:MARS:2",
        "source_key": "MARS",
        "target_key": "2",
        "target_type": "house",
        "house": 2,
    }
    human2, tech2 = build_event_title(f_house_2)
    assert human2 == "Марс в твоём 2-м доме"
    assert tech2 == "Марс во 2-м доме"

    # Angle
    f_angle = {
        "factor_id": "sig:angle:SUN:ASC",
        "source_key": "SUN",
        "target_key": "ASC",
        "target_type": "angle",
    }
    human, tech = build_event_title(f_angle)
    assert human == "Солнце у твоего Асцендента"

    # Lot
    f_lot = {
        "factor_id": "sig:lot:VENUS:FORTUNE",
        "source_key": "VENUS",
        "target_key": "FORTUNE",
        "target_type": "lot",
    }
    human, tech = build_event_title(f_lot)
    assert human == "Венера у Жребия Фортуны"


def test_slow_layer_titles():
    """Verify firdar, profection, and solar return title formatting."""
    f_firdar = {
        "factor_id": "act:firdar:sun",
        "source_key": "SUN",
        "technique_family": "firdar",
        "technique": "firdar",
    }
    human, tech = build_event_title(f_firdar)
    assert human == "Жизненный этап (Солнце)"
    assert tech == "Фирдар Солнце"

    f_firdar_major = {
        "factor_id": "act:firdar_major:sun",
        "semantic_key": "firdar_major:sun",
        "source_key": "SUN",
        "technique_family": "firdar",
        "technique": "firdar",
    }
    human_major, _ = build_event_title(f_firdar_major)
    assert human_major == "Большой жизненный этап (Солнце)"

    f_firdar_minor = {
        "factor_id": "act:firdar_minor:saturn",
        "semantic_key": "firdar_minor:saturn",
        "source_key": "SATURN",
        "technique_family": "firdar",
        "technique": "firdar",
    }
    human_minor, _ = build_event_title(f_firdar_minor)
    assert human_minor == "Подпериод жизни (Сатурн)"

    f_prof = {
        "factor_id": "act:profection:mars",
        "source_key": "MARS",
        "technique_family": "profection",
        "technique": "profection",
    }
    human, tech = build_event_title(f_prof)
    assert human == "Главная тема года: Марс в фокусе"
    assert tech == "Профекция Марс"

    f_monthly_prof = {
        "factor_id": "act:monthly_profection:venus",
        "source_key": "VENUS",
        "technique_family": "profection",
        "technique": "monthly_profection",
    }
    human_m, _ = build_event_title(f_monthly_prof)
    assert human_m == "Главная тема месяца: Венера в фокусе"


def test_return_angular_planet_titles_use_target_and_house():
    """Angular-planet return factors have no real source planet: title uses the target + house."""
    f_lunar = {
        "factor_id": "act:lunar_return__ANGULAR_PLANET__PLUTO__HOUSE_4",
        "source_key": "LUNAR",
        "target_key": "PLUTO",
        "target_type": "planet",
        "technique_family": "return",
        "technique": "lunar_return",
        "house": 4,
    }
    human, tech = build_event_title(f_lunar)
    assert human == "Акцент месяца (Лунар): Плутон"
    assert tech == "Лунар: Плутон на углу (4 дом)"
    assert "LUNAR" not in human and "LUNAR" not in tech

    f_solar = {
        "factor_id": "act:solar_return__ANGULAR_PLANET__PLUTO__HOUSE_10",
        "source_key": "SOLAR",
        "target_key": "PLUTO",
        "target_type": "planet",
        "technique_family": "return",
        "technique": "solar_return",
        "house": 10,
    }
    human, tech = build_event_title(f_solar)
    assert human == "Годовой акцент (Соляр): Плутон"
    assert tech == "Соляр: Плутон на углу (10 дом)"


def test_minor_aspect_labels_never_leak_machine_keys():
    """sesqui_quadrate / semi_sextile get Russian labels in both title forms."""
    f_sesqui = {
        "factor_id": "act:t2n__URANUS__SESQUI_QUADRATE__PLUTO",
        "source_key": "URANUS",
        "target_key": "PLUTO",
        "target_type": "planet",
        "aspect_type": "sesqui_quadrate",
    }
    human, tech = build_event_title(f_sesqui)
    assert human == "Уран в напряжении с твоим Плутоном"
    assert tech == "Уран полутораквадрат Плутон"
    assert "sesqui" not in tech.lower()

    f_semi = {
        "factor_id": "act:t2n__VENUS__SEMI_SEXTILE__PLUTO",
        "source_key": "VENUS",
        "target_key": "PLUTO",
        "target_type": "planet",
        "aspect_type": "semi_sextile",
    }
    human, tech = build_event_title(f_semi)
    assert human == "Венера в гармонии с твоим Плутоном"
    assert tech == "Венера полусекстиль Плутон"
    assert "semi" not in tech.lower()


@pytest.mark.parametrize(
    ("source_key", "target_key", "aspect_type", "expected_human", "expected_tech"),
    [
        (
            "Transit_Lilith",
            "Natal_Venus",
            "conjunction",
            "Лилит активирует твою Венеру",
            "Лилит соединение Венера",
        ),
        (
            "Selena",
            "Moon",
            "trine",
            "Селена в гармонии с твоей Луной",
            "Селена тригон Луна",
        ),
        (
            "Transit_NorthNode",
            "Natal_Mars",
            "sextile",
            "Северный узел в гармонии с твоим Марсом",
            "Северный узел секстиль Марс",
        ),
        (
            "Venus",
            "SouthNode",
            "conjunction",
            "Венера активирует твой Южный узел",
            "Венера соединение Южный узел",
        ),
        (
            "Moon",
            "Lilith",
            "opposition",
            "Луна напротив твоей Лилит",
            "Луна оппозиция Лилит",
        ),
        (
            "Transit_Mars",
            "Natal_Lilith",
            "square",
            "Марс в напряжении с твоей Лилит",
            "Марс квадратура Лилит",
        ),
        (
            "Moon",
            "Selena",
            "opposition",
            "Луна напротив твоей Селены",
            "Луна оппозиция Селена",
        ),
        (
            "Transit_Mars",
            "Natal_Selena",
            "conjunction",
            "Марс активирует твою Селену",
            "Марс соединение Селена",
        ),
        (
            "Transit_Moon",
            "Natal_NorthNode",
            "opposition",
            "Луна напротив твоего Северного узла",
            "Луна оппозиция Северный узел",
        ),
        (
            "Mars",
            "North_Node",
            "trine",
            "Марс в гармонии с твоим Северным узлом",
            "Марс тригон Северный узел",
        ),
        (
            "Transit_Sun",
            "Natal_South_Node",
            "opposition",
            "Солнце напротив твоего Южного узла",
            "Солнце оппозиция Южный узел",
        ),
    ],
)
def test_fictional_points_and_node_aliases_get_clean_russian_titles(
    source_key: str,
    target_key: str,
    aspect_type: str,
    expected_human: str,
    expected_tech: str,
) -> None:
    human, tech = build_event_title(
        {
            "factor_id": f"sig:aspect:{source_key}:{aspect_type.upper()}:{target_key}",
            "source_key": source_key,
            "target_key": target_key,
            "target_type": "natal_planet",
            "aspect_type": aspect_type,
        }
    )
    assert human == expected_human
    assert tech == expected_tech
    assert check_public_title_eligibility(human) is None


@pytest.mark.parametrize(
    ("source_key", "target_key", "aspect_type", "expected_human"),
    [
        ("MARS", "MOON", "opposition", "Марс напротив твоей Луны"),
        ("MARS", "MOON", "square", "Марс в напряжении с твоей Луной"),
        ("JUPITER", "MOON", "trine", "Юпитер в гармонии с твоей Луной"),
        ("SUN", "MOON", "conjunction", "Солнце активирует твою Луну"),
        ("SATURN", "VENUS", "opposition", "Сатурн напротив твоей Венеры"),
        ("SATURN", "VENUS", "quincunx", "Сатурн в напряжении с твоей Венерой"),
        ("SUN", "VENUS", "sextile", "Солнце в гармонии с твоей Венерой"),
        ("MOON", "VENUS", "conjunction", "Луна активирует твою Венеру"),
    ],
)
def test_feminine_target_planets_moon_and_venus_use_feminine_pronoun(
    source_key: str,
    target_key: str,
    aspect_type: str,
    expected_human: str,
) -> None:
    human, _tech = build_event_title(
        {
            "factor_id": f"sig:aspect:{source_key}:{aspect_type.upper()}:{target_key}",
            "source_key": source_key,
            "target_key": target_key,
            "target_type": "natal_planet",
            "aspect_type": aspect_type,
        }
    )
    assert human == expected_human
    assert "твоим " not in human
    assert "твоего " not in human
