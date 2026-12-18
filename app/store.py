"""In-memory data loader, normalizer, and state store for the Alcovia tool layer."""

from __future__ import annotations

import json
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30))

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
ACTIONS_LOG_PATH = BASE_DIR / "actions_log.jsonl"

_PENDING_PHRASES = (
    "pending",
    "not submitted",
    "not started",
    "incomplete",
    "not done",
)


def parse_ist_datetime(value: str) -> datetime:
    """Parse an ISO-8601 string with a UTC offset and convert it to IST."""
    normalized = value.strip()
    if normalized.endswith(("Z", "z")):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        raise ValueError("Datetime must include a UTC offset")
    return dt.astimezone(IST)


def parse_date_flexible(value: str) -> date:
    """Parse a date formatted as YYYY-MM-DD or DD/MM/YYYY."""
    text = value.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unrecognized date format: {value!r}")


def clean_name(name: str) -> str:
    """Collapse extra whitespace and ensure each word starts with an uppercase letter."""
    words = name.strip().split()
    return " ".join(w[0].upper() + w[1:] if w else "" for w in words)


def is_in_winter_break(dt: datetime) -> bool:
    """Return True if the IST date falls in the 30 Dec - 3 Jan winter break (FAQ F016)."""
    local_date = dt.astimezone(IST).date()
    return (local_date.month == 12 and local_date.day >= 30) or (
        local_date.month == 1 and local_date.day <= 3
    )


def _load_json(filename: str) -> Any:
    with (DATA_DIR / filename).open("r", encoding="utf-8") as fh:
        return json.load(fh)


