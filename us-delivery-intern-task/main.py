#!/usr/bin/env python3
"""
Single entry point for the whole project, as required by the submission checklist
("code that does not run from a clean pip install + a single entry-point command"
is an automatic disqualifier — this file is that single entry point).

Usage:
    python main.py triage --file sample_ticket.json
    python main.py triage --text "Our SSO login is broken for new hires, SAML_ASSERTION_EXPIRED"
    python main.py account-brief ACC-3336
    python main.py eval
    python main.py serve            # FastAPI on :8000
    python main.py ui               # Streamlit demo
"""
from __future__ import annotations

import argparse
import json
import sys


def cmd_triage(args: argparse.Namespace) -> None:
    from src.triage import triage_ticket

    if args.file:
        with open(args.file, encoding="utf-8") as f:
            ticket = json.load(f)
    elif args.text:
        ticket = args.text
    else:
        print("Provide --file <path.json> or --text \"<raw ticket text>\"", file=sys.stderr)
        sys.exit(1)

    result = triage_ticket(ticket)
    print(json.dumps(result, indent=2))


def cmd_account_brief(args: argparse.Namespace) -> None:
    from src.account_brief import generate_account_brief

    result = generate_account_brief(args.account_id)
    print(json.dumps(result, indent=2))


def cmd_eval(args: argparse.Namespace) -> None:
    from eval.eval_harness import run_all

    run_all(write_report=True)


def cmd_serve(args: argparse.Namespace) -> None:
    import uvicorn

    uvicorn.run("src.api:app", host="127.0.0.1", port=args.port, reload=args.reload)


def cmd_ui(args: argparse.Namespace) -> None:
    import subprocess

    subprocess.run([sys.executable, "-m", "streamlit", "run", "ui/app.py"])


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Support & TAM Copilot — task runner")
    sub = parser.add_subparsers(dest="command", required=True)

    p_triage = sub.add_parser("triage", help="Run Task 1 on a single ticket")
    p_triage.add_argument("--file", help="Path to a JSON file with subject/body")
    p_triage.add_argument("--text", help="Raw ticket text")
    p_triage.set_defaults(func=cmd_triage)

    p_brief = sub.add_parser("account-brief", help="Run Task 2 for an account")
    p_brief.add_argument("account_id", help="e.g. ACC-3336")
    p_brief.set_defaults(func=cmd_account_brief)

    p_eval = sub.add_parser("eval", help="Run Task 3 eval harness and write eval_report.*")
    p_eval.set_defaults(func=cmd_eval)

    p_serve = sub.add_parser("serve", help="Run the FastAPI server")
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.add_argument("--reload", action="store_true")
    p_serve.set_defaults(func=cmd_serve)

    p_ui = sub.add_parser("ui", help="Run the Streamlit demo")
    p_ui.set_defaults(func=cmd_ui)

    return parser


if __name__ == "__main__":
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)
