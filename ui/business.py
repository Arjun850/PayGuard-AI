"""Authenticated Streamlit screens for trusted procurement records."""
from datetime import date
from decimal import Decimal
import json

import pandas as pd
import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from backend.business_import import (
    CSV_FIELDS, TITLES, check_import, parse_csvs, preview_cells, template_bytes,
)
from backend.display_safety import csv_cell
from backend.master_data import (
    SUPPORTED_CURRENCIES,
    close_purchase_order, create_purchase_order, create_vendor, list_master_events,
    list_order_lines, list_purchase_orders, list_receipts, list_vendors,
    master_transaction, record_receipt, update_vendor,
)


def _version():
    return st.session_state.get("business_revision", 0)


def _saved(message):
    st.session_state["business_revision"] = _version() + 1
    st.session_state["business_notice"] = message
    st.rerun()


def _save(action, *args, message, **kwargs):
    try:
        with master_transaction() as db:
            action(db, *args, **kwargs)
    except ValueError as exc:
        st.error("Please check the entry.")
        st.text(str(exc))
    except SQLAlchemyError:
        st.error("The records could not be saved. Refresh and try again.")
    else:
        _saved(message)


def _matches(row, query, *keys):
    needle = query.strip().casefold()
    return any(needle in str(row.get(key, "")).casefold() for key in keys)


def _table(rows, labels):
    data = [{label: csv_cell(row.get(key)) for key, label in labels.items()} for row in rows]
    st.dataframe(data, hide_index=True, width="stretch")


def _money(paise):
    return f"{Decimal(paise) / 100:,.2f}"


def _register_vendor():
    with st.form(f"new_vendor_{_version()}"):
        left, right = st.columns(2)
        data = {
            "vendor_code": left.text_input("Vendor code", max_chars=50),
            "name": right.text_input("Registered business name", max_chars=200),
            "gstin": left.text_input("GSTIN", max_chars=15),
            "email": right.text_input("Supplier email", max_chars=200),
            "bank_account": left.text_input("Verified bank account", type="password", max_chars=50),
            "ifsc": right.text_input("IFSC", max_chars=11),
        }
        confirmed = st.checkbox("I independently verified the supplier and bank details.")
        if st.form_submit_button("Register vendor", type="primary"):
            if confirmed:
                _save(create_vendor, data, message="Vendor registered.")
            else:
                st.warning("Confirm independent verification before registering the vendor.")


def render_vendors():
    st.title("Vendor Management")
    directory, create = st.tabs(["Vendor directory", "Register vendor"])
    with create:
        _register_vendor()

    with directory:
        vendors = list_vendors()
        col1, col2 = st.columns([3, 1])
        query = col1.text_input("Find vendor", placeholder="Business name, vendor code or GSTIN")
        status = col2.selectbox("Vendor status", ["All", "ACTIVE", "INACTIVE"])
        matches = [v for v in vendors if (status == "All" or v["status"] == status)
                   and _matches(v, query, "name", "vendor_code", "gstin")]
        if not matches:
            st.info("No vendors match this view." if vendors else "Register your first vendor to issue a purchase order.")
            return
        _table(matches, {"vendor_code": "Vendor", "name": "Business name", "gstin": "GSTIN",
                         "email": "Contact email", "bank_account": "Bank ending", "status": "Status"})
        codes = {v["vendor_code"]: v for v in matches}
        code = st.selectbox("Vendor details", codes)
        vendor = codes[code]
        st.text(f"Bank account {vendor['bank_account']}  ·  IFSC {vendor['ifsc']}")
        with st.expander("Update business information"):
            st.caption("Changes apply to future verification. Bank details are locked after registration.")
            form_id = f"edit_vendor_{code}_{_version()}"
            stored = st.session_state.get("business_edit_snapshot")
            if not stored or stored[0] != form_id:
                st.session_state["business_edit_snapshot"] = (form_id, vendor)
            elif stored[1] != vendor:
                st.warning("Another session changed this vendor. Reload the current record before editing.")
                if st.button("Reload vendor details"):
                    _saved("Current vendor details loaded.")
                return
            with st.form(form_id):
                name = st.text_input("Registered business name", value=vendor["name"], max_chars=200)
                email = st.text_input("Supplier email", value=vendor["email"] or "", max_chars=200)
                new_status = st.selectbox("Status", ["ACTIVE", "INACTIVE"], index=int(vendor["status"] == "INACTIVE"))
                confirm = st.checkbox("I confirm this change to the trusted vendor record.")
                if st.form_submit_button("Save vendor changes"):
                    if confirm:
                        _save(update_vendor, code, name=name, email=email, status=new_status, expected=vendor,
                              message="Vendor information saved.")
                    else:
                        st.warning("Confirm the change before saving.")


