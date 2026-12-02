# Community Cloud demo release · December 2, 2026

Rollback checkpoint efed881 is tagged payguard-ps1-freeze-v1. The successor is tagged payguard-ps1-cloud-v1. Use the tagged source for a single synthetic demonstration instance.

## Verification and residual risks

- All 583 automated cases passed, including the 17 sample PDFs, six new release regression cases, migration, rollback, concurrency, review and cumulative billing checks. The scanned sample's template uses a supplied transcription. Earlier live results remain separately identified in [sample results](../sample-results.md).
- Same-PO 30/40/30 on an identical line still holds the final 30. The schema tracks deliveries per PO line and cannot attest that a particular identical bill settles a different receipt. A second buyer-issued PO and receipt were independently sufficient in a separate fixture. No new approval or override was introduced.
- The model may prioritize preapproved investigation steps. Financial guidance and evidence are constructed from the deterministic decision. Unapproved steps select fallback. Historical free-text AI resolutions use rule guidance in the report view.
- On localhost Chrome, a repeated selection click caused no extra processing run. Deliberate rearming permits reprocessing corrected records. This is session-scoped. Renamed documents or new sessions can still generate requests.
- Private JSON, CSV and supplier drafts use inline downloads delivered to the signed-in browser. Preview PNGs are inline. Only public synthetic CSV templates use Streamlit download URLs. Chrome read the masked JSON and filtered CSV, confirmed data links, and verified that logout and a fresh browser gated the reports. Copies already delivered cannot be revoked.
- Chrome uploaded the four CSV templates, validated six rows, committed the batch and recorded an additional receipt. SQLite held five master-change events. The review form saved a note containing literal Markdown and HTML without creating the corresponding link or element. The timed login form returned after lockout. Ten desktop/mobile screens were smoke-tested; this is not exhaustive button coverage. The programmatic vendor form requires operator confirmation.
- Switching to history during a four-second delayed synthetic extraction initially stranded the run. After the fix, the same Chrome sequence with a real PDF left a failed, held run, zero invoices and no page exception. App-owned upload staging now uses memory. Concurrent activity can defer reconciliation to the next rerun.
- Original live evidence covers 17 invoices, with a subsequent five-case live recheck. This release reran all 17 locally. Three new document instruction variants use a stubbed provider. Rich-content DOM checks cover the review note surface. See [case-by-case results](../../EDGE_CASE_MATRIX.md) for scope.
- Linux x86-64 Python 3.13 dependency resolution succeeded using binary wheels. Native Linux and hosted startup were not exercised. SQLite history and process-local budget may reset on Community Cloud. This is a synthetic evaluator demo; confidential records, durable production AP, individual identities and payment execution require a different operating environment.

[Individual regression results](test-results.xml) · [Cloud setup and secrets](../deployment.md) · [Candidate recording](../recording.md)
