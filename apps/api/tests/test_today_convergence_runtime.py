# ############################################################################
# AI_HEADER: TEST_TODAY-CONVERGENCE-RUNTIME — runtime calculation boundary tests.
# ROLE: Proves strict profile validation, one activation-grid call, typed stage
#       composition, ephemeris lineage, and immutable built/unavailable results.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-RUNTIME
# purpose: Validate the pure runtime boundary between a profile, sidecar grid,
#   robust facts, and the accepted canonical convergence pipeline.
# owns:
#   - apps/api/tests/test_today_convergence_runtime.py
# inputs: Direct profile-like values, typed synthetic activation-grid samples,
#   and injected network clients.
# outputs: pytest assertions for deterministic built/unavailable results and
#   exact artifact propagation.
# dependencies: today_convergence_runtime and its accepted resolver/client/facts/pipeline stages.
# side_effects: none; network is always replaced by an injected fake client.
# emitted_logs: none.
# invariants: one ordered sidecar request, no fallback/retry, safe failure tokens,
#   frozen result records, and no health/artifact fallback path.
# failure_policy: unexpected programming errors propagate; typed boundary errors
#   become the declared unavailable stage.
# END_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-RUNTIME

# START_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-RUNTIME
# public_entrypoints:
#   - pytest test functions
# semantic_blocks:
#   - HAPPY_PATH: exact, bucket, unknown grids and built record preservation.
#   - PROFILE_BOUNDARY: dates, coordinates, zones, mode state, and locations.
#   - FAILURE_BOUNDARY: transport, facts, pipeline, and unexpected errors.
#   - IMMUTABILITY: frozen records, exact forwarding, and source guards.
# owned_tests:
#   - self
# END_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-RUNTIME

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import date, datetime, time, timedelta
from math import nan
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

import app.clients.solarsage_client as client_module
from app.clients.solarsage_client import ActivationGridSample, SolarSageClient, SolarSageClientError
from app.core.versions import ACTIVATION_LAYER_VERSION, CALCULATION_VERSION
from app.schemas.activation import ActivationLayer
from app.services import today_convergence_runtime as runtime_module
from app.services.today_birth_time import BirthTimeResolution
from app.services.today_birth_time_facts import BirthTimeFactsAudit, BirthTimeFactsResult, TodayBirthTimeFactsError
from app.services.today_convergence_canon import load_today_convergence_canon
from app.services.today_convergence_ledger import build_canonical_ledger
from app.services.today_convergence_pipeline import CanonicalPipelineUnavailable
from app.services.today_convergence_units import ExclusionReason, RawPhysicalFact
from app.services.today_convergence_runtime import (
    CANONICAL_TARGET_TIME,
    TodayConvergenceCalculationBuilt,
    TodayConvergenceCalculationUnavailable,
    calculate_today_convergence,
)


TARGET_DATE = date(2026, 7, 31)
CANON = load_today_convergence_canon()
EPHEMERIS_ARTIFACT_ID = "swieph-test-artifact"