def _create_order_form(vendors):
    active = [v["vendor_code"] for v in vendors if v["status"] == "ACTIVE"]
    if not active:
        st.info("Register an active vendor before issuing a purchase order.")
        return
    with st.form(f"new_po_{_version()}"):
        c1, c2 = st.columns(2)
        data = {
            "po_number": c1.text_input("Purchase order number", max_chars=50),
            "vendor_code": c2.selectbox("Active vendor", active),
            "order_date": c1.date_input("Order date", max_value=date.today()).isoformat(),
            "currency": c2.selectbox("Order currency", SUPPORTED_CURRENCIES),
        }
        st.subheader("Order lines")
        st.caption("Add one row per item. Enter unit prices before tax and tax rates as percentages.")
        labels = {"item_code": "Item code", "description": "Description", "quantity": "Quantity",
                  "unit_price": "Unit price", "tax_rate": "Tax %"}
        entries = st.data_editor(
            pd.DataFrame([{key: "" for key in labels}], dtype="string"),
            num_rows="dynamic", hide_index=True, width="stretch",
            column_config={key: st.column_config.TextColumn(label) for key, label in labels.items()},
            key=f"po_line_editor_{_version()}",
        )
        confirm = st.checkbox("I confirm the order and its line items are ready to issue.")
        if st.form_submit_button("Issue purchase order", type="primary"):
            lines = [line for line in entries.fillna("").to_dict("records")
                     if any(str(value).strip() for value in line.values())]
            if confirm:
                _save(create_purchase_order, data, lines, message="Purchase order issued.")
            else:
                st.warning("Confirm the purchase order before issuing it.")


def render_orders():
    st.title("Purchase Orders")
    browse, issue = st.tabs(["Order register", "Issue purchase order"])
    with issue:
        _create_order_form(list_vendors())
    with browse:
        orders = list_purchase_orders()
        c1, c2, c3, c4 = st.columns([2, 1, 1, 1])
        query = c1.text_input("Find order", placeholder="Purchase order number")
        vendor = c2.selectbox("Vendor filter", ["All", *sorted({o["vendor_code"] for o in orders})])
        status = c3.selectbox("Order status", ["All", "OPEN", "CLOSED"])
        currency = c4.selectbox("Currency filter", ["All", *sorted({o["currency"] for o in orders})])
        matches = [o for o in orders if _matches(o, query, "po_number")
                   and (vendor == "All" or vendor == o["vendor_code"])
                   and (status == "All" or status == o["status"])
                   and (currency == "All" or currency == o["currency"])]
        if not matches:
            st.info("No purchase orders match this view." if orders else "Issue a purchase order to start tracking deliveries.")
            return
        shown = [dict(o, gross=_money(o["total_paise"]), remaining=_money(o["remaining_paise"])) for o in matches]
        _table(shown, {"po_number": "Purchase order", "vendor_code": "Vendor", "order_date": "Issued",
                        "status": "Status", "currency": "Currency", "gross": "Order total", "remaining": "Unbilled balance"})
        by_number = {o["po_number"]: o for o in matches}
        number = st.selectbox("Inspect purchase order", by_number)
        order = by_number[number]
        prefix = order["currency"] + " "
        c1, c2, c3 = st.columns(3)
        c1.metric("Order total", prefix + _money(order["total_paise"]))
        c2.metric("Previously billed", prefix + _money(order["billed_paise"]))
        c3.metric("Unbilled balance", prefix + _money(order["remaining_paise"]))
        lines = [dict(line, unit_price=_money(line["unit_price_paise"])) for line in list_order_lines(number)]
        _table(lines, {"item_code": "Item", "description": "Description", "unit_price": "Unit price", "tax_rate": "Tax %",
                       "ordered": "Ordered", "received": "Received", "billed": "Billed",
                       "pending_delivery": "Awaiting delivery", "available_to_bill": "Available to bill"})
        if order["status"] == "OPEN":
            with st.expander("Close purchase order"):
                st.caption("Closure stops further receiving and invoice registration against this order.")
                with st.form(f"close_po_{number}"):
                    confirmed = st.checkbox("I confirm this order should be closed.")
                    if st.form_submit_button("Close order"):
                        if confirmed:
                            _save(close_purchase_order, number, message="Purchase order closed.")
                        else:
                            st.warning("Confirm closure to continue.")


