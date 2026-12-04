# ############################################################################
# AI_HEADER: MODULE_SCORING_SERVICE
# ROLE: Scoring layer v2 — canon-based sphere_scores from grace/canon/*.yml
# DEPENDENCIES: yaml, app.schemas.normalization, os, pathlib
# GRACE_ANCHORS: [SCORE_NATAL, SCORE_DAY, SCORE_LEGACY]
# WAVE: W-4.2, W-4.3
# ############################################################################

# START_MODULE_CONTRACT: M-SCORING-SERVICE
# purpose: Score astrological signals into sphere_scores, top_signals, day_status.
#   Uses canon YAML files for sphere definitions, aspect weights, dignities.
# owns:
#   - apps/api/app/services/scoring_service.py
# inputs:
#   - list[AstroSignal]
# outputs:
#   - dict with sphere_scores, top_signals, day_status, planet_scores
# dependencies:
#   - M-CONTRACTS.normalization (AstroSignal)
#   - grace/canon/*.yml (spheres, aspect_rules, dignities)
# side_effects:
#   - none (pure computation with module-level canon cache)
# invariants:
#   - canon YAML loaded once at module level
#   - day_status determined by positive vs negative score ratio
#   - ant-dominance cap prevents single sphere from dominating
# failure_policy:
#   - returns empty scores if canon YAML not found
# END_MODULE_CONTRACT: M-SCORING-SERVICE

# START_MODULE_MAP: M-SCORING-SERVICE
# public_entrypoints:
#   - ScoringService.score_natal
#   - ScoringService.score_day
#   - ScoringService.score
# semantic_blocks:
#   - SCORE_NATAL: score natal-only signals
#   - SCORE_DAY: score natal + transit signals with day_status
#   - SCORE_LEGACY: backward-compat scoring
# owned_tests:
#   - apps/api/tests/test_scoring.py
#   - apps/api/tests/test_normalization_scoring_split.py
# END_MODULE_MAP: M-SCORING-SERVICE

from pathlib import Path

import yaml

from app.schemas.normalization import AstroSignal

# ── Load canon (cached at module level) ────────────────────────

_CANON_DIR = Path(__file__).resolve().parent.parent.parent.parent.parent / "grace" / "canon"

def _load_canon(name: str) -> dict:
    path = _CANON_DIR / f"{name}.v1.yml"
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)

_SPHERES = _load_canon("spheres")
_ASPECTS = _load_canon("aspect_rules")
_DIGNITIES = _load_canon("dignities")

# ── Aspect helpers ─────────────────────────────────────────────

_POSITIVE = {"trine", "sextile"}
_NEGATIVE = {"square", "opposition"}

def _aspect_weight(aspect_type: str) -> float:
    w = _ASPECTS.get("aspect_weights", {}).get(aspect_type.upper())
    return float(w) if w else 0.5

def _aspect_threshold(is_major: bool) -> float:
    key = "major" if is_major else "minor"
    return float(_ASPECTS.get("aspect_threshold", {}).get(key, 0.35))

def _is_major(aspect_type: str) -> bool:
    return aspect_type.upper() in {"CONJUNCTION", "OPPOSITION", "TRINE", "SQUARE"}

# ── Dignity helpers ────────────────────────────────────────────

def _condition_factor(planet: str, sign: str | None, retrograde: bool = False) -> float:
    """Compute condition_factor for a planet in a sign. Range [0.45, 1.35]."""
    cf = 1.0
    bounds = _DIGNITIES.get("condition_factor", {}).get("bounds", [0.45, 1.35])
    
    for m in _DIGNITIES.get("condition_factor", {}).get("modifiers", []):
        if m.get("planet") == planet.upper() and m.get("sign") == (sign or "").upper():
            cf += float(m.get("delta", 0))
    
    if retrograde:
        penalty = _DIGNITIES.get("condition_factor", {}).get("retrograde_penalty", {})
        cf += float(penalty.get(planet.upper(), 0))
    
    return max(bounds[0], min(bounds[1], cf))


