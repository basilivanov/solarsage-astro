"""Tests for runtime canon and version constants."""

from __future__ import annotations

import ast
import sys
from pathlib import Path


def test_today_meta_includes_all_canon_versions():
    """Canon version map carries all core canon keys."""
    from app.services.canon_service import get_canon_versions

    versions = get_canon_versions()
    for key in ("spheres", "dignities", "aspect_rules", "activation_rules", "scoring_v2", "day_valence"):
        assert key in versions
    assert versions["spheres"] == "v1"
    assert len(versions) >= 6


def test_version_constants_are_explicit():
    from app.core.versions import (
        ACTIVATION_LAYER_VERSION,
        CALCULATION_VERSION,
        SCORING_V2_VERSION,
        TODAY_V2_PAYLOAD_VERSION,
        V2_FRONTEND_PAYLOAD_VERSION,
    )

    assert CALCULATION_VERSION.startswith("ss-calc-")
    assert ACTIVATION_LAYER_VERSION.startswith("al-")
    assert SCORING_V2_VERSION.startswith("ss-scoring-")
    assert TODAY_V2_PAYLOAD_VERSION == "today.v2.1"
    assert V2_FRONTEND_PAYLOAD_VERSION == 3


def test_api_and_sidecar_versions_reexport_shared_source():
    """API and sidecar version facades re-export shared literals instead of duplicating them."""
    from app.core.versions import ACTIVATION_LAYER_VERSION as API_AL
    from app.core.versions import CALCULATION_VERSION as API_CALC
    from solarsage_contracts.versions import ACTIVATION_LAYER_VERSION as SHARED_AL
    from solarsage_contracts.versions import CALCULATION_VERSION as SHARED_CALC

    repo_root = Path(__file__).resolve().parents[3]
    sidecar_root = repo_root / "apps/solarsage"
    if str(sidecar_root) not in sys.path:
        sys.path.insert(0, str(sidecar_root))
    from solarsage.core.versions import ACTIVATION_LAYER_VERSION as SIDECAR_AL
    from solarsage.core.versions import CALCULATION_VERSION as SIDECAR_CALC

    assert API_CALC == SIDECAR_CALC == SHARED_CALC
    assert API_AL == SIDECAR_AL == SHARED_AL

    for relative_path in (
        "apps/api/app/core/versions.py",
        "apps/solarsage/solarsage/core/versions.py",
    ):
        path = repo_root / relative_path
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imports_shared = False
        duplicated_literal_assignment = False
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "solarsage_contracts.versions":
                imported = {alias.name for alias in node.names}
                imports_shared = {"ACTIVATION_LAYER_VERSION", "CALCULATION_VERSION"}.issubset(imported)
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                target_names = {target.id for target in targets if isinstance(target, ast.Name)}
                if target_names.intersection({"ACTIVATION_LAYER_VERSION", "CALCULATION_VERSION"}):
                    if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                        duplicated_literal_assignment = True
        assert imports_shared
        assert not duplicated_literal_assignment
