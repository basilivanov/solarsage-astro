# ############################################################################
# AI_HEADER: TEST_TODAY-SNAPSHOT-SERVICE — atomic snapshot publication tests.
# ROLE: Proves typed PostgreSQL insert-on-conflict publication, owned lookup,
#       immutable JSON boundaries, sanitized failures, and registry/source rules.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-TODAY-SNAPSHOT-SERVICE
# purpose: Validate the pure service contract around TodaySnapshot publication.
# owns:
#   - apps/api/tests/test_today_snapshot_service.py
# inputs: Typed snapshot documents, UUID owners, fake async sessions, and registry files.
# outputs: Unit evidence for insert, conflict reuse, owned lookup, errors, and logs.
# dependencies: today_snapshot_service, today_convergence_snapshot, TodaySnapshot, SQLAlchemy PostgreSQL compiler.
# side_effects: Fake session calls only; no database or network.
# emitted_logs: day.snapshot_published, day.snapshot_conflict_reused, day.snapshot_lookup_hit, day.snapshot_lookup_miss, system.error.
# invariants: no check-then-insert, no update path, no raw identity/JSON in logs.
# failure_policy: typed persistence failure only for SQLAlchemy errors; unexpected programming errors propagate.
# END_MODULE_CONTRACT: M-TEST-TODAY-SNAPSHOT-SERVICE

# START_MODULE_MAP: M-TEST-TODAY-SNAPSHOT-SERVICE
# public_entrypoints:
#   - pytest test functions
# semantic_blocks:
#   - INPUT_BOUNDARY: strict owner/document validation before SQL.
#   - PUBLICATION: typed row values and PostgreSQL conflict reuse.
#   - OWNED_LOOKUP: owner-scoped hit/miss without existence leakage.
#   - FAILURE_AND_REGISTRY: sanitized SQL failure, source, and event parity.
# owned_tests:
#   - self
# END_MODULE_MAP: M-TEST-TODAY-SNAPSHOT-SERVICE

from __future__ import annotations

import json
from copy import deepcopy
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError

from app.db.models import TodaySnapshot
from app.services.today_convergence_snapshot import TodayConvergenceSnapshotDocument
from app.services.today_snapshot_service import (
    TodaySnapshotImpression,
    TodaySnapshotLineageError,
    TodaySnapshotPersistenceError,
    TodaySnapshotPublication,
    TodaySnapshotService,
)


OWNER_ID = UUID("11111111-1111-4111-8111-111111111111")
OTHER_OWNER_ID = UUID("22222222-2222-4222-8222-222222222222")
SNAPSHOT_ID = UUID("33333333-3333-4333-8333-333333333333")


def document() -> TodayConvergenceSnapshotDocument:
    return TodayConvergenceSnapshotDocument(
        target_date=date(2026, 7, 31),
        timezone="Europe/Moscow",
        profile_hash="p" * 64,
        input_hash="i" * 64,
        canon_hash="c" * 64,
        formula_version="formula-1",
        calculation_version="calc-1",
        ephemeris_artifact_id="artifact-1",
        birth_time_mode="exact",
        birth_time_range={"start": "14:30", "end": "14:30"},
        canonical_input_json={"nested": {"input": [1, 2]}},
        deterministic_result_json={"state": "quiet_day", "selected": {"convergences": []}},
    )


def row(owner_id: UUID = OWNER_ID, snapshot_id: UUID = SNAPSHOT_ID) -> TodaySnapshot:
    value = document()
    return TodaySnapshot(
        id=snapshot_id,
        user_id=owner_id,
        target_date=value.target_date,
        timezone=value.timezone,
        profile_hash=value.profile_hash,
        input_hash=value.input_hash,
        canon_hash=value.canon_hash,
        formula_version=value.formula_version,
        calculation_version=value.calculation_version,
        ephemeris_artifact_id=value.ephemeris_artifact_id,
        birth_time_mode=value.birth_time_mode,
        birth_time_range=deepcopy(value.birth_time_range),
        deterministic_result_json=deepcopy(value.deterministic_result_json),
        canonical_input_json=deepcopy(value.canonical_input_json),
    )


class _ScalarsResult:
    def __init__(self, items):
        self._items = list(items)

    def all(self):
        return list(self._items)


class Result:
    def __init__(self, value, *, rowcount=None):
        self.value = value
        self.rowcount = rowcount

    def scalar_one_or_none(self):
        return self.value

    def first(self):
        return self.value

    def scalars(self):
        if isinstance(self.value, list):
            return _ScalarsResult(self.value)
        return _ScalarsResult([] if self.value is None else [self.value])


