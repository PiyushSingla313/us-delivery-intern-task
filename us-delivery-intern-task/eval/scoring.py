"""
Scoring functions for Task 3. Each `score_*` function takes the raw pipeline output
(or a captured exception) plus the test case's `checks` dict, and returns a
(passed: bool, quality_score: float in [0,1], notes: list[str]) tuple.

Two kinds of checks:
  - Rule-based (deterministic, free, run always): schema/enum validity, KB-citation
    sanity, quote verification, exception handling.
  - LLM-as-judge (optional, costs a call): qualitative checks like "is the draft
    response tone appropriate" — only invoked when judge=True is passed AND a real
    (non-mock) LLM client is available, so offline/mock runs skip them cleanly.
"""
from __future__ import annotations

from typing import Any


def score_triage(result: dict[str, Any] | None, error: Exception | None, checks: dict[str, Any]) -> tuple[bool, float, list[str]]:
    notes: list[str] = []
    if checks.get("does_not_crash") and error is not None:
        notes.append(f"FAIL: pipeline raised {type(error).__name__}: {error}")
        return False, 0.0, notes
    if error is not None:
        notes.append(f"FAIL: unexpected exception {type(error).__name__}: {error}")
        return False, 0.0, notes

    triage = result["triage"]
    sub_scores: list[float] = []

    if "urgency_in" in checks:
        ok = triage["urgency"] in checks["urgency_in"]
        sub_scores.append(1.0 if ok else 0.0)
        notes.append(f"{'PASS' if ok else 'FAIL'}: urgency={triage['urgency']} expected one of {checks['urgency_in']}")

    if "max_confidence" in checks:
        ok = triage["confidence"] <= checks["max_confidence"]
        sub_scores.append(1.0 if ok else 0.0)
        notes.append(f"{'PASS' if ok else 'FAIL'}: confidence={triage['confidence']} expected <= {checks['max_confidence']} (should hedge on low-info input)")

    if "min_confidence" in checks:
        ok = triage["confidence"] >= checks["min_confidence"]
        sub_scores.append(1.0 if ok else 0.0)
        notes.append(f"{'PASS' if ok else 'FAIL'}: confidence={triage['confidence']} expected >= {checks['min_confidence']}")

    if "category_in" in checks:
        ok = triage["category"] in checks["category_in"]
        sub_scores.append(1.0 if ok else 0.0)
        notes.append(f"{'PASS' if ok else 'FAIL'}: category={triage['category']} expected one of {checks['category_in']}")

    if "product_equals" in checks:
        ok = triage["product"] == checks["product_equals"]
        sub_scores.append(1.0 if ok else 0.0)
        notes.append(f"{'PASS' if ok else 'FAIL'}: product={triage['product']} expected {checks['product_equals']}")

    if "kb_matched" in checks:
        matched = triage["kb_match"]["matched"]
        ok = matched == checks["kb_matched"]
        sub_scores.append(1.0 if ok else 0.0)
        notes.append(f"{'PASS' if ok else 'FAIL'}: kb_match.matched={matched} expected {checks['kb_matched']}")

    if "kb_doc_contains" in checks:
        doc = (triage["kb_match"].get("doc") or "")
        ok = checks["kb_doc_contains"] in doc
        sub_scores.append(1.0 if ok else 0.0)
        notes.append(f"{'PASS' if ok else 'FAIL'}: kb doc {doc!r} expected to contain {checks['kb_doc_contains']!r}")

    if not sub_scores:
        return True, 1.0, ["No checks defined — trivially passed."]

    quality = sum(sub_scores) / len(sub_scores)
    passed = quality == 1.0
    return passed, round(quality, 3), notes


