# ############################################################################
# AI_HEADER: TEST_TODAY-SPHERE-PAGE-SERVICE — static sphere page service gates.
# ROLE: Exercises deterministic sphere filtering, sphere-scoped natal facts,
#   bounded narrative validation, and profile/prompt cache reuse.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-TODAY-SPHERE-PAGE-SERVICE
# purpose: Validate the static sphere page service without network access.
# owns:
#   - apps/api/tests/test_today_sphere_page_service.py
# inputs: synthetic natal context, sidecar activation dictionaries, and an
#   isolated async database session.
# outputs: assertions for period identity, fact-pack capability boundaries,
#   narrative claim binding, and cache behavior.
# dependencies: TodaySpherePageService and conftest database fixtures.
# side_effects: isolated SQLite rows in the test database only.
# emitted_logs: none.
# invariants: no real LLM or SolarSage request is made; failure never creates a
#   null-content narrative cache row.
# failure_policy: pytest assertions fail closed on scope or cache drift.
# END_MODULE_CONTRACT: M-TEST-TODAY-SPHERE-PAGE-SERVICE

# START_MODULE_MAP: M-TEST-TODAY-SPHERE-PAGE-SERVICE
# public_entrypoints:
#   - test_fact_pack_is_sphere_scoped_and_honest_for_non_exact_time
#   - test_period_layer_filters_sorts_caps_and_uses_exact_techniques
#   - test_natal_generation_is_claim_bound_and_cached
#   - test_natal_failure_is_unavailable_without_null_cache_row
# semantic_blocks:
#   - FACT_PACK_GATES: deterministic natal projection and birth-time capability.
#   - PERIOD_GATES: sidecar technique/filter/title/date projection.
#   - NATAL_CACHE_GATES: one bounded call, validation, and cache identity.
# owned_tests:
#   - self
# END_MODULE_MAP: M-TEST-TODAY-SPHERE-PAGE-SERVICE

from __future__ import annotations

from datetime import date, time
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models import TodaySphereNatalNarrative, User, UserProfile
from app.schemas.natal import (
    NatalChartAspect,
    NatalChartHouse,
    NatalChartPlanet,
    NatalChartSpecialPoint,
    NatalContextData,
)
from app.schemas.today_sphere_page import TodaySpherePeriodItem
from app.services.natal_context_service import NatalContextService
from app.services.today_sphere_page_service import (
    TodaySpherePageService,
    _period_note,
    _period_synthesis,
    _period_title,
    _validate_natal_provider_response,
    build_sphere_natal_fact_pack,
    build_sphere_natal_prompt,
)


def _context() -> NatalContextData:
    return NatalContextData(
        planets=[
            NatalChartPlanet(
                name="SUN", sign="Leo", degree=10.0, house=10, retrograde=False, longitude=130.0
            ),
            NatalChartPlanet(
                name="MARS", sign="Aries", degree=2.0, house=6, retrograde=False, longitude=2.0
            ),
            NatalChartPlanet(
                name="JUPITER", sign="Taurus", degree=4.0, house=2, retrograde=False, longitude=34.0
            ),
            NatalChartPlanet(
                name="MERCURY", sign="Virgo", degree=20.0, house=3, retrograde=False, longitude=170.0
            ),
        ],
        houses=[
            NatalChartHouse(number=3, sign="Virgo", degree=0.0, longitude=150.0),
            NatalChartHouse(number=6, sign="Sagittarius", degree=0.0, longitude=240.0),
            NatalChartHouse(number=10, sign="Aries", degree=0.0, longitude=0.0),
        ],
        aspects=[
            NatalChartAspect(
                planet_a="SUN", planet_b="MERCURY", aspect_type="trine", orb=1.2, applying=True
            ),
            NatalChartAspect(
                planet_a="VENUS", planet_b="MOON", aspect_type="square", orb=2.0, applying=False
            ),
        ],
        special_points=[
            NatalChartSpecialPoint(
                name="North Node", sign="Aries", degree=1.0, longitude=1.0, house=10
            )
        ],
        sphere_scores={"work": 0.82, "money": 0.11},
        dominants=["SUN", "NEPTUNE"],
    )


def _profile(*, mode: str = "exact", bucket: str | None = None, onboarded: bool = True) -> UserProfile:
    return UserProfile(
        user_id=uuid4(),
        birthday=date(1990, 1, 2),
        birth_time=time(14, 30) if mode == "exact" else None,
        birth_time_bucket=(bucket or "day") if mode == "bucket" else None,
        birth_time_mode=mode,
        birth_lat=55.75,
        birth_lon=37.62,
        birth_tz="Europe/Moscow",
        gender="female",
        is_onboarded=onboarded,
    )


