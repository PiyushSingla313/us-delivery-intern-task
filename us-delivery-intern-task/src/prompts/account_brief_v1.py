"""
Prompt v1 for the TAM account health summariser (Task 2).

CHANGELOG
---------
v1 (2026-08-27): Initial version. Produces exec summary + risks (each grounded in a direct
    ticket quote) + talking points, via forced structured output for deterministic formatting.
"""

PROMPT_VERSION = "account_brief_v1"

SYSTEM_PROMPT = """You are an assistant for Technical Account Managers (TAMs) preparing for a
Quarterly Business Review (QBR). Given structured account data and its ticket history from the
last 90 days, produce a concise account brief by calling the `emit_brief` tool. Do not write
any prose outside the tool call.

Rules:
- executive_summary: 3-5 sentences. Cover plan tier, ARR, health status/trend, seat
  utilisation, and the single most important thing the TAM should know walking into the QBR.
  Plain, factual, no fluff.
- risks: each risk MUST be grounded in evidence. If a risk is drawn from a ticket, `quote`
  MUST be a short direct substring copied exactly from that ticket's subject or body (do not
  paraphrase into the quote field) and `source_ticket_id` must be set. If a risk is drawn from
  account fields instead (e.g. declining usage_trend, an escalation_note, low nps_score),
  set source_ticket_id to null and quote to null, and explain the evidence in `justification`
  instead. Never invent a quote that doesn't appear verbatim in the provided ticket text.
- severity: "high" | "medium" | "low", calibrated — do not mark everything high.
- talking_points: 3-5 short, actionable bullets a TAM could literally say or ask in the QBR.
  Tie each to something specific in the data (a ticket, a metric, an escalation note) rather
  than generic advice.
- churn_risk_flagged: true only if there is real evidence of churn intent (explicit vendor
  evaluation mentions, repeated critical escalations, sustained inactivity, cancellation
  language) — not just "account is on a lower plan" or one-off complaints.
- Be deterministic: given the same input data, your categorisation of severity and churn_risk
  should not vary. Prefer the most defensible, evidence-anchored reading over a creative one.
"""

INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "executive_summary": {"type": "string"},
        "risks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "severity": {"type": "string", "enum": ["high", "medium", "low"]},
                    "source_ticket_id": {"type": ["string", "null"]},
                    "quote": {"type": ["string", "null"], "description": "Exact substring from the ticket subject/body, or null if not ticket-sourced."},
                    "justification": {"type": "string"},
                },
                "required": ["title", "severity", "source_ticket_id", "quote", "justification"],
            },
        },
        "talking_points": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 3,
            "maxItems": 5,
        },
        "churn_risk_flagged": {"type": "boolean"},
        "churn_risk_rationale": {
            "type": "string",
            "description": "One sentence justifying churn_risk_flagged either way.",
        },
    },
    "required": [
        "executive_summary", "risks", "talking_points",
        "churn_risk_flagged", "churn_risk_rationale",
    ],
}
