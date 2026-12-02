# Local run and deployment preparation

Use Python 3.13 on macOS or Linux. From the repository root create a venv, install requirements-dev.txt and copy .env.example to .env on first setup. Configure ACCESS_PASSCODE with a private 16–128 character value. Set GEMINI_API_KEY and GEMINI_MODEL to authorized values for live extraction. Keep secrets outside source control. Synthetic sample rehearsal works offline.

    DEMO_MODE=true DATABASE_URL=sqlite:///database/payguard_workspace.db .venv/bin/streamlit run app.py
    .venv/bin/python -m pytest -q

Open http://127.0.0.1:8501 and enter the configured passcode. The first authenticated session initializes tables and seeds a fresh demo database. For a clean recording, choose a new database filename. Existing databases retain their history. Standard mode uses the configured database without automatic seeding.

For any future hosted evaluation, use the platform secret store and persistent storage for SQLite and the adjacent process lock. Run one application instance and keep DEMO_RESET_ENABLED=false. Ephemeral storage can lose history after restart. Review access and bind settings before publishing. The shared login lockout can temporarily prevent every operator signing in. Request accounting is per process and resets on restart. PDF input limits bound accepted documents; parsing still runs inside the application process.

Smoke check after startup: sign in, process 01 then 02 in a fresh demo, inspect audit records, sign out and confirm financial pages require login. If a genuine sample is blocked, inspect prior registrations and order balance. If Gemini fails, check the recorded attempt status, model access and quota. Linux operation and hosting provider configuration require verification on the intended target.

## Independent review setup

From a new extraction of the ZIP, use a local Python 3.13 installation:

    python3.13 -m venv .venv
    .venv/bin/python -m pip install -r requirements-dev.txt
    cp .env.example .env

Set a new ACCESS_PASSCODE before opening the workspace. Live runs need a Gemini API key and an enabled model. The fallback model settings are optional. MAX_UPLOAD_MB defaults to 5, GEMINI_REQUEST_LIMIT to 100, and the dedicated demo reset is disabled by default. On first login allow time for schema initialization and synthetic seeding. For the recording, use a new SQLite filename and leave existing histories intact.

For the reviewed local release, bind Streamlit to 127.0.0.1 and use the synthetic demo database. Keep the credential file outside the distributable. Check the local /_stcore/health endpoint after startup. The release review covers local SQLite. Target-host persistence, access control and recovery need separate verification before hosting.
