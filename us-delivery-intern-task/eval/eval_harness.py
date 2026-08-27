"""
Task 3 — Evaluation harness.

Runs every test case in eval/test_cases.py against the real Task 1 / Task 2 pipelines,
scores each with a mix of rule-based checks (always) and an optional LLM-as-judge pass
(skipped automatically in mock mode), and writes eval_report.json + eval_report.md.

Usage:
    python main.py eval                     # live run against the real Anthropic API
    EVAL_MOCK_LLM=1 python main.py eval      # offline smoke-test, no API key needed
    EVAL_JUDGE=0 python main.py eval         # skip the (paid) LLM-as-judge calls
"""
from __future__ import annotations

import json
import os
import time
import traceback
from pathlib import Path
from typing import Any

from eval import scoring
from eval.test_cases import account_brief_test_cases, triage_test_cases

REPORT_DIR = Path(__file__).resolve().parent
MOCK_MODE = os.getenv("EVAL_MOCK_LLM", "0") == "1"
RUN_JUDGE = os.getenv("EVAL_JUDGE", "1") == "1" and not MOCK_MODE


def _install_mock_llm_if_requested():
    if not MOCK_MODE:
        return
    from eval.mock_llm import mock_llm
    from src.llm_client import llm as real_llm_singleton

    # Patch methods on the *existing* singleton instance so every module that already
    # did `from src.llm_client import llm` sees the mock too (see module docstring).
    real_llm_singleton.structured_call = mock_llm.structured_call
    real_llm_singleton.text_call = mock_llm.text_call


def _run_triage_case(case: dict[str, Any]) -> dict[str, Any]:
    from src.triage import triage_ticket

    started = time.time()
    result, error = None, None
    try:
        result = triage_ticket(case["input"], include_draft_response=True)
    except Exception as e:  # noqa: BLE001 - we want to capture and score ANY failure
        error = e
    elapsed = time.time() - started

    passed, quality, notes = scoring.score_triage(result, error, case["checks"])

    judge_note = None
    if RUN_JUDGE and result is not None and result.get("draft_response"):
        try:
            judge_score, rationale = scoring.llm_judge_draft_response(
                result["draft_response"], case["input"].get("subject", ""), case["input"].get("body", "")
            )
            judge_note = {"score": judge_score, "rationale": rationale}
            # blend judge score in: 70% rule-based / 30% judge, since rule checks are the
            # hard requirements and the judge is a softer quality signal
            quality = round(0.7 * quality + 0.3 * judge_score, 3)
        except Exception as e:  # noqa: BLE001
            judge_note = {"error": str(e)}

    return {
        "id": case["id"],
        "description": case["description"],
        "adversarial": case.get("adversarial", False),
        "passed": passed,
        "quality_score": quality,
        "notes": notes,
        "judge": judge_note,
        "elapsed_sec": round(elapsed, 2),
        "error": f"{type(error).__name__}: {error}" if error else None,
    }


def _run_account_brief_case(case: dict[str, Any]) -> dict[str, Any]:
    from src.account_brief import generate_account_brief

    started = time.time()
    result, error, second_result = None, None, None
    try:
        result = generate_account_brief(case["input"]["account_id"])
        if case["checks"].get("determinism_check"):
            second_result = generate_account_brief(case["input"]["account_id"])
    except Exception as e:  # noqa: BLE001
        error = e
    elapsed = time.time() - started

    passed, quality, notes = scoring.score_account_brief(result, error, case["checks"], second_run_result=second_result)

    return {
        "id": case["id"],
        "description": case["description"],
        "adversarial": case.get("adversarial", False),
        "passed": passed,
        "quality_score": quality,
        "notes": notes,
        "judge": None,
        "elapsed_sec": round(elapsed, 2),
        "error": f"{type(error).__name__}: {error}" if error else None,
    }


def run_all(write_report: bool = True) -> dict[str, Any]:
    _install_mock_llm_if_requested()

    triage_results = [_run_triage_case(c) for c in triage_test_cases()]
    brief_results = [_run_account_brief_case(c) for c in account_brief_test_cases()]

    all_results = triage_results + brief_results
    n_pass = sum(1 for r in all_results if r["passed"])
    avg_quality = round(sum(r["quality_score"] for r in all_results) / len(all_results), 3) if all_results else 0.0

    report = {
        "mode": "mock" if MOCK_MODE else "live",
        "llm_judge_enabled": RUN_JUDGE,
        "summary": {
            "total_tests": len(all_results),
            "passed": n_pass,
            "failed": len(all_results) - n_pass,
            "pass_rate": round(n_pass / len(all_results), 3) if all_results else 0.0,
            "avg_quality_score": avg_quality,
        },
        "task_1_triage": triage_results,
        "task_2_account_brief": brief_results,
    }

    if write_report:
        (REPORT_DIR / "eval_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        (REPORT_DIR / "eval_report.md").write_text(_render_markdown(report), encoding="utf-8")
        print(f"Wrote {REPORT_DIR / 'eval_report.json'} and eval_report.md")

    print(json.dumps(report["summary"], indent=2))
    return report


def _render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Eval Report",
        "",
        f"Mode: **{report['mode']}**  |  LLM-as-judge: **{report['llm_judge_enabled']}**",
        "",
        "## Summary",
        "",
        f"- Total tests: {report['summary']['total_tests']}",
        f"- Passed: {report['summary']['passed']}",
        f"- Failed: {report['summary']['failed']}",
        f"- Pass rate: {report['summary']['pass_rate']:.0%}",
        f"- Average quality score: {report['summary']['avg_quality_score']}",
        "",
    ]

    for task_title, results in [
        ("Task 1 — Ticket Triage", report["task_1_triage"]),
        ("Task 2 — Account Brief", report["task_2_account_brief"]),
    ]:
        lines += [f"## {task_title}", "", "| ID | Adversarial | Passed | Quality | Notes |", "|---|---|---|---|---|"]
        for r in results:
            status = "PASS" if r["passed"] else "FAIL"
            adv = "yes" if r["adversarial"] else "no"
            notes = "<br>".join(r["notes"]) if r["notes"] else (r["error"] or "")
            lines.append(f"| `{r['id']}` | {adv} | {status} | {r['quality_score']} | {notes} |")
        lines.append("")

    return "\n".join(lines)


if __name__ == "__main__":
    run_all(write_report=True)
