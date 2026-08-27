"""
Task 1 — Intelligent ticket triage agent.

Pipeline: raw ticket -> KB retrieval -> structured classification (forced tool call)
-> KB-match verification (guards against hallucinated doc references) -> drafted
first-response message.

Callable directly as a Python function (`triage_ticket`) and exposed over REST in
src/api.py (FastAPI).
"""
from __future__ import annotations

from typing import Any

from src import retrieval
from src.llm_client import llm
from src.prompts import triage_v1

KNOWN_DOC_PATHS = {c.doc_path for c in retrieval.load_chunks()}


def _normalize_input(ticket: str | dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    """Accepts either a raw string or a dict with subject/body (+ optional extra fields
    like plan_tier). Returns (subject, body, extra_context)."""
    if isinstance(ticket, str):
        return "", ticket, {}
    subject = ticket.get("subject", "")
    body = ticket.get("body", ticket.get("text", ""))
    extra = {k: v for k, v in ticket.items() if k not in ("subject", "body", "text")}
    return subject, body, extra


def _verify_kb_match(kb_match: dict[str, Any]) -> dict[str, Any]:
    """The model can hallucinate a doc path that looks plausible but doesn't exist.
    This is a cheap, deterministic guard: if the claimed doc isn't one we actually
    retrieved chunks from, downgrade the match rather than surface a broken citation."""
    if kb_match.get("matched") and kb_match.get("doc") not in KNOWN_DOC_PATHS:
        return {
            "matched": False,
            "doc": None,
            "section": None,
            "why": f"Model cited an unrecognised doc path ({kb_match.get('doc')!r}); suppressed to avoid a false citation.",
        }
    return kb_match


def triage_ticket(
    ticket: str | dict[str, Any],
    *,
    top_k_kb: int = 3,
    include_draft_response: bool = True,
    stream_draft: bool = False,
) -> dict[str, Any]:
    subject, body, extra = _normalize_input(ticket)
    full_text = f"{subject}\n\n{body}".strip()
    if not full_text:
        raise ValueError("Ticket has no subject or body text to triage.")

    kb_hits = retrieval.retrieve(full_text, top_k=top_k_kb)
    kb_context = "\n\n".join(
        f"[{h['doc']} :: {h['section']}]\n{h['excerpt']}" for h in kb_hits
    ) or "(no relevant KB excerpts found)"

    user_content = f"""TICKET
Subject: {subject or "(none provided)"}
Body:
{body}

Additional fields provided: {extra or "(none)"}

RETRIEVED KNOWLEDGE-BASE EXCERPTS (candidates only — verify relevance before citing):
{kb_context}
"""

    classification = llm.structured_call(
        system=triage_v1.SYSTEM_PROMPT,
        user_content=user_content,
        tool_name="emit_triage",
        tool_description="Emit the structured triage decision for this support ticket.",
        input_schema=triage_v1.INPUT_SCHEMA,
    )
    classification["kb_match"] = _verify_kb_match(classification["kb_match"])

    result: dict[str, Any] = {
        "prompt_version": triage_v1.PROMPT_VERSION,
        "input": {"subject": subject, "body": body, **extra},
        "retrieved_kb_candidates": kb_hits,
        "triage": classification,
    }

    if include_draft_response:
        draft_prompt = f"""Ticket subject: {subject or "(none)"}
Ticket body: {body}
Plan tier: {extra.get("plan_tier", "unknown")}
Triaged category: {classification['category']}
Triaged urgency: {classification['urgency']}
KB guidance found: {classification['kb_match'].get('why') if classification['kb_match'].get('matched') else "none"}
"""
        if stream_draft:
            result["draft_response_stream"] = llm.text_call(
                system=triage_v1.DRAFT_RESPONSE_SYSTEM_PROMPT,
                user_content=draft_prompt,
                stream=True,
            )
        else:
            result["draft_response"] = llm.text_call(
                system=triage_v1.DRAFT_RESPONSE_SYSTEM_PROMPT,
                user_content=draft_prompt,
            )

    return result