class FakeSession:
    def __init__(self, responses=None, execute_error=None):
        self.responses = list(responses or [])
        self.execute_error = execute_error
        self.statements = []
        self.operations = []
        self.commit_count = 0
        self.rollback_count = 0
        self.flush_count = 0

    async def execute(self, statement):
        self.statements.append(statement)
        self.operations.append("execute")
        if self.execute_error is not None:
            if callable(self.execute_error):
                raise self.execute_error(len(self.statements))
            raise self.execute_error
        next_item = self.responses.pop(0) if self.responses else None
        if isinstance(next_item, Result):
            return next_item
        return Result(next_item)

    async def commit(self):
        self.commit_count += 1
        self.operations.append("commit")

    async def rollback(self):
        self.rollback_count += 1
        self.operations.append("rollback")

    async def flush(self):
        self.flush_count += 1
        self.operations.append("flush")


def compiled(statement) -> str:
    return str(statement.compile(dialect=postgresql.dialect()))


@pytest.mark.asyncio
async def test_invalid_owner_or_document_fails_before_session_call() -> None:
    session = FakeSession()
    service = TodaySnapshotService(session)

    with pytest.raises(TypeError, match="user_id"):
        await service.publish_or_load("not-a-uuid", document())
    with pytest.raises(TypeError, match="document"):
        await service.publish_or_load(OWNER_ID, object())

    assert session.statements == []
    assert session.commit_count == 0


@pytest.mark.asyncio
async def test_publication_copies_all_typed_fields_and_json_values() -> None:
    value = document()
    session = FakeSession(responses=[SNAPSHOT_ID, row()])
    service = TodaySnapshotService(session)

    publication = await service.publish_or_load(OWNER_ID, value)

    assert isinstance(publication, TodaySnapshotPublication)
    assert publication.outcome == "published"
    assert publication.snapshot.id == SNAPSHOT_ID
    statement_sql = compiled(session.statements[0])
    assert "ON CONFLICT ON CONSTRAINT uq_today_snapshots_identity DO NOTHING" in statement_sql
    params = session.statements[0].compile(dialect=postgresql.dialect()).params
    assert params["user_id"] == OWNER_ID
    assert params["target_date"] == value.target_date
    assert params["timezone"] == value.timezone
    assert params["profile_hash"] == value.profile_hash
    assert params["input_hash"] == value.input_hash
    assert params["canon_hash"] == value.canon_hash
    assert params["formula_version"] == value.formula_version
    assert params["calculation_version"] == value.calculation_version
    assert params["ephemeris_artifact_id"] == value.ephemeris_artifact_id
    assert params["birth_time_mode"] == value.birth_time_mode
    assert params["birth_time_range"] == value.birth_time_range
    assert params["canonical_input_json"] == value.canonical_input_json
    assert params["deterministic_result_json"] == value.deterministic_result_json
    assert params["canonical_input_json"] is not value.canonical_input_json
    assert params["canonical_input_json"]["nested"] is not value.canonical_input_json["nested"]
    assert session.operations == ["execute", "execute", "commit"]


@pytest.mark.asyncio
async def test_conflict_returns_committed_winner_without_update_or_mutation() -> None:
    value = document()
    winner = row()
    session = FakeSession(responses=[None, winner])
    service = TodaySnapshotService(session)

    publication = await service.publish_or_load(OWNER_ID, value)

    assert publication.outcome == "conflict_reused"
    assert publication.snapshot is winner
    assert all("UPDATE" not in compiled(statement) for statement in session.statements)
    assert session.commit_count == 1


@pytest.mark.asyncio
async def test_logging_failure_does_not_change_committed_publication(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.services.today_snapshot_service.log_event",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("logging unavailable")),
    )
    session = FakeSession(responses=[SNAPSHOT_ID, row()])

    publication = await TodaySnapshotService(session).publish_or_load(OWNER_ID, document())

    assert publication.outcome == "published"
    assert publication.snapshot.id == SNAPSHOT_ID
    assert session.commit_count == 1
    assert session.rollback_count == 0


