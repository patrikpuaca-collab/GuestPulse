"""GuestPulse local backup, integrity verification and isolated restore rehearsal."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
DB = "guestpulse"
PREFIX = ["docker", "compose", "exec", "-T", "postgres"]
TABLES = ("events", "errors", "ai_enrichment")


def run(args, *, source=None, destination=subprocess.PIPE):
    # No shell, no passwords passed on the command line.
    result = subprocess.run(PREFIX + args, cwd=ROOT, stdin=source,
                            stdout=destination, stderr=subprocess.PIPE,
                            timeout=300, check=False)
    if result.returncode:
        # Database stderr could contain sensitive data. Never print it automatically.
        raise RuntimeError(f"Database command failed ({args[0]}, exit {result.returncode})")
    return result.stdout


def private_dir(path, create=False):
    path = Path(path).expanduser().resolve()
    if path == ROOT or ROOT in path.parents:
        raise ValueError("Backup directory must be outside the repository")
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.is_dir() or (os.name == "posix" and path.stat().st_mode & 0o077):
        raise ValueError("Use an existing private directory (POSIX mode 0700)")
    return path


def private_file(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular backup file, not a symlink")
    if os.name == "posix" and path.stat().st_mode & 0o077:
        raise ValueError("Backup file must be private (POSIX mode 0600)")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def make_private(path):
    return os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb")


def manifest_path(archive):
    return archive.with_suffix(".json")


def manifest_object(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("Duplicate backup manifest field")
    return record


def backup(directory):
    directory = private_dir(directory, create=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    archive = directory / f"guestpulse-{stamp}-{uuid.uuid4().hex}.dump"
    manifest = manifest_path(archive)
    created = []
    try:
        with make_private(archive) as dest:
            created.append(archive)
            run(["pg_dump", "-U", "postgres", "-d", DB, "-Fc", "--schema=guestpulse",
                 "--no-owner", "--no-acl"], destination=dest)
            dest.flush()
            os.fsync(dest.fileno())
        if archive.stat().st_size == 0:
            raise RuntimeError("Empty backup")
        # Confirm this is a readable custom archive before publishing the manifest.
        with archive.open("rb") as src:
            run(["pg_restore", "--list"], source=src)
        record = {"format": 1, "database": DB, "file": archive.name, "bytes": archive.stat().st_size,
                  "sha256": digest(archive), "created_utc": stamp}
        with make_private(manifest) as dest:
            created.append(manifest)
            dest.write((json.dumps(record, sort_keys=True) + "\n").encode())
            dest.flush()
            os.fsync(dest.fileno())
        return archive
    except BaseException:
        for file in reversed(created):
            file.unlink(missing_ok=True)
        raise


def verify(archive):
    # Do not resolve the final component; reject symbolic links before opening.
    archive = Path(archive).expanduser()
    directory = private_dir(archive.parent)
    archive = directory / archive.name
    manifest = manifest_path(archive)
    if archive.suffix != ".dump":
        raise ValueError("Expected a .dump file")
    private_file(archive)
    private_file(manifest)
    if manifest.stat().st_size > 8192:
        raise ValueError("Oversized backup manifest")
    try:
        record = json.loads(manifest.read_text(encoding="utf-8"), object_pairs_hook=manifest_object)
    except RecursionError as error:
        raise ValueError("Invalid backup manifest nesting") from error
    if (not isinstance(record, dict) or set(record) != {"format", "database", "file", "bytes", "sha256", "created_utc"}
            or type(record["format"]) is not int or record["format"] != 1 or record["database"] != DB
            or record["file"] != archive.name or type(record["bytes"]) is not int
            or record["bytes"] <= 0 or record["bytes"] != archive.stat().st_size
            or not isinstance(record["sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", record["sha256"])
            or not isinstance(record["created_utc"], str)
            or not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z", record["created_utc"])):
        raise ValueError("Invalid backup manifest metadata")
    try:
        dt.datetime.strptime(record["created_utc"], "%Y%m%dT%H%M%SZ")
    except ValueError as error:
        raise ValueError("Invalid backup manifest creation timestamp") from error
    if record["sha256"] != digest(archive):
        raise ValueError("Backup manifest or SHA-256 integrity check failed")
    with archive.open("rb") as source:
        run(["pg_restore", "--list"], source=source)
    return archive


def sql(database, statement):
    # All callers construct statements from fixed SQL and validated numeric constants.
    data = run(["psql", "-X", "-qAt", "-v", "ON_ERROR_STOP=1", "-U", "postgres",
                "-d", database, "-c", statement])
    return data.decode().strip()


def counts(database):
    statement = "SELECT json_build_object(" + ", ".join(
        f"'{t}', (SELECT count(*) FROM guestpulse.{t})" for t in TABLES) + ");"
    return json.loads(sql(database, statement))


def retention_preview(database, event_days=90, error_days=30):
    if (type(event_days) is not int or type(error_days) is not int or
            not 1 <= event_days <= 3650 or not 1 <= error_days <= 3650):
        raise ValueError("Retention days must be integers between 1 and 3650")
    statement = f"""SELECT json_build_object(
      'event_days', {event_days}, 'error_days', {error_days},
      'events_eligible', (SELECT count(*) FROM guestpulse.events
        WHERE received_at < now() - make_interval(days => {event_days})),
      'errors_eligible', (SELECT count(*) FROM guestpulse.errors
        WHERE occurred_at < now() - make_interval(days => {error_days})),
      'linked_ai_eligible', (SELECT count(*) FROM guestpulse.ai_enrichment a
        JOIN guestpulse.events e USING (idempotency_key)
        WHERE e.received_at < now() - make_interval(days => {event_days})));"""
    # Read-only; no DELETE command or scheduled purge is exposed.
    return json.loads(sql(database, "BEGIN READ ONLY; " + statement + " COMMIT;"))


def drill(archive):
    archive = verify(archive)
    # Scope is deliberately a generated, separate DB, not a user-selected target.
    target = "gp_restore_" + uuid.uuid4().hex
    run(["createdb", "-U", "postgres", "--template=template0", target])
    try:
        sql("postgres", f"REVOKE CONNECT ON DATABASE {target} FROM PUBLIC;")
        with archive.open("rb") as source:
            run(["pg_restore", "-U", "postgres", "-d", target, "--single-transaction",
                 "--exit-on-error", "--no-owner", "--no-acl"], source=source)
        return {"restored_counts": counts(target), "retention_preview": retention_preview(target)}
    finally:
        # Only the database created successfully above is ever dropped.
        run(["dropdb", "-U", "postgres", target])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    save = sub.add_parser("backup")
    save.add_argument("directory")
    for action in ("verify", "drill"):
        sub.add_parser(action).add_argument("archive")
    preview = sub.add_parser("retention-preview")
    preview.add_argument("--event-days", type=int, default=90)
    preview.add_argument("--error-days", type=int, default=30)
    args = parser.parse_args()
    try:
        if args.action == "backup":
            result = {"archive": str(backup(args.directory))}
        elif args.action == "verify":
            result = {"verified": str(verify(args.archive))}
        elif args.action == "drill":
            result = drill(args.archive)
        else:
            result = retention_preview(DB, args.event_days, args.error_days)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Recovery operation failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
