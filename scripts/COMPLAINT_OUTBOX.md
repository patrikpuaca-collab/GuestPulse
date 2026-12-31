# Synthetic complaint delivery

The local webhook stores each accepted feedback event in PostgreSQL. An insert
trigger enqueues qualifying complaints in the same transaction. A rollback
leaves neither record. Webhook retries use the existing event idempotency key.
The outbox also allows one complaint job per saved event.

The trigger accepts classified complaints from the three fictional demo
properties with reserved example addresses. The worker uses one loopback
Mailpit SMTP endpoint and verifies its greeting. It sends to a fixed reserved
address such as `manager+hotel_lavanda@example.invalid`. The notification
contains the property, rating, sentiment, urgent flag and inbox reference.
It omits contact details and free-text comments. Keep Mailpit's relay disabled.
Consent-based public review invitations still use the existing workflow.

## Run on a disposable stack

New disposable volumes apply migrations 005 through 007 at initialization. For an existing
disposable volume, unpublish the old n8n workflow before applying the migration
so direct manager mail and the outbox cannot both handle the same new event.
Then import and publish the updated workflow using the existing disposable
credentials. The migration only queues new events.

```powershell
Get-Content -Raw sql/005_synthetic_complaint_outbox.sql | docker compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d guestpulse
Get-Content -Raw sql/006_synthetic_complaint_operator.sql | docker compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d guestpulse
Get-Content -Raw sql/007_synthetic_complaint_operator_alerts.sql | docker compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d guestpulse
python scripts/complaint_worker.py --synthetic
```

The worker uses the default `guestpulse` database in the Compose container.
It serves no network port. Leave it running while testing intake. Stop with
Ctrl+C. `--once` handles at most one available job and `--drain` handles
all work that is currently due. The worker polls complaints and operator alerts.
Use `--alerts-only` to process just operator alerts. Match `--smtp-port` and `--api-port` to the
published Mailpit ports when those differ from 1025 and 8025.

## Retry and recovery behavior

| State | Behavior |
| --- | --- |
| Pending | A worker can claim the job when it becomes due. Confirmed connection or SMTP refusal failures retry after 5, 10, 20 and 40 seconds. |
| Claimed | One worker holds a timed claim. Another worker can reclaim it if it expires before SMTP delivery starts. |
| Sending | The worker can record SMTP acceptance. After an interrupted send, a worker checks Mailpit using the job's stable Message-ID. |
| Sent | SMTP accepted the message or Mailpit confirmed a matching capture. The worker skips it. |
| Failed | Five attempts were used. An operator can queue one new retry cycle for a confirmed connection failure or SMTP rejection. |
| Uncertain | Mailpit could not confirm exactly one capture following an interrupted send. The worker holds the job for review. |

Database claims use row locks and a fresh lease token each time. A stale
worker cannot acknowledge another worker's claim. If the Mailpit search is
temporarily unavailable, reconciliation retries. SMTP cannot atomically
commit with PostgreSQL, so an unconfirmed send is held instead of risking
a duplicate. Keep the Mailpit capture history while testing recovery.
[Mailpit Message-ID search](https://mailpit.axllent.org/docs/usage/search-filters/)

## Automatic operator alerts

When a complaint reaches **Failed** or **Uncertain**, PostgreSQL queues an
operator alert in the same transaction. The usual worker delivers it to the
property's reserved Mailpit address, such as
`operator+hotel_lavanda@example.invalid`. The alert contains the reason, attempt
count, inbox reference, and original complaint Message-ID. Guest identity and
free text stay out of the alert.

The database allows one alert per complaint and delivery cycle. If a later
operator-requested retry cycle also fails, it can create its own alert.
Migration 007 queues alerts once for complaints currently in a terminal
state. On an existing disposable stack that already has migration 006, apply
only 007 and restart the worker using the updated script.

The alert queue uses the same timed claims, backoff and Message-ID reconciliation
as the complaint queue. If an alert itself exhausts its retries or cannot be
confirmed, its record remains available for inspection in
`guestpulse.complaint_operator_alerts`. Alert failures do not generate alerts.

## Review delivery issues in the staff portal

The local account operator can give an active editor delivery access for a
specific fictional property. Select that property in the PostgreSQL staff
portal and open **Complaint delivery issues**. The panel shows the latest 100
failed or uncertain jobs, the reason, attempt count and opaque inbox reference.
It shows a Mailpit Message-ID when delivery is uncertain.

```powershell
python dashboard/portal.py grant-delivery-operator --username lavanda_staff --property hotel_lavanda
python dashboard/portal.py serve --live-test
```

Select **Queue retry** on a confirmed failure to give the existing job up to
five additional attempts. PostgreSQL records the operator and time, and
concurrent clicks can queue only one new cycle. An uncertain or interrupted
job stays on hold. The original delivery identifier stays the same.

Use `revoke-delivery-operator` with the same account and property arguments
to remove access. Removing the property grant or downgrading the editor also
revokes the operator grant. Database functions expose only issues for the
property-specific operator login. The portal checks the staff grant before
using that login.

To inspect the queue in a disposable database:

```sql
SELECT state, last_error, count(*)
FROM guestpulse.complaint_outbox
GROUP BY state, last_error
ORDER BY state, last_error;
```

The existing schema backup includes the queue, while Mailpit captures are
separate. Keep recovery drills isolated from the worker. A restored queue
may describe earlier delivery attempts, so review it before running a worker
against a recovered test stack.
