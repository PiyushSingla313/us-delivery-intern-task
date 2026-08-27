"""
Task 2 — TAM account health summariser.

Pipeline: account_id -> load account record + last-90-day tickets -> structured brief
(forced tool call) -> quote-verification pass (guards against hallucinated citations).

Determinism: temperature=0 (see src/config.py), a fixed "now" anchored to the dataset's
own latest timestamp (see data_loader._latest_ticket_time), and post-processing that
never re-orders or re-derives content from the model — only validates it. Given the same
account_id and the same dataset, this should return materially the same brief on repeated
runs (subject to the LLM provider's own determinism guarantees under temperature=0, which
are "close to" but not contractually bit-identical — see design note).
"""
from __future__ import annotations

from typing import Any

from src import data_loader
from src.llm_client import llm
from src.prompts import account_brief_v1


class AccountNotFoundError(Exception):
    pass


def _verify_quotes(risks: list[dict[str, Any]], tickets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every risk claiming a source_ticket_id + quote must have that quote appear verbatim
    (case-insensitive) in the cited ticket's subject or body. If it doesn't verify, we don't
    discard the risk (it may still be a real signal) — we flag it so a human reviewer knows
    the citation could not be automatically confirmed, rather than silently trusting it."""
    ticket_by_id = {t["ticket_id"]: t for t in tickets}
    verified = []
    for risk in risks:
        risk = dict(risk)
        tid = risk.get("source_ticket_id")
        quote = risk.get("quote")
        if tid and quote:
            ticket = ticket_by_id.get(tid)
            haystack = f"{ticket.get('subject', '')} {ticket.get('body', '')}".lower() if ticket else ""
            risk["quote_verified"] = bool(ticket) and quote.lower() in haystack
        else:
            risk["quote_verified"] = None  # not applicable — not a ticket-sourced risk
        verified.append(risk)
    return verified


def generate_account_brief(account_id: str, *, ticket_window_days: int = 90) -> dict[str, Any]:
    account = data_loader.get_account(account_id)
    if account is None:
        raise AccountNotFoundError(
            f"No account record found for {account_id!r}. This account_id may only exist "
            f"in tickets.json (a known data gap) — cannot generate a brief without account context."
        )

    tickets = data_loader.get_account_tickets(account_id, days=ticket_window_days)

    tickets_block = "\n\n".join(
        f"- ticket_id: {t['ticket_id']}\n"
        f"  created_at: {t['created_at']}\n"
        f"  status: {t['status']} | category: {t['category']} | urgency: {t['urgency']}\n"
        f"  subject: {t['subject']}\n"
        f"  body: {t['body']}\n"
        f"  satisfaction_score: {t.get('satisfaction_score')}"
        for t in tickets
    ) or "(no tickets in the last %d days)" % ticket_window_days

    user_content = f"""ACCOUNT RECORD
{account}

TICKETS FROM LAST {ticket_window_days} DAYS ({len(tickets)} total)
{tickets_block}
"""

    brief = llm.structured_call(
        system=account_brief_v1.SYSTEM_PROMPT,
        user_content=user_content,
        tool_name="emit_brief",
        tool_description="Emit the structured TAM account brief.",
        input_schema=account_brief_v1.INPUT_SCHEMA,
    )
    brief["risks"] = _verify_quotes(brief.get("risks", []), tickets)

    return {
        "prompt_version": account_brief_v1.PROMPT_VERSION,
        "account_id": account_id,
        "account_snapshot": account,
        "ticket_count_last_90d": len(tickets),
        "brief": brief,
    }
