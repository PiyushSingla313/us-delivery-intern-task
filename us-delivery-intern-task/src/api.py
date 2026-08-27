"""
FastAPI wrapper exposing Task 1 (triage) and Task 2 (account brief) as REST endpoints.

Run with:  uvicorn src.api:app --reload
Docs at:   http://127.0.0.1:8000/docs
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from src.account_brief import AccountNotFoundError, generate_account_brief
from src.triage import triage_ticket

app = FastAPI(
    title="Support & TAM Copilot API",
    description="Task 1 (ticket triage) and Task 2 (TAM account briefs) as callable endpoints.",
    version="1.0.0",
)


@app.exception_handler(RuntimeError)
async def missing_api_key_handler(request: Request, exc: RuntimeError):
    # src.config.Settings.require_api_key() raises a plain RuntimeError with a friendly
    # message when ANTHROPIC_API_KEY isn't set. Without this handler that error would
    # surface to the client as an opaque 500 with a stack trace — this turns it into a
    # clean, actionable response instead.
    return JSONResponse(status_code=503, content={"detail": str(exc)})


class TicketIn(BaseModel):
    subject: Optional[str] = Field(None, description="Ticket subject line")
    body: str = Field(..., description="Full ticket body text")
    plan_tier: Optional[str] = None
    product: Optional[str] = None

    model_config = {
        "json_schema_extra": {
            "example": {
                "subject": "DataBridge Pro pipeline throwing SCHEMA_MISMATCH",
                "body": "Our production pipeline started failing overnight with SCHEMA_MISMATCH "
                        "errors on the orders stream. About 60 users affected, no workaround found.",
                "plan_tier": "Enterprise",
            }
        }
    }


@app.post("/triage", summary="Task 1 — triage a raw support ticket")
def triage_endpoint(ticket: TicketIn) -> dict[str, Any]:
    payload = ticket.model_dump(exclude_none=True)
    try:
        return triage_ticket(payload)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/triage/stream", summary="Task 1 (bonus) — triage with streamed draft response")
def triage_stream_endpoint(ticket: TicketIn):
    payload = ticket.model_dump(exclude_none=True)
    result = triage_ticket(payload, include_draft_response=True, stream_draft=True)
    stream = result.pop("draft_response_stream")

    def event_gen():
        import json
        yield f"data: {json.dumps({'type': 'triage', 'payload': result})}\n\n"
        for chunk in stream:
            yield f"data: {json.dumps({'type': 'draft_delta', 'text': chunk})}\n\n"
        yield "data: {\"type\": \"done\"}\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@app.get("/account-brief/{account_id}", summary="Task 2 — generate a TAM account brief")
def account_brief_endpoint(account_id: str) -> dict[str, Any]:
    try:
        return generate_account_brief(account_id)
    except AccountNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get("/health", summary="Liveness check")
def health() -> dict[str, str]:
    return {"status": "ok"}