def test_fact_pack_is_sphere_scoped_and_honest_for_non_exact_time() -> None:
    exact = build_sphere_natal_fact_pack(_context(), "work", "exact")
    exact_ids = {fact["id"] for fact in exact["facts"]}
    assert "natal:planet:SUN" in exact_ids
    assert "natal:planet:MARS" in exact_ids
    assert "natal:planet:JUPITER" in exact_ids
    assert "natal:house:10" in exact_ids
    assert "natal:house:6" in exact_ids
    assert "natal:score:work" in exact_ids
    assert "natal:aspect:MERCURY-SUN" in exact_ids
    assert "natal:planet:MERCURY" not in exact_ids
    assert exact["housesAvailable"] is True
    assert exact["availableSpecialPoints"] == ["NORTH NODE"]

    bucket = build_sphere_natal_fact_pack(_context(), "work", "bucket")
    bucket_ids = {fact["id"] for fact in bucket["facts"]}
    assert not any(value.startswith("natal:house:") for value in bucket_ids)
    assert bucket["housesAvailable"] is False
    assert bucket["availableSpecialPoints"] == []
    assert all("house" not in fact for fact in bucket["facts"] if fact["kind"] == "planet")


# START_BLOCK: PERIOD_GATES
@pytest.mark.asyncio
async def test_period_layer_filters_sorts_caps_and_uses_exact_techniques() -> None:
    profile = _profile()

    class FakeClient:
        def __init__(self) -> None:
            self.kwargs = None

        async def get_activation_layer(self, **kwargs):
            self.kwargs = kwargs
            return {
                "activations": [
                    {
                        "technique": "firdar_major",
                        "target_type": "planet",
                        "target_key": "JUPITER",
                        "active_from": "2024-05-01",
                        "active_until": "2031-05-01",
                    },
                    {
                        "technique": "annual_profection",
                        "target_type": "house",
                        "target_key": "10",
                        "house": 10,
                        "active_from": "2025-10-30",
                        "active_until": "2026-10-29",
                    },
                    {
                        "technique": "firdar_minor",
                        "target_type": "planet",
                        "target_key": "VENUS",
                        "active_from": "2024-01-01",
                        "active_until": "2024-02-01",
                    },
                    {
                        "technique": "solar_return",
                        "target_type": "planet",
                        "target_key": "SUN",
                        "house": 10,
                        "active_from": "2025-01-01",
                        "active_until": "2026-01-01",
                    },
                    {
                        "technique": "firdar_major",
                        "target_type": "planet",
                        "target_key": "UNKNOWN_POINT",
                        "active_from": "2020-01-01",
                        "active_until": "2020-02-01",
                    },
                ]
            }

    client = FakeClient()
    with patch("app.services.today_sphere_page_service.get_solarsage_client", return_value=client):
        service = TodaySpherePageService(object())
        items, unavailable = await service._build_period_layer(profile, date(2026, 7, 31), "work")

    assert unavailable is False
    assert client.kwargs["techniques"] == [
        "annual_profection",
        "firdar_major",
        "firdar_minor",
        "solar_return",
    ]
    assert [item.active_until for item in items] == sorted(item.active_until for item in items)
    assert len(items) == 3
    assert items[0].title == "Годовой акцент (Соляр): Солнце"
    assert items[1].title == "Главная тема года (10-й дом)"
    assert items[2].title == "Большой жизненный этап (Юпитер)"
    assert "Тема текущего личного года" in items[0].note
    assert "от дня рождения до дня рождения" not in items[0].note
    assert "10-й дом" in items[0].note
    assert all(item.note for item in items)
    for item in items:
        combined = f"{item.title} {item.note}".casefold()
        assert "фирдар" not in combined
        assert "профекц" not in combined
        assert "внутри большого" not in combined
    synthesis = _period_synthesis("work", items, service.canon)
    assert synthesis is not None
    assert "В работе" in synthesis
    assert "3 периода" in synthesis
    assert "Юпитер" in synthesis
    assert "фирдар" not in synthesis.casefold()
    assert "профекц" not in synthesis.casefold()
    assert "собираются вокруг одной области" not in synthesis
    assert all(word not in item.title.casefold() for item in items for word in ("сегодня", "завтра"))


@pytest.mark.asyncio
async def test_period_layer_bucket_uses_control_times_without_1200_or_house_techniques() -> None:
    profile = _profile(mode="bucket", bucket="morning")

    class FakeClient:
        def __init__(self) -> None:
            self.calls: list[dict] = []

        async def get_activation_layer(self, **kwargs):
            self.calls.append(dict(kwargs))
            return {
                "activations": [
                    {
                        "technique": "firdar_major",
                        "target_type": "planet",
                        "target_key": "PLUTO",
                        "active_from": "2024-05-01",
                        "active_until": "2031-05-01",
                        "debug": {"is_day_birth": True},
                    },
                    {
                        "technique": "firdar_minor",
                        "target_type": "planet",
                        "target_key": "VENUS",
                        "active_from": "2024-01-01",
                        "active_until": "2024-02-01",
                        "debug": {"is_day_birth": True},
                    },
                ]
            }

    client = FakeClient()
    with patch("app.services.today_sphere_page_service.get_solarsage_client", return_value=client):
        service = TodaySpherePageService(object())
        items, unavailable = await service._build_period_layer(profile, date(2026, 7, 31), "work")

    assert unavailable is False
    assert [c["birth_time"] for c in client.calls] == ["06:00", "09:00", "11:59"]
    assert all(c["techniques"] == ["firdar_major", "firdar_minor"] for c in client.calls)
    assert len(items) == 1
    assert items[0].title == "Большой жизненный этап (Плутон)"


