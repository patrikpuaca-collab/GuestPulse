#!/usr/bin/env python3
"""Read-only local Compose safety checks. Not a production certification."""
import argparse
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def strong(value):
    # Minimum-length and obvious-placeholder check, not an entropy measurement.
    return isinstance(value, str) and len(value) >= 24 and not re.search(r"replace_with|placeholder|changeme|password|example", value, re.I)

def inspect(config, workflow):
    errors, warnings = [], []
    services = config.get("services", {})
    if not isinstance(services, dict):
        return ["Resolved services are invalid"], warnings
    for need in ("postgres", "n8n", "mailpit"):
        if need not in services:
            errors.append(f"Missing local service: {need}")
    for name, service in sorted(services.items()):
        if not isinstance(service, dict):
            errors.append(f"Invalid service definition: {name}")
            continue
        if service.get("privileged") or service.get("network_mode") == "host":
            errors.append(f"{name}: privileged or host-network mode")
        for port in service.get("ports", []) or []:
            if not isinstance(port, dict) or port.get("host_ip") not in ("127.0.0.1", "::1"):
                errors.append(f"{name}: published port not explicitly loopback-only")
        for mount in service.get("volumes", []) or []:
            if not isinstance(mount, dict):
                errors.append(f"{name}: unresolved mount definition")
                continue
            if any("docker.sock" in str(mount.get(k, "")).lower() or "docker_engine" in str(mount.get(k, "")).lower() for k in ("source", "target")):
                errors.append(f"{name}: Docker socket mount prohibited")
        image = service.get("image", "")
        if image.endswith(":latest") or ":" not in image.rsplit("/", 1)[-1] and "@sha256:" not in image:
            warnings.append(f"{name}: image tag is floating; pin a reviewed digest before production")
    n8 = services.get("n8n", {})
    pg = services.get("postgres", {})
    nenv = n8.get("environment", {})
    penv = pg.get("environment", {})
    if not re.fullmatch(r".+?:[0-9]+\.[0-9]+\.[0-9]+(?:[-.][A-Za-z0-9.-]+)?|.+?@sha256:[0-9a-f]{64}", n8.get("image","")):
        errors.append("n8n: pin an explicit release tag or digest")
    for key in ("N8N_BLOCK_ENV_ACCESS_IN_NODE", "N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS", "EXECUTIONS_DATA_PRUNE"):
        if str(nenv.get(key, "")).lower() != "true":
            errors.append(f"n8n: {key} must be true")
    if str(nenv.get("N8N_DIAGNOSTICS_ENABLED", "")).lower() != "false":
        errors.append("n8n: diagnostics must be disabled for the local pilot")
    if nenv.get("N8N_HOST") not in ("localhost", "127.0.0.1"):
        errors.append("n8n: local host required")
    secrets = [("postgres superuser password", penv.get("POSTGRES_PASSWORD")),
               ("n8n database password", penv.get("N8N_DB_PASSWORD")),
               ("GuestPulse database password", penv.get("GUESTPULSE_APP_PASSWORD")),
               ("n8n encryption key", nenv.get("N8N_ENCRYPTION_KEY"))]
    for label, value in secrets:
        if not strong(value):
            errors.append(f"{label}: missing, short or obvious placeholder")
    values = [v for _, v in secrets if isinstance(v, str)]
    if len(set(values)) < len(values):
        errors.append("Database passwords and encryption key must be distinct")
    if nenv.get("DB_POSTGRESDB_PASSWORD") != penv.get("N8N_DB_PASSWORD"):
        errors.append("n8n DB password mapping mismatch")
    if nenv.get("DB_POSTGRESDB_DATABASE") == penv.get("GUESTPULSE_DB_NAME"):
        errors.append("n8n and GuestPulse data must use separate databases")
    if nenv.get("DB_POSTGRESDB_USER") in (penv.get("GUESTPULSE_APP_USER"), penv.get("POSTGRES_USER")):
        errors.append("n8n must have its own non-superuser database role")
    try:
        age = int(nenv.get("EXECUTIONS_DATA_MAX_AGE", "0"))
        if not 1 <= age <= 168:
            errors.append("n8n: execution pruning period must be 1–168 hours")
    except (ValueError, TypeError):
        errors.append("n8n: invalid execution pruning period")
    if any(nenv.get(k) != "none" for k in ("EXECUTIONS_DATA_SAVE_ON_SUCCESS","EXECUTIONS_DATA_SAVE_ON_ERROR")):
        warnings.append("n8n: execution payload saving is enabled; review retention and disable raw payload saving before real data")
    settings = workflow.get("settings", {})
    if settings.get("saveDataSuccessExecution") != "none" or settings.get("saveDataErrorExecution") != "none" or settings.get("saveManualExecutions") is not False:
        warnings.append("Main workflow export overrides execution-saving defaults; audit imported workflow settings before any real guest data")
    if not all(name in services for name in ("postgres","n8n","mailpit")):
        warnings.append("A complete disposable Mailpit-backed stack is required for end-to-end testing")
    warnings.append("Preflight cannot verify imported SMTP/Sheets credentials, firewall, actual running containers, TLS, backups, tenant authorization or privacy obligations")
    return errors, warnings

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    try:
        root = args.root.resolve()
        # Compose resolves variables from local .env; never print stdout or stderr.
        r = subprocess.run(["docker","compose","--profile","*","config","--format","json"],
                           cwd=root, text=True, capture_output=True, timeout=30, check=True)
        config = json.loads(r.stdout)
        workflow = json.loads((root/"workflows"/"guestpulse_main.json").read_text(encoding="utf-8"))
        errors, warnings = inspect(config, workflow)
    except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
        parser.exit(2, "Preflight could not read local Compose configuration. Check Docker and .env; details withheld to avoid leaking secrets.\n")
    for error in errors:
        print("BLOCK:", error)
    for warning in warnings:
        print("REVIEW:", warning)
    print("LOCAL CONFIG:", "BLOCKED" if errors else "CHECKS PASSED (synthetic only; not production-ready)")
    raise SystemExit(1 if errors else 0)

if __name__ == "__main__":
    main()
