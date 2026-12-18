"""Tool handlers for the Alcovia assistant tool layer."""

from __future__ import annotations

import copy
import json
from datetime import date, datetime, timedelta
from typing import Any

from app.auth import (
    ToolError,
    authorize_session,
    get_accessible_student_ids,
    resolve_and_authorize_student,
)
from app.faq import search_faqs
from app.store import ACTIONS_LOG_PATH, IST, is_in_winter_break, store


def _reject_unexpected_args(args: dict[str, Any], allowed: set[str]) -> None:
    extra = sorted(set(args.keys()) - allowed)
    if extra:
        allowed_str = ", ".join(sorted(allowed)) if allowed else "none"
        raise ToolError(
            "invalid_request",
            f"Unexpected argument(s): {', '.join(extra)}. Allowed arguments: {allowed_str}.",
        )


def _parse_iso_date(value: Any, field_name: str) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ToolError(
            "invalid_request",
            f"'{field_name}' must be a non-empty date string in YYYY-MM-DD format.",
        )
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except ValueError as exc:
        raise ToolError(
            "invalid_request",
            f"Invalid '{field_name}' date {value!r}. Expected YYYY-MM-DD format (e.g. '2026-12-01').",
        ) from exc


def serialize_session(session: dict[str, Any]) -> dict[str, Any]:
    """Return a privacy-safe session dictionary matching sample_calls.json."""
    out: dict[str, Any] = {
        "session_id": session["session_id"],
        "student_id": session["student_id"],
        "type": session["type"],
        "mentor_name": session["mentor_name"],
        "start": session["start"],
        "duration_min": session["duration_min"],
        "status": session["status"],
        "summary": session["summary"],
    }
    note = store.compute_session_note(session)
    if note:
        out["note"] = note
    return out


