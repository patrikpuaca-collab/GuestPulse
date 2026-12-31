#!/usr/bin/env python3
"""Generate printable QR cards locally; never contact a QR generation service."""
import argparse
import html
import re
from pathlib import Path
from urllib.parse import urlsplit, urlencode
if __package__:
    from .server import PROPERTIES
else:
    from server import PROPERTIES

def origin(raw):
    url = urlsplit(raw)
    if (url.scheme not in ("http", "https") or not url.hostname or url.username or url.password
        or url.path not in ("", "/") or url.query or url.fragment or not re.fullmatch(r"[a-zA-Z0-9.-]+", url.hostname)):
        raise ValueError("Provide an origin only, without credentials, path, query or fragment")
    if url.scheme == "http" and url.hostname not in ("localhost", "127.0.0.1"):
        raise ValueError("HTTP is restricted to loopback; future deployed links must use HTTPS")
    if url.port is not None and not 1 <= url.port <= 65535:
        raise ValueError("Invalid port")
    return f"{url.scheme}://{url.netloc}"

def link(base, prop):
    if prop not in PROPERTIES:
        raise ValueError("Unknown property")
    return origin(base) + "/feedback?" + urlencode({"property": prop})

def matrix(value):
    # ReportLab's QR encoder produces real QR modules; no external HTTP calls.
    from reportlab.graphics.barcode import qrencoder
    code = qrencoder.QRCode(None, qrencoder.QRErrorCorrectLevel.M)
    code.addData(value)
    code.make()
    return code.modules

def svg(value):
    modules = matrix(value)
    size = len(modules) + 8
    # Four-module quiet zone on every edge; integer module coordinates.
    path = "".join(f"M{x+4} {y+4}h1v1h-1z" for y, row in enumerate(modules) for x, dark in enumerate(row) if dark)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" role="img" aria-label="Feedback QR code"><rect width="{size}" height="{size}" fill="white"/><path d="{path}" fill="black" shape-rendering="crispEdges"/></svg>'

def cards(base, properties):
    base = origin(base)
    section = []
    for prop in properties:
        url = link(base, prop)
        label = html.escape(PROPERTIES[prop]["name"])
        safe_url = html.escape(url, quote=True)
        section.append(f'<section><p class="brand">GuestPulse</p><p class="test">DEVELOPMENT TEST — NOT FOR GUEST DISTRIBUTION</p><h1>{label}</h1><h2>How was your stay?</h2><p>Scan to try our feedback form. / Skenirajte za probni obrazac.</p>{svg(url)}<p class="link"><a href="{safe_url}">{safe_url}</a></p><p>Fictional feedback only. A loopback link works only on the computer running the server.</p></section>')
    return '<!doctype html><html lang="en"><meta charset="utf-8"><title>GuestPulse test QR cards</title><style>body{font-family:system-ui;background:#eef4f1;color:#183d34;margin:20px}section{max-width:480px;background:white;border:1px solid #cadbd4;border-radius:20px;text-align:center;padding:30px;margin:20px auto;break-inside:avoid}h1{font-size:20px}h2{font-size:30px}.brand{font-weight:750;color:#145b4c}.test{color:#7a4b20;font-size:12px}.link{overflow-wrap:anywhere;font-size:12px}svg{width:230px;height:230px;max-width:100%}@media print{body{background:white;margin:0}section{page-break-after:always;border:none;box-shadow:none}section:last-child{page-break-after:auto}}</style><body>'+"".join(section)+'</body></html>'

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8766")
    parser.add_argument("--property", choices=sorted(PROPERTIES), action="append")
    parser.add_argument("--output", default="guestpulse-test-qr-cards.html")
    args = parser.parse_args()
    try:
        result = cards(args.base_url, args.property or sorted(PROPERTIES))
        Path(args.output).write_text(result, encoding="utf-8")
    except ImportError:
        parser.exit(1, "Install the free optional ReportLab package: python -m pip install reportlab\n")
    except (ValueError, OSError) as exc:
        parser.exit(1, f"QR generation failed: {exc}\n")
    print("Saved printable test cards:", args.output)
