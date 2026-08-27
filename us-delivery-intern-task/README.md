# Support & TAM Copilot

Production-grade-style AI tooling for Technical Support and TAM teams, built on the
provided mock dataset (500 tickets, 50 accounts, product knowledge base).

- **Task 1** — `src/triage.py`: classifies a raw ticket (product, category, urgency),
  grounds it against the knowledge base via a lexical retriever, and drafts a first
  response.
- **Task 2** — `src/account_brief.py`: turns an account ID + its last-90-days tickets
  into a QBR-ready brief with evidence-grounded risk flags.
- **Task 3** — `eval/`: a harness that runs both tasks against rule-based and
  LLM-as-judge checks and writes `eval/eval_report.{json,md}`.
- **Task 4** — design note, below.

---

## Setup

Requires Python 3.11+.

```bash
git clone <this-repo-url>
cd us-delivery-intern-task
pip install -r requirements.txt
cp .env.example .env        # then edit .env and add your ANTHROPIC_API_KEY
```

Everything runs through the single entry point, `main.py`.

## Sample runs

### Task 1 — triage a ticket

```bash
python main.py triage --file sample_ticket.json
# or inline:
python main.py triage --text "SSO login is broken for new hires, SAML_ASSERTION_EXPIRED"
```

Returns JSON with `product`, `category`, `urgency`, `reasoning`, a `kb_match` (doc +
section, or `matched: false` if nothing relevant was found — it will never invent a
citation), `recommended_team`, and a drafted `draft_response` email.

Also available as a REST endpoint:

```bash
python main.py serve
curl -X POST localhost:8000/triage -H "Content-Type: application/json" \
  -d '{"subject": "Pipeline down", "body": "SCHEMA_MISMATCH flooding logs, production, ~80 users, Enterprise plan"}'
```

`POST /triage/stream` demonstrates the streaming bonus (Server-Sent Events; the triage
JSON arrives first, then the draft response streams token-by-token).

### Task 2 — TAM account brief

```bash
python main.py account-brief ACC-7042
```

Returns an `executive_summary`, a list of `risks` (each either grounded in a **verbatim
quote** from a real ticket, with `quote_verified: true/false` set by an automatic
substring check, or grounded in an account-level signal like `usage_trend`/
`escalation_notes`), `talking_points`, and `churn_risk_flagged` + rationale.

REST equivalent: `GET /account-brief/{account_id}`.

### Task 3 — eval harness

```bash
python main.py eval                     # live run against your ANTHROPIC_API_KEY
EVAL_MOCK_LLM=1 python main.py eval      # offline smoke test, no key/cost (see note below)
EVAL_JUDGE=0 python main.py eval         # skip the paid LLM-as-judge calls, rule-checks only
```

Writes `eval/eval_report.json` and `eval/eval_report.md`. 11 test cases total (6 for
Task 1, 5 for Task 2), each with rule-based acceptance criteria; Task 1 cases also get an
optional LLM-as-judge pass on the drafted response's tone/professionalism. Two cases per
task are explicitly adversarial (an almost-empty ticket; urgent-*sounding* language on a
routine how-to; an `account_id` that only exists in `tickets.json`, a documented data
gap, which must raise a clean `AccountNotFoundError` rather than crash).

