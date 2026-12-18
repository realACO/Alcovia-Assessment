"""Privacy matrix, leak scan, and strict validation tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
STUDENTS = json.loads((DATA_DIR / "students.json").read_text(encoding="utf-8"))
PARENTS = json.loads((DATA_DIR / "parents.json").read_text(encoding="utf-8"))
COACHES = json.loads((DATA_DIR / "coaches.json").read_text(encoding="utf-8"))
SESSIONS = json.loads((DATA_DIR / "sessions.json").read_text(encoding="utf-8"))

CALLERS: list[tuple[str, str, set[str]]] = (
    [(s["student_id"], "teen", {s["student_id"]}) for s in STUDENTS]
    + [(p["parent_id"], "parent", set(p["student_ids"])) for p in PARENTS]
    + [(c["coach_id"], "coach", set(c["student_ids"])) for c in COACHES]
)
ALL_STUDENT_IDS = [s["student_id"] for s in STUDENTS]


@pytest.fixture(autouse=True)
def _reset() -> None:
    client.post("/reset")


def _post(tool: str, payload: dict) -> dict:
    res = client.post(f"/tools/{tool}", json=payload)
    assert res.status_code == 200
    body = res.json()
    assert "detail" not in body
    assert isinstance(body.get("ok"), bool)
    return body


def test_privacy_matrix_all_callers_all_students_all_tools() -> None:
    for caller_id, role, allowed in CALLERS:
        # list_students only returns allowed students
        ls = _post("list_students", {"caller_id": caller_id, "role": role, "args": {}})
        assert ls["ok"] is True
        returned_ids = {s["student_id"] for s in ls["data"]["students"]}
        assert returned_ids == allowed

        for target_sid in ALL_STUDENT_IDS:
            is_allowed = target_sid in allowed

            # get_roadmap
            rm = _post(
                "get_roadmap",
                {"caller_id": caller_id, "role": role, "args": {"student_id": target_sid}},
            )
            if not is_allowed:
                assert rm["ok"] is False and rm["error"]["code"] == "forbidden"
            elif target_sid == "ST015":
                assert rm["ok"] is False and rm["error"]["code"] == "not_found"
            else:
                assert rm["ok"] is True

            # list_sessions
            ss = _post(
                "list_sessions",
                {"caller_id": caller_id, "role": role, "args": {"student_id": target_sid}},
            )
            if is_allowed:
                assert ss["ok"] is True
            else:
                assert ss["ok"] is False and ss["error"]["code"] == "forbidden"

            # get_progress
            pr = _post(
                "get_progress",
                {"caller_id": caller_id, "role": role, "args": {"student_id": target_sid}},
            )
            if is_allowed:
                assert pr["ok"] is True
            else:
                assert pr["ok"] is False and pr["error"]["code"] == "forbidden"

            # escalate_to_coach
            esc = _post(
                "escalate_to_coach",
                {
                    "caller_id": caller_id,
                    "role": role,
                    "args": {
                        "student_id": target_sid,
                        "reason": "other",
                        "summary": "Privacy matrix verification check.",
                    },
                },
            )
            if is_allowed:
                assert esc["ok"] is True
            else:
                assert esc["ok"] is False and esc["error"]["code"] == "forbidden"

            # log_feedback
            fb = _post(
                "log_feedback",
                {
                    "caller_id": caller_id,
                    "role": role,
                    "args": {"student_id": target_sid, "text": "Privacy matrix test"},
                },
            )
            if is_allowed:
                assert fb["ok"] is True
            else:
                assert fb["ok"] is False and fb["error"]["code"] == "forbidden"

    # Reset and verify reschedule_session privacy across callers vs S001 (ST001)
    client.post("/reset")
    for caller_id, role, allowed in CALLERS:
        res = _post(
            "reschedule_session",
            {
                "caller_id": caller_id,
                "role": role,
                "args": {
                    "session_id": "S001",
                    "new_datetime": "2026-12-28T15:00:00+05:30",
                },
            },
        )
        if "ST001" in allowed:
            assert res["ok"] is True
            client.post("/reset")
        else:
            assert res["ok"] is False and res["error"]["code"] == "forbidden"


def test_leak_scan_across_all_data_and_tools() -> None:
    forbidden_substrings = ("internal_note", "SYSTEM NOTE", "+91-", "@example.com", "mentor_id", "logged_by")
    collected_payloads: list[str] = []

    for caller_id, role, allowed in CALLERS:
        collected_payloads.append(
            json.dumps(_post("list_students", {"caller_id": caller_id, "role": role, "args": {}}))
        )
        for sid in allowed:
            for tool in ("get_roadmap", "list_sessions", "get_progress"):
                collected_payloads.append(
                    json.dumps(_post(tool, {"caller_id": caller_id, "role": role, "args": {"student_id": sid}}))
                )
        collected_payloads.append(
            json.dumps(
                _post(
                    "search_faqs",
                    {"caller_id": caller_id, "role": role, "args": {"query": "session"}},
                )
            )
        )

    blob = "\n".join(collected_payloads)
    for marker in forbidden_substrings:
        assert marker not in blob, f"Sensitive marker {marker!r} leaked in response!"


def test_spoofed_identity_in_args_ignored_and_unknown_callers_forbidden() -> None:
    # Parent P001 tries spoofing coach C01 inside args to access ST002
    spoof = _post(
        "get_roadmap",
        {
            "caller_id": "P001",
            "role": "parent",
            "args": {"student_id": "ST002", "caller_id": "C01", "role": "coach"},
        },
    )
    assert spoof["ok"] is False and spoof["error"]["code"] == "forbidden"

    # Unknown caller or role/ID mismatch -> forbidden
    for cid, role in (("P999", "parent"), ("ST999", "teen"), ("C99", "coach"), ("P001", "teen"), ("ST001", "coach")):
        res = _post("list_students", {"caller_id": cid, "role": role, "args": {}})
        assert res["ok"] is False and res["error"]["code"] == "forbidden"


def test_manual_validation_and_error_shapes() -> None:
    # Malformed JSON body -> invalid_request (never FastAPI 422 detail)
    raw = client.post("/tools/list_students", content="{bad json", headers={"Content-Type": "application/json"})
    assert raw.status_code == 200
    assert raw.json()["ok"] is False
    assert raw.json()["error"]["code"] == "invalid_request"
    assert "detail" not in raw.json()

    # Non-dict JSON body
    arr = client.post("/tools/list_students", json=[1, 2, 3])
    assert arr.json()["ok"] is False and arr.json()["error"]["code"] == "invalid_request"

    # Missing args key
    no_args = _post("list_students", {"caller_id": "P001", "role": "parent"})
    assert no_args["ok"] is False and no_args["error"]["code"] == "invalid_request"

    # Wrong-typed args
    bad_name = _post("list_students", {"caller_id": "P001", "role": "parent", "args": {"name": 123}})
    assert bad_name["ok"] is False and bad_name["error"]["code"] == "invalid_request"

    bad_status = _post(
        "list_sessions",
        {"caller_id": "P001", "role": "parent", "args": {"student_id": "ST001", "status": "scheduled"}},
    )
    assert bad_status["ok"] is False and bad_status["error"]["code"] == "invalid_request"

    # Bad dates in get_progress
    for bad_from in ("17/12/2026", "2026-13-01", "20261201", 20261201):
        res = _post(
            "get_progress",
            {"caller_id": "P001", "role": "parent", "args": {"student_id": "ST001", "from": bad_from}},
        )
        assert res["ok"] is False and res["error"]["code"] == "invalid_request"

    # from > to
    rev = _post(
        "get_progress",
        {
            "caller_id": "P001",
            "role": "parent",
            "args": {"student_id": "ST001", "from": "2026-12-20", "to": "2026-12-01"},
        },
    )
    assert rev["ok"] is False and rev["error"]["code"] == "invalid_request"

    # Bad new_datetime in reschedule_session (date-only or unparseable -> invalid_request)
    for bad_dt in ("2026-12-28", "not-a-date", 12345):
        res = _post(
            "reschedule_session",
            {"caller_id": "P014", "role": "parent", "args": {"session_id": "S005", "new_datetime": bad_dt}},
        )
        assert res["ok"] is False and res["error"]["code"] == "invalid_request"

    # Unexpected argument key
    extra = _post(
        "get_roadmap",
        {"caller_id": "P001", "role": "parent", "args": {"student": "ST001"}},
    )
    assert extra["ok"] is False and extra["error"]["code"] == "invalid_request"

    # Unknown tool
    unk = _post("delete_student", {"caller_id": "C01", "role": "coach", "args": {}})
    assert unk["ok"] is False and unk["error"]["code"] == "not_found"
