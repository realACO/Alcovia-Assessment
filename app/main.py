"""FastAPI application for the Alcovia assistant tool layer."""

from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.auth import ToolError, authenticate_caller, sanitize_args
from app.schemas import TOOLS_CATALOG
from app.store import store
from app.tools import TOOL_HANDLERS

app = FastAPI(title="Alcovia Assistant Tool Layer", version="1.0.0")


def error_response(code: str, message: str, status_code: int = 200) -> JSONResponse:
    """Build the standardized tool error envelope."""
    return JSONResponse(
        status_code=status_code,
        content={"ok": False, "error": {"code": code, "message": message}},
    )


def success_response(data: dict[str, Any]) -> JSONResponse:
    """Build the standardized tool success envelope."""
    return JSONResponse(status_code=200, content={"ok": True, "data": data})


@app.exception_handler(RequestValidationError)
async def _validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return error_response("invalid_request", f"Malformed request: {exc}")


@app.exception_handler(StarletteHTTPException)
async def _http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = "not_found" if exc.status_code == 404 else "invalid_request"
    return error_response(code, str(exc.detail), status_code=exc.status_code)


@app.post("/reset")
async def reset_state() -> JSONResponse:
    """Reload original datasets into memory and empty actions_log.jsonl."""
    store.reset()
    return success_response({"reset": True})


@app.get("/tools")
async def get_tools() -> JSONResponse:
    """Return tool schemas and descriptions."""
    return JSONResponse(status_code=200, content=TOOLS_CATALOG)


@app.post("/tools/{tool_name}")
async def call_tool(tool_name: str, request: Request) -> JSONResponse:
    """Invoke a named tool using manual JSON validation."""
    handler = TOOL_HANDLERS.get(tool_name)
    if handler is None:
        return error_response(
            "not_found",
            f"Unknown tool '{tool_name}'. Call GET /tools to see the available tools.",
        )

    try:
        raw_body = await request.body()
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return error_response(
            "invalid_request",
            "Request body must be valid JSON with keys: 'caller_id', 'role', and 'args'.",
        )

    if not isinstance(payload, dict):
        return error_response(
            "invalid_request",
            "Request body must be a JSON object with keys: 'caller_id', 'role', and 'args'.",
        )

    if "args" not in payload:
        return error_response(
            "invalid_request",
            "Missing 'args' key in request body. Pass 'args': {} if the tool takes no arguments.",
        )

    try:
        caller_id, role = authenticate_caller(payload.get("caller_id"), payload.get("role"))
        clean_args = sanitize_args(payload.get("args"))
        data = handler(caller_id, role, clean_args)
    except ToolError as err:
        return error_response(err.code, err.message)

    return success_response(data)