def profile(**overrides):
    values = {
        "birthday": date(1990, 1, 15),
        "birth_time": time(14, 30),
        "birth_time_mode": "exact",
        "birth_time_bucket": None,
        "birth_lat": 55.75,
        "birth_lon": 37.61,
        "birth_tz": "UTC",
        "current_lat": 55.76,
        "current_lon": 37.62,
        "current_tz": "Europe/Moscow",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def empty_layer(target_tz: str = "Europe/Moscow") -> ActivationLayer:
    return ActivationLayer(
        calculation_version=CALCULATION_VERSION,
        activation_layer_version=ACTIVATION_LAYER_VERSION,
        target_date=TARGET_DATE.isoformat(),
        target_time=CANONICAL_TARGET_TIME,
        target_tz=target_tz,
        house_system="PLACIDUS",
        activations=[],
        by_planet={},
        by_house={},
        by_lot={},
        by_angle={},
    )


class FakeGridClient:
    def __init__(self, error: BaseException | None = None):
        self.calls: list[dict] = []
        self.error = error

    async def get_activation_layer_grid(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        batch_type = getattr(client_module, "ActivationGridBatch", None)
        assert batch_type is not None
        return batch_type(
            calculation_version=CALCULATION_VERSION,
            activation_layer_version=ACTIVATION_LAYER_VERSION,
            ephemeris_artifact_id=EPHEMERIS_ARTIFACT_ID,
            samples=tuple(
                ActivationGridSample(birth_time=birth_time, activation_layer=empty_layer(kwargs["target_tz"]))
                for birth_time in kwargs["birth_times"]
            ),
        )


def assert_safe_unavailable(result, stage: str) -> None:
    assert isinstance(result, TodayConvergenceCalculationUnavailable)
    assert result.state == "unavailable"
    assert result.failure_stage == stage
    assert result.failure_reason.startswith("today_convergence_runtime:")
    assert "1990" not in result.failure_reason
    assert "55.75" not in result.failure_reason


# START_BLOCK: HAPPY_PATH
@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "birth_time", "bucket", "expected_controls"),
    [
        ("exact", time(14, 30), None, ("14:30",)),
        ("bucket", None, "morning", ("06:00", "09:00", "11:59")),
        ("unknown", None, None, ("00:00", "04:00", "08:00", "12:00", "16:00", "20:00", "23:59")),
    ],
)
async def test_modes_make_one_exact_grid_call_and_built_result(
    mode: str,
    birth_time: time | None,
    bucket: str | None,
    expected_controls: tuple[str, ...],
) -> None:
    client = FakeGridClient()
    result = await calculate_today_convergence(
        profile(birth_time_mode=mode, birth_time=birth_time, birth_time_bucket=bucket),
        TARGET_DATE,
        client=client,
    )

    assert isinstance(result, TodayConvergenceCalculationBuilt)
    assert result.state == "quiet_day"
    assert result.target_date == TARGET_DATE
    assert result.target_timezone == "Europe/Moscow"
    assert result.target_time == "12:00"
    assert result.birth_time.control_times == expected_controls
    assert result.calculation_version == CALCULATION_VERSION
    assert result.activation_layer_version == ACTIVATION_LAYER_VERSION
    assert result.ephemeris_artifact_id == EPHEMERIS_ARTIFACT_ID
    assert result.facts_audit.input_sample_count == len(expected_controls)
    assert result.pipeline.state == result.state
    with pytest.raises(FrozenInstanceError):
        result.state = "convergence_today"  # type: ignore[misc]
    assert len(client.calls) == 1
    assert client.calls[0] == {
        "birth_date": "1990-01-15",
        "birth_times": expected_controls,
        "birth_lat": 55.75,
        "birth_lon": 37.61,
        "birth_tz": "UTC",
        "target_date": "2026-07-31",
        "target_time": "12:00",
        "target_tz": "Europe/Moscow",
        "house_system": "PLACIDUS",
        "techniques": None,
        "current_location": {"lat": 55.76, "lon": 37.62, "tz": "Europe/Moscow"},
    }


@pytest.mark.asyncio
async def test_target_timezone_priority_and_partial_current_location() -> None:
    client = FakeGridClient()
    result = await calculate_today_convergence(
        profile(current_tz=None, current_lat=None, current_lon=None), TARGET_DATE, client=client
    )
    assert isinstance(result, TodayConvergenceCalculationBuilt)
    assert result.target_timezone == "UTC"
    assert client.calls[0]["current_location"] is None


@pytest.mark.asyncio
async def test_identical_inputs_with_fresh_clients_produce_equal_records() -> None:
    first = await calculate_today_convergence(profile(), TARGET_DATE, client=FakeGridClient())
    second = await calculate_today_convergence(profile(), TARGET_DATE, client=FakeGridClient())

    assert first == second


@pytest.mark.asyncio
async def test_default_client_is_resolved_once(monkeypatch) -> None:
    client = FakeGridClient()
    resolutions: list[object] = []

    def resolve_client():
        resolutions.append(object())
        return client

    monkeypatch.setattr(runtime_module, "get_solarsage_client", resolve_client)
    result = await calculate_today_convergence(profile(), TARGET_DATE)

    assert isinstance(result, TodayConvergenceCalculationBuilt)
    assert len(resolutions) == 1
    assert len(client.calls) == 1


@pytest.mark.asyncio
async def test_resolution_and_returned_samples_are_forwarded_to_accepted_stages(monkeypatch) -> None:
    client = FakeGridClient()
    seen: dict[str, object] = {}
    real_resolution = runtime_module.resolve_profile_birth_time(profile(), CANON)
    real_pipeline = runtime_module.run_canonical_today_pipeline
    real_facts = BirthTimeFactsResult(
        facts=(),
        audit=BirthTimeFactsAudit(input_sample_count=1, input_activation_count=0, published_fact_count=0, excluded_by_reason=()),
    )

    def fake_resolve(value, canon=None):
        seen["profile"] = value
        seen["canon"] = canon
        return real_resolution

    def fake_facts(resolution, samples):
        seen["resolution"] = resolution
        seen["samples"] = samples
        return real_facts

    def fake_pipeline(facts, target_date, timezone_name, delta_keys):
        seen["facts"] = facts
        seen["target_date"] = target_date
        seen["timezone"] = timezone_name
        seen["delta_keys"] = delta_keys
        return real_pipeline(facts, target_date, timezone_name, delta_keys, CANON)

    monkeypatch.setattr(runtime_module, "resolve_profile_birth_time", fake_resolve)
    monkeypatch.setattr(runtime_module, "build_birth_time_facts", fake_facts)
    monkeypatch.setattr(runtime_module, "run_canonical_today_pipeline", fake_pipeline)
    delta_keys = ("exact-semantic-key",)

    result = await calculate_today_convergence(profile(), TARGET_DATE, delta_trigger_semantic_keys=delta_keys, client=client)

    assert isinstance(result, TodayConvergenceCalculationBuilt)
    assert seen["resolution"] is real_resolution
    assert seen["samples"] == tuple(
        ActivationGridSample(birth_time=item, activation_layer=empty_layer("Europe/Moscow"))
        for item in ("14:30",)
    )
    assert seen["facts"] is real_facts.facts
    assert seen["delta_keys"] is delta_keys