@pytest.mark.asyncio
async def test_owned_lookup_requires_owner_and_logs_hit_or_miss(monkeypatch) -> None:
    events = []
    monkeypatch.setattr(
        "app.services.today_snapshot_service.log_event",
        lambda event, **kwargs: events.append((event, kwargs)),
    )
    hit_session = FakeSession(responses=[row()])
    hit = await TodaySnapshotService(hit_session).load_owned(OWNER_ID, SNAPSHOT_ID)
    miss_session = FakeSession(responses=[None])
    miss = await TodaySnapshotService(miss_session).load_owned(OTHER_OWNER_ID, SNAPSHOT_ID)

    assert hit is not None
    assert miss is None
    lookup_sql = compiled(hit_session.statements[0])
    assert "today_snapshots.id" in lookup_sql
    assert "today_snapshots.user_id" in lookup_sql
    assert [event[0] for event in events] == ["day.snapshot_lookup_hit", "day.snapshot_lookup_miss"]
    assert events[0][1]["payload"] == {"lookup": "owned_id"}
    assert events[1][1]["payload"] == {"lookup": "owned_id"}
    assert str(OWNER_ID) not in json.dumps(events)
    assert str(SNAPSHOT_ID) not in json.dumps(events)


@pytest.mark.asyncio
async def test_sqlalchemy_failure_rolls_back_and_logs_sanitized_error(monkeypatch) -> None:
    events = []
    monkeypatch.setattr(
        "app.services.today_snapshot_service.log_event",
        lambda event, **kwargs: events.append((event, kwargs)),
    )
    db_error = OperationalError("INSERT secret statement", {}, RuntimeError("raw params"))
    session = FakeSession(execute_error=db_error)

    with pytest.raises(TodaySnapshotPersistenceError, match="today_snapshot:persistence"):
        await TodaySnapshotService(session).publish_or_load(OWNER_ID, document())

    assert session.rollback_count == 1
    error_events = [event for event in events if event[0] == "system.error"]
    assert len(error_events) == 1
    assert error_events[0][1]["error"] == {"type": "OperationalError"}
    assert "secret" not in json.dumps(error_events)
    assert "raw params" not in json.dumps(error_events)


@pytest.mark.asyncio
async def test_unexpected_non_sql_error_propagates(monkeypatch) -> None:
    session = FakeSession(execute_error=RuntimeError("programming bug"))

    with pytest.raises(RuntimeError, match="programming bug"):
        await TodaySnapshotService(session).publish_or_load(OWNER_ID, document())

    assert session.rollback_count == 0


def test_service_source_has_postgres_insert_without_check_update_retry_or_legacy_path() -> None:
    source = Path(__file__).resolve().parents[1].joinpath("app/services/today_snapshot_service.py").read_text(
        encoding="utf-8"
    )

    assert "on_conflict_do_nothing" in source
    assert "select(" in source
    assert "UPDATE" not in source
    assert "retry" not in source.lower()
    assert "today_service" not in source
    assert "llm" not in source.lower()


def test_snapshot_event_names_are_identical_in_xml_python_and_typescript() -> None:
    expected = {
        "day.snapshot_published",
        "day.snapshot_conflict_reused",
        "day.snapshot_lookup_hit",
        "day.snapshot_lookup_miss",
    }
    root = Path(__file__).resolve().parents[3]
    xml = (root / "grace/canon/observability.xml").read_text(encoding="utf-8")
    python = (root / "apps/api/app/core/logging_events.py").read_text(encoding="utf-8")
    typescript = (root / "lib/log/events.gen.ts").read_text(encoding="utf-8")

    assert all(f'name="{event}"' in xml for event in expected)
    assert all(f'"{event}"' in python for event in expected)
    assert all(f'"{event}"' in typescript for event in expected)


