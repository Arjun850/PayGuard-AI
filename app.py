import os
import json
import base64
import hashlib

from backend.financial import to_decimal, from_paise
from pathlib import Path
from collections import Counter

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from html import escape

from dotenv import load_dotenv

from backend.display_safety import csv_cell, display_text, masked_report, safe_filename
from backend.document_reader import DocumentError, inspect_pages, open_invoice_document, render_page
from ui.style import WORKSPACE_CSS

from backend.config import (
    DEMO_MODE,
    PUBLIC_DEMO_ACCESS,
    DEMO_RESET_ENABLED,
    MAX_UPLOAD_MB,
)
from backend.demo_reset import (
    reset_demo_data,
    DemoResetError,
)
from backend.startup import initialize_application
from backend.recovery import recover_interrupted_runs
from backend.pipeline import (
    process_invoice,
    get_processing_history
)
from backend.audit import get_audit_trail


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

load_dotenv()

st.set_page_config(
    page_title="PayGuard AI",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="auto"
)

from backend.access_control import (
    ACCESS_GATE,
    valid_secret,
    session_token,
    session_authorized,
)


st.html(WORKSPACE_CSS)


def navigate(page):
    st.session_state["workspace_page"] = page


def sign_out():
    st.session_state.clear()


@st.fragment(run_every=1)
def render_lockout_countdown():

    remaining, duration = ACCESS_GATE.lockout_snapshot()

    if remaining <= 0:
        st.rerun()

    minutes, seconds = divmod(remaining, 60)

    st.warning(
        "Too many incorrect attempts. "
        "Application access temporarily locked."
    )

    st.metric(
        "Try again in",
        f"{minutes:02d}:{seconds:02d}"
    )


    elapsed = max(
        0.0,
        min(1.0, 1 - remaining / duration)
    )

    st.progress(elapsed)

    st.caption(
        "The login form will automatically return "
        "when the security lockout expires."
    )


public_demo = DEMO_MODE and PUBLIC_DEMO_ACCESS


def require_application_access():
    if public_demo:
        st.session_state.pop("access_token", None)
        return

    secret = os.getenv("ACCESS_PASSCODE", "")

    if not valid_secret(secret):

        st.error(
            "Application access is not configured. "
            "Please contact the administrator."
        )

        st.stop()

    if session_authorized(
        st.session_state.get("access_token"),
        secret,
    ):
        return

    if "access_token" in st.session_state:
        sign_out()

    st.title("PayGuard AI")

    st.caption(
        "Intelligent Accounts Payable Verification"
    )

    st.subheader("Sign in to your AP workspace")

    remaining = ACCESS_GATE.remaining_lockout()

    if remaining:

        render_lockout_countdown()

        st.stop()

    with st.form(
        "application_access",
        width=480,
        clear_on_submit=True,
    ):

        supplied = st.text_input(
            "Access Passcode",
            type="password",
        )

        submitted = st.form_submit_button(
            "Unlock Application",
            type="primary",
        )

    if submitted:

        outcome = ACCESS_GATE.authenticate(
            supplied,
            secret,
        )

        if outcome == "AUTHORIZED":

            st.session_state["access_token"] = (
                session_token(secret)
            )

            st.rerun()

        elif outcome == "LOCKED":

            st.rerun()

        else:

            st.error("Invalid access passcode.")

    st.caption(
        "Authorized demonstration access only."
    )

    st.stop()


require_application_access()


@st.cache_resource(show_spinner=False)
def initialize_app(demo_mode):
    return initialize_application(demo_mode, recover=False)


try:
    startup_result = initialize_app(DEMO_MODE)
    recovery_result = recover_interrupted_runs()
except Exception:
    st.error(
        "Database initialization failed. "
        "Please contact the application administrator."
    )
    st.stop()

if recovery_result.get("recovered_count", 0):
    st.warning(
        f"{recovery_result['recovered_count']} interrupted "
        "processing run(s) recovered. Review invoice history."
    )






DECISION_COLORS = {
    "PAYMENT_READY": "#22C55E",
    "MANUAL_REVIEW": "#EAB308",
    "ON_HOLD": "#F97316",
    "BLOCKED": "#EF4444",
    "UNKNOWN": "#94A3B8"
}


# --------------------------------------------------
# CUSTOM STYLING
# --------------------------------------------------




# --------------------------------------------------
# HELPER FUNCTIONS
# --------------------------------------------------

def format_money(value, currency="INR"):

    try:
        currency = currency or "INR"

        prefix = (
            "₹" if currency == "INR"
            else currency + " "
        )

        return f"{prefix}{to_decimal(value):,.2f}"

    except (ValueError, TypeError):
        return "Not available"


def show_decision(decision):

    if decision == "PAYMENT_READY":

        st.success(
            "PAYMENT READY — Eligible for standard approval"
        )

    elif decision == "BLOCKED":

        st.error(
            "PAYMENT BLOCKED — Critical financial risk"
        )

    elif decision == "ON_HOLD":

        st.warning(
            "PAYMENT ON HOLD — Investigation required"
        )

    elif decision == "MANUAL_REVIEW":

        st.warning(
            "MANUAL REVIEW — Human verification required"
        )

    else:

        st.warning(
            "UNKNOWN DECISION — Do not proceed with payment"
        )


def risk_gauge(score):

    score = max(0, min(100, score or 0))

    figure = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=score,
            number={"suffix": "/100"},
            title={"text": "Financial Risk Score"},
            gauge={
                "axis": {"range": [0, 100]},
                "bar": {"color": "#38BDF8"},
                "bgcolor": "#172235",
                "steps": [
                    {
                        "range": [0, 20],
                        "color": "#166534"
                    },
                    {
                        "range": [20, 50],
                        "color": "#854D0E"
                    },
                    {
                        "range": [50, 80],
                        "color": "#9A3412"
                    },
                    {
                        "range": [80, 100],
                        "color": "#991B1B"
                    }
                ]
            }
        )
    )

    figure.update_layout(
        height=300,
        paper_bgcolor="rgba(0,0,0,0)",
        font={"color": "#F1F5F9"},
        margin=dict(l=35, r=35, t=70, b=20)
    )

    return figure


def get_history_rows(history):

    rows = []

    for record in history:

        result = record.get("result") or {}
        invoice = result.get("invoice") or {}
        risk = result.get("risk") or {}

        rows.append({
            "Run ID": record["run_id"],
            "Filename": record["filename"],
            "Mode": result.get("processing_mode", "Historical run"),
            "Invoice Number": (
                invoice.get("invoice_number") or "N/A"
            ),
            "Vendor": (
                invoice.get("vendor_name") or "N/A"
            ),
            "Amount": invoice.get("total_amount"),
            "Currency": invoice.get("currency") or "INR",
            "Risk Score": risk.get("risk_score"),
            "Decision": result.get("decision", "UNKNOWN"),
            "Status": record["status"],
            "Processing Time (ms)": record.get(
                "processing_time_ms"
            ),
            "Date": record.get("started_at")
        })

    return pd.DataFrame(rows)


def render_plain_text(*values):
    st.text(display_text(" ".join(str(value) for value in values)))


def render_plain_warning(*values):
    render_plain_text("⚠ Warning:", *values)


def render_plain_error(*values):
    render_plain_text("❌ Error:", *values)


def render_plain_success(*values):
    render_plain_text("✅ Passed:", *values)


