"""
Bonus — thin Streamlit UI a non-technical support agent or TAM could actually use.

Run: python main.py ui   (or: streamlit run ui/app.py)
"""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import data_loader  # noqa: E402

st.set_page_config(page_title="Support & TAM Copilot", page_icon="🛠️", layout="wide")

st.title("🛠️ Support & TAM Copilot")
st.caption("Internal demo — ticket triage for Support, account briefs for TAMs.")

tab_triage, tab_brief = st.tabs(["🎫 Ticket Triage", "📋 Account Brief"])

with tab_triage:
    st.subheader("Triage a support ticket")
    with st.form("triage_form"):
        col1, col2 = st.columns([2, 1])
        with col1:
            subject = st.text_input("Subject", placeholder="e.g. Production pipeline down")
            body = st.text_area("Body", height=180, placeholder="Paste the customer's message here...")
        with col2:
            plan_tier = st.selectbox("Plan tier (optional)", ["", "Starter", "Professional", "Business", "Enterprise"])
        submitted = st.form_submit_button("Triage ticket", type="primary")

    if submitted:
        if not body.strip():
            st.error("Please enter a ticket body.")
        else:
            from src.triage import triage_ticket

            payload = {"subject": subject, "body": body}
            if plan_tier:
                payload["plan_tier"] = plan_tier

            with st.spinner("Classifying and drafting a response..."):
                try:
                    result = triage_ticket(payload)
                except Exception as e:  # noqa: BLE001
                    st.error(f"Triage failed: {e}")
                    result = None

            if result:
                t = result["triage"]
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Product", t["product"])
                c2.metric("Category", t["category"])
                c3.metric("Urgency", t["urgency"])
                c4.metric("Confidence", f"{t['confidence']:.0%}")

                st.markdown(f"**Recommended team:** {t['recommended_team']}")
                st.markdown(f"**Reasoning:** {t['reasoning']}")

                if t["kb_match"]["matched"]:
                    st.success(f"KB match: `{t['kb_match']['doc']}` → {t['kb_match']['section']}\n\n{t['kb_match']['why']}")
                else:
                    st.info("No confident knowledge-base match found.")

                st.markdown("**Drafted first response:**")
                st.text_area("draft", value=result.get("draft_response", ""), height=180, label_visibility="collapsed")

                with st.expander("Retrieved KB candidates (debug)"):
                    st.json(result["retrieved_kb_candidates"])

with tab_brief:
    st.subheader("Generate a TAM account brief")
    accounts = data_loader.load_accounts()
    options = {f"{a['account_id']} — {a['company']}": a["account_id"] for a in accounts}
    choice = st.selectbox("Account", list(options.keys()))

    if st.button("Generate brief", type="primary"):
        from src.account_brief import AccountNotFoundError, generate_account_brief

        with st.spinner("Pulling account data and ticket history..."):
            try:
                result = generate_account_brief(options[choice])
            except AccountNotFoundError as e:
                st.error(str(e))
                result = None

        if result:
            b = result["brief"]
            acc = result["account_snapshot"]

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Health", acc["health_status"])
            c2.metric("ARR", f"${acc['arr_usd']:,}")
            c3.metric("Seats", f"{acc['seats_active']}/{acc['seats_licensed']}")
            c4.metric("Churn risk", "⚠️ Flagged" if b["churn_risk_flagged"] else "OK")

            st.markdown("### Executive summary")
            st.write(b["executive_summary"])

            st.markdown("### Risks & flagged issues")
            for r in b["risks"]:
                badge = {"high": "🔴", "medium": "🟠", "low": "🟡"}.get(r["severity"], "⚪")
                st.markdown(f"{badge} **{r['title']}** ({r['severity']})")
                st.caption(r["justification"])
                if r.get("quote"):
                    verified = "✅ verified" if r.get("quote_verified") else "⚠️ unverified"
                    st.markdown(f"> \"{r['quote']}\" — *{r['source_ticket_id']}, {verified}*")

            st.markdown("### Recommended talking points")
            for tp in b["talking_points"]:
                st.markdown(f"- {tp}")

            st.caption(f"Churn rationale: {b['churn_risk_rationale']}")
            with st.expander("Raw account snapshot (debug)"):
                st.json(acc)
