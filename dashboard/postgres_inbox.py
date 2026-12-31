"""Restricted PostgreSQL access for the disposable synthetic staff inbox."""
import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
ROLES = {
    "villa_adriatic_01": "guestpulse_inbox_villa_adriatic_01",
    "hotel_lavanda": "guestpulse_inbox_hotel_lavanda",
    "marina_boutique": "guestpulse_inbox_marina_boutique",
}
FIELDS = {"id", "property_id", "received_at", "rating", "language", "flagged",
          "status", "revision", "updated_at", "updated_by", "assigned_to"}
HISTORY_FIELDS = {"revision", "previous_status", "status", "changed_at", "changed_by"}
HISTORY_PAGE_SIZE = 50
DELIVERY_FIELDS = {"id", "property_id", "inbox_id", "received_at", "state", "attempts", "last_error",
                   "manual_retries", "last_retried_at", "last_retried_by", "retryable"}


class PostgresInbox:
    storage_mode = "postgres"
    compose_options = ()
    psql_env = None

    def psql_command(self, role):
        return ["docker", "compose", *self.compose_options, "exec", "-T", "postgres", "psql",
                "-h", "/var/run/postgresql", "-U", role, "-d", "guestpulse"]

    def query(self, prop, statement, *, delivery_operator=False, **params):
        role = ROLES.get(prop)
        if role is None:
            raise ValueError("Invalid inbox property")
        if delivery_operator:
            role = "guestpulse_delivery_" + prop
        command = [*self.psql_command(role), "-X", "-qAtw", "-v", "ON_ERROR_STOP=1"]
        for key, value in params.items():
            command += ["-v", f"{key}={value}"]
        result = subprocess.run(
            command, cwd=ROOT, input="SET statement_timeout='8s'; SET TIME ZONE 'UTC';\n" + statement + "\n",
            encoding="utf-8", capture_output=True, timeout=15, check=True, env=self.psql_env,
        )
        return result.stdout.strip()

    def entries(self, prop):
        rows = json.loads(self.query(prop, "SELECT guestpulse.inbox_entries();"))
        if not isinstance(rows, list) or len(rows) > 100 or any(
            not isinstance(row, dict) or set(row) != FIELDS or row["property_id"] != prop for row in rows
        ):
            raise ValueError("Unexpected inbox response")
        return rows

    def update_status(self, prop, item_id, revision, status, username):
        return self.write_result(
            prop, "SELECT guestpulse.inbox_update(:'item_id'::uuid, :'revision'::bigint, :'status', :'actor');",
            item_id=item_id, revision=revision, status=status, actor=username,
        )

    def assign(self, prop, item_id, revision, assignee, username):
        return self.write_result(
            prop, "SELECT guestpulse.inbox_assign(:'item_id'::uuid, :'revision'::bigint, NULLIF(:'assignee', ''), :'actor');",
            item_id=item_id, revision=revision, assignee=assignee or "", actor=username,
        )

    def write_result(self, prop, statement, **params):
        result = self.query(prop, statement, **params)
        if result not in ("saved", "missing", "conflict"):
            raise ValueError("Unexpected inbox update result")
        return result

    def history(self, prop, item_id, before):
        rows = json.loads(self.query(
            prop, "SELECT guestpulse.inbox_status_history(:'item_id'::uuid, NULLIF(:'before', '')::bigint);",
            item_id=item_id, before=before or "",
        ))
        if rows is None:
            return None
        if not isinstance(rows, list) or len(rows) > HISTORY_PAGE_SIZE + 1 or any(
            not isinstance(row, dict) or set(row) != HISTORY_FIELDS or type(row["revision"]) is not int
            for row in rows
        ):
            raise ValueError("Unexpected inbox history")
        page = rows[:HISTORY_PAGE_SIZE]
        next_before = page[-1]["revision"] if len(rows) > HISTORY_PAGE_SIZE else None
        return {"rows": page, "next_before": next_before}

    def delivery_issues(self, prop):
        rows = json.loads(self.query(prop, "SELECT guestpulse.complaint_delivery_issues();", delivery_operator=True))
        if not isinstance(rows, list) or len(rows) > 100 or any(
            not isinstance(row, dict) or set(row) != DELIVERY_FIELDS or row["property_id"] != prop for row in rows
        ):
            raise ValueError("Unexpected complaint delivery response")
        return rows

    def retry_delivery(self, prop, item_id, username):
        result = self.query(
            prop, "SELECT guestpulse.retry_confirmed_complaint(:'item_id'::uuid, :'actor');",
            delivery_operator=True, item_id=item_id, actor=username,
        )
        if result not in ("queued", "missing", "conflict"):
            raise ValueError("Unexpected complaint retry response")
        return result