@pytest.mark.asyncio
async def test_document_validation_and_load_current_and_supersession_paths() -> None:
    from dataclasses import replace

    session = FakeSession()
    service = TodaySnapshotService(session)

    with pytest.raises(TypeError, match="target_date"):
        await service.publish_or_load(OWNER_ID, replace(document(), target_date="2026-07-31"))  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="timezone"):
        await service.publish_or_load(OWNER_ID, replace(document(), timezone=123))  # type: ignore[arg-type]
    with pytest.raises(TodaySnapshotLineageError, match="invalid_timezone"):
        await service.publish_or_load(OWNER_ID, replace(document(), timezone="Invalid/Zone"))
    with pytest.raises(TypeError, match="state"):
        await service.publish_or_load(OWNER_ID, replace(document(), deterministic_result_json={}))
    with pytest.raises(TypeError, match="birth_time_mode"):
        await service.publish_or_load(OWNER_ID, replace(document(), birth_time_mode=123))  # type: ignore[arg-type]

    # load_current validation + hit + miss + SQLAlchemyError
    with pytest.raises(TypeError, match="user_id"):
        await service.load_current("bad", date(2026, 7, 31))  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="target_date"):
        await service.load_current(OWNER_ID, "2026-07-31")  # type: ignore[arg-type]

    snap = row()
    hit_session = FakeSession(responses=[snap])
    assert await TodaySnapshotService(hit_session).load_current(OWNER_ID, date(2026, 7, 31)) is snap
    miss_session = FakeSession(responses=[None])
    assert await TodaySnapshotService(miss_session).load_current(OWNER_ID, date(2026, 7, 31)) is None

    err_session = FakeSession(execute_error=OperationalError("SELECT err", {}, RuntimeError("boom")))
    with pytest.raises(TodaySnapshotPersistenceError, match="persistence"):
        await TodaySnapshotService(err_session).load_current(OWNER_ID, date(2026, 7, 31))
    assert err_session.rollback_count == 1

    # publish_superseding validation + parent checks + published + conflict_reused + fork
    observed = datetime(2026, 7, 31, 10, 0, tzinfo=timezone.utc)
    parent_id = UUID("44444444-4444-4444-8444-444444444444")
    with pytest.raises(TypeError, match="user_id"):
        await service.publish_superseding("bad", document(), parent_id, observed_at=observed)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="supersedes_snapshot_id"):
        await service.publish_superseding(OWNER_ID, document(), "bad", observed_at=observed)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="observed_at"):
        await service.publish_superseding(OWNER_ID, document(), parent_id, observed_at=datetime(2026, 7, 31, 10, 0))
    with pytest.raises(TodaySnapshotLineageError, match="past_target"):
        await service.publish_superseding(
            OWNER_ID,
            replace(document(), target_date=date(2026, 7, 30)),
            parent_id,
            observed_at=observed,
        )

    parent_row = row(snapshot_id=parent_id)
    child_id = UUID("55555555-5555-4555-8555-555555555555")
    child_row = row(snapshot_id=child_id)
    child_row.supersedes_snapshot_id = parent_id

    not_found_session = FakeSession(responses=[None])
    with pytest.raises(TodaySnapshotLineageError, match="parent_not_found"):
        await TodaySnapshotService(not_found_session).publish_superseding(
            OWNER_ID, document(), parent_id, observed_at=observed
        )

    wrong_date_parent = row(snapshot_id=parent_id)
    wrong_date_parent.target_date = date(2026, 8, 1)
    date_session = FakeSession(responses=[wrong_date_parent])
    with pytest.raises(TodaySnapshotLineageError, match="parent_date"):
        await TodaySnapshotService(date_session).publish_superseding(
            OWNER_ID, document(), parent_id, observed_at=observed
        )

    reused_session = FakeSession(responses=[parent_row, child_row])
    reused = await TodaySnapshotService(reused_session).publish_superseding(
        OWNER_ID, document(), parent_id, observed_at=observed
    )
    assert reused.outcome == "conflict_reused" and reused.snapshot is child_row

    mismatched_child = row(snapshot_id=child_id)
    mismatched_child.input_hash = "z" * 64
    fork_session = FakeSession(responses=[parent_row, mismatched_child])
    with pytest.raises(TodaySnapshotLineageError, match="supersession_fork"):
        await TodaySnapshotService(fork_session).publish_superseding(
            OWNER_ID, document(), parent_id, observed_at=observed
        )

    pub_session = FakeSession(responses=[parent_row, None, child_id, child_row])
    pub = await TodaySnapshotService(pub_session).publish_superseding(
        OWNER_ID, document(), parent_id, observed_at=observed
    )
    assert pub.outcome == "published" and pub.snapshot is child_row

    sup_err = FakeSession(execute_error=OperationalError("SUP err", {}, RuntimeError("boom")))
    with pytest.raises(TodaySnapshotPersistenceError, match="persistence"):
        await TodaySnapshotService(sup_err).publish_superseding(
            OWNER_ID, document(), parent_id, observed_at=observed
        )