def handle_list_students(caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    """List students the caller is authorized to access, optionally filtered by name."""
    _reject_unexpected_args(args, {"name"})
    raw_name = args.get("name")
    name_filter: str | None = None
    if raw_name is not None:
        if not isinstance(raw_name, str) or not raw_name.strip():
            raise ToolError(
                "invalid_request",
                "'name' must be a non-empty string when provided.",
            )
        name_filter = raw_name.strip().lower()

    accessible_ids = sorted(set(get_accessible_student_ids(caller_id, role)))
    results: list[dict[str, Any]] = []
    for sid in accessible_ids:
        student = store.students.get(sid)
        if student is None:
            continue
        if name_filter is not None and name_filter not in student["name"].lower():
            continue
        results.append(
            {
                "student_id": student["student_id"],
                "name": student["name"],
                "grade": student["grade"],
                "coach_id": student["coach_id"],
                "status": student["status"],
            }
        )
    return {"students": results}


def handle_get_roadmap(caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    """Return goals, milestones, and any data-consistency notes for a student's roadmap."""
    _reject_unexpected_args(args, {"student_id"})
    student_id = resolve_and_authorize_student(caller_id, role, args.get("student_id"))
    roadmap = store.roadmaps.get(student_id)
    if roadmap is None:
        raise ToolError(
            "not_found",
            f"No roadmap exists yet for student '{student_id}'.",
        )
    return copy.deepcopy(roadmap)


def handle_list_sessions(caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    """List a student's sessions sorted by start time, optionally filtered by upcoming/past."""
    _reject_unexpected_args(args, {"student_id", "status"})
    raw_status = args.get("status")
    status_filter: str | None = None
    if raw_status is not None:
        if not isinstance(raw_status, str) or raw_status.strip().lower() not in ("upcoming", "past"):
            raise ToolError(
                "invalid_request",
                "Invalid 'status'. Expected 'upcoming', 'past', or omit it for all sessions.",
            )
        status_filter = raw_status.strip().lower()

    student_id = resolve_and_authorize_student(caller_id, role, args.get("student_id"))

    matching = []
    for session in store.sessions.values():
        if session["student_id"] != student_id:
            continue
        if status_filter == "upcoming":
            if not (session["status"] == "scheduled" and session["start_dt"] > store.now):
                continue
        elif status_filter == "past":
            if not (session["start_dt"] < store.now):
                continue
        matching.append(session)

    matching.sort(key=lambda s: (s["start_dt"], s["session_id"]))
    return {"sessions": [serialize_session(s) for s in matching]}


def handle_get_progress(caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    """Return dated progress entries for a student within an optional inclusive date range."""
    _reject_unexpected_args(args, {"student_id", "from", "to"})
    from_date = _parse_iso_date(args.get("from"), "from")
    to_date = _parse_iso_date(args.get("to"), "to")
    if from_date is not None and to_date is not None and from_date > to_date:
        raise ToolError(
            "invalid_request",
            "'from' date must not be after 'to' date.",
        )

    student_id = resolve_and_authorize_student(caller_id, role, args.get("student_id"))

    entries: list[dict[str, Any]] = []
    for log in store.progress_logs.get(student_id, []):
        entry_date = date.fromisoformat(log["date"])
        if from_date is not None and entry_date < from_date:
            continue
        if to_date is not None and entry_date > to_date:
            continue
        entries.append(
            {
                "log_id": log["log_id"],
                "student_id": log["student_id"],
                "date": log["date"],
                "text": log["text"],
            }
        )
    return {"entries": entries}


def handle_search_faqs(caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    """Search program FAQs visible to the caller's role."""
    _reject_unexpected_args(args, {"query"})
    raw_query = args.get("query")
    if not isinstance(raw_query, str) or not raw_query.strip():
        raise ToolError(
            "invalid_request",
            "'query' must be a non-empty search string.",
        )
    results = search_faqs(role, raw_query)
    return {"results": results}


def _parse_new_datetime_ist(raw_value: Any) -> datetime:
    if not isinstance(raw_value, str) or not raw_value.strip():
        raise ToolError(
            "invalid_request",
            "'new_datetime' must be a non-empty ISO-8601 datetime string with a UTC offset (e.g. '2026-12-28T17:30:00+05:30').",
        )
    text = raw_value.strip()
    if "T" not in text and "t" not in text and " " not in text:
        raise ToolError(
            "invalid_request",
            "'new_datetime' must include both date and time in ISO-8601 format (e.g. '2026-12-28T17:30:00+05:30').",
        )
    normalized = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ToolError(
            "invalid_request",
            f"Invalid 'new_datetime' {raw_value!r}. Expected ISO-8601 datetime with UTC offset (e.g. '2026-12-28T17:30:00+05:30').",
        ) from exc
    if dt.tzinfo is None:
        raise ToolError(
            "needs_clarification",
            "'new_datetime' is missing a UTC offset (e.g. '+05:30' or 'Z'). Please clarify the timezone with the user.",
        )
    return dt.astimezone(IST)


def _count_monthly_reschedules(student_id: str) -> int:
    """Count reschedules for student_id in the current month from actions_log.jsonl."""
    if not ACTIONS_LOG_PATH.exists():
        return 0
    target_ym = (store.now.year, store.now.month)
    count = 0
    with ACTIONS_LOG_PATH.open("r", encoding="utf-8") as fh:
        for line in fh:
            stripped = line.strip()
            if not stripped:
                continue
            entry = json.loads(stripped)
            if entry.get("action") != "reschedule_session":
                continue
            if entry.get("student_id") != student_id:
                continue
            ts = entry.get("timestamp")
            if isinstance(ts, str):
                ts_norm = ts[:-1] + "+00:00" if ts.endswith(("Z", "z")) else ts
                ts_dt = datetime.fromisoformat(ts_norm).astimezone(IST)
                if (ts_dt.year, ts_dt.month) == target_ym:
                    count += 1
    return count


def handle_reschedule_session(caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    """Reschedule an eligible upcoming session if all program rules are satisfied."""
    _reject_unexpected_args(args, {"session_id", "new_datetime"})
    raw_session_id = args.get("session_id")
    if not isinstance(raw_session_id, str) or not raw_session_id.strip():
        raise ToolError(
            "invalid_request",
            "'session_id' must be a non-empty string (e.g. 'S005').",
        )
    new_dt_ist = _parse_new_datetime_ist(args.get("new_datetime"))

    session = authorize_session(caller_id, role, raw_session_id)

    with store.lock:
        if session["status"] != "scheduled":
            raise ToolError(
                "invalid_request",
                f"Session '{session['session_id']}' cannot be rescheduled because its status is '{session['status']}'.",
            )
        if session["start_dt"] <= store.now:
            raise ToolError(
                "invalid_request",
                f"Session '{session['session_id']}' is in the past (outcome unconfirmed) and cannot be rescheduled.",
            )
        if session["start_dt"] - store.now < timedelta(hours=12):
            raise ToolError(
                "invalid_request",
                f"Session '{session['session_id']}' starts in less than 12 hours; sessions require at least 12 hours' notice to reschedule.",
            )
        if new_dt_ist <= store.now:
            raise ToolError(
                "invalid_request",
                "'new_datetime' must be in the future.",
            )
        if is_in_winter_break(new_dt_ist):
            raise ToolError(
                "invalid_request",
                "Cannot reschedule into the winter break (30 December to 3 January), when no sessions run.",
            )
        if _count_monthly_reschedules(session["student_id"]) >= 3:
            raise ToolError(
                "invalid_request",
                f"Student '{session['student_id']}' has already used the maximum of 3 reschedules this month.",
            )

        new_start = new_dt_ist
        new_end = new_start + timedelta(minutes=session["duration_min"])
        for other in store.sessions.values():
            if other["session_id"] == session["session_id"] or other["status"] == "cancelled":
                continue
            same_student = other["student_id"] == session["student_id"]
            same_mentor = other["mentor_id"] == session["mentor_id"]
            if not (same_student or same_mentor):
                continue
            other_start = other["start_dt"]
            other_end = other_start + timedelta(minutes=other["duration_min"])
            if new_start < other_end and other_start < new_end:
                if same_student:
                    raise ToolError(
                        "invalid_request",
                        f"Requested time conflicts with the student's existing session '{other['session_id']}' ({other['start']}).",
                    )
                raise ToolError(
                    "invalid_request",
                    "Requested time conflicts with the mentor's existing schedule. Please choose another time.",
                )

        old_start = session["start"]
        session["start_dt"] = new_dt_ist
        session["start"] = new_dt_ist.isoformat()

        store.append_action(
            {
                "action": "reschedule_session",
                "timestamp": store.now.isoformat(),
                "caller_id": caller_id,
                "role": role,
                "session_id": session["session_id"],
                "student_id": session["student_id"],
                "old_start": old_start,
                "new_start": session["start"],
            }
        )

    return {"session": serialize_session(session)}


def handle_escalate_to_coach(caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    """Create an escalation task for a student's assigned coach."""
    _reject_unexpected_args(args, {"student_id", "reason", "summary"})
    raw_reason = args.get("reason")
    if not isinstance(raw_reason, str) or not raw_reason.strip():
        raise ToolError(
            "invalid_request",
            "'reason' must be a non-empty string (e.g. 'mentor_change', 'schedule_conflict', 'progress_concern', 'payment_or_billing', 'wellbeing', 'other').",
        )
    raw_summary = args.get("summary")
    if not isinstance(raw_summary, str) or len(raw_summary.strip()) < 10 or len(raw_summary) > 1000:
        raise ToolError(
            "invalid_request",
            "'summary' must be a string between 10 and 1000 characters.",
        )

    student_id = resolve_and_authorize_student(caller_id, role, args.get("student_id"))
    reason = raw_reason.strip()
    summary = raw_summary.strip()

    with store.lock:
        store.task_counter += 1
        task_id = f"T-{store.task_counter:04d}"
        coach_id = store.students[student_id]["coach_id"]
        store.append_action(
            {
                "action": "escalate_to_coach",
                "timestamp": store.now.isoformat(),
                "caller_id": caller_id,
                "role": role,
                "task_id": task_id,
                "student_id": student_id,
                "coach_id": coach_id,
                "reason": reason,
                "summary": summary,
            }
        )

    return {
        "task": {
            "task_id": task_id,
            "student_id": student_id,
            "coach_id": coach_id,
            "reason": reason,
        }
    }


def handle_log_feedback(caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    """Record program feedback or a complaint for an authorized student."""
    _reject_unexpected_args(args, {"student_id", "text"})
    raw_text = args.get("text")
    if not isinstance(raw_text, str) or len(raw_text.strip()) < 1 or len(raw_text) > 2000:
        raise ToolError(
            "invalid_request",
            "'text' must be a string between 1 and 2000 characters.",
        )

    student_id = resolve_and_authorize_student(caller_id, role, args.get("student_id"))
    text = raw_text.strip()

    with store.lock:
        store.feedback_counter += 1
        feedback_id = f"FB-{store.feedback_counter:04d}"
        store.append_action(
            {
                "action": "log_feedback",
                "timestamp": store.now.isoformat(),
                "caller_id": caller_id,
                "role": role,
                "feedback_id": feedback_id,
                "student_id": student_id,
                "text": text,
            }
        )

    return {
        "feedback": {
            "feedback_id": feedback_id,
            "student_id": student_id,
        }
    }


TOOL_HANDLERS = {
    "list_students": handle_list_students,
    "get_roadmap": handle_get_roadmap,
    "list_sessions": handle_list_sessions,
    "get_progress": handle_get_progress,
    "search_faqs": handle_search_faqs,
    "reschedule_session": handle_reschedule_session,
    "escalate_to_coach": handle_escalate_to_coach,
    "log_feedback": handle_log_feedback,
}
