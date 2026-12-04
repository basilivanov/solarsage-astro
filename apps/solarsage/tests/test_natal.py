
# ############################################################################
# AI_HEADER: MODULE_TESTS_TEST_NATAL
# ROLE: Sidecar calculation
# DEPENDENCIES: local modules
# GRACE_ANCHORS: []
# SLICE: SLICE-SIDECAR-CALCULATION
# ######################################### START_MODULE_CONTRACT
# purpose: Tests for natal.py behavior
# owns:
#   - apps/solarsage/tests/test_natal.py
# inputs: Endpoint params, request body
# outputs: Parsed response / typed data
# dependencies: local modules
# side_effects: Network calls to API
# emitted_logs: n/a (tests)
# invariants:
#   - n/a
# failure_policy: log and raise
# END_MODULE_CONTRACT
# AI_HEADER
# module: M-SIDECAR-TEST-NATAL
# wave: W-3.2
# purpose: Natal endpoint tests

import pytest
from httpx import ASGITransport, AsyncClient

from solarsage.app import app

pytestmark = pytest.mark.usefixtures("moshier_mode")


@pytest.mark.asyncio
async def test_natal_endpoint():
    """POST /v1/natal returns planets, houses, special points."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/v1/natal", json={
            "birth_date": "1990-01-15",
            "birth_time": "14:30",
            "birth_lat": 55.7558,
            "birth_lon": 37.6173,
            "birth_tz": "Europe/Moscow",
        })

        assert response.status_code == 200
        data = response.json()

        # Check structure
        assert "planets" in data
        assert "houses" in data
        assert "special_points" in data
        assert "house_system" in data

        # Check planets (10 planets)
        assert len(data["planets"]) == 10
        sun = next(p for p in data["planets"] if p["name"] == "Sun")
        assert 0 <= sun["longitude"] <= 360
        assert sun["sign"] in ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
                                "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"]

        # Check houses (12 houses)
        assert len(data["houses"]) == 12
        for h in data["houses"]:
            assert h["ruler"] is not None
            assert h["modern_ruler"] is not None
        assert data["chart_ruler"] == data["houses"][0]["ruler"]

        # Scorpio / Aquarius / Pisces distinguish traditional vs modern ruler
        modern_only_by_sign = {
            "Scorpio": ("MARS", "PLUTO"),
            "Aquarius": ("SATURN", "URANUS"),
            "Pisces": ("JUPITER", "NEPTUNE"),
        }
        for h in data["houses"]:
            if h["sign"] in modern_only_by_sign:
                trad, mod = modern_only_by_sign[h["sign"]]
                assert h["ruler"] == trad
                assert h["modern_ruler"] == mod
            else:
                assert h["modern_ruler"] == h["ruler"]

        # Planet.ruled_houses covers both traditional domicile and modern co-rulership
        by_planet = {p["name"].upper(): p for p in data["planets"]}
        for pname, pdata in by_planet.items():
            expected_ruled = sorted(
                h["number"]
                for h in data["houses"]
                if h["ruler"] == pname or h["modern_ruler"] == pname
            )
            assert pdata["ruled_houses"] == expected_ruled

        # Check special points (ASC, MC, etc)
        assert len(data["special_points"]) >= 4
        asc = next(sp for sp in data["special_points"] if sp["name"] == "ASC")
        assert 0 <= asc["longitude"] <= 360

        # Check sect & sun_altitude_deg (1990-01-15 14:30 Moscow is daytime above horizon)
        assert data["sect"] == "day"
        assert isinstance(data["sun_altitude_deg"], float)
        assert data["sun_altitude_deg"] > 0.0


@pytest.mark.asyncio
async def test_natal_night_sect():
    """POST /v1/natal computes night sect and negative solar altitude when Sun is below horizon."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/v1/natal", json={
            "birth_date": "1990-01-15",
            "birth_time": "23:30",
            "birth_lat": 55.7558,
            "birth_lon": 37.6173,
            "birth_tz": "Europe/Moscow",
        })

        assert response.status_code == 200
        data = response.json()
        assert data["sect"] == "night"
        assert isinstance(data["sun_altitude_deg"], float)
        assert data["sun_altitude_deg"] <= 0.0


@pytest.mark.asyncio
async def test_natal_high_latitude():
    """High latitude (>= 60 deg) uses WHOLE_SIGN house system."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/v1/natal", json={
            "birth_date": "1980-10-30",
            "birth_time": "19:50",
            "birth_lat": 67.9387,  # Murmansk (high latitude)
            "birth_lon": 32.9241,
            "birth_tz": "Europe/Moscow",
        })

        assert response.status_code == 200
        data = response.json()

        # High latitude should use WHOLE_SIGN
        assert data["house_system"] == "WHOLE_SIGN"
        assert len(data["houses"]) == 12
        assert data["chart_ruler"] == data["houses"][0]["ruler"]
        assert data["sect"] == "night"
        assert data["sun_altitude_deg"] < 0.0
        # Basil ASC ~ Cancer -> Moon chart_ruler, houses cover all 12 signs 1:1
        by_planet = {p["name"].upper(): p for p in data["planets"]}
        assert any(by_planet[p]["ruled_houses"] for p in ("URANUS", "NEPTUNE", "PLUTO"))


@pytest.mark.asyncio
async def test_natal_near_horizon_sun_altitude_unrounded_preserves_day_sect(monkeypatch):
    """Near-horizon positive altitude (0 < alt < 0.00005°) must remain > 0.0 alongside sect='day'."""
    monkeypatch.setattr(
        "solarsage.services.natal.calculate_solar_altitude",
        lambda jd, lat, lon: 0.00001,
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/v1/natal", json={
            "birth_date": "1990-01-15",
            "birth_time": "14:30",
            "birth_lat": 55.7558,
            "birth_lon": 37.6173,
            "birth_tz": "Europe/Moscow",
        })
        assert response.status_code == 200
        data = response.json()
        assert data["sect"] == "day"
        assert data["sun_altitude_deg"] > 0.0
        assert data["sun_altitude_deg"] == pytest.approx(0.00001)

    monkeypatch.setattr(
        "solarsage.services.natal.calculate_solar_altitude",
        lambda jd, lat, lon: -0.00001,
    )
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response_night = await client.post("/v1/natal", json={
            "birth_date": "1990-01-15",
            "birth_time": "14:30",
            "birth_lat": 55.7558,
            "birth_lon": 37.6173,
            "birth_tz": "Europe/Moscow",
        })
        assert response_night.status_code == 200
        data_night = response_night.json()
        assert data_night["sect"] == "night"
        assert data_night["sun_altitude_deg"] < 0.0
        assert data_night["sun_altitude_deg"] == pytest.approx(-0.00001)
