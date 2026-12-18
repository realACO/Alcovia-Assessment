"""Tests for data loading, cleaning, and /reset."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.store import ACTIONS_LOG_PATH, store

client = TestClient(app)


def test_data_cleaning_and_reset() -> None:
    res = client.post("/reset")
    assert res.status_code == 200
    assert res.json() == {"ok": True, "data": {"reset": True}}

    # S057 deduplicated
    assert "S057" in store.sessions
    assert len(store.sessions) == 68  # S001..S068

    # S007 and S008 converted from UTC to IST
    assert store.sessions["S007"]["start"] == "2026-12-21T11:30:00+05:30"
    assert store.sessions["S008"]["start"] == "2026-12-20T18:00:00+05:30"

    # S006 past scheduled note, S068 winter break note
    assert "unconfirmed" in (store.compute_session_note(store.sessions["S006"]) or "").lower()
    assert "winter break" in (store.compute_session_note(store.sessions["S068"]) or "").lower()

    # S001 empty summary -> None
    assert store.sessions["S001"]["summary"] is None

    # ST011 name cleaned
    assert store.students["ST011"]["name"] == "Aarav Khanna"
    assert store.students["ST014"]["name"] == "Kiara D'Souza"

    # L010 upper-cased student_id and DD/MM/YYYY dates converted
    st003_logs = {entry["log_id"]: entry for entry in store.progress_logs["ST003"]}
    assert st003_logs["L010"]["student_id"] == "ST003"
    st002_logs = {entry["log_id"]: entry for entry in store.progress_logs["ST002"]}
    assert st002_logs["L006"]["date"] == "2026-12-17"

    # ST015 has no roadmap
    assert "ST015" not in store.roadmaps

    # ST002 roadmap notes mention contradiction; ST001 has no notes
    assert "notes" in store.roadmaps["ST002"]
    assert any("Build the first prototype" in n for n in store.roadmaps["ST002"]["notes"])
    assert "notes" not in store.roadmaps["ST001"]

    # FAQs deduplicated (F002 and F003 dropped)
    faq_ids = {f["faq_id"] for f in store.faqs}
    assert "F002" not in faq_ids
    assert "F003" not in faq_ids
    assert "F017" in faq_ids
    assert "F018" in faq_ids

    # /reset empties actions_log.jsonl
    ACTIONS_LOG_PATH.write_text('{"action":"dummy"}\n', encoding="utf-8")
    res2 = client.post("/reset")
    assert res2.status_code == 200
    assert ACTIONS_LOG_PATH.read_text(encoding="utf-8") == ""
