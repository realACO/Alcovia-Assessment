"""Tests for centralized authentication and authorization rules."""

from __future__ import annotations

import pytest

from app.auth import (
    ToolError,
    authenticate_caller,
    authorize_session,
    can_view_internal_faqs,
    resolve_and_authorize_student,
    sanitize_args,
)
from app.store import store


@pytest.fixture(autouse=True)
def _reset_store() -> None:
    store.reset()


def test_authenticate_caller_valid_and_invalid() -> None:
    assert authenticate_caller("st001", "teen") == ("ST001", "teen")
    assert authenticate_caller("P004", "parent") == ("P004", "parent")
    assert authenticate_caller("C01", "coach") == ("C01", "coach")

    # Unknown caller -> forbidden
    with pytest.raises(ToolError) as exc:
        authenticate_caller("P999", "parent")
    assert exc.value.code == "forbidden"

    # Role/ID mismatch -> forbidden
    with pytest.raises(ToolError) as exc:
        authenticate_caller("P001", "teen")
    assert exc.value.code == "forbidden"

    with pytest.raises(ToolError) as exc:
        authenticate_caller("ST001", "coach")
    assert exc.value.code == "forbidden"

    # Invalid role or missing caller_id -> invalid_request
    with pytest.raises(ToolError) as exc:
        authenticate_caller("P001", "admin")
    assert exc.value.code == "invalid_request"

    with pytest.raises(ToolError) as exc:
        authenticate_caller("", "parent")
    assert exc.value.code == "invalid_request"


def test_sanitize_args_ignores_spoofed_identity() -> None:
    cleaned = sanitize_args({"student_id": "ST001", "caller_id": "C01", "role": "coach"})
    assert cleaned == {"student_id": "ST001"}

    with pytest.raises(ToolError) as exc:
        sanitize_args(["not", "a", "dict"])
    assert exc.value.code == "invalid_request"


def test_resolve_student_omitted_and_validation_order() -> None:
    # Teen omitted -> self
    assert resolve_and_authorize_student("ST003", "teen", None) == "ST003"
    # Single-child parent omitted -> child
    assert resolve_and_authorize_student("P001", "parent", None) == "ST001"
    # Multi-child parent omitted -> needs_clarification
    with pytest.raises(ToolError) as exc:
        resolve_and_authorize_student("P004", "parent", None)
    assert exc.value.code == "needs_clarification"
    # Coach omitted -> needs_clarification
    with pytest.raises(ToolError) as exc:
        resolve_and_authorize_student("C01", "coach", None)
    assert exc.value.code == "needs_clarification"

    # Order: validate args -> existence -> permission
    with pytest.raises(ToolError) as exc:
        resolve_and_authorize_student("P001", "parent", 123)
    assert exc.value.code == "invalid_request"

    with pytest.raises(ToolError) as exc:
        resolve_and_authorize_student("P001", "parent", "ST999")
    assert exc.value.code == "not_found"

    with pytest.raises(ToolError) as exc:
        resolve_and_authorize_student("P001", "parent", "ST002")
    assert exc.value.code == "forbidden"


def test_authorize_session_and_internal_faqs() -> None:
    # S001 belongs to ST001 (P001, C01)
    assert authorize_session("P001", "parent", "S001")["student_id"] == "ST001"
    assert authorize_session("C01", "coach", "S001")["student_id"] == "ST001"

    with pytest.raises(ToolError) as exc:
        authorize_session("P002", "parent", "S001")
    assert exc.value.code == "forbidden"

    with pytest.raises(ToolError) as exc:
        authorize_session("P001", "parent", "S999")
    assert exc.value.code == "not_found"

    assert can_view_internal_faqs("coach") is True
    assert can_view_internal_faqs("parent") is False
    assert can_view_internal_faqs("teen") is False
