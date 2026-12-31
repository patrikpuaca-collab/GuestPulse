# Sprint 11 — private local hotel staff portal

**Synthetic preview only.** An operator provisions accounts for fictional
properties. Staff can switch between assigned properties and view aggregate
feedback for one property at a time. No public sign-up, real hotel data, public hosting,
production tenant isolation claim or paid identity service.

## Start the portal on your PC

From the repository root, using Python 3.10+ (no extra packages):

```powershell
python dashboard/portal.py create-account --username villa_staff --property villa_adriatic_01
python dashboard/portal.py create-account --username lavanda_staff --property hotel_lavanda
python dashboard/portal.py serve
```

The account command prompts privately for a password and confirmation.
Choose a unique password of at least 14 characters (128 max); don't put
passwords in command arguments, screenshots or GitHub. Open
http://127.0.0.1:8767 and sign in. The default mode uses fictional analytics.
The [staff app guide](../pilot/STAFF_APP_PILOT.md) covers installation and
optional loopback HTTPS using `--tls-cert` and `--tls-key`.
Sign out when finished. To disable a local account:

```powershell
python dashboard/portal.py disable-account --username villa_staff
```

Disabling prevents access from existing sessions on their next request.
Accounts are stored outside the repository in a private local SQLite file
(default `~/.guestpulse/portal/accounts.sqlite3`). POSIX file mode is checked;
on Windows restrict the directory and file with your OS user permissions.
Use `--accounts /absolute/private/path.sqlite3` **before** the subcommand
to use a different local file (must not be inside this repo). There is no
password reset UI: a local administrator can disable an account and provision
a new one. Sign-in attempts are globally limited to twelve per minute; avoid
using the local server as a public identity provider.

## Assign an additional property

The local operator can grant or revoke access to any additional fictional property.

```powershell
python dashboard/portal.py grant-property --username villa_staff --property hotel_lavanda
python dashboard/portal.py revoke-property --username villa_staff --property hotel_lavanda
```

Reload the portal to update the property selector. Each summary and CSV request
checks the account's current property assignments. Revoking an additional
assignment blocks subsequent requests in existing sessions. Disable the account
to remove all access, including its primary property. CSVs already downloaded
remain on the user's device.

Existing SQLite account databases gain a separate table for additional access
on first open. Their original property remains the default. The account file's
local OS permissions control who can administer assignments.

## Choose who can edit each property's inbox

| Inbox role | Permissions at the assigned property |
| --- | --- |
| Editor | Read feedback and history, change status, assign feedback to an editor |
| Viewer | Read feedback and history |

Both roles keep access to that property's analytics and aggregate CSV. The
operator sets roles per property using the local account database. Existing
primary and additional property access retains the editor role during the SQLite
upgrade. New accounts and additional grants default to editor. Repeating a grant
without `--role` keeps the member's current role.

```powershell
python dashboard/portal.py set-property-role --username villa_staff --property villa_adriatic_01 --role viewer
python dashboard/portal.py grant-property --username villa_staff --property hotel_lavanda --role editor
```

Role changes take effect on subsequent requests in current sessions.
The inbox shows current permissions after refresh.

## Test real aggregate reads on a disposable stack

After the existing synthetic-only Mailpit/n8n/PostgreSQL stack is verified:

```powershell
python dashboard/portal.py serve --live-test
```

The server checks a selected property against the account's assignments before
querying PostgreSQL. SQL is fixed with an escaped psql variable, read-only transaction,
10-second statement timeout and a property predicate. The 90-day result
contains only aggregate fields; unexpected property IDs or fields fail closed.
Properties without fixture data show an empty report. The browser never
receives account hashes, tokens in JSON, guest names, email addresses or raw
feedback. It supports the last 7/30/90 days and daily, rating and sentiment views.

