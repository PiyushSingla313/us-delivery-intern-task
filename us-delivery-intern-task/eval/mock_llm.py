"""
A deterministic, keyword-heuristic stand-in for the real LLM client, used ONLY when
EVAL_MOCK_LLM=1 is set. This lets the eval harness (and CI) run end-to-end — including
producing a real eval_report.json/.md committed to the repo — without an API key or
API spend. It deliberately implements just enough judgement to exercise the harness's
scoring logic; it is not a substitute for running Task 3 against the real model, which
is the default (EVAL_MOCK_LLM unset) and what should be used for the graded submission.
"""
from __future__ import annotations

import re
from typing import Any

URGENT_WORDS = ("production", "down", "urgent", "critical", "outage", "asap", "stopped", "data loss")


def _guess_urgency(text: str) -> str:
    low = text.lower()
    hits = sum(1 for w in URGENT_WORDS if w in low)
    if "how" in low.split() or low.strip().endswith("?") and "how to" in low:
        return "P4"
    if hits >= 3:
        return "P1"
    if hits >= 2:
        return "P2"
    if hits >= 1:
        return "P3"
    return "P4"


def _guess_category(text: str) -> str:
    low = text.lower()
    if "invoice" in low or "seat" in low or "bill" in low or "charge" in low:
        return "Billing"
    if "how do i" in low or "how to" in low or "change the timezone" in low:
        return "How-To"
    if "sso" in low or "login" in low or "authenticat" in low or "saml" in low:
        return "Integration"
    if "feature" in low or "request:" in low or "would like" in low or "bulk" in low:
        return "Feature Request"
    if "schema_mismatch" in low.replace("_", "") or "schema mismatch" in low or "stopped processing" in low:
        return "Bug"
    if not text.strip() or len(text.strip()) < 15:
        return "How-To"
    return "Bug"


def _guess_product(text: str) -> str:
    for p in ["DataBridge Pro", "CloudSync", "AnalyticsHub", "SecureVault", "WorkflowEngine"]:
        if p.lower() in text.lower():
            return p
    return "Unknown"


class MockLLMClient:
    def structured_call(self, *, system: str, user_content: str, tool_name: str,
                         tool_description: str, input_schema: dict[str, Any],
                         max_tokens: int | None = None, temperature: float | None = None) -> dict[str, Any]:
        if tool_name == "emit_triage":
            return self._mock_triage(user_content)
        if tool_name == "emit_brief":
            return self._mock_brief(user_content)
        raise ValueError(f"MockLLMClient has no handler for tool {tool_name!r}")

    def text_call(self, *, system: str, user_content: str, max_tokens: int | None = None,
                  temperature: float | None = None, stream: bool = False):
        text = "Thanks for reaching out — we've received your report and a member of our support team will follow up shortly with next steps. — Support Team"
        if stream:
            return iter(text.split(" "))
        return text

    def _mock_triage(self, user_content: str) -> dict[str, Any]:
        body_match = re.search(r"Body:\n(.*?)\n\nAdditional", user_content, re.DOTALL)
        subj_match = re.search(r"Subject: (.*)", user_content)
        body = body_match.group(1) if body_match else user_content
        subject = subj_match.group(1) if subj_match else ""
        full = f"{subject} {body}"
        urgency = _guess_urgency(full)
        category = _guess_category(full)
        product = _guess_product(full)
        low_info = len(full.strip()) < 25
        kb_mentioned = "no relevant kb excerpts found" not in user_content.lower()
        return {
            "product": product,
            "product_area": "General",
            "category": category,
            "urgency": urgency,
            "reasoning": "Mock heuristic classification based on keyword matches (offline eval mode).",
            "kb_match": {
                "matched": kb_mentioned and not low_info,
                "doc": None,
                "section": None,
                "why": None,
            },
            "recommended_team": "Tier-1 Support" if category != "Billing" else "Billing Operations",
            "confidence": 0.3 if low_info else 0.7,
        }

    def _mock_brief(self, user_content: str) -> dict[str, Any]:
        churn_signals = any(
            kw in user_content.lower()
            for kw in ["churning", "competing vendor", "cancellation", "champion left", "consecutive p1"]
        )
        ticket_id_match = re.search(r"ticket_id:\s*(TKT-\d+)", user_content)
        risks = []
        if ticket_id_match:
            risks.append({
                "title": "Recent support activity flagged for review",
                "severity": "medium",
                "source_ticket_id": ticket_id_match.group(1),
                "quote": None,
                "justification": "Mock heuristic: at least one recent ticket exists for this account.",
            })
        return {
            "executive_summary": "Mock offline-mode summary generated without a live model call; "
                                  "see README for how to run this against the real API.",
            "risks": risks,
            "talking_points": [
                "Confirm current usage trend with the customer.",
                "Review any open tickets before the call.",
                "Ask about renewal timeline and satisfaction.",
            ],
            "churn_risk_flagged": churn_signals,
            "churn_risk_rationale": "Mock heuristic keyword match on escalation language." if churn_signals
            else "Mock heuristic: no explicit churn-signal keywords found.",
        }


mock_llm = MockLLMClient()
