"""Integration tests through the HTTP API with the demo corpus."""

from tests.conftest import DEMO_DIR


def test_health_and_system_info(api_client):
    assert api_client.get("/api/health").json()["status"] == "ok"
    info = api_client.get("/api/system").json()
    assert info["llm_provider"] == "extractive"
    assert info["sends_data_externally"] is False


def test_documents_are_loaded_with_versions(api_client):
    docs = api_client.get("/api/documents").json()
    assert len(docs) == 12
    sec = [d for d in docs if d["doc_code"] == "POL-SEC-001"]
    assert {d["version"]: d["is_latest"] for d in sec} == {"2.0": False, "3.0": True}
    detail = api_client.get(f"/api/documents/{sec[0]['id']}").json()
    assert detail["chunks"] and detail["chunks"][0]["page_start"] >= 1
    pdf = api_client.get(f"/api/documents/{sec[0]['id']}/file")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


def test_upload_validation(api_client):
    files = [
        (
            "files",
            (
                "note.txt",
                b"Title: Note\n1. RULES\n1.1 Staff must water the plants every 3 days.\n",
                "text/plain",
            ),
        ),
        ("files", ("evil.exe", b"MZ....", "application/octet-stream")),
        (
            "files",
            ("copy.pdf", (DEMO_DIR / "POL-IAM-002_v1.2.pdf").read_bytes(), "application/pdf"),
        ),
    ]
    results = api_client.post("/api/documents", files=files).json()
    assert [r["status"] for r in results] == ["ingested", "rejected", "rejected"]
    assert "Unsupported" in results[1]["error"]
    assert "identical" in results[2]["error"]
    too_big = api_client.post(
        "/api/documents", files=[("files", ("big.txt", b"a" * (2 * 1024 * 1024), "text/plain"))]
    )
    assert too_big.status_code == 422


def test_search_methods(api_client):
    for method in ("bm25", "dense", "hybrid"):
        body = api_client.post(
            "/api/search", json={"query": "incident reporting deadline", "method": method}
        ).json()
        assert body["hits"], method
    bad = api_client.post("/api/search", json={"query": "x"})
    assert bad.status_code == 422 and bad.json()["error"] == "validation_failed"


def test_ask_conflicts_and_scenario(api_client):
    ans = api_client.post(
        "/api/ask", json={"question": "How many days can I work from abroad?"}
    ).json()
    assert ans["status"] == "conflicting_evidence"
    assert ans["citations"] and all(c["verified"] for c in ans["citations"])
    assert "not legal advice" in ans["disclaimer"]
    conflicts = api_client.get("/api/conflicts").json()
    assert {c["severity"] for c in conflicts} == {"contradiction", "needs_review"}
    scen = api_client.post(
        "/api/scenarios/analyze",
        json={
            "scenario": "An employee wants to access confidential company files from a personal laptop while working abroad."
        },
    ).json()
    assert scen["outcome"] == "conflicting_policies_human_review"


def test_version_compare_and_graph(api_client):
    families = api_client.get("/api/versions").json()
    sec = next(f for f in families if f["doc_code"] == "POL-SEC-001")
    old, new = sec["versions"][0]["document_id"], sec["versions"][1]["document_id"]
    cmp = api_client.get(f"/api/versions/compare?from={old}&to={new}").json()
    assert cmp["summary"]["modified"] >= 3 and cmp["summary"]["added"] >= 1
    graph = api_client.get("/api/graph").json()
    kinds = {e["kind"] for e in graph["edges"]}
    assert {"references", "supersedes", "conflict"} <= kinds


def test_not_found_and_delete(api_client):
    assert api_client.get("/api/documents/nope").status_code == 404
    doc = api_client.get("/api/documents").json()[0]
    assert api_client.delete(f"/api/documents/{doc['id']}").status_code == 204
    assert len(api_client.get("/api/documents").json()) == 11