The same mode opens the PostgreSQL-backed **Feedback inbox**. Submit from the
[synthetic QR gateway](../pilot/README.md#full-synthetic-integration-local-disposable-stack),
select the staff property, and refresh. The inbox displays the latest 100 events
for that property with reserved `@example.invalid` addresses. It reads stored
classification flags and keeps the status, revision, last editor and edit time.
Existing synthetic events appear as open until changed. CSV remains aggregate-only.

Choose an active property editor from **Assigned staff** and select **Save assignment**.
Choose **Unassigned** to clear it. Staff from another property appear only if the
operator grants them editor access to this one. Revoking access, switching to viewer,
or disabling an account removes it from the assignment list. A prior assignment stays visible until
staff reassign or clear it.

Open an entry's **Status history** to see changes newest first, with the old and
new status, editor and time. Assignment edits and unchanged status submissions
leave the status history alone. History starts when migration 004 is applied.
Existing statuses and revisions are preserved. Status and assignment edits share
a revision, so stale edits must refresh before saving again.

Fresh disposable stacks apply migrations 003 and 004 at initialization. For an
existing **disposable synthetic** volume, stop the staff portal and apply both
in order from the repository root before restarting it. These commands use the
default local database and administrator names.

```powershell
Get-Content -Raw sql/003_synthetic_feedback_follow_up.sql | docker compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d guestpulse
Get-Content -Raw sql/004_synthetic_inbox_assignment_history.sql | docker compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d guestpulse
```

The portal checks staff property grants before choosing a fixed PostgreSQL
login. Each login can execute the inbox functions for its own fictional
property. The functions restrict the exposed columns and use the database
session's login to select the property. The logins have no direct table grants.
The portal validates both the editor and assignee against the local account directory.
PostgreSQL logins enforce property scope. The portal enforces the staff member's
viewer or editor role before making a database write.
PostgreSQL records each actual status transition in the same transaction as the update.
The disposable container's local socket and Docker access are trusted operator
interfaces. Keep its default TCP password authentication and loopback binding.

**Do not run the original `dashboard/server.py --live` alongside the staff
portal on shared systems.** That development-only admin dashboard has
unauthenticated aggregate endpoints. The portal is a separate server on
8767 and does not expose those endpoints or the review assistant.

## Understand the analytics source

The standalone portal labels its generated example dataset as `fictional`. The
disposable PostgreSQL aggregate mode is `synthetic-live`. The [connected offline
demo](../pilot/README.md) uses `linked-demo` and adds a property-scoped feedback
inbox. It uses SQLite for ratings and status edits, with optional persistence
across launches. Each inbox read and status change checks current property
assignments. A revision check prevents concurrent editors from overwriting one
another's changes. Comments and email addresses are discarded. The linked demo
suppresses previous-period comparisons.

## Download a CSV report

Select 7, 30 or 90 days and choose **Export CSV**. The authenticated server
generates a fresh property-scoped snapshot (which can differ from the displayed
snapshot if new feedback arrives). It includes one row per UTC date, including
today (potentially partial) and days with zero feedback. Columns contain data
mode, total feedback, count-weighted average rating (blank when empty), urgent
and escalation flags, review eligibility (not a count of invitations sent),
rating 1–5 counts and positive/neutral/negative sentiment counts. The filename
identifies the fictional property, mode and inclusive date range. No raw guest
details, comments or staff identity are exported. Source records with unexpected
fields, date, property, type or classification are rejected; a UTC date rollover
during a database read can require a refresh. Downloaded files remain on the
device after sign-out: keep them private and delete when no longer needed.
Synthetic data only; **do not use with real guest information**.

## Security model and limits

- Password verifiers use scrypt, independent random salts and constant-time
  comparison. Unknown valid-format usernames still exercise the hash.
- Random session tokens are stored as hashes in process memory, rotate on
  sign-in, expire after 30 minutes and are revoked on logout. The HttpOnly,
  SameSite=Strict cookie uses a separate host-scoped Secure name when local
  HTTPS is enabled. The loopback HTTP preview uses its original cookie name.
  Cookies do not isolate TCP ports. Other apps on the
  same localhost hostname, OS access and local administrator access are
  outside this prototype's trust boundary.
- Local Host/Origin checks, forwarded-header rejection, no-store responses,
  size/worker bounds, and login throttling are defenses, not public auth.
- The aggregate portal checks property at the application layer. The
  PostgreSQL inbox also scopes each function call to the database login.
  Production identity lifecycle, broader database isolation,
  MFA, recovery, audit logging, session management across workers, encrypted
  backups, production TLS ingress, distributed rate limits and authorization review remain
  required before real deployment. Small aggregates can still identify people.
- Actual live testing uses synthetic fixtures. No hotel/customer account
  or data is provisioned automatically. Do not expose this service.

## Tests

```bash
python -m unittest discover -s dashboard -p 'test_portal.py'
node --check dashboard/portal.js
```

The disposable integration workflow creates two synthetic property accounts,
reconciles scoped totals with PostgreSQL and checks cross-property denial,
grant and revocation without signing out. It also checks direct database
privileges, races two status edits against one revision, and restarts the
disposable PostgreSQL container and portal before reading the saved status,
assignment and history. It verifies disabled staff, cross-property assignment
and history denial, and viewer/editor changes and revocation inside an existing session.
