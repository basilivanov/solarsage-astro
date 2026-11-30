# ############################################################################
# AI_HEADER: MODULE_TESTS_TEST_ASPECT_FIGURES_SERVICE
# ROLE: Comprehensive unit tests for aspect_figures_service.py (all 8 figures,
#       fictional points, orbs, anti-noise guard, suppression, sorting, transits).
# DEPENDENCIES: app.services.aspect_figures_service, app.schemas.natal
# GRACE_ANCHORS: []
# SLICE: W-NATAL-FULL
# ############################################################################
# START_MODULE_CONTRACT: M-TEST-ASPECT-FIGURES-SERVICE
# purpose: Verify mathematical accuracy, canonical deduplication, orb limits,
#          anti-noise hard floor, suppression rules, sorting, wrap-around, and
#          transit completion detection for aspect_figures_service.py.
# owns:
#   - apps/api/tests/test_aspect_figures_service.py
# inputs: Synthetic planetary/special-point longitude fixtures
# outputs: pytest pass/fail assertions
# dependencies:
#   - M-ASPECT-FIGURES-SERVICE
#   - M-CONTRACTS.natal
# side_effects: none
# emitted_logs: n/a (tests)
# invariants:
#   - All tests are pure and deterministic without network or DB calls.
# failure_policy: pytest assertion failure
# END_MODULE_CONTRACT: M-TEST-ASPECT-FIGURES-SERVICE

from __future__ import annotations

import random

from app.services.aspect_figures_service import (
    ZODIAC_SIGNS,
    circular_angle,
    detect_natal_figures,
    detect_transit_completed_figures,
    normalize_body_name,
)