def render_audit_trail(trail):

    if not trail:
        st.info("No audit records available.")
        return

    for event in trail:

        status = event.get("status", "UNKNOWN")

        if status in [
            "SUCCESS",
            "PASSED",
            "MATCHED",
            "CLEAR",
            "PAYMENT_READY"
        ]:
            icon = "✅"

        elif status in [
            "FAILED",
            "BLOCKED",
            "DUPLICATE"
        ]:
            icon = "🔴"

        else:
            icon = "🟡"

        with st.expander(
            f"{icon} {event['stage']} — {status}"
        ):

            render_plain_text(event["message"])

            render_plain_text(
                f"Action: {event['action']}"
            )

            render_plain_text(
                f"Timestamp (UTC): {event['created_at']}"
            )

            if event.get("evidence"):
                st.json(event["evidence"])


def private_download(label, data, file_name, mime, **_):
    # The authorized session carries the bytes. Streamlit's shared media store
    # never receives private reports or drafts.
    payload = base64.b64encode(data.encode("utf-8")).decode("ascii")
    link = (f'<a download="{escape(file_name, quote=True)}" '
            f'href="data:{mime};base64,{payload}" '
            'style="font:16px sans-serif;color:#56cfb2">'
            f'{escape(label)}</a>')
    st.iframe(link, height=40, alt=label)


def download_report(result):

    invoice = result.get("invoice") or {}

    invoice_number = (
        invoice.get("invoice_number") or "report"
    )

    safe_number = "".join(
        character if character.isalnum()
        or character in "-_"
        else "_"
        for character in str(invoice_number)[:80]
    )

    private_download(
        label="Download Verification Report (JSON)",
        data=json.dumps(
            result,
            indent=4,
            default=str
        ),
        file_name=f"PayGuard_{safe_number}.json",
        mime="application/json",
        width="stretch"
    )


# --------------------------------------------------
# VERIFICATION REPORT
# --------------------------------------------------

def render_extraction_evidence(result):

    invoice = result.get("invoice") or {}

    if not invoice.get("extraction_method"):
        return

    grounding = invoice.get("grounding") or {}
    metadata = invoice.get("document_metadata") or {}

    with st.expander("Document Extraction & Verification"):

        col1, col2, col3 = st.columns(3)

        col1.metric(
            "Extraction Method",
            invoice["extraction_method"],
        )

        col2.metric(
            "Document Pages",
            metadata.get("page_count", 0),
        )

        col3.metric(
            "Visual Pages",
            metadata.get("visual_pages", 0),
        )

        status = grounding.get("status", "UNAVAILABLE")

        if status == "TEXT_MATCH":

            st.success(
                "Invoice number, total amount and bank account "
                "matched labeled document text."
            )

            st.caption(
                "Text matching does not establish document authenticity "
                "or verify every extracted field."
            )

        elif status == "VISION_UNVERIFIED":

            st.warning(
                "Scanned invoice: independent textual verification "
                "is unavailable. Human review is required. A bank mismatch or duplicate can also block registration."
            )

        else:

            st.warning(
                "Extraction could not be independently verified. "
                "Human review is required."
            )

        checks = {**(grounding.get("checks") or {}), **(grounding.get("source_checks") or {})}

        if checks:

            st.dataframe(
                [
                    {
                        "Field": field.replace("_", " ").title(),
                        "Verification": value,
                    }
                    for field, value in checks.items()
                ],
                hide_index=True,
                width="stretch",
            )

        st.write(
            "**Extraction decision floor:**",
            grounding.get("decision_floor", "UNAVAILABLE"),
        )

        source = invoice.get("financial_source_evidence") or {}

        if source:

            st.markdown("#### Financial Source Verification")

            st.caption(
                "Tax-inclusive invoices require explicitly reported "
                "financial values. Unsupported inferred values are removed."
            )

            rows = []

            for field, evidence in source.get("fields", {}).items():

                rows.append({
                    "Field": field.replace("_", " ").title(),
                    "AI Extracted Value": str(
                        evidence.get("original_extracted_value")
                    ),
                    "Source Status": evidence.get("status"),
                    "Reported Values": ", ".join(
                        evidence.get("reported_values", [])
                    ) or "Not reported",
                })

            if rows:

                st.dataframe(
                    rows,
                    hide_index=True,
                    width="stretch",
                )


def render_ai_execution(result):

    render_extraction_evidence(result)

    sources = [
        (
            "Invoice Extraction",
            (result.get("invoice") or {}).get(
                "ai_metadata", {}
            ),
        ),
        (
            "Exception Resolution",
            (result.get("resolution") or {}).get(
                "ai_metadata", {}
            ),
        ),
        (
            "AI Processing Failure",
            result.get("ai_failure", {}),
        ),
    ]

    with st.expander("AI Execution & Reliability"):

        if not any(metadata for _, metadata in sources):
            st.info(
                "AI execution metadata is unavailable "
                "for this processing run."
            )
            return

        for label, metadata in sources:

            if not metadata:
                continue

            st.markdown(f"**{label}**")

            if metadata.get("status") == "LOCAL_REHEARSAL":
                st.info("Local sample extraction · zero provider requests.")
                render_plain_text("Field source", metadata.get("field_source", "Packaged sample"))
                continue

            if metadata.get("status") == "AI_UNAVAILABLE":
                st.error(
                    "AI service unavailable. "
                    "Financial safety policy remains active."
                )

            elif metadata.get("status") == "INVALID_AI_RESOLUTION":
                st.warning(
                    "Invalid AI resolution. "
                    "Rule-based recommendations applied."
                )

            elif metadata.get("fallback_used"):
                st.warning(
                    "Automatic fallback model activated."
                )

            else:
                st.success("AI request completed.")

            col1, col2 = st.columns(2)

            with col1:
                st.metric(
                    "Model used",
                    metadata.get("model_used", "N/A"),
                )

            with col2:
                st.metric(
                    "API attempts",
                    metadata.get("attempt_count", 0),
                )

            attempts = metadata.get("attempts", [])

            if attempts:
                rows = []

                for index, attempt in enumerate(
                    attempts, start=1
                ):
                    rows.append({
                        "Attempt": index,
                        "Model": attempt.get("model"),
                        "Status": attempt.get("status"),
                        "Reason": attempt.get("reason", "-"),
                        "Duration (ms)": attempt.get(
                            "elapsed_ms", 0
                        ),
                    })

                st.dataframe(
                    pd.DataFrame(rows),
                    hide_index=True,
                    width="stretch",
                )

            st.divider()

        st.caption(
            "AI extracts and explains. "
            "Deterministic financial rules control "
            "payment decisions."
        )


def render_stage_timings(result):

    render_ai_execution(result)


    timings = result.get("stage_timings") or {}

    with st.expander("Processing Performance"):

        if not timings:
            st.info(
                "Stage timings are unavailable for this "
                "historical processing run."
            )
            return

        rows = []

        for stage, detail in timings.items():

            rows.append({
                "Stage": stage.replace("_", " ").title(),
                "Status": detail.get("status", "UNKNOWN"),
                "Duration (ms)": detail.get("elapsed_ms", 0),
                "Duration (s)": round(
                    detail.get("elapsed_ms", 0) / 1000, 3
                ),
            })

        st.dataframe(
            pd.DataFrame(rows),
            hide_index=True,
            width="stretch",
        )

        total = result.get("processing_time_ms")

        if total is not None:
            st.metric(
                "Total processing time",
                f"{total / 1000:.3f}s",
            )

        st.caption(
            "Measured backend execution timings. "
            "Final database commit and UI rendering overhead "
            "may not be included in individual stage timings."
        )