@pytest.mark.asyncio
async def test_period_layer_non_exact_returns_empty_when_sect_is_ambiguous() -> None:
    profile = _profile(mode="unknown")

    class FlippingSectClient:
        def __init__(self) -> None:
            self.calls: list[dict] = []

        async def get_activation_layer(self, **kwargs):
            self.calls.append(dict(kwargs))
            is_day = kwargs["birth_time"] not in {"00:00", "04:00", "23:59"}
            return {
                "activations": [
                    {
                        "technique": "firdar_major",
                        "target_type": "planet",
                        "target_key": "SUN" if is_day else "MOON",
                        "active_from": "2024-05-01",
                        "active_until": "2031-05-01",
                        "debug": {"is_day_birth": is_day},
                    }
                ]
            }

    client = FlippingSectClient()
    with patch("app.services.today_sphere_page_service.get_solarsage_client", return_value=client):
        service = TodaySpherePageService(object())
        items, unavailable = await service._build_period_layer(profile, date(2026, 7, 31), "work")

    assert items == []
    assert unavailable is False
    assert len(client.calls) == 7
    assert all(c["techniques"] == ["firdar_major", "firdar_minor"] for c in client.calls)


@pytest.mark.asyncio
async def test_period_layer_forwards_current_location_for_solar_return_when_complete() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.calls: list[dict] = []

        async def get_activation_layer(self, **kwargs):
            self.calls.append(dict(kwargs))
            return {
                "activations": [
                    {
                        "technique": "firdar_major",
                        "target_type": "planet",
                        "target_key": "SUN",
                        "active_from": "2024-05-01",
                        "active_until": "2031-05-01",
                        "debug": {"is_day_birth": True},
                    }
                ]
            }

    exact_profile = _profile(mode="exact")
    exact_profile.current_lat = 40.7128
    exact_profile.current_lon = -74.0060
    exact_profile.current_tz = "America/New_York"
    exact_client = FakeClient()
    with patch("app.services.today_sphere_page_service.get_solarsage_client", return_value=exact_client):
        await TodaySpherePageService(object())._build_period_layer(exact_profile, date(2026, 7, 31), "work")
    assert exact_client.calls[0]["target_tz"] == "America/New_York"
    assert exact_client.calls[0]["current_location"] == {
        "lat": 40.7128,
        "lon": -74.0060,
        "tz": "America/New_York",
    }

    bucket_profile = _profile(mode="bucket", bucket="morning")
    bucket_profile.current_lat = 40.7128
    bucket_profile.current_lon = -74.0060
    bucket_profile.current_tz = "America/New_York"
    bucket_client = FakeClient()
    with patch("app.services.today_sphere_page_service.get_solarsage_client", return_value=bucket_client):
        await TodaySpherePageService(object())._build_period_layer(bucket_profile, date(2026, 7, 31), "work")
    assert len(bucket_client.calls) == 3
    assert all(
        call["current_location"] == {"lat": 40.7128, "lon": -74.0060, "tz": "America/New_York"}
        for call in bucket_client.calls
    )

    partial_profile = _profile(mode="exact")
    partial_profile.current_lat = 40.7128
    partial_profile.current_lon = None
    partial_profile.current_tz = "America/New_York"
    partial_client = FakeClient()
    with patch("app.services.today_sphere_page_service.get_solarsage_client", return_value=partial_client):
        await TodaySpherePageService(object())._build_period_layer(partial_profile, date(2026, 7, 31), "work")
    assert partial_client.calls[0]["current_location"] is None

    absent_profile = _profile(mode="exact")
    absent_client = FakeClient()
    with patch("app.services.today_sphere_page_service.get_solarsage_client", return_value=absent_client):
        await TodaySpherePageService(object())._build_period_layer(absent_profile, date(2026, 7, 31), "work")
    assert absent_client.calls[0]["current_location"] is None