The `eval_report.*` files committed in this repo were generated with `EVAL_MOCK_LLM=1` —
a tiny keyword-heuristic stand-in for the real model (`eval/mock_llm.py`), used only to
prove the harness runs end-to-end without requiring reviewers to spend API credits. It
scores lower than the real model will (it doesn't do real KB grounding), and that's
expected — regenerate with a real key for a true read on quality:
`ANTHROPIC_API_KEY=... python main.py eval`.

### Bonus — Streamlit demo

```bash
python main.py ui
```

A two-tab UI: paste a ticket and see triage + draft response; pick an account from a
dropdown and see its brief.

### Unit tests (no API key needed)

```bash
python -m pytest tests/ -v
```

Covers the deterministic, non-LLM parts: data loading/joining, the missing-account data
gap, and BM25 retrieval quality (including that `SCHEMA_MISMATCH`-style codes and prose
"schema mismatch" retrieve the same chunks).

---

## Design note (Task 4)

**Failure modes.** (1) *Hallucinated KB citations* — the model could name a plausible but
nonexistent doc path or a real doc that doesn't actually support the ticket. Mitigation:
retrieval is a separate, deterministic step (BM25 over real chunk IDs) that runs before
the LLM call, and a post-hoc guard (`triage._verify_kb_match`) discards any citation whose
doc path isn't one we actually retrieved a chunk from. It doesn't verify semantic
relevance, only existence, so a wrong-but-real citation could still slip through — the
next layer of defense would be a second, cheap classifier pass checking topical overlap.
(2) *Fabricated quotes in account briefs* — the model could paraphrase a ticket and present
it as a direct quote to make a risk look more concrete than it is. Mitigation:
`account_brief._verify_quotes` checks every claimed quote is a real case-insensitive
substring of the cited ticket, and flags `quote_verified: false` rather than silently
trusting it — a human reviewer sees the flag before it reaches a customer-facing QBR deck.
(3) *Miscalibrated urgency under noisy language* — support tickets routinely use "urgent"
for non-urgent asks (see `triage_06` in the eval set). Mitigation: the prompt explicitly
instructs the model to weight concrete impact signals (user counts, "production", absence
of workaround) over emotive language, and the eval harness has a dedicated adversarial
case for this; in production I'd track false-P1 rate against agent-assigned ground truth
and retrain the prompt (a new versioned variant) if it drifts.

**Latency vs quality.** The concrete trade-off: KB retrieval uses a pure-Python BM25
lexical index instead of embeddings. This means zero network calls and near-instant
retrieval, at the cost of missing paraphrased matches (a ticket saying "sync keeps
breaking" won't lexically match a doc about "conflict resolution" unless shared terms
exist). This KB happens to be error-code- and product-name-heavy, where lexical overlap
is unusually strong, so the trade-off is favorable here — but it's a real limitation.
If latency were the hard constraint I'd go further: cache triage results for
near-duplicate tickets (many enterprise tickets from the same account restate the same
issue), and switch the draft-response generation from a second full LLM call to a
template filled from the already-computed structured triage fields, cutting a full
model round-trip per ticket.

**Data sensitivity.** Ticket bodies and account contacts contain PII (names, emails,
implicitly company-confidential operational details). This design sends that data to
the Anthropic API as part of the prompt — the same trust boundary as sending it to any
third-party model provider — so `.env` (holding the API key) is gitignored and never
logged, `.env.example` ships with a placeholder key only, and prompts avoid asking the
model to *echo back* PII it wasn't given a reason to touch (e.g., the draft-response
prompt explicitly forbids leaking internal team names or raw file paths outward). For a
stricter environment, the next step would be a PII-redaction pass (masking emails/names
before they reach the API and rehydrating them in the structured response client-side),
or routing through Anthropic's Enterprise data-handling terms / a Bedrock or Vertex
deployment with the org's own data-retention agreement instead of the direct consumer API.

**Scaling to 10x ticket volume.** The first thing to break is API rate limits and cost —
each ticket currently costs two sequential LLM calls (classify, then draft); at 5,000
tickets/day that's meaningful spend and, if run synchronously, meaningful wall-clock
time. The fix is to batch triage as an async queue (Anthropic's Batch API for the
non-urgent tail, live calls reserved for P1/P2-looking tickets) and cache/parallelize KB
retrieval, which is already cheap. Second to break: the in-memory BM25 index rebuilds
from disk on cold start and holds everything in a Python list — fine for this ~80-chunk
KB, but a real KB with thousands of docs would need a proper index (SQLite FTS5 or a
vector store) and incremental updates instead of a full rebuild per process start.

---

## Repo structure

```
├── main.py                  # single CLI entry point
├── data/                    # tickets.json, accounts.json (provided mock data)
├── knowledge-base/          # provided KB docs
├── src/
│   ├── config.py            # env-driven settings
│   ├── data_loader.py       # tickets/accounts loading + joining
│   ├── retrieval.py         # BM25 KB retrieval (no embeddings, no network call)
│   ├── llm_client.py        # Anthropic wrapper, forced structured output, streaming
│   ├── triage.py            # Task 1 pipeline
│   ├── account_brief.py     # Task 2 pipeline
│   ├── api.py                # FastAPI endpoints
│   └── prompts/              # versioned prompts (PROMPT_VERSION + changelog per file)
├── eval/
│   ├── test_cases.py         # 11 test cases, 2 adversarial per task
│   ├── scoring.py            # rule-based + LLM-as-judge scoring
│   ├── mock_llm.py           # offline smoke-test stand-in (EVAL_MOCK_LLM=1)
│   ├── eval_harness.py       # orchestration + report writer
│   └── eval_report.{json,md} # committed report (mock mode — see Task 3 section above)
├── ui/app.py                 # bonus Streamlit demo
├── tests/                    # unit tests for non-LLM components
└── .github/workflows/eval.yml # bonus CI: pytest + mock-mode eval on every push
```

## Automatic-disqualifier checklist (self-check)

- No API key or credential is committed — `.env` is gitignored, `.env.example` has a
  placeholder only.
- `pip install -r requirements.txt` + `python main.py <command>` is the only setup/run
  path required.
- All mock data is used exclusively; no external/live data sources are called anywhere
  in the pipeline (only the Anthropic API for inference, and only when you provide a key).
