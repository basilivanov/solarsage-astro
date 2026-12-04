# ############################################################################
# AI_HEADER: TEST_TODAY_CONVERGENCE_CANON — strict frozen W1 canon tests.
# ROLE: Proves production canon loading and fail-closed pure policy helpers.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-CANON
# purpose: Validate the frozen Today Convergence and aspect canon without importing reference analysis code.
# owns:
#   - apps/api/tests/test_today_convergence_canon.py
# inputs: repository canon YAML and malformed temporary copies.
# outputs: pytest assertions for loader, mapping, thresholds, and eligibility policy.
# dependencies: app.services.today_convergence_canon, PyYAML.
# side_effects: reads canon and writes only pytest temporary directories.
# emitted_logs: none.
# invariants: frozen values come from YAML; unknown normative values fail closed.
# failure_policy: pytest failure on canon drift or fallback behavior.
# END_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-CANON

# START_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-CANON
# public_entrypoints:
#   - pytest test functions
# semantic_blocks:
#   - CANON_LOADER_TESTS: strict source and malformed-copy validation.
#   - POLICY_HELPERS: mapping, thresholds, source, rare, and hero policy.
# owned_tests:
#   - self
# END_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-CANON

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from app.services.today_convergence_canon import (
    TodayConvergenceCanonError,
    compute_today_convergence_canon_hash,
    event_class_significance,
    hero_confirmation_policy,
    is_fast_source,
    is_rare_source,
    load_today_convergence_canon,
    map_factor_to_theme_keys,
    pair_max_orb,
    resolve_product_sphere,
    source_max_orb,
)


REPO_ROOT = Path(__file__).resolve().parents[3]
CANON_DIR = REPO_ROOT / "grace" / "canon"


def copied_canons(tmp_path: Path) -> Path:
    target = tmp_path / "canon"
    target.mkdir()
    shutil.copy(CANON_DIR / "today_convergence.v1.yml", target / "today_convergence.v1.yml")
    shutil.copy(CANON_DIR / "product_spheres.v1.yml", target / "product_spheres.v1.yml")
    shutil.copy(CANON_DIR / "aspect_rules.v1.yml", target / "aspect_rules.v1.yml")
    shutil.copy(CANON_DIR / "today_convergence_themes.v1.yml", target / "today_convergence_themes.v1.yml")
    return target


def test_repository_canon_loads_strictly_from_both_yaml_sources() -> None:
    canon = load_today_convergence_canon()

    assert canon.schema_version == "today_convergence.v1"
    assert canon.status == "frozen_w1"
    assert canon.formula_version == "today-convergence-3"
    assert canon.canonical_spheres == (
        "work", "finance", "documents", "relationships", "sport", "communication",
        "health", "home_family", "travel", "creativity", "study", "friends_goals",
    )
    assert canon.product_schema_version == "product_spheres.v1"
    assert canon.product_status == "frozen_w1"
    assert tuple(canon.product_spheres) == canon.canonical_spheres
    assert canon.projection_priority == (
        "house", "technical_spheres", "explicit_context", "planets_tiebreak",
    )
    assert "money" not in canon.canonical_spheres
    assert "decisions" not in canon.canonical_spheres
    assert "shopping" not in canon.canonical_spheres
    for sphere in canon.product_spheres.values():
        assert len({facet.key for facet in sphere.facets}) == len(sphere.facets)
        assert all(1 <= house <= 12 for facet in sphere.facets for house in facet.houses)
    assert canon.aspect_weight_min == 0.55
    assert canon.orb_ratio_max == 0.5
    assert source_max_orb(canon, "Jupiter") == 7.0
    assert canon.rare_transit_sources == frozenset({"JUPITER", "SATURN", "URANUS", "NEPTUNE", "PLUTO"})
    assert canon.birth_time.modes == ("exact", "bucket", "unknown")
    assert canon.birth_time.orb_margin.gap_hours == {"bucket": 3, "unknown": 4}
    assert canon.birth_time.capabilities["exact"].angles is True
    assert canon.birth_time.capabilities["bucket"].angles is False
    assert canon.theme_schema_version == "today_convergence_themes.v1"
    assert canon.theme_status == "frozen_w1"
    assert canon.theme_formula_version == "today-convergence-3"
    assert canon.theme_canonical_order == (
        "communication_learning_documents",
        "structure_boundaries_control",
        "relationships_values_closeness",
        "resources_security",
        "energy_body_pacing",
        "home_belonging",
        "inner_clarity_recovery",
        "direction_growth_meaning",
        "creativity_visibility",
        "change_innovation",
    )
    assert canon.tone_policy.status == "frozen_w1"
    assert canon.tone_policy.version == "tone-candidate-0.1"
    assert canon.tone_policy.layers == ("unit_polarity", "group_polarity", "day_tone")
    assert canon.tone_policy.unit_polarities == ("supportive", "tense", "mixed", "steady")
    assert canon.tone_policy.neutral_maps_to == "steady"
    assert dict(canon.tone_policy.role_weights) == {
        "anchor_today": 1.0,
        "supporting_context": 0.5,
        "background": 0.0,
        "mixed_split": 0.5,
    }
    assert canon.tone_policy.independence == "distinct_driver"
    assert canon.tone_policy.min_side_weight == 0.25
    assert canon.tone_policy.mixed_margin == 0.25
    assert canon.tone_policy.fresh_predicate == (
        "temporal_role == anchor_today",
        "exact_at local_date == target_date",
    )
    assert canon.tone_policy.ongoing_roles_are_context == ("supporting", "background")
    assert canon.tone_policy.fast_sources_detail_only == frozenset({"MOON", "MERCURY", "VENUS"})
    assert canon.tone_policy.high_confidence_strength == 0.75
    assert canon.tone_policy.min_independent_tense_units == 2
    assert canon.tone_policy.min_independent_supportive_units == 2
    assert canon.tone_policy.mixed_requires_fresh_support_and_tense is True
    assert canon.tone_policy.audit_fields == (
        "unit_polarity_counts",
        "group_polarity_counts",
        "day_tone",
        "tone_scores",
        "tone_trigger_keys",
        "legacy_any_selected_tense",
    )
    with pytest.raises(TypeError):
        canon.tone_policy.role_weights["anchor_today"] = 0.0  # type: ignore[index]


