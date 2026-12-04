# ############################################################################
# AI_HEADER: MODULE_TODAY_CONVERGENCE_GROUPS — deterministic direct-star groups.
# ROLE: Builds immutable physical groups, C1 hero evidence, independence, and one group-level sphere/facet projection.
# ############################################################################

# START_MODULE_CONTRACT: M-TODAY-CONVERGENCE-GROUPS
# purpose: Group accepted canonical ledger units by direct target/theme relation without transitive bridges.
# owns:
#   - apps/api/app/services/today_convergence_groups.py
# inputs: CanonicalLedger and optional validated TodayConvergenceCanon.
# outputs: CanonicalGroupingResult with immutable groups and deterministic audit.
# dependencies: today_convergence_canon, today_convergence_ledger, today_convergence_units, and Python standard library only.
# side_effects: none; this module is pure and emits no runtime logs.
# emitted_logs: none.
# invariants: public pool is evidence-eligible/non-background; group identity uses only canonical member IDs; sphere/facet are group-level.
# failure_policy: malformed API input and ledger invariant violations raise TodayConvergenceGroupingError; data already rejected by ledger stays out of groups.
# END_MODULE_CONTRACT: M-TODAY-CONVERGENCE-GROUPS

# START_MODULE_MAP: M-TODAY-CONVERGENCE-GROUPS
# public_entrypoints:
#   - CanonicalConvergenceGroup
#   - CanonicalGroupingAudit
#   - CanonicalGroupingResult
#   - TodayConvergenceGroupingError
#   - build_canonical_groups
#   - extract_active_slow_targets
#   - extract_timelords
#   - unit_effective_score
#   - unit_is_exact_today
# semantic_blocks:
#   - INPUT_VALIDATION: accept only immutable validated ledger/canon records.
#   - DIRECT_STARS: seed anchors and link only direct target/theme neighbors.
#   - INDEPENDENCE: distinct driver validity, Time-Lord/effective-score anchor ranking.
#   - HERO_C1: v3 rare/peak/multi-driver hero convergence pairs.
#   - SPHERE_PROJECTION: one deterministic group-level sphere/facet resolver call.
#   - AUDIT: immutable deterministic counters and sorted output.
# owned_tests:
#   - apps/api/tests/test_today_convergence_groups.py
# END_MODULE_MAP: M-TODAY-CONVERGENCE-GROUPS

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite
from typing import Any, Literal, Mapping, Sequence
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.services.today_convergence_canon import (
    TodayConvergenceCanon,
    load_today_convergence_canon,
    resolve_product_sphere,
)
from app.services.today_convergence_ledger import CanonicalLedger
from app.services.today_convergence_units import CanonicalUnit


_OUTER_SOURCE_WEIGHT = 1.15
_SLOW_SOURCE_WEIGHT = 1.10
_MEDIUM_SOURCE_WEIGHT = 0.95
_FICTIONAL_SOURCE_WEIGHT = 0.90
_MOON_SOURCE_WEIGHT = 0.65
_DEFAULT_SOURCE_WEIGHT = 0.85

_OUTER_SOURCES = frozenset({"PLUTO", "NEPTUNE", "URANUS"})
_SLOW_OR_SPECIAL_SOURCES = frozenset({"SATURN", "JUPITER", "ECLIPSE", "FIGURE"})
_MEDIUM_SOURCES = frozenset({"MARS", "SUN", "VENUS", "MERCURY"})
_FICTIONAL_SOURCES = frozenset({"NORTH_NODE", "SOUTH_NODE", "LILITH", "SELENA"})
_SLOW_TRANSIT_CORE_SOURCES = frozenset({"JUPITER", "SATURN", "URANUS", "NEPTUNE", "PLUTO", "ECLIPSE"})
_FAST_OR_MEDIUM_TRIGGER_SOURCES = frozenset({"MOON", "MERCURY", "VENUS", "SUN", "MARS"})
_V3_SPECIAL_HERO_CLASSES = frozenset({"eclipse_window", "figure_completion", "planetary_station"})
_PUBLIC_POLARITIES = frozenset({"supportive", "tense", "mixed"})
_PERIOD_TIMELORD_CLASSES = frozenset({"timelord_period_change", "annual_profection", "monthly_profection"})
_PERIOD_TIMELORD_HORIZONS = frozenset({"firdar", "profection"})
_POINT_ALIASES = {
    "NORTHNODE": "NORTH_NODE",
    "NORTH NODE": "NORTH_NODE",
    "SOUTHNODE": "SOUTH_NODE",
    "SOUTH NODE": "SOUTH_NODE",
    "DESC": "DSC",
}


