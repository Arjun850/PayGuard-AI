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


def test_repeat_analysis_requires_deliberate_rearm(temporary_db, monkeypatch):
    from pathlib import Path
    from backend import config
    from backend.models import ProcessingRun
    from sqlalchemy import func, select
    monkeypatch.setenv("ACCESS_PASSCODE", "synthetic-rearm-fixture")
    monkeypatch.setattr(config, "DEMO_MODE", True)
    screen = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=20).run()
    screen.text_input[0].input("synthetic-rearm-fixture")
    screen.button[0].click().run()
    screen.sidebar.radio[0].set_value("Process Invoice").run()
    def widget(collection, label):
        return next(item for item in collection if item.label == label)
    widget(screen.radio, "Document source").set_value("Sample library").run()
    widget(screen.radio, "Extraction").set_value("Local rehearsal").run()
    widget(screen.button, "Analyze Invoice").click().run()
    first = screen.session_state["latest_result"]["run_id"]
    widget(screen.button, "Analyze Invoice").click().run()
    assert not screen.exception and screen.session_state["latest_result"]["run_id"] == first
    with database.get_db() as db:
        assert db.scalar(select(func.count(ProcessingRun.run_id))) == 1
    widget(screen.button, "Prepare a fresh analysis").click().run()
    assert not widget(screen.button, "Analyze Invoice").disabled


@pytest.mark.parametrize("demo,public", [(False, False), (False, True), (True, False), (True, True)])
def test_public_access_requires_both_flags(temporary_db, monkeypatch, demo, public):
    from pathlib import Path
    from backend import config
    # The app caches startup across AppTest instances; initialize this isolated fixture.
    database.init_db()
    monkeypatch.setattr(config, "DEMO_MODE", demo)
    monkeypatch.setattr(config, "PUBLIC_DEMO_ACCESS", public)
    monkeypatch.setenv("ACCESS_PASSCODE", "synthetic-access-fixture")
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
    assert not app.exception
    if demo and public:
        app.sidebar.radio[0].set_value("Invoice History").run()
        assert not app.exception and app.sidebar.radio[0].value == "Invoice History"
        assert "access_token" not in app.session_state
        monkeypatch.setattr(config, "PUBLIC_DEMO_ACCESS", False)
        app.run()
    assert any(w.label == "Access Passcode" for w in app.text_input)
    assert not app.sidebar.radio
