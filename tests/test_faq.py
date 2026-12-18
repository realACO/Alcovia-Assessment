"""Tests for FAQ search, deduplication, internal filtering, and relevance gating."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
SAMPLE_CALLS = json.loads(
    (Path(__file__).resolve().parent.parent / "data" / "sample_calls.json").read_text(
        encoding="utf-8"
    )
)


@pytest.fixture(autouse=True)
def _reset() -> None:
    client.post("/reset")


def _search(caller_id: str, role: str, query: str) -> dict:
    res = client.post(
        "/tools/search_faqs",
        json={"caller_id": caller_id, "role": role, "args": {"query": query}},
    )
    assert res.status_code == 200
    return res.json()


def test_sample_faq_call_matches_first_and_exact_fields() -> None:
    sample = next(item for item in SAMPLE_CALLS if item["tool"] == "search_faqs")
    req = sample["request"]
    got = _search(req["caller_id"], req["role"], req["args"]["query"])
    assert got["ok"] is True
    results = got["data"]["results"]
    assert 1 <= len(results) <= 3
    assert results[0] == sample["response"]["data"]["results"][0]


def test_duplicate_faqs_return_newest_only() -> None:
    res = _search("P001", "parent", "how do I reschedule a session")
    assert res["ok"] is True
    ids = [r["faq_id"] for r in res["data"]["results"]]
    assert ids[0] == "F017"
    assert "F002" not in ids

    res2 = _search("P001", "parent", "refund policy")
    assert res2["ok"] is True
    ids2 = [r["faq_id"] for r in res2["data"]["results"]]
    assert ids2[0] == "F018"
    assert "F003" not in ids2


def test_internal_faqs_only_visible_to_coaches() -> None:
    for cid, role in (("ST001", "teen"), ("P001", "parent")):
        r1 = _search(cid, role, "retention discount")
        assert r1["ok"] is False
        assert r1["error"]["code"] == "not_found"

        r2 = _search(cid, role, "escalation SLA")
        assert r2["ok"] is False
        assert r2["error"]["code"] == "not_found"

    c1 = _search("C01", "coach", "retention discount")
    assert c1["ok"] is True
    assert c1["data"]["results"][0]["faq_id"] == "F020"

    c2 = _search("C01", "coach", "escalation SLA")
    assert c2["ok"] is True
    assert c2["data"]["results"][0]["faq_id"] == "F021"


def test_off_topic_queries_return_not_found() -> None:
    off_topic = [
        "what is the weather in Mumbai",
        "how to write Python decorators",
        "capital of France",
        "what is the exact tuition fee in rupees",
        "lunch menu for Saturday",
        "what is the",
    ]
    for q in off_topic:
        res = _search("P001", "parent", q)
        assert res["ok"] is False, f"Expected not_found for {q!r}, got {res}"
        assert res["error"]["code"] == "not_found"