def test_period_copy_uses_human_titles_and_sphere_planet_specificity() -> None:
    assert _period_title("firdar_major", "planet", "SUN") == "Большой жизненный этап (Солнце)"
    assert _period_title("firdar_minor", "planet", "SATURN") == "Подпериод жизни (Сатурн)"
    assert _period_title("annual_profection", "planet", "MARS") == "Главная тема года (Марс)"
    assert _period_title("annual_profection", "house", "10") == "Главная тема года (10-й дом)"
    assert _period_title("solar_return", "planet", "SUN") == "Годовой акцент (Соляр): Солнце"
    assert _period_title("solar_return", "house", "2") == "Годовой акцент (Соляр): 2-й дом"

    minor_work_saturn = _period_note("work", "firdar_minor", "planet", "SATURN")
    minor_finance_saturn = _period_note("finance", "firdar_minor", "planet", "SATURN")
    assert minor_work_saturn != minor_finance_saturn
    for text in (minor_work_saturn, minor_finance_saturn):
        low = text.casefold()
        assert "подпериод жизни" in low
        assert "фирдар" not in low
        assert "внутри большого" not in low
        assert "поводы для разговора" not in low
        assert "дисциплина и границы" not in low

    solar_finance = _period_note("finance", "solar_return", "planet", "JUPITER", diagnostic_house=2)
    assert "Тема текущего личного года" in solar_finance
    assert "от дня рождения до дня рождения" not in solar_finance
    assert "2-й дом" in solar_finance
    assert "рост и расширение возможностей" not in solar_finance.casefold()

    work_house_10 = _period_note("work", "annual_profection", "house", "10")
    assert "твоей профессиональной роли" in work_house_10
    assert "вашей" not in work_house_10.casefold()

    house_2 = _period_note("finance", "annual_profection", "house", "2")
    house_8 = _period_note("finance", "annual_profection", "house", "8")
    assert house_2 != house_8
    assert "2-й дом" in house_2 and "доход" in house_2
    assert "8-й дом" in house_8 and "кредит" in house_8


def test_period_diagnostic_house_respects_birth_time_mode() -> None:
    service = TodaySpherePageService(object())
    raw_entries = [
        {
            "technique": "solar_return",
            "target_type": "planet",
            "target_key": "SUN",
            "house": 10,
            "active_from": "2026-01-01",
            "active_until": "2027-01-01",
        }
    ]
    exact = service._extract_period_candidates(
        raw_entries,
        "work",
        allowed_techniques=frozenset({"solar_return"}),
        allow_houses=True,
    )
    exact_note = next(iter(exact.values())).note
    assert "10-й дом" in exact_note

    non_exact = service._extract_period_candidates(
        raw_entries,
        "work",
        allowed_techniques=frozenset({"solar_return"}),
        allow_houses=False,
    )
    non_exact_note = next(iter(non_exact.values())).note
    assert "10-й дом" not in non_exact_note


def test_period_synthesis_russian_pluralization_and_length_cap() -> None:
    canon = TodaySpherePageService(object()).canon
    sample_items = [
        TodaySpherePeriodItem(
            id=f"p{idx}",
            technique=("firdar_major", "firdar_minor", "annual_profection", "solar_return", "firdar_minor")[idx],
            title=title,
            note="Пояснение.",
            active_from=date(2026, 1, 1 + idx),
            active_until=date(2026, 12, 31 - idx),
        )
        for idx, title in enumerate(
            [
                "Большой жизненный этап (Сатурн)",
                "Подпериод жизни (Венера)",
                "Главная тема года (10-й дом)",
                "Годовой акцент (Соляр): Солнце",
                "Подпериод жизни (Меркурий)",
            ]
        )
    ]

    syn_1 = _period_synthesis("work", sample_items[:1], canon)
    syn_2 = _period_synthesis("work", sample_items[:2], canon)
    syn_3 = _period_synthesis("work", sample_items[:3], canon)
    syn_4 = _period_synthesis("work", sample_items[:4], canon)
    syn_5 = _period_synthesis("work", sample_items, canon)

    assert syn_1 and "В работе сейчас идёт длинный этап Сатурна" in syn_1
    assert "(Сатурн)" not in syn_1
    assert syn_2 and "2 периода:" in syn_2 and "2 периодов" not in syn_2 and "Сатурн" in syn_2 and "Венера" in syn_2
    assert syn_3 and "3 периода:" in syn_3
    assert syn_4 and "4 периода:" in syn_4
    assert syn_5 and "5 периодов:" in syn_5 and "5 периода" not in syn_5
    for text in (syn_1, syn_2, syn_3, syn_4, syn_5):
        assert len(text) <= 600
        assert "фирдар" not in text.casefold()
        assert "собираются вокруг одной области" not in text.casefold()
    for syn in (syn_1, syn_2, syn_3, syn_4, syn_5):
        for item in sample_items:
            assert item.title not in syn

    minor_plus_one_annual = _period_synthesis("work", [sample_items[1], sample_items[2]], canon)
    assert minor_plus_one_annual is not None
    assert "несколько годовых" not in minor_plus_one_annual.casefold()
    assert "подпериод жизни и годовой поворот" in minor_plus_one_annual.casefold()

    two_annuals = _period_synthesis("work", [sample_items[2], sample_items[3]], canon)
    assert two_annuals is not None
    assert "несколько годовых ориентиров" in two_annuals.casefold()

    # House + planet of the same annual_profection cycle count as 1 unique cycle
    profection_house = TodaySpherePeriodItem(
        id="prof-house",
        technique="annual_profection",
        title="Главная тема года (10-й дом)",
        note="Пояснение про дом.",
        active_from=date(2026, 1, 1),
        active_until=date(2027, 1, 1),
    )
    profection_planet = TodaySpherePeriodItem(
        id="prof-planet",
        technique="annual_profection",
        title="Главная тема года (Солнце)",
        note="Пояснение про планету.",
        active_from=date(2026, 1, 1),
        active_until=date(2027, 1, 1),
    )
    syn_profection_pair = _period_synthesis("work", [profection_house, profection_planet], canon)
    assert syn_profection_pair is not None
    assert "годовой ориентир" in syn_profection_pair.casefold()
    assert "10-й дом" not in syn_profection_pair
    assert "2 периода" not in syn_profection_pair
    assert "несколько годовых" not in syn_profection_pair.casefold()

    syn_profection_plus_major = _period_synthesis(
        "work", [sample_items[0], profection_house, profection_planet], canon
    )
    assert syn_profection_plus_major is not None
    assert "2 периода:" in syn_profection_plus_major
    assert "3 периода" not in syn_profection_plus_major

    # Across spheres, identical active cycles yield distinct sphere/planet-grounded prose.
    sport_syn = _period_synthesis(
        "sport",
        [
            TodaySpherePeriodItem(
                id="sport-mars",
                technique="firdar_major",
                title="Большой жизненный этап (Марс)",
                note="Пояснение.",
                active_from=date(2025, 1, 1),
                active_until=date(2030, 1, 1),
            )
        ],
        canon,
    )
    finance_syn = _period_synthesis(
        "finance",
        [
            TodaySpherePeriodItem(
                id="fin-mars",
                technique="firdar_major",
                title="Большой жизненный этап (Марс)",
                note="Пояснение.",
                active_from=date(2025, 1, 1),
                active_until=date(2030, 1, 1),
            )
        ],
        canon,
    )
    assert sport_syn and "В спорте и телесном тонусе сейчас идёт длинный этап Марса" in sport_syn
    assert finance_syn and "В деньгах и финансах сейчас идёт длинный этап Марса" in finance_syn
    assert sport_syn != finance_syn


