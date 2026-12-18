"""Centralized authentication, authorization, and argument hygiene."""

from __future__ import annotations

from typing import Any

from app.store import store

VALID_ROLES = ("teen", "parent", "coach")


class ToolError(Exception):
    """Domain error mapped to {"ok": false, "error": {"code", "message"}}."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def authenticate_caller(caller_id: Any, role: Any) -> tuple[str, str]:
    """Validate caller_id and role and verify the caller exists for that role."""
    if not isinstance(role, str) or role.strip().lower() not in VALID_ROLES:
        raise ToolError(
            "invalid_request",
            "Missing or invalid 'role'. Expected one of: 'teen', 'parent', 'coach'.",
        )
    if not isinstance(caller_id, str) or not caller_id.strip():
        raise ToolError(
            "invalid_request",
            "Missing or invalid 'caller_id'. Expected a non-empty string ID.",
        )

    norm_role = role.strip().lower()
    norm_caller = caller_id.strip().upper()

    if norm_role == "teen" and norm_caller not in store.students:
        raise ToolError(
            "forbidden",
            f"Unknown caller '{norm_caller}' for role 'teen'. Access denied.",
        )
    if norm_role == "parent" and norm_caller not in store.parents:
        raise ToolError(
            "forbidden",
            f"Unknown caller '{norm_caller}' for role 'parent'. Access denied.",
        )
    if norm_role == "coach" and norm_caller not in store.coaches:
        raise ToolError(
            "forbidden",
            f"Unknown caller '{norm_caller}' for role 'coach'. Access denied.",
        )

    return norm_caller, norm_role


def sanitize_args(raw_args: Any) -> dict[str, Any]:
    """Ensure args is a dict and strip any spoofed caller_id or role inside args."""
    if not isinstance(raw_args, dict):
        raise ToolError(
            "invalid_request",
            "'args' must be a JSON object (pass {} if no arguments are required).",
        )
    return {k: v for k, v in raw_args.items() if k not in ("caller_id", "role")}


def get_accessible_student_ids(caller_id: str, role: str) -> list[str]:
    """Return the list of student IDs the authenticated caller is allowed to access."""
    if role == "teen":
        return [caller_id]
    if role == "parent":
        return list(store.parents[caller_id]["student_ids"])
    if role == "coach":
        return list(store.coaches[caller_id]["student_ids"])
    return []


def resolve_and_authorize_student(
    caller_id: str,
    role: str,
    raw_student_id: Any,
) -> str:
    """Validate student_id (or infer when omitted), check existence, then permission."""
    if raw_student_id is None:
        accessible = get_accessible_student_ids(caller_id, role)
        if role == "teen":
            student_id = caller_id
        elif role == "parent" and len(accessible) == 1:
            student_id = accessible[0]
        elif role == "parent":
            raise ToolError(
                "needs_clarification",
                f"Parent '{caller_id}' is linked to multiple students ({', '.join(accessible)}). "
                "Please ask which student they mean and pass 'student_id'.",
            )
        else:
            raise ToolError(
                "needs_clarification",
                "Coaches are linked to multiple students. Please specify 'student_id'.",
            )
    else:
        if not isinstance(raw_student_id, str) or not raw_student_id.strip():
            raise ToolError(
                "invalid_request",
                "'student_id' must be a non-empty string (e.g. 'ST001').",
            )
        student_id = raw_student_id.strip().upper()

    if student_id not in store.students:
        raise ToolError(
            "not_found",
            f"Student '{student_id}' was not found. Check the student ID and try again.",
        )

    if student_id not in set(get_accessible_student_ids(caller_id, role)):
        raise ToolError(
            "forbidden",
            f"Caller '{caller_id}' with role '{role}' does not have permission to access student '{student_id}'.",
        )

    return student_id


def authorize_session(
    caller_id: str,
    role: str,
    raw_session_id: Any,
) -> dict[str, Any]:
    """Validate session_id, check existence, then verify caller access to the session's student."""
    if not isinstance(raw_session_id, str) or not raw_session_id.strip():
        raise ToolError(
            "invalid_request",
            "'session_id' must be a non-empty string (e.g. 'S005').",
        )
    session_id = raw_session_id.strip().upper()

    session = store.sessions.get(session_id)
    if session is None:
        raise ToolError(
            "not_found",
            f"Session '{session_id}' was not found. Verify the session ID using list_sessions.",
        )

    if session["student_id"] not in set(get_accessible_student_ids(caller_id, role)):
        raise ToolError(
            "forbidden",
            f"Caller '{caller_id}' with role '{role}' does not have permission to access session '{session_id}'.",
        )

    return session


def can_view_internal_faqs(role: str) -> bool:
    """Return True if the caller role may view internal coach-only FAQs."""
    return role == "coach"