def _convergence_curve(n: int) -> float:
    curve = _ASPECTS.get("convergence_curve", {})
    vals = curve.get("values", {2: 0.4, 3: 0.65, 4: 0.8, 5: 0.9})
    n = int(n)
    if n >= 5:
        return float(vals.get(5, 0.9))
    return float(vals.get(n, 0))


# ── Main scoring class ─────────────────────────────────────────

def _base_planet_name(name: str | None) -> str:
    """Normalize planet name: strip Transit_ / Natal_ prefix for canonical lookup."""
    if not name:
        return ""
    n = name.upper()
    if n.startswith("TRANSIT_"):
        return n.removeprefix("TRANSIT_")
    if n.startswith("NATAL_"):
        return n.removeprefix("NATAL_")
    return n


class ScoringService:

    def score_natal(
        self,
        signals: list[AstroSignal],
        *,
        chart_ruler: str | None = None,
    ) -> dict:
        # START_FUNCTION_CONTRACT: F-M-SCORING-SERVICE.score_natal
        # purpose: Score natal-only signals cleanly without transit heuristics, return sphere_scores, top_signals, planet_scores.
        # inputs: signals (list[AstroSignal]), optional chart_ruler (str | None)
        # returns: dict with sphere_scores, top_signals, planet_scores, natal_signals
        # side_effects: none (pure computation)
        # emitted_logs: none
        # error_behavior: returns empty scores on empty input
        # END_FUNCTION_CONTRACT: F-M-SCORING-SERVICE.score_natal
        """Score natal-only signals without transit heuristics or day_status.

        Removes velocity_factor, fictitious strength=1.0 inflation, and dead
        transit convergence from natal evaluation.
        """
        natal_signals = [
            s
            for s in signals
            if not (
                (s.planet and s.planet.upper().startswith("TRANSIT_"))
                or (s.target_planet and s.target_planet.upper().startswith("TRANSIT_"))
            )
        ]
        # START_BLOCK: SCORE_NATAL
        sphere_scores = self._calculate_sphere_scores(natal_signals)
        sphere_scores = self._apply_dominance_cap(sphere_scores)
        top_signals = self._get_natal_top_signals(natal_signals, limit=5)
        planet_scores = self._calculate_natal_planet_scores(
            natal_signals,
            chart_ruler=chart_ruler,
        )
        return {
            "sphere_scores": sphere_scores,
            "top_signals": top_signals,
            "planet_scores": planet_scores,
            "natal_signals": natal_signals,
        }
        # END_BLOCK: SCORE_NATAL

    def score_day(self, signals: list[AstroSignal]) -> dict:
        # START_FUNCTION_CONTRACT: F-M-SCORING-SERVICE.score_day
        # purpose: Score day signals (natal + transit) with day_status.
        # inputs: signals (list[AstroSignal])
        # returns: dict with day_status, sphere_scores, top_signals
        # side_effects: none (pure computation)
        # emitted_logs: scoring.computed
        # error_behavior: returns default values on empty input
        # END_FUNCTION_CONTRACT: F-M-SCORING-SERVICE.score_day
        """Score day signals (natal + transit). Includes day_status.

        This is the production path for TodayService. It returns day_status
        in addition to sphere_scores and top_signals.
        """
        sphere_scores = self._calculate_sphere_scores(signals)
        convergence = self._compute_convergence(signals)
        sphere_scores = self._apply_convergence(sphere_scores, convergence)
        day_status = self._calculate_day_status(signals)
        top_signals = self._get_top_signals(signals, limit=5)
        return {
            "day_status": day_status,
            "sphere_scores": sphere_scores,
            "top_signals": top_signals,
        }

    def score(self, signals: list[AstroSignal]) -> dict:
        # START_FUNCTION_CONTRACT: F-M-SCORING-SERVICE.score
        # purpose: Legacy scoring (backward compat). Returns day_status + sphere_scores + top_signals.
        # inputs: signals (list[AstroSignal])
        # returns: dict with day_status, sphere_scores, top_signals
        # side_effects: none (pure computation)
        # emitted_logs: none
        # error_behavior: returns default values on empty input
        # END_FUNCTION_CONTRACT: F-M-SCORING-SERVICE.score
        """Legacy scoring method. Kept for backward compatibility.

        Prefer score_natal() for natal-only or score_day() for day paths.
        """
        sphere_scores = self._calculate_sphere_scores(signals)
        convergence = self._compute_convergence(signals)
        sphere_scores = self._apply_convergence(sphere_scores, convergence)
        day_status = self._calculate_day_status(signals)
        top_signals = self._get_top_signals(signals, limit=5)
        return {
            "day_status": day_status,
            "sphere_scores": sphere_scores,
            "top_signals": top_signals,
        }

    def _compute_convergence(self, signals: list[AstroSignal]) -> dict:
        """Считает convergence по уникальным technique families (не raw count).
        transit_to_natal и planet_in_house — одна семья 'transit'.
        Когда будет profection/lunar — добавятся отдельные семьи."""
        tech_families = _ASPECTS.get("technique_families", {})
        by_planet: dict[str, set[str]] = {}
        by_house: dict[str, set[str]] = {}

        def _family(s: AstroSignal) -> str:
            """Map signal type to family name."""
            # Check if signal has explicit technique (future-proof)
            tech = getattr(s, "technique", None)
            if tech:
                for fam, members in tech_families.items():
                    if tech in members:
                        return fam
                return tech
            # Derive from signal type
            if s.type in ("aspect", "planet_in_house", "planet_in_sign"):
                return "transit"
            return s.type or "unknown"

        for s in signals:
            fam = _family(s)
            if s.type == "aspect" and s.target_planet:
                p = s.target_planet.upper()
                by_planet.setdefault(p, set()).add(fam)
            if s.type == "planet_in_house" and s.house:
                h = str(s.house)
                by_house.setdefault(h, set()).add(fam)
                if s.planet:
                    p = s.planet.upper()
                    by_planet.setdefault(p, set()).add(fam)

        return {
            "by_planet": {p: len(fams) for p, fams in by_planet.items()},
            "by_house": {h: len(fams) for h, fams in by_house.items()},
        }

    def _apply_convergence(self, sphere_scores: dict, convergence: dict) -> dict:
        sphere_list = _SPHERES.get("spheres", {})
        by_planet = convergence.get("by_planet", {})
        by_house = convergence.get("by_house", {})

        result = dict(sphere_scores)
        for key, sphere in sphere_list.items():
            bonus = 0.0
            for planet, weight in sphere.get("planets", {}).items():
                n = by_planet.get(planet, 0)
                if n >= 2:
                    bonus += _convergence_curve(n) * float(weight)
            for house in sphere.get("houses", []):
                n = by_house.get(str(house), 0)
                if n >= 2:
                    bonus += _convergence_curve(n) * 0.3
            result[key] = round(result.get(key, 0) + bonus, 2)

        # Anti-dominance cap
        return self._apply_dominance_cap(result)

    def _apply_dominance_cap(self, sphere_scores: dict[str, float]) -> dict[str, float]:
        result = dict(sphere_scores)
        total = sum(v for v in result.values() if v > 0)
        cap_pct = float(_ASPECTS.get("dominance_cap", {}).get("threshold", 0.65))
        for key in result:
            if total > 0 and result[key] > cap_pct * total:
                result[key] = round(cap_pct * total, 2)
        return result

    def _calculate_sphere_scores(self, signals: list[AstroSignal]) -> dict:
        """Canon-based sphere scores with aspect weights, dignities, house rulers."""
        sphere_list = _SPHERES.get("spheres", {})
        scores: dict[str, float] = {}

        # Build sign and retrograde context from planet_in_sign / planet_in_house signals so _condition_factor is live.
        sign_by_planet: dict[str, str] = {}
        retrograde_by_planet: dict[str, bool] = {}
        for s in signals:
            if not s.planet:
                continue
            exact_key = s.planet.upper()
            if s.type == "planet_in_sign" and s.sign:
                sign_by_planet[exact_key] = s.sign
                if not exact_key.startswith("TRANSIT_"):
                    base_key = _base_planet_name(s.planet)
                    if base_key:
                        sign_by_planet[base_key] = s.sign
            if s.type in ("planet_in_sign", "planet_in_house") and getattr(s, "retrograde", False):
                retrograde_by_planet[exact_key] = True
                if not exact_key.startswith("TRANSIT_"):
                    base_key = _base_planet_name(s.planet)
                    if base_key:
                        retrograde_by_planet[base_key] = True

        def _planet_condition(
            raw_planet: str | None,
            signal_sign: str | None = None,
            signal_retro: bool = False,
        ) -> float:
            if not raw_planet:
                return 1.0
            exact_key = raw_planet.upper()
            base_name = _base_planet_name(raw_planet)
            if not base_name:
                return 1.0
            if exact_key.startswith("TRANSIT_"):
                sign = signal_sign or sign_by_planet.get(exact_key)
                retro = signal_retro or retrograde_by_planet.get(exact_key, False)
            else:
                sign = signal_sign or sign_by_planet.get(exact_key) or sign_by_planet.get(base_name)
                retro = signal_retro or retrograde_by_planet.get(
                    exact_key, retrograde_by_planet.get(base_name, False)
                )
            if not sign and not retro:
                return 1.0
            return _condition_factor(base_name, sign, retrograde=retro)

        aspects = [s for s in signals if s.type == "aspect"]
        houses = [s for s in signals if s.type == "planet_in_house"]
        softening = _ASPECTS.get("benefic_softening", {})

        for key, sphere in sphere_list.items():
            total = 0.0
            sphere_planets = sphere.get("planets", {})

            # 1. Aspect signals → score per sphere checking both source and target planet weights
            for s in aspects:
                source_name = _base_planet_name(s.planet)
                target_name = _base_planet_name(s.target_planet)
                source_weight = float(sphere_planets.get(source_name, 0)) if source_name else 0.0
                target_weight = float(sphere_planets.get(target_name, 0)) if target_name else 0.0
                if source_weight > 0:
                    source_weight *= _planet_condition(s.planet)
                if target_weight > 0:
                    target_weight *= _planet_condition(s.target_planet)
                planet_weight = max(source_weight, target_weight)
                if planet_weight > 0:
                    aspect_name = (s.aspect_type or "").lower()
                    aw = _aspect_weight(aspect_name)
                    # benefic softening applies regardless of whether benefic/malefic is source or target
                    tension_mod = 0.0
                    participants = {p for p in (source_name, target_name) if p}
                    if aspect_name in _NEGATIVE and participants & {"JUPITER", "VENUS"}:
                        tension_mod = float(
                            softening.get("square_or_opposition_with_benefic", {}).get("tension_delta", 0)
                        )
                    elif aspect_name in _POSITIVE and participants & {"SATURN", "MARS"}:
                        tension_mod = float(
                            softening.get("trine_or_sextile_with_malefic", {}).get("ease_delta", 0)
                        )

                    threshold = _aspect_threshold(_is_major(aspect_name))
                    base = aw * planet_weight * s.strength
                    if base < threshold:
                        continue
                    total += base + tension_mod

            # 2. Planet-in-house signals → score per sphere
            for s in houses:
                house_key = s.house
                if house_key and house_key in sphere.get("houses", []):
                    planet_weight = float(sphere_planets.get(_base_planet_name(s.planet), 0.1))
                    planet_weight *= _planet_condition(
                        s.planet,
                        signal_sign=s.sign,
                        signal_retro=bool(getattr(s, "retrograde", False)),
                    )
                    angular_bonus = float(sphere.get("weight_multipliers", {}).get("angular_house_bonus", 1.0))
                    if house_key in {1, 4, 7, 10}:
                        planet_weight *= angular_bonus
                    total += planet_weight * s.strength

            scores[key] = round(total, 2)

        return scores

    def _calculate_day_status(self, signals: list[AstroSignal]) -> str:
        """Canon-based day_status with aspect weights."""
        aspects = [s for s in signals if s.type == "aspect"]
        positive_score = 0.0
        negative_score = 0.0

        for s in aspects:
            aw = _aspect_weight(s.aspect_type or "")
            threshold = _aspect_threshold(_is_major(s.aspect_type or ""))
            base = aw * s.strength
            if base < threshold:
                continue

            if s.aspect_type in _POSITIVE:
                positive_score += base
            elif s.aspect_type in _NEGATIVE:
                negative_score += base
            else:
                # conjunction — counts 50/50
                positive_score += base * 0.5
                negative_score += base * 0.5

        if positive_score > negative_score * 1.3 and positive_score >= 1.0:
            return "supportive"
        elif negative_score > positive_score * 1.3 and negative_score >= 1.0:
            return "tense"
        return "steady"

    def _get_top_signals(self, signals: list[AstroSignal], limit: int = 5) -> list[AstroSignal]:
        """Top N signals by velocity-weighted daily salience.
        Fast planets (Moon, Sun, Mercury, Venus) get full weight.
        Slow planets (Uranus, Neptune, Pluto) get 0.45× weight.
        Guaranteed Moon slot: if no lunar signal in top, replace last with best Moon."""

        vel_class = _ASPECTS.get("planet_velocity_class", {})
        vel_factor = _ASPECTS.get("velocity_factor", {"fast": 1.0, "medium": 0.7, "slow": 0.45})
        fast_set = set(vel_class.get("fast", ["MOON", "SUN", "MERCURY", "VENUS"]))
        medium_set = set(vel_class.get("medium", ["MARS", "JUPITER", "SATURN"]))
        slow_set = set(vel_class.get("slow", ["URANUS", "NEPTUNE", "PLUTO"]))

        def _daily_salience(s: AstroSignal) -> float:
            # Use pre-computed daily_salience from DayDeltaService if available
            if s.daily_salience is not None:
                return s.daily_salience
            # Fallback: velocity-weighted strength
            name = _base_planet_name(s.planet)
            if name in fast_set:
                vf = float(vel_factor.get("fast", 1.0))
            elif name in medium_set:
                vf = float(vel_factor.get("medium", 0.7))
            elif name in slow_set:
                vf = float(vel_factor.get("slow", 0.45))
            else:
                vf = 0.5
            return s.strength * vf

        ranked = sorted(signals, key=_daily_salience, reverse=True)[:limit]

        # Guaranteed Moon slot (case-insensitive)
        has_moon = any(s.planet and "MOON" in s.planet.upper() for s in ranked)
        if ranked and not has_moon:
            moon_signals = [s for s in signals if s.planet and "MOON" in s.planet.upper()]
            if moon_signals:
                ranked[-1] = max(moon_signals, key=lambda s: s.strength)

        return ranked

    def _build_natal_condition_lookup(
        self,
        signals: list[AstroSignal],
    ) -> dict[str, float]:
        """Compute dignity/retrograde condition_factor per base natal planet name."""
        sign_by_planet: dict[str, str] = {}
        retrograde_by_planet: dict[str, bool] = {}
        for s in signals:
            if not s.planet or s.planet.upper().startswith("TRANSIT_"):
                continue
            name = _base_planet_name(s.planet)
            if not name:
                continue
            if s.sign and (s.type == "planet_in_sign" or name not in sign_by_planet):
                sign_by_planet[name] = s.sign
            if getattr(s, "retrograde", False):
                retrograde_by_planet[name] = True

        conditions: dict[str, float] = {}
        all_names = set(sign_by_planet) | set(retrograde_by_planet)
        for name in all_names:
            sign = sign_by_planet.get(name)
            retro = retrograde_by_planet.get(name, False)
            if not sign and not retro:
                conditions[name] = 1.0
            else:
                conditions[name] = _condition_factor(name, sign, retrograde=retro)
        return conditions

    @staticmethod
    def _natal_house_salience_weight(house: int | None) -> float:
        """Angular houses stand out most; cadent houses rank below tight natal aspects."""
        if house in {1, 4, 7, 10}:
            return 0.65
        if house in {2, 5, 8, 11}:
            return 0.40
        if house in {3, 6, 9, 12}:
            return 0.25
        return 0.25

    @staticmethod
    def _natal_house_dominance_weight(house: int | None) -> float:
        """Prominence multiplier for natal planet-in-house in dominants."""
        if house in {1, 4, 7, 10}:
            return 0.80
        if house in {2, 5, 8, 11}:
            return 0.35
        if house in {3, 6, 9, 12}:
            return 0.15
        return 0.15

    def _get_natal_top_signals(
        self,
        signals: list[AstroSignal],
        limit: int = 5,
    ) -> list[AstroSignal]:
        """Rank pure natal signals without transit velocity_factor or fake strength=1.0 bias."""
        if limit <= 0 or not signals:
            return []
        conditions = self._build_natal_condition_lookup(signals)

        def _natal_salience(s: AstroSignal) -> tuple[float, float, str, str]:
            name = _base_planet_name(s.planet)
            cf = conditions.get(name, 1.0)
            if s.type == "aspect":
                aw = _aspect_weight(s.aspect_type or "")
                score = float(s.strength) * aw
            elif s.type == "planet_in_house":
                score = float(s.strength) * self._natal_house_salience_weight(s.house) * cf
            elif s.type == "planet_in_sign":
                # Peregrine sign placement (cf == 1.0) gets modest weight; strong dignity/debility stands out
                score = float(s.strength) * (0.20 + abs(cf - 1.0))
            else:
                score = float(s.strength) * 0.25
            return (score, float(s.strength), s.type or "", name)

        return sorted(signals, key=_natal_salience, reverse=True)[:limit]

    def _calculate_natal_planet_scores(
        self,
        signals: list[AstroSignal],
        *,
        chart_ruler: str | None = None,
    ) -> dict[str, float]:
        """Score natal planets for dominants using symmetric aspects, angular houses, and chart_ruler."""
        if not signals:
            return {}
        conditions = self._build_natal_condition_lookup(signals)
        planet_scores: dict[str, float] = {}

        for s in signals:
            if (s.planet and s.planet.upper().startswith("TRANSIT_")) or (
                s.target_planet and s.target_planet.upper().startswith("TRANSIT_")
            ):
                continue

            if s.type == "aspect":
                aw = _aspect_weight(s.aspect_type or "")
                pts = float(s.strength) * aw
                src = _base_planet_name(s.planet)
                dst = _base_planet_name(s.target_planet)
                if src:
                    planet_scores[src] = planet_scores.get(src, 0.0) + pts
                if dst and dst != src:
                    planet_scores[dst] = planet_scores.get(dst, 0.0) + pts
            elif s.type == "planet_in_house" and s.planet:
                name = _base_planet_name(s.planet)
                if not name:
                    continue
                cf = conditions.get(name, 1.0)
                hw = self._natal_house_dominance_weight(s.house)
                planet_scores[name] = planet_scores.get(name, 0.0) + float(s.strength) * hw * cf
            elif s.type == "planet_in_sign" and s.planet:
                name = _base_planet_name(s.planet)
                if not name:
                    continue
                cf = conditions.get(name, 1.0)
                planet_scores[name] = planet_scores.get(name, 0.0) + float(s.strength) * 0.30 * cf
            elif s.planet:
                name = _base_planet_name(s.planet)
                if name:
                    planet_scores[name] = planet_scores.get(name, 0.0) + float(s.strength) * 0.25

        ruler = _base_planet_name(chart_ruler)
        if ruler:
            planet_scores[ruler] = planet_scores.get(ruler, 0.0) + 0.85

        return {k: round(v, 4) for k, v in sorted(planet_scores.items(), key=lambda x: (-x[1], x[0]))}

    def _calculate_planet_scores(self, signals: list[AstroSignal]) -> dict[str, float]:
        """Calculate per-planet score from natal signals.

        Sums strength of all signals involving each planet.
        Used for dominant planet determination.
        """
        planet_scores: dict[str, float] = {}
        for s in signals:
            if s.planet:
                # Check raw prefix before stripping TRANSIT_ so transit signals are genuinely excluded
                if s.planet.upper().startswith("TRANSIT_"):
                    continue
                name = _base_planet_name(s.planet)
                planet_scores[name] = planet_scores.get(name, 0.0) + float(s.strength)
            if s.target_planet:
                if s.target_planet.upper().startswith("TRANSIT_"):
                    continue
                name = _base_planet_name(s.target_planet)
                planet_scores[name] = planet_scores.get(name, 0.0) + float(s.strength) * 0.5

        return {k: round(v, 4) for k, v in sorted(planet_scores.items(), key=lambda x: -x[1])}
