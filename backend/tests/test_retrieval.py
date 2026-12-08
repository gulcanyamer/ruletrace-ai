import numpy as np

from ruletrace.retrieval.bm25 import BM25Index
from ruletrace.retrieval.embeddings import HashingEmbedder
from ruletrace.retrieval.index import RetrievalMethod, SearchFilters, SearchIndex
from ruletrace.retrieval.query import analyze_query
from tests.conftest import make_record


def test_bm25_prefers_rare_matching_terms():
    index = BM25Index(
        [["password", "change"], ["leave", "day"], ["password", "length", "character"]]
    )
    scores = index.scores(["character"])
    assert scores[2] > 0 and scores[0] == 0 and scores[1] == 0
    assert index.idf["character"] > index.idf["password"]


def _index(records):
    emb = HashingEmbedder()
    return SearchIndex(records, emb.encode([r.index_text for r in records]), emb)


def test_hybrid_search_and_filters():
    records = [
        make_record("Passwords must be at least 14 characters long.", "POL-A-001", "1.1"),
        make_record("Annual leave is 25 days.", "POL-B-002", "1.1"),
        make_record(
            "Passwords must be 12 characters.",
            "POL-A-001",
            "9.9",
            is_latest=False,
            chunk_id="old",
            version="0.9",
        ),
    ]
    idx = _index(records)
    for method in RetrievalMethod:
        hits = idx.search("password characters", method, k=3).hits
        assert hits[0].record.doc_code == "POL-A-001"
        assert all(h.record.is_latest for h in hits)
    all_versions = idx.search(
        "password characters", RetrievalMethod.BM25, k=3, filters=SearchFilters(latest_only=False)
    ).hits
    assert {h.record.chunk_id for h in all_versions} >= {"POL-A-001-1.1", "old"}
    only_b = idx.search(
        "password", RetrievalMethod.HYBRID, k=3, filters=SearchFilters(doc_codes=["POL-B-002"])
    )
    assert all(h.record.doc_code == "POL-B-002" for h in only_b.hits)


def test_rrf_fusion_scores_are_rank_based():
    idx = _index([make_record("alpha beta", "D-AA-001"), make_record("gamma delta", "D-BB-002")])
    hit = idx.search("alpha", RetrievalMethod.HYBRID, k=1).hits[0]
    assert hit.score <= 2 / (idx.rrf_k + 1) + 1e-9


def test_hashing_embedder_is_normalised():
    vecs = HashingEmbedder().encode(["password rotation", ""])
    assert np.isclose(np.linalg.norm(vecs[0]), 1.0)


def test_turkish_query_expansion():
    aq = analyze_query("Yurt dışında kaç gün çalışabilirim?")
    assert aq.language == "tr"
    assert "abroad" in aq.retrieval_text and "days" in aq.retrieval_text
    assert analyze_query("What changed in version 3.0?").mentions_versions


def test_turkish_query_keeps_acronyms_and_doc_codes():
    from ruletrace.retrieval.query import analyze_query

    analyzed = analyze_query("Uzaktan çalışırken VPN zorunlu mu? POL-RW-003 ne diyor?")
    assert "VPN" in analyzed.expansions
    assert "POL-RW-003" in analyzed.expansions
    assert "must mandatory" in analyzed.expansions
