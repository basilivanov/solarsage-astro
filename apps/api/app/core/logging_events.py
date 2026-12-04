# ############################################################################
# AI_HEADER: MODULE_OBSERVABILITY_EVENTS
# ROLE: Canonical event registry — Literal types and payload TypedDicts.
# GENERATED FROM: grace/canon/observability.xml §8.5
# DEPENDENCIES: typing (Literal, TypedDict)
# GRACE_ANCHORS: [EVENT_REGISTRY]
# WAVE: W-1.6
# WARNING: This file MUST match the canon. Edit the XML, not this file.
# ############################################################################

# START_MODULE_CONTRACT: M-OBSERVABILITY-EVENTS
# purpose: Define canonical LogEventName literal type for all known events.
# owns:
#   - apps/api/app/core/logging_events.py
# inputs:
#   - none (pure type definitions)
# outputs:
#   - LogEventName Literal type
#   - event payload TypedDicts
# dependencies:
#   - standard library: typing
# side_effects:
#   - none (type-only module)
# invariants:
#   - event names must match grace/canon/observability.xml §8.5
#   - never add runtime logic to this file
# failure_policy:
#   - N/A (type-only module)
# END_MODULE_CONTRACT: M-OBSERVABILITY-EVENTS

# START_MODULE_MAP: M-OBSERVABILITY-EVENTS
# public_entrypoints:
#   - LogEventName
# semantic_blocks:
#   - EVENT_REGISTRY: canonical event name literal
# END_MODULE_MAP: M-OBSERVABILITY-EVENTS

from __future__ import annotations

from typing import Literal


LogEventName = Literal[
    # system / technical
    "system.startup",
    "system.shutdown",
    "system.request",
    "system.error",
    "system.config_loaded",
    "api.prewarm_ok",
    "api.prewarm_failed",
    # auth / profile
    "auth.tg_login_started",
    "auth.tg_login_succeeded",
    "auth.tg_login_failed",
    "auth.ok",
    "auth.session_expired",
    "auth.logout",
    "auth.dev_login_blocked",
    "auth.dev_login_succeeded",
    "profile.viewed",
    "profile.update_started",
    "profile.updated",
    "profile.update_failed",
    "profile.cache_invalidation_requested",
    "profile.cache_invalidated",
    "profile.lazy_created",
    # day / calendar
    "day.viewed",
    "checkin.submitted",
    "checkin.lineage_bound",
    "checkin.lineage_absent",
    "checkin.lineage_preserved",
    "feedback.reminder_sent",
    "feedback.broadcast_skipped",
    "feedback.received",
    "day.payload_built",
    "day.llm_phase_completed",
    "day.pregen_started",
    "day.pregen_user_finished",
    "day.pregen_completed",
    "day.snapshot_published",
    "day.snapshot_conflict_reused",
    "day.snapshot_lookup_hit",
    "day.snapshot_lookup_miss",
    "day.snapshot_superseded",
    "day.impression_recorded",
    "day.impression_rejected",
    "day.narrative_lease_acquired",
    "day.narrative_lease_recovered",
    "day.narrative_lease_skipped",
    "day.narrative_lease_completed",
    "day.narrative_lease_failed",
    "day.narrative_generation_started",
    "day.narrative_generation_completed",
    "day.narrative_generation_failed",
    "day.narrative_claim_nulled",
    "day.load_start",
    "day.load_ok",
    "day.load_timeout",
    # resume / white-screen resilience
    "resume.snapshot_reload",
    "resume.stale_reload",
    "resume.reload_loop_suppressed",
    "app.pagehide_state",
    # static sphere page
    "sphere.natal_generation_completed",
    "sphere.natal_generation_failed",
    "calendar.viewed",
    "calendar.lunar_sidecar_failed",
    # access / referral / payments
    "access.checked",
    "access.subscription_granted",
    "referral.invite_created",
    "referral.signup_credited",
    "payment.intent_created",
    "payment.succeeded",
    "payment.failed",
    "payment.webhook_received",
    # billing (YooKassa)
    "billing.subscription_started",
    "billing.purchase_started",
    "billing.payment_fulfilled",
    "paywall.shown",
    "billing.subscription_canceled",
    "billing.rebill_skipped",
    "billing.rebill_started",
    "billing.rebill_completed",
    "billing.webhook_rejected",
    "billing.fulfillment_blocked",
    "billing.subscription_expired",
    "billing.payment_reconciled",
    # horary
    "horary.question_created",
    "horary.question_create_failed",
    "horary.credit_spent",
    "horary.credit_refunded",
    "horary.generation_enqueued",
    "horary.generation_started",
    "horary.generation_succeeded",
    "horary.generation_failed",
    # election
    "election.search_created",
    "election.search_succeeded",
    "election.search_failed",
    "election.credit_refunded",
    # natal
    "natal.preview_requested",
    "natal.preview_succeeded",
    "natal.preview_failed",
    "natal.context_cache_hit",
    "natal.context_cache_miss",
    "natal.context_build_started",
    "natal.context_cached",
    "natal.context_invalidated",
    "natal.sidecar_called",
    "natal.sidecar_failed",
    "natal.report_generation_requested",
    "natal.report_generation_started",
    "natal.report_generation_succeeded",
    "natal.report_generation_failed",
    # promo campaigns
    "promo.offer_viewed",
    "promo.redemption_succeeded",
    "promo.redemption_rejected",
    "promo.redemption_failed",
    "promo.campaign_created",
    "promo.campaign_disabled",
    "promo.pending_token_saved",
    "promo.pending_auto_apply_failed",
    # sidecar / scoring / llm
    "sidecar.called",
    "scoring.computed",
    "scoring.v2_diff",
    "scoring.valence_diff",
    "scoring.factor_deduplicated",
    "scoring.valence_selected",
    "scoring.valence_failed",
    "llm.requested",
    "llm.response_validated",
    "llm.response_rejected",
    # chat
    "chat.quota_increased",
    "chat.thread_created",
    "chat.message_sent",
    # frontend ux
    "ui.error_boundary_tripped",
    "ui.fixtures_mode_toggled",
    "ui.fetch_started",
    "ui.fetch_succeeded",
    "ui.fetch_failed",
    # frontend observability
    "frontend.runtime_failed",
    "frontend.render_failed",
    "frontend.promise_rejected",
    "frontend.api_request_failed",
    "frontend.api_response_invalid",
    "frontend.flow_failed",
    "frontend.flow_abandoned",
]
