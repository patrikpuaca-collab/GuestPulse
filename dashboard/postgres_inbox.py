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
          "status", "revision", "updated_at", "updated_by"}


class PostgresInbox:
    storage_mode = "postgres"

    def query(self, prop, statement, **params):
        role = ROLES.get(prop)
        if role is None:
            raise ValueError("Invalid inbox property")
        command = ["docker", "compose", "exec", "-T", "postgres", "psql",
                   "-X", "-qAtw", "-h", "/var/run/postgresql", "-U", role, "-d", "guestpulse",
                   "-v", "ON_ERROR_STOP=1"]
        for key, value in params.items():
            command += ["-v", f"{key}={value}"]
        result = subprocess.run(
            command, cwd=ROOT, input="SET statement_timeout='8s'; SET TIME ZONE 'UTC';\n" + statement + "\n",
            encoding="utf-8", capture_output=True, timeout=15, check=True,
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
        result = self.query(
            prop, "SELECT guestpulse.inbox_update(:'item_id'::uuid, :'revision'::bigint, :'status', :'actor');",
            item_id=item_id, revision=revision, status=status, actor=username,
        )
        if result not in ("saved", "missing", "conflict"):
            raise ValueError("Unexpected inbox update result")
        return result
