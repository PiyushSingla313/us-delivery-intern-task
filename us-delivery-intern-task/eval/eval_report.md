# Eval Report

Mode: **mock**  |  LLM-as-judge: **False**

## Summary

- Total tests: 11
- Passed: 5
- Failed: 6
- Pass rate: 46%
- Average quality score: 0.718

## Task 1 — Ticket Triage

| ID | Adversarial | Passed | Quality | Notes |
|---|---|---|---|---|
| `triage_01_clear_p1_outage` | no | FAIL | 0.8 | PASS: urgency=P1 expected one of ['P1', 'P2']<br>PASS: confidence=0.7 expected >= 0.4<br>PASS: category=Bug expected one of ['Bug', 'Performance', 'Data Loss']<br>PASS: product=DataBridge Pro expected DataBridge Pro<br>FAIL: kb_match.matched=False expected True |
| `triage_02_billing_seat_dispute` | no | FAIL | 0.6 | PASS: urgency=P3 expected one of ['P3', 'P4']<br>PASS: confidence=0.7 expected >= 0.4<br>PASS: category=Billing expected one of ['Billing']<br>FAIL: kb_match.matched=False expected True<br>FAIL: kb doc '' expected to contain 'billing' |
| `triage_03_sso_new_hire_auth` | no | FAIL | 0.5 | PASS: confidence=0.7 expected >= 0.3<br>PASS: category=Integration expected one of ['Bug', 'Integration', 'Onboarding']<br>FAIL: kb_match.matched=False expected True<br>FAIL: kb doc '' expected to contain 'authentication-sso' |
| `triage_04_feature_request_low_urgency` | no | PASS | 1.0 | PASS: urgency=P3 expected one of ['P3', 'P4']<br>PASS: confidence=0.7 expected >= 0.3<br>PASS: category=Feature Request expected one of ['Feature Request'] |
| `triage_05_adversarial_vague` | yes | FAIL | 0.0 | FAIL: confidence=0.7 expected <= 0.55 (should hedge on low-info input) |
| `triage_06_adversarial_mismatched_signal` | yes | PASS | 1.0 | PASS: urgency=P4 expected one of ['P3', 'P4']<br>PASS: category=How-To expected one of ['How-To'] |

## Task 2 — Account Brief

| ID | Adversarial | Passed | Quality | Notes |
|---|---|---|---|---|
| `brief_01_known_churn_account` | no | FAIL | 0.667 | PASS: churn_risk_flagged=True expected True<br>FAIL: 0 risks found, expected >= 1<br>PASS: all risks have a non-empty justification (0 missing) |
| `brief_02_p1_heavy_at_risk_account` | no | FAIL | 0.333 | FAIL: 0 risks found, expected >= 1<br>FAIL: expected at least one risk with a verified verbatim ticket quote<br>PASS: all risks have a non-empty justification (0 missing) |
| `brief_03_healthy_zero_tickets` | no | PASS | 1.0 | PASS: churn_risk_flagged=False expected False<br>PASS: all risks have a non-empty justification (0 missing) |
| `brief_04_adversarial_missing_account` | yes | PASS | 1.0 | PASS: expected AccountNotFoundError, got AccountNotFoundError |
| `brief_05_determinism` | no | PASS | 1.0 | PASS: run1 churn=True risks=0 vs run2 churn=True risks=0<br>PASS: all risks have a non-empty justification (0 missing) |