def render_financial_exposure(history):

    from backend.exposure import calculate_exposure

    exposure = calculate_exposure(history)

    st.subheader("Financial Exposure Overview")

    st.caption(
        "Deduplicated reported invoice amounts within the available "
        "processing history. These are payment recommendations, "
        "not actual cash flows, confirmed liabilities or realized savings."
    )

    currencies = exposure["currencies"]

    if not currencies:

        st.info(
            "No valid invoice amounts available for financial exposure."
        )

        excluded = exposure["excluded"]

        if excluded["invalid_amount_or_currency"]:
            st.warning(
                "Some invoice amounts could not be measured."
            )

        return

    for currency, summary in sorted(currencies.items()):

        st.markdown(f"#### {currency} Exposure")

        amounts = summary["decision_amounts_paise"]
        counts = summary["decision_counts"]

        def money(paise):

            whole, fraction = divmod(paise, 100)

            symbol = "₹" if currency == "INR" else currency + " "

            return f"{symbol}{whole:,}.{fraction:02d}"

        col1, col2, col3, col4 = st.columns(4)

        col1.metric(
            "Payment Ready",
            money(amounts["PAYMENT_READY"]),
        )

        col2.metric(
            "Blocked Exposure",
            money(amounts["BLOCKED"]),
        )

        col3.metric(
            "Manual Review",
            money(amounts["MANUAL_REVIEW"]),
        )

        col4.metric(
            "On Hold",
            money(amounts["ON_HOLD"]),
        )

        chart_data = pd.DataFrame([
            {
                "Decision": decision,
                "Amount": amount / 100,
                "Invoices": counts[decision],
            }
            for decision, amount in amounts.items()
        ])

        figure = px.bar(
            chart_data,
            x="Decision",
            y="Amount",
            color="Decision",
            color_discrete_map=DECISION_COLORS,
            hover_data=["Invoices"],
            text_auto=".3s",
        )

        figure.update_layout(
            template="plotly_dark",
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            height=330,
            showlegend=False,
            yaxis_title=f"Reported Amount ({currency})",
        )

        st.plotly_chart(
            figure,
            width="stretch",
        )

        st.markdown("**Additional Exposure Indicators**")

        a, b, c = st.columns(3)

        a.metric(
            "Confirmed Duplicate Attempts",
            money(summary[
                "confirmed_duplicate_exposure_paise"
            ]),
        )

        b.metric(
            "Potential Duplicate Exposure",
            money(summary[
                "potential_duplicate_exposure_paise"
            ]),
        )

        c.metric(
            "Invoiced Value Above Available Received Quantity",
            money(summary[
                "unreceived_goods_value_paise"
            ]),
        )

        st.caption(
            "Confirmed duplicate attempts are excluded from the main "
            "decision totals. Potential duplicate exposure is a subset "
            "of those totals. Unreceived goods are valued before tax "
            "using available three-way matching evidence. "
            "These indicators must not be added together."
        )

    with st.expander("Financial Exposure Methodology"):

        st.write(
            "Registered invoices take priority over repeated "
            "unregistered submissions. Otherwise the latest "
            "eligible submission for an invoice identity is used."
        )

        st.caption(
            "Unverified vendor identities may be grouped by file hash. "
            "Different files from an unknown vendor may therefore "
            "represent the same underlying invoice. Historical "
            "records without sufficient evidence are excluded."
        )

        st.dataframe(
            [
                {
                    "Exclusion Reason": key.replace("_", " ").title(),
                    "Records": value,
                }
                for key, value in exposure["excluded"].items()
            ],
            hide_index=True,
            width="stretch",
        )

        st.caption(
            "Coverage: latest "
            + str(exposure["history_records"])
            + " available processing records."
        )


def render_modified_duplicate_evidence(result):

    duplicate = (
        result.get("duplicate")
        or result.get("duplicate_detection")
        or {}
    )

    matches = [
        match
        for match in duplicate.get("matches", [])
        if match.get("type") == "MODIFIED_INVOICE"
    ]

    if not matches:
        return

    st.markdown("### Modified Duplicate Detection")

    st.warning(
        "Potential duplicate identified. Similar invoices "
        "require human verification before payment."
    )

    for match_index, match in enumerate(matches, 1):

        evidence = match.get("evidence") or {}

        with st.expander(
            f"Similar invoice {match_index}",
            expanded=True,
        ):

            col1, col2 = st.columns(2)

            col1.metric(
                "Description Similarity",
                f"{evidence.get('description_similarity', 0)}/100",
            )

            currency = (
                result.get("invoice") or {}
            ).get("currency", "INR")

            col2.metric(
                "Amount Difference",
                format_money(
                    from_paise(evidence.get("amount_difference_paise", 0)),
                    currency,
                ),
            )

            st.dataframe(
                [
                    {
                        "Field": "Invoice Number",
                        "Previous Invoice": match.get(
                            "existing_invoice_number"
                        ),
                        "Current Invoice": (
                            result.get("invoice") or {}
                        ).get("invoice_number"),
                    },
                    {
                        "Field": "Invoice Date",
                        "Previous Invoice": evidence.get(
                            "previous_invoice_date"
                        ),
                        "Current Invoice": evidence.get(
                            "current_invoice_date"
                        ),
                    },
                    {
                        "Field": "Total Amount",
                        "Previous Invoice": format_money(
                            from_paise(evidence.get("previous_total_paise", 0)),
                            currency,
                        ),
                        "Current Invoice": format_money(
                            from_paise(evidence.get("current_total_paise", 0)),
                            currency,
                        ),
                    },
                ],
                hide_index=True,
                width="stretch",
            )

            st.caption(
                "Same vendor, purchase order and currency. "
                "Potential duplicate is not proof of fraud. "
                "Legitimate split invoices may also be similar."
            )


def render_three_way_matching(result):

    import plotly.graph_objects as go

    matching = result.get("matching") or {}

    lines = matching.get("three_way_lines") or []

    if not lines:
        return

    st.markdown("### Visual Three-Way Matching")

    st.caption(
        "Financial evidence captured during invoice verification. "
        "Balances reflect the position before the current invoice "
        "was registered. Only identified, numerically valid items "
        "are displayed."
    )

    for line_index, line in enumerate(lines, 1):

        currency = line.get("currency", "INR")

        with st.expander(
            f"Order line {line_index}",
            expanded=True,
        ):

            render_plain_text(line["item_code"], "·", line["description"])
            fig = go.Figure()

            fig.add_trace(go.Bar(
                x=[
                    "PO Ordered",
                    "Goods Received",
                    "Previously Billed",
                    "Current Invoice",
                    "Available Received",
                ],
                y=[
                    line["ordered_quantity"],
                    line["received_quantity"],
                    line["previously_billed"],
                    line["invoice_quantity"],
                    line["remaining_received"],
                ],
                marker_color=[
                    "#3b82f6",
                    "#22c55e",
                    "#94a3b8",
                    "#f59e0b",
                    "#14b8a6",
                ],
                text=[
                    line["ordered_quantity"],
                    line["received_quantity"],
                    line["previously_billed"],
                    line["invoice_quantity"],
                    line["remaining_received"],
                ],
                textposition="auto",
            ))

            fig.update_layout(
                template="plotly_dark",
                height=330,
                yaxis_title="Quantity (units)",
                showlegend=False,
                margin=dict(l=20, r=20, t=25, b=25),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
            )

            st.plotly_chart(
                fig,
                width="stretch", key=f"three_way_{result['run_id']}_{line_index}",
            )

            col1, col2, col3 = st.columns(3)

            col1.metric(
                "Remaining Ordered",
                line["remaining_ordered"],
            )

            col2.metric(
                "Available Received",
                line["remaining_received"],
            )

            col3.metric(
                "Quantity Shortage",
                line["shortage_quantity"],
            )

            st.dataframe(
                [
                    {
                        "Comparison": "PO Unit Price",
                        "Value": format_money(
                            from_paise(line["po_unit_price_paise"]),
                            currency,
                        ),
                    },
                    {
                        "Comparison": "Invoice Unit Price(s)",
                        "Value": ", ".join(
                            format_money(from_paise(price), currency)
                            for price in
                            line["invoice_unit_prices_paise"]
                        ),
                    },
                    {
                        "Comparison": "Projected Total Billed",
                        "Value": str(line["projected_billed"]),
                    },
                    {
                        "Comparison": "Quantity Status",
                        "Value": line["quantity_status"],
                    },
                ],
                hide_index=True,
                width="stretch",
            )

            if line["shortage_quantity"] > 0:

                shortage_value = format_money(
                    from_paise(line["shortage_value_paise"]),
                    currency,
                )

                st.warning(
                    f"{line['shortage_quantity']} units exceed "
                    f"available received goods. Shortage value "
                    f"before tax: {shortage_value}."
                )

            if line["excess_order_quantity"] > 0:

                st.error(
                    "Invoice exceeds remaining ordered quantity "
                    f"by {line['excess_order_quantity']} units."
                )

            if not line["price_matches"]:

                st.error(
                    "Invoice unit price differs from PO price."
                )

            if (
                line["quantity_status"] == "MATCHED"
                and line["price_matches"]
            ):

                st.success(
                    "Quantity and unit price checks match."
                )


