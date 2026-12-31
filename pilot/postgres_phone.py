"""PostgreSQL storage for the isolated synthetic phone preview."""
import json
import os
from pathlib import Path

from dashboard.postgres_inbox import PostgresInbox


class PhonePostgresStore(PostgresInbox):
    compose_options = ("--project-name", "guestpulse-phone-preview", "-f", "pilot/compose.phone-preview.yml")

    def __init__(self, *, port=None, passfile=None, psql="psql"):
        self.port = port
        self.psql = psql
        if port is not None:
            if not 1 <= port <= 65535 or not passfile or not Path(passfile).is_file():
                raise ValueError("Provide the dedicated loopback PostgreSQL port and a private password file")
            self.psql_env = {key: value for key, value in os.environ.items() if not key.upper().startswith("PG")}
            self.psql_env.update(PGPASSFILE=str(Path(passfile).resolve()), PGCONNECT_TIMEOUT="5")

    def psql_command(self, role):
        if self.port is None:
            return super().psql_command(role)
        return [self.psql, "-h", "127.0.0.1", "-p", str(self.port), "-U", role, "-d", "guestpulse"]

    def accept(self, event):
        result = self.query(
            event["property_id"],
            "SELECT guestpulse.phone_preview_accept(:'event'::uuid, :'rating'::smallint, :'locale', :'invite'::boolean);",
            event=event["event_id"].removeprefix("pilot-"), rating=event["rating"],
            locale=event["language"], invite=str(event["review_invite_consent"]).lower(),
        )
        if result not in ("linked_demo", "linked_duplicate", "full"):
            raise ValueError("Unexpected phone preview submission response")
        return result

    def analytics(self, prop, start, end):
        return json.loads(self.query(
            prop, "SELECT guestpulse.phone_preview_analytics(:'start'::date, :'end'::date);",
            start=start.isoformat(), end=end.isoformat(),
        ))
