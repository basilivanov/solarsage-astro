# ############################################################################
# AI_HEADER: MODULE_CALENDAR_SERVICE
# ROLE: CalendarService — projects a 3-month grid from published snapshots and access.
# DEPENDENCIES: sqlalchemy, app.schemas.calendar, app.schemas.access, snapshot models
# GRACE_ANCHORS: [CALENDAR_GENERATION, SNAPSHOT_INDEX, REAL_ACCESS]
# ############################################################################

# START_MODULE_CONTRACT: M-CALENDAR-SERVICE
# purpose: Generate CalendarPayload for a prev/current/next month grid from
#   published TodaySnapshot heads and real access projections.
# owns:
#   - apps/api/app/services/calendar_service.py
# inputs:
#   - user_id: int
#   - month: str (YYYY-MM format)
#   - today: resolved user-local date for isToday and allowed-range semantics
#   - db: AsyncSession
# outputs:
#   - CalendarPayload
# dependencies:
#   - M-DB-SESSION (AsyncSession)
#   - M-CONTRACTS.calendar (CalendarPayload, CalendarDay, CalendarMeta, AllowedRange)
#   - M-CONTRACTS.access (ContentAccessState)
#   - M-DB-MODELS (TodaySnapshot, AccessLedger)
#   - M-LUNAR-FACTS-SERVICE (LunarFactsService)
# invariants:
#   - Returns exactly 3 months: prev, current, next
#   - Snapshot states are read-only projections: hero, ordinary, or not-computed
#   - Snapshot day tones are copied read-only into dayTone; absent/invalid tones are null.
#   - Missing published snapshots never trigger a calculation
#   - Allowed range is ±2 years from the explicitly provided local date
#   - isToday and allowed range derive from the same explicitly provided date
#   - Superseded snapshot rows are excluded by a local NOT EXISTS query.
# failure_policy:
#   - Invalid month format handled by caller (calendar.py)
#   - Out of range handled by caller
# non_goals:
#   - no calendar UI rendering
# END_MODULE_CONTRACT: M-CALENDAR-SERVICE

# START_MODULE_MAP: M-CALENDAR-SERVICE
# public_entrypoints:
#   - CalendarService.get_calendar
# semantic_blocks:
#   - CALENDAR_GENERATION: generate 3-month grid
#   - SNAPSHOT_INDEX: load published, non-superseded snapshot heads
#   - REAL_ACCESS: bulk-load and project access state without per-day queries
# owned_tests:
#   - apps/api/tests/test_calendar_endpoints.py (W-1.4)
#   - apps/api/tests/test_user_local_date_consumers.py
# END_MODULE_MAP: M-CALENDAR-SERVICE

from __future__ import annotations

import uuid
from calendar import monthrange
from collections.abc import Mapping
from datetime import UTC, date as Date, datetime
from typing import Literal

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.models import AccessLedger, TodaySnapshot, UserProfile
from app.schemas.access import ContentAccessState
from app.schemas.calendar import AllowedRange, CalendarDay, CalendarLunarFields, CalendarMeta, CalendarPayload
from app.schemas.today_convergence import DayTone
from app.services.lunar_facts_service import LunarFactsService
from app.services.today_birth_time import TodayBirthTimeError, resolve_profile_birth_time
from app.services.today_convergence_snapshot import (
    TodayConvergenceSnapshotError,
    compute_today_profile_hash,
)