def _clean_point_key(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip().upper()
    for prefix in ("TRANSIT_", "NATAL_"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix):]
    cleaned = _POINT_ALIASES.get(cleaned, cleaned)
    return cleaned or None


def _unit_field(
    unit: CanonicalUnit | Mapping[str, Any],
    snake: str,
    camel: str | None = None,
    default: Any = None,
) -> Any:
    if isinstance(unit, Mapping):
        if snake in unit:
            return unit[snake]
        if camel is not None and camel in unit:
            return unit[camel]
        return default
    return getattr(unit, snake, default)


def _unit_text(unit: CanonicalUnit | Mapping[str, Any], snake: str, camel: str | None = None) -> str | None:
    value = _unit_field(unit, snake, camel)
    if not isinstance(value, str):
        return None
    cleaned = value.strip().lower()
    return cleaned or None


def _parse_window_value(value: Any) -> date | datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if type(value) is date:
        return value
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        if "T" in raw or " " in raw:
            try:
                return datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except ValueError:
                return None
        try:
            return date.fromisoformat(raw)
        except ValueError:
            return None
    return None


def _is_period_timelord(unit: CanonicalUnit | Mapping[str, Any]) -> bool:
    event_class = _unit_text(unit, "event_class", "eventClass")
    horizon = _unit_text(unit, "technique_horizon", "techniqueHorizon")
    return event_class in _PERIOD_TIMELORD_CLASSES or horizon in _PERIOD_TIMELORD_HORIZONS


def extract_timelords(units: Sequence[CanonicalUnit]) -> tuple[str | None, frozenset[str]]:
    """Extract Time-Lords (Lord of Year and active Firdar lords) from all ledger units."""
    lord_of_year: str | None = None
    firdar_lords: set[str] = set()
    for unit in units:
        if unit.event_class == "annual_profection":
            if lord_of_year is None:
                candidate = _clean_point_key(unit.lord_of_year)
                if candidate is None and unit.source_key and (
                    "lord_of_year" in (unit.semantic_key or "").lower()
                    or unit.target_type in {"natal_planet", "planet"}
                ):
                    candidate = _clean_point_key(unit.source_key)
                if candidate is None and unit.target_type in {"natal_planet", "planet"}:
                    candidate = _clean_point_key(unit.target_key)
                if candidate is not None:
                    lord_of_year = candidate
        if lord_of_year is None and unit.lord_of_year:
            candidate = _clean_point_key(unit.lord_of_year)
            if candidate is not None:
                lord_of_year = candidate

        semantic_lower = (unit.semantic_key or "").lower()
        horizon_lower = (unit.technique_horizon or "").lower()
        if (
            unit.event_class == "timelord_period_change"
            or "firdar" in semantic_lower
            or "firdar" in horizon_lower
        ):
            lord = _clean_point_key(unit.source_key)
            if lord is None and unit.target_type in {"natal_planet", "planet"}:
                lord = _clean_point_key(unit.target_key)
            if lord is not None:
                firdar_lords.add(lord)
    return lord_of_year, frozenset(firdar_lords)


def extract_active_slow_targets(units: Sequence[CanonicalUnit | Mapping[str, Any]]) -> frozenset[str]:
    # START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-GROUPS.extract_active_slow_targets
    # purpose: Collect target keys activated by eligible non-background slow transit units within <= 1.2 deg orb.
    # inputs: units sequence of CanonicalUnit or Mapping records.
    # outputs: frozenset[str] of normalized target keys eligible for lunar amplification.
    # side_effects: none.
    # emitted_logs: none.
    # error_behavior: pure deterministic scan; ignores malformed or non-eligible units.
    # END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-GROUPS.extract_active_slow_targets
    targets: set[str] = set()
    for unit in units:
        if _unit_text(unit, "temporal_role", "temporalRole") == "background":
            continue
        if _unit_field(unit, "exclusion_reason", "exclusionReason") is not None:
            continue
        if _unit_field(unit, "evidence_eligible", "evidenceEligible", True) is not True:
            continue
        if _clean_point_key(_unit_field(unit, "source_key", "sourceKey")) not in _SLOW_TRANSIT_CORE_SOURCES:
            continue
        raw_orb = _unit_field(unit, "orb")
        if (
            isinstance(raw_orb, bool)
            or not isinstance(raw_orb, (int, float))
            or not isfinite(float(raw_orb))
            or float(raw_orb) > 1.2
        ):
            continue
        target = _clean_point_key(_unit_field(unit, "target_key", "targetKey"))
        if target is not None:
            targets.add(target)
    return frozenset(targets)


