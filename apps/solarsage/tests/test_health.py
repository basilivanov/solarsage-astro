
# ############################################################################
# AI_HEADER: MODULE_TESTS_TEST_HEALTH
# ROLE: Sidecar calculation
# DEPENDENCIES: local modules
# GRACE_ANCHORS: []
# SLICE: SLICE-SIDECAR-CALCULATION
# ######################################### START_MODULE_CONTRACT
# purpose: Tests for health.py behavior
# owns:
#   - apps/solarsage/tests/test_health.py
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
# module: M-SIDECAR-TEST-HEALTH
# wave: W-3.1
# purpose: Health endpoint tests

import pytest

pytestmark = pytest.mark.usefixtures("moshier_mode")
from httpx import AsyncClient, ASGITransport

from solarsage.app import app
from solarsage.core.versions import CALCULATION_VERSION


@pytest.mark.asyncio
async def test_health_endpoint():
    """GET /v1/health returns 200 with expected fields."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/v1/health")

        assert response.status_code == 200
        data = response.json()

        assert data["ok"] is True
        assert "version" in data
        assert "ephemeris_path" in data
        assert "calculation_version" in data
        assert data["calculation_version"] == CALCULATION_VERSION
        assert data["calculation_version"] == "ss-calc-2.0.0"
        assert "release_sha" in data
        assert isinstance(data["release_sha"], str) and data["release_sha"]


@pytest.mark.asyncio
async def test_root_endpoint():
    """GET / returns welcome message."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/")

        assert response.status_code == 200
        data = response.json()

        assert "message" in data
        assert "docs" in data
