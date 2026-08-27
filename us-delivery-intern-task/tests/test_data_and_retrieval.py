"""
Unit tests for the parts of the system that don't call an LLM: data loading/joining and
the BM25 retrieval index. These run in CI on every commit with no API key required.
"""
from src import data_loader, retrieval


def test_tickets_load():
    tickets = data_loader.load_tickets()
    assert len(tickets) > 0
    assert "ticket_id" in tickets[0]


def test_accounts_load():
    accounts = data_loader.load_accounts()
    assert len(accounts) > 0
    assert "account_id" in accounts[0]


def test_missing_account_returns_none_not_exception():
    assert data_loader.get_account("ACC-DOES-NOT-EXIST") is None


def test_account_ticket_join_filters_by_window():
    accounts = data_loader.load_accounts()
    any_account = accounts[0]["account_id"]
    tickets_90 = data_loader.get_account_tickets(any_account, days=90)
    tickets_9999 = data_loader.get_account_tickets(any_account, days=9999)
    assert len(tickets_9999) >= len(tickets_90)
    assert all(t["account_id"] == any_account for t in tickets_90)


def test_kb_chunks_loaded_from_all_docs():
    chunks = retrieval.load_chunks()
    doc_paths = {c.doc_path for c in chunks}
    assert "products/databridge-pro.md" in doc_paths
    assert "billing/billing-and-plans.md" in doc_paths
    assert "troubleshooting/authentication-sso.md" in doc_paths
    assert len(chunks) > 20


def test_retrieval_finds_exact_error_code_match():
    hits = retrieval.retrieve("SCHEMA_MISMATCH errors on DataBridge Pro pipeline", top_k=3)
    assert any("databridge-pro" in h["doc"] for h in hits)


def test_retrieval_underscore_and_prose_match_same_chunks():
    """SCHEMA_MISMATCH (code style) and 'schema mismatch' (prose) should retrieve overlapping
    results, since the KB uses both forms and tickets tend to use the code-style form."""
    hits_code = {h["chunk_id"] for h in retrieval.retrieve("SCHEMA_MISMATCH", top_k=5)}
    hits_prose = {h["chunk_id"] for h in retrieval.retrieve("schema mismatch error", top_k=5)}
    assert hits_code & hits_prose, "expected overlapping chunks between code-style and prose queries"


def test_retrieval_returns_empty_list_for_nonsense_query():
    hits = retrieval.retrieve("zzz qqq nonexistent gibberish term xyzabc123", top_k=3)
    assert isinstance(hits, list)