def test_period_house_rejects_boolean_values() -> None:
    service = TodaySpherePageService(object())
    raw_entries = [
        {
            "technique": "annual_profection",
            "target_type": "house",
            "target_key": True,
            "house": True,
            "active_from": "2026-01-01",
            "active_until": "2027-01-01",
        },
        {
            "technique": "solar_return",
            "target_type": "planet",
            "target_key": "SUN",
            "house": True,
            "active_from": "2026-01-01",
            "active_until": "2027-01-01",
        },
    ]
    sport = service._extract_period_candidates(
        raw_entries,
        "sport",
        allowed_techniques=frozenset({"annual_profection", "solar_return"}),
        allow_houses=True,
    )
    assert len(sport) == 1
    solar_item = next(iter(sport.values()))
    assert solar_item.technique == "solar_return"
    assert "1-й дом" not in solar_item.note


def test_sphere_natal_prompt_version_is_bumped() -> None:
    assert settings.today_sphere_natal_prompt_version == "sphere-natal-v2"
# END_BLOCK: PERIOD_GATES


def test_natal_special_point_validation_accepts_ru_alias_when_fact_is_available() -> None:
    content = _validate_natal_provider_response(
        {
            "paragraphs": [
                {
                    "text": "Хирон добавляет осторожность в работе.",
                    "sourceFactIds": ["natal:planet:SUN"],
                }
            ]
        },
        frozenset({"natal:planet:SUN"}),
        frozenset({"CHIRON"}),
    )

    assert content.paragraphs[0].source_fact_ids == ["natal:planet:SUN"]