def render_supplier_email(result):

    from backend.supplier_email import build_supplier_draft

    if result.get("decision") not in (
        "MANUAL_REVIEW", "ON_HOLD", "BLOCKED"
    ):
        return

    draft = build_supplier_draft(result)

    with st.expander("Supplier Communication Draft"):

        if draft is None:

            st.info(
                "A supplier email cannot be prepared because "
                "a verified active vendor contact is unavailable."
            )

            return

        st.warning(
            "Draft only. Review the recipient and message "
            "before sending through your approved email channel."
        )

        st.caption(
            "Recipient obtained from the current registered vendor "
            "master, not the uploaded invoice."
        )

        render_plain_text("To", draft["recipient"])

        run_id = str(result.get("run_id", "current"))

        subject = st.text_input(
            "Subject",
            value=draft["subject"],
            key=f"supplier_subject_{run_id}",
        )

        body = st.text_area(
            "Email Draft",
            value=draft["body"],
            height=300,
            key=f"supplier_body_{run_id}",
        )

        message = (
            f"To: {draft['recipient']}\n"
            f"Subject: {subject}\n\n"
            f"{body}"
        )

        private_download(
            "Download Email Draft",
            data=message,
            file_name="supplier_email_draft.txt",
            mime="text/plain",
            key=f"supplier_download_{run_id}",
        )

        st.caption(
            "No email has been sent. "
            "The payment decision remains unchanged."
        )


def render_po_suggestions(result):

    render_three_way_matching(result)

    render_modified_duplicate_evidence(result)

    matching = result.get("matching") or {}

    suggestions = matching.get("po_suggestions") or []

    missing_po = any(
        check.get("code") in ("MISSING_PO", "PO_NOT_FOUND")
        for check in matching.get("checks", [])
    )

    if not missing_po:
        return

    st.markdown("### Intelligent PO Suggestions")

    st.caption(
        "Ranked purchase orders for the verified vendor. "
        "Suggestions are advisory and do not authorize payment."
    )

    if not suggestions:

        st.info(
            "No suitable open purchase orders were found."
        )

        return

    st.warning(
        "Human confirmation required. No purchase order "
        "has been automatically assigned."
    )

    for rank, suggestion in enumerate(suggestions, start=1):

        score = suggestion["match_score"]

        with st.expander(
            f"Candidate {rank} · Match score {score}/100",
            expanded=(rank == 1),
        ):

            col1, col2, col3 = st.columns(3)

            render_plain_text("Purchase order", suggestion["po_number"])
            col1.metric(
                "Match Score",
                f"{score}/100",
            )

            col2.metric(
                "Matched Lines",
                f"{suggestion['matched_lines']}/"
                f"{suggestion['total_lines']}",
            )

            col3.metric(
                "Remaining PO Balance",
                format_money(
                    from_paise(suggestion["remaining_balance_paise"]),
                    suggestion["currency"],
                ),
            )

            st.progress(score / 100)

            st.dataframe(
                [
                    {
                        "Criterion": key.replace("_", " ").title(),
                        "Points": value,
                    }
                    for key, value in
                    suggestion["score_breakdown"].items()
                ],
                hide_index=True,
                width="stretch",
            )

            st.markdown("**Availability Checks**")

            checks = {
                "Ordered quantity": suggestion[
                    "ordered_quantity_sufficient"
                ],
                "Received quantity": suggestion[
                    "received_quantity_sufficient"
                ],
                "Monetary balance": suggestion[
                    "balance_sufficient"
                ],
            }

            for label, passed in checks.items():

                if passed:
                    st.success(f"{label}: Sufficient")
                else:
                    st.warning(f"{label}: Insufficient or unverified")

            if suggestion.get("line_evidence"):

                st.markdown("**Item Matching Evidence**")

                st.dataframe(
                    suggestion["line_evidence"],
                    hide_index=True,
                    width="stretch",
                )

            if suggestion.get("quantity_evidence"):

                st.markdown("**Quantity Evidence**")

                st.dataframe(
                    suggestion["quantity_evidence"],
                    hide_index=True,
                    width="stretch",
                )

            st.caption(
                "Match score is a rule-based ranking, "
                "not an AI confidence probability."
            )