# END_BLOCK: HAPPY_PATH


# START_BLOCK: PROFILE_BOUNDARY
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mutation",
    [
        lambda value: value.pop("birthday"),
        lambda value: value.update(birthday=datetime(1990, 1, 15)),
        lambda value: value.update(birth_lat=True),
        lambda value: value.update(birth_lon=nan),
        lambda value: value.update(birth_lat=91.0),
        lambda value: value.update(birth_lon=181.0),
        lambda value: value.update(birth_tz=None),
        lambda value: value.update(birth_tz="Not/AZone"),
        lambda value: value.update(current_tz="Not/AZone"),
        lambda value: value.update(birth_time_mode="bucket", birth_time=None, birth_time_bucket=None),
        lambda value: value.update(birth_time_mode="unknown", birth_time=None, birth_time_bucket="morning"),
    ],
)
async def test_profile_boundary_failures_are_typed_and_do_not_call_sidecar(mutation) -> None:
    values = vars(profile()).copy()
    mutation(values)
    client = FakeGridClient()
    result = await calculate_today_convergence(SimpleNamespace(**values), TARGET_DATE, client=client)

    assert_safe_unavailable(result, "profile")
    assert result.target_timezone is None
    assert result.birth_time is None
    assert result.facts_audit is None
    assert result.pipeline is None
    assert client.calls == []


@pytest.mark.asyncio
async def test_missing_profile_attribute_and_invalid_target_date_fail_closed() -> None:
    client = FakeGridClient()
    values = vars(profile()).copy()
    values.pop("birth_time_mode")
    missing = await calculate_today_convergence(SimpleNamespace(**values), TARGET_DATE, client=client)
    assert_safe_unavailable(missing, "profile")
    assert client.calls == []

    invalid_date = await calculate_today_convergence(profile(), datetime(2026, 7, 31), client=client)  # type: ignore[arg-type]
    assert_safe_unavailable(invalid_date, "profile")
    assert client.calls == []


@pytest.mark.asyncio
async def test_complete_current_location_is_validated_but_partial_location_is_omitted() -> None:
    invalid = await calculate_today_convergence(
        profile(current_lat=55.0, current_lon=37.0, current_tz="Not/AZone"), TARGET_DATE, client=FakeGridClient()
    )
    assert_safe_unavailable(invalid, "profile")

    client = FakeGridClient()
    result = await calculate_today_convergence(
        profile(current_lat=55.0, current_lon=None, current_tz=None), TARGET_DATE, client=client
    )
    assert isinstance(result, TodayConvergenceCalculationBuilt)
    assert client.calls[0]["current_location"] is None


# END_BLOCK: PROFILE_BOUNDARY


# START_BLOCK: FAILURE_BOUNDARY
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        SolarSageClientError("secret sidecar body"),
        httpx.TimeoutException("secret timeout"),
        httpx.HTTPStatusError(
            "secret status",
            request=httpx.Request("POST", "https://sidecar.invalid"),
            response=httpx.Response(500, request=httpx.Request("POST", "https://sidecar.invalid")),
        ),
    ],
)
async def test_expected_sidecar_errors_map_to_safe_activation_grid_failure(error) -> None:
    result = await calculate_today_convergence(profile(), TARGET_DATE, client=FakeGridClient(error))
    assert_safe_unavailable(result, "activation_grid")
    assert result.target_timezone == "Europe/Moscow"
    assert result.birth_time is not None
    assert result.facts_audit is None
    assert result.pipeline is None
    assert "secret" not in result.failure_reason


@pytest.mark.asyncio
async def test_malformed_artifact_stops_before_facts_and_pipeline(monkeypatch) -> None:
    def unexpected_facts(*_args):
        raise AssertionError("malformed artifact must not reach facts")

    monkeypatch.setattr(runtime_module, "build_birth_time_facts", unexpected_facts)
    result = await calculate_today_convergence(
        profile(),
        TARGET_DATE,
        client=FakeGridClient(
            SolarSageClientError("solarsage_client:activation_grid:ephemeris_artifact_id")
        ),
    )

    assert_safe_unavailable(result, "activation_grid")
    assert result.facts_audit is None
    assert result.pipeline is None


@pytest.mark.asyncio
async def test_unexpected_sidecar_programming_error_propagates() -> None:
    with pytest.raises(RuntimeError, match="programmer bug"):
        await calculate_today_convergence(profile(), TARGET_DATE, client=FakeGridClient(RuntimeError("programmer bug")))


