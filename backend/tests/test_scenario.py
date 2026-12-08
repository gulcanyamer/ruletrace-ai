from ruletrace.rules.scenario import Outcome, extract_facets


def test_facet_extraction_english_and_turkish():
    f = extract_facets(
        "An employee wants to access confidential files from a personal laptop while working abroad."
    )
    assert (f.device, f.location, f.data_classes) == ("personal", "abroad", {"confidential"})
    t = extract_facets(
        "Çalışan yurt dışında kişisel bilgisayarından gizli dosyalara erişmek istiyor."
    )
    assert (t.device, t.location, t.data_classes) == ("personal", "abroad", {"confidential"})
    assert extract_facets("Working without the VPN for 45 days").vpn is False
    assert extract_facets("Working without the VPN for 45 days").duration_days == 45


def test_example_scenario_requires_human_review(demo_service):
    r = demo_service.simulate(
        "An employee wants to access confidential company files from a personal laptop while working abroad."
    )
    assert r.outcome == Outcome.CONFLICTING_POLICIES
    assert r.missing_information
    assert any("personal device" in x for x in r.risk_indicators)
    assert "not a legal" in r.disclaimer


def test_unenrolled_personal_device_is_non_compliant(demo_service):
    r = demo_service.simulate(
        "An employee wants to access confidential files from home on a personal laptop that is not enrolled in MDM."
    )
    assert r.outcome == Outcome.NON_COMPLIANT


def test_public_ai_tool_with_source_code_is_non_compliant(demo_service):
    r = demo_service.simulate("A developer wants to paste source code into ChatGPT to debug it.")
    assert r.outcome == Outcome.NON_COMPLIANT
    assert any(a.rule.record.doc_code == "POL-SEC-001" for a in r.assessments)


def test_unrelated_scenario_has_insufficient_information(demo_service):
    r = demo_service.simulate("Someone wants to bring a cake to the office on Friday.")
    assert r.outcome == Outcome.INSUFFICIENT_INFORMATION
