"""Monthly aggregate report for local GuestPulse DB; no raw feedback emitted."""
import argparse
import datetime as dt
import json
import re
import subprocess
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
TOPIC_PATTERNS = {
 "cleanliness": r"\m(dirty|filthy|unclean|mold|mould|stain|stains|prljavo|prljav|nečisto|schmutzig|Schimmel|sporco|sporca|sucio|sucia|moho)\M|汚れ|カビ",
 "noise": r"\m(noise|noisy|loud|buka|bučno|glasno|lärm|laut|rumore|rumoroso|ruido|ruidoso)\M|騒音|うるさい",
 "maintenance": r"\m(broken|leak|leaking|kvar|pokvareno|curenje|kaputt|defekt|guasto|rotto|roto|avería)\M|故障|壊れ",
 "service": r"\m(rude|unhelpful|neljubazno|neljubazan|unfreundlich|unhöflich|scortese|maleducado|grosero)\M|失礼|不親切",
 "wifi": r"\m(wifi|wi-fi|wlan|internet)\M|無線lan",
 "food": r"\m(breakfast|food|doručak|hrana|frühstück|essen|colazione|cibo|desayuno|comida)\M|朝食|食事",
}

def previous_month(today=None):
    today = today or dt.datetime.now(dt.timezone.utc).date()
    return (today.replace(day=1) - dt.timedelta(days=1)).strftime("%Y-%m")

def month_bounds(month):
    if not isinstance(month, str) or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month):
        raise ValueError("Month must be YYYY-MM")
    start = dt.date.fromisoformat(month + "-01")
    end = dt.date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return start.isoformat(), end.isoformat()

def query(month):
    start, end = month_bounds(month)
    # Strictly validated ISO dates and constant patterns only; the raw text never leaves PostgreSQL.
    topics = ",\n".join("COUNT(*) FILTER (WHERE rating <= 3 AND feedback_text ~* $re$" + pattern + "$re$)::int AS " + name for name, pattern in TOPIC_PATTERNS.items())
    return f"""BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '10s';
SET LOCAL TIME ZONE 'UTC';
SELECT COALESCE(json_agg(row_to_json(a)), '[]'::json) FROM (
 SELECT property_id, COUNT(*)::int AS feedback_count,
 ROUND(AVG(rating), 2) AS average_rating,
 COUNT(*) FILTER (WHERE sentiment = 'happy')::int AS positive,
 COUNT(*) FILTER (WHERE escalate_to_manager)::int AS escalated,
 COUNT(*) FILTER (WHERE urgent_flag)::int AS urgent,
 {topics}
 FROM guestpulse.events
 WHERE submitted_at >= DATE '{start}' AND submitted_at < DATE '{end}'
 GROUP BY property_id ORDER BY property_id
) a;
ROLLBACK;
"""

def fetch(month):
    result = subprocess.run(["docker", "compose", "exec", "-T", "postgres", "psql", "-X", "-qAt",
        "-v", "ON_ERROR_STOP=1", "-U", "guestpulse_app", "-d", "guestpulse"],
        cwd=PROJECT, input=query(month), encoding="utf-8", capture_output=True, timeout=15, check=True)
    rows = json.loads(result.stdout)
    if not isinstance(rows, list):
        raise ValueError("Unexpected database response")
    return {"month": month, "rows": rows, "source": "local"}

def demo(month):
    month_bounds(month)
    return {"month": month, "source": "fictional", "rows": [
        dict(property_id="villa_adriatic_01", feedback_count=84, average_rating=4.18, positive=65, escalated=8, urgent=2, cleanliness=5, noise=9, maintenance=3, service=2, wifi=4, food=1),
        dict(property_id="hotel_lavanda", feedback_count=126, average_rating=4.42, positive=105, escalated=6, urgent=1, cleanliness=4, noise=3, maintenance=2, service=3, wifi=2, food=8),
        dict(property_id="marina_boutique", feedback_count=62, average_rating=3.92, positive=42, escalated=11, urgent=3, cleanliness=8, noise=5, maintenance=6, service=3, wifi=2, food=3),
    ]}

def format_text(report):
    lines = [f"GuestPulse monthly report — {report['month']} UTC ({report['source']})",
             "Topic counts are keyword mentions in ratings 1–3, not verified complaints. Categories may overlap.", ""]
    if not report["rows"]:
        lines.append("No feedback in this month.")
    for row in report["rows"]:
        lines.extend([f"{row['property_id']}: {row['feedback_count']} events; average {row['average_rating']}/5",
                      f"Positive: {row['positive']}; escalation flags: {row['escalated']}; urgent flags: {row['urgent']}"])
        ranked = sorted(((row[k], k) for k in TOPIC_PATTERNS), reverse=True)
        lines.append("Topic mentions: " + (", ".join(f"{topic}: {count}" for count, topic in ranked if count) or "none detected"))
        lines.append("")
    return "\n".join(lines)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month", default=previous_month())
    parser.add_argument("--demo", action="store_true", help="fictional data, no DB")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        report = demo(args.month) if args.demo else fetch(args.month)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, "Monthly report unavailable: check month and local database.\n")
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else format_text(report))

if __name__ == "__main__":
    main()