def unit_is_exact_today(
    unit: CanonicalUnit | Mapping[str, Any],
    target_date: date | None = None,
    local_zone: ZoneInfo | None = None,
) -> bool:
    """Return True if a unit is exact on target_date (or exact anchor when target_date is omitted)."""
    exact_at = _parse_window_value(_unit_field(unit, "exact_at", "exactAt"))
    temporal_role = _unit_text(unit, "temporal_role", "temporalRole")
    if target_date is None:
        if exact_at is None:
            return temporal_role == "anchor_today" and _is_period_timelord(unit)
        return temporal_role == "anchor_today"
    if isinstance(exact_at, datetime):
        if exact_at.tzinfo is None or exact_at.utcoffset() is None:
            raise TodayConvergenceGroupingError("today_convergence_groups:naive_exact_at")
        zone = ZoneInfo("UTC") if local_zone is None else local_zone
        return exact_at.astimezone(zone).date() == target_date
    if type(exact_at) is date:
        return exact_at == target_date
    if exact_at is None:
        return temporal_role == "anchor_today" and _is_period_timelord(unit)
    return False


def _unit_is_applying(unit: CanonicalUnit | Mapping[str, Any]) -> bool:
    applying = _unit_field(unit, "applying")
    if applying is True:
        return True
    if applying is False:
        return False
    phase = _unit_field(unit, "phase")
    return isinstance(phase, str) and "apply" in phase.lower()


def _source_weight(unit: CanonicalUnit | Mapping[str, Any]) -> float:
    source = _clean_point_key(_unit_field(unit, "source_key", "sourceKey"))
    event_class = _unit_text(unit, "event_class", "eventClass")
    if source in _OUTER_SOURCES:
        return _OUTER_SOURCE_WEIGHT
    if (
        source in _SLOW_OR_SPECIAL_SOURCES
        or event_class in {"eclipse_window", "figure_completion"}
    ):
        return _SLOW_SOURCE_WEIGHT
    if source in _MEDIUM_SOURCES:
        return _MEDIUM_SOURCE_WEIGHT
    if source in _FICTIONAL_SOURCES:
        return _FICTIONAL_SOURCE_WEIGHT
    if source == "MOON":
        return _MOON_SOURCE_WEIGHT
    return _DEFAULT_SOURCE_WEIGHT


def unit_effective_score(
    unit: CanonicalUnit | Mapping[str, Any],
    canon: TodayConvergenceCanon,
    *,
    target_date: date | None = None,
    local_zone: ZoneInfo | None = None,
    lord_of_year: str | None = None,
    firdar_lords: frozenset[str] = frozenset(),
    active_slow_targets: frozenset[str] = frozenset(),
) -> float:
    """Compute the canonical 3-layer effective score for deterministic v3 ranking."""
    source = _clean_point_key(_unit_field(unit, "source_key", "sourceKey"))
    target = _clean_point_key(_unit_field(unit, "target_key", "targetKey"))
    event_class = _unit_text(unit, "event_class", "eventClass")
    source_w = _source_weight(unit)
    raw_salience = _unit_field(unit, "target_salience", "targetSalience")
    salience = (
        float(raw_salience)
        if not isinstance(raw_salience, bool)
        and isinstance(raw_salience, (int, float))
        and isfinite(float(raw_salience))
        and 0.0 <= float(raw_salience) <= 1.0
        else 0.70
    )
    raw_aspect = _unit_field(unit, "aspect_type", "aspectType")
    if isinstance(raw_aspect, str) and raw_aspect.strip():
        aspect_w = float(canon.aspect_weights.get(raw_aspect.strip().upper(), 1.0))
    else:
        aspect_w = 1.0
    raw_orb_ratio = _unit_field(unit, "orb_ratio", "orbRatio")
    if (
        raw_orb_ratio is not None
        and not isinstance(raw_orb_ratio, bool)
        and isinstance(raw_orb_ratio, (int, float))
        and isfinite(float(raw_orb_ratio))
    ):
        orb_sharpness = max(0.05, 1.0 - float(raw_orb_ratio)) ** 1.5
    else:
        raw_strength = _unit_field(unit, "strength")
        strength = (
            float(raw_strength)
            if not isinstance(raw_strength, bool)
            and isinstance(raw_strength, (int, float))
            and isfinite(float(raw_strength))
            else 0.70
        )
        orb_sharpness = max(0.0, min(1.0, strength))

    if unit_is_exact_today(unit, target_date, local_zone):
        phase_factor = 1.25
    elif _unit_is_applying(unit):
        phase_factor = 1.10
    else:
        phase_factor = 0.75

    if lord_of_year is not None and (source == lord_of_year or target == lord_of_year):
        timelord_boost = 1.35
    elif firdar_lords and ((source is not None and source in firdar_lords) or (target is not None and target in firdar_lords)):
        timelord_boost = 1.20
    else:
        timelord_boost = 1.0

    figure_boost = 1.35 if event_class == "figure_completion" else 1.0
    moon_bonus = (
        0.25
        if source == "MOON"
        and event_class not in {"figure_completion", "eclipse_window"}
        and active_slow_targets
        and target is not None
        and target in active_slow_targets
        else 0.0
    )
    return source_w * salience * aspect_w * orb_sharpness * phase_factor * timelord_boost * figure_boost + moon_bonus