def render_result(result):

    result = masked_report(result)
    resolution = result.get("resolution") or {}
    if resolution.get("generated_by") == "GEMINI_AI" and resolution.get("policy_version") != 1:
        # Historical reports may contain unconstrained model prose. Preserve stored evidence.
        from backend.exception_handler import rule_based_resolution
        risk = dict(result.get("risk") or {})
        risk.update(decision=result.get("decision"), risk_level=risk.get("risk_level", "REVIEW"),
                    risk_factors=risk.get("risk_factors") or [])
        result["resolution"] = rule_based_resolution(risk, "RULE_ENGINE", result["resolution"].get("ai_metadata", {}))

    st.divider()

    st.subheader("Invoice Verification Report")
    if result.get("processing_mode") == "LOCAL_REHEARSAL":
        st.info("Local sample rehearsal · Gemini was off for this run.")

    if result.get("status") == "FAILED":

        st.error("Invoice processing failed.")

        show_decision(
            result.get("decision", "ON_HOLD")
        )

        render_plain_text(
            "Failed stage:",
            result.get("failed_stage")
        )

        render_plain_text(
            "Error:",
            result.get("error")
        )

        st.info(
            "Resolve the processing error before "
            "attempting another verification."
        )

        render_stage_timings(result)

        render_audit_trail(
            result.get("audit_trail", [])
        )

        download_report(result)

        return

    invoice = result.get("invoice") or {}
    validation = result.get("validation") or {}
    matching = result.get("matching") or {}
    duplicate = result.get("duplicate") or {}
    risk = result.get("risk") or {}
    resolution = result.get("resolution") or {}
    persistence = result.get("persistence") or {}

    decision = result.get("decision", "UNKNOWN")

    registration_failure = (
        decision == "ON_HOLD"
        and risk.get("decision") == "PAYMENT_READY"
        and not persistence.get("saved")
    )

    show_decision(decision)

    st.caption(
        "Payment recommendation only. "
        "Authorized human approval is required."
    )

    st.markdown("**Invoice Number**")

    st.code(
        str(invoice.get("invoice_number") or "N/A"),
        language=None
    )

    render_plain_text(
        f"Vendor: {invoice.get('vendor_name') or 'N/A'}"
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Invoice Amount",
        format_money(
            invoice.get("total_amount"),
            invoice.get("currency", "INR")
        )
    )

    col2.metric(
        "Risk Score",
        f"{risk.get('risk_score', 0)}/100"
    )

    col3.metric(
        "Risk Level",
        risk.get("risk_level", "N/A")
    )

    col4.metric(
        "Processing Time",
        f"{result.get('processing_time_ms', 0) / 1000:.2f}s"
    )

    if registration_failure:

        st.warning(
            "Financial checks passed, but database "
            "registration failed. Payment remains on hold."
        )

    tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
        "Risk Assessment",
        "Invoice Details",
        "Financial Checks",
        "AI Recommendations",
        "Audit Trail",
        "Raw Report"
    ])

    # --------------------------------------------------
    # RISK ASSESSMENT
    # --------------------------------------------------

    with tab1:

        left, right = st.columns(2)

        with left:

            st.plotly_chart(
                risk_gauge(risk.get("risk_score", 0)),
                width="stretch"
            )

        with right:

            st.subheader("Detected Risk Factors")

            factors = risk.get("risk_factors", [])

            if not factors:

                st.success(
                    "No financial risk factors detected."
                )

            for factor in factors:

                render_plain_warning(
                    f"+{factor['points']} points — "
                    f"{factor['reason']}"
                )

            st.caption(
                "Risk score is rule-based, "
                "not a fraud probability."
            )

        st.divider()

        st.subheader("Payment Decision Summary")

        left, right = st.columns(2)

        with left:

            st.markdown("**Financial Risk Recommendation**")

            render_plain_text(
                risk.get("decision", "N/A")
            )

        with right:

            st.markdown("**Final Payment Decision**")

            render_plain_text(decision)

        st.subheader("Database Registration")

        if persistence.get("saved"):

            st.success(
                "Invoice registered successfully."
            )

            render_plain_text(
                f"Database Invoice ID: "
                f"{result.get('invoice_id')}"
            )

        elif registration_failure:

            render_plain_error(
                persistence.get(
                    "message",
                    "Invoice registration failed."
                )
            )

        else:

            render_plain_text(
                persistence.get(
                    "message",
                    "Invoice was not registered."
                )
            )

    # --------------------------------------------------
    # INVOICE DETAILS
    # --------------------------------------------------

    with tab2:

        left, right = st.columns(2)

        with left:

            st.subheader("Vendor Information")

            render_plain_text(
                "Vendor:",
                invoice.get("vendor_name") or "N/A"
            )

            render_plain_text(
                "GSTIN:",
                invoice.get("vendor_gstin") or "N/A"
            )

            render_plain_text(
                "Email:",
                invoice.get("vendor_email") or "N/A"
            )

        with right:

            st.subheader("Invoice Information")

            render_plain_text(
                "Invoice Number:",
                invoice.get("invoice_number") or "N/A"
            )

            render_plain_text(
                "Invoice Date:",
                invoice.get("invoice_date") or "N/A"
            )

            render_plain_text(
                "Purchase Order:",
                invoice.get("po_number") or "N/A"
            )

            render_plain_text(
                "Payment Terms:",
                invoice.get("payment_terms") or "N/A"
            )

        st.subheader("Invoice Line Items")

        items = invoice.get("items", [])

        if items:

            st.dataframe(
                pd.DataFrame(items),
                width="stretch",
                hide_index=True
            )

        else:

            st.info("No invoice line items available.")

        a, b, c = st.columns(3)

        currency = invoice.get("currency", "INR")

        a.metric(
            "Subtotal",
            format_money(
                invoice.get("subtotal"),
                currency
            )
        )

        b.metric(
            "Tax",
            format_money(
                invoice.get("tax_amount"),
                currency
            )
        )

        c.metric(
            "Total",
            format_money(
                invoice.get("total_amount"),
                currency
            )
        )

    # --------------------------------------------------
    # FINANCIAL VERIFICATION
    # --------------------------------------------------

    with tab3:

        a, b, c = st.columns(3)

        a.metric(
            "Validation",
            validation.get("status", "N/A")
        )

        b.metric(
            "Three-way Matching",
            matching.get("status", "N/A")
        )

        c.metric(
            "Duplicate Detection",
            duplicate.get("status", "N/A")
        )

        st.subheader("Financial Validation")

        for error in validation.get("errors", []):
            render_plain_error(error)

        for warning in validation.get("warnings", []):
            render_plain_warning(warning)

        if validation.get("status") == "PASSED":

            st.success(
                "All financial calculations passed."
            )

        st.divider()

        st.subheader("Three-way Matching Checks")

        a, b, c = st.columns(3)

        a.metric(
            "Passed Checks",
            matching.get("passed_checks", 0)
        )

        b.metric(
            "Failed Checks",
            matching.get("failed_checks", 0)
        )

        c.metric(
            "Warnings",
            matching.get("warning_checks", 0)
        )

        for check in matching.get("checks", []):

            message = (
                f"{check['check']}: "
                f"{check['message']}"
            )

            if check["status"] == "PASSED":

                render_plain_success(message)

            elif check["status"] == "FAILED":

                render_plain_error(message)

            else:

                render_plain_warning(message)

        st.divider()

        st.subheader("Duplicate Verification")

        if duplicate.get("status") == "CLEAR":

            st.success(
                "No duplicate invoice detected."
            )

        else:

            for match in duplicate.get("matches", []):

                if match.get("severity") == "HIGH":

                    render_plain_error(match.get("message"))

                else:

                    render_plain_warning(match.get("message"))

        render_po_suggestions(result)

        render_supplier_email(result)

    # --------------------------------------------------
    # AI EXCEPTION RESOLUTION
    # --------------------------------------------------

    with tab4:

        st.subheader("Intelligent Exception Resolution")
        if resolution.get("generated_by") == "GEMINI_AI" and decision != "PAYMENT_READY":
            st.warning("Payment is restricted by the verification decision. Independently verify "
                       "the following AI-generated explanation and suggested investigation steps.")

        display_resolution = resolution.copy()

        # Safely handle older reports created before
        # the backend consistency fix.

        if (
            registration_failure
            and resolution.get("payment_decision") != "ON_HOLD"
        ):

            display_resolution = {
                "generated_by": "RULE_ENGINE",
                "requires_review": True,
                "summary": (
                    "Financial checks passed, but invoice "
                    "registration failed."
                ),
                "root_cause": persistence.get(
                    "message",
                    "Database registration failure."
                ),
                "recommended_action": (
                    "Do not release payment until "
                    "invoice registration is confirmed."
                ),
                "resolution_steps": [
                    "Investigate the registration failure.",
                    "Check for existing invoice records.",
                    "Resolve the database issue.",
                    "Repeat verification before approval."
                ],
                "responsible_team": (
                    "Accounts Payable / IT Support"
                ),
                "priority": "HIGH",
                "payment_decision": "ON_HOLD"
            }

            st.caption(
                "Safety-adjusted display for a legacy report. "
                "The original stored report remains unchanged."
            )

        render_plain_text(
            f"Generated by: "
            f"{display_resolution.get('generated_by', 'N/A')}"
        )

        a, b = st.columns(2)

        a.metric(
            "Resolution Priority",
            display_resolution.get("priority", "N/A")
        )

        b.metric(
            "Human Review",
            "Required"
            if display_resolution.get("requires_review")
            else "Standard approval"
        )

        st.markdown("**Executive Summary**")

        render_plain_text(
            display_resolution.get("summary") or "N/A"
        )

        st.markdown("**Root Cause**")

        render_plain_text(
            display_resolution.get("root_cause") or "N/A"
        )

        st.markdown("**Recommended Action**")

        recommendation = display_resolution.get(
            "recommended_action",
            "Human verification required."
        )

        if decision == "PAYMENT_READY":

            render_plain_success(recommendation)

        else:

            render_plain_warning(recommendation)

        st.markdown("**Resolution Steps**")

        steps = display_resolution.get(
            "resolution_steps", []
        )

        if steps:

            for index, step in enumerate(
                steps,
                start=1
            ):

                render_plain_text(f"{index}. {step}")

        else:

            st.info(
                "No additional exception resolution "
                "steps recorded."
            )

        st.markdown("**Responsible Department**")

        render_plain_text(
            display_resolution.get(
                "responsible_team",
                "Accounts Payable"
            )
        )

        st.caption(
            "Recommendations require authorized "
            "human financial verification."
        )

    # --------------------------------------------------
    # AUDIT TRAIL
    # --------------------------------------------------

    with tab5:

        trail = result.get("audit_trail", [])

        st.metric(
            "Audit Events",
            len(trail)
        )

        render_stage_timings(result)

        render_audit_trail(trail)

    # --------------------------------------------------
    # RAW REPORT
    # --------------------------------------------------

    with tab6:

        st.json(result)

    download_report(result)


