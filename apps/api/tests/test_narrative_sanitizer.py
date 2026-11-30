# ############################################################################
# AI_HEADER: TEST_NARRATIVE_SANITIZER — machine-token leak guard coverage.
# ROLE: Verifies that public narrative text fails closed on known provider
#       signal-name artifacts and the sphere/facet contract.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-NARRATIVE-SANITIZER
# purpose: Exercise the deterministic narrative sanitizer independently from
#   either provider orchestration path.
# owns:
#   - apps/api/tests/test_narrative_sanitizer.py
# inputs: safe, provider-leaked, and sphere/facet-bound text samples.
# outputs: sanitizer boolean and safe-text assertions.
# dependencies: app.services.narrative_sanitizer, pytest.
# side_effects: none.
# emitted_logs: none.
# invariants: forbidden text is never returned as publishable text.
# failure_policy: pytest failure on an accepted machine token.
# END_MODULE_CONTRACT: M-TEST-NARRATIVE-SANITIZER

# START_MODULE_MAP: M-TEST-NARRATIVE-SANITIZER
# public_entrypoints:
#   - pytest test functions
# semantic_blocks:
#   - FORBIDDEN_TOKENS: machine-token and sanitizer boundary assertions.
#   - GROUNDING: cross-sphere domain guards, intra-sphere natural Russian acceptance,
#     lot-name masking, polarity negation windows, and golden false-positive claims.
# owned_tests:
#   - self
# END_MODULE_MAP: M-TEST-NARRATIVE-SANITIZER

from __future__ import annotations

import pytest

from app.services.narrative_sanitizer import (
    has_forbidden_narrative_tokens,
    has_narrative_grounding_violation,
    sanitize_narrative_text,
)


@pytest.mark.parametrize(
    "text",
    [
        "Transit_Mars создаёт напряжение.",
        "Transit_ нельзя показывать.",
        "Natal_Moon поддерживает привычный ритм.",
        "Сигнал Planet нельзя показывать пользователю.",
        "Связка M, Mars не является человеческим описанием.",
        "Natal, Planet, Moon — служебный список.",
    ],
)
def test_machine_driver_artifacts_are_rejected(text: str) -> None:
    assert has_forbidden_narrative_tokens(text) is True
    assert sanitize_narrative_text(text) is None


def test_safe_russian_text_is_trimmed_and_kept() -> None:
    assert sanitize_narrative_text("  Выбери один понятный шаг.  ") == "Выбери один понятный шаг."


def test_grounding_accepts_a_valid_claim_for_its_sphere_and_polarity() -> None:
    assert has_narrative_grounding_violation(
        "Меркурий в гармонии с твоим Ураном помогает точнее проверять документы.",
        allowed_spheres={"documents"},
        polarity="supportive",
    ) is False


def test_grounding_rejects_an_unrelated_sphere() -> None:
    assert has_narrative_grounding_violation(
        "Встречи в сфере отношений могут стать более напряжёнными.",
        allowed_spheres={"documents"},
        polarity="supportive",
    ) is True


def test_grounding_rejects_an_explicit_polarity_antonym() -> None:
    assert has_narrative_grounding_violation(
        "В сфере документов всё легко складывается.",
        allowed_spheres={"documents"},
        polarity="tense",
    ) is True


def test_grounding_rejects_a_foreign_sphere_without_related_allowance() -> None:
    assert has_narrative_grounding_violation(
        "Коммуникация и обучение помогают проверить документы.",
        allowed_spheres={"documents"},
        polarity="supportive",
    ) is True


def test_credit_and_tax_language_is_allowed_within_finance_but_rejected_cross_sphere() -> None:
    assert has_narrative_grounding_violation(
        "Кредит и налог требуют отдельного внимания.",
        allowed_spheres={"finance"},
        allowed_facets={"personal_money"},
        polarity="tense",
    ) is False
    assert has_narrative_grounding_violation(
        "Кредит и налог требуют отдельного внимания.",
        allowed_spheres={"health"},
        allowed_facets={"general_condition"},
        polarity="tense",
    ) is True


def test_financial_obligations_does_not_generalize_tension_to_finance() -> None:
    assert has_narrative_grounding_violation(
        "Во всех финансах сегодня напряжение.",
        allowed_spheres={"finance"},
        allowed_facets={"financial_obligations"},
        polarity="tense",
    ) is True


def test_purchase_and_debt_language_is_allowed_in_finance_but_rejected_cross_sphere() -> None:
    assert has_narrative_grounding_violation(
        "Покупка и долг требуют точного расчёта.",
        allowed_spheres={"finance"},
        polarity="mixed",
    ) is False
    assert has_narrative_grounding_violation(
        "Покупка и долг требуют точного расчёта.",
        allowed_spheres={"documents"},
        polarity="mixed",
    ) is True


def test_health_claim_rejects_diagnosis() -> None:
    assert has_narrative_grounding_violation(
        "Диагноз нельзя выводить из этого сигнала.",
        allowed_spheres={"health"},
        allowed_facets={"general_condition"},
        polarity="mixed",
    ) is True


@pytest.mark.parametrize(
    ("text", "spheres", "facets"),
    [
        ("Финансы помогают внимательнее распределить личные средства.", {"finance"}, {"personal_money"}),
        ("Дом и семья поддерживают спокойную бытовую опору.", {"home_family"}, {None}),
        ("Планы помогают удержать долгосрочное направление.", {"friends_goals"}, {"long_term_goals"}),
    ],
)
def test_valid_new_spheres_and_facets_are_accepted(
    text: str,
    spheres: set[str],
    facets: set[str | None],
) -> None:
    normalized_facets = {facet for facet in facets if facet is not None}
    assert has_narrative_grounding_violation(
        text,
        allowed_spheres=spheres,
        allowed_facets=normalized_facets,
        polarity="supportive",
    ) is False


@pytest.mark.parametrize(
    ("text", "spheres", "facets", "polarity"),
    [
        (
            "Разговор с близким человеком и честное слово партнёра снимают недосказанность.",
            {"relationships"},
            {"romance"},
            "supportive",
        ),
        (
            "Сегодня ощущается напряжение в романтических разговорах.",
            {"relationships"},
            {"romance"},
            "tense",
        ),
        (
            "Перед крупной покупкой сверься со своим общим бюджетом.",
            {"finance"},
            {"personal_money"},
            "mixed",
        ),
        (
            "Карьера и статус дают устойчивую опору в текущих задачах.",
            {"work"},
            {"daily_work"},
            "supportive",
        ),
    ],
)
def test_v7_intra_sphere_natural_words_are_accepted(
    text: str,
    spheres: set[str],
    facets: set[str],
    polarity: str,
) -> None:
    assert has_narrative_grounding_violation(
        text,
        allowed_spheres=spheres,
        allowed_facets=facets,
        polarity=polarity,
    ) is False


@pytest.mark.parametrize(
    ("text", "spheres", "facets", "polarity"),
    [
        (
            "Покупка и цена требуют отдельной проверки.",
            {"documents"},
            {"admin_documents"},
            "mixed",
        ),
        (
            "Кредит и налог нагружают самочувствие.",
            {"health"},
            {"general_condition"},
            "tense",
        ),
        (
            "Свидание и романтика отвлекают от бумаг.",
            {"documents"},
            {"admin_documents"},
            "mixed",
        ),
        (
            "Свидание и романтика меняют личные деньги.",
            {"finance"},
            {"personal_money"},
            "mixed",
        ),
    ],
)
def test_v7_cross_sphere_drift_is_still_rejected(
    text: str,
    spheres: set[str],
    facets: set[str],
    polarity: str,
) -> None:
    assert has_narrative_grounding_violation(
        text,
        allowed_spheres=spheres,
        allowed_facets=facets,
        polarity=polarity,
    ) is True


@pytest.mark.parametrize(
    ("spheres", "facets"),
    [({"money"}, set()), ({"finance"}, {"unknown_facet"})],
)
def test_unknown_sphere_or_facet_fails_closed(
    spheres: set[str],
    facets: set[str],
) -> None:
    assert has_narrative_grounding_violation(
        "Спокойный общий фокус.",
        allowed_spheres=spheres,
        allowed_facets=facets,
        polarity="mixed",
    ) is True


def test_s15_price_pattern_does_not_swallow_assessment_wording() -> None:
    # S15/v7: «оценка/оценить» is not a purchase mention; within finance «покупка» is allowed,
    # while cross-sphere price/purchase drift in work still fails closed.
    assert has_narrative_grounding_violation(
        "В финансовой сфере возможна активность, связанная с оценкой приоритетов.",
        allowed_spheres={"finance"},
        allowed_facets={"personal_money"},
        polarity="mixed",
    ) is False
    assert has_narrative_grounding_violation(
        "Цена покупки сегодня удачная.",
        allowed_spheres={"finance"},
        allowed_facets={"personal_money"},
        polarity="mixed",
    ) is False
    assert has_narrative_grounding_violation(
        "Цена покупки сегодня удачная.",
        allowed_spheres={"work"},
        allowed_facets={"daily_work"},
        polarity="mixed",
    ) is True


def test_s15_romance_adjective_counts_as_facet_wording() -> None:
    # S15: «романтические отношения» is romance-facet wording, not sphere-broad.
    assert has_narrative_grounding_violation(
        "Романтические отношения могут испытывать напряжение из-за конфликтов.",
        allowed_spheres={"relationships"},
        allowed_facets={"romance"},
        polarity="tense",
    ) is False


def test_s17_named_marriage_lot_is_not_partnership_facet_language() -> None:
    assert has_narrative_grounding_violation(
        "Меркурий в гармонии с твоим жребием Брака: сегодня ощущается поддержка и легкость в симпатии и свиданиях.",
        allowed_spheres={"relationships"},
        allowed_facets={"romance"},
        polarity="supportive",
    ) is False


def test_s17_lot_name_mask_does_not_hide_a_second_bare_marriage_word() -> None:
    assert has_narrative_grounding_violation(
        "Жребий Брака помогает оформить бумаги.",
        allowed_spheres={"documents"},
        allowed_facets={"admin_documents"},
        polarity="supportive",
    ) is False
    assert has_narrative_grounding_violation(
        "Жребий Брака активен: брак сегодня выгоден.",
        allowed_spheres={"documents"},
        allowed_facets={"admin_documents"},
        polarity="supportive",
    ) is True


def test_s17_mitigated_supportive_antonym_is_accepted() -> None:
    assert has_narrative_grounding_violation(
        "День помогает снизить напряжение в тренировках.",
        allowed_spheres={"sport"},
        allowed_facets={"training_routine"},
        polarity="supportive",
    ) is False


def test_s17_bare_supportive_antonym_is_still_rejected() -> None:
    assert has_narrative_grounding_violation(
        "Сегодня напряжение в тренировках.",
        allowed_spheres={"sport"},
        allowed_facets={"training_routine"},
        polarity="supportive",
    ) is True


def test_s17_negated_tense_antonym_is_accepted_but_bare_one_is_rejected() -> None:
    assert has_narrative_grounding_violation(
        "Утром будет не легко, к вечеру отпустит.",
        allowed_spheres={"health"},
        allowed_facets={"general_condition"},
        polarity="tense",
    ) is False
    assert has_narrative_grounding_violation(
        "День лёгкий и спокойный.",
        allowed_spheres={"health"},
        allowed_facets={"general_condition"},
        polarity="tense",
    ) is True


def test_v7_romantic_conversations_allowed_in_relationships_and_rejected_cross_sphere() -> None:
    assert has_narrative_grounding_violation(
        "Сегодня ощущается напряжение в романтических разговорах.",
        allowed_spheres={"relationships"},
        allowed_facets={"romance"},
        polarity="tense",
    ) is False
    assert has_narrative_grounding_violation(
        "Сегодня ощущается напряжение в романтических разговорах.",
        allowed_spheres={"finance"},
        allowed_facets={"personal_money"},
        polarity="tense",
    ) is True


@pytest.mark.parametrize(
    ("text", "spheres", "facets", "polarity"),
    [
        (
            "Физический тонус сегодня на подъёме: движения даются легко.",
            {"sport"},
            {"physical_energy"},
            "supportive",
        ),
        (
            "В романтике сегодня симпатия и тёплый разговор по душам.",
            {"relationships"},
            {"romance"},
            "supportive",
        ),
        (
            "Сейчас время пересматривать свои ценности в близости.",
            {"relationships"},
            {"romance"},
            "mixed",
        ),
        (
            "Сейчас, когда долгий период требует выдержки, важно беречь тело.",
            {"sport"},
            {"physical_energy"},
            "mixed",
        ),
        (
            "Семья и уют дома дают опору.",
            {"home_family"},
            {"family_roots"},
            "supportive",
        ),
    ],
)
def test_s21_audit_golden_soft_cross_facet_claims_are_kept(
    text: str,
    spheres: set[str],
    facets: set[str],
    polarity: str,
) -> None:
    # Golden examples copied from the S21 pre-rebalance audit; connective
    # words must not be mistaken for a hard foreign facet.
    assert has_narrative_grounding_violation(
        text,
        allowed_spheres=spheres,
        allowed_facets=facets,
        polarity=polarity,
    ) is False


@pytest.mark.parametrize(
    ("text", "spheres", "facets", "polarity"),
    [
        (
            "Кредит и налог требуют внимания в романтике.",
            {"relationships"},
            {"romance"},
            "mixed",
        ),
        (
            "Встречи в сфере отношений требуют отдельной проверки.",
            {"documents"},
            set(),
            "mixed",
        ),
        (
            "В тексте указан Transit_Mars.",
            {"relationships"},
            {"romance"},
            "supportive",
        ),
        (
            "Диагноз нельзя выводить из этого сигнала.",
            {"health"},
            {"general_condition"},
            "mixed",
        ),
        (
            "Сегодня гармония в делах и напряжение требуют осторожности.",
            {"work"},
            {"daily_work"},
            "supportive",
        ),
    ],
)
def test_s21_hard_cross_sphere_and_forbidden_cases_still_fail_closed(
    text: str,
    spheres: set[str],
    facets: set[str],
    polarity: str,
) -> None:
    assert has_narrative_grounding_violation(
        text,
        allowed_spheres=spheres,
        allowed_facets=facets,
        polarity=polarity,
    ) is True or "Transit_" in text
    if "Transit_" in text:
        assert sanitize_narrative_text(text) is None