@pytest.mark.parametrize(
    ("mutation", "reason"),
    [
        (lambda data, aspect: data["status"].__class__ and data.update(status="draft"), "status"),
        (lambda data, aspect: data.update(formula_version="other"), "formula_version"),
        (lambda data, aspect: data["sphere_projection"].update(canonical_order=["work", "work"]), "canonical_order"),
        (lambda data, aspect: data["sphere_projection"].update(extra_key=True), "sphere_projection_keys"),
        (lambda data, aspect: aspect.update(orb_profile_default={}), "orb_profile"),
        (lambda data, aspect: aspect["orb_profile_default"].update(JUPITER=0), "orb_value"),
        (lambda data, aspect: data["significance"].update(aspect_weight_min=1.1), "aspect_weight_min"),
        (lambda data, aspect: data["significance"].update(orb_ratio_max=1.1), "orb_ratio_max"),
        (lambda data, aspect: aspect["aspect_weights"].update(SEXTILE=1.1), "aspect_weight"),
        (lambda data, aspect: aspect["aspect_threshold"].update(major=1.1), "aspect_threshold"),
        (lambda data, aspect: data["canonical_event"].update(identity="other"), "canonical_event_identity"),
        (lambda data, aspect: data["canonical_event"].update(producer_precedence=["day_signal", "activation"]), "canonical_event_precedence"),
        (lambda data, aspect: data["canonical_event"].update(strip_prefixes=["Transit_"]), "canonical_event_prefixes"),
        (lambda data, aspect: data["canonical_event"].update(daydelta_contract="names"), "canonical_event_daydelta"),
        (lambda data, aspect: data["background"].update(in_groups=True), "background_in_groups"),
        (lambda data, aspect: data["grouping"].update(rule="transitive_star"), "grouping_rule"),
        (lambda data, aspect: data["grouping"].update(link=["shared_target_key"]), "grouping_link"),
        (lambda data, aspect: data["sphere_projection"].update(rule="factor_to_spheres"), "sphere_projection_rule"),
        (lambda data, aspect: data["sphere_projection"].update(source="other.yml"), "sphere_projection_source"),
        (lambda data, aspect: data["sphere_projection"].update(one_group="many_spheres"), "sphere_projection_one_group"),
        (lambda data, aspect: data["sphere_projection"].update(priority=["house"]), "sphere_projection_priority"),
        (lambda data, aspect: data["sphere_projection"].update(fail_unmapped=False), "sphere_projection_unmapped"),
        (lambda data, aspect: data["independence"]["driver_key"].update(transit="technique_family"), "driver_transit"),
        (lambda data, aspect: data["independence"]["driver_key"].update(timelord="source_planet"), "driver_timelord"),
        (lambda data, aspect: aspect["orb_profile_default"].pop("JUPITER"), "rare_transit_sources"),
        (lambda data, aspect: data["eligibility"]["fast"].update(rare_anchor=True), "fast_policy_truth_table"),
        (lambda data, aspect: data["eligibility"]["slow"].update(hero_confirmation=False), "slow_policy_truth_table"),
        (lambda data, aspect: data["tone_policy"].update(status="draft"), "tone_policy_status"),
        (lambda data, aspect: data["tone_policy"].update(version="other"), "tone_policy_version"),
        (lambda data, aspect: data["tone_policy"].update(layers=["unit_polarity"]), "tone_policy_layers"),
        (lambda data, aspect: data["tone_policy"].update(unit_polarity=["supportive"]), "tone_policy_unit_polarity"),
        (lambda data, aspect: data["tone_policy"].update(neutral_maps_to="tense"), "tone_policy_neutral_maps_to"),
        (lambda data, aspect: data["tone_policy"]["weights"].update(anchor_today=0.5), "tone_policy_role_weights"),
        (lambda data, aspect: data["tone_policy"]["group_balance"].update(independence="raw_units"), "tone_policy_group_balance"),
        (lambda data, aspect: data["tone_policy"]["group_balance"].update(mixed_margin=0.5), "tone_policy_group_balance"),
        (lambda data, aspect: data["tone_policy"]["day_tone"].update(fresh_predicate=["date prefix"]), "tone_policy_fresh_predicate"),
        (lambda data, aspect: data["tone_policy"]["day_tone"].update(ongoing_roles_are_context=["supporting"]), "tone_policy_ongoing_roles"),
        (lambda data, aspect: data["tone_policy"]["day_tone"].update(fast_sources_detail_only=["MOON"]), "tone_policy_fast_sources"),
        (lambda data, aspect: data["tone_policy"]["day_tone"].update(high_confidence_strength="0.75"), "tone_policy_high_confidence_strength"),
        (lambda data, aspect: data["tone_policy"]["day_tone"].update(min_independent_tense_units=1), "tone_policy_tense_threshold"),
        (lambda data, aspect: data["tone_policy"]["day_tone"].update(min_independent_supportive_units=1), "tone_policy_supportive_threshold"),
        (lambda data, aspect: data["tone_policy"]["day_tone"].update(mixed_requires_fresh_support_and_tense=False), "tone_policy_mixed_requirement"),
        (lambda data, aspect: data["tone_policy"]["day_tone"].update(values=["supportive", "tense"]), "tone_policy_day_tones"),
        (lambda data, aspect: data["tone_policy"].update(audit_fields=["day_tone"]), "tone_policy_audit_fields"),
        (lambda data, aspect: data["tone_policy"].update(extra_key=True), "tone_policy_keys"),
    ],
)
def test_malformed_canon_copy_fails_closed(tmp_path: Path, mutation, reason: str) -> None:
    target = copied_canons(tmp_path)
    today_path = target / "today_convergence.v1.yml"
    aspect_path = target / "aspect_rules.v1.yml"
    today = yaml.safe_load(today_path.read_text(encoding="utf-8"))
    aspect = yaml.safe_load(aspect_path.read_text(encoding="utf-8"))
    mutation(today, aspect)
    today_path.write_text(yaml.safe_dump(today), encoding="utf-8")
    aspect_path.write_text(yaml.safe_dump(aspect), encoding="utf-8")

    with pytest.raises(TodayConvergenceCanonError, match=reason):
        load_today_convergence_canon(target)


