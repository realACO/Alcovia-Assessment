"""Tool metadata, descriptions, and JSON input schemas exposed by GET /tools."""

from __future__ import annotations

from typing import Any

TOOLS_CATALOG: list[dict[str, Any]] = [
    {
        "name": "list_students",
        "description": (
            "List the students that the authenticated caller is permitted to view (self for teens, "
            "linked children for parents, assigned students for coaches), optionally filtered by name.\n"
            "WHEN TO USE: To discover student IDs before calling student-scoped tools, or to check a student's "
            "grade, coach_id, and enrollment status.\n"
            "WHEN NOT TO USE: Do not use to check sessions (use list_sessions), roadmaps (use get_roadmap), "
            "or progress logs (use get_progress). Do not use to look up unlinked students.\n"
            "ARGUMENTS: 'name' (optional string) performs a case-insensitive substring match against accessible student names. "
            "Omit 'name' (pass {}) to list all accessible students.\n"
            "ERRORS: 'invalid_request' means 'name' was empty or not a string (fix the argument or omit it); "
            "'forbidden' means caller_id/role is unknown or mismatched (do not retry with different credentials)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Optional non-empty case-insensitive substring to filter student names.",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_roadmap",
        "description": (
            "Retrieve a student's personal roadmap of goals and milestones, along with any consistency or overdue notes.\n"
            "WHEN TO USE: When asked about goals, milestones, due dates, or what remains on a student's plan.\n"
            "WHEN NOT TO USE: Do not use for dated check-in notes (use get_progress) or scheduled mentor meetings (use list_sessions).\n"
            "ARGUMENTS: 'student_id' (string, e.g. 'ST001'). If omitted: teens resolve to themselves and single-child parents "
            "resolve to their child; multi-child parents and coaches must provide 'student_id'. Check the 'notes' array if present "
            "for overdue milestones or conflicts with progress logs.\n"
            "ERRORS: 'invalid_request' means bad argument type/format; 'needs_clarification' means 'student_id' was omitted by a "
            "multi-child parent or coach (ask which student and retry with 'student_id'); 'not_found' means the student ID does not "
            "exist or the student has no roadmap yet (inform the user; do not guess); 'forbidden' means caller lacks access to that student."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Student ID (e.g. 'ST001'). Optional for teens and single-child parents; required for coaches and multi-child parents.",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "list_sessions",
        "description": (
            "List a student's mentoring sessions in IST, sorted earliest first.\n"
            "WHEN TO USE: When asked about upcoming, past, or cancelled sessions, session timings, mentor names, or family summaries. "
            "Also use before reschedule_session to obtain the exact 'session_id'.\n"
            "WHEN NOT TO USE: Do not use to modify a session (use reschedule_session) or to check roadmap milestones (use get_roadmap).\n"
            "ARGUMENTS: 'student_id' (optional for teens and single-child parents; required for coaches and multi-child parents). "
            "'status' (optional string): 'upcoming' (scheduled sessions starting after now), 'past' (sessions starting before now), "
            "or omit for all sessions including cancelled ones. Pay attention to any 'note' field on a session (e.g. unconfirmed past "
            "session or winter break).\n"
            "ERRORS: 'invalid_request' means 'status' was not 'upcoming'/'past' or 'student_id' had an invalid type; "
            "'needs_clarification' means 'student_id' must be specified; 'not_found' means student_id does not exist; "
            "'forbidden' means caller is not authorized to view that student."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Student ID (e.g. 'ST001'). Optional for teens and single-child parents.",
                },
                "status": {
                    "type": "string",
                    "enum": ["upcoming", "past"],
                    "description": "Optional filter: 'upcoming' or 'past'. Omit to return all sessions.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_progress",
        "description": (
            "Retrieve dated progress log entries for a student, sorted earliest first.\n"
            "WHEN TO USE: When asked how a student has been doing, recent coach updates, or progress in a date window.\n"
            "WHEN NOT TO USE: Do not use for future goals/milestones (use get_roadmap) or session schedules (use list_sessions).\n"
            "ARGUMENTS: 'student_id' (optional for teens and single-child parents; required for coaches and multi-child parents). "
            "'from' and 'to' (optional strings in strict 'YYYY-MM-DD' format, inclusive).\n"
            "ERRORS: 'invalid_request' means 'from'/'to' was not YYYY-MM-DD or 'from' > 'to' (reformat dates and retry); "
            "'needs_clarification' means 'student_id' was omitted for a multi-child parent or coach; "
            "'not_found' means student_id does not exist; 'forbidden' means caller lacks access to that student."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Student ID (e.g. 'ST012'). Optional for teens and single-child parents.",
                },
                "from": {
                    "type": "string",
                    "description": "Optional inclusive start date in YYYY-MM-DD format.",
                },
                "to": {
                    "type": "string",
                    "description": "Optional inclusive end date in YYYY-MM-DD format.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "search_faqs",
        "description": (
            "Search Alcovia program FAQs by keyword relevance (returns up to 3 best-matching entries).\n"
            "WHEN TO USE: For general program policies and rules (rescheduling notice, winter break dates, refund policy, "
            "session length, workshops, WhatsApp support hours, payments, and coach-only internal SLAs/discounts).\n"
            "WHEN NOT TO USE: Do not use for student-specific schedules, roadmaps, or progress (use the student tools instead).\n"
            "ARGUMENTS: 'query' (required non-empty string with keywords from the user's question).\n"
            "ERRORS: 'invalid_request' means 'query' was missing or empty; 'not_found' means no FAQ clearly answers the query "
            "(tell the user the policy is not in the FAQs rather than guessing); 'forbidden' means caller_id/role is invalid."
        ),
        "input_schema": {
            "type": "object",
            "required": ["query"],
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Non-empty keyword search query (e.g. 'how long is a mentor session').",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "reschedule_session",
        "description": (
            "ACTION (requires user confirmation before calling): Reschedule an upcoming scheduled session to a new date and time.\n"
            "WHEN TO USE: Only after the user explicitly asks to move a session and confirms the exact target session and new date/time.\n"
            "WHEN NOT TO USE: Do not call speculatively or without user confirmation. Do not use to cancel a session or request a mentor change "
            "(use escalate_to_coach for mentor changes or unconfirmed/past session issues).\n"
            "ARGUMENTS: 'session_id' (required string, e.g. 'S005'). 'new_datetime' (required ISO-8601 datetime string WITH a UTC offset, "
            "e.g. '2026-12-28T17:30:00+05:30' or '...Z').\n"
            "RULES ENFORCED: Session must be 'scheduled' and start at least 12 hours after now; new_datetime must be in the future, "
            "outside winter break (30 Dec to 3 Jan), must not overlap another non-cancelled session of the student or mentor, and the student "
            "cannot exceed 3 reschedules in the current month.\n"
            "ERRORS: 'needs_clarification' means 'new_datetime' omitted a UTC offset (ask the user to confirm the timezone and retry); "
            "'invalid_request' means malformed arguments or a violated program rule (explain the refusal reason to the user; do not retry blindly); "
            "'not_found' means session_id does not exist; 'forbidden' means caller cannot access that session's student."
        ),
        "input_schema": {
            "type": "object",
            "required": ["session_id", "new_datetime"],
            "properties": {
                "session_id": {
                    "type": "string",
                    "description": "ID of the scheduled upcoming session to move (e.g. 'S005').",
                },
                "new_datetime": {
                    "type": "string",
                    "description": "New start date/time in ISO-8601 format including a UTC offset (e.g. '2026-12-28T17:30:00+05:30').",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "escalate_to_coach",
        "description": (
            "ACTION (requires user confirmation before calling): Create an escalation task assigned to the student's guidance coach.\n"
            "WHEN TO USE: After the user confirms they want to raise an issue to their coach (e.g. mentor change, schedule conflict, "
            "progress concern, billing, wellbeing, or unresolved operational issue).\n"
            "WHEN NOT TO USE: Do not call for simple policy questions (use search_faqs) or standard session moves (use reschedule_session), "
            "and never call without user confirmation.\n"
            "ARGUMENTS: 'student_id' (optional for teens and single-child parents; required for coaches and multi-child parents); "
            "'reason' (required non-empty string; suggested values: 'mentor_change', 'schedule_conflict', 'progress_concern', "
            "'payment_or_billing', 'wellbeing', 'other'); 'summary' (required string, 10 to 1000 characters describing context and preference).\n"
            "ERRORS: 'invalid_request' means empty reason or summary outside 10-1000 chars; 'needs_clarification' means 'student_id' is ambiguous; "
            "'not_found' means student_id does not exist; 'forbidden' means caller cannot act for that student."
        ),
        "input_schema": {
            "type": "object",
            "required": ["reason", "summary"],
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Student ID (e.g. 'ST009'). Optional for teens and single-child parents.",
                },
                "reason": {
                    "type": "string",
                    "description": "Non-empty category string; suggested: 'mentor_change', 'schedule_conflict', 'progress_concern', 'payment_or_billing', 'wellbeing', 'other'.",
                },
                "summary": {
                    "type": "string",
                    "minLength": 10,
                    "maxLength": 1000,
                    "description": "Clear summary for the coach (10 to 1000 characters).",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "log_feedback",
        "description": (
            "ACTION (requires user confirmation before calling): Record feedback or a complaint about the program for a student.\n"
            "WHEN TO USE: After the user confirms they want their feedback or complaint logged.\n"
            "WHEN NOT TO USE: Do not use when an immediate coach follow-up task is needed (use escalate_to_coach instead), and never "
            "call without user confirmation.\n"
            "ARGUMENTS: 'student_id' (optional for teens and single-child parents; required for coaches and multi-child parents); "
            "'text' (required string, 1 to 2000 characters).\n"
            "ERRORS: 'invalid_request' means 'text' is empty or exceeds 2000 characters; 'needs_clarification' means 'student_id' is ambiguous; "
            "'not_found' means student_id does not exist; 'forbidden' means caller cannot act for that student."
        ),
        "input_schema": {
            "type": "object",
            "required": ["text"],
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Student ID (e.g. 'ST010'). Optional for teens and single-child parents.",
                },
                "text": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 2000,
                    "description": "Feedback or complaint text (1 to 2000 characters).",
                },
            },
            "additionalProperties": False,
        },
    },
]