# --------------------------------------------------
# SIDEBAR NAVIGATION
# --------------------------------------------------

with st.sidebar:

    st.header("PayGuard AI")
    st.caption("Accounts payable workspace")
    if DEMO_MODE:
        st.badge("Synthetic demo data", color="green")
    page = st.radio(
        "Workspace",
        ["Overview", "Process Invoice", "Review & Exceptions", "Invoice History",
         "Vendor Management", "Purchase Orders", "Goods Receipts", "Business Data Import",
         "Audit Logs", "About System"],
        key="workspace_page",
    )
    st.divider()
    if not public_demo:
        st.button("Sign out", on_click=sign_out, icon=":material/logout:")

    if DEMO_MODE and DEMO_RESET_ENABLED:

        st.divider()

        with st.expander("Demo Administration"):

            st.warning(
                "Reset clears demo invoice history and audit logs. "
                "Vendor, PO and goods receipt records are preserved."
            )

            with st.form(
                "secure_demo_reset",
                clear_on_submit=True,
            ):
                reset_secret = st.text_input(
                    "Reset password",
                    type="password",
                )

                reset_confirmation = st.text_input(
                    "Type RESET DEMO to confirm"
                )

                reset_submitted = st.form_submit_button(
                    "Reset Demo Data"
                )

            if reset_submitted:

                try:
                    reset_result = reset_demo_data(
                        reset_secret,
                        reset_confirmation,
                    )

                except DemoResetError as exc:
                    st.error(str(exc))

                except Exception:
                    st.error(
                        "Demo reset failed. "
                        "Please contact the administrator."
                    )

                else:
                    st.session_state.pop(
                        "latest_result", None
                    )

                    st.session_state.pop(
                        "current_upload_id", None
                    )

                    st.success(
                        "Demo data reset successfully."
                    )

                    st.caption(
                        "Vendor, PO and goods receipt "
                        "records preserved."
                    )


# --------------------------------------------------
# PAGE 1: OVERVIEW
# --------------------------------------------------

if page == "Overview":

    st.title("Accounts payable overview")
    st.caption("Track invoice decisions, review exceptions and reconcile reported exposure.")
    primary, secondary, _ = st.columns([1, 1, 2])
    primary.button("Process an invoice", type="primary", on_click=navigate, args=("Process Invoice",), width="stretch")
    secondary.button("Review exceptions", on_click=navigate, args=("Review & Exceptions",), width="stretch")

    history = get_processing_history(limit=10000)
    if not history:
        from backend.database import get_db
        from backend.models import GoodsReceipt, PurchaseOrder, Vendor
        from sqlalchemy import func, select

        st.subheader("Procurement records")
        with get_db() as db:
            for col, model, label in zip(st.columns(3), (Vendor, PurchaseOrder, GoodsReceipt),
                                         ("Registered vendors", "Purchase orders", "Goods receipts")):
                col.metric(label, db.scalar(select(func.count()).select_from(model)))
        with st.container(border=True):
            st.subheader("Verify your first invoice")
            st.write("Choose a PDF to compare its prices, quantities and bank details with your procurement records.")
            if DEMO_MODE:
                st.caption("For a first run, choose the genuine invoice from the sample library.")
        st.stop()

    completed = [
        record for record in history
        if record["status"] == "COMPLETED"
    ]

    results = [
        record["result"]
        for record in completed
        if record.get("result")
    ]

    decisions = Counter(
        result.get("decision", "UNKNOWN")
        for result in results
    )

    scores = [
        result["risk"]["risk_score"]
        for result in results
        if result.get("risk")
    ]

    average_risk = (
        sum(scores) / len(scores)
        if scores else 0
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Processed Submissions",
        len(completed)
    )

    col2.metric(
        "Payment Ready",
        decisions.get("PAYMENT_READY", 0)
    )

    col3.metric(
        "Blocked",
        decisions.get("BLOCKED", 0)
    )

    col4.metric(
        "Average Risk Score",
        f"{average_risk:.1f}/100" if scores else "—"
    )

    a, b, c = st.columns(3)

    a.metric(
        "Manual Review",
        decisions.get("MANUAL_REVIEW", 0)
    )

    b.metric(
        "On Hold",
        decisions.get("ON_HOLD", 0)
    )

    c.metric(
        "Processing Failures",
        sum(
            record["status"] == "FAILED"
            for record in history
        )
    )

    st.caption(
        "Metrics reflect up to the latest 10,000 "
        "processing runs, including repeated submissions."
    )

    st.divider()

    left, right = st.columns(2)

    with left:

        st.subheader(
            "Payment Decision Distribution"
        )

        if decisions:

            figure = px.pie(
                names=list(decisions.keys()),
                values=list(decisions.values()),
                hole=0.65,
                color=list(decisions.keys()),
                color_discrete_map=DECISION_COLORS
            )

            figure.update_layout(
                template="plotly_dark",
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                height=350,
                legend=dict(orientation="h")
            )

            st.plotly_chart(
                figure,
                width="stretch"
            )

        else:

            st.info("No processed invoices yet.")

    with right:

        st.subheader("Financial Risk Analysis")

        if results:

            chart_data = pd.DataFrame([
                {
                    "Invoice": (
                        escape(display_text(
                            result.get(
                                "invoice", {}
                            ).get("invoice_number")
                            or "N/A", 70
                        ))
                        + " · "
                        + result["run_id"][:6]
                    ),
                    "Risk Score": result.get(
                        "risk", {}
                    ).get("risk_score", 0),
                    "Decision": result.get(
                        "decision", "UNKNOWN"
                    )
                }
                for result in results[:15]
            ])

            figure = px.bar(
                chart_data,
                x="Invoice",
                y="Risk Score",
                color="Decision",
                color_discrete_map=DECISION_COLORS,
                range_y=[0, 100]
            )

            figure.update_layout(
                template="plotly_dark",
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                height=350,
                showlegend=False
            )

            st.plotly_chart(
                figure,
                width="stretch"
            )

        else:

            st.info(
                "No risk assessment data available."
            )

    st.divider()

    render_financial_exposure(history)

    st.divider()

    st.subheader("Recent Invoice Activity")

    dataframe = get_history_rows(history)

    if not dataframe.empty:

        st.dataframe(
            dataframe[[
                "Filename",
                "Invoice Number",
                "Vendor",
                "Risk Score",
                "Decision",
                "Status"
            ]].head(10),
            width="stretch",
            hide_index=True
        )

    else:

        st.info(
            "Upload an invoice to get started."
        )


