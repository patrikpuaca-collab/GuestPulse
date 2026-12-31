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

New disposable volumes apply migration 005 at initialization. For an existing
disposable volume, unpublish the old n8n workflow before applying the migration
so direct manager mail and the outbox cannot both handle the same new event.
Then import and publish the updated workflow using the existing disposable
credentials. The migration only queues new events.

```powershell
Get-Content -Raw sql/005_synthetic_complaint_outbox.sql | docker compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d guestpulse
python scripts/complaint_worker.py --synthetic
```

The worker uses the default `guestpulse` database in the Compose container.
It serves no network port. Leave it running while testing intake. Stop with
Ctrl+C. `--once` handles at most one available job and `--drain` handles
all work that is currently due. Match `--smtp-port` and `--api-port` to the
published Mailpit ports when those differ from 1025 and 8025.

## Retry and recovery behavior

| State | Behavior |
| --- | --- |
| Pending | A worker can claim the job when it becomes due. Confirmed connection or SMTP refusal failures retry after 5, 10, 20 and 40 seconds. |
| Claimed | One worker holds a timed claim. Another worker can reclaim it if it expires before SMTP delivery starts. |
| Sending | The worker can record SMTP acceptance. After an interrupted send, a worker checks Mailpit using the job's stable Message-ID. |
| Sent | SMTP accepted the message or Mailpit confirmed a matching capture. The worker skips it. |
| Failed | Five attempts were used. The row stays available for inspection. |
| Uncertain | Mailpit could not confirm exactly one capture following an interrupted send. The worker holds the job for review. |

Database claims use row locks and a fresh lease token each time. A stale
worker cannot acknowledge another worker's claim. If the Mailpit search is
temporarily unavailable, reconciliation retries. SMTP cannot atomically
commit with PostgreSQL, so an unconfirmed send is held instead of risking
a duplicate. Keep the Mailpit capture history while testing recovery.
[Mailpit Message-ID search](https://mailpit.axllent.org/docs/usage/search-filters/)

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