def _public_polarity_value(unit: CanonicalUnit, canon: TodayConvergenceCanon) -> str | None:
    polarity = unit.polarity.strip().lower() if isinstance(unit.polarity, str) else ""
    if polarity == "neutral":
        polarity = canon.tone_policy.neutral_maps_to
    return polarity if polarity in _PUBLIC_POLARITIES else None


def _group_balance_is_public(members: Sequence[CanonicalUnit], canon: TodayConvergenceCanon) -> bool:
    policy = canon.tone_policy
    best: dict[str, tuple[CanonicalUnit, str, float]] = {}
    for unit in members:
        if unit.temporal_role == "background":
            continue
        role_weight = (
            policy.role_weights["anchor_today"]
            if unit.temporal_role == "anchor_today"
            else policy.role_weights["supporting_context"]
        )
        weight = float(unit.strength) * role_weight
        if weight <= 0.0:
            continue
        polarity = unit.polarity.strip().lower() if isinstance(unit.polarity, str) else ""
        if polarity == "neutral":
            polarity = policy.neutral_maps_to
        key = unit.driver_key.strip()
        previous = best.get(key)
        if previous is None or weight > previous[2] or (
            weight == previous[2] and unit.canonical_event_id < previous[0].canonical_event_id
        ):
            best[key] = (unit, polarity, weight)
    supportive = 0.0
    tense = 0.0
    split = policy.role_weights["mixed_split"]
    for _, polarity, weight in sorted(best.values(), key=lambda item: item[0].canonical_event_id):
        if polarity == "supportive":
            supportive += weight
        elif polarity == "tense":
            tense += weight
        elif polarity == "mixed":
            supportive += weight * split
            tense += weight * split
    return supportive >= policy.min_side_weight or tense >= policy.min_side_weight


class TodayConvergenceGroupingError(ValueError):
    """Programming misuse or violation of a previously guaranteed ledger invariant."""


@dataclass(frozen=True)
class CanonicalConvergenceGroup:
    """Immutable direct-star group with optional C1 hero pair and one projection."""

    group_id: str
    anchor_unit_id: str
    member_units: tuple[CanonicalUnit, ...]
    independent_driver_keys: tuple[str, ...]
    hero_anchor_id: str | None
    hero_confirmation_id: str | None
    hero_eligible: bool
    evidence_level: Literal["high", "medium"]
    sphere: str
    facet: str | None

    @property
    def selected_anchor_id(self) -> str:
        return self.anchor_unit_id

    @property
    def members(self) -> tuple[CanonicalUnit, ...]:
        return self.member_units


@dataclass(frozen=True)
class CanonicalGroupingAudit:
    """Immutable counters for public-pool filtering, star candidates, and groups."""

    ledger_unit_count: int
    public_evidence_pool_count: int
    today_anchor_count: int
    candidate_star_count: int
    duplicate_star_count: int
    group_count: int
    hero_count: int
    medium_count: int
    background_exclusion_count: int
    ineligible_exclusion_count: int
    insufficient_independence_count: int
    group_without_sphere_count: int

    @property
    def background_exclusions(self) -> int:
        return self.background_exclusion_count

    @property
    def ineligible_exclusions(self) -> int:
        return self.ineligible_exclusion_count


@dataclass(frozen=True)
class CanonicalGroupingResult:
    """Immutable sorted direct-star groups and their audit."""

    groups: tuple[CanonicalConvergenceGroup, ...]
    audit: CanonicalGroupingAudit


def _validate_inputs(ledger: CanonicalLedger, canon: TodayConvergenceCanon) -> tuple[CanonicalUnit, ...]:
    if not isinstance(ledger, CanonicalLedger):
        raise TodayConvergenceGroupingError("ledger must be CanonicalLedger")
    if not isinstance(canon, TodayConvergenceCanon):
        raise TodayConvergenceGroupingError("canon must be TodayConvergenceCanon")
    if not isinstance(ledger.units, tuple):
        raise TodayConvergenceGroupingError("ledger units must be an immutable tuple")
    units = ledger.units
    if any(not isinstance(unit, CanonicalUnit) for unit in units):
        raise TodayConvergenceGroupingError("ledger contains non-CanonicalUnit")
    ids = [unit.canonical_event_id for unit in units]
    if any(not isinstance(unit_id, str) or not unit_id for unit_id in ids):
        raise TodayConvergenceGroupingError("ledger contains invalid canonical_event_id")
    if len(ids) != len(set(ids)):
        raise TodayConvergenceGroupingError("duplicate canonical_event_id in ledger")
    return units