# --------------------------------------------------
# PAGE 2: PROCESS INVOICE
# --------------------------------------------------

elif page == "Process Invoice":

    st.title("Process an invoice")
    st.caption("Check a supplier invoice against its order, deliveries and previous billings.")
    source = "Upload PDF"
    rehearsal = False
    file_data = None
    filename = None
    if DEMO_MODE:
        source = st.radio("Document source", ["Upload PDF", "Sample library"], horizontal=True)
    if source == "Sample library":
        folder = Path(__file__).resolve().parent / "sample_invoices"
        samples = sorted(folder.glob("[0-9][0-9]_*.pdf"))
        sample = st.selectbox("Sample invoice", samples, format_func=lambda p: p.stem.replace("_", " ").title())
        method = st.radio("Extraction", ["Live Gemini", "Local rehearsal"], horizontal=True)
        rehearsal = method == "Local rehearsal"
        if rehearsal:
            st.info("Packaged PDFs use local template extraction. The scan uses a supplied transcription. "
                    "Gemini is off. This run updates the demo history and available PO balance.")
        if sample:
            filename, file_data = sample.name, sample.read_bytes()
    else:
        uploaded = st.file_uploader("Upload invoice PDF", type=["pdf"], help=f"Maximum {MAX_UPLOAD_MB} MB.")
        if uploaded is not None:
            filename, file_data = safe_filename(uploaded.name), uploaded.getvalue()

    if file_data is None:
        st.session_state.pop("latest_result", None)
        st.session_state.pop("current_upload_id", None)
    else:
        upload_id = f"{source}:{rehearsal}:{filename}:{hashlib.sha256(file_data).hexdigest()}"

        # Clear stale results when a new file is uploaded.

        if (
            st.session_state.get("current_upload_id")
            != upload_id
        ):

            st.session_state.pop(
                "latest_result", None
            )

            st.session_state["current_upload_id"] = upload_id

        if len(file_data) > MAX_UPLOAD_MB * 1024 * 1024:

            st.error(
                f"File exceeds the "
                f"{MAX_UPLOAD_MB} MB upload limit."
            )

            st.stop()

        if not file_data:

            st.error("The uploaded PDF is empty.")

            st.stop()

        left, right = st.columns([1, 1])

        with left:

            st.subheader("Document Preview")

            try:

                with open_invoice_document(file_data) as document:
                    inspect_pages(document)
                    total_pages = len(document)
                    st.caption(f"{total_pages} page{'s' if total_pages != 1 else ''}")
                    selected_page = st.number_input(
                        "Preview page", min_value=1, max_value=total_pages, value=1,
                        step=1, key=f"preview_{upload_id}"
                    ) if total_pages > 1 else 1
                    preview = render_page(document[int(selected_page) - 1], 1.3)
                    encoded = base64.b64encode(preview).decode("ascii")
                    st.html(f'<img alt="Invoice preview" style="width:100%" src="data:image/png;base64,{encoded}">')

            except DocumentError as exc:
                st.error(str(exc))
                st.stop()
            except Exception:

                st.error(
                    "Unable to read the PDF. "
                    "Please upload a valid document."
                )

                st.stop()

        with right:

            st.subheader("Document Information")

            render_plain_text(
                "Filename:",
                filename
            )

            st.write(
                "File size:",
                f"{len(file_data) / 1024:.2f} KB"
            )

            st.write("PayGuard checks the extracted fields, reconciles amounts, matches the purchase order "
                     "and goods receipts, and searches for duplicates before registration.")
            if not rehearsal:
                st.caption("Live extraction sends invoice text or page images to Google Gemini. Use authorized documents.")

            if st.button(
                "Analyze Invoice",
                disabled=st.session_state.get("latest_result") is not None,
                type="primary",
                width="stretch"
            ) and st.session_state.get("latest_result") is None:

                try:

                    with st.status(
                        "PayGuard AI is analyzing your invoice...",
                        expanded=True
                    ) as status:

                        live_stages = {
                            "UPLOAD": "File verification",
                            "EXTRACTION": "Invoice extraction",
                            "VALIDATION": "Financial validation",
                            "MATCHING": "Three-way matching",
                            "DUPLICATE_DETECTION": "Duplicate detection",
                            "RISK_ASSESSMENT": "Financial risk assessment",
                            "EXCEPTION_RESOLUTION": "Exception resolution",
                            "PERSISTENCE": "Database registration",
                            "FINAL_DECISION": "Final payment decision",
                        }

                        progress_bar = st.progress(
                            0,
                            text="0 of 9 stages finished",
                        )

                        stage_rows = {}
                        completed_stages = set()

                        for index, (key, label) in enumerate(
                            live_stages.items(), start=1
                        ):
                            stage_rows[key] = st.empty()

                            stage_rows[key].markdown(
                                f"⚪ **{index}. {label}** — Pending"
                            )

                        def update_live_stage(
                            stage, stage_status, detail
                        ):
                            if stage not in stage_rows:
                                return

                            label = live_stages[stage]
                            index = list(live_stages).index(stage) + 1

                            if stage_status == "RUNNING":

                                stage_rows[stage].markdown(
                                    f"🔵 **{index}. {label}** — Running..."
                                )

                                return

                            if stage_status in {
                                "SUCCESS",
                                "PASSED",
                                "MATCHED",
                                "CLEAR",
                                "PAYMENT_READY",
                            }:
                                icon = "✅"

                            elif stage_status in {
                                "FAILED",
                                "DUPLICATE",
                                "BLOCKED",
                            }:
                                icon = "🔴"

                            else:
                                icon = "🟠"

                            elapsed = detail.get(
                                "elapsed_ms", 0
                            ) / 1000

                            readable_status = (
                                stage_status.replace("_", " ")
                            )

                            stage_rows[stage].markdown(
                                f"{icon} **{index}. {label}**"
                                f" — {readable_status}"
                                f" · {elapsed:.3f}s"
                            )

                            completed_stages.add(stage)

                            progress_bar.progress(
                                len(completed_stages) / len(live_stages),
                                text=(
                                    f"{len(completed_stages)} of "
                                    f"{len(live_stages)} stages finished"
                                ),
                            )

                        result = process_invoice(file_data, filename=safe_filename(filename),
                                                 on_stage=update_live_stage, rehearsal=rehearsal)
                        st.session_state["latest_result"] = result

                        if result.get("status") == "COMPLETED":

                            status.update(
                                label="Invoice analysis completed",
                                state="complete",
                                expanded=True
                            )

                        else:

                            for index, (key, label) in enumerate(
                                live_stages.items(), start=1
                            ):
                                if key not in completed_stages:
                                    stage_rows[key].markdown(
                                        f"⚪ **{index}. {label}**"
                                        " — Not executed"
                                    )

                            status.update(
                                label="Invoice processing failed",
                                state="error",
                                expanded=True
                            )

                except Exception:
                    st.error("Verification stopped. Check Invoice History for the recorded stage and retry.")

        if "latest_result" in st.session_state:
            st.button("Prepare a fresh analysis", help="Run again after correcting records or a service failure.",
                      on_click=lambda: st.session_state.pop("latest_result", None))

            st.caption(
                "Analysis result for the current document"
            )

            render_result(
                st.session_state["latest_result"]
            )


