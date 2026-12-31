# Sprint 10 — security and deployment readiness gate

## Scope and current decision

**No-go for public or real-guest use.** This is a tested local synthetic stack.
Do not place the Python standard-library server, n8n, PostgreSQL, Mailpit,
dashboard or Ollama directly on the Internet. This document is a rollout
gate, not a production deployment template or security/compliance certification.

## Local safeguards implemented

| Threat | Control | Remaining limitation |
|---|---|---|
| DNS rebinding / cross-origin browser request | Exact loopback Host and POST Origin, reject ambiguous headers and forwarded headers, no CORS | Direct clients on the host can spoof headers; not authentication |
| Request smuggling / oversized input | Single Content-Length and Content-Type, reject transfer/content encodings, exact body length, UTF-8 strict JSON, duplicate keys and deep nesting rejected | Python HTTP parser is not an Internet-facing production proxy |
| Local resource exhaustion | 60 feedback attempts per rolling 60 seconds, 8 active workers, backlog 16, 5-second socket inactivity timeout, Retry-After on overload | Global local budget, not per-tenant/IP; no total request deadline; restart resets budget |
| Credential exposure / SSRF | Fixed loopback upstream, proxy and redirects disabled, token server-side only, bounded response size | Operator must verify actual n8n credential and SMTP configuration |
| Duplicate submission | Browser retains event ID on uncertain outcome. PostgreSQL deduplicates events and queues synthetic complaints transactionally. | No durable replay result. Review invitation delivery remains separate from the outbox. |
| Real guest identity exposure | Only synthetic email domain, no email required without consent, no raw request access logs | Free text can still contain identity; execution payload saving is disabled in Compose and exports; historical copies and other stores remain; no real data allowed |

## Run the local configuration preflight

Create a private local `.env` from the repository template; generate distinct
secrets, pin an exact tested n8n version, and start only the disposable
Mailpit-backed stack as described in the main README. Do not copy real values
into screenshots, issues, or logs.

```bash
python pilot/preflight.py
python -m unittest discover -s pilot -p 'test_*.py'
```

The preflight reads **resolved** Docker Compose configuration, including optional
profiles. It checks loopback-only published ports, disallows privileged mode,
host networks and Docker socket mounts, checks minimum secret length and
distinctness, verifies n8n isolation/settings, and blocks unsafe execution-saving
settings in Compose and every shipped workflow. It also reports image warnings. It never prints credential values or raw Compose output. A pass
means the local configuration satisfies these specific checks only. It does
not verify the actual running containers or imported credentials; the live
synthetic CI tests are separate.

## Execution history privacy

The local stack disables saved success/error/manual/progress payloads in both
Compose and all three exported workflows. The preflight rejects missing or
unsafe values. Existing deployments must recreate the n8n container with the
updated configuration and review or re-import workflows, including any
published versions; exports alone do not change installed workflows.
The obsolete `EXECUTIONS_DATA_SAVE_ON_SUCCESS` .env entry is no longer read.
Older retained executions, database backups, guest feedback rows, Mailpit,
Sheets and logs are not erased by this change. Review those stores separately.
Routine diagnosis should use synthetic fixtures and the application error
records; only enable extra diagnostics in a disposable synthetic environment.
See [n8n execution configuration](https://docs.n8n.io/hosting/configuration/environment-variables/executions/)
and [workflow settings](https://docs.n8n.io/workflows/settings/).

## Production launch gates (all require manual evidence)

1. **Tenant boundaries:** define hotel ownership, authenticated management
   accounts, enforced property-scoped reads/writes, server-side property
   routing. Test cross-property access denial.
2. **Guest ingress:** replace the synthetic-only gateway with a reviewed
   production service behind HTTPS termination; restrict hostnames and
   carefully define proxy trust. Implement distributed rate limits, total
   request deadlines, anti-abuse controls and monitoring. Keep internal
   services on private networks. Test external port reachability independently.
3. **Data lifecycle:** agree on notice, minimization, optional email storage,
   access and deletion requests, retention/deletion for PostgreSQL, backups,
   n8n execution records, sheets, mail and logs. Review imported workflow
   overrides to confirm raw execution saving remains disabled before real data. Confirm
   appropriate privacy/legal review with the hotel; no blanket compliance claim.
4. **Delivery reliability:** configure verified property review URLs and
   recipients, implement durable delivery state and retry/outbox, test
   duplicate suppression including failures between database insert and email.
   Preserve rating-independent review eligibility and explicit opt-in.
5. **Operations:** select a reviewed, supported image version/digest for every
   service; restrict outbound connections, isolate credentials, set resource
   limits, patch regularly. Set documented alerts, ownership, incident response,
   recovery objectives, and maintenance windows.
6. **Backup and recovery:** designate a private encrypted backup destination
   and retention schedule. Take database backups with the PostgreSQL tooling
   matching the deployed version; back up n8n's encryption key and required
   configuration separately with restricted access. Restore to a new isolated
   disposable instance, not over a live database. Verify schema, row counts,
   access roles, workflow imports/decryption and synthetic webhook results.
   Record recovery time and deletion/retention handling. No backup or restore
   has been executed by this sprint.
7. **Pilot sign-off:** obtain property permission, test QR codes on actual
   phones, validate accessibility and translations, test both review consent
   states at all ratings, train staff and define response-time metrics.
   Start only after the security and privacy owners approve.

## Rollback and incident response

Keep the previous tested commit and reviewed image versions. If synthetic
checks fail, stop the test gateway and investigate before restarting.
For a future deployed instance, use an approved change procedure: pause ingress,
preserve necessary evidence without copying raw guest data, rotate compromised
credentials, restore reviewed code/configuration and verify recovery on
synthetic events. Database rollback requires a separate migration/backup plan;
never run destructive volume removal against a real deployment.

**Do not claim real customer adoption, security certification or approval from
Anthropic based on this sprint.** No external service was deployed.
