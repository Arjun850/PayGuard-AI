import streamlit as st

from backend.audit import get_audit_trail
from backend.display_safety import display_text
from backend.review import ACTIONS, list_cases, record_review


def render_review(navigate):
    st.title("Review & exceptions")
    st.caption("Investigate a submission, record the follow-up and verify a corrected PDF.")
    if st.session_state.pop("review_saved", False):
        st.success("Review action recorded in the invoice audit trail.")
    cases = list_cases()
    if not cases:
        st.info("Invoices that need investigation will appear here after verification.")
        return

    first, second, third = st.columns(3)
    state = first.selectbox("Investigation status", ["Active", "All", "Open", "Awaiting correction", "Rejected", "Reverified"])
    decision = second.selectbox("Payment decision", ["All", "BLOCKED", "ON_HOLD", "MANUAL_REVIEW"])
    codes = sorted({code for case in cases for code in case["exceptions"]})
    code = third.selectbox("Exception type", ["All", *codes])
    rows = [case for case in cases
            if (state == "All" or case["state"] == state or
                (state == "Active" and case["state"] in {"Open", "Awaiting correction"}))
            and (decision == "All" or case["decision"] == decision)
            and (code == "All" or code in case["exceptions"])]
    if not rows:
        st.info("No submissions match these filters.")
        return

    st.dataframe([{
        "Invoice": r["invoice"], "Vendor": r["vendor"], "Decision": r["decision"],
        "Review status": r["state"], "Exceptions": ", ".join(r["exceptions"]), "Run": r["run_id"][:8]
    } for r in rows], hide_index=True, width="stretch")
    index = st.selectbox("Investigate submission", range(len(rows)), format_func=lambda i:
                         display_text(f"{rows[i]['invoice']} · {rows[i]['run_id'][:8]}", 120))
    case = rows[index]
    if "BANK_MISMATCH" in case["exceptions"]:
        st.warning("Verify banking details using an independently established supplier contact.")
    for event in get_audit_trail(case["run_id"]):
        if event["stage"] == "HUMAN_REVIEW":
            st.text(f"{event['created_at']} UTC · {ACTIONS.get(event['action'], 'Review')}")
            st.text(display_text(event["message"]))
    if case["state"] in {"Open", "Awaiting correction"}:
        with st.form("review_" + case["run_id"], clear_on_submit=True):
            action = st.selectbox("Action", list(ACTIONS), format_func=ACTIONS.get)
            note = st.text_area("Investigation note", max_chars=2000,
                                help="Record the evidence and next step. Omit bank numbers and private contact details.")
            st.caption("Shared workspace operator · Correction requests are logged for manual follow-up.")
            submitted = st.form_submit_button("Record action")
        if submitted:
            try:
                record_review(case["run_id"], action, note)
            except ValueError as exc:
                st.text(str(exc))
            else:
                st.session_state["review_saved"] = True
                st.rerun()
    st.button("Verify corrected PDF", on_click=navigate, args=("Process Invoice",))
    st.caption("Upload the corrected document. PayGuard runs every check again and links verified invoice identities.")