# START_BLOCK: DIRECT_STARS
def _directly_related(left: CanonicalUnit, right: CanonicalUnit) -> bool:
    same_target = bool(left.target_key and right.target_key and left.target_key == right.target_key)
    shared_theme = bool(set(left.theme_keys).intersection(right.theme_keys))
    return same_target or shared_theme


def _public_pool(units: Sequence[CanonicalUnit]) -> tuple[tuple[CanonicalUnit, ...], int, int]:
    pool: list[CanonicalUnit] = []
    background_exclusions = 0
    ineligible_exclusions = 0
    for unit in units:
        if unit.temporal_role == "background":
            background_exclusions += 1
        elif not unit.evidence_eligible or unit.exclusion_reason is not None:
            ineligible_exclusions += 1
        else:
            pool.append(unit)
    return tuple(sorted(pool, key=lambda unit: unit.canonical_event_id)), background_exclusions, ineligible_exclusions


def _star_candidates(
    pool: Sequence[CanonicalUnit],
) -> tuple[tuple[tuple[tuple[str, ...], tuple[CanonicalUnit, ...]], ...], int, int]:
    anchors = [unit for unit in pool if unit.temporal_role == "anchor_today"]
    stars: dict[tuple[str, ...], tuple[CanonicalUnit, ...]] = {}
    for anchor in sorted(anchors, key=lambda unit: unit.canonical_event_id):
        members = tuple(
            sorted(
                (unit for unit in pool if unit.canonical_event_id == anchor.canonical_event_id or _directly_related(anchor, unit)),
                key=lambda unit: unit.canonical_event_id,
            )
        )
        key = tuple(unit.canonical_event_id for unit in members)
        stars.setdefault(key, members)
    return tuple(sorted(stars.items())), len(anchors), len(anchors) - len(stars)


# END_BLOCK: DIRECT_STARS


# START_BLOCK: INDEPENDENCE
def _driver_keys(members: Sequence[CanonicalUnit]) -> tuple[str, ...]:
    return tuple(sorted({unit.driver_key.strip() for unit in members if isinstance(unit.driver_key, str) and unit.driver_key.strip()}))


def _anchor_sort_key(
    unit: CanonicalUnit,
    canon: TodayConvergenceCanon | None = None,
    *,
    target_date: date | None = None,
    local_zone: ZoneInfo | None = None,
    lord_of_year: str | None = None,
    firdar_lords: frozenset[str] = frozenset(),
    active_slow_targets: frozenset[str] = frozenset(),
) -> tuple[float, int, float, str]:
    if canon is None:
        return (-unit.strength, 0 if unit.temporal_role == "anchor_today" else 1, -unit.target_salience, unit.canonical_event_id)
    score = unit_effective_score(
        unit,
        canon,
        target_date=target_date,
        local_zone=local_zone,
        lord_of_year=lord_of_year,
        firdar_lords=firdar_lords,
        active_slow_targets=active_slow_targets,
    )
    return (
        -round(score, 9),
        0 if unit.temporal_role == "anchor_today" else 1,
        -unit.target_salience,
        unit.canonical_event_id,
    )


def _select_anchor(
    members: Sequence[CanonicalUnit],
    canon: TodayConvergenceCanon,
    *,
    target_date: date | None = None,
    local_zone: ZoneInfo | None = None,
    lord_of_year: str | None = None,
    firdar_lords: frozenset[str] = frozenset(),
    active_slow_targets: frozenset[str] = frozenset(),
) -> CanonicalUnit:
    anchors = [unit for unit in members if unit.temporal_role == "anchor_today"]
    if not anchors:  # pragma: no cover - guarded by star construction
        raise TodayConvergenceGroupingError("star has no anchor_today unit")
    return min(
        anchors,
        key=lambda unit: (
            0 if _public_polarity_value(unit, canon) is not None else 1,
            *_anchor_sort_key(
                unit,
                canon,
                target_date=target_date,
                local_zone=local_zone,
                lord_of_year=lord_of_year,
                firdar_lords=firdar_lords,
                active_slow_targets=active_slow_targets,
            ),
        ),
    )


# END_BLOCK: INDEPENDENCE


# START_BLOCK: HERO_C1
def _same_target(left: CanonicalUnit, right: CanonicalUnit) -> bool:
    return bool(left.target_key and right.target_key and left.target_key == right.target_key)


