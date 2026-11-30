import pytest
from streamlit.testing.v1 import AppTest

from backend import database
from backend.business_import import CSV_FIELDS, check_import, parse_csvs, template_bytes
from backend.master_data import list_vendors
from tests.test_seeding import temporary_db
from ui.business import PAGES


@pytest.fixture
def workspace(temporary_db):
    database.init_db()
    assert check_import(parse_csvs({kind: template_bytes(kind) for kind in CSV_FIELDS}), commit=True).committed


def screen(page):
    source = f"from ui.business import render_business_page\nrender_business_page({page!r})"
    return AppTest.from_string(source, default_timeout=10).run()


@pytest.mark.parametrize("page", PAGES)
def test_populated_workspace_screen_renders(workspace, page):
    app = screen(page)
    assert not app.exception
    assert app.title[0].value == page


def test_register_vendor_requires_confirmation_and_refreshes(workspace):
    app = screen("Vendor Management")
    inputs = {i.label: i for i in app.text_input if not i.value}
    data = {"Vendor code": "V-NEW", "Registered business name": "New Supply Co", "GSTIN": "07ABCDE1234F1Z1",
            "Supplier email": "ap@new.example", "Verified bank account": "000123456789", "IFSC": "DEMO0123456"}
    for label, value in data.items():
        inputs[label].input(value)
    submit = next(b for b in app.button if b.label == "Register vendor")
    submit.click().run()
    assert not app.exception and len(list_vendors()) == 1
    assert any("Confirm" in warning.value for warning in app.warning)
    check = next(c for c in app.checkbox if c.label.startswith("I independently"))
    check.check()
    submit = next(b for b in app.button if b.label == "Register vendor")
    submit.click().run()
    assert not app.exception
    assert len(list_vendors()) == 2
    assert app.success[0].value == "Vendor registered."
    assert next(i for i in app.text_input if i.label == "Verified bank account").value == ""