def test_natal_claim_binding_handles_study_finance_sport_real_citations_and_false_positives() -> None:
    study_pack = build_sphere_natal_fact_pack(_context(), "study", "exact")
    study_ids = frozenset(fact["id"] for fact in study_pack["facts"])
    study_specials = frozenset(study_pack["availableSpecialPoints"])
    assert "natal:aspect:MERCURY-SUN" in study_ids
    assert "natal:planet:SUN" not in study_ids

    # Reversed aspect order, duplicated ids, aspect+counterpart planet, dominant, and
    # ordinary Russian word containing substring "селена" ("населена") must all bind cleanly.
    resolved = _validate_natal_provider_response(
        {
            "paragraphs": [
                {
                    "text": "Связь Меркурия и Солнца делает учёбу живой и прикладной.",
                    "sourceFactIds": ["natal:aspect:SUN-MERCURY", "natal:aspect:MERCURY-SUN"],
                },
                {
                    "text": "Меркурий и Юпитер поддерживают системный интерес.",
                    "sourceFactIds": ["natal:planet:SUN", "dominant:mercury"],
                },
                {
                    "text": "Полоса в карте густо населена деталями и идеями.",
                    "sourceFactIds": ["aspect:SUN:trine:MERCURY", "special_point:NORTH_NODE"],
                },
            ]
        },
        study_ids,
        study_specials,
        allow_houses=True,
    )
    assert resolved.paragraphs[0].source_fact_ids == ["natal:aspect:MERCURY-SUN"]
    assert resolved.paragraphs[1].source_fact_ids == [
        "natal:planet:MERCURY",
        "natal:aspect:MERCURY-SUN",
    ]
    assert resolved.paragraphs[2].source_fact_ids == ["natal:aspect:MERCURY-SUN"]

    # Sport & Finance with counterpart-planet / bare score citations.
    finance_ctx = NatalContextData(
        planets=[
            NatalChartPlanet(name="JUPITER", sign="Taurus", degree=4.0, house=2, retrograde=False, longitude=34.0),
            NatalChartPlanet(name="MARS", sign="Aries", degree=2.0, house=6, retrograde=False, longitude=2.0),
        ],
        houses=[
            NatalChartHouse(number=2, sign="Taurus", degree=0.0, longitude=30.0),
            NatalChartHouse(number=6, sign="Virgo", degree=0.0, longitude=150.0),
        ],
        aspects=[
            NatalChartAspect(planet_a="MARS", planet_b="SUN", aspect_type="sextile", orb=1.0, applying=True),
            NatalChartAspect(planet_a="JUPITER", planet_b="MOON", aspect_type="trine", orb=1.5, applying=False),
        ],
        special_points=[],
        sphere_scores={"finance": 0.74, "sport": 0.65},
        dominants=["JUPITER"],
    )
    finance_pack = build_sphere_natal_fact_pack(finance_ctx, "finance", "bucket")
    finance_ids = frozenset(fact["id"] for fact in finance_pack["facts"])
    assert "natal:planet:MOON" not in finance_ids
    assert "natal:aspect:JUPITER-MOON" in finance_ids
    finance_ok = _validate_natal_provider_response(
        {
            "paragraphs": [
                {
                    "text": "Юпитер помогает спокойно выстраивать личные ресурсы.",
                    "sourceFactIds": ["natal:planet:MOON", "natal:score"],
                }
            ]
        },
        finance_ids,
        frozenset(),
        allow_houses=False,
    )
    assert finance_ok.paragraphs[0].source_fact_ids == [
        "natal:score:finance",
        "natal:aspect:JUPITER-MOON",
    ]

    sport_pack = build_sphere_natal_fact_pack(finance_ctx, "sport", "unknown")
    sport_ids = frozenset(fact["id"] for fact in sport_pack["facts"])
    assert "natal:planet:SUN" not in sport_ids
    assert "natal:aspect:MARS-SUN" in sport_ids
    sport_ok = _validate_natal_provider_response(
        {
            "paragraphs": [
                {
                    "text": "Марс в живой связке даёт ровный телесный темп.",
                    "sourceFactIds": ["natal:planet:SUN", "natal:aspect:MARS-SUN"],
                }
            ]
        },
        sport_ids,
        frozenset(),
        allow_houses=False,
    )
    assert sport_ok.paragraphs[0].source_fact_ids == ["natal:aspect:MARS-SUN"]


@pytest.mark.parametrize(
    ("bad_ids", "text", "allow_houses"),
    [
        ([], "Меркурий помогает учиться.", True),
        (["natal:planet:PLUTO"], "Плутон меняет стиль учёбы.", True),
        (["natal:aspect:MERCURY-PLUTO"], "Меркурий и Плутон в аспекте.", True),
        (["natal:special_point:NORTH_NODE"], "Северный узел ведёт в учёбе.", True),
        (["natal:house:3"], "Меркурий поддерживает обучение.", False),
        (["natal:planet:ASC"], "Восходящий знак даёт инициативу.", False),
        (["natal:planet:FORTUNE"], "Меркурий усиливает навык.", False),
        (["natal:planet:MERCURY"], "Селена усиливает чуткость в учёбе.", True),
    ],
)
def test_natal_claim_binding_fails_closed_on_ungrounded_and_capability_violations(
    bad_ids: list[str],
    text: str,
    allow_houses: bool,
) -> None:
    study_pack = build_sphere_natal_fact_pack(_context(), "study", "exact" if allow_houses else "bucket")
    study_ids = frozenset(fact["id"] for fact in study_pack["facts"])
    study_specials = frozenset(study_pack["availableSpecialPoints"])

    with pytest.raises(ValueError, match="claim_binding"):
        _validate_natal_provider_response(
            {"paragraphs": [{"text": text, "sourceFactIds": bad_ids}]},
            study_ids,
            study_specials,
            allow_houses=allow_houses,
        )


@pytest.mark.parametrize(
    "text",
    [
        "Transit_Mars нельзя публиковать.",
        "Natal_Moon нельзя публиковать.",
        "Список M, Mars не является описанием.",
        "Natal, Planet, Moon — служебный вывод.",
    ],
)
def test_natal_provider_machine_driver_text_is_rejected(text: str) -> None:
    with pytest.raises(ValueError, match="schema_invalid"):
        _validate_natal_provider_response(
            {
                "paragraphs": [
                    {
                        "text": text,
                        "sourceFactIds": ["natal:planet:SUN"],
                    }
                ]
            },
            frozenset({"natal:planet:SUN"}),
            frozenset(),
        )


