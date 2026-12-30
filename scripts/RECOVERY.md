# GuestPulse local disaster-recovery prototype (Sprint 12)

**Scope:** fictional pilot data in the default local Docker Compose stack only. The tool does not delete live records, change the source database, deploy anything publicly, or create a recovery database with a user-selected name. A drill restores a trusted backup into a randomly named disposable database on the same local cluster, checks three table counts, then drops only that temporary database. It requires the default `postgres` superuser and `guestpulse` database names.

## Backup and check

From the repository root, with Docker running:

```powershell
$backupDir = Join-Path $HOME "GuestPulse-private-backups"
python scripts/recovery.py backup $backupDir
```

On Linux/macOS, substitute `"$HOME/GuestPulse-private-backups"`. Copy the exact archive path printed by the tool and run:

```powershell
python scripts/recovery.py verify "C:\path\to\guestpulse-...dump"
python scripts/recovery.py drill "C:\path\to\guestpulse-...dump"
```

The backup is a PostgreSQL custom-format dump of the `guestpulse` schema plus a matching JSON manifest (size, SHA-256, creation time, archive name). Verification requires a complete version-1 manifest with unique fields, valid metadata, and a matching digest before it checks archive readability with PostgreSQL tools. Interrupted dumps are removed on normal exception handling. A crash or power failure can leave an incomplete file without a manifest. Do not schedule restore drills against the real production cluster.

Results contain only aggregate counts, not guest identity. Verification checks integrity and archive readability; SHA-256 is not a signature and doesn't defend against someone replacing both files. Restore only trusted archives you created. A restore executes the archive's SQL. The drill does not grant application access.

## Retention preview

```powershell
python scripts/recovery.py retention-preview --event-days 90 --error-days 30
```

The suggested 90/30 days are example policies for fictional tests, not a legal determination. The preview is read-only and counts old feedback by ingestion date, errors by occurrence date, and optional AI rows linked to old feedback. No SQL DELETE or automatic purge exists in this version. Real retention needs a documented purpose, approved policy, data-subject request handling, access controls, retention of backups and external sinks, and a reviewed deletion procedure.

## Optional automation (operator-controlled)

Schedule only the **backup** command once daily with Windows Task Scheduler (program: the full Python executable path; arguments: absolute `recovery.py backup` plus a quoted private destination; use the repo as Start in). On Unix, use cron with absolute paths and restrictive umask. Do not schedule retention deletion or the recovery drill. Check exit codes and test restoration regularly. No schedule is installed by this repository.

## Limits and safety

- Backups are **not encrypted by this script** and can contain email addresses, booking data, and free text. Use a protected encrypted disk or an encrypted offline backup destination with restricted access. Never upload them to GitHub or world-readable cloud storage. Windows access control must be configured by the operator; POSIX paths and files must be private.
- This is not a complete system backup. The n8n database and workflows' runtime state, encryption key, .env, portal account SQLite database, mail sink, remote Sheets, and other volumes are **not included**. Maintain separate approved, encrypted backups of necessary components, keep secrets separately, and test full environment recovery.
- Owner and ACL grants are deliberately omitted, so a real restore needs audited permissions and the application role configured before service use. The tool cannot replace the actual live database. No real failover, offsite encryption, RPO/RTO guarantee, or GDPR compliance claim.
- Run the rehearsal only in a local disposable environment with sufficient disk space for a second copy, and inspect any leftover `gp_restore_...` databases after an interruption. Do not blindly drop databases.
- GitHub CI uses synthetic records and runs a real PostgreSQL restore, compares counts and retention previews, and verifies a modified file is refused. No backup artifacts are uploaded.

## Tests

```sh
python -m unittest discover -s scripts -p 'test_recovery.py' -v
```
