"""Tests for GET /tools catalog and documentation quality."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_get_tools_catalog() -> None:
    res = client.get("/tools")
    assert res.status_code == 200
    tools = res.json()
    assert isinstance(tools, list)
    assert len(tools) == 8

    expected_names = {
        "list_students",
        "get_roadmap",
        "list_sessions",
        "get_progress",
        "search_faqs",
        "reschedule_session",
        "escalate_to_coach",
        "log_feedback",
    }
    assert {t["name"] for t in tools} == expected_names

    action_names = {"reschedule_session", "escalate_to_coach", "log_feedback"}
    for tool in tools:
        assert isinstance(tool["description"], str) and len(tool["description"]) > 50
        assert isinstance(tool["input_schema"], dict)
        assert tool["input_schema"].get("type") == "object"
        desc_upper = tool["description"].upper()
        assert "WHEN TO USE" in desc_upper
        assert "WHEN NOT TO USE" in desc_upper
        assert "ERRORS" in desc_upper
        if tool["name"] in action_names:
            assert "ACTION" in desc_upper
            assert "CONFIRM" in desc_upper
