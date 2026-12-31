# GuestPulse staff app and one-property rehearsal

Guests use the property QR link in their browser. Staff can open the same
GuestPulse portal in a browser or install it on their device. Installation uses
the current account and property permissions. The app needs a connection to view
feedback or save a change. It shows a generic offline screen and does not cache
feedback, sign-in requests or reports.

## Run a fictional walkthrough

Start the connected preview from the repository root.

```powershell
python pilot/demo.py --property villa_adriatic_01
```

Choose a temporary staff password. Open the printed product demo URL and sign in
to the staff portal as `demo_staff`. Chromium can preview installation on loopback.
Use **Install staff app** when the browser offers it, or use the browser's install
menu. On an iPhone with access to an approved HTTPS staff URL, open it in Safari,
use **Add to Home Screen**, and enable **Open as Web App** when offered.
[Chromium install criteria](https://web.dev/articles/install-criteria) ·
[Apple installation instructions](https://support.apple.com/en-az/guide/iphone/iphea86e5236/26/ios/26)

The printed loopback links and default QR cards work only on the computer
running GuestPulse. For physical phone testing, use an approved private HTTPS
endpoint trusted by the devices. The local Python preview stays on loopback.
The [deployment gates](DEPLOYMENT.md) apply before any real-property use.

Generate a single Villa Adriatic test card with the optional ReportLab
dependency. Match the origin to the guest URL, including `https://` when testing
local HTTPS. Keep rehearsal cards inside the test session.

```powershell
python pilot/qr_cards.py --property villa_adriatic_01 --output ../villa-adriatic-test-qr.html
```

## Test local HTTPS

The connected demo can use a certificate and private key for both its guest and
staff servers. The standalone staff command accepts the same flags and can be
combined with `--live-test` on a disposable stack.

```powershell
python pilot/demo.py --property villa_adriatic_01 --tls-cert ../guestpulse-test-tls/localhost.pem --tls-key ../guestpulse-test-tls/localhost.key
python dashboard/portal.py serve --live-test --tls-cert ../guestpulse-test-tls/localhost.pem --tls-key ../guestpulse-test-tls/localhost.key
```

Run one of these commands at a time. Use a test certificate trusted by the test
client, with `127.0.0.1` or `localhost` in its subject alternative names to match
the URL you open. The key stays outside the repository. Restrict its file to
the operator account (mode `0600` on POSIX). Local HTTPS uses a host-scoped Secure
staff session cookie. The loopback HTTP preview remains available for development.

## One-property rehearsal checklist

Use the fictional Villa Adriatic property and synthetic feedback. The offline
preview supports guest submission and status updates. Use the disposable
PostgreSQL stack for staff assignments, history and Mailpit alerts. Provision
an editor and viewer for Villa Adriatic. Keep a second fictional property as
an isolation test only.

| Walkthrough | Pass condition |
| --- | --- |
| Guest QR on an iPhone and Android phone | The scan opens the correct property, the guest can choose a language, and a fictional rating appears once in the staff inbox. |
| Staff home-screen launch | The icon opens the staff portal, the editor can sign in, and the staff view fits the screen. |
| Follow-up | The editor assigns the synthetic complaint, marks it resolved, and sees the change in status history. |
| Access | The viewer can read history, write attempts fail, and the secondary property cannot be opened by the Villa account. |
| Offline and sign-out | A fresh offline launch shows the generic offline screen. Signing out clears access until sign-in. |
| Owner review | The editor exports a 7-day CSV containing Villa Adriatic aggregates. Confirm the named manager, response hours, and what the owner needs from the report. |

Record each device, result, and blocker. Before an actual hotel pilot, obtain
the property's approval, verify the release gates, and agree on the guest
notice, data retention and operator ownership. Keep pricing and payment
decisions private until approved.