def _is_transit_aspect(unit: CanonicalUnit) -> bool:
    return (
        unit.technique_horizon == "transit"
        and isinstance(unit.aspect_type, str)
        and bool(unit.aspect_type.strip())
        and unit.event_class is None
    )


def _hero_pair(
    members: Sequence[CanonicalUnit],
    canon: TodayConvergenceCanon,
    *,
    target_date: date | None = None,
    local_zone: ZoneInfo | None = None,
    lord_of_year: str | None = None,
    firdar_lords: frozenset[str] = frozenset(),
    active_slow_targets: frozenset[str] = frozenset(),
) -> tuple[CanonicalUnit | None, CanonicalUnit | None, Literal["high", "medium"]]:
    def rank_key(unit: CanonicalUnit) -> tuple[float, int, float, str]:
        return _anchor_sort_key(
            unit,
            canon,
            target_date=target_date,
            local_zone=local_zone,
            lord_of_year=lord_of_year,
            firdar_lords=firdar_lords,
            active_slow_targets=active_slow_targets,
        )

    # Branch (a1): rare anchor exact today + independent confirmation
    if _group_balance_is_public(members, canon):
        rare_anchors = sorted(
            (
                unit
                for unit in members
                if unit.temporal_role == "anchor_today"
                and (target_date is None or unit_is_exact_today(unit, target_date, local_zone))
                and unit.rare_anchor_eligible
                and _clean_point_key(unit.source_key) not in _FICTIONAL_SOURCES
                and unit.target_type in canon.hero_target_types
                and _public_polarity_value(unit, canon) is not None
                and unit.driver_key.strip()
            ),
            key=rank_key,
        )
        for rare in rare_anchors:
            is_special = rare.event_class in _V3_SPECIAL_HERO_CLASSES
            confirmations = sorted(
                (
                    unit
                    for unit in members
                    if unit.canonical_event_id != rare.canonical_event_id
                    and unit.temporal_role != "background"
                    and (
                        unit.hero_confirmation_eligible
                        or (
                            is_special
                            and _same_target(rare, unit)
                            and (unit.orb is None or unit.orb <= 0.6)
                        )
                    )
                    and _public_polarity_value(unit, canon) is not None
                    and unit.driver_key.strip()
                    and unit.driver_key != rare.driver_key
                    and _directly_related(rare, unit)
                ),
                key=lambda unit: (
                    0 if unit.hero_confirmation_eligible else 1,
                    *rank_key(unit),
                ),
            )
            if confirmations:
                return rare, confirmations[0], "high"

    # Branch (a2): tight peak-core slow transit aspect triggered today by fresh fast/medium planet
    slow_peaks = sorted(
        (
            unit
            for unit in members
            if unit.temporal_role != "background"
            and _is_transit_aspect(unit)
            and _clean_point_key(unit.source_key) in _SLOW_TRANSIT_CORE_SOURCES
            and unit.target_type in canon.hero_target_types
            and unit.orb is not None
            and unit.orb <= (0.65 if (_unit_is_applying(unit) or unit_is_exact_today(unit, target_date, local_zone)) else 0.30)
            and _public_polarity_value(unit, canon) is not None
            and unit.driver_key.strip()
        ),
        key=rank_key,
    )
    fresh_triggers = sorted(
        (
            unit
            for unit in members
            if unit.temporal_role != "background"
            and unit_is_exact_today(unit, target_date, local_zone)
            and _clean_point_key(unit.source_key) in _FAST_OR_MEDIUM_TRIGGER_SOURCES
            and (unit.orb is None or unit.orb <= 0.8)
            and _public_polarity_value(unit, canon) is not None
            and unit.driver_key.strip()
        ),
        key=rank_key,
    )
    if _group_balance_is_public(members, canon):
        for slow in slow_peaks:
            for trigger in fresh_triggers:
                if trigger.canonical_event_id == slow.canonical_event_id or trigger.driver_key == slow.driver_key:
                    continue
                is_moon_trigger = (
                    _clean_point_key(trigger.source_key) == "MOON"
                    and trigger.event_class not in _V3_SPECIAL_HERO_CLASSES
                )
                if _same_target(slow, trigger):
                    return slow, trigger, "high"
                if (
                    not is_moon_trigger
                    and slow.orb is not None
                    and slow.orb <= 0.40
                    and (trigger.orb is None or trigger.orb <= 0.50)
                    and set(slow.theme_keys).intersection(trigger.theme_keys)
                ):
                    slow_sf = resolve_product_sphere(
                        canon,
                        house=slow.house,
                        technical_spheres=slow.technical_spheres,
                        theme_keys=slow.theme_keys,
                        source_key=slow.source_key,
                        target_key=slow.target_key,
                    )
                    trigger_sf = resolve_product_sphere(
                        canon,
                        house=trigger.house,
                        technical_spheres=trigger.technical_spheres,
                        theme_keys=trigger.theme_keys,
                        source_key=trigger.source_key,
                        target_key=trigger.target_key,
                    )
                    if slow_sf is not None and trigger_sf is not None and slow_sf == trigger_sf:
                        return slow, trigger, "high"

    # Branch (b): multi-driver convergence (>= 2 independent tight fresh drivers, >= 1 non-Moon,
    # hitting same target_key or same non-Moon (sphere, facet) with non-steady public polarity)
    if target_date is not None and _group_balance_is_public(members, canon):
        fresh_public = sorted(
            (
                unit
                for unit in members
                if unit.temporal_role != "background"
                and unit_is_exact_today(unit, target_date, local_zone)
                and (unit.orb is None or unit.orb <= 0.50)
                and unit.target_type in canon.hero_target_types
                and _public_polarity_value(unit, canon) is not None
                and unit.driver_key.strip()
            ),
            key=rank_key,
        )
        sphere_cache: dict[str, tuple[str, str | None] | None] = {}
        for index, first in enumerate(fresh_public):
            first_is_moon = _clean_point_key(first.source_key) == "MOON" and first.event_class not in _V3_SPECIAL_HERO_CLASSES
            for second in fresh_public[index + 1 :]:
                if second.driver_key == first.driver_key:
                    continue
                second_is_moon = _clean_point_key(second.source_key) == "MOON" and second.event_class not in _V3_SPECIAL_HERO_CLASSES
                if first_is_moon and second_is_moon:
                    continue
                if first.temporal_role != "anchor_today" and second.temporal_role != "anchor_today":
                    continue
                if _same_target(first, second):
                    return first, second, "medium"
                if first_is_moon or second_is_moon:
                    continue
                first_sf = sphere_cache.setdefault(
                    first.canonical_event_id,
                    resolve_product_sphere(
                        canon,
                        house=first.house,
                        technical_spheres=first.technical_spheres,
                        theme_keys=first.theme_keys,
                        source_key=first.source_key,
                        target_key=first.target_key,
                    ),
                )
                second_sf = sphere_cache.setdefault(
                    second.canonical_event_id,
                    resolve_product_sphere(
                        canon,
                        house=second.house,
                        technical_spheres=second.technical_spheres,
                        theme_keys=second.theme_keys,
                        source_key=second.source_key,
                        target_key=second.target_key,
                    ),
                )
                if first_sf is not None and second_sf is not None and first_sf == second_sf and first_sf[1] is not None:
                    return first, second, "medium"
    return None, None, "medium"