def render_receipts():
    st.title("Goods Receipts")
    register, enter = st.tabs(["Receipt register", "Record delivery"])
    with register:
        receipts = list_receipts()
        search = st.text_input("Find receipt", placeholder="Receipt reference, order number or item code")
        matches = [r for r in receipts if _matches(r, search, "receipt_number", "po_number", "item_code")]
        if matches:
            _table(matches, {"receipt_number": "Receipt", "receipt_date": "Received on", "po_number": "Purchase order",
                             "item_code": "Item", "received_quantity": "Quantity received"})
        else:
            st.info("No receipts match this view." if receipts else "Record a delivery against an open purchase order.")
    with enter:
        active = {v["vendor_code"] for v in list_vendors() if v["status"] == "ACTIVE"}
        orders = [o for o in list_purchase_orders() if o["status"] == "OPEN" and o["vendor_code"] in active]
        if not orders:
            st.info("An open purchase order with an active vendor is required to record a delivery.")
            return
        number = st.selectbox("Purchase order for delivery", [o["po_number"] for o in orders])
        lines = list_order_lines(number)
        _table(lines, {"item_code": "Item", "ordered": "Ordered", "received": "Received", "pending_delivery": "Awaiting delivery"})
        pending = {line["item_code"]: line for line in lines if line["pending_delivery"] > 0}
        if not pending:
            st.info("All items on this purchase order have been received.")
            return
        item = st.selectbox("Delivered item", pending)
        max_quantity = pending[item]["pending_delivery"]
        with st.form(f"new_grn_{number}_{item}_{_version()}"):
            c1, c2 = st.columns(2)
            reference = c1.text_input("Receipt reference", max_chars=50)
            received = c2.text_input("Delivery quantity", value="1", max_chars=19,
                                     help=f"Up to {max_quantity} whole units.")
            received_date = c1.date_input("Receipt date", max_value=date.today())
            if st.form_submit_button("Record receipt", type="primary"):
                _save(record_receipt, dict(receipt_number=reference, po_number=number, item_code=item,
                                           received_quantity=received, receipt_date=received_date.isoformat()),
                      message="Goods receipt recorded. Future invoice checks will include this delivery.")