@pytest.mark.parametrize(
    "text",
    [
        "В prefixes у знака Козерога есть шаблонный остаток.",
        "В знак Страсти со Сагитария попал старый шаблон.",
        "Четвёртая часть домов не должна быть видна пользователю.",
    ],
)
def test_natal_template_residue_is_rejected(text: str) -> None:
    with pytest.raises(ValueError, match="schema_invalid"):
        _validate_natal_provider_response(
            {
                "paragraphs": [
                    {
                        "text": text,
                        "sourceFactIds": ["natal:planet:SUN"],
                    }
                ]
            },
            frozenset({"natal:planet:SUN"}),
            frozenset(),
        )


def test_natal_template_typo_is_repaired_before_publish() -> None:
    content = _validate_natal_provider_response(
        {
            "paragraphs": [
                {
                    "text": "Сатурн помогает быть ответственой за свои решения.",
                    "sourceFactIds": ["natal:planet:SUN"],
                }
            ]
        },
        frozenset({"natal:planet:SUN"}),
        frozenset(),
    )
    assert "ответственной" in content.paragraphs[0].text


# START_BLOCK: NATAL_CACHE_GATES
@pytest.mark.asyncio
async def test_natal_generation_is_claim_bound_and_cached(db_session: AsyncSession) -> None:
    user = User(tg_user_id=uuid4().int % 2_000_000_000)
    profile = _profile()
    profile.user_id = user.id
    user.profile = profile
    db_session.add(user)
    await db_session.commit()

    class FakeLLM:
        def __init__(self) -> None:
            self.calls = 0
            self.prompts: list[str] = []

        async def generate(self, prompt: str, *, max_output_tokens: int, timeout_seconds: float):
            self.calls += 1
            self.prompts.append(prompt)
            assert max_output_tokens == 700
            assert timeout_seconds == 45.0
            return {
                "paragraphs": [
                    {
                        "text": "Солнце в карте поддерживает ясную роль в работе.",
                        "sourceFactIds": ["natal:planet:SUN"],
                    }
                ]
            }

    llm = FakeLLM()
    context_service = AsyncMock()
    context_service.return_value = _context()
    profile_hash = NatalContextService.compute_profile_hash(profile)
    with patch(
        "app.services.today_sphere_page_service.NatalContextService.get_or_build_natal_context",
        context_service,
    ):
        service = TodaySpherePageService(db_session, llm=llm)
        first = await service._build_natal_layer(user.id, profile, "work", "exact", profile_hash)
        second = await service._build_natal_layer(user.id, profile, "work", "exact", profile_hash)

    assert first.state == second.state == "ready"
    assert first.paragraphs and first.paragraphs[0].source_fact_ids == ["natal:planet:SUN"]
    assert llm.calls == 1
    assert "top_signals" not in llm.prompts[0]
    assert "Работа" in llm.prompts[0]
    assert "natal:planet:SUN" in llm.prompts[0]
    assert "natal:planet:MERCURY" not in llm.prompts[0]
    assert await db_session.scalar(select(func.count()).select_from(TodaySphereNatalNarrative)) == 1
    assert context_service.await_count == 1


def test_sphere_natal_prompt_names_sphere_and_bans_jargon() -> None:
    pack = build_sphere_natal_fact_pack(_context(), "finance", "exact")
    prompt = build_sphere_natal_prompt(pack, "finance", "sphere-natal-v1")
    assert "«Финансы» (finance)" in prompt
    assert "фирдар" in prompt
    assert "профекция" in prompt
    assert "дисциплина и границы" in prompt
    assert "рост и расширение возможностей" in prompt
    assert "housesAvailable=false" in prompt


@pytest.mark.asyncio
async def test_natal_failure_is_unavailable_without_null_cache_row(db_session: AsyncSession) -> None:
    user = User(tg_user_id=uuid4().int % 2_000_000_000)
    profile = _profile()
    profile.user_id = user.id
    user.profile = profile
    db_session.add(user)
    await db_session.commit()

    class BadLLM:
        async def generate(self, prompt: str, *, max_output_tokens: int, timeout_seconds: float):
            return {
                "paragraphs": [
                    {
                        "text": "Сегодня появится неподтверждённый вывод.",
                        "sourceFactIds": ["natal:planet:SUN"],
                    }
                ]
            }

    profile_hash = NatalContextService.compute_profile_hash(profile)
    with patch(
        "app.services.today_sphere_page_service.NatalContextService.get_or_build_natal_context",
        AsyncMock(return_value=_context()),
    ):
        result = await TodaySpherePageService(db_session, llm=BadLLM())._build_natal_layer(
            user.id, profile, "work", "exact", profile_hash
        )

    assert result.state == "unavailable"
    assert result.paragraphs is None
    assert await db_session.scalar(select(func.count()).select_from(TodaySphereNatalNarrative)) == 0