# --------------------------------------------------
# PAGE 3: INVOICE HISTORY
# --------------------------------------------------

elif page == "Invoice History":

    st.title("Invoice Processing History")

    st.caption(
        "Search and review previously processed invoices."
    )

    history = get_processing_history(limit=10000)

    dataframe = get_history_rows(history)

    if dataframe.empty:

        st.info("No processing history available.")

    else:

        left, middle, right = st.columns([2, 1, 1])

        with left:

            search = st.text_input(
                "Search invoice, filename or vendor"
            )

        with middle:

            decision_filter = st.selectbox(
                "Filter by decision",
                [
                    "All",
                    "PAYMENT_READY",
                    "MANUAL_REVIEW",
                    "ON_HOLD",
                    "BLOCKED",
                    "UNKNOWN"
                ]
            )

        with right:

            status_filter = st.selectbox(
                "Filter by status",
                [
                    "All",
                    "COMPLETED",
                    "FAILED",
                    "PROCESSING"
                ]
            )

        filtered = dataframe.copy()

        if search:

            mask = (
                filtered["Invoice Number"]
                .astype(str)
                .str.contains(
                    search,
                    case=False,
                    regex=False
                )
                |
                filtered["Filename"]
                .astype(str)
                .str.contains(
                    search,
                    case=False,
                    regex=False
                )
                |
                filtered["Vendor"]
                .astype(str)
                .str.contains(
                    search,
                    case=False,
                    regex=False
                )
            )

            filtered = filtered[mask]

        if decision_filter != "All":

            filtered = filtered[
                filtered["Decision"] == decision_filter
            ]

        if status_filter != "All":

            filtered = filtered[
                filtered["Status"] == status_filter
            ]

        st.caption(
            f"Showing {len(filtered)} "
            f"of {len(dataframe)} processing runs"
        )

        if filtered.empty:

            st.info(
                "No records match the selected filters."
            )

        else:

            st.dataframe(
                filtered.drop(columns=["Run ID"]),
                width="stretch",
                hide_index=True
            )

            # Protect spreadsheet exports from
            # formula-like values in untrusted text.

            export_data = filtered.copy()

            for column in export_data.select_dtypes(
                include=["object", "string"]
            ).columns:

                export_data[column] = export_data[column].map(csv_cell)

            private_download(
                "Export History (CSV)",
                data=export_data.to_csv(index=False),
                file_name="payguard_invoice_history.csv",
                mime="text/csv"
            )

            st.divider()

            selected_run = st.selectbox(
                "Open detailed verification report",
                options=filtered["Run ID"].tolist(),
                format_func=lambda run_id: (
                    filtered.loc[
                        filtered["Run ID"] == run_id,
                        "Filename"
                    ].iloc[0]
                    + " — "
                    + run_id[:8]
                )
            )

            selected_record = next(
                record for record in history
                if record["run_id"] == selected_run
            )

            if selected_record.get("result"):

                render_result(
                    selected_record["result"]
                )

            else:

                st.info(
                    "No completed report for this run."
                )


# --------------------------------------------------
# PAGE 4: AUDIT LOGS
# --------------------------------------------------

elif page == "Audit Logs":

    st.title("Audit logs")
    audit_scope = st.radio("Audit records", ["Invoice verification", "Master data changes"], horizontal=True)
    if audit_scope == "Master data changes":
        from ui.business import render_master_audit
        render_master_audit()
        st.stop()

    st.caption(
        "Review the chronological record of invoice "
        "processing and financial verification."
    )

    history = get_processing_history(limit=10000)

    if not history:

        st.info("No audit logs available.")

    else:

        run_options = {
            record["run_id"]: (
                record["filename"]
                + " — "
                + record["run_id"][:8]
            )
            for record in history
        }

        selected_run = st.selectbox(
            "Select Processing Run",
            options=list(run_options.keys()),
            format_func=lambda value: run_options[value]
        )

        trail = get_audit_trail(selected_run)

        selected_record = next(
            record for record in history
            if record["run_id"] == selected_run
        )

        selected_result = (
            selected_record.get("result") or {}
        )

        trail = masked_report(trail, (selected_result.get("invoice") or {}).get("bank_account"))
        a, b, c = st.columns(3)

        a.metric(
            "Total Audit Events",
            len(trail)
        )

        b.metric(
            "Processing Status",
            selected_record.get("status", "N/A")
        )

        c.metric(
            "Final Decision",
            selected_result.get("decision", "N/A")
        )

        st.caption(
            f"Processing Run ID: {selected_run}"
        )

        render_audit_trail(trail)

        private_download(
            "Download Audit Trail",
            data=json.dumps(
                trail,
                indent=4,
                default=str
            ),
            file_name=f"audit_{selected_run}.json",
            mime="application/json"
        )


# --------------------------------------------------
# PAGE 5: ABOUT SYSTEM
# --------------------------------------------------

elif page == "Review & Exceptions":
    from ui.review import render_review
    render_review(navigate)

elif page in {"Vendor Management", "Purchase Orders", "Goods Receipts", "Business Data Import"}:
    from ui.business import render_business_page
    render_business_page(page)

elif page == "About System":

    st.title("About PayGuard AI")

    st.caption(
        "AI-assisted financial verification "
        "and accounts payable protection."
    )

    st.markdown("""
    ### Intelligent Accounts Payable Protection

    PayGuard AI is an AI-assisted financial verification
    system designed to identify invoice irregularities
    and support safer payment decisions.

    ### Core Capabilities

    - Gemini-powered invoice extraction
    - Financial calculation validation
    - Purchase order and goods receipt matching
    - Duplicate invoice detection
    - Vendor bank account verification
    - Rule-based financial risk scoring
    - AI-generated exception resolution
    - Persistent processing history
    - Database audit trail

    ### Technology Stack

    - Python
    - Streamlit
    - Google Gemini AI
    - SQLAlchemy
    - SQLite
    - PyMuPDF
    - Plotly
    - Pandas
    - Pytest
    """)

    st.divider()

    st.subheader("System Architecture")

    st.code("""
Invoice PDF
    |
    v
Gemini AI Extraction
    |
    v
Financial Validation
    |
    v
Three-way Matching
    |
    v
Duplicate Detection
    |
    v
Risk Assessment
    |
    v
Exception Resolution
    |
    v
Database Registration
    |
    v
Final Payment Recommendation
    |
    v
Verification Report & Audit Trail
    """, language=None)

    st.divider()

    st.subheader("Responsible AI")

    st.markdown("""
    PayGuard AI provides financial decision support.

    - It does not execute payments.
    - It does not replace authorized financial approval.
    - Risk scores are rule-based indicators.
    - AI recommendations require human verification.
    - Invoice text is processed using Google Gemini.
    - Gemini Vision reads image-only invoices. These require independent human verification.
    - Authorized operators maintain vendors, orders and deliveries. Review actions are recorded in the audit trail.

    This application is an educational prototype.
    """)

    st.info(
        "AI-powered financial intelligence with "
        "human-in-the-loop verification."
    )


# --------------------------------------------------
# FOOTER
# --------------------------------------------------

st.divider()

st.caption(
    "PayGuard AI © 2026 | Intelligent Financial "
    "Verification & Risk Management"
)