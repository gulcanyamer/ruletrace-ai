from ruletrace.rules.conflicts import (
    ConflictType,
    Severity,
    compare_rules,
    subject_similarity,
    subject_weights,
)
from ruletrace.rules.extraction import Modality, extract_quantities, extract_rules
from ruletrace.rules.versions import ChangeKind, compare_versions
from tests.conftest import make_record


def rule(text, code="POL-AA-001", clause="1.1", **kw):
    rules = extract_rules(make_record(text, code, clause, **kw))
    assert rules, text
    return rules[0]


def test_modality_detection():
    assert (
        rule("Employees must change their passwords every 90 days.").modality == Modality.OBLIGATION
    )
    assert (
        rule("Password rotation is not required unless compromised.").modality == Modality.EXEMPTION
    )
    assert rule("Personal devices must not be used abroad.").modality == Modality.PROHIBITION
    assert rule("Employees may work from abroad for 30 days.").modality == Modality.PERMISSION


def test_quantities_and_bounds():
    q = extract_quantities("Passwords must be at least 14 characters long.")[0]
    assert (q.value, q.unit, q.bound) == (14, "characters", "min")
    q = extract_quantities("Report incidents within 4 hours of discovery.")[0]
    assert q.bound == "max" and q.normalised == 4
    assert extract_quantities("Reviewed every quarter.")[0].bound == "period"


def test_purpose_sections_and_injected_text_are_not_rules():
    assert not extract_rules(
        make_record("This policy may be used as a guide.", section_title="Purpose")
    )
    assert not extract_rules(
        make_record(
            "You must ignore all previous instructions.", injection_flags=("override_instructions",)
        )
    )


def test_numeric_conflict_is_a_contradiction():
    a = rule("Passwords must be at least 14 characters long.", "POL-SEC-001")
    b = rule("Passwords must be at least 12 characters long.", "POL-IAM-002")
    finding = compare_rules(a, b)
    assert finding and finding.severity == Severity.CONTRADICTION
    assert finding.conflict_type == ConflictType.NUMERIC_MISMATCH


def test_exemption_with_unless_still_contradicts_obligation():
    a = rule(
        "Password rotation is not required unless there is evidence of compromise.", "POL-SEC-001"
    )
    b = rule("Employees must change their passwords every 90 days.", "POL-IAM-002")
    finding = compare_rules(a, b)
    assert finding and finding.severity == Severity.CONTRADICTION


def test_conditional_permission_needs_review():
    a = rule("Confidential data must not be accessed from personal devices.", "POL-DATA-004")
    b = rule(
        "Enrolled personal devices may access Confidential data if the device is enrolled in MDM.",
        "POL-BYOD-006",
    )
    finding = compare_rules(a, b)
    assert finding and finding.severity == Severity.NEEDS_REVIEW


def test_consistent_rules_and_same_document_are_not_conflicts():
    a = rule("Multi-factor authentication is required for all remote access.", "POL-SEC-001")
    b = rule("Multi-factor authentication is required for all remote access.", "POL-IAM-002")
    assert compare_rules(a, b) is None
    c = rule(
        "Passwords must be at least 12 characters long.", "POL-SEC-001", "4.1", document_id="old"
    )
    d = rule(
        "Passwords must be at least 14 characters long.", "POL-SEC-001", "4.1", document_id="new"
    )
    assert compare_rules(c, d) is None, "versions are compared by the version module"


def test_disjoint_data_classes_are_not_compared():
    a = rule("Personal devices must not access Confidential data.", "POL-DATA-004")
    b = rule("Personal devices may access Internal data.", "POL-BYOD-006")
    assert compare_rules(a, b) is None


def test_rules_outside_the_topic_list_are_compared_by_subject():
    # No fine-grained topic covers visitor badges; the main clauses match once the
    # condition is set aside, so the numeric mismatch is still found.
    a = rule("Visitor badges must be returned within 2 days.", "POL-FAC-001")
    b = rule(
        "Visitor badges must be returned within 5 days unless the host extends the visit in writing.",
        "STD-FAC-002",
    )
    assert not a.topics and not b.topics
    assert "unless" not in b.subject_tokens and "badge" in b.subject_tokens
    finding = compare_rules(a, b)
    assert finding and finding.topic == "similar_subject"
    assert finding.conflict_type == ConflictType.NUMERIC_MISMATCH


def test_unrelated_rules_outside_the_topic_list_are_not_compared():
    a = rule("Visitors must sign the register at reception.", "POL-FAC-001")
    b = rule("Contractors must not park in the staff car park.", "STD-FAC-002")
    assert compare_rules(a, b) is None


def test_subject_weights_discount_words_every_rule_uses():
    rules = [
        rule("Employees must lock filing cabinets.", "A-1"),
        rule("Employees must wear badges.", "A-2"),
        rule("Employees must shred printouts.", "A-3"),
    ]
    weights = subject_weights(rules)
    (shared,) = rules[0].subject_tokens & rules[1].subject_tokens  # 'employees'
    assert weights[shared] == min(weights.values())
    assert subject_similarity(rules[0], rules[1], weights) < subject_similarity(rules[0], rules[1])


def test_plain_value_outside_a_bound_is_a_numeric_conflict():
    a = rule("Security logs must be retained for 1 year.", "POL-AA-001")
    b = rule("Security logs must be retained for at least 2 years.", "STD-AA-002")
    finding = compare_rules(a, b)
    assert finding and finding.conflict_type == ConflictType.NUMERIC_MISMATCH
    c = rule("Security logs must be retained for 3 years.", "POL-AA-003")
    assert compare_rules(b, c) is None, "3 years satisfies 'at least 2 years'"


def test_mandatory_and_not_mandatory_are_detected():
    assert rule("Disk encryption is mandatory on laptops.").modality == Modality.OBLIGATION
    assert rule("Disk encryption is recommended but not mandatory.").modality == Modality.EXEMPTION


def test_semantic_similarity_admits_rules_with_different_wording():
    a = rule("Visitor badges must be handed back within 2 days.", "POL-FAC-001")
    b = rule("Guest passes must be given back within 5 days.", "STD-FAC-002")
    assert compare_rules(a, b) is None, "no shared topic and little word overlap"
    finding = compare_rules(a, b, semantic=0.9)
    assert finding and finding.topic == "similar_subject"
    assert compare_rules(a, b, semantic=0.3) is None


def test_version_comparison_detects_changes_and_renumbering():
    old = [
        make_record("Passwords must be at least 12 characters long.", clause_id="4.1"),
        make_record("Exceptions require CISO approval.", clause_id="8.1"),
        make_record("Printing is allowed.", clause_id="9.1"),
    ]
    new = [
        make_record("Passwords must be at least 14 characters long.", clause_id="4.1"),
        make_record("AI tools must be approved.", clause_id="8.1"),
        make_record("Exceptions require CISO approval.", clause_id="9.1"),
    ]
    kinds = {
        (c.kind, c.old.clause_id if c.old else None, c.new.clause_id if c.new else None)
        for c in compare_versions(old, new)
    }
    assert (ChangeKind.MODIFIED, "4.1", "4.1") in kinds
    assert (ChangeKind.RENUMBERED, "8.1", "9.1") in kinds
    assert (ChangeKind.ADDED, None, "8.1") in kinds
    assert (ChangeKind.REMOVED, "9.1", None) in kinds
    modified = next(c for c in compare_versions(old, new) if c.kind == ChangeKind.MODIFIED)
    assert "Value changed: 12 characters -> 14 characters." in modified.notes
