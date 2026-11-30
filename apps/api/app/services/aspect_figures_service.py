# ############################################################################
# AI_HEADER: MODULE_ASPECT_FIGURES_SERVICE
# ROLE: Pure deterministic detection of classical natal and transit-completed
#       aspect figures (configurations), including Mean Lilith, Selena,
#       and Lunar Nodes.
# DEPENDENCIES: app.schemas.natal
# GRACE_ANCHORS: [BODY_NORMALIZATION, GEOMETRY_ORBS, NATAL_FIGURES, TRANSIT_COMPLETION]
# SLICE: W-NATAL-FULL
# ############################################################################

# START_MODULE_CONTRACT: M-ASPECT-FIGURES-SERVICE
# purpose: Detect classical astrological aspect configurations (Grand Cross,
#          Kite, T-Square, Grand Trine, Yod, Mystic Rectangle, Bisextile,
#          Stellium) across natal planets and fictional points, plus
#          transit-completed aspect figures triggered by transiting bodies.
# owns:
#   - apps/api/app/services/aspect_figures_service.py
# inputs:
#   - Natal planets and special points (dicts or schema objects with name, longitude, sign)
#   - Optional transiting planets and special points for transit completion detection
# outputs:
#   - list[NatalAspectFigure] sorted deterministically by priority, avg_orb, and id
# dependencies:
#   - M-CONTRACTS.natal (NatalAspectFigure, NatalAspectFigureEdge)
# side_effects: none (pure deterministic computation)
# emitted_logs: none
# invariants:
#   - Every emitted figure has real_planet_count >= 2 (planets in Sun..Pluto);
#     stelliums require real_planet_count >= 3, and overlapping/touching
#     <= 10.0 deg windows merge into a single cohesive cluster.
#   - Degenerate NorthNode-SouthNode opposition edge is excluded from graphs
#     so nodal polarity alone never synthesizes fake figures.
#   - Fictional points (Lilith, Selena, NorthNode, SouthNode) use tighter orbs:
#     <= 3.0 deg for major aspects, <= 2.0 deg for sextile/quincunx.
#   - Transit-to-natal edges use <= 2.5 deg (real) and <= 1.5 deg (fictional/angle).
#   - Longitude differences handle 0/360 deg wrap-around cleanly.
#   - Redundant sub-figures are suppressed:
#     T-Square subset of Grand Cross, Grand Trine subset of Kite,
#     Bisextile subset of Kite or Mystic Rectangle, strict sub-clusters of Stellium.
#   - Canonical deduplication: each combination of bodies is emitted at most once per type.
# failure_policy: ignores unrecognized points; raises ValueError only on invalid inputs if unrecoverable.
# END_MODULE_CONTRACT: M-ASPECT-FIGURES-SERVICE

# START_MODULE_MAP: M-ASPECT-FIGURES-SERVICE
# public_entrypoints:
#   - normalize_body_name
#   - circular_angle
#   - detect_natal_figures
#   - detect_transit_completed_figures
# semantic_blocks:
#   - BODY_NORMALIZATION: canonical naming and classification of bodies
#   - GEOMETRY_ORBS: wrap-around angle math, zodiac/element/modality helpers, and orb checks
#   - NATAL_FIGURES: 8 classical figure detectors and stellium clustering
#   - TRANSIT_COMPLETION: transit-completed Grand Cross, Kite, T-Square, Grand Trine, Yod
# owned_tests:
#   - apps/api/tests/test_aspect_figures_service.py
# END_MODULE_MAP: M-ASPECT-FIGURES-SERVICE

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Literal, Sequence

from app.schemas.natal import NatalAspectFigure, NatalAspectFigureEdge

FigureType = Literal[
    "grand_cross",
    "kite",
    "t_square",
    "grand_trine",
    "yod",
    "mystic_rectangle",
    "bisextile",
    "stellium",
]

ZODIAC_SIGNS: tuple[str, ...] = (
    "Aries",
    "Taurus",
    "Gemini",
    "Cancer",
    "Leo",
    "Virgo",
    "Libra",
    "Scorpio",
    "Sagittarius",
    "Capricorn",
    "Aquarius",
    "Pisces",
)

REAL_PLANETS: tuple[str, ...] = (
    "Sun",
    "Moon",
    "Mercury",
    "Venus",
    "Mars",
    "Jupiter",
    "Saturn",
    "Uranus",
    "Neptune",
    "Pluto",
)
REAL_PLANET_SET: frozenset[str] = frozenset(REAL_PLANETS)

FICTIONAL_POINTS: tuple[str, ...] = (
    "Lilith",
    "Selena",
    "NorthNode",
    "SouthNode",
)
FICTIONAL_POINT_SET: frozenset[str] = frozenset(FICTIONAL_POINTS)

ANGLE_POINTS: tuple[str, ...] = ("ASC", "MC", "DSC", "IC")
ANGLE_POINT_SET: frozenset[str] = frozenset(ANGLE_POINTS)

FIGURE_TITLES_RU: dict[str, str] = {
    "grand_cross": "Большой крест",
    "kite": "Парус",
    "t_square": "Тау-квадрат",
    "grand_trine": "Большой трин",
    "yod": "Перст судьбы",
    "mystic_rectangle": "Мистический прямоугольник",
    "stellium": "Стеллиум",
    "bisextile": "Бисекстиль",
}

FIGURE_PRIORITY: dict[str, int] = {
    "grand_cross": 0,
    "kite": 1,
    "t_square": 2,
    "grand_trine": 3,
    "yod": 4,
    "mystic_rectangle": 5,
    "stellium": 6,
    "bisextile": 7,
}

ASPECT_ANGLES: dict[str, float] = {
    "conjunction": 0.0,
    "sextile": 60.0,
    "square": 90.0,
    "trine": 120.0,
    "quincunx": 150.0,
    "opposition": 180.0,
}

NATAL_REAL_ORBS: dict[str, float] = {
    "conjunction": 8.0,
    "opposition": 8.0,
    "trine": 8.0,
    "square": 7.0,
    "sextile": 6.0,
    "quincunx": 3.0,
}

_MAJOR_ASPECTS: frozenset[str] = frozenset({"conjunction", "opposition", "trine", "square"})

_ELEMENT_BY_SIGN: dict[str, str] = {
    "Aries": "fire",
    "Leo": "fire",
    "Sagittarius": "fire",
    "Taurus": "earth",
    "Virgo": "earth",
    "Capricorn": "earth",
    "Gemini": "air",
    "Libra": "air",
    "Aquarius": "air",
    "Cancer": "water",
    "Scorpio": "water",
    "Pisces": "water",
}

_MODALITY_BY_SIGN: dict[str, str] = {
    "Aries": "cardinal",
    "Cancer": "cardinal",
    "Libra": "cardinal",
    "Capricorn": "cardinal",
    "Taurus": "fixed",
    "Leo": "fixed",
    "Scorpio": "fixed",
    "Aquarius": "fixed",
    "Gemini": "mutable",
    "Virgo": "mutable",
    "Sagittarius": "mutable",
    "Pisces": "mutable",
}