def render_master_audit():
    st.title("Master Data Audit")
    st.caption("Committed changes to trusted business records. The actor is the shared workspace operator.")
    events = list_master_events()
    c1, c2 = st.columns([2, 1])
    query = c1.text_input("Find audit event", placeholder="Entity identifier or operation")
    kind = c2.selectbox("Entity type", ["All", *sorted({e["entity_type"] for e in events})])
    matches = [e for e in events if (kind == "All" or e["entity_type"] == kind)
               and _matches(e, query, "entity_id", "operation")]
    if not matches:
        st.info("No business record changes match this view.")
        return
    _table(matches, {"timestamp": "Time (UTC)", "entity_type": "Entity", "entity_id": "Reference",
                      "operation": "Operation", "actor": "Actor", "result": "Result"})
    index = st.selectbox("Inspect event", range(len(matches)), format_func=lambda i: (
        f"{matches[i]['timestamp']} · {matches[i]['operation']} · {matches[i]['entity_id']}"
    ))
    event = matches[index]
    c1, c2 = st.columns(2)
    for column, key in ((c1, "before"), (c2, "after")):
        column.caption(key.capitalize())
        column.code(json.dumps(event[key], default=str, ensure_ascii=False, indent=2), language="json")


def render_import():
    st.title("Business Data Import")
    st.caption("Import trusted records from UTF-8 CSVs. Include new order headers and their line items together. "
               "References to vendors and orders may point to existing records or to this batch.")
    with st.expander("Download example CSV templates"):
        for col, kind in zip(st.columns(4), CSV_FIELDS):
            col.download_button(TITLES[kind], template_bytes(kind), file_name=f"{kind}.csv", mime="text/csv",
                                key=f"business_template_{kind}", width="stretch")

    files = {}
    for col, kind in zip(st.columns(2) * 2, CSV_FIELDS):
        upload = col.file_uploader(TITLES[kind], type="csv", key=f"business_csv_{kind}_{_version()}")
        if upload is not None:
            files[kind] = upload.getvalue()
    if not files:
        st.info("Select at least one CSV to preview the batch. Each file can be up to 512 KiB, with 1,000 rows across the batch.")
        return
    batch = parse_csvs(files)
    for kind, issue in batch.file_errors.items():
        st.error(f"{TITLES[kind]} · {issue}")
    with st.expander("Preview uploaded rows", expanded=True):
        for kind, rows in batch.rows.items():
            if rows:
                st.caption(f"{TITLES[kind]} · {len(rows)} rows · first 25 shown")
                st.dataframe([preview_cells(row) for row in rows[:25]], hide_index=True, width="stretch")
    if batch.file_errors:
        return
    signature = batch.fingerprint
    if st.button("Validate batch", key=f"validate_{signature}", type="primary"):
        report = check_import(batch)
        st.session_state["business_validation"] = (signature, report)
    stored = st.session_state.get("business_validation")
    if not stored or stored[0] != signature:
        return
    report = stored[1]
    c1, c2 = st.columns(2)
    c1.metric("Valid rows", report.valid)
    c2.metric("Invalid rows", len(report.row_errors))
    if report.row_errors:
        issues = [{"File": TITLES[kind], "CSV row": line, "Issue": issue}
                  for (kind, line), issue in sorted(report.row_errors.items())]
        st.dataframe(issues, hide_index=True, width="stretch")
        st.warning("Correct the flagged records and upload the batch again.")
        return
    confirm = st.checkbox("I verified these records, including any new vendor bank details, and confirm this import.",
                          key=f"confirm_{signature}")
    if st.button("Import confirmed batch", disabled=not confirm, key=f"apply_{signature}"):
        final = check_import(batch, commit=True)
        if final.committed:
            st.session_state.pop("business_validation", None)
            _saved(f"Imported {final.total} CSV rows. View the new records in their registers or the master data audit.")
        else:
            st.session_state["business_validation"] = (signature, final)
            st.rerun()


PAGES = {
    "Vendor Management": render_vendors,
    "Purchase Orders": render_orders,
    "Goods Receipts": render_receipts,
    "Business Data Import": render_import,
    "Master Data Audit": render_master_audit,
}


def render_business_page(page):
    notice = st.session_state.pop("business_notice", None)
    if notice:
        st.success(notice)
    try:
        PAGES[page]()
    except SQLAlchemyError:
        st.error("Business records are temporarily unavailable. Refresh and try again.")