@pytest.mark.asyncio
async def test_typed_facts_failure_and_pipeline_unavailable_preserve_completed_stages(monkeypatch) -> None:
    audit = BirthTimeFactsAudit(input_sample_count=1, input_activation_count=0, published_fact_count=0, excluded_by_reason=())
    facts = BirthTimeFactsResult(facts=(), audit=audit)
    monkeypatch.setattr(runtime_module, "build_birth_time_facts", lambda _resolution, _samples: facts)

    def fail_facts(_resolution, _samples):
        raise TodayBirthTimeFactsError("today_birth_time_facts:invalid_samples")

    monkeypatch.setattr(runtime_module, "build_birth_time_facts", fail_facts)
    failed = await calculate_today_convergence(profile(), TARGET_DATE, client=FakeGridClient())
    assert_safe_unavailable(failed, "facts")
    assert failed.facts_audit is None
    assert failed.pipeline is None

    monkeypatch.setattr(runtime_module, "build_birth_time_facts", lambda _resolution, _samples: facts)
    pipeline = CanonicalPipelineUnavailable(
        formula_version=CANON.formula_version,
        state="unavailable",
        failure_stage="ledger",
        failure_reason="raw_facts must be a sequence",
        ledger=None,
        grouping=None,
        tone=None,
    )
    monkeypatch.setattr(runtime_module, "run_canonical_today_pipeline", lambda *_args: pipeline)
    unavailable = await calculate_today_convergence(profile(), TARGET_DATE, client=FakeGridClient())
    assert_safe_unavailable(unavailable, "pipeline")
    assert unavailable.facts_audit is audit
    assert unavailable.pipeline is pipeline


@pytest.mark.asyncio
async def test_invalid_delta_collection_reaches_pipeline_without_normalization() -> None:
    result = await calculate_today_convergence(
        profile(), TARGET_DATE, delta_trigger_semantic_keys="not-a-sequence", client=FakeGridClient()  # type: ignore[arg-type]
    )
    assert_safe_unavailable(result, "pipeline")
    assert result.pipeline is not None
    assert result.pipeline.failure_stage == "ledger"
    assert result.pipeline.failure_reason == "delta_trigger_semantic_keys must be a sequence"


# END_BLOCK: FAILURE_BOUNDARY


# START_BLOCK: IMMUTABILITY
def test_runtime_public_records_are_frozen_and_have_no_aliases() -> None:
    assert CANONICAL_TARGET_TIME == "12:00"
    assert BirthTimeResolution.__dataclass_params__.frozen is True
    assert not hasattr(TodayConvergenceCalculationBuilt, "result")
    assert not hasattr(TodayConvergenceCalculationUnavailable, "error")


def test_runtime_source_has_no_legacy_or_analysis_imports_or_birth_noon_fallback() -> None:
    source = Path(runtime_module.__file__).read_text(encoding="utf-8")
    assert "analysis" not in source
    assert "today_service" not in source
    assert "scoring" not in source
    assert "normalization" not in source
    assert "birth_time or \"12:00\"" not in source
    assert "health" not in source
    assert "moshier-only" not in source


# END_BLOCK: IMMUTABILITY


class FakeFigureGridClient(FakeGridClient):
    def __init__(
        self,
        *,
        natal_data: dict | BaseException | None = None,
        transit_data: dict | BaseException | None = None,
    ):
        super().__init__()
        self._natal_data = natal_data
        self._transit_data = transit_data

    async def get_natal(self, **_kwargs):
        if isinstance(self._natal_data, BaseException):
            raise self._natal_data
        return self._natal_data

    async def get_transits(self, **_kwargs):
        if isinstance(self._transit_data, BaseException):
            raise self._transit_data
        return self._transit_data


@pytest.mark.asyncio
async def test_figure_completion_emits_supporting_non_peak_facts_without_invented_anchor() -> None:
    natal = {
        "planets": [
            {"name": "Sun", "longitude": 0.0, "sign": "Aries", "house": 1, "retrograde": False},
            {"name": "Jupiter", "longitude": 120.3, "sign": "Leo", "house": 5, "retrograde": False},
        ],
        "special_points": [],
    }
    peak_transits = {
        "planets": [{"name": "Mars", "longitude": 240.0, "sign": "Sagittarius", "retrograde": False}],
        "special_points": [],
    }
    peak_result = await calculate_today_convergence(
        profile(),
        TARGET_DATE,
        client=FakeFigureGridClient(natal_data=natal, transit_data=peak_transits),
    )
    assert isinstance(peak_result, TodayConvergenceCalculationBuilt)
    figure_units = [u for u in peak_result.pipeline.ledger.units if u.event_class == "figure_completion"]
    assert len(figure_units) == 1
    unit = figure_units[0]
    assert unit.source_key == "MARS"
    assert unit.target_key == "SUN"
    assert unit.temporal_role == "supporting"
    assert unit.phase == "supporting"
    assert unit.exact_at is None
    assert unit.birth_time_robustness == "time_sensitive"
    assert unit.evidence_eligible is True
    assert type(unit.active_from) is date
    assert unit.active_from == TARGET_DATE
    assert type(unit.active_until) is date
    assert unit.active_until == TARGET_DATE
    assert unit.target_salience == 1.0
    assert unit.figure_name == "Большой трин"

    supporting_transits = {
        "planets": [{"name": "Mars", "longitude": 240.8, "sign": "Sagittarius", "retrograde": False}],
        "special_points": [],
    }
    supporting_result = await calculate_today_convergence(
        profile(),
        TARGET_DATE,
        client=FakeFigureGridClient(natal_data=natal, transit_data=supporting_transits),
    )
    assert isinstance(supporting_result, TodayConvergenceCalculationBuilt)
    supporting_units = [u for u in supporting_result.pipeline.ledger.units if u.event_class == "figure_completion"]
    assert len(supporting_units) == 1
    assert supporting_units[0].temporal_role == "supporting"
    assert supporting_units[0].phase == "supporting"
    assert supporting_units[0].exact_at is None
    assert type(supporting_units[0].active_from) is date
    assert supporting_units[0].active_from == TARGET_DATE
    assert type(supporting_units[0].active_until) is date
    assert supporting_units[0].active_until == TARGET_DATE