def test_missing_normative_file_fails_closed(tmp_path: Path) -> None:
    target = copied_canons(tmp_path)
    (target / "aspect_rules.v1.yml").unlink()
    with pytest.raises(TodayConvergenceCanonError, match="aspect_rules"):
        load_today_convergence_canon(target)

    product_root = tmp_path / "product_missing"
    product_root.mkdir()
    target = copied_canons(product_root)
    (target / "product_spheres.v1.yml").unlink()
    with pytest.raises(TodayConvergenceCanonError, match="product"):
        load_today_convergence_canon(target)


@pytest.mark.parametrize(
    ("mutation", "reason"),
    [
        (lambda product: product.update(canonical_order=["work"]), "product_canonical_order"),
        (lambda product: product["spheres"]["finance"]["facets"][0].update(houses=[13]), "product_facet_houses"),
        (lambda product: product["spheres"]["finance"]["facets"][0]["modifiers"].update(planets=["CERES"]), "product_facet_planet_reference"),
        (lambda product: product["spheres"]["finance"]["facets"][0].update(required_context=["unknown_context"]), "product_facet_context_reference"),
        (lambda product: product["spheres"]["finance"]["facets"][1].update(key="personal_money"), "product_facet_unique"),
        (lambda product: product["resolver"].update(rule="planet_to_product"), "product_resolver_rule"),
    ],
)
def test_malformed_product_canon_fails_closed(tmp_path: Path, mutation, reason: str) -> None:
    target = copied_canons(tmp_path)
    product_path = target / "product_spheres.v1.yml"
    product = yaml.safe_load(product_path.read_text(encoding="utf-8"))
    mutation(product)
    product_path.write_text(yaml.safe_dump(product), encoding="utf-8")

    with pytest.raises(TodayConvergenceCanonError, match=reason):
        load_today_convergence_canon(target)