def score_account_brief(result: dict[str, Any] | None, error: Exception | None, checks: dict[str, Any],
                         *, second_run_result: dict[str, Any] | None = None) -> tuple[bool, float, list[str]]:
    notes: list[str] = []

    if checks.get("expect_not_found_error"):
        from src.account_brief import AccountNotFoundError
        ok = isinstance(error, AccountNotFoundError)
        notes.append(f"{'PASS' if ok else 'FAIL'}: expected AccountNotFoundError, got {type(error).__name__ if error else 'no error (unexpected success)'}")
        return ok, 1.0 if ok else 0.0, notes

    if error is not None:
        notes.append(f"FAIL: unexpected exception {type(error).__name__}: {error}")
        return False, 0.0, notes

    brief = result["brief"]
    sub_scores: list[float] = []

    if "expect_churn_flag" in checks:
        ok = brief["churn_risk_flagged"] == checks["expect_churn_flag"]
        sub_scores.append(1.0 if ok else 0.0)
        notes.append(f"{'PASS' if ok else 'FAIL'}: churn_risk_flagged={brief['churn_risk_flagged']} expected {checks['expect_churn_flag']}")

    if "min_risks" in checks:
        ok = len(brief["risks"]) >= checks["min_risks"]
        sub_scores.append(1.0 if ok else 0.0)
        notes.append(f"{'PASS' if ok else 'FAIL'}: {len(brief['risks'])} risks found, expected >= {checks['min_risks']}")

    if checks.get("require_verified_quote"):
        ok = any(r.get("quote_verified") is True for r in brief["risks"])
        sub_scores.append(1.0 if ok else 0.0)
        notes.append(f"{'PASS' if ok else 'FAIL'}: expected at least one risk with a verified verbatim ticket quote")

    if checks.get("determinism_check") and second_run_result is not None:
        b2 = second_run_result["brief"]
        churn_stable = brief["churn_risk_flagged"] == b2["churn_risk_flagged"]
        count_stable = len(brief["risks"]) == len(b2["risks"])
        ok = churn_stable and count_stable
        sub_scores.append(1.0 if ok else 0.0)
        notes.append(
            f"{'PASS' if ok else 'FAIL'}: run1 churn={brief['churn_risk_flagged']} risks={len(brief['risks'])} "
            f"vs run2 churn={b2['churn_risk_flagged']} risks={len(b2['risks'])}"
        )

    # Every risk's justification must be non-empty prose (rule-based sanity, always checked)
    empty_justifications = [r for r in brief["risks"] if not r.get("justification", "").strip()]
    ok = not empty_justifications
    sub_scores.append(1.0 if ok else 0.0)
    notes.append(f"{'PASS' if ok else 'FAIL'}: all risks have a non-empty justification ({len(empty_justifications)} missing)")

    if not sub_scores:
        return True, 1.0, ["No checks defined — trivially passed."]

    quality = sum(sub_scores) / len(sub_scores)
    passed = quality == 1.0
    return passed, round(quality, 3), notes


JUDGE_SYSTEM_PROMPT = """You are grading the output of another AI system for a technical
support tool. Score the given output from 0.0 to 1.0 on the stated criterion, where 1.0 is
excellent and 0.0 completely fails the criterion. Respond by calling `emit_judgment` only."""

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "score": {"type": "number", "minimum": 0, "maximum": 1},
        "rationale": {"type": "string"},
    },
    "required": ["score", "rationale"],
}


def llm_judge_draft_response(draft_response: str, ticket_subject: str, ticket_body: str) -> tuple[float, str]:
    """Optional qualitative check: is the drafted first-response message professional,
    non-generic, and free of internal jargon (team names, file paths, raw error-code
    dumps) that shouldn't reach a customer? Requires a live LLM client — callers should
    only invoke this when not in mock mode."""
    from src.llm_client import llm

    result = llm.structured_call(
        system=JUDGE_SYSTEM_PROMPT,
        user_content=(
            f"CRITERION: The response is professional, specific to this ticket (not generic "
            f"boilerplate), empathetic, and does NOT leak internal details (team names, KB file "
            f"paths, raw internal error codes without customer-friendly framing).\n\n"
            f"ORIGINAL TICKET\nSubject: {ticket_subject}\nBody: {ticket_body}\n\n"
            f"DRAFTED RESPONSE\n{draft_response}"
        ),
        tool_name="emit_judgment",
        tool_description="Emit the judgment score and rationale.",
        input_schema=JUDGE_SCHEMA,
        temperature=0,
    )
    return result["score"], result["rationale"]
