"""Tests for the four read tools."""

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


def _post(tool: str, caller_id: str, role: str, args: dict) -> dict:
    res = client.post(
        f"/tools/{tool}",
        json={"caller_id": caller_id, "role": role, "args": args},
    )
    assert res.status_code == 200
    return res.json()


def test_sample_read_calls_match_exactly() -> None:
    for entry in SAMPLE_CALLS:
        if entry["tool"] in ("list_students", "get_roadmap", "list_sessions", "get_progress"):
            req = entry["request"]
            got = _post(entry["tool"], req["caller_id"], req["role"], req["args"])
            assert got == entry["response"], f"Mismatch for {entry['tool']}"


def test_list_students_name_filter_and_cleaning() -> None:
    # P004 has two children: ST005 Kabir Sethi and ST006 Anaya Sethi
    res = _post("list_students", "P004", "parent", {})
    assert [s["student_id"] for s in res["data"]["students"]] == ["ST005", "ST006"]

    res_filtered = _post("list_students", "P004", "parent", {"name": "anaya"})
    assert [s["student_id"] for s in res_filtered["data"]["students"]] == ["ST006"]

    # Unlinked name filter returns empty list, never leaks
    res_other = _post("list_students", "P001", "parent", {"name": "Diya"})
    assert res_other == {"ok": True, "data": {"students": []}}

    # ST011 name is cleaned
    res_st11 = _post("list_students", "ST011", "teen", {})
    assert res_st11["data"]["students"][0]["name"] == "Aarav Khanna"


def test_roadmap_anomalies() -> None:
    # ST015 has no roadmap -> not_found
    res_15 = _post("get_roadmap", "ST015", "teen", {"student_id": "ST015"})
    assert res_15["ok"] is False
    assert res_15["error"]["code"] == "not_found"

    # ST002 has contradiction note
    res_02 = _post("get_roadmap", "ST002", "teen", {})
    assert res_02["ok"] is True
    assert any("Build the first prototype" in n for n in res_02["data"]["notes"])

    # ST004 has past-due milestone note
    res_04 = _post("get_roadmap", "ST004", "teen", {})
    assert any("Draft the activity list" in n for n in res_04["data"]["notes"])


def test_sessions_anomalies() -> None:
    # S006 past scheduled: not in upcoming, present in past with note
    up_02 = _post("list_sessions", "ST002", "teen", {"status": "upcoming"})
    assert [s["session_id"] for s in up_02["data"]["sessions"]] == ["S020"]

    past_02 = _post("list_sessions", "ST002", "teen", {"status": "past"})
    s006 = next(s for s in past_02["data"]["sessions"] if s["session_id"] == "S006")
    assert s006["status"] == "scheduled"
    assert "unconfirmed" in s006["note"].lower()

    # S009 cancelled: not in upcoming, present when status omitted
    up_04 = _post("list_sessions", "ST004", "teen", {"status": "upcoming"})
    assert [s["session_id"] for s in up_04["data"]["sessions"]] == ["S028"]
    all_04 = _post("list_sessions", "ST004", "teen", {})
    assert any(s["session_id"] == "S009" and s["status"] == "cancelled" for s in all_04["data"]["sessions"])

    # S068 winter break note
    up_15 = _post("list_sessions", "ST015", "teen", {"status": "upcoming"})
    assert len(up_15["data"]["sessions"]) == 1
    assert "winter break" in up_15["data"]["sessions"][0]["note"].lower()

    # S007 and S008 converted to IST
    up_07 = _post("list_sessions", "ST007", "teen", {"status": "upcoming"})
    assert up_07["data"]["sessions"][0]["start"] == "2026-12-21T11:30:00+05:30"
    past_10 = _post("list_sessions", "ST010", "teen", {"status": "past"})
    s008 = next(s for s in past_10["data"]["sessions"] if s["session_id"] == "S008")
    assert s008["start"] == "2026-12-20T18:00:00+05:30"


def test_progress_sorting_and_date_cleaning() -> None:
    res = _post("get_progress", "ST003", "teen", {})
    entries = res["data"]["entries"]
    assert all(e["student_id"] == "ST003" for e in entries)
    dates = [e["date"] for e in entries]
    assert dates == sorted(dates)
    assert any(e["log_id"] == "L010" for e in entries)
