# GuestPulse development backlog

## What exists

| Area | Branch baseline and limitations |
| --- | --- |
| Guest collection | Six-language form and local QR cards. The connected preview uses SQLite with optional persistence. Disposable n8n/PostgreSQL persists accepted synthetic feedback and deduplicates retries. |
| Staff and reporting | Local operator-provisioned accounts with per-property viewer/editor roles, dashboard, trends and aggregate CSV. The original development dashboard also has an unauthenticated live mode and must stay on a private development machine. |
| Feedback handling | The disposable PostgreSQL inbox has staff assignments and status history. Synthetic complaint notifications use a transactional outbox with retries and Mailpit reconciliation. n8n sends review invitations for any rating when the guest opts in. Review invitations still use direct delivery. |
| AI and summaries | Local draft templates, optional Ollama and a monthly topic-count report. Live model quality, recurrence detection, corrective actions and weekly summaries still need work. |
| Recovery | GuestPulse PostgreSQL schema dump, checksum and disposable restore rehearsal. The tool excludes the account database, runtime configuration and other stores. |
| Dependencies | Python standard library for the main local services, Node for regression checks and optional ReportLab for QR checks. Compose uses moving tags for PostgreSQL and Mailpit and defaults n8n to a moving tag. n8n is source-available under its Sustainable Use License. Keep workflow logic operator-managed and confirm the intended commercial use against the [n8n Community license FAQ](https://github.com/n8n-io/n8n-docs/blob/main/docs/n8n-community-license/license-faq.md). |

## Priorities for the first paying property

| Priority | Deliverable | Acceptance evidence |
| --- | --- | --- |
| P0 | Authenticated production-capable service and tenant boundaries | Enforce hotel membership and staff roles on every operation. Use a scoped database role and enforce tenant access in PostgreSQL. Rehearse denied reads, writes and exports with two fictional hotels. |
| P0 | Guest ingress and data lifecycle | Add HTTPS-ready ingress with explicit property routing, request limits and abuse monitoring. Make contact details optional in the data model, document what is stored, and test retention and deletion across the primary store and backups. Keep external sinks off for the first pilot. |
| P0 | Operational complaint routing | The synthetic stack has a property-scoped issue view, guarded retries, and deduplicated Mailpit alerts. Define approved real recipients, a production delivery provider, and a recovery policy. |
| P0 | Production staff permissions for follow-up | Move the synthetic viewer/editor behavior from the operator's local account database to production tenant membership. Rehearse revocation, audit retention and cross-property denial. |
| P0 | Complete recovery and release gates | Pin verified image versions, use disposable CI, and rehearse a restore that includes the data, account assignments, configuration and a synthetic submission. Record recovery time and improve monitoring before live use. |
| P1 | Guided setup for a single property | Use the installable staff app and synthetic rehearsal checklist. Verify guest QR and home-screen install on physical phones, then rehearse account setup and the manager alert route on approved private HTTPS. |
| P1 | Management reports | Put weekly and monthly trends, recurring issue counts and the existing draft assistant behind staff authorization. Export summaries without identifiers. |
| P2 | Optional local AI | Validate language quality and recurring issue detection on fictional data. Keep template fallback, human approval and the feedback-to-inbox path available with AI disabled. |

## Architecture decision

Use the existing PostgreSQL event store for durable feedback and retain the
local SQLite account store for the synthetic preview. The portal stores
additional property grants in a separate table so existing accounts keep their
primary property. The browser requests one property per summary or export, and
the server reads assignments again on every request. This keeps preview
provisioning simple and allows revocation without reissuing sessions. The
production design must move tenant membership and authorization into the
service and database boundary before handling real guest information.

The minimum pilot slice is one property with a working QR form, durable
feedback storage, private staff access, a follow-up inbox, verified alerts,
aggregate CSV and a recovery rehearsal. Assess paid conversion only after
the [deployment gates](pilot/DEPLOYMENT.md) and the property's sign-off.

The linked demo stores structured fictional ratings and status in SQLite so it
can exercise deduplication, property checks and concurrent edits without Docker.
Analytics and inbox entries read from the same records. The SQLite inbox is
isolated from the production-oriented PostgreSQL backend and the backup tool.

The disposable PostgreSQL inbox reuses ingested events and stores follow-up in
a separate table keyed by property and event. Fixed per-property logins can
call the scoped database functions. Status and assignment writes lock the
follow-up row and check the same revision. A status-change trigger appends the
transition within that transaction. The staff portal uses its local account
directory to validate assignees. The existing event workflow and aggregate
reads keep their current roles.