@pytest.mark.asyncio
async def test_figure_completion_yod_uses_date_only_windows_without_noon_timestamp() -> None:
    natal = {
        "planets": [
            {"name": "Sun", "longitude": 0.0, "sign": "Aries", "house": 1, "retrograde": False},
            {"name": "Saturn", "longitude": 60.0, "sign": "Gemini", "house": 3, "retrograde": False},
        ],
        "special_points": [],
    }
    yod_transits = {
        "planets": [{"name": "Moon", "longitude": 210.1, "sign": "Scorpio", "retrograde": False}],
        "special_points": [],
    }
    result = await calculate_today_convergence(
        profile(),
        TARGET_DATE,
        client=FakeFigureGridClient(natal_data=natal, transit_data=yod_transits),
    )
    assert isinstance(result, TodayConvergenceCalculationBuilt)
    figure_units = [u for u in result.pipeline.ledger.units if u.event_class == "figure_completion"]
    assert len(figure_units) == 1
    unit = figure_units[0]
    assert unit.figure_name == "Перст судьбы"
    assert unit.source_key == "MOON"
    assert unit.temporal_role == "supporting"
    assert unit.phase == "supporting"
    assert unit.exact_at is None
    assert unit.birth_time_robustness == "time_sensitive"
    assert type(unit.active_from) is date
    assert unit.active_from == TARGET_DATE
    assert type(unit.active_until) is date
    assert unit.active_until == TARGET_DATE


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        SolarSageClientError("solarsage_client:natal:down"),
        httpx.TimeoutException("natal timeout"),
    ],
)
async def test_figure_completion_fails_open_without_breaking_today(error: BaseException) -> None:
    result = await calculate_today_convergence(
        profile(),
        TARGET_DATE,
        client=FakeFigureGridClient(natal_data=error, transit_data={}),
    )
    assert isinstance(result, TodayConvergenceCalculationBuilt)
    assert result.state == "quiet_day"
    assert result.pipeline.ledger.units == ()