# END_BLOCK: HERO_C1


# START_BLOCK: SPHERE_PROJECTION
def _group_house(members: Sequence[CanonicalUnit]) -> int | None:
    houses = {unit.house for unit in members if unit.house is not None}
    return next(iter(houses)) if len(houses) == 1 else None


def _project_sphere_facet(
    members: Sequence[CanonicalUnit],
    canon: TodayConvergenceCanon,
    anchor: CanonicalUnit | None = None,
) -> tuple[str, str | None] | None:
    # S15/G1: the anchor is the group's physical convergence locus — its house,
    # technical spheres, and themes decide first. The all-members union remains
    # only as a rescue fallback when the anchor itself is unresolved.
    if anchor is not None:
        anchored = resolve_product_sphere(
            canon,
            house=anchor.house if anchor.house is not None else _group_house(members),
            technical_spheres=anchor.technical_spheres,
            theme_keys=anchor.theme_keys,
            source_key=anchor.source_key,
            target_key=anchor.target_key,
        )
        if anchored is not None:
            return anchored
    technical_spheres = tuple(sorted({
        technical_sphere
        for member in members
        for technical_sphere in member.technical_spheres
    }))
    theme_keys = tuple(sorted({
        theme_key
        for member in members
        for theme_key in member.theme_keys
    }))
    return resolve_product_sphere(
        canon,
        house=_group_house(members),
        technical_spheres=technical_spheres,
        theme_keys=theme_keys,
    )


# END_BLOCK: SPHERE_PROJECTION


# START_BLOCK: AUDIT
def _group_id(member_ids: Sequence[str]) -> str:
    payload = {"identity_version": "cvg_v1", "member_ids": sorted(set(member_ids))}
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "cvg_v1_" + hashlib.sha256(encoded).hexdigest()[:32]


# END_BLOCK: AUDIT


