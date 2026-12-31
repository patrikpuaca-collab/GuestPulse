#!/usr/bin/env python3
"""Time-limited synthetic GuestPulse preview on a private HTTPS LAN."""
import argparse
from contextlib import contextmanager
import getpass
import ipaddress
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
from urllib.parse import urlencode, urlsplit
import warnings

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pilot import demo, server as guest
from pilot.inbox import DemoStore
from dashboard import portal

PRIVATE_NETWORKS = tuple(ipaddress.IPv4Network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
GUEST_PATHS = ("/feedback", "/feedback.js", "/feedback.css")


def lan_interface(cidr):
    interface = ipaddress.IPv4Interface(cidr)
    if ("/" not in cidr or interface.network.prefixlen > 30
            or interface.ip in (interface.network.network_address, interface.network.broadcast_address)
            or not any(interface.network.subnet_of(network) for network in PRIVATE_NETWORKS)):
        raise ValueError("Provide a usable private LAN address and CIDR prefix")
    return interface


class PhonePreviewHandler(demo.DemoPortalHandler):
    # This listener always uses the offline store, even if a webhook token exists.
    token = None
    demo_mode = "linked-demo"

    def do_GET(self):
        try:
            path = urlsplit(self.path).path
        except ValueError:
            self.send(400, {"error": "Invalid path"})
            return
        if path == "/api/properties":
            if self.local():
                prop = self.server.property_id
                self.send(200, {"properties": {prop: guest.PROPERTIES[prop]}, "mode": self.demo_mode})
        elif path in GUEST_PATHS:
            guest.Handler.do_GET(self)
        else:
            super().do_GET()

    def do_POST(self):
        if self.path == "/api/feedback":
            guest.Handler.do_POST(self)
        else:
            super().do_POST()

    def demo_feedback(self, event):
        if event["property_id"] != self.server.property_id:
            self.send(400, {"error": "Property unavailable in this preview"})
            return
        demo.DemoHandler.demo_feedback(self, event)


class PhonePreviewServer(demo.DemoPortalServer):
    def __init__(self, interface, port, accounts, store, property_id, tls_context):
        if tls_context is None:
            raise ValueError("Private phone preview requires TLS")
        # Validate even programmatic callers before opening a listener.
        interface = lan_interface(str(interface))
        self.lan_network = interface.network
        self.property_id = property_id
        self.store = store
        super().__init__((str(interface.ip), port), accounts, store, tls_context=tls_context, handler=PhonePreviewHandler)
        self.allowed_hosts = (f"{self.server_address[0]}:{self.server_address[1]}",)

    def verify_request(self, request, address):
        return ipaddress.IPv4Address(address[0]) in self.lan_network


@contextmanager
def phone_preview(interface, port, property_id, password, tls_context):
    if property_id not in guest.PROPERTIES or property_id not in portal.PROPERTIES:
        raise ValueError("Unknown fictional property")
    with tempfile.TemporaryDirectory(prefix="guestpulse-phone-") as directory:
        accounts = portal.Accounts(Path(directory) / "staff.sqlite3", create=True)
        accounts.create("demo_staff", property_id, password)
        store = DemoStore(directory)
        server = PhonePreviewServer(interface, port, accounts, store, property_id, tls_context)
        with demo.running(server):
            yield "https://" + server.allowed_hosts[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lan", required=True, help="Local private IPv4 address and prefix, for example 192.168.1.6/24")
    parser.add_argument("--port", type=int, default=8843)
    parser.add_argument("--property", choices=sorted(guest.PROPERTIES), default="villa_adriatic_01")
    parser.add_argument("--minutes", type=int, default=120, help="Preview lifetime, 1 to 480 minutes")
    parser.add_argument("--tls-cert", type=Path, required=True)
    parser.add_argument("--tls-key", type=Path, required=True)
    args = parser.parse_args()
    try:
        interface = lan_interface(args.lan)
        if not 1 <= args.port <= 65535 or not 1 <= args.minutes <= 480:
            raise ValueError("Invalid port or duration")
        tls = portal.staff_tls_context(args.tls_cert, args.tls_key)
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("Temporary demo_staff password (14–128 characters): ")
        with phone_preview(interface, args.port, args.property, password, tls) as base:
            del password
            print(f"Staff app: {base}/")
            print(f"Guest form: {base}/feedback?" + urlencode({"property": args.property}))
            print(f"Synthetic preview ends in {args.minutes} minutes. Press Ctrl+C to stop sooner.", flush=True)
            threading.Event().wait(args.minutes * 60)
    except KeyboardInterrupt:
        return
    except (ValueError, OSError, sqlite3.Error, getpass.GetPassWarning, EOFError):
        parser.exit(1, "Could not start the private preview. Check the LAN address, port, TLS files and password.\n")


if __name__ == "__main__":
    main()