@pytest.mark.asyncio
async def test_figure_completion_passes_real_sidecar_v3_ruled_houses_payloads(monkeypatch) -> None:
    from unittest.mock import AsyncMock, MagicMock

    planet_names = (
        "Sun", "Moon", "Mercury", "Venus", "Mars",
        "Jupiter", "Saturn", "Uranus", "Neptune", "Pluto",
    )
    signs = (
        "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
        "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces",
    )
    natal_overrides = {
        "Sun": (0.0, "Aries", 1, [5]),
        "Jupiter": (120.2, "Leo", 5, [9, 12]),
    }
    natal_payload = {
        "house_system": "PLACIDUS",
        "chart_ruler": "Mars",
        "planets": [
            {
                "name": name,
                "longitude": natal_overrides.get(name, ((idx * 17 + 15) % 360,))[0],
                "latitude": 0.0,
                "speed": 0.5,
                "sign": natal_overrides[name][1] if name in natal_overrides else signs[idx],
                "retrograde": False,
                "house": natal_overrides[name][2] if name in natal_overrides else ((idx + 2) % 12) + 1,
                "ruled_houses": natal_overrides[name][3] if name in natal_overrides else [],
            }
            for idx, name in enumerate(planet_names)
        ],
        "houses": [
            {
                "number": house_num,
                "cusp": float((house_num - 1) * 30),
                "sign": signs[house_num - 1],
                "ruler": "Mars",
                "modern_ruler": "Pluto",
            }
            for house_num in range(1, 13)
        ],
        "special_points": [
            {"name": "ASC", "longitude": 0.0, "sign": "Aries", "house": 1, "speed": None, "retrograde": None},
            {"name": "NorthNode", "longitude": 45.0, "sign": "Taurus", "house": 2, "speed": -0.05, "retrograde": True},
        ],
    }
    transits_overrides = {
        "Mars": (240.0, "Sagittarius"),
    }
    transits_payload = {
        "target_jd": 2461252.875,
        "planets": [
            {
                "name": name,
                "longitude": transits_overrides[name][0] if name in transits_overrides else float((idx * 23 + 35) % 360),
                "latitude": 0.1,
                "speed": 0.6,
                "sign": transits_overrides[name][1] if name in transits_overrides else signs[(idx + 3) % 12],
                "retrograde": False,
                "house": None,
                "ruled_houses": [],
            }
            for idx, name in enumerate(planet_names)
        ],
        "special_points": [
            {"name": "Lilith", "longitude": 200.0, "sign": "Libra", "house": None, "speed": 0.11, "retrograde": False},
        ],
    }

    async def fake_post(url: str, *, json: dict):
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        if url == "/v1/natal":
            resp.json.return_value = natal_payload
        elif url == "/v1/transits":
            resp.json.return_value = transits_payload
        elif url == "/v1/activation-layer-grid":
            resp.json.return_value = {
                "meta": {
                    "calculation_version": CALCULATION_VERSION,
                    "activation_layer_version": ACTIVATION_LAYER_VERSION,
                    "sample_count": 1,
                    "ephemeris_artifact_id": EPHEMERIS_ARTIFACT_ID,
                },
                "samples": [
                    {
                        "birth_time": "14:30",
                        "activation_layer": empty_layer("Europe/Moscow").model_dump(mode="json"),
                    }
                ],
            }
        else:
            raise AssertionError(f"Unexpected sidecar path: {url}")
        return resp

    real_client = SolarSageClient()
    monkeypatch.setattr(real_client.client, "post", AsyncMock(side_effect=fake_post))
    try:
        result = await calculate_today_convergence(profile(), TARGET_DATE, client=real_client)
    finally:
        await real_client.close()

    assert isinstance(result, TodayConvergenceCalculationBuilt)
    figure_units = [u for u in result.pipeline.ledger.units if u.event_class == "figure_completion"]
    assert figure_units
    mars_trine = next(u for u in figure_units if u.source_key == "MARS" and u.target_key == "SUN")
    assert mars_trine.figure_name == "Большой трин"
    assert mars_trine.temporal_role == "supporting"
    assert mars_trine.exact_at is None