# START_BLOCK: CALENDAR_GENERATION
class CalendarService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self._lunar_facts = LunarFactsService()

    async def get_calendar(
        self, user_id: uuid.UUID, month: str, *, today: Date
    ) -> CalendarPayload:
        # START_FUNCTION_CONTRACT: F-M-CALENDAR-SERVICE.get_calendar
        # purpose: Get 3-month calendar grid from the published snapshot index.
        # inputs: user_id (UUID), month (str YYYY-MM), today (resolved local date)
        # returns: CalendarPayload with prev/curr/next month days and wire states.
        # side_effects: reads published snapshots, access ledger, and lunar facts.
        # emitted_logs: calendar.viewed
        # error_behavior: invalid month format handled by caller; today is required
        # END_FUNCTION_CONTRACT: F-M-CALENDAR-SERVICE.get_calendar
        """
        Get 3-month calendar grid (prev/curr/next).

        The semantic state is a read-only projection of published snapshot
        heads. Missing dates remain ``not-computed`` and never enter the day
        calculation pipeline.
        """
        # Parse requested month
        requested_date = datetime.strptime(month, "%Y-%m")

        # Calculate prev/curr/next months
        prev_month = self._add_months(requested_date, -1)
        curr_month = requested_date
        next_month = self._add_months(requested_date, 1)

        grid_start = Date(prev_month.year, prev_month.month, 1)
        grid_end = Date(
            next_month.year,
            next_month.month,
            monthrange(next_month.year, next_month.month)[1],
        )

        snapshot_index = await self._load_snapshot_index(
            user_id,
            start_date=grid_start,
            end_date=grid_end,
        )
        access_entries = await self._load_access_entries(user_id)
        lunar_by_date = await self._lunar_facts.facts_for_window(grid_start, grid_end)

        # Generate all days for 3 months
        days = []
        for month_date in [prev_month, curr_month, next_month]:
            days.extend(
                await self._generate_month_days(
                    month_date,
                    curr_month,
                    today,
                    snapshot_index=snapshot_index,
                    access_entries=access_entries,
                    lunar_by_date=lunar_by_date,
                )
            )

        # Calculate allowed range (±2 years from the user's local today).
        allowed_from = Date(today.year - 2, 1, 1)
        allowed_to = Date(today.year + 2, 12, 31)

        # Generate title (e.g., "May 2026")
        title = curr_month.strftime("%B %Y")

        return CalendarPayload(
            meta=CalendarMeta(
                schema_version="calendar/v2",
                contract_version=2,
                generated_at=datetime.now(UTC).isoformat() + "Z",
            ),
            month=month,
            title=title,
            allowed_range=AllowedRange(
                from_=allowed_from.isoformat(),
                to=allowed_to.isoformat(),
            ),
            days=days,
        )

    async def _generate_month_days(
        self,
        month_date: datetime,
        current_month: datetime,
        today,
        *,
        snapshot_index: dict[Date, TodaySnapshot],
        access_entries: list[AccessLedger],
        lunar_by_date: Mapping[Date, CalendarLunarFields] | None = None,
    ) -> list[CalendarDay]:
        """Generate days for one month."""
        year = month_date.year
        month = month_date.month
        _, num_days = monthrange(year, month)

        days = []
        for day in range(1, num_days + 1):
            date = datetime(year, month, day).date()
            is_current_month = (year == current_month.year and month == current_month.month)
            is_today = (date == today)

            access = self._access_for_date(access_entries, date, today)
            snapshot = snapshot_index.get(date)
            day_state = self._day_state(snapshot)
            day_tone = self._day_tone(snapshot)
            lunar = (
                lunar_by_date.get(date)
                if lunar_by_date is not None
                else None
            ) or self._lunar_facts.facts_for_date(date)

            # Disabled if outside current month (for UI purposes)
            disabled = not is_current_month

            days.append(CalendarDay(
                date=date.isoformat(),
                day_number=day,
                is_current_month=is_current_month,
                is_today=is_today,
                disabled=disabled,
                day_state=day_state,
                day_tone=day_tone,
                access=access.model_dump(by_alias=True),  # Convert to dict for Pydantic
                lunar=lunar,
            ))

        return days