@pytest.mark.asyncio
async def test_record_impression_and_invalidate_non_historical_unit_paths() -> None:
    session = FakeSession()
    service = TodaySnapshotService(session)
    source_id = UUID("66666666-6666-4666-8666-666666666666")
    observed = datetime(2026, 7, 31, 10, 0, tzinfo=timezone.utc)

    with pytest.raises(TypeError, match="user_id"):
        await service.record_impression("bad", SNAPSHOT_ID, "day")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="snapshot_id"):
        await service.record_impression(OWNER_ID, "bad", "day")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="source_snapshot_id"):
        await service.record_impression(OWNER_ID, SNAPSHOT_ID, "lookahead", source_snapshot_id="bad")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="surface"):
        await service.record_impression(OWNER_ID, SNAPSHOT_ID, "other")  # type: ignore[arg-type]

    assert await service.record_impression(OWNER_ID, SNAPSHOT_ID, "day", source_snapshot_id=source_id, observed_at=observed) is None
    assert await TodaySnapshotService(FakeSession(responses=[None])).record_impression(
        OWNER_ID, SNAPSHOT_ID, "day", observed_at=observed
    ) is None

    bad_tz_snap = row()
    bad_tz_snap.timezone = "Mars/Olympus"
    assert await TodaySnapshotService(FakeSession(responses=[bad_tz_snap])).record_impression(
        OWNER_ID, SNAPSHOT_ID, "day", observed_at=observed
    ) is None

    quiet_src = row(snapshot_id=source_id)
    quiet_src.target_date = date(2026, 7, 31)
    quiet_src.timezone = "Europe/Moscow"
    lookahead_target = row(snapshot_id=SNAPSHOT_ID)
    lookahead_target.target_date = date(2026, 8, 1)
    lookahead_target.timezone = "Europe/Moscow"

    rec_session = FakeSession(responses=[lookahead_target, quiet_src, (SNAPSHOT_ID, observed)])
    rec = await TodaySnapshotService(rec_session).record_impression(
        OWNER_ID, SNAPSHOT_ID, "lookahead", source_snapshot_id=source_id, observed_at=observed
    )
    assert isinstance(rec, TodaySnapshotImpression) and rec.outcome == "recorded"

    already_snap = row(snapshot_id=SNAPSHOT_ID)
    already_snap.target_date = date(2026, 7, 31)
    already_snap.timezone = "UTC"
    already_snap.first_day_seen_at = observed
    existing_session = FakeSession(responses=[already_snap, None, already_snap])
    existing = await TodaySnapshotService(existing_session).record_impression(
        OWNER_ID, SNAPSHOT_ID, "day", observed_at=observed
    )
    assert existing is not None and existing.outcome == "existing"

    imp_err = FakeSession(execute_error=OperationalError("IMP err", {}, RuntimeError("boom")))
    with pytest.raises(TodaySnapshotPersistenceError, match="persistence"):
        await TodaySnapshotService(imp_err).record_impression(OWNER_ID, SNAPSHOT_ID, "day", observed_at=observed)

    # invalidate_non_historical validation + empty + commit/flush + SQL error
    with pytest.raises(TypeError, match="user_id"):
        await service.invalidate_non_historical("bad", from_date=date(2026, 7, 31))  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="from_date"):
        await service.invalidate_non_historical(OWNER_ID, from_date="2026-07-31")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="current_profile_hash"):
        await service.invalidate_non_historical(OWNER_ID, from_date=date(2026, 7, 31), current_profile_hash=123)  # type: ignore[arg-type]

    empty_inv = FakeSession(responses=[Result([])])
    assert await TodaySnapshotService(empty_inv).invalidate_non_historical(OWNER_ID, from_date=date(2026, 7, 31)) == 0
    assert empty_inv.commit_count == 0

    inv_commit = FakeSession(responses=[Result([SNAPSHOT_ID]), Result(None), Result(None), Result(None), Result(None, rowcount=1)])
    assert await TodaySnapshotService(inv_commit).invalidate_non_historical(
        OWNER_ID, from_date=date(2026, 7, 31), current_profile_hash="h" * 64, commit=True
    ) == 1
    assert inv_commit.commit_count == 1

    inv_flush = FakeSession(responses=[Result([SNAPSHOT_ID]), Result(None), Result(None), Result(None), Result(None, rowcount=2)])
    assert await TodaySnapshotService(inv_flush).invalidate_non_historical(
        OWNER_ID, from_date=date(2026, 7, 31), commit=False
    ) == 2
    assert inv_flush.flush_count == 1

    inv_err = FakeSession(execute_error=OperationalError("DEL err", {}, RuntimeError("boom")))
    with pytest.raises(TodaySnapshotPersistenceError, match="persistence"):
        await TodaySnapshotService(inv_err).invalidate_non_historical(OWNER_ID, from_date=date(2026, 7, 31))
    assert inv_err.rollback_count == 1