@pytest.mark.asyncio
async def test_figure_completion_filters_out_lilith_selena_and_south_node(monkeypatch) -> None:
    """Regression (#34 High #3 / #32 Low #8): Lilith, Selena, and SouthNode
    must be excluded before detect_transit_completed_figures so they cannot
    leak into Today figure_completion units as triggers, apexes, or vertices,
    while NorthNode and real planets remain supported."""
    from unittest.mock import AsyncMock, MagicMock

    # Geometry:
    # - Natal Sun (0°) + Natal Jupiter (180°) + Natal Lilith (90°) + Transit Mars (270°):
    #   without filtering Lilith this forms a Grand Cross ("Большой крест") with Lilith;
    #   with filtering it yields only the pure real-planet T-Square ("Тау-квадрат").
    # - Natal Sun (0°) + Natal Mercury (120°) + Transit Selena (240°) / Transit SouthNode (240°):
    #   without filtering, Selena and SouthNode each complete a Grand Trine;
    #   with filtering, both are excluded while Transit NorthNode (240°) still completes it.
    signs = (
        "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
        "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces",
    )
    natal_payload = {
        "house_system": "PLACIDUS",
        "chart_ruler": "Mars",
        "planets": [
            {"name": "Sun", "longitude": 0.0, "latitude": 0.0, "speed": 1.0, "sign": "Aries", "retrograde": False, "house": 1, "ruled_houses": [5]},
            {"name": "Mercury", "longitude": 120.0, "latitude": 0.0, "speed": 1.2, "sign": "Leo", "retrograde": False, "house": 5, "ruled_houses": [3]},
            {"name": "Jupiter", "longitude": 180.0, "latitude": 0.0, "speed": 0.1, "sign": "Libra", "retrograde": False, "house": 7, "ruled_houses": [9]},
        ],
        "houses": [
            {
                "number": house_num,
                "cusp": float((house_num - 1) * 30),
                "sign": signs[house_num - 1],
                "ruler": "Mars",
                "modern_ruler": "Pluto",
            }
            for house_num in range(1, 13)
        ],
        "special_points": [
            {"name": "Lilith", "longitude": 90.0, "sign": "Cancer", "house": 4, "speed": 0.11, "retrograde": False},
            {"name": "Selena", "longitude": 270.0, "sign": "Capricorn", "house": 10, "speed": 0.14, "retrograde": False},
            {"name": "SouthNode", "longitude": 60.0, "sign": "Gemini", "house": 3, "speed": -0.05, "retrograde": True},
        ],
    }
    transits_payload = {
        "target_jd": 2461252.875,
        "planets": [
            {"name": "Mars", "longitude": 270.0, "latitude": 0.0, "speed": 0.6, "sign": "Capricorn", "retrograde": False, "house": None, "ruled_houses": []},
        ],
        "special_points": [
            {"name": "Lilith", "longitude": 90.0, "sign": "Cancer", "house": None, "speed": 0.11, "retrograde": False},
            {"name": "Selena", "longitude": 240.0, "sign": "Sagittarius", "house": None, "speed": 0.14, "retrograde": False},
            {"name": "SouthNode", "longitude": 240.0, "sign": "Sagittarius", "house": None, "speed": -0.05, "retrograde": True},
            {"name": "NorthNode", "longitude": 240.0, "sign": "Sagittarius", "house": None, "speed": -0.05, "retrograde": True},
        ],
    }

    async def fake_post(url: str, *, json: dict):
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        if url == "/v1/natal":
            resp.json.return_value = natal_payload
        elif url == "/v1/transits":
            resp.json.return_value = transits_payload
        elif url == "/v1/activation-layer-grid":
            resp.json.return_value = {
                "meta": {
                    "calculation_version": CALCULATION_VERSION,
                    "activation_layer_version": ACTIVATION_LAYER_VERSION,
                    "sample_count": 1,
                    "ephemeris_artifact_id": EPHEMERIS_ARTIFACT_ID,
                },
                "samples": [
                    {
                        "birth_time": "14:30",
                        "activation_layer": empty_layer("Europe/Moscow").model_dump(mode="json"),
                    }
                ],
            }
        else:
            raise AssertionError(f"Unexpected sidecar path: {url}")
        return resp

    real_client = SolarSageClient()
    monkeypatch.setattr(real_client.client, "post", AsyncMock(side_effect=fake_post))
    try:
        result = await calculate_today_convergence(profile(), TARGET_DATE, client=real_client)
    finally:
        await real_client.close()

    assert isinstance(result, TodayConvergenceCalculationBuilt)
    figure_units = [u for u in result.pipeline.ledger.units if u.event_class == "figure_completion"]
    banned = {"LILITH", "SELENA", "SOUTH_NODE"}
    for unit in figure_units:
        assert unit.source_key not in banned
        assert unit.target_key not in banned
        assert "lilith" not in unit.canonical_event_id.lower()
        assert "selena" not in unit.canonical_event_id.lower()
        assert "southnode" not in unit.canonical_event_id.lower()
        assert "south_node" not in unit.canonical_event_id.lower()
    # Mars at 270° with Sun (0°) and Jupiter (180°) forms a pure real-planet T-Square
    # (no Lilith/Selena Grand Cross), and Transit NorthNode (240°) with Natal Sun (0°)
    # + Natal Mercury (120°) proves NorthNode remains allowed.
    assert any(u.source_key == "MARS" and u.figure_name == "Тау-квадрат" for u in figure_units)
    assert any(u.source_key == "NORTH_NODE" and u.figure_name == "Большой трин" for u in figure_units)
    assert not any(u.figure_name == "Большой крест" for u in figure_units)


@pytest.mark.asyncio
async def test_figure_completion_uses_prefixed_transit_label_exclusively_on_same_named_collision() -> None:
    """Medium #9: when Transit_<Body> collides with a same-named natal body,
    _figure_completion_facts must match Transit_<Body> exclusively so wider natal edges
    or same-named natal apexes are neither conflated with the trigger nor discarded."""

    # Case 1: Transit_Sun (91°) is the T-square apex with 1.0° transit edges to
    # Natal Sun (0°) and Natal Mars (182°), while natal Sun–Mars has a 2.0° orb.
    async def get_natal_apex_collision(**_kwargs):
        return {
            "planets": [
                {"name": "Sun", "longitude": 0.0},
                {"name": "Mars", "longitude": 182.0},
            ]
        }

    async def get_transits_apex_collision(**_kwargs):
        return {
            "planets": [
                {"name": "Sun", "longitude": 91.0},
            ]
        }

    resolution = runtime_module.resolve_profile_birth_time(profile(), CANON)

    facts_apex_collision = await runtime_module._figure_completion_facts(
        profile_values={
            "birthday": date(1990, 1, 1),
            "birth_lat": 0.0,
            "birth_lon": 0.0,
            "birth_tz": "UTC",
        },
        resolution=resolution,
        target_date=TARGET_DATE,
        target_timezone="UTC",
        selected_client=SimpleNamespace(
            get_natal=get_natal_apex_collision,
            get_transits=get_transits_apex_collision,
        ),
    )
    assert len(facts_apex_collision) == 1
    assert facts_apex_collision[0].source_key == "SUN"
    assert facts_apex_collision[0].target_key == "MARS"
    assert facts_apex_collision[0].orb == 1.0

    # Case 2: Natal Sun (92°) IS the figure apex (unprefixed "Sun"), while
    # Transit_Sun (1°) completes a T-square leg with Natal Mars (180°) via 1.0° edges.
    async def get_natal_target_sun(**_kwargs):
        return {
            "planets": [
                {"name": "Sun", "longitude": 92.0},
                {"name": "Mars", "longitude": 180.0},
            ]
        }

    async def get_transits_target_sun(**_kwargs):
        return {
            "planets": [
                {"name": "Sun", "longitude": 1.0},
            ]
        }

    facts_target_sun = await runtime_module._figure_completion_facts(
        profile_values={
            "birthday": date(1990, 1, 1),
            "birth_lat": 0.0,
            "birth_lon": 0.0,
            "birth_tz": "UTC",
        },
        resolution=resolution,
        target_date=TARGET_DATE,
        target_timezone="UTC",
        selected_client=SimpleNamespace(
            get_natal=get_natal_target_sun,
            get_transits=get_transits_target_sun,
        ),
    )
    assert len(facts_target_sun) == 1
    assert facts_target_sun[0].source_key == "SUN"
    assert facts_target_sun[0].target_key == "SUN"
    assert facts_target_sun[0].orb == 1.0


