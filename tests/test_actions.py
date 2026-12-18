"""Tests for reschedule_session, escalate_to_coach, and log_feedback."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.store import ACTIONS_LOG_PATH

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


def _read_action_log() -> list[dict]:
    if not ACTIONS_LOG_PATH.exists():
        return []
    lines = [ln.strip() for ln in ACTIONS_LOG_PATH.read_text(encoding="utf-8").splitlines() if ln.strip()]
    return [json.loads(ln) for ln in lines]


def test_sample_action_calls_match_exactly() -> None:
    for entry in SAMPLE_CALLS:
        if entry["tool"] in ("reschedule_session", "escalate_to_coach", "log_feedback"):
            req = entry["request"]
            got = _post(entry["tool"], req["caller_id"], req["role"], req["args"])
            assert got == entry["response"], f"Mismatch for {entry['tool']}"


def test_reschedule_success_updates_list_sessions_and_logs() -> None:
    # Reschedule S001 (ST001, currently 2026-12-22T18:00:00+05:30) using UTC offset Z
    res = _post(
        "reschedule_session",
        "P001",
        "parent",
        {"session_id": "S001", "new_datetime": "2026-12-28T10:30:00Z"},
    )
    assert res["ok"] is True
    assert res["data"]["session"]["start"] == "2026-12-28T16:00:00+05:30"

    listed = _post("list_sessions", "P001", "parent", {"student_id": "ST001", "status": "upcoming"})
    s001 = next(s for s in listed["data"]["sessions"] if s["session_id"] == "S001")
    assert s001["start"] == "2026-12-28T16:00:00+05:30"

    logs = _read_action_log()
    assert len(logs) == 1
    assert logs[0]["action"] == "reschedule_session"
    assert logs[0]["session_id"] == "S001"


def test_reschedule_all_refusals_write_and_log_nothing() -> None:
    # 1. Missing UTC offset -> needs_clarification
    r_tz = _post(
        "reschedule_session",
        "P014",
        "parent",
        {"session_id": "S005", "new_datetime": "2026-12-28T17:30:00"},
    )
    assert r_tz["ok"] is False and r_tz["error"]["code"] == "needs_clarification"

    # 2. Past scheduled session (S006) -> invalid_request
    r_past_sess = _post(
        "reschedule_session",
        "P002",
        "parent",
        {"session_id": "S006", "new_datetime": "2026-12-28T15:00:00+05:30"},
    )
    assert r_past_sess["ok"] is False and r_past_sess["error"]["code"] == "invalid_request"

    # 3. Cancelled session (S009) -> invalid_request
    r_cancel = _post(
        "reschedule_session",
        "P005",
        "parent",
        {"session_id": "S009", "new_datetime": "2026-12-28T15:00:00+05:30"},
    )
    assert r_cancel["ok"] is False and r_cancel["error"]["code"] == "invalid_request"

    # 4. Completed session (S010) -> invalid_request
    r_comp = _post(
        "reschedule_session",
        "P003",
        "parent",
        {"session_id": "S010", "new_datetime": "2026-12-28T15:00:00+05:30"},
    )
    assert r_comp["ok"] is False and r_comp["error"]["code"] == "invalid_request"

    # 5. Less than 12 hours away (S007 at 2026-12-21T11:30:00+05:30, now 10:00) -> invalid_request
    r_12h = _post(
        "reschedule_session",
        "P008",
        "parent",
        {"session_id": "S007", "new_datetime": "2026-12-28T15:00:00+05:30"},
    )
    assert r_12h["ok"] is False and r_12h["error"]["code"] == "invalid_request"

    # 6. New time in the past -> invalid_request
    r_past_new = _post(
        "reschedule_session",
        "P014",
        "parent",
        {"session_id": "S005", "new_datetime": "2026-12-20T15:00:00+05:30"},
    )
    assert r_past_new["ok"] is False and r_past_new["error"]["code"] == "invalid_request"

    # 7. New time in winter break (30 Dec to 3 Jan) -> invalid_request
    for dt in ("2026-12-30T15:00:00+05:30", "2027-01-03T18:00:00+05:30"):
        r_wb = _post(
            "reschedule_session",
            "P014",
            "parent",
            {"session_id": "S005", "new_datetime": dt},
        )
        assert r_wb["ok"] is False and r_wb["error"]["code"] == "invalid_request"

    # 8. Overlap with same student's other session (ST006 has S003 on 2026-12-23T17:00 and S004 on 2026-12-24T17:00)
    r_student_overlap = _post(
        "reschedule_session",
        "P004",
        "parent",
        {"session_id": "S004", "new_datetime": "2026-12-23T17:15:00+05:30"},
    )
    assert r_student_overlap["ok"] is False and r_student_overlap["error"]["code"] == "invalid_request"

    # 9. Overlap with same mentor's other session (M01 Karan Oberoi has S002 for ST005 at 2026-12-26T16:00+05:30)
    # Try moving S001 (M01 Karan Oberoi, ST001) to 2026-12-26T16:30:00+05:30
    r_mentor_overlap = _post(
        "reschedule_session",
        "P001",
        "parent",
        {"session_id": "S001", "new_datetime": "2026-12-26T16:30:00+05:30"},
    )
    assert r_mentor_overlap["ok"] is False and r_mentor_overlap["error"]["code"] == "invalid_request"
    assert "ST005" not in r_mentor_overlap["error"]["message"]

    # None of the failed calls logged anything
    assert _read_action_log() == []


def test_reschedule_monthly_limit_of_three() -> None:
    # ST014 has S005 and S067; reschedule S005 three times, 4th must fail.
    for day in ("2026-12-24T15:00:00+05:30", "2026-12-25T15:00:00+05:30", "2026-12-28T15:00:00+05:30"):
        ok = _post(
            "reschedule_session",
            "P014",
            "parent",
            {"session_id": "S005", "new_datetime": day},
        )
        assert ok["ok"] is True

    fourth = _post(
        "reschedule_session",
        "P014",
        "parent",
        {"session_id": "S067", "new_datetime": "2026-12-29T15:00:00+05:30"},
    )
    assert fourth["ok"] is False
    assert fourth["error"]["code"] == "invalid_request"
    assert len(_read_action_log()) == 3


def test_escalate_and_feedback_sequential_ids_and_validation() -> None:
    e1 = _post(
        "escalate_to_coach",
        "P001",
        "parent",
        {"reason": "progress_concern", "summary": "Needs extra help on weekly tasks."},
    )
    e2 = _post(
        "escalate_to_coach",
        "ST001",
        "teen",
        {"reason": "other", "summary": "Requesting a topic switch for next month."},
    )
    assert e1["data"]["task"]["task_id"] == "T-0001"
    assert e1["data"]["task"]["coach_id"] == "C01"
    assert e2["data"]["task"]["task_id"] == "T-0002"

    # Too short summary
    bad_e = _post(
        "escalate_to_coach",
        "P001",
        "parent",
        {"reason": "other", "summary": "too short"},
    )
    assert bad_e["ok"] is False and bad_e["error"]["code"] == "invalid_request"

    f1 = _post("log_feedback", "ST010", "teen", {"text": "Great mentor session!"})
    f2 = _post("log_feedback", "P010", "parent", {"text": "Helpful coach update."})
    assert f1["data"]["feedback"]["feedback_id"] == "FB-0001"
    assert f2["data"]["feedback"]["feedback_id"] == "FB-0002"

    bad_f = _post("log_feedback", "ST010", "teen", {"text": "   "})
    assert bad_f["ok"] is False and bad_f["error"]["code"] == "invalid_request"
    assert len(_read_action_log()) == 4