# END_BLOCK: CALENDAR_GENERATION

    # START_BLOCK: SNAPSHOT_INDEX
    async def _current_profile_hash(self, user_id: uuid.UUID) -> str | None:
        profile = (
            await self.db.execute(
                select(UserProfile).where(UserProfile.user_id == user_id)
            )
        ).scalar_one_or_none()
        if (
            profile is None
            or profile.birthday is None
            or profile.birth_lat is None
            or profile.birth_lon is None
            or not profile.birth_tz
        ):
            return None
        try:
            resolution = resolve_profile_birth_time(profile)
            return compute_today_profile_hash(profile, resolution)
        except (TodayBirthTimeError, TodayConvergenceSnapshotError):
            return None

    async def _load_snapshot_index(
        self,
        user_id: uuid.UUID,
        *,
        start_date: Date,
        end_date: Date,
        profile_hash: str | None = None,
    ) -> dict[Date, TodaySnapshot]:
        # START_FUNCTION_CONTRACT: F-M-CALENDAR-SERVICE._load_snapshot_index
        # purpose: Load published, non-superseded snapshot heads matching the current profile hash.
        # inputs: user_id, inclusive start/end dates, and optional current profile_hash.
        # returns: One newest head snapshot per target date whose profile_hash matches.
        # side_effects: indexed profile/snapshot SELECTs; no calculation calls.
        # emitted_logs: none
        # error_behavior: database errors propagate; incomplete/invalid profile yields empty index.
        # END_FUNCTION_CONTRACT: F-M-CALENDAR-SERVICE._load_snapshot_index
        resolved_profile_hash = (
            profile_hash if profile_hash is not None else await self._current_profile_hash(user_id)
        )
        if not resolved_profile_hash:
            return {}

        child = aliased(TodaySnapshot)
        statement = (
            select(TodaySnapshot)
            .where(
                TodaySnapshot.user_id == user_id,
                TodaySnapshot.profile_hash == resolved_profile_hash,
                TodaySnapshot.target_date >= start_date,
                TodaySnapshot.target_date <= end_date,
                TodaySnapshot.published_at.is_not(None),
                ~exists(
                    select(1).where(
                        child.user_id == user_id,
                        child.supersedes_snapshot_id == TodaySnapshot.id,
                    )
                ),
            )
            .order_by(
                TodaySnapshot.target_date,
                TodaySnapshot.published_at.desc(),
                TodaySnapshot.id.desc(),
            )
        )
        result = await self.db.execute(statement)
        index: dict[Date, TodaySnapshot] = {}
        for snapshot in result.scalars().all():
            index.setdefault(snapshot.target_date, snapshot)
        return index
    # END_BLOCK: SNAPSHOT_INDEX

    # START_BLOCK: REAL_ACCESS
    async def _load_access_entries(self, user_id: uuid.UUID) -> list[AccessLedger]:
        # START_FUNCTION_CONTRACT: F-M-CALENDAR-SERVICE._load_access_entries
        # purpose: Load the user's access window once for the three-month projection.
        # inputs: user_id (UUID).
        # returns: Access ledger rows ordered by start and end date.
        # side_effects: one access-ledger SELECT.
        # emitted_logs: none
        # error_behavior: database errors propagate.
        # END_FUNCTION_CONTRACT: F-M-CALENDAR-SERVICE._load_access_entries
        result = await self.db.execute(
            select(AccessLedger)
            .where(AccessLedger.user_id == user_id)
            .order_by(AccessLedger.start_date, AccessLedger.end_date)
        )
        return list(result.scalars().all())

    @staticmethod
    def _access_for_date(
        entries: list[AccessLedger],
        target_date: Date,
        current_date: Date,
    ) -> ContentAccessState:
        # START_FUNCTION_CONTRACT: F-M-CALENDAR-SERVICE._access_for_date
        # purpose: Project one ContentAccessState from a bulk-loaded access window.
        # inputs: access ledger rows, target date, and resolved local current date.
        # returns: full, preview, or locked access projection.
        # side_effects: none.
        # emitted_logs: none
        # error_behavior: never raises for an empty access window.
        # END_FUNCTION_CONTRACT: F-M-CALENDAR-SERVICE._access_for_date
        for entry in entries:
            if entry.start_date <= target_date <= entry.end_date:
                days_left = (entry.end_date - target_date).days + 1
                if entry.entry_type == "referral_bonus":
                    return ContentAccessState(
                        state="full",
                        reason="active_referral_days",
                        referral_days_left=days_left,
                        subscription_active=None,
                        access_until=entry.end_date.isoformat(),
                    )
                return ContentAccessState(
                    state="full",
                    reason="active_subscription",
                    referral_days_left=None,
                    subscription_active=True,
                    access_until=entry.end_date.isoformat(),
                )

        if not entries:
            if target_date <= current_date:
                return ContentAccessState(state="preview", reason="expired_access")
            return ContentAccessState(state="locked", reason="outside_access_window")

        last_entry = max(entries, key=lambda entry: entry.end_date)
        if target_date > last_entry.end_date and target_date > current_date:
            return ContentAccessState(
                state="locked",
                reason="outside_access_window",
                access_until=last_entry.end_date.isoformat(),
            )
        return ContentAccessState(
            state="preview",
            reason="expired_access",
            access_until=last_entry.end_date.isoformat(),
        )

    @staticmethod
    def _day_state(snapshot: TodaySnapshot | None) -> Literal["hero", "ordinary", "not-computed"]:
        # START_FUNCTION_CONTRACT: F-M-CALENDAR-SERVICE._day_state
        # purpose: Map one published deterministic snapshot to the calendar wire state.
        # inputs: optional published snapshot head.
        # returns: hero, ordinary, or not-computed.
        # side_effects: none.
        # emitted_logs: none
        # error_behavior: a published state other than convergence is ordinary.
        # END_FUNCTION_CONTRACT: F-M-CALENDAR-SERVICE._day_state
        if snapshot is None:
            return "not-computed"
        result = snapshot.deterministic_result_json
        state = result.get("state") if isinstance(result, dict) else None
        return "hero" if state == "convergence_today" else "ordinary"

    @staticmethod
    def _day_tone(snapshot: TodaySnapshot | None) -> DayTone | None:
        # START_FUNCTION_CONTRACT: F-M-CALENDAR-SERVICE._day_tone
        # purpose: Copy the published deterministic day tone into one calendar cell.
        # inputs: optional published snapshot head.
        # returns: steady, supportive, mixed, tense, or None when no valid snapshot tone exists.
        # side_effects: none; never calculates or mutates the snapshot.
        # emitted_logs: none.
        # error_behavior: missing or malformed legacy tone becomes None.
        # END_FUNCTION_CONTRACT: F-M-CALENDAR-SERVICE._day_tone
        if snapshot is None or not isinstance(snapshot.deterministic_result_json, dict):
            return None
        tone = snapshot.deterministic_result_json.get("day_tone")
        if tone not in {"steady", "supportive", "mixed", "tense"}:
            return None
        return tone
    # END_BLOCK: REAL_ACCESS

    def _add_months(self, date: datetime, months: int) -> datetime:
        """Add months to date, handling year rollover."""
        month = date.month + months
        year = date.year

        while month > 12:
            month -= 12
            year += 1
        while month < 1:
            month += 12
            year -= 1

        return datetime(year, month, 1)