# START_BLOCK: GROUP_BUILD
def build_canonical_groups(
    ledger: CanonicalLedger,
    canon: TodayConvergenceCanon | None = None,
    target_date: date | None = None,
    timezone_name: str = "UTC",
) -> CanonicalGroupingResult:
    # START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-GROUPS.build_canonical_groups
    # purpose: Build direct-star medium/hero groups from one canonical ledger.
    # inputs: ledger — immutable deduplicated CanonicalLedger; canon — validated frozen canon;
    #   optional target_date and IANA timezone_name for v3 peak/trigger/multi-driver resolution.
    # returns: CanonicalGroupingResult — sorted immutable groups and audit; no tone, presentation, or adapter output.
    # side_effects: reads frozen canon when omitted; no writes, network, database, or logs.
    # emitted_logs: none.
    # error_behavior: malformed API input, invalid timezone/date, or duplicate ledger IDs raises
    #   TodayConvergenceGroupingError; excluded units remain audit-only.
    # END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-GROUPS.build_canonical_groups
    resolved_canon = load_today_convergence_canon() if canon is None else canon
    units = _validate_inputs(ledger, resolved_canon)
    if target_date is not None and type(target_date) is not date:
        raise TodayConvergenceGroupingError("today_convergence_groups:target_date")
    lord_of_year, firdar_lords = extract_timelords(units)
    pool, background_exclusions, ineligible_exclusions = _public_pool(units)
    if pool:
        if not isinstance(timezone_name, str) or not timezone_name.strip():
            raise TodayConvergenceGroupingError("today_convergence_groups:invalid_timezone")
        try:
            local_zone: ZoneInfo | None = ZoneInfo(timezone_name)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise TodayConvergenceGroupingError("today_convergence_groups:invalid_timezone") from exc
    else:
        local_zone = None
    active_slow_targets = extract_active_slow_targets(pool)
    stars, candidate_star_count, duplicate_star_count = _star_candidates(pool)
    groups: list[CanonicalConvergenceGroup] = []
    insufficient_independence_count = 0
    group_without_sphere_count = 0

    for _, members in stars:
        independent_driver_keys = _driver_keys(members)
        if len(independent_driver_keys) < 2:
            insufficient_independence_count += 1
            continue
        hero_anchor, hero_confirmation, evidence_level = _hero_pair(
            members,
            resolved_canon,
            target_date=target_date,
            local_zone=local_zone,
            lord_of_year=lord_of_year,
            firdar_lords=firdar_lords,
            active_slow_targets=active_slow_targets,
        )
        anchor = hero_anchor or _select_anchor(
            members,
            resolved_canon,
            target_date=target_date,
            local_zone=local_zone,
            lord_of_year=lord_of_year,
            firdar_lords=firdar_lords,
            active_slow_targets=active_slow_targets,
        )
        sphere_facet = _project_sphere_facet(members, resolved_canon, anchor)
        if sphere_facet is None:
            group_without_sphere_count += 1
            continue
        sphere, facet = sphere_facet
        groups.append(
            CanonicalConvergenceGroup(
                group_id=_group_id([unit.canonical_event_id for unit in members]),
                anchor_unit_id=anchor.canonical_event_id,
                member_units=tuple(sorted(members, key=lambda unit: unit.canonical_event_id)),
                independent_driver_keys=independent_driver_keys,
                hero_anchor_id=hero_anchor.canonical_event_id if hero_anchor is not None else None,
                hero_confirmation_id=hero_confirmation.canonical_event_id if hero_confirmation is not None else None,
                hero_eligible=hero_anchor is not None and hero_confirmation is not None,
                evidence_level=evidence_level if (hero_anchor is not None and hero_confirmation is not None) else "medium",
                sphere=sphere,
                facet=facet,
            )
        )

    ordered_groups = tuple(sorted(groups, key=lambda group: group.group_id))
    hero_count = sum(group.hero_eligible for group in ordered_groups)
    audit = CanonicalGroupingAudit(
        ledger_unit_count=len(units),
        public_evidence_pool_count=len(pool),
        today_anchor_count=sum(unit.temporal_role == "anchor_today" for unit in pool),
        candidate_star_count=candidate_star_count,
        duplicate_star_count=duplicate_star_count,
        group_count=len(ordered_groups),
        hero_count=hero_count,
        medium_count=len(ordered_groups) - hero_count,
        background_exclusion_count=background_exclusions,
        ineligible_exclusion_count=ineligible_exclusions,
        insufficient_independence_count=insufficient_independence_count,
        group_without_sphere_count=group_without_sphere_count,
    )
    return CanonicalGroupingResult(groups=ordered_groups, audit=audit)


# END_BLOCK: GROUP_BUILD


__all__ = [
    "CanonicalConvergenceGroup",
    "CanonicalGroupingAudit",
    "CanonicalGroupingResult",
    "TodayConvergenceGroupingError",
    "build_canonical_groups",
    "extract_active_slow_targets",
    "extract_timelords",
    "unit_effective_score",
    "unit_is_exact_today",
]