_BODY_ALIASES: dict[str, str] = {
    "sun": "Sun",
    "moon": "Moon",
    "mercury": "Mercury",
    "venus": "Venus",
    "mars": "Mars",
    "jupiter": "Jupiter",
    "saturn": "Saturn",
    "uranus": "Uranus",
    "neptune": "Neptune",
    "pluto": "Pluto",
    "lilith": "Lilith",
    "meanlilith": "Lilith",
    "lilithmean": "Lilith",
    "blackmoon": "Lilith",
    "blackmoonlilith": "Lilith",
    "selena": "Selena",
    "whitemoon": "Selena",
    "whitemoonselena": "Selena",
    "selenawhitemoon": "Selena",
    "northnode": "NorthNode",
    "northnodetrue": "NorthNode",
    "northnodemean": "NorthNode",
    "truenode": "NorthNode",
    "meannode": "NorthNode",
    "rahu": "NorthNode",
    "southnode": "SouthNode",
    "southnodetrue": "SouthNode",
    "southnodemean": "SouthNode",
    "ketu": "SouthNode",
    "asc": "ASC",
    "ascendant": "ASC",
    "mc": "MC",
    "midheaven": "MC",
    "dsc": "DSC",
    "desc": "DSC",
    "descendant": "DSC",
    "ic": "IC",
    "imumcoeli": "IC",
}

STELLIUM_MAX_SPAN_DEG = 10.0
MIN_REAL_PLANETS_IN_FIGURE = 2
STELLIUM_MIN_REAL_PLANETS = 3


@dataclass(frozen=True, slots=True)
class _ChartBody:
    canonical_name: str
    display_name: str
    longitude: float
    sign: str
    is_real_planet: bool
    is_fictional: bool
    is_angle: bool


# START_BLOCK: BODY_NORMALIZATION
def normalize_body_name(name: str | None) -> str | None:
    # START_FUNCTION_CONTRACT: F-M-ASPECT-FIGURES-SERVICE.normalize_body_name
    # purpose: Normalize raw planet, fictional point, or angle names/aliases to canonical IDs.
    # inputs: name (str | None) — e.g., "North Node", "NORTH_NODE", "Transit_Lilith", "Sun"
    # returns: Canonical body name ("Sun".."Pluto", "Lilith", "Selena", "NorthNode", "SouthNode",
    #          "ASC", "MC", "DSC", "IC") or None if not a participating figure body.
    # side_effects: none
    # emitted_logs: none
    # error_behavior: returns None for unknown/empty names; never raises.
    # END_FUNCTION_CONTRACT: F-M-ASPECT-FIGURES-SERVICE.normalize_body_name
    if not name:
        return None
    raw = str(name).strip()
    lowered = raw.casefold()
    for prefix in ("transit_", "natal_"):
        if lowered.startswith(prefix):
            raw = raw[len(prefix):]
            break
    compact = raw.replace(" ", "").replace("_", "").replace("-", "").casefold()
    return _BODY_ALIASES.get(compact)


def _get_field(item: Any, field: str, default: Any = None) -> Any:
    if isinstance(item, dict):
        return item.get(field, default)
    return getattr(item, field, default)


