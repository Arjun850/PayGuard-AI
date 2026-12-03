# Deploy the synthetic demo on Streamlit Community Cloud

1. Extract the release ZIP. Commit the **contents** of PayGuard-AI to a GitHub repository you control. At the repository root confirm app.py, requirements.txt, .streamlit/config.toml and sample_invoices/ are present. The ZIP itself is not an application entry point.
2. In Streamlit Community Cloud choose **Create app**, select the repository and branch, and enter **app.py** for the main file. In **Advanced settings** select **Python 3.13**.
3. Paste the following **top-level TOML strings** into the app's Secrets panel. Replace both credential placeholders and the model placeholder before starting. Choose a Gemini model enabled for your API key and supporting structured responses and PDF page images.

    ```toml
    APP_ENV = "demo"
    DEMO_MODE = "true"
    DEMO_RESET_ENABLED = "false"
    ACCESS_PASSCODE = "<unique random secret, 16 to 128 characters>"
    GEMINI_API_KEY = "<your restricted Gemini API key>"
    GEMINI_MODEL = "<your enabled Gemini model ID>"
    GEMINI_REQUEST_LIMIT = "100"
    MAX_UPLOAD_MB = "5"
    ```

4. Leave DATABASE_URL unset. The first authenticated session initializes the SQLite schema and seeds the synthetic demonstration dataset. Subsequent starts preserve the existing database while its disk exists. Leave DEMO_RESET_SECRET unset. GEMINI_FALLBACK_MODEL and GEMINI_SECONDARY_FALLBACK_MODEL are optional model IDs. A missing passcode keeps the application locked. A missing key or model permits sample-library local rehearsal only.
5. Deploy from your own account. Sign in, verify five vendors, eight orders and seven receipts on a fresh database, then analyze sample 01 and sample 02 in that order. Expect PAYMENT_READY then BLOCKED. Verify Audit Logs and sign out. If demo history already exists, check prior registrations before interpreting a duplicate. The automatic demo never executes payments.

**Hosting boundary.** Use a single instance and synthetic data only. Community Cloud local files and process quotas can reset on restart or replacement. Use a new process for the release so files served by an older build are retired. Never upload real invoices to this demo. For uploads, the live mode sends text or page images to the configured provider. A download already saved by an authenticated user stays in their possession.

**Verified environment.** The complete suite runs under macOS Python 3.13. A pip binary-only resolver dry run found compatible CPython 3.13 Linux x86-64 packages for the full requirements file. This checks dependency availability. Hosted startup, Linux native execution, quota and cold-start latency still require a target smoke check.

[Community Cloud deployment instructions](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy) · [Streamlit secrets management](https://docs.streamlit.io/develop/concepts/connections/secrets-management)

## Optional public evaluator access

For a synthetic shared demo, set both top-level Secrets strings `DEMO_MODE = "true"` and `PUBLIC_DEMO_ACCESS = "true"`. Restart the app after changing these startup settings. New visitors enter the workspace directly. They can consume the shared Gemini quota and change demo records. Keep `DEMO_RESET_ENABLED = "false"` and retain the existing private passcode for rollback. To restore sign-in, set `PUBLIC_DEMO_ACCESS = "false"` and restart. Streamlit platform viewer permissions apply separately.

## Local run and deployment preparation

Use Python 3.13 on macOS or Linux. From the repository root create a venv, install requirements-dev.txt and copy .env.example to .env on first setup. Configure ACCESS_PASSCODE with a private 16–128 character value. Set GEMINI_API_KEY and GEMINI_MODEL to authorized values for live extraction. Keep secrets outside source control. Synthetic sample rehearsal works offline.

    DEMO_MODE=true DATABASE_URL=sqlite:///database/payguard_workspace.db .venv/bin/streamlit run app.py --server.address 127.0.0.1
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