@pytest.mark.asyncio
async def test_figure_completion_slow_planet_multi_day_never_invents_daily_anchor() -> None:
    natal = {
        "planets": [
            {"name": "Sun", "longitude": 0.0, "sign": "Aries", "house": 1, "retrograde": False},
            {"name": "Jupiter", "longitude": 120.0, "sign": "Leo", "house": 5, "retrograde": False},
        ],
        "special_points": [],
    }
    slow_transits = {
        "planets": [{"name": "Pluto", "longitude": 240.05, "sign": "Sagittarius", "retrograde": False}],
        "special_points": [],
    }
    for offset in range(3):
        day = TARGET_DATE + timedelta(days=offset)
        result = await calculate_today_convergence(
            profile(),
            day,
            client=FakeFigureGridClient(natal_data=natal, transit_data=slow_transits),
        )
        assert isinstance(result, TodayConvergenceCalculationBuilt)
        figure_units = [u for u in result.pipeline.ledger.units if u.event_class == "figure_completion"]
        assert len(figure_units) == 1
        unit = figure_units[0]
        assert unit.temporal_role == "supporting"
        assert unit.phase == "supporting"
        assert unit.exact_at is None
        assert unit.active_from == day
        assert unit.active_until == day
        assert result.state == "quiet_day"
        assert result.pipeline.selection.main_event is None
        assert result.pipeline.selection.impulses == ()
        assert result.pipeline.tone.day_tone == "steady"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "birth_time", "bucket"),
    [
        ("bucket", None, "morning"),
        ("unknown", None, None),
    ],
)
async def test_figure_completion_respects_birth_time_mode_gating_in_bucket_and_unknown(
    mode: str,
    birth_time: time | None,
    bucket: str | None,
) -> None:
    natal = {
        "planets": [
            {"name": "Sun", "longitude": 0.0, "sign": "Aries", "house": 1, "retrograde": False},
            {"name": "Jupiter", "longitude": 120.0, "sign": "Leo", "house": 5, "retrograde": False},
        ],
        "special_points": [],
    }
    transits = {
        "planets": [{"name": "Mars", "longitude": 240.0, "sign": "Sagittarius", "retrograde": False}],
        "special_points": [],
    }
    result = await calculate_today_convergence(
        profile(birth_time_mode=mode, birth_time=birth_time, birth_time_bucket=bucket),
        TARGET_DATE,
        client=FakeFigureGridClient(natal_data=natal, transit_data=transits),
    )
    assert isinstance(result, TodayConvergenceCalculationBuilt)
    assert [u for u in result.pipeline.ledger.units if u.event_class == "figure_completion"] == []

    # Defense-in-depth at unit admission: even a forged figure_completion fact labeled
    # "robust" cannot bypass birth_time_mode in bucket/unknown mode.
    forged_fact = RawPhysicalFact(
        technique="figure_completion",
        technique_family="transit",
        source_key="MARS",
        target_key="SUN",
        target_type="natal_planet",
        target_salience=1.0,
        aspect_type=None,
        orb=0.1,
        event_class="figure_completion",
        house=1,
        exact_at=None,
        phase="supporting",
        active_from=TARGET_DATE,
        active_until=TARGET_DATE,
        data_quality="valid",
        birth_time_mode=mode,
        birth_time_robustness="robust",
        technical_spheres=("work_status_achievement",),
        polarity="mixed",
        strength=0.9,
        temporal_role="supporting",
        producer="activation",
        provenance_ids=("fig-forged",),
        figure_name="Большой трин",
    )
    ledger = build_canonical_ledger([forged_fact], CANON)
    assert len(ledger.units) == 1
    assert ledger.units[0].exclusion_reason == ExclusionReason.TIME_SENSITIVE_BIRTH_TIME
    assert ledger.units[0].evidence_eligible is False
    assert ledger.units[0].impulse_eligible is False