def _sign_for_longitude(longitude: float) -> str:
    return ZODIAC_SIGNS[int((longitude % 360.0) // 30.0) % 12]


def _extract_bodies(
    planets: Sequence[Any],
    special_points: Sequence[Any],
    *,
    include_angles: bool,
    angles: Sequence[Any] = (),
    display_overrides: dict[str, str] | None = None,
) -> list[_ChartBody]:
    """Extract, normalize, classify, and deduplicate participating chart bodies."""
    by_name: dict[str, _ChartBody] = {}
    sources: list[Any] = [*planets, *special_points]
    if include_angles and angles:
        sources.extend(angles)

    for entry in sources:
        raw_name = _get_field(entry, "name")
        canonical = normalize_body_name(raw_name)
        if canonical is None:
            continue
        is_angle = canonical in ANGLE_POINT_SET
        if is_angle and not include_angles:
            continue

        raw_lon = _get_field(entry, "longitude")
        if raw_lon is None:
            continue
        lon = float(raw_lon) % 360.0

        raw_sign = _get_field(entry, "sign")
        sign = str(raw_sign).strip() if raw_sign else _sign_for_longitude(lon)
        if sign not in _ELEMENT_BY_SIGN:
            sign = _sign_for_longitude(lon)

        if canonical in by_name:
            continue

        display_name = canonical
        if display_overrides and canonical in display_overrides:
            display_name = display_overrides[canonical]

        by_name[canonical] = _ChartBody(
            canonical_name=canonical,
            display_name=display_name,
            longitude=lon,
            sign=sign,
            is_real_planet=canonical in REAL_PLANET_SET,
            is_fictional=canonical in FICTIONAL_POINT_SET,
            is_angle=is_angle,
        )

    return sorted(by_name.values(), key=lambda b: b.canonical_name)
# END_BLOCK: BODY_NORMALIZATION


# START_BLOCK: GEOMETRY_ORBS
def circular_angle(lon1: float, lon2: float) -> float:
    # START_FUNCTION_CONTRACT: F-M-ASPECT-FIGURES-SERVICE.circular_angle
    # purpose: Compute shortest angular separation in degrees [0, 180] with 0/360 wrap-around.
    # inputs: lon1 (float), lon2 (float)
    # returns: float in [0.0, 180.0]
    # side_effects: none
    # emitted_logs: none
    # error_behavior: pure math; never raises on finite floats.
    # END_FUNCTION_CONTRACT: F-M-ASPECT-FIGURES-SERVICE.circular_angle
    diff = abs((lon1 % 360.0) - (lon2 % 360.0)) % 360.0
    return min(diff, 360.0 - diff)


def _natal_max_orb(body_a: _ChartBody, body_b: _ChartBody, aspect_type: str) -> float:
    base_orb = NATAL_REAL_ORBS[aspect_type]
    if body_a.is_real_planet and body_b.is_real_planet:
        return base_orb
    fictional_cap = 3.0 if aspect_type in _MAJOR_ASPECTS else 2.0
    return min(base_orb, fictional_cap)


def _transit_max_orb(body_a: _ChartBody, body_b: _ChartBody) -> float:
    if body_a.is_real_planet and body_b.is_real_planet:
        return 2.5
    return 1.5


def _match_aspect(
    body_a: _ChartBody,
    body_b: _ChartBody,
    *,
    is_transit_pair: bool = False,
) -> tuple[str, float] | None:
    sep = circular_angle(body_a.longitude, body_b.longitude)
    for aspect_type, target_angle in ASPECT_ANGLES.items():
        orb = abs(sep - target_angle)
        max_orb = (
            _transit_max_orb(body_a, body_b)
            if is_transit_pair
            else _natal_max_orb(body_a, body_b, aspect_type)
        )
        if orb <= max_orb + 1e-9:
            return aspect_type, orb
    return None


def _group_element(nodes: Sequence[_ChartBody]) -> str:
    elements = {_ELEMENT_BY_SIGN.get(node.sign, "") for node in nodes}
    elements.discard("")
    if len(elements) == 1:
        return next(iter(elements))
    return "mixed"


def _group_modality(nodes: Sequence[_ChartBody]) -> str:
    modalities = {_MODALITY_BY_SIGN.get(node.sign, "") for node in nodes}
    modalities.discard("")
    if len(modalities) == 1:
        return next(iter(modalities))
    return "mixed"


def _build_edge(
    bodies: Sequence[_ChartBody],
    u: int,
    v: int,
    aspect_type: str,
    orb: float,
) -> NatalAspectFigureEdge:
    name_a, name_b = sorted((bodies[u].display_name, bodies[v].display_name))
    return NatalAspectFigureEdge(
        planet_a=name_a,
        planet_b=name_b,
        aspect_type=aspect_type,
        orb=round(orb, 2),
    )


def _assemble_figure(
    *,
    figure_type: FigureType,
    member_nodes: Sequence[_ChartBody],
    edges: list[tuple[str, float]],
    raw_edge_objects: list[NatalAspectFigureEdge],
    apex_node: _ChartBody | None = None,
    element_or_modality: str | None = None,
    sign: str | None = None,
    span_deg: float | None = None,
    is_transit_completion: bool = False,
    trigger_body: str | None = None,
) -> NatalAspectFigure:
    real_planet_count = sum(1 for node in member_nodes if node.is_real_planet)
    special_points_included = sorted(
        {node.canonical_name for node in member_nodes if node.is_fictional}
    )
    body_labels = sorted(node.display_name for node in member_nodes)
    sorted_edges = sorted(
        raw_edge_objects,
        key=lambda e: (e.planet_a, e.planet_b, e.aspect_type),
    )
    avg_orb = round(sum(orb for _, orb in edges) / len(edges), 2) if edges else 0.0

    if is_transit_completion and trigger_body is not None:
        figure_id = f"transit:{trigger_body}:{figure_type}:{'-'.join(body_labels)}"
    else:
        figure_id = f"{figure_type}:{'-'.join(body_labels)}"

    return NatalAspectFigure(
        id=figure_id,
        type=figure_type,
        title_ru=FIGURE_TITLES_RU[figure_type],
        bodies=body_labels,
        edges=sorted_edges,
        apex=apex_node.display_name if apex_node is not None else None,
        avg_orb=avg_orb,
        real_planet_count=real_planet_count,
        special_points_included=special_points_included,
        element_or_modality=element_or_modality,
        sign=sign,
        span_deg=span_deg,
        is_transit_completion=is_transit_completion,
        trigger_body=trigger_body,
    )


def _sort_figures(figures: Sequence[NatalAspectFigure]) -> list[NatalAspectFigure]:
    return sorted(
        figures,
        key=lambda fig: (FIGURE_PRIORITY[fig.type], fig.avg_orb, fig.id),
    )
# END_BLOCK: GEOMETRY_ORBS


# START_BLOCK: NATAL_FIGURES
def _build_natal_aspect_graph(
    bodies: Sequence[_ChartBody],
) -> dict[str, dict[int, dict[int, float]]]:
    graph: dict[str, dict[int, dict[int, float]]] = {
        aspect_type: {idx: {} for idx in range(len(bodies))}
        for aspect_type in ASPECT_ANGLES
    }
    n = len(bodies)
    for i in range(n):
        for j in range(i + 1, n):
            if {bodies[i].canonical_name, bodies[j].canonical_name} == {"NorthNode", "SouthNode"}:
                continue
            matched = _match_aspect(bodies[i], bodies[j], is_transit_pair=False)
            if matched is None:
                continue
            aspect_type, orb = matched
            graph[aspect_type][i][j] = orb
            graph[aspect_type][j][i] = orb
    return graph


def _circular_cluster_span_and_midpoint(longitudes: Sequence[float]) -> tuple[float, float]:
    sorted_lons = sorted(lon % 360.0 for lon in longitudes)
    k = len(sorted_lons)
    if k <= 1:
        return 0.0, sorted_lons[0] if sorted_lons else 0.0

    max_gap = -1.0
    max_gap_idx = 0
    for idx in range(k):
        next_lon = sorted_lons[idx + 1] if idx + 1 < k else sorted_lons[0] + 360.0
        gap = next_lon - sorted_lons[idx]
        if gap > max_gap:
            max_gap = gap
            max_gap_idx = idx

    span = max(0.0, 360.0 - max_gap)
    start_lon = sorted_lons[(max_gap_idx + 1) % k]
    midpoint_lon = (start_lon + span / 2.0) % 360.0
    return span, midpoint_lon


def _collect_stelliums(bodies: Sequence[_ChartBody]) -> list[NatalAspectFigure]:
    if len(bodies) < 3:
        return []

    indexed_sorted = sorted(
        enumerate(bodies),
        key=lambda item: (item[1].longitude, item[1].canonical_name),
    )
    n = len(indexed_sorted)
    extended: list[tuple[float, int]] = [
        (body.longitude, orig_idx) for orig_idx, body in indexed_sorted
    ] + [
        (body.longitude + 360.0, orig_idx) for orig_idx, body in indexed_sorted
    ]

    candidate_windows: set[frozenset[int]] = set()
    for start in range(n):
        start_lon = extended[start][0]
        end = start
        while end + 1 < start + n and (extended[end + 1][0] - start_lon) <= STELLIUM_MAX_SPAN_DEG + 1e-9:
            end += 1
        member_indices = frozenset(extended[k][1] for k in range(start, end + 1))
        if len(member_indices) < 3:
            continue
        real_count = sum(1 for idx in member_indices if bodies[idx].is_real_planet)
        if real_count < STELLIUM_MIN_REAL_PLANETS:
            continue
        candidate_windows.add(member_indices)

    if not candidate_windows:
        return []

    # Merge overlapping or touching (sharing at least one body) <= 10 deg
    # candidate windows into single cohesive stellium clusters.
    ordered_windows = sorted(candidate_windows, key=lambda s: tuple(sorted(s)))
    visited: list[bool] = [False] * len(ordered_windows)
    merged_clusters: list[frozenset[int]] = []
    for i in range(len(ordered_windows)):
        if visited[i]:
            continue
        visited[i] = True
        queue = [i]
        merged: set[int] = set(ordered_windows[i])
        while queue:
            cur_window = ordered_windows[queue.pop()]
            for j in range(len(ordered_windows)):
                if not visited[j] and (cur_window & ordered_windows[j]):
                    visited[j] = True
                    merged.update(ordered_windows[j])
                    queue.append(j)
        merged_clusters.append(frozenset(merged))

    merged_clusters.sort(key=lambda s: tuple(sorted(s)))

    figures: list[NatalAspectFigure] = []
    for cluster in merged_clusters:
        ordered_indices = sorted(cluster)
        member_nodes = [bodies[idx] for idx in ordered_indices]
        span, midpoint_lon = _circular_cluster_span_and_midpoint(
            [node.longitude for node in member_nodes]
        )

        sign_counts = Counter(node.sign for node in member_nodes)
        max_count = max(sign_counts.values())
        top_signs = [s for s, cnt in sign_counts.items() if cnt == max_count]
        if len(top_signs) == 1:
            dominant_sign = top_signs[0]
        else:
            midpoint_sign = _sign_for_longitude(midpoint_lon)
            dominant_sign = midpoint_sign if midpoint_sign in top_signs else sorted(top_signs)[0]

        edge_orbs: list[tuple[str, float]] = []
        edge_objects: list[NatalAspectFigureEdge] = []
        for pos_i in range(len(ordered_indices)):
            for pos_j in range(pos_i + 1, len(ordered_indices)):
                u = ordered_indices[pos_i]
                v = ordered_indices[pos_j]
                pair_orb = circular_angle(bodies[u].longitude, bodies[v].longitude)
                matched = _match_aspect(bodies[u], bodies[v], is_transit_pair=False)
                if matched is not None and matched[0] == "conjunction":
                    edge_type = "conjunction"
                    edge_orb = matched[1]
                else:
                    edge_type = "stellium_cluster"
                    edge_orb = pair_orb
                edge_orbs.append((edge_type, edge_orb))
                edge_objects.append(_build_edge(bodies, u, v, edge_type, edge_orb))

        figures.append(
            _assemble_figure(
                figure_type="stellium",
                member_nodes=member_nodes,
                edges=edge_orbs,
                raw_edge_objects=edge_objects,
                apex_node=None,
                element_or_modality=None,
                sign=dominant_sign,
                span_deg=round(span, 2),
            )
        )

    return figures


def detect_natal_figures(
    planets: Sequence[Any],
    special_points: Sequence[Any] = (),
    *,
    include_angles: bool = False,
    angles: Sequence[Any] = (),
) -> list[NatalAspectFigure]:
    # START_FUNCTION_CONTRACT: F-M-ASPECT-FIGURES-SERVICE.detect_natal_figures
    # purpose: Detect all 8 classical natal aspect configurations across natal planets
    #          and fictional points (Lilith, Selena, NorthNode, SouthNode), with
    #          optional angle participation.
    # inputs:
    #   - planets: sequence of natal planet objects or dicts
    #   - special_points: sequence of natal special point objects or dicts
    #   - include_angles: bool (default False) — include ASC/MC/DSC/IC when True
    #   - angles: optional explicit sequence of angles when include_angles=True
    # returns: Deterministically sorted list[NatalAspectFigure]
    # side_effects: none (pure function)
    # emitted_logs: none
    # error_behavior: ignores unrecognized bodies/missing longitudes cleanly.
    # END_FUNCTION_CONTRACT: F-M-ASPECT-FIGURES-SERVICE.detect_natal_figures
    bodies = _extract_bodies(
        planets,
        special_points,
        include_angles=include_angles,
        angles=angles,
    )
    if len(bodies) < 3:
        return []

    graph = _build_natal_aspect_graph(bodies)
    opp_adj = graph["opposition"]
    sq_adj = graph["square"]
    tri_adj = graph["trine"]
    sex_adj = graph["sextile"]
    qui_adj = graph["quincunx"]

    opp_pairs: list[tuple[int, int]] = [
        (u, v) for u in range(len(bodies)) for v in opp_adj[u] if u < v
    ]
    tri_pairs: list[tuple[int, int]] = [
        (u, v) for u in range(len(bodies)) for v in tri_adj[u] if u < v
    ]
    sex_pairs: list[tuple[int, int]] = [
        (u, v) for u in range(len(bodies)) for v in sex_adj[u] if u < v
    ]

    figures: list[NatalAspectFigure] = []

    # 1. Grand Cross: 4 bodies = 2 oppositions + 4 squares
    grand_cross_sets: list[frozenset[int]] = []
    seen_gc: set[frozenset[int]] = set()
    for i1 in range(len(opp_pairs)):
        a, c = opp_pairs[i1]
        for i2 in range(i1 + 1, len(opp_pairs)):
            b, d = opp_pairs[i2]
            combo = frozenset((a, c, b, d))
            if len(combo) != 4 or combo in seen_gc:
                continue
            if not (b in sq_adj[a] and d in sq_adj[a] and b in sq_adj[c] and d in sq_adj[c]):
                continue
            member_nodes = [bodies[idx] for idx in sorted(combo)]
            if sum(1 for node in member_nodes if node.is_real_planet) < MIN_REAL_PLANETS_IN_FIGURE:
                continue
            seen_gc.add(combo)
            grand_cross_sets.append(combo)
            raw_pairs = [
                (a, c, "opposition", opp_adj[a][c]),
                (b, d, "opposition", opp_adj[b][d]),
                (a, b, "square", sq_adj[a][b]),
                (a, d, "square", sq_adj[a][d]),
                (c, b, "square", sq_adj[c][b]),
                (c, d, "square", sq_adj[c][d]),
            ]
            figures.append(
                _assemble_figure(
                    figure_type="grand_cross",
                    member_nodes=member_nodes,
                    edges=[(asp, orb) for _, _, asp, orb in raw_pairs],
                    raw_edge_objects=[
                        _build_edge(bodies, u, v, asp, orb) for u, v, asp, orb in raw_pairs
                    ],
                    element_or_modality=_group_modality(member_nodes),
                )
            )

    # Pre-find all Grand Trine triples (used for Kite and Grand Trine)
    raw_grand_trines: list[tuple[int, int, int]] = []
    for u, v in tri_pairs:
        for w in tri_adj[u]:
            if w > v and w in tri_adj[v]:
                raw_grand_trines.append((u, v, w))

    # 2. Kite: Grand Trine (x, y, z) + apex w opposing 1 vertex and sextiling the other 2
    kite_sets: list[frozenset[int]] = []
    kite_trine_sets: set[frozenset[int]] = set()
    seen_kites: set[frozenset[int]] = set()
    for x, y, z in raw_grand_trines:
        trine_verts = (x, y, z)
        trine_set = frozenset(trine_verts)
        for opp_idx in trine_verts:
            other1, other2 = (v for v in trine_verts if v != opp_idx)
            for w in opp_adj[opp_idx]:
                if w in trine_set:
                    continue
                if other1 not in sex_adj[w] or other2 not in sex_adj[w]:
                    continue
                combo = frozenset((x, y, z, w))
                if combo in seen_kites:
                    continue
                member_nodes = [bodies[idx] for idx in sorted(combo)]
                if sum(1 for node in member_nodes if node.is_real_planet) < MIN_REAL_PLANETS_IN_FIGURE:
                    continue
                seen_kites.add(combo)
                kite_sets.append(combo)
                kite_trine_sets.add(trine_set)
                trine_nodes = [bodies[x], bodies[y], bodies[z]]
                raw_pairs = [
                    (x, y, "trine", tri_adj[x][y]),
                    (x, z, "trine", tri_adj[x][z]),
                    (y, z, "trine", tri_adj[y][z]),
                    (w, opp_idx, "opposition", opp_adj[w][opp_idx]),
                    (w, other1, "sextile", sex_adj[w][other1]),
                    (w, other2, "sextile", sex_adj[w][other2]),
                ]
                figures.append(
                    _assemble_figure(
                        figure_type="kite",
                        member_nodes=member_nodes,
                        edges=[(asp, orb) for _, _, asp, orb in raw_pairs],
                        raw_edge_objects=[
                            _build_edge(bodies, u, v, asp, orb) for u, v, asp, orb in raw_pairs
                        ],
                        apex_node=bodies[w],
                        element_or_modality=_group_element(trine_nodes),
                    )
                )

    # 3. T-Square: 1 opposition + 2 squares to apex (suppressed if strict subset of Grand Cross)
    seen_tsq: set[frozenset[int]] = set()
    for a, b in opp_pairs:
        for apex in sq_adj[a]:
            if apex in (a, b) or apex not in sq_adj[b]:
                continue
            combo = frozenset((a, b, apex))
            if combo in seen_tsq:
                continue
            if any(combo < gc for gc in grand_cross_sets):
                continue
            member_nodes = [bodies[idx] for idx in sorted(combo)]
            if sum(1 for node in member_nodes if node.is_real_planet) < MIN_REAL_PLANETS_IN_FIGURE:
                continue
            seen_tsq.add(combo)
            raw_pairs = [
                (a, b, "opposition", opp_adj[a][b]),
                (apex, a, "square", sq_adj[apex][a]),
                (apex, b, "square", sq_adj[apex][b]),
            ]
            figures.append(
                _assemble_figure(
                    figure_type="t_square",
                    member_nodes=member_nodes,
                    edges=[(asp, orb) for _, _, asp, orb in raw_pairs],
                    raw_edge_objects=[
                        _build_edge(bodies, u, v, asp, orb) for u, v, asp, orb in raw_pairs
                    ],
                    apex_node=bodies[apex],
                    element_or_modality=_group_modality(member_nodes),
                )
            )

    # 4. Grand Trine: 3 trines (suppressed if contained in Kite)
    for x, y, z in raw_grand_trines:
        combo = frozenset((x, y, z))
        if combo in kite_trine_sets or any(combo < k for k in kite_sets):
            continue
        member_nodes = [bodies[idx] for idx in sorted(combo)]
        if sum(1 for node in member_nodes if node.is_real_planet) < MIN_REAL_PLANETS_IN_FIGURE:
            continue
        raw_pairs = [
            (x, y, "trine", tri_adj[x][y]),
            (x, z, "trine", tri_adj[x][z]),
            (y, z, "trine", tri_adj[y][z]),
        ]
        figures.append(
            _assemble_figure(
                figure_type="grand_trine",
                member_nodes=member_nodes,
                edges=[(asp, orb) for _, _, asp, orb in raw_pairs],
                raw_edge_objects=[
                    _build_edge(bodies, u, v, asp, orb) for u, v, asp, orb in raw_pairs
                ],
                element_or_modality=_group_element(member_nodes),
            )
        )

    # 5. Yod: 1 sextile + 2 quincunxes to apex
    seen_yod: set[frozenset[int]] = set()
    for a, b in sex_pairs:
        for apex in qui_adj[a]:
            if apex in (a, b) or apex not in qui_adj[b]:
                continue
            combo = frozenset((a, b, apex))
            if combo in seen_yod:
                continue
            member_nodes = [bodies[idx] for idx in sorted(combo)]
            if sum(1 for node in member_nodes if node.is_real_planet) < MIN_REAL_PLANETS_IN_FIGURE:
                continue
            seen_yod.add(combo)
            raw_pairs = [
                (a, b, "sextile", sex_adj[a][b]),
                (apex, a, "quincunx", qui_adj[apex][a]),
                (apex, b, "quincunx", qui_adj[apex][b]),
            ]
            figures.append(
                _assemble_figure(
                    figure_type="yod",
                    member_nodes=member_nodes,
                    edges=[(asp, orb) for _, _, asp, orb in raw_pairs],
                    raw_edge_objects=[
                        _build_edge(bodies, u, v, asp, orb) for u, v, asp, orb in raw_pairs
                    ],
                    apex_node=bodies[apex],
                )
            )

    # 6. Mystic Rectangle: 2 oppositions + 2 trines + 2 sextiles
    mystic_sets: list[frozenset[int]] = []
    seen_mr: set[frozenset[int]] = set()
    for i1 in range(len(opp_pairs)):
        a, c = opp_pairs[i1]
        for i2 in range(i1 + 1, len(opp_pairs)):
            b, d = opp_pairs[i2]
            combo = frozenset((a, c, b, d))
            if len(combo) != 4 or combo in seen_mr:
                continue
            case1 = b in tri_adj[a] and d in tri_adj[c] and d in sex_adj[a] and b in sex_adj[c]
            case2 = d in tri_adj[a] and b in tri_adj[c] and b in sex_adj[a] and d in sex_adj[c]
            if not (case1 or case2):
                continue
            member_nodes = [bodies[idx] for idx in sorted(combo)]
            if sum(1 for node in member_nodes if node.is_real_planet) < MIN_REAL_PLANETS_IN_FIGURE:
                continue
            seen_mr.add(combo)
            mystic_sets.append(combo)
            if case1:
                raw_pairs = [
                    (a, c, "opposition", opp_adj[a][c]),
                    (b, d, "opposition", opp_adj[b][d]),
                    (a, b, "trine", tri_adj[a][b]),
                    (c, d, "trine", tri_adj[c][d]),
                    (a, d, "sextile", sex_adj[a][d]),
                    (c, b, "sextile", sex_adj[c][b]),
                ]
            else:
                raw_pairs = [
                    (a, c, "opposition", opp_adj[a][c]),
                    (b, d, "opposition", opp_adj[b][d]),
                    (a, d, "trine", tri_adj[a][d]),
                    (c, b, "trine", tri_adj[c][b]),
                    (a, b, "sextile", sex_adj[a][b]),
                    (c, d, "sextile", sex_adj[c][d]),
                ]
            figures.append(
                _assemble_figure(
                    figure_type="mystic_rectangle",
                    member_nodes=member_nodes,
                    edges=[(asp, orb) for _, _, asp, orb in raw_pairs],
                    raw_edge_objects=[
                        _build_edge(bodies, u, v, asp, orb) for u, v, asp, orb in raw_pairs
                    ],
                )
            )

    # 7. Bisextile: 1 trine + 2 sextiles to apex (suppressed if subset of Kite or Mystic Rectangle)
    seen_bisex: set[frozenset[int]] = set()
    for a, b in tri_pairs:
        for apex in sex_adj[a]:
            if apex in (a, b) or apex not in sex_adj[b]:
                continue
            combo = frozenset((a, b, apex))
            if combo in seen_bisex:
                continue
            if any(combo < k for k in kite_sets) or any(combo < mr for mr in mystic_sets):
                continue
            member_nodes = [bodies[idx] for idx in sorted(combo)]
            if sum(1 for node in member_nodes if node.is_real_planet) < MIN_REAL_PLANETS_IN_FIGURE:
                continue
            seen_bisex.add(combo)
            raw_pairs = [
                (a, b, "trine", tri_adj[a][b]),
                (apex, a, "sextile", sex_adj[apex][a]),
                (apex, b, "sextile", sex_adj[apex][b]),
            ]
            figures.append(
                _assemble_figure(
                    figure_type="bisextile",
                    member_nodes=member_nodes,
                    edges=[(asp, orb) for _, _, asp, orb in raw_pairs],
                    raw_edge_objects=[
                        _build_edge(bodies, u, v, asp, orb) for u, v, asp, orb in raw_pairs
                    ],
                    apex_node=bodies[apex],
                )
            )

    # 8. Stellium: >= 3 bodies clustered within max circular span <= 10.0 deg
    figures.extend(_collect_stelliums(bodies))

    return _sort_figures(figures)
# END_BLOCK: NATAL_FIGURES


# START_BLOCK: TRANSIT_COMPLETION
def detect_transit_completed_figures(
    natal_planets: Sequence[Any],
    natal_special_points: Sequence[Any] = (),
    transit_planets: Sequence[Any] = (),
    transit_special_points: Sequence[Any] = (),
    *,
    include_angles: bool = False,
) -> list[NatalAspectFigure]:
    # START_FUNCTION_CONTRACT: F-M-ASPECT-FIGURES-SERVICE.detect_transit_completed_figures
    # purpose: Detect when a single transiting body closes a Grand Cross, Kite,
    #          T-Square, Grand Trine, or Yod with natal bodies (including Lilith,
    #          Selena, NorthNode, SouthNode) using strict transit orbs.
    # inputs:
    #   - natal_planets: sequence of natal planet objects or dicts
    #   - natal_special_points: sequence of natal special point objects or dicts
    #   - transit_planets: sequence of transiting planet objects or dicts
    #   - transit_special_points: sequence of transiting special point objects or dicts
    #   - include_angles: bool (default False)
    # returns: Deterministically sorted list[NatalAspectFigure] with is_transit_completion=True
    #          and trigger_body set to the transiting body's canonical name.
    # side_effects: none (pure function)
    # emitted_logs: none
    # error_behavior: returns empty list if insufficient natal or transit bodies.
    # END_FUNCTION_CONTRACT: F-M-ASPECT-FIGURES-SERVICE.detect_transit_completed_figures
    natal_bodies = _extract_bodies(
        natal_planets,
        natal_special_points,
        include_angles=include_angles,
    )
    transit_bodies = _extract_bodies(
        transit_planets,
        transit_special_points,
        include_angles=include_angles,
    )
    if len(natal_bodies) < 2 or not transit_bodies:
        return []

    natal_graph = _build_natal_aspect_graph(natal_bodies)
    n_opp = natal_graph["opposition"]
    n_sq = natal_graph["square"]
    n_tri = natal_graph["trine"]
    n_sex = natal_graph["sextile"]
    n_qui = natal_graph["quincunx"]

    all_figures: list[NatalAspectFigure] = []

    for transit_body in transit_bodies:
        t_aspects: dict[str, dict[int, float]] = {
            aspect_type: {} for aspect_type in ASPECT_ANGLES
        }
        for idx, natal_body in enumerate(natal_bodies):
            if {transit_body.canonical_name, natal_body.canonical_name} == {"NorthNode", "SouthNode"}:
                matched = _match_aspect(transit_body, natal_body, is_transit_pair=True)
                if matched is None or matched[0] == "opposition":
                    continue
            else:
                matched = _match_aspect(transit_body, natal_body, is_transit_pair=True)
                if matched is None:
                    continue
            asp_type, orb = matched
            t_aspects[asp_type][idx] = orb

        t_opp = t_aspects["opposition"]
        t_sq = t_aspects["square"]
        t_tri = t_aspects["trine"]
        t_sex = t_aspects["sextile"]
        t_qui = t_aspects["quincunx"]

        def _make_nodes_and_edges(
            natal_indices: Sequence[int],
            pairs: list[tuple[int | str, int | str, str, float]],
            *,
            apex_natal_idx: int | str | None = None,
        ) -> tuple[list[_ChartBody], _ChartBody | None, list[NatalAspectFigureEdge]]:
            natal_names = {natal_bodies[i].canonical_name for i in natal_indices}
            t_label = (
                f"Transit_{transit_body.canonical_name}"
                if transit_body.canonical_name in natal_names
                else transit_body.canonical_name
            )
            t_node = _ChartBody(
                canonical_name=transit_body.canonical_name,
                display_name=t_label,
                longitude=transit_body.longitude,
                sign=transit_body.sign,
                is_real_planet=transit_body.is_real_planet,
                is_fictional=transit_body.is_fictional,
                is_angle=transit_body.is_angle,
            )
            members = [natal_bodies[i] for i in natal_indices] + [t_node]
            if apex_natal_idx == "T":
                apex_node: _ChartBody | None = t_node
            elif isinstance(apex_natal_idx, int):
                apex_node = natal_bodies[apex_natal_idx]
            else:
                apex_node = None

            def _label_of(ref: int | str) -> str:
                return t_label if ref == "T" else natal_bodies[int(ref)].display_name

            edge_objs: list[NatalAspectFigureEdge] = []
            for u_ref, v_ref, asp, orb in pairs:
                name_a, name_b = sorted((_label_of(u_ref), _label_of(v_ref)))
                edge_objs.append(
                    NatalAspectFigureEdge(
                        planet_a=name_a,
                        planet_b=name_b,
                        aspect_type=asp,
                        orb=round(orb, 2),
                    )
                )
            return members, apex_node, edge_objs

        # 1. Transit completes Grand Cross:
        #    T opposes natal `opp_n` and squares natal `sq_a`, `sq_b`;
        #    natal `(sq_a, sq_b)` oppose each other, and `opp_n` squares both `sq_a` & `sq_b`.
        gc_natal_sets: list[frozenset[int]] = []
        seen_gc: set[frozenset[int]] = set()
        for opp_n, t_opp_orb in t_opp.items():
            sq_candidates = sorted(t_sq.keys())
            for i1 in range(len(sq_candidates)):
                sq_a = sq_candidates[i1]
                if sq_a == opp_n or sq_a not in n_sq[opp_n]:
                    continue
                for i2 in range(i1 + 1, len(sq_candidates)):
                    sq_b = sq_candidates[i2]
                    if sq_b == opp_n or sq_b not in n_opp[sq_a] or sq_b not in n_sq[opp_n]:
                        continue
                    natal_set = frozenset((opp_n, sq_a, sq_b))
                    if natal_set in seen_gc:
                        continue
                    pairs: list[tuple[int | str, int | str, str, float]] = [
                        ("T", opp_n, "opposition", t_opp_orb),
                        (sq_a, sq_b, "opposition", n_opp[sq_a][sq_b]),
                        ("T", sq_a, "square", t_sq[sq_a]),
                        ("T", sq_b, "square", t_sq[sq_b]),
                        (opp_n, sq_a, "square", n_sq[opp_n][sq_a]),
                        (opp_n, sq_b, "square", n_sq[opp_n][sq_b]),
                    ]
                    members, _, edge_objs = _make_nodes_and_edges((opp_n, sq_a, sq_b), pairs)
                    if sum(1 for m in members if m.is_real_planet) < MIN_REAL_PLANETS_IN_FIGURE:
                        continue
                    seen_gc.add(natal_set)
                    gc_natal_sets.append(natal_set)
                    all_figures.append(
                        _assemble_figure(
                            figure_type="grand_cross",
                            member_nodes=members,
                            edges=[(asp, orb) for _, _, asp, orb in pairs],
                            raw_edge_objects=edge_objs,
                            element_or_modality=_group_modality(members),
                            is_transit_completion=True,
                            trigger_body=transit_body.canonical_name,
                        )
                    )

        # 2. Transit completes Kite:
        #    Case A: T is the apex opposing 1 vertex of a natal Grand Trine and sextiling the other 2
        kite_natal_sets: list[frozenset[int]] = []
        kite_trine_natal_sets: set[frozenset[int]] = set()
        seen_kite: set[frozenset[int]] = set()
        for opp_n, t_opp_orb in t_opp.items():
            sex_candidates = sorted(t_sex.keys())
            for i1 in range(len(sex_candidates)):
                s1 = sex_candidates[i1]
                if s1 == opp_n or s1 not in n_tri[opp_n]:
                    continue
                for i2 in range(i1 + 1, len(sex_candidates)):
                    s2 = sex_candidates[i2]
                    if s2 == opp_n or s2 not in n_tri[opp_n] or s2 not in n_tri[s1]:
                        continue
                    natal_set = frozenset((opp_n, s1, s2))
                    if natal_set in seen_kite:
                        continue
                    pairs = [
                        (opp_n, s1, "trine", n_tri[opp_n][s1]),
                        (opp_n, s2, "trine", n_tri[opp_n][s2]),
                        (s1, s2, "trine", n_tri[s1][s2]),
                        ("T", opp_n, "opposition", t_opp_orb),
                        ("T", s1, "sextile", t_sex[s1]),
                        ("T", s2, "sextile", t_sex[s2]),
                    ]
                    members, apex_node, edge_objs = _make_nodes_and_edges(
                        (opp_n, s1, s2),
                        pairs,
                        apex_natal_idx="T",
                    )
                    if sum(1 for m in members if m.is_real_planet) < MIN_REAL_PLANETS_IN_FIGURE:
                        continue
                    seen_kite.add(natal_set)
                    kite_natal_sets.append(natal_set)
                    kite_trine_natal_sets.add(natal_set)
                    all_figures.append(
                        _assemble_figure(
                            figure_type="kite",
                            member_nodes=members,
                            edges=[(asp, orb) for _, _, asp, orb in pairs],
                            raw_edge_objects=edge_objs,
                            apex_node=apex_node,
                            element_or_modality=_group_element(
                                [natal_bodies[opp_n], natal_bodies[s1], natal_bodies[s2]]
                            ),
                            is_transit_completion=True,
                            trigger_body=transit_body.canonical_name,
                        )
                    )

        #    Case B: T is the 3rd vertex of the Kite's Grand Trine (opposes natal apex `k_apex`,
        #    and trines both wing vertices `w1, w2` which sextile `k_apex` and trine each other).
        for k_apex, t_opp_orb in t_opp.items():
            tri_candidates = sorted(t_tri.keys())
            for i1 in range(len(tri_candidates)):
                w1 = tri_candidates[i1]
                if w1 == k_apex or w1 not in n_sex[k_apex]:
                    continue
                for i2 in range(i1 + 1, len(tri_candidates)):
                    w2 = tri_candidates[i2]
                    if w2 == k_apex or w2 not in n_sex[k_apex] or w2 not in n_tri[w1]:
                        continue
                    natal_set = frozenset((k_apex, w1, w2))
                    if natal_set in seen_kite:
                        continue
                    pairs = [
                        ("T", w1, "trine", t_tri[w1]),
                        ("T", w2, "trine", t_tri[w2]),
                        (w1, w2, "trine", n_tri[w1][w2]),
                        (k_apex, "T", "opposition", t_opp_orb),
                        (k_apex, w1, "sextile", n_sex[k_apex][w1]),
                        (k_apex, w2, "sextile", n_sex[k_apex][w2]),
                    ]
                    members, apex_node, edge_objs = _make_nodes_and_edges(
                        (k_apex, w1, w2),
                        pairs,
                        apex_natal_idx=k_apex,
                    )
                    if sum(1 for m in members if m.is_real_planet) < MIN_REAL_PLANETS_IN_FIGURE:
                        continue
                    seen_kite.add(natal_set)
                    kite_natal_sets.append(natal_set)
                    kite_trine_natal_sets.add(frozenset((w1, w2)))
                    all_figures.append(
                        _assemble_figure(
                            figure_type="kite",
                            member_nodes=members,
                            edges=[(asp, orb) for _, _, asp, orb in pairs],
                            raw_edge_objects=edge_objs,
                            apex_node=apex_node,
                            element_or_modality=_group_element(
                                [natal_bodies[w1], natal_bodies[w2], members[-1]]
                            ),
                            is_transit_completion=True,
                            trigger_body=transit_body.canonical_name,
                        )
                    )

        # 3. Transit completes T-Square:
        #    Case A: T is the apex squaring a natal opposition `(a, b)`
        seen_tsq: set[frozenset[int]] = set()
        sq_list = sorted(t_sq.keys())
        for i1 in range(len(sq_list)):
            a = sq_list[i1]
            for i2 in range(i1 + 1, len(sq_list)):
                b = sq_list[i2]
                if b not in n_opp[a]:
                    continue
                natal_set = frozenset((a, b))
                if natal_set in seen_tsq or any(natal_set < gc for gc in gc_natal_sets):
                    continue
                pairs = [
                    (a, b, "opposition", n_opp[a][b]),
                    ("T", a, "square", t_sq[a]),
                    ("T", b, "square", t_sq[b]),
                ]
                members, apex_node, edge_objs = _make_nodes_and_edges(
                    (a, b),
                    pairs,
                    apex_natal_idx="T",
                )
                if sum(1 for m in members if m.is_real_planet) < MIN_REAL_PLANETS_IN_FIGURE:
                    continue
                seen_tsq.add(natal_set)
                all_figures.append(
                    _assemble_figure(
                        figure_type="t_square",
                        member_nodes=members,
                        edges=[(asp, orb) for _, _, asp, orb in pairs],
                        raw_edge_objects=edge_objs,
                        apex_node=apex_node,
                        element_or_modality=_group_modality(members),
                        is_transit_completion=True,
                        trigger_body=transit_body.canonical_name,
                    )
                )

        #    Case B: T opposes a natal leg `n_leg` and squares a natal apex `n_apex` (with `n_apex` squaring `n_leg`)
        for n_leg, t_opp_orb in t_opp.items():
            for n_apex, t_sq_orb in t_sq.items():
                if n_apex == n_leg or n_apex not in n_sq[n_leg]:
                    continue
                natal_set = frozenset((n_leg, n_apex))
                if natal_set in seen_tsq or any(natal_set < gc for gc in gc_natal_sets):
                    continue
                pairs = [
                    ("T", n_leg, "opposition", t_opp_orb),
                    (n_apex, "T", "square", t_sq_orb),
                    (n_apex, n_leg, "square", n_sq[n_apex][n_leg]),
                ]
                members, apex_node, edge_objs = _make_nodes_and_edges(
                    (n_leg, n_apex),
                    pairs,
                    apex_natal_idx=n_apex,
                )
                if sum(1 for m in members if m.is_real_planet) < MIN_REAL_PLANETS_IN_FIGURE:
                    continue
                seen_tsq.add(natal_set)
                all_figures.append(
                    _assemble_figure(
                        figure_type="t_square",
                        member_nodes=members,
                        edges=[(asp, orb) for _, _, asp, orb in pairs],
                        raw_edge_objects=edge_objs,
                        apex_node=apex_node,
                        element_or_modality=_group_modality(members),
                        is_transit_completion=True,
                        trigger_body=transit_body.canonical_name,
                    )
                )

        # 4. Transit completes Grand Trine: T trines `w1` and `w2`, which trine each other
        seen_gt: set[frozenset[int]] = set()
        tri_list = sorted(t_tri.keys())
        for i1 in range(len(tri_list)):
            w1 = tri_list[i1]
            for i2 in range(i1 + 1, len(tri_list)):
                w2 = tri_list[i2]
                if w2 not in n_tri[w1]:
                    continue
                natal_set = frozenset((w1, w2))
                if natal_set in seen_gt or natal_set in kite_trine_natal_sets:
                    continue
                pairs = [
                    ("T", w1, "trine", t_tri[w1]),
                    ("T", w2, "trine", t_tri[w2]),
                    (w1, w2, "trine", n_tri[w1][w2]),
                ]
                members, _, edge_objs = _make_nodes_and_edges((w1, w2), pairs)
                if sum(1 for m in members if m.is_real_planet) < MIN_REAL_PLANETS_IN_FIGURE:
                    continue
                seen_gt.add(natal_set)
                all_figures.append(
                    _assemble_figure(
                        figure_type="grand_trine",
                        member_nodes=members,
                        edges=[(asp, orb) for _, _, asp, orb in pairs],
                        raw_edge_objects=edge_objs,
                        element_or_modality=_group_element(members),
                        is_transit_completion=True,
                        trigger_body=transit_body.canonical_name,
                    )
                )

        # 5. Transit completes Yod:
        #    Case A: T is the apex quincunxing natal sextile `(a, b)`
        seen_yod: set[frozenset[int]] = set()
        qui_list = sorted(t_qui.keys())
        for i1 in range(len(qui_list)):
            a = qui_list[i1]
            for i2 in range(i1 + 1, len(qui_list)):
                b = qui_list[i2]
                if b not in n_sex[a]:
                    continue
                natal_set = frozenset((a, b))
                if natal_set in seen_yod:
                    continue
                pairs = [
                    (a, b, "sextile", n_sex[a][b]),
                    ("T", a, "quincunx", t_qui[a]),
                    ("T", b, "quincunx", t_qui[b]),
                ]
                members, apex_node, edge_objs = _make_nodes_and_edges(
                    (a, b),
                    pairs,
                    apex_natal_idx="T",
                )
                if sum(1 for m in members if m.is_real_planet) < MIN_REAL_PLANETS_IN_FIGURE:
                    continue
                seen_yod.add(natal_set)
                all_figures.append(
                    _assemble_figure(
                        figure_type="yod",
                        member_nodes=members,
                        edges=[(asp, orb) for _, _, asp, orb in pairs],
                        raw_edge_objects=edge_objs,
                        apex_node=apex_node,
                        is_transit_completion=True,
                        trigger_body=transit_body.canonical_name,
                    )
                )

        #    Case B: T sextiles natal base `n_base` and quincunxes natal apex `n_apex` (with `n_apex` quincunxing `n_base`)
        for n_base, t_sex_orb in t_sex.items():
            for n_apex, t_qui_orb in t_qui.items():
                if n_apex == n_base or n_apex not in n_qui[n_base]:
                    continue
                natal_set = frozenset((n_base, n_apex))
                if natal_set in seen_yod:
                    continue
                pairs = [
                    ("T", n_base, "sextile", t_sex_orb),
                    (n_apex, "T", "quincunx", t_qui_orb),
                    (n_apex, n_base, "quincunx", n_qui[n_apex][n_base]),
                ]
                members, apex_node, edge_objs = _make_nodes_and_edges(
                    (n_base, n_apex),
                    pairs,
                    apex_natal_idx=n_apex,
                )
                if sum(1 for m in members if m.is_real_planet) < MIN_REAL_PLANETS_IN_FIGURE:
                    continue
                seen_yod.add(natal_set)
                all_figures.append(
                    _assemble_figure(
                        figure_type="yod",
                        member_nodes=members,
                        edges=[(asp, orb) for _, _, asp, orb in pairs],
                        raw_edge_objects=edge_objs,
                        apex_node=apex_node,
                        is_transit_completion=True,
                        trigger_body=transit_body.canonical_name,
                    )
                )

    return _sort_figures(all_figures)
# END_BLOCK: TRANSIT_COMPLETION
