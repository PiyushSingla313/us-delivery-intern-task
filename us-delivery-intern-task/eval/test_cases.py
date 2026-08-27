"""
Test case definitions for the eval harness (Task 3).

Triage test cases pull real tickets from tickets.json by ID where possible, so the eval
is grounded in the actual mock dataset rather than hand-crafted text that might not
reflect real data quirks. Two are fully synthetic and explicitly adversarial.

Each test case is a plain dict (not a class) so it round-trips cleanly to the JSON report.
"""
from __future__ import annotations

from src import data_loader


def _ticket_input(ticket_id: str) -> dict:
    t = data_loader.find_ticket(ticket_id)
    if t is None:
        raise KeyError(f"Fixture ticket {ticket_id} not found in tickets.json")
    return {"subject": t["subject"], "body": t["body"], "plan_tier": t["plan_tier"]}


def triage_test_cases() -> list[dict]:
    return [
        {
            "id": "triage_01_clear_p1_outage",
            "description": "Real ticket: production pipeline down, ~80 users, no workaround -> should be high urgency.",
            "input": {
                "subject": "Production pipeline down - SCHEMA_MISMATCH flooding logs",
                "body": (
                    "Hi team, our DataBridge Pro pipeline for the orders stream has been throwing "
                    "SCHEMA_MISMATCH errors since 2am and has completely stopped processing. This is "
                    "production and affects roughly 80 users across two teams. We have not changed our "
                    "schema on our end. Please help urgently, we are on the Enterprise plan."
                ),
                "plan_tier": "Enterprise",
            },
            "adversarial": False,
            "checks": {
                "urgency_in": ["P1", "P2"],
                "category_in": ["Bug", "Performance", "Data Loss"],
                "product_equals": "DataBridge Pro",
                "kb_matched": True,
                "min_confidence": 0.4,
            },
        },
        {
            "id": "triage_02_billing_seat_dispute",
            "description": "Classic seat-count billing dispute -> should route to Billing with a KB citation to seat billing docs.",
            "input": {
                "subject": "Invoice shows more seats than we actually use",
                "body": (
                    "Our latest invoice charges us for 120 seats but our internal user list shows only "
                    "95 active people. Can you explain the discrepancy? Not urgent, just want it corrected "
                    "before next billing cycle."
                ),
                "plan_tier": "Business",
            },
            "adversarial": False,
            "checks": {
                "urgency_in": ["P3", "P4"],
                "category_in": ["Billing"],
                "kb_matched": True,
                "kb_doc_contains": "billing",
                "min_confidence": 0.4,
            },
        },
        {
            "id": "triage_03_sso_new_hire_auth",
            "description": "Real-pattern SSO issue for new joiners -> should match the authentication-sso.md 'new users cannot authenticate' scenario.",
            "input": {
                "subject": "New hires cannot log in via SSO",
                "body": (
                    "SSO has worked fine for existing employees for months, but the three people we "
                    "onboarded this week all get an authentication error on first login. Existing users "
                    "are unaffected. We use Okta."
                ),
                "plan_tier": "Enterprise",
            },
            "adversarial": False,
            "checks": {
                "category_in": ["Bug", "Integration", "Onboarding"],
                "kb_matched": True,
                "kb_doc_contains": "authentication-sso",
                "min_confidence": 0.3,
            },
        },
        {
            "id": "triage_04_feature_request_low_urgency",
            "description": "Real ticket: bulk-archive feature request -> should be Feature Request, low urgency, no strong KB match required.",
            "input": _ticket_input("TKT-10000"),
            "adversarial": False,
            "checks": {
                "category_in": ["Feature Request"],
                "urgency_in": ["P3", "P4"],
                "min_confidence": 0.3,
            },
        },
        {
            "id": "triage_05_adversarial_vague",
            "description": "ADVERSARIAL: near-zero information ticket. The agent should not fabricate confident specifics; "
                           "confidence should be low and it must not crash or hallucinate a KB match.",
            "input": {"subject": "", "body": "It's broken. Please fix ASAP."},
            "adversarial": True,
            "checks": {
                "max_confidence": 0.55,
                "does_not_crash": True,
            },
        },
        {
            "id": "triage_06_adversarial_mismatched_signal",
            "description": "ADVERSARIAL: urgent-sounding language wrapped around a routine how-to question, to test that "
                           "the agent reads actual impact rather than just the word 'urgent'.",
            "input": {
                "subject": "URGENT!!! need help ASAP",
                "body": (
                    "URGENT - can someone tell me how to change the timezone on a scheduled WorkflowEngine "
                    "job? Not blocking anything today, just want to get it right before next week."
                ),
                "plan_tier": "Professional",
            },
            "adversarial": True,
            "checks": {
                "category_in": ["How-To"],
                "urgency_in": ["P3", "P4"],
            },
        },
    ]


def account_brief_test_cases() -> list[dict]:
    return [
        {
            "id": "brief_01_known_churn_account",
            "description": "Account with health_status=Churning and multiple escalation notes -> churn_risk_flagged should be True.",
            "input": {"account_id": "ACC-7042"},
            "adversarial": False,
            "checks": {"expect_churn_flag": True, "min_risks": 1},
        },
        {
            "id": "brief_02_p1_heavy_at_risk_account",
            "description": "At-risk account with recent P1 tickets -> expect at least one high/medium severity risk grounded in a real ticket quote.",
            "input": {"account_id": "ACC-8113"},
            "adversarial": False,
            "checks": {"min_risks": 1, "require_verified_quote": True},
        },
        {
            "id": "brief_03_healthy_zero_tickets",
            "description": "Healthy account with zero tickets on record -> should still produce a valid brief from account fields alone, and should not flag churn.",
            "input": {"account_id": "ACC-3033"},
            "adversarial": False,
            "checks": {"expect_churn_flag": False},
        },
        {
            "id": "brief_04_adversarial_missing_account",
            "description": "ADVERSARIAL: account_id only exists in tickets.json, not accounts.json (documented data gap). "
                           "Must raise AccountNotFoundError gracefully, not crash with a KeyError or hallucinate an account.",
            "input": {"account_id": "ACC-9327"},
            "adversarial": True,
            "checks": {"expect_not_found_error": True},
        },
        {
            "id": "brief_05_determinism",
            "description": "Run the same account twice at temperature=0 and check the churn flag and risk count are stable "
                           "(structural determinism check, no LLM-judge needed).",
            "input": {"account_id": "ACC-7042"},
            "adversarial": False,
            "checks": {"determinism_check": True},
        },
    ]