@pytest.mark.parametrize(
    "text",
    [
        "Солнце в 10-м доме усиливает амбиции в работе.",
        "Асцендент задаёт прямой тон в рабочих делах.",
        "Жребий удачи подсвечивает рабочие возможности.",
        "Лот Фортуны поддерживает инициативу.",
    ],
)
def test_natal_provider_rejects_house_angle_lot_when_allow_houses_false(text: str) -> None:
    with pytest.raises(ValueError, match="capability_violation"):
        _validate_natal_provider_response(
            {
                "paragraphs": [
                    {
                        "text": text,
                        "sourceFactIds": ["natal:planet:SUN"],
                    }
                ]
            },
            frozenset({"natal:planet:SUN"}),
            frozenset(),
            allow_houses=False,
        )


def test_natal_provider_allows_everyday_home_adjective_when_allow_houses_false() -> None:
    content = _validate_natal_provider_response(
        {
            "paragraphs": [
                {
                    "text": "Луна поддерживает уют в домашней обстановке.",
                    "sourceFactIds": ["natal:planet:SUN"],
                }
            ]
        },
        frozenset({"natal:planet:SUN"}),
        frozenset(),
        allow_houses=False,
    )
    assert "домашней" in content.paragraphs[0].text


@pytest.mark.parametrize(
    "text",
    [
        "Годовая профекция подсвечивает эту сферу.",
        "Большой фирдар делает упор на дисциплину.",
    ],
)
def test_natal_provider_always_rejects_forbidden_jargon(text: str) -> None:
    for allow_houses in (True, False):
        with pytest.raises(ValueError, match="schema_invalid"):
            _validate_natal_provider_response(
                {
                    "paragraphs": [
                        {
                            "text": text,
                            "sourceFactIds": ["natal:planet:SUN"],
                        }
                    ]
                },
                frozenset({"natal:planet:SUN"}),
                frozenset(),
                allow_houses=allow_houses,
            )


@pytest.mark.asyncio
async def test_natal_cache_revalidates_jargon_and_non_exact_capabilities(
    db_session: AsyncSession,
) -> None:
    user = User(tg_user_id=uuid4().int % 2_000_000_000)
    bucket_profile = _profile(mode="bucket", bucket="day")
    bucket_profile.user_id = user.id
    user.profile = bucket_profile
    db_session.add(user)
    await db_session.commit()
    user_id = user.id

    profile_hash = NatalContextService.compute_profile_hash(bucket_profile)
    prompt_version = settings.today_sphere_natal_prompt_version

    # Seed a stale cached row containing a house claim in bucket mode and jargon.
    stale_row = TodaySphereNatalNarrative(
        user_id=user_id,
        profile_hash=profile_hash,
        sphere_key="work",
        prompt_version=prompt_version,
        content_json={
            "paragraphs": [
                {
                    "text": "Солнце в 10-м доме и профекция ведут дела.",
                    "sourceFactIds": ["natal:planet:SUN"],
                }
            ]
        },
    )
    db_session.add(stale_row)
    await db_session.commit()

    class ValidBucketLLM:
        def __init__(self) -> None:
            self.calls = 0

        async def generate(self, prompt: str, *, max_output_tokens: int, timeout_seconds: float):
            self.calls += 1
            return {
                "paragraphs": [
                    {
                        "text": "Солнце в карте даёт стремление проявлять авторство в работе.",
                        "sourceFactIds": ["natal:planet:SUN"],
                    }
                ]
            }

    llm = ValidBucketLLM()
    with patch(
        "app.services.today_sphere_page_service.NatalContextService.get_or_build_natal_context",
        AsyncMock(return_value=_context()),
    ):
        service = TodaySpherePageService(db_session, llm=llm)
        assert (
            await service._load_cached_natal(
                user_id, profile_hash, "work", prompt_version, allow_houses=False
            )
            is None
        )
        result = await service._build_natal_layer(
            user_id, bucket_profile, "work", "bucket", profile_hash
        )

    assert llm.calls == 1
    assert result.state == "ready"
    assert result.paragraphs is not None
    assert "авторство" in result.paragraphs[0].text

    # Seed a cached jargon row in exact mode: it must also be rejected before delivery.
    exact_hash = "e" * 64
    jargon_row = TodaySphereNatalNarrative(
        user_id=user_id,
        profile_hash=exact_hash,
        sphere_key="finance",
        prompt_version=prompt_version,
        content_json={
            "paragraphs": [
                {
                    "text": "Большой фирдар задаёт ровный тон в финансах.",
                    "sourceFactIds": ["natal:planet:SUN"],
                }
            ]
        },
    )
    db_session.add(jargon_row)
    await db_session.commit()
    assert (
        await TodaySpherePageService(db_session)._load_cached_natal(
            user_id, exact_hash, "finance", prompt_version, allow_houses=True
        )
        is None
    )
# END_BLOCK: NATAL_CACHE_GATES