def test_theme_labels_loaded_for_all_canonical_themes_without_horizon() -> None:
    canon = load_today_convergence_canon()
    registry = yaml.safe_load((CANON_DIR / "today_convergence_themes.v1.yml").read_text(encoding="utf-8"))

    assert tuple(canon.theme_labels) == canon.theme_canonical_order
    assert dict(canon.theme_labels) == registry["theme_labels"]
    for key in canon.theme_canonical_order:
        label = canon.theme_labels[key]
        assert isinstance(label, str)
        assert label.strip()
    with pytest.raises(TypeError):
        canon.theme_labels["change_innovation"] = "test"  # type: ignore[index]


@pytest.mark.parametrize(
    ("mutation", "reason"),
    [
        (lambda theme: theme.update(schema_version="other"), "theme_schema_version"),
        (lambda theme: theme.update(canonical_order=["communication_learning_documents"]), "theme_labels"),
        (lambda theme: theme.pop("theme_labels"), "theme_top_keys"),
        (lambda theme: theme["theme_labels"].clear(), "theme_labels"),
        (lambda theme: theme["theme_labels"].pop("change_innovation"), "theme_labels"),
        (lambda theme: theme["theme_labels"].update(change_innovation="  "), "theme_labels"),
        (lambda theme: theme["technical_sphere_themes"].update(unknown_theme=["not_in_order"]), "theme_reference"),
        (lambda theme: theme["technical_sphere_themes"].update(work_status_achievement=["not_in_order"]), "theme_reference"),
        (lambda theme: theme["target_planet_themes"].update(Transit_MOON=["energy_body_pacing"]), "theme_target_keys"),
        (lambda theme: theme["target_planet_themes"].update(MOON=["energy_body_pacing", "energy_body_pacing"]), "theme_target_keys"),
    ],
)
def test_malformed_theme_registry_copy_fails_closed(tmp_path: Path, mutation, reason: str) -> None:
    target = copied_canons(tmp_path)
    registry_path = target / "today_convergence_themes.v1.yml"
    registry = yaml.safe_load(registry_path.read_text(encoding="utf-8"))
    mutation(registry)
    registry_path.write_text(yaml.safe_dump(registry), encoding="utf-8")

    with pytest.raises(TodayConvergenceCanonError, match=reason):
        load_today_convergence_canon(target)


def test_missing_theme_registry_fails_closed(tmp_path: Path) -> None:
    target = copied_canons(tmp_path)
    (target / "today_convergence_themes.v1.yml").unlink()
    with pytest.raises(TodayConvergenceCanonError, match="theme_missing"):
        load_today_convergence_canon(target)