class DataStore:
    """Holds normalized program data in memory and persists action logs to JSONL."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.now: datetime = datetime(2026, 12, 21, 10, 0, tzinfo=IST)
        self.students: dict[str, dict[str, Any]] = {}
        self.parents: dict[str, dict[str, Any]] = {}
        self.coaches: dict[str, dict[str, Any]] = {}
        self.roadmaps: dict[str, dict[str, Any]] = {}
        self.sessions: dict[str, dict[str, Any]] = {}
        self.progress_logs: dict[str, list[dict[str, Any]]] = {}
        self.faqs: list[dict[str, Any]] = []
        self.action_log: list[dict[str, Any]] = []
        self.task_counter: int = 0
        self.feedback_counter: int = 0
        self.load(replay_actions=True)

    def load(self, replay_actions: bool = False) -> None:
        """Load and clean all JSON datasets from disk."""
        meta = _load_json("meta.json")
        self.now = parse_ist_datetime(meta["now"])

        self.students = {}
        for raw in _load_json("students.json"):
            sid = str(raw["student_id"]).strip().upper()
            self.students[sid] = {
                "student_id": sid,
                "name": clean_name(str(raw["name"])),
                "grade": int(raw["grade"]),
                "coach_id": str(raw["coach_id"]).strip().upper(),
                "parent_ids": [str(pid).strip().upper() for pid in raw.get("parent_ids", [])],
                "status": str(raw["status"]).strip(),
                "joined_on": str(raw["joined_on"]).strip(),
                "phone": raw.get("phone"),
            }

        self.parents = {}
        for raw in _load_json("parents.json"):
            pid = str(raw["parent_id"]).strip().upper()
            self.parents[pid] = {
                "parent_id": pid,
                "name": clean_name(str(raw["name"])),
                "student_ids": [str(sid).strip().upper() for sid in raw.get("student_ids", [])],
                "phone": raw.get("phone"),
                "email": raw.get("email"),
            }

        self.coaches = {}
        for raw in _load_json("coaches.json"):
            cid = str(raw["coach_id"]).strip().upper()
            self.coaches[cid] = {
                "coach_id": cid,
                "name": clean_name(str(raw["name"])),
                "email": raw.get("email"),
                "student_ids": [str(sid).strip().upper() for sid in raw.get("student_ids", [])],
            }

        self.progress_logs = {}
        for raw in _load_json("progress_logs.json"):
            sid = str(raw["student_id"]).strip().upper()
            lid = str(raw["log_id"]).strip().upper()
            log_date = parse_date_flexible(str(raw["date"])).isoformat()
            entry = {
                "log_id": lid,
                "student_id": sid,
                "date": log_date,
                "text": str(raw["text"]),
                "logged_by": str(raw["logged_by"]).strip().upper(),
            }
            self.progress_logs.setdefault(sid, []).append(entry)

        for sid in self.progress_logs:
            self.progress_logs[sid].sort(key=lambda item: (item["date"], item["log_id"]))

        self.roadmaps = {}
        for raw in _load_json("roadmaps.json"):
            sid = str(raw["student_id"]).strip().upper()
            goals = []
            for g in raw.get("goals", []):
                milestones = []
                for m in g.get("milestones", []):
                    milestones.append(
                        {
                            "milestone_id": str(m["milestone_id"]).strip().upper(),
                            "title": str(m["title"]),
                            "status": str(m["status"]).strip(),
                            "due_date": str(m["due_date"]).strip(),
                        }
                    )
                goals.append(
                    {
                        "goal_id": str(g["goal_id"]).strip().upper(),
                        "title": str(g["title"]),
                        "milestones": milestones,
                    }
                )
            roadmap = {
                "student_id": sid,
                "updated_at": str(raw["updated_at"]).strip(),
                "goals": goals,
            }
            notes = self._compute_roadmap_notes(roadmap)
            if notes:
                roadmap["notes"] = notes
            self.roadmaps[sid] = roadmap

        self.sessions = {}
        for raw in _load_json("sessions.json"):
            session_id = str(raw["session_id"]).strip().upper()
            if session_id in self.sessions:
                continue  # Drop duplicates (e.g. S057) keeping the first occurrence.
            start_dt = parse_ist_datetime(str(raw["start"]))
            raw_summary = raw.get("summary_for_family")
            summary = raw_summary if isinstance(raw_summary, str) and raw_summary.strip() else None
            self.sessions[session_id] = {
                "session_id": session_id,
                "student_id": str(raw["student_id"]).strip().upper(),
                "mentor_id": str(raw["mentor_id"]).strip().upper(),
                "mentor_name": str(raw["mentor_name"]).strip(),
                "type": str(raw["type"]).strip(),
                "start": start_dt.isoformat(),
                "start_dt": start_dt,
                "duration_min": int(raw["duration_min"]),
                "status": str(raw["status"]).strip(),
                "internal_note": raw.get("internal_note"),
                "summary": summary,
            }

        # Deduplicate FAQs by normalized question, keeping only the newest updated_at.
        newest_by_question: dict[str, dict[str, Any]] = {}
        for raw in _load_json("faqs.json"):
            faq = {
                "faq_id": str(raw["faq_id"]).strip().upper(),
                "question": str(raw["question"]).strip(),
                "answer": str(raw["answer"]).strip(),
                "category": str(raw.get("category", "")).strip(),
                "updated_at": str(raw["updated_at"]).strip(),
                "audience": str(raw.get("audience", "all")).strip().lower(),
            }
            q_key = faq["question"].lower()
            existing = newest_by_question.get(q_key)
            if existing is None or faq["updated_at"] > existing["updated_at"]:
                newest_by_question[q_key] = faq
        self.faqs = sorted(newest_by_question.values(), key=lambda f: f["faq_id"])

        self.action_log = []
        self.task_counter = 0
        self.feedback_counter = 0
        if replay_actions and ACTIONS_LOG_PATH.exists():
            self._replay_action_log()

    def _compute_roadmap_notes(self, roadmap: dict[str, Any]) -> list[str]:
        notes: list[str] = []
        sid = roadmap["student_id"]
        student_logs = self.progress_logs.get(sid, [])
        today = self.now.date()

        for goal in roadmap["goals"]:
            for m in goal["milestones"]:
                due = date.fromisoformat(m["due_date"])
                if due < today and m["status"] != "done":
                    notes.append(
                        f"Milestone '{m['title']}' ({m['milestone_id']}) is past due ({m['due_date']}) and still '{m['status']}'."
                    )
                if m["status"] == "done":
                    title_lower = m["title"].lower()
                    for log in student_logs:
                        text_lower = log["text"].lower()
                        if title_lower in text_lower and any(
                            phrase in text_lower for phrase in _PENDING_PHRASES
                        ):
                            notes.append(
                                f"Milestone '{m['title']}' ({m['milestone_id']}) is marked 'done' in the roadmap "
                                f"(updated {roadmap['updated_at']}), but progress log {log['log_id']} ({log['date']}) "
                                f"reports it is still pending/not submitted yet."
                            )
        return notes

    def _replay_action_log(self) -> None:
        with ACTIONS_LOG_PATH.open("r", encoding="utf-8") as fh:
            for line in fh:
                stripped = line.strip()
                if not stripped:
                    continue
                entry = json.loads(stripped)
                self.action_log.append(entry)
                action = entry.get("action")
                if action == "reschedule_session":
                    sid = entry.get("session_id")
                    if sid in self.sessions:
                        new_dt = parse_ist_datetime(entry["new_start"])
                        self.sessions[sid]["start_dt"] = new_dt
                        self.sessions[sid]["start"] = new_dt.isoformat()
                elif action == "escalate_to_coach":
                    self.task_counter += 1
                elif action == "log_feedback":
                    self.feedback_counter += 1

    def reset(self) -> None:
        """Reload original JSON datasets and empty actions_log.jsonl."""
        with self.lock:
            ACTIONS_LOG_PATH.write_text("", encoding="utf-8")
            self.load(replay_actions=False)

    def append_action(self, entry: dict[str, Any]) -> None:
        """Append one action record to actions_log.jsonl and in-memory log."""
        self.action_log.append(entry)
        with ACTIONS_LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def compute_session_note(self, session: dict[str, Any]) -> str | None:
        """Return an operational note when a scheduled session is in the past or winter break."""
        notes: list[str] = []
        if session["status"] == "scheduled" and session["start_dt"] < self.now:
            notes.append(
                "Session start time is in the past while status is still 'scheduled'; outcome is unconfirmed and it cannot be rescheduled."
            )
        if session["status"] != "cancelled" and is_in_winter_break(session["start_dt"]):
            notes.append(
                "This session falls during the winter break (30 December to 3 January), when no sessions are scheduled to run."
            )
        return " ".join(notes) if notes else None


store = DataStore()