def _body(name: str, lon: float) -> dict[str, object]:
    norm_lon = lon % 360.0
    sign = ZODIAC_SIGNS[int(norm_lon // 30.0) % 12]
    return {"name": name, "longitude": lon, "sign": sign}


# ══════════════════════════════════════════════════════════════════════
# 1. Name normalization & wrap-around geometry
# ══════════════════════════════════════════════════════════════════════


class TestNormalizationAndGeometry:
    """Verify body alias normalization and 0/360 degree wrap-around."""

    def test_normalize_aliases(self):
        assert normalize_body_name("Sun") == "Sun"
        assert normalize_body_name("Transit_Mars") == "Mars"
        assert normalize_body_name("natal_venus") == "Venus"
        assert normalize_body_name("North Node") == "NorthNode"
        assert normalize_body_name("NORTH_NODE") == "NorthNode"
        assert normalize_body_name("true_node") == "NorthNode"
        assert normalize_body_name("South Node") == "SouthNode"
        assert normalize_body_name("SOUTH_NODE") == "SouthNode"
        assert normalize_body_name("Mean_Lilith") == "Lilith"
        assert normalize_body_name("Black Moon") == "Lilith"
        assert normalize_body_name("White Moon") == "Selena"
        assert normalize_body_name("ascendant") == "ASC"
        assert normalize_body_name("Chiron") is None
        assert normalize_body_name("Pars Fortunae") is None

    def test_circular_angle_wrap_around(self):
        assert circular_angle(359.0, 1.0) == 2.0
        assert circular_angle(1.0, 359.0) == 2.0
        assert circular_angle(-2.0, 362.0) == 4.0
        assert circular_angle(10.0, 190.0) == 180.0


# ══════════════════════════════════════════════════════════════════════
# 2. All 8 classical natal configurations
# ══════════════════════════════════════════════════════════════════════


class TestEightClassicalFigures:
    """Detect all 8 classical figures with exact properties."""

    def test_grand_cross_and_suppresses_t_squares(self):
        planets = [
            _body("Sun", 10.0),     # Aries (cardinal)
            _body("Moon", 100.0),   # Cancer (cardinal)
            _body("Mars", 190.0),   # Libra (cardinal)
            _body("Saturn", 280.0), # Capricorn (cardinal)
        ]
        figs = detect_natal_figures(planets)
        assert len(figs) == 1
        gc = figs[0]
        assert gc.type == "grand_cross"
        assert gc.title_ru == "Большой крест"
        assert gc.bodies == ["Mars", "Moon", "Saturn", "Sun"]
        assert gc.element_or_modality == "cardinal"
        assert gc.real_planet_count == 4
        assert gc.special_points_included == []
        assert len(gc.edges) == 6
        assert not any(f.type == "t_square" for f in figs)

    def test_grand_cross_mixed_modality(self):
        # 29° Aries (cardinal), 1° Leo (fixed), 29° Libra (cardinal), 1° Aquarius (fixed) -> still exact cross
        planets = [
            _body("Sun", 29.0),
            _body("Moon", 121.0),
            _body("Mars", 209.0),
            _body("Saturn", 301.0),
        ]
        figs = detect_natal_figures(planets)
        assert [f.type for f in figs] == ["grand_cross"]
        assert figs[0].element_or_modality == "mixed"

    def test_kite_and_suppresses_grand_trine_and_bisextile(self):
        planets = [
            _body("Sun", 10.0),     # Aries (fire)
            _body("Jupiter", 130.0), # Leo (fire)
            _body("Mars", 250.0),   # Sagittarius (fire)
            _body("Venus", 190.0),  # Libra (air) — opposes Sun, sextiles Jupiter & Mars
        ]
        figs = detect_natal_figures(planets)
        assert len(figs) == 1
        kite = figs[0]
        assert kite.type == "kite"
        assert kite.title_ru == "Парус"
        assert kite.apex == "Venus"
        assert kite.element_or_modality == "fire"
        assert kite.avg_orb == 0.0
        assert len(kite.edges) == 6
        assert not any(f.type in ("grand_trine", "bisextile") for f in figs)

    def test_t_square_standalone(self):
        planets = [
            _body("Sun", 15.0),     # Aries (cardinal)
            _body("Moon", 196.0),   # Libra (cardinal)
            _body("Saturn", 287.0), # Capricorn (cardinal) — apex
        ]
        figs = detect_natal_figures(planets)
        assert len(figs) == 1
        tsq = figs[0]
        assert tsq.type == "t_square"
        assert tsq.title_ru == "Тау-квадрат"
        assert tsq.apex == "Saturn"
        assert tsq.element_or_modality == "cardinal"
        assert len(tsq.edges) == 3

    def test_grand_trine_wrap_around(self):
        planets = [
            _body("Sun", 358.0),    # Pisces (water)
            _body("Moon", 119.0),   # Cancer (water)
            _body("Neptune", 239.0), # Scorpio (water)
        ]
        figs = detect_natal_figures(planets)
        assert len(figs) == 1
        gt = figs[0]
        assert gt.type == "grand_trine"
        assert gt.title_ru == "Большой трин"
        assert gt.element_or_modality == "water"
        assert gt.apex is None
        assert len(gt.edges) == 3

    def test_yod(self):
        planets = [
            _body("Venus", 10.0),   # sextile with Moon (70°)
            _body("Moon", 70.0),
            _body("Pluto", 220.0),  # quincunx (150°) to Venus (210? no 150) & Moon (150)
        ]
        figs = detect_natal_figures(planets)
        assert len(figs) == 1
        yod = figs[0]
        assert yod.type == "yod"
        assert yod.title_ru == "Перст судьбы"
        assert yod.apex == "Pluto"
        assert len(yod.edges) == 3

    def test_mystic_rectangle_and_suppresses_bisextile(self):
        planets = [
            _body("Sun", 10.0),     # opp Moon (190), trine Venus (130), sextile Saturn (310)
            _body("Venus", 130.0),  # opp Saturn (310), trine Sun (10), sextile Moon (190)
            _body("Moon", 190.0),   # opp Sun (10), trine Saturn (310), sextile Venus (130)
            _body("Saturn", 310.0), # opp Venus (130), trine Moon (190), sextile Sun (10)
        ]
        figs = detect_natal_figures(planets)
        assert len(figs) == 1
        mr = figs[0]
        assert mr.type == "mystic_rectangle"
        assert mr.title_ru == "Мистический прямоугольник"
        assert mr.bodies == ["Moon", "Saturn", "Sun", "Venus"]
        assert len(mr.edges) == 6
        assert not any(f.type == "bisextile" for f in figs)

    def test_bisextile_standalone(self):
        planets = [
            _body("Sun", 10.0),
            _body("Jupiter", 130.0), # trine Sun
            _body("Mercury", 70.0),  # sextile Sun & Jupiter -> apex
        ]
        figs = detect_natal_figures(planets)
        assert len(figs) == 1
        bx = figs[0]
        assert bx.type == "bisextile"
        assert bx.title_ru == "Бисекстиль"
        assert bx.apex == "Mercury"
        assert len(bx.edges) == 3

    def test_stellium_maximal_and_wrap_around(self):
        # 4 bodies wrapping 0°/360° within 7.0° -> single maximal stellium, NO 3-body sub-stelliums
        planets = [
            _body("Sun", 356.0),
            _body("Mercury", 358.5),
            _body("Venus", 1.0),
            _body("Mars", 3.0),
        ]
        figs = detect_natal_figures(planets)
        stelliums = [f for f in figs if f.type == "stellium"]
        assert len(stelliums) == 1
        st = stelliums[0]
        assert st.title_ru == "Стеллиум"
        assert st.bodies == ["Mars", "Mercury", "Sun", "Venus"]
        assert st.span_deg == 7.0
        assert st.sign == "Pisces"

    def test_stellium_rejects_over_10_deg_wrap_around(self):
        planets = [
            _body("Sun", 355.0),
            _body("Mercury", 359.0),
            _body("Mars", 5.1),  # circular span = 10.1° > 10.0°
        ]
        figs = detect_natal_figures(planets)
        assert not any(f.type == "stellium" for f in figs)


# ══════════════════════════════════════════════════════════════════════
# 3. Fictional points (Lilith, Selena, Nodes), tight orbs, anti-noise
# ══════════════════════════════════════════════════════════════════════


class TestFictionalPointsAndAntiNoise:
    """Lilith, Selena, NorthNode, SouthNode participate with tight orbs & >= 2 real planets."""

    def test_3_planets_plus_lilith_forms_grand_cross(self):
        planets = [
            _body("Sun", 15.0),
            _body("Moon", 105.0),
            _body("Mars", 195.0),
        ]
        special_points = [_body("Mean_Lilith", 286.5)]  # orb 1.5°
        figs = detect_natal_figures(planets, special_points)
        assert [f.type for f in figs] == ["grand_cross"]
        gc = figs[0]
        assert gc.real_planet_count == 3
        assert gc.special_points_included == ["Lilith"]
        assert "Lilith" in gc.bodies

    def test_2_planets_plus_lilith_plus_selena_forms_grand_cross(self):
        planets = [
            _body("Sun", 20.0),
            _body("Saturn", 200.0),
        ]
        special_points = [
            _body("Lilith", 111.0),
            _body("Selena", 291.5),
        ]
        figs = detect_natal_figures(planets, special_points)
        assert [f.type for f in figs] == ["grand_cross"]
        assert figs[0].real_planet_count == 2
        assert figs[0].special_points_included == ["Lilith", "Selena"]

    def test_2_opposing_planets_squaring_nodal_axis_does_not_form_fake_grand_cross(self):
        planets = [
            _body("Sun", 45.0),
            _body("Mars", 225.0),
        ]
        special_points = [
            _body("North Node", 135.0),
            _body("SOUTH_NODE", 315.0),
        ]
        figs = detect_natal_figures(planets, special_points)
        # Degenerate NorthNode-SouthNode 180° axis must NEVER synthesize a Grand Cross;
        # each node individually forms its own real T-Square with Sun-Mars.
        assert not any(f.type == "grand_cross" for f in figs)
        assert [f.type for f in figs] == ["t_square", "t_square"]
        assert sorted(f.apex for f in figs) == ["NorthNode", "SouthNode"]
        assert all(f.real_planet_count == 2 for f in figs)

    def test_single_node_can_still_form_grand_cross_with_real_planets(self):
        planets = [
            _body("Sun", 45.0),
            _body("Mars", 225.0),
            _body("Venus", 315.0),
        ]
        special_points = [
            _body("North Node", 135.0),
            _body("SOUTH_NODE", 315.0),
        ]
        figs = detect_natal_figures(planets, special_points)
        grand_crosses = [f for f in figs if f.type == "grand_cross"]
        assert len(grand_crosses) == 1
        assert grand_crosses[0].bodies == ["Mars", "NorthNode", "Sun", "Venus"]
        assert grand_crosses[0].real_planet_count == 3
        assert grand_crosses[0].special_points_included == ["NorthNode"]

    def test_stellium_requires_at_least_3_real_planets(self):
        # 2 real planets + Lilith + Selena within 3° MUST NOT emit a Stellium
        figs = detect_natal_figures(
            [_body("Sun", 10.0), _body("Moon", 11.0)],
            [_body("Lilith", 12.0), _body("Selena", 13.0)],
        )
        assert not any(f.type == "stellium" for f in figs)

        # 3 real planets + Lilith within 3° DOES emit a valid Stellium
        valid = detect_natal_figures(
            [_body("Sun", 10.0), _body("Moon", 11.0), _body("Mercury", 12.0)],
            [_body("Lilith", 13.0)],
        )
        stelliums = [f for f in valid if f.type == "stellium"]
        assert len(stelliums) == 1
        assert stelliums[0].real_planet_count == 3

    def test_stellium_merges_overlapping_windows(self):
        # Planets spaced every 5° (0°, 5°, 10°, 15°): [0,5,10] and [5,10,15] overlap -> 1 merged cluster
        planets = [
            _body("Sun", 0.0),
            _body("Mercury", 5.0),
            _body("Venus", 10.0),
            _body("Mars", 15.0),
        ]
        figs = detect_natal_figures(planets)
        stelliums = [f for f in figs if f.type == "stellium"]
        assert len(stelliums) == 1
        st = stelliums[0]
        assert st.bodies == ["Mars", "Mercury", "Sun", "Venus"]
        assert st.span_deg == 15.0

        # Same overlapping-merge guarantee across 0°/360° wrap-around (350°, 355°, 0°, 5°)
        wrap_planets = [
            _body("Sun", 350.0),
            _body("Mercury", 355.0),
            _body("Venus", 0.0),
            _body("Mars", 5.0),
        ]
        wrap_figs = detect_natal_figures(wrap_planets)
        wrap_stelliums = [f for f in wrap_figs if f.type == "stellium"]
        assert len(wrap_stelliums) == 1
        assert wrap_stelliums[0].span_deg == 15.0

    def test_stellium_edges_distinguish_conjunction_from_stellium_cluster(self):
        # Real planets at 0°, 5°, 9.5°: 0-5 and 5-9.5 are conjunctions (<= 8°),
        # while 0-9.5 exceeds conjunction orb (> 8°) -> must be labeled stellium_cluster.
        figs_real = detect_natal_figures(
            [_body("Sun", 0.0), _body("Mercury", 5.0), _body("Venus", 9.5)]
        )
        assert len(figs_real) == 1
        edge_types_real = {(e.planet_a, e.planet_b): e.aspect_type for e in figs_real[0].edges}
        assert edge_types_real[("Mercury", "Sun")] == "conjunction"
        assert edge_types_real[("Mercury", "Venus")] == "conjunction"
        assert edge_types_real[("Sun", "Venus")] == "stellium_cluster"

        # Fictional point max orb is 3°: Lilith at 8.5° has > 3° orb to Sun(0), Moon(2), Mercury(4)
        figs_fictional = detect_natal_figures(
            [_body("Sun", 0.0), _body("Moon", 2.0), _body("Mercury", 4.0)],
            [_body("Lilith", 8.5)],
        )
        # Note window [0, 2, 4, 8.5] has span 8.5° <= 10° and merges with [2, 4, 8.5]
        stelliums = [f for f in figs_fictional if f.type == "stellium"]
        assert len(stelliums) == 1
        edge_types_fic = {(e.planet_a, e.planet_b): e.aspect_type for e in stelliums[0].edges}
        assert edge_types_fic[("Mercury", "Moon")] == "conjunction"
        assert edge_types_fic[("Lilith", "Mercury")] == "stellium_cluster"
        assert edge_types_fic[("Lilith", "Moon")] == "stellium_cluster"
        assert edge_types_fic[("Lilith", "Sun")] == "stellium_cluster"

    def test_selena_completes_kite_and_yod(self):
        # Grand Trine Sun(10), Jupiter(130), Mars(250) + Selena(191.0) apex -> Kite
        planets = [_body("Sun", 10.0), _body("Jupiter", 130.0), _body("Mars", 250.0)]
        special_points = [_body("White Moon", 191.0)]
        figs = detect_natal_figures(planets, special_points)
        assert [f.type for f in figs] == ["kite"]
        assert figs[0].apex == "Selena"
        assert figs[0].special_points_included == ["Selena"]

        # Yod: Sun(10), Venus(70) sextile, Selena(220) quincunx apex (exact 0° orb <= 2.0°)
        yod_figs = detect_natal_figures(
            [_body("Sun", 10.0), _body("Venus", 70.0)],
            [_body("Selena", 220.0)],
        )
        assert [f.type for f in yod_figs] == ["yod"]
        assert yod_figs[0].apex == "Selena"

    def test_fictional_tight_orb_enforcement(self):
        # Major aspects with fictional point require <= 3.0° (even though real square is 7.0°)
        planets = [_body("Sun", 10.0), _body("Mars", 190.0)]
        ok_figs = detect_natal_figures(planets, [_body("Lilith", 103.0)])  # orb 3.0°
        assert [f.type for f in ok_figs] == ["t_square"]

        too_wide_figs = detect_natal_figures(planets, [_body("Lilith", 103.1)])  # orb 3.1°
        assert too_wide_figs == []

        # Minor aspect (sextile/quincunx) with fictional point requires <= 2.0°
        bx_ok = detect_natal_figures(
            [_body("Sun", 10.0), _body("Jupiter", 130.0)],
            [_body("NorthNode", 72.0)],  # sextile orb 2.0°
        )
        assert [f.type for f in bx_ok] == ["bisextile"]

        bx_wide = detect_natal_figures(
            [_body("Sun", 10.0), _body("Jupiter", 130.0)],
            [_body("NorthNode", 72.1)],  # sextile orb 2.1°
        )
        assert bx_wide == []

    def test_anti_noise_rejects_fewer_than_2_real_planets(self):
        # 1 real planet + 3 fictional points forming Grand Cross -> MUST NOT emit
        figs = detect_natal_figures(
            [_body("Sun", 10.0)],
            [
                _body("Lilith", 100.0),
                _body("Selena", 190.0),
                _body("NorthNode", 280.0),
            ],
        )
        assert figs == []

        # 0 real planets + 4 fictional points -> MUST NOT emit
        zero_real = detect_natal_figures(
            [],
            [
                _body("Lilith", 10.0),
                _body("Selena", 100.0),
                _body("NorthNode", 190.0),
                _body("SouthNode", 280.0),
            ],
        )
        assert zero_real == []

        # 1 real planet + 2 fictional points within 3° -> stellium MUST NOT emit
        fake_stellium = detect_natal_figures(
            [_body("Sun", 10.0)],
            [_body("Lilith", 11.0), _body("Selena", 12.0)],
        )
        assert fake_stellium == []

    def test_nodes_passed_in_planets_not_counted_as_real_planets(self):
        # Legacy sidecar fixtures place North Node / South Node inside planets[]
        figs = detect_natal_figures(
            [
                _body("Sun", 10.0),
                _body("North Node", 100.0),
                _body("South Node", 280.0),
            ],
            [_body("Lilith", 190.0)],
        )
        # Only 1 real planet (Sun) -> anti-noise floor must reject!
        assert figs == []


# ══════════════════════════════════════════════════════════════════════
# 4. Priority sorting, canonical deduplication, angles option
# ══════════════════════════════════════════════════════════════════════


class TestSortingDeduplicationAndAngles:
    """Verify priority sorting, shuffle invariance, and optional angles."""

    def test_priority_order_all_types_sorted_and_deterministic(self):
        # Construct isolated clusters spread cleanly so aspects don't cross-interact:
        # Actually test direct shuffle invariance + priority invariant on multi-figure chart
        planets = [
            # Grand Cross (10, 100, 190, 280)
            _body("Sun", 10.0),
            _body("Moon", 100.0),
            _body("Mars", 190.0),
            _body("Saturn", 280.0),
            # Standalone Bisextile: Venus(30), Jupiter(150), Mercury(90? Wait: 90 squares Moon 100->10)
            # Let's place Stellium at 42, 43, 44 with no cross-aspects? 42 vs 100 = 58 (sextile), avoid:
            _body("Uranus", 21.0),
            _body("Neptune", 22.0),
            _body("Pluto", 23.0),
            # 21 vs 100 = 79 (none), 21 vs 190 = 169 (none), 21 vs 280 = 101 (none), 21 vs 10 = 11 (none)
        ]
        # Verify Grand Cross comes before Stellium, and shuffling input order yields identical output
        baseline = detect_natal_figures(planets)
        assert [f.type for f in baseline] == ["grand_cross", "stellium"]

        rng = random.Random(42)
        for _ in range(5):
            shuffled = list(planets)
            rng.shuffle(shuffled)
            assert detect_natal_figures(shuffled) == baseline

    def test_include_angles_default_false_vs_true(self):
        planets = [_body("Sun", 10.0), _body("Moon", 190.0)]
        special_points = [
            _body("ASC", 100.0),
            _body("DSC", 280.0),
        ]
        assert detect_natal_figures(planets, special_points) == []

        with_angles = detect_natal_figures(planets, special_points, include_angles=True)
        assert [f.type for f in with_angles] == ["grand_cross"]
        assert set(with_angles[0].bodies) == {"ASC", "DSC", "Moon", "Sun"}


# ══════════════════════════════════════════════════════════════════════
# 5. Transit completion detection
# ══════════════════════════════════════════════════════════════════════


class TestTransitCompletedFigures:
    """Verify detect_transit_completed_figures with tight orbs & fictional points."""

    def test_transit_closes_natal_t_square_into_grand_cross(self):
        natal_planets = [
            _body("Sun", 10.0),
            _body("Moon", 100.0),
            _body("Mars", 190.0),
        ]
        # Transiting Saturn at 281.5° (1.5° orb <= 2.5°) closes Grand Cross
        transit_planets = [_body("Saturn", 281.5)]
        figs = detect_transit_completed_figures(natal_planets, [], transit_planets, [])
        assert len(figs) == 1
        gc = figs[0]
        assert gc.type == "grand_cross"
        assert gc.is_transit_completion is True
        assert gc.trigger_body == "Saturn"
        assert gc.bodies == ["Mars", "Moon", "Saturn", "Sun"]
        assert not any(f.type == "t_square" for f in figs)

    def test_transit_real_orb_limit_2_5_deg(self):
        natal_planets = [_body("Sun", 10.0), _body("Moon", 190.0)]
        # T-Square apex at 102.5° (<= 2.5°) -> detected; at 102.6° (> 2.5°) -> rejected
        ok = detect_transit_completed_figures(natal_planets, [], [_body("Jupiter", 102.5)], [])
        assert [f.type for f in ok] == ["t_square"]
        assert ok[0].trigger_body == "Jupiter"
        assert ok[0].is_transit_completion is True

        too_wide = detect_transit_completed_figures(natal_planets, [], [_body("Jupiter", 102.6)], [])
        assert too_wide == []

    def test_transit_fictional_orb_limit_1_5_deg_with_natal_lilith(self):
        # Natal Sun(10) and Natal Lilith(190) opposed (0° orb <= 3.0° natal orb).
        # Transiting Moon at 101.5° (1.5° orb to both Sun and Lilith) closes T-Square!
        natal_planets = [_body("Sun", 10.0)]
        natal_sp = [_body("Lilith", 190.0)]

        ok = detect_transit_completed_figures(
            natal_planets,
            natal_sp,
            [_body("Moon", 101.5)],
            [],
        )
        assert len(ok) == 1
        assert ok[0].type == "t_square"
        assert ok[0].special_points_included == ["Lilith"]
        assert ok[0].real_planet_count == 2

        # Orb 1.6° to Lilith exceeds 1.5° transit-fictional threshold
        too_wide = detect_transit_completed_figures(
            natal_planets,
            natal_sp,
            [_body("Moon", 101.6)],
            [],
        )
        assert too_wide == []

    def test_transit_completes_kite_and_yod_and_grand_trine(self):
        # Natal Grand Trine -> transiting Venus completes Kite
        natal_gt = [_body("Sun", 10.0), _body("Jupiter", 130.0), _body("Mars", 250.0)]
        kite_figs = detect_transit_completed_figures(natal_gt, [], [_body("Venus", 191.0)], [])
        assert [f.type for f in kite_figs] == ["kite"]
        assert kite_figs[0].apex == "Venus"

        # Natal Grand Trine incomplete (2 planets) -> transiting Venus completes Grand Trine
        gt_figs = detect_transit_completed_figures(
            [_body("Sun", 10.0), _body("Jupiter", 130.0)],
            [],
            [_body("Venus", 250.5)],
            [],
        )
        assert [f.type for f in gt_figs] == ["grand_trine"]

        # Natal sextile -> transiting Pluto completes Yod
        yod_figs = detect_transit_completed_figures(
            [_body("Venus", 10.0), _body("Mars", 70.0)],
            [],
            [_body("Pluto", 220.5)],
            [],
        )
        assert [f.type for f in yod_figs] == ["yod"]
        assert yod_figs[0].apex == "Pluto"

    def test_transit_same_body_collision_disambiguates_display_label(self):
        # Transiting Mars squares Natal Sun (10) & Natal Mars (190) -> must disambiguate Transit_Mars
        figs = detect_transit_completed_figures(
            [_body("Sun", 10.0), _body("Mars", 190.0)],
            [],
            [_body("Transit_Mars", 100.5)],
            [],
        )
        assert len(figs) == 1
        assert figs[0].trigger_body == "Mars"
        assert figs[0].apex == "Transit_Mars"
        assert figs[0].bodies == ["Mars", "Sun", "Transit_Mars"]

    def test_transit_anti_noise_rejects_under_2_real_planets(self):
        # Natal Sun (1 real) + Natal Selena + Transiting Lilith (0 real) -> only 1 real planet -> reject
        figs = detect_transit_completed_figures(
            [_body("Sun", 10.0)],
            [_body("Selena", 190.0)],
            [],
            [_body("Lilith", 100.0)],
        )
        assert figs == []

    def test_transit_nodal_return_opposition_does_not_fabricate_grand_cross(self):
        # Natal opposing planets Sun(45)/Mars(225) squaring natal nodes (135/315),
        # plus Transit NorthNode at 135° opposing natal SouthNode(315°), must NOT
        # synthesize a degenerate Grand Cross across the nodal axis.
        figs = detect_transit_completed_figures(
            [_body("Sun", 45.0), _body("Mars", 225.0)],
            [_body("NorthNode", 135.0), _body("SouthNode", 315.0)],
            [],
            [_body("NorthNode", 135.0), _body("SouthNode", 315.0)],
        )
        assert not any(f.type == "grand_cross" for f in figs)