def test_canon_hash_is_stable_cwd_independent_and_64_hex(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = copied_canons(tmp_path)
    first = compute_today_convergence_canon_hash(target)
    monkeypatch.chdir(tmp_path)
    second = compute_today_convergence_canon_hash(target)

    assert first == second
    assert len(first) == 64
    assert first == first.lower()
    assert all(character in "0123456789abcdef" for character in first)


@pytest.mark.parametrize("filename", [
    "today_convergence.v1.yml",
    "product_spheres.v1.yml",
    "aspect_rules.v1.yml",
    "today_convergence_themes.v1.yml",
])
def test_canon_hash_changes_when_any_frozen_artifact_bytes_change(tmp_path: Path, filename: str) -> None:
    target = copied_canons(tmp_path)
    original = compute_today_convergence_canon_hash(target)
    path = target / filename
    path.write_bytes(path.read_bytes() + b"\n# byte mutation\n")

    assert compute_today_convergence_canon_hash(target) != original


def test_invalid_canon_does_not_receive_a_fingerprint(tmp_path: Path) -> None:
    target = copied_canons(tmp_path)
    today_path = target / "today_convergence.v1.yml"
    today = yaml.safe_load(today_path.read_text(encoding="utf-8"))
    today["status"] = "draft"
    today_path.write_text(yaml.safe_dump(today), encoding="utf-8")

    with pytest.raises(TodayConvergenceCanonError, match="today_convergence_canon:status"):
        compute_today_convergence_canon_hash(target)


def test_resolver_and_threshold_helpers_are_canon_driven_and_fail_closed() -> None:
    canon = load_today_convergence_canon()

    assert resolve_product_sphere(canon, house=2) == ("finance", "personal_money")
    assert resolve_product_sphere(canon, house=8) == ("finance", "shared_money")
    assert resolve_product_sphere(canon, house=8, context_keys=["obligation"]) == (
        "finance", "financial_obligations"
    )
    assert resolve_product_sphere(canon, house=3, context_keys=["travel"]) == (
        "travel", "local_travel"
    )
    assert resolve_product_sphere(canon, house=9, context_keys=["study"]) == (
        "study", "higher_education_worldview"
    )
    assert resolve_product_sphere(canon, source_key="Uranus") is None
    assert resolve_product_sphere(canon, source_key="Neptune") is None
    assert resolve_product_sphere(canon, house=9, source_key="Uranus") == ("travel", None)
    assert resolve_product_sphere(canon, house=12, source_key="Uranus") != ("creativity", "private_inner_creativity")
    assert resolve_product_sphere(canon, technical_spheres=["unknown_factor"]) is None
    assert resolve_product_sphere(
        canon,
        house=3,
        technical_spheres=["meaning_expansion_vector", "thinking_speech_learning"],
        context_keys=["travel", "local_travel"],
        source_key="Transit_Uranus",
    ) == resolve_product_sphere(
        canon,
        house=3,
        technical_spheres=["thinking_speech_learning", "meaning_expansion_vector"],
        context_keys=["local_travel", "travel"],
        source_key="Transit_Uranus",
    )
    assert event_class_significance(canon, "timelord_period_change") is True
    assert event_class_significance(canon, "figure_completion") is True
    assert event_class_significance(canon, "house_ingress") is False
    assert event_class_significance(canon, "unknown_class") is None
    assert source_max_orb(canon, "CERES") is None
    assert map_factor_to_theme_keys(canon, technical_spheres=["thinking_speech_learning"]) == (
        "communication_learning_documents",
    )
    assert map_factor_to_theme_keys(
        canon,
        technical_spheres=["relationships_partnership", "money_security_resources"],
        source_key="Transit_VENUS",
        target_key="Natal_MOON",
    ) == (
        "relationships_values_closeness",
        "resources_security",
        "energy_body_pacing",
    )
    assert map_factor_to_theme_keys(canon, technical_spheres=["unknown_factor"]) == ()
    assert map_factor_to_theme_keys(canon, source_key="UNKNOWN", target_key="UNKNOWN") == ()


def test_structural_lunar_event_gap_is_explicitly_fail_closed() -> None:
    canon = load_today_convergence_canon()

    # It is listed in rare_anchor_eligible, but absent from significance.event_class.
    assert event_class_significance(canon, "structural_lunar_event") is None
    assert is_rare_source(canon, "MOON", event_class="structural_lunar_event") is False


def test_fast_rare_and_hero_policies_follow_frozen_truth_table() -> None:
    canon = load_today_convergence_canon()

    assert is_fast_source(canon, "MOON") is True
    assert is_fast_source(canon, "JUPITER") is False
    assert is_rare_source(canon, "JUPITER", technique_family="transit", aspect_type="SEXTILE") is True
    assert is_rare_source(canon, "MOON", technique_family="transit", aspect_type="SEXTILE") is False
    assert hero_confirmation_policy(canon, "MOON", technique_family="transit") is False
    assert hero_confirmation_policy(canon, "JUPITER", technique_family="transit") is True
    assert hero_confirmation_policy(canon, None, technique_family="firdar") is True
    assert hero_confirmation_policy(canon, "MARS", technique_family="transit") is True


def test_s15_planet_modifier_never_overrides_house_selected_sphere() -> None:
    # S15/F3: house=4 with a MOON modifier previously jumped to
    # documents/property_documents via the cross-sphere planet branch.
    # Planets are a tie-break only inside the house/context-selected candidates.
    canon = load_today_convergence_canon()
    resolved = resolve_product_sphere(canon, house=4, source_key="MOON", target_key="VENUS")
    assert resolved == ("home_family", "family_roots")

    # Same guard on the former house=5 + SUN case: stays inside house-5
    # candidates (romance is the empty-context default there), never sport.
    resolved = resolve_product_sphere(canon, house=5, source_key="SUN", target_key="MERCURY")
    assert resolved == ("relationships", "romance")


def test_fictional_points_canonical_orbs_loaded() -> None:
    canon = load_today_convergence_canon()
    for point in ("LILITH", "SELENA", "NORTH_NODE", "SOUTH_NODE"):
        assert source_max_orb(canon, point) == 3.0
        assert source_max_orb(canon, f"Transit_{point}") == 3.0
    assert source_max_orb(canon, "CERES") is None


def test_pair_max_orb_matches_sidecar_and_fails_closed() -> None:
    canon = load_today_convergence_canon()

    assert pair_max_orb(canon, "Mars", "Jupiter") == 6.0
    assert pair_max_orb(canon, "Transit_NEPTUNE", "Natal_JUPITER") == 5.0
    assert pair_max_orb(canon, "Transit_JUPITER", "Natal_NEPTUNE") == 5.0
    assert pair_max_orb(canon, "Sun", "Pluto") == 5.0
    assert pair_max_orb(canon, "Moon", "Pluto") == 5.0
    assert pair_max_orb(canon, "Moon", "Lilith") == 3.0
    assert pair_max_orb(canon, "Moon", "NorthNode") == 3.0
    assert pair_max_orb(canon, "Transit_NorthNode", "Natal_MOON") == 3.0
    assert pair_max_orb(canon, "Sun", "ASC") == 8.0
    assert pair_max_orb(canon, "Jupiter", "SPHERE_A") == 7.0
    assert pair_max_orb(canon, "Transit_CERES", "Natal_SATURN") is None
    assert pair_max_orb(canon, "Transit_SOLAR", "Natal_SUN") is None
    assert pair_max_orb(canon, "PROGRESSED", "MOON") is None
    assert pair_max_orb(canon, None, "SUN") is None


def test_all_ten_themes_and_twelve_product_spheres_are_reachable_including_bucket_unknown_and_exact_creativity() -> None:
    canon = load_today_convergence_canon()
    digest_1 = compute_today_convergence_canon_hash()
    digest_2 = compute_today_convergence_canon_hash()
    assert len(digest_1) == 64
    assert digest_1 == digest_2

    # Every canonical narrow theme resolves deterministically to a valid (sphere, facet).
    assert len(canon.theme_canonical_order) == 10
    for theme_key in canon.theme_canonical_order:
        resolved = resolve_product_sphere(canon, theme_keys=[theme_key])
        assert resolved is not None, f"unmapped theme: {theme_key}"
        sphere, facet = resolved
        assert sphere in canon.canonical_spheres
        assert facet is not None

    # In bucket/unknown mode (no house and no technical_spheres), planet pairs map via themes
    # cleanly across all 12 canonical product spheres, including creativity.
    planets = ("SUN", "MOON", "MERCURY", "VENUS", "MARS", "JUPITER", "SATURN", "URANUS", "NEPTUNE", "PLUTO")
    reachable_bucket_unknown: set[str] = set()
    for index, source_planet in enumerate(planets):
        for target_planet in planets[index:]:
            themes = map_factor_to_theme_keys(
                canon,
                source_key=f"Transit_{source_planet}",
                target_key=f"Natal_{target_planet}",
            )
            forward = resolve_product_sphere(
                canon,
                theme_keys=themes,
                source_key=source_planet,
                target_key=target_planet,
            )
            backward = resolve_product_sphere(
                canon,
                theme_keys=list(reversed(themes)),
                source_key=target_planet,
                target_key=source_planet,
            )
            assert forward is not None
            assert forward == backward
            reachable_bucket_unknown.add(forward[0])

    # Every planet-emitted product sphere (10 of 12; home_family requires
    # home_belonging / home_family_roots / house=4 and travel requires explicit
    # travel context or houses 3/9, never planet-only Uranus change_innovation)
    # is reachable in bucket/unknown planet-pair mode.
    assert reachable_bucket_unknown == set(canon.canonical_spheres) - {"home_family", "travel"}
    assert resolve_product_sphere(canon, theme_keys=["home_belonging"]) == (
        "home_family",
        "family_roots",
    )
    assert resolve_product_sphere(canon, technical_spheres=["home_family_roots"]) == (
        "home_family",
        "family_roots",
    )
    # Uranus and Eclipse in bucket/unknown must never fabricate home_family/relocation
    # or travel/long_distance_foreign_travel without explicit travel evidence or houses 3/9.
    for src, tgt in (("URANUS", "URANUS"), ("URANUS", "JUPITER"), ("URANUS", "SATURN"), ("ECLIPSE", "SUN")):
        themes = map_factor_to_theme_keys(canon, source_key=src, target_key=tgt)
        resolved = resolve_product_sphere(canon, theme_keys=themes, source_key=src, target_key=tgt)
        assert resolved is not None
        assert resolved != ("home_family", "relocation")
        assert resolved[0] != "travel"
        assert resolved != ("travel", "long_distance_foreign_travel")

    # Explicit travel context resolves to travel (and house=9 keeps nullable facet without travel context).
    assert resolve_product_sphere(
        canon,
        context_keys=["travel"],
        theme_keys=["change_innovation"],
        source_key="URANUS",
        target_key="JUPITER",
    ) == ("travel", "long_distance_foreign_travel")
    assert resolve_product_sphere(
        canon,
        house=9,
        theme_keys=["change_innovation"],
        source_key="URANUS",
        target_key="URANUS",
    ) == ("travel", None)
    assert resolve_product_sphere(
        canon,
        house=9,
        context_keys=["travel"],
        theme_keys=["change_innovation"],
        source_key="URANUS",
        target_key="URANUS",
    ) == ("travel", "long_distance_foreign_travel")

    # Exact mode: creativity is reachable in houses 5 and 12 when creativity_visibility context is present.
    themes_sun = map_factor_to_theme_keys(canon, source_key="Transit_SUN", target_key="Natal_VENUS")
    assert resolve_product_sphere(
        canon,
        house=5,
        theme_keys=themes_sun,
        source_key="SUN",
        target_key="VENUS",
    ) == ("creativity", "self_expression")
    themes_neptune = map_factor_to_theme_keys(
        canon,
        technical_spheres=["inner_background_unconscious"],
        source_key="Transit_URANUS",
        target_key="Natal_NEPTUNE",
    )
    assert resolve_product_sphere(
        canon,
        house=12,
        technical_spheres=["inner_background_unconscious"],
        theme_keys=themes_neptune,
        source_key="URANUS",
        target_key="NEPTUNE",
    ) == ("creativity", "private_inner_creativity")


def test_exact_mode_twelve_houses_preserve_defaults_and_unknown_technical_sphere_fails_closed() -> None:
    canon = load_today_convergence_canon()
    planets = ("SUN", "MOON", "MERCURY", "VENUS", "MARS", "JUPITER", "SATURN", "URANUS", "NEPTUNE", "PLUTO")

    # Unknown technical_spheres must stay fail-closed even when valid theme_keys are passed.
    assert (
        resolve_product_sphere(
            canon,
            technical_spheres=["unknown_factor"],
            theme_keys=["direction_growth_meaning"],
            source_key="JUPITER",
            target_key="SUN",
        )
        is None
    )

    # House-only defaults across all 12 houses (crucially house=6 -> work/daily_work).
    assert resolve_product_sphere(canon, house=1) == ("sport", "physical_energy")
    assert resolve_product_sphere(canon, house=2) == ("finance", "personal_money")
    assert resolve_product_sphere(canon, house=3) == ("documents", "admin_documents")
    assert resolve_product_sphere(canon, house=4) == ("home_family", "family_roots")
    assert resolve_product_sphere(canon, house=5) == ("relationships", "romance")
    assert resolve_product_sphere(canon, house=6) == ("work", "daily_work")
    assert resolve_product_sphere(canon, house=6, technical_spheres=["work_status_achievement"]) == (
        "work",
        "daily_work",
    )
    # Medium #8: house=6 with technical_spheres=["body_energy_health"] preserves House-6
    # default ("work", "daily_work") unless explicit training/health context is present.
    assert resolve_product_sphere(canon, house=6, technical_spheres=["body_energy_health"]) == (
        "work",
        "daily_work",
    )
    assert resolve_product_sphere(
        canon,
        house=6,
        technical_spheres=["body_energy_health"],
        theme_keys=["energy_body_pacing", "creativity_visibility"],
        source_key="MARS",
        target_key="SUN",
    ) == ("work", "daily_work")
    assert resolve_product_sphere(
        canon,
        house=6,
        technical_spheres=["body_energy_health"],
        context_keys=["training"],
        source_key="MARS",
        target_key="SUN",
    ) == ("sport", "training_routine")
    assert resolve_product_sphere(canon, house=7) == ("documents", None)
    assert resolve_product_sphere(canon, house=8) == ("finance", "shared_money")
    assert resolve_product_sphere(canon, house=9) == ("documents", None)
    assert resolve_product_sphere(canon, house=10) == ("work", "career_status")
    assert resolve_product_sphere(canon, house=11) == ("friends_goals", "friends_community")
    assert resolve_product_sphere(canon, house=12) == ("health", None)

    # House 6 exact mode: ALL 100/100 planet pairs (including non-Saturn/Pluto/Mars pairs
    # like Sun-Mercury, Venus-Jupiter, Moon-Sun) resolve to ("work", "daily_work").
    for p1 in planets:
        for p2 in planets:
            themes = map_factor_to_theme_keys(
                canon,
                source_key=f"Transit_{p1}",
                target_key=f"Natal_{p2}",
                target_type="natal_planet",
                house=6,
            )
            assert resolve_product_sphere(
                canon,
                house=6,
                theme_keys=themes,
                source_key=p1,
                target_key=p2,
            ) == ("work", "daily_work"), f"House 6 degraded for {p1}-{p2}"

    # House 1 & body_energy_health: Moon stays health/general_condition; Mars/Sun stay sport/physical_energy.
    assert resolve_product_sphere(canon, house=1, source_key="MARS") == ("sport", "physical_energy")
    assert resolve_product_sphere(canon, house=1, source_key="MOON") == ("health", "general_condition")
    h1_moon_themes = map_factor_to_theme_keys(
        canon,
        technical_spheres=["body_energy_health"],
        source_key="Transit_MOON",
        target_key="Natal_VENUS",
        target_type="natal_planet",
        house=1,
    )
    assert resolve_product_sphere(
        canon,
        house=1,
        technical_spheres=["body_energy_health"],
        theme_keys=h1_moon_themes,
        source_key="MOON",
        target_key="VENUS",
    ) == ("health", "general_condition")

    # House 9: Jupiter pairs preserve study/higher_education_worldview without travel/documents cannibalization.
    for partner in ("MERCURY", "SUN", "JUPITER", "VENUS", "NEPTUNE"):
        h9_themes = map_factor_to_theme_keys(
            canon,
            source_key="Transit_JUPITER",
            target_key=f"Natal_{partner}",
            target_type="natal_planet",
            house=9,
        )
        assert resolve_product_sphere(
            canon,
            house=9,
            theme_keys=h9_themes,
            source_key="JUPITER",
            target_key=partner,
        ) == ("study", "higher_education_worldview")

    # House 4: all 100 planet pairs (including Uranus) and -> IC stay home_family/family_roots.
    for p1 in planets:
        ic_themes = map_factor_to_theme_keys(
            canon,
            source_key=f"Transit_{p1}",
            target_key="Natal_IC",
            target_type="angle",
            house=4,
        )
        assert resolve_product_sphere(
            canon,
            house=4,
            theme_keys=ic_themes,
            source_key=p1,
            target_key="IC",
        ) == ("home_family", "family_roots")
        uranus_h4 = map_factor_to_theme_keys(
            canon,
            source_key="Transit_URANUS",
            target_key=f"Natal_{p1}",
            target_type="natal_planet",
            house=4,
        )
        assert resolve_product_sphere(
            canon,
            house=4,
            theme_keys=uranus_h4,
            source_key="URANUS",
            target_key=p1,
        ) == ("home_family", "family_roots")
