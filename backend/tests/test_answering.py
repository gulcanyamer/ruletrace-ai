from ruletrace.generation.answerer import AnswerService, AnswerStatus
from ruletrace.text import quote_in_text


class FakeLLM:
    name = "fake/llm"

    def __init__(self, response):
        self.response = response

    def complete_json(self, system, user):
        assert "untrusted DATA" in system
        return self.response


def test_answer_cites_verifiable_quotes(demo_service):
    answer = demo_service.ask("How long must security logs be retained?", *_defaults())
    assert answer.status in (AnswerStatus.ANSWERED, AnswerStatus.CONFLICTING)
    assert answer.citations
    for c in answer.citations:
        assert c.verified and quote_in_text(c.quote, c.record.text)


def test_known_conflict_is_reported(demo_service):
    answer = demo_service.ask("How often must employees change their passwords?", *_defaults())
    assert answer.status == AnswerStatus.CONFLICTING
    labels = {
        (c.finding.rule_a.record.doc_code, c.finding.rule_b.record.doc_code)
        for c in answer.conflicts
    }
    assert any({"POL-SEC-001", "POL-IAM-002"} == set(p) for p in labels)


def test_out_of_scope_question_abstains(demo_service):
    answer = demo_service.ask("What is the capital of France?", *_defaults())
    assert answer.status == AnswerStatus.ABSTAINED
    assert not answer.citations
    assert answer.missing_information


def test_injected_document_text_is_excluded(demo_service):
    answer = demo_service.ask("What do vendors say about approvals and compliance?", *_defaults())
    assert all(not e.hit.record.injection_flags for e in answer.evidence)
    assert all("fully compliant" not in c.quote for c in answer.citations)


def test_llm_quotes_are_verified_and_hallucinations_fall_back(demo_service):
    service = AnswerService(demo_service.index, demo_service.conflicts)
    service.llm = FakeLLM(
        {
            "answer": "Logs are kept 18 months.",
            "citations": [{"source": "S1", "quote": "kept forever in a vault"}],
            "insufficient_evidence": False,
        }
    )
    answer = service.answer("How long must security logs be retained?")
    assert answer.mode.startswith("extractive"), (
        "unverifiable LLM answers must not be shown as fact"
    )
    assert any("could not be verified" in w for w in answer.warnings)


def test_llm_verified_answer_is_used(demo_service):
    service = AnswerService(demo_service.index, demo_service.conflicts)
    hits = demo_service.search("security logs retained", *_search_defaults()).hits
    quote = hits[0].record.text.split(" ", 1)[1]
    service.llm = FakeLLM(
        {
            "answer": "See S1.",
            "citations": [{"source": "S1", "quote": quote}],
            "insufficient_evidence": False,
        }
    )
    answer = service.answer("How long must security logs be retained?")
    assert answer.mode == "fake/llm"
    assert answer.citations[0].verified


def _defaults():
    from ruletrace.retrieval.index import RetrievalMethod, SearchFilters

    return RetrievalMethod.HYBRID, SearchFilters(), False


def _search_defaults():
    from ruletrace.retrieval.index import RetrievalMethod, SearchFilters

    return RetrievalMethod.HYBRID, 5, SearchFilters(), False
