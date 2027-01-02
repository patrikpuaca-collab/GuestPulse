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
running GuestPulse. Use the private HTTPS phone preview below when testing
physical phones. The [deployment gates](DEPLOYMENT.md) apply before any real-property use.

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

## Test on phones over private Wi-Fi

Use the private LAN listener and the same trusted Wi-Fi network as the PC's
Ethernet or Wi-Fi interface. The listener serves one fictional property.
The guest form and staff app use one HTTPS origin. With PostgreSQL, the
inbox, assignments and status history persist across restarts. Staff
sessions are temporary.

Start the dedicated PostgreSQL service before enabling this mode. Create a
private password file at `../.guestpulse-phone-db-password` from the repository
root. The file stays outside Git. The Compose project uses a separate volume
and has no published database port.

```powershell
docker compose -f pilot/compose.phone-preview.yml up -d --wait postgres
python pilot/phone_preview.py --postgres --lan 192.168.1.6/24 --port 8843 --minutes 120 --property villa_adriatic_01 --tls-cert ../guestpulse-test-tls/lan.pem --tls-key ../guestpulse-test-tls/lan.key
python pilot/qr_cards.py --base-url https://192.168.1.6:8843 --property villa_adriatic_01 --output ../villa-adriatic-phone-qr.html
```

Choose separate temporary passwords when prompted for `demo_staff` and
`demo_frontdesk`. Scan the QR, send a fictional rating, sign in as
`demo_staff`, and assign the item to `demo_frontdesk`. Sign in as
`demo_frontdesk`, change the status, and verify the actor and transition
in the item's history. The QR flow stores a synthetic alias, rating,
language and review consent. It discards the supplied email and free text.
Use `docker compose -f pilot/compose.phone-preview.yml stop postgres` after
the test to retain the volume. The original temporary SQLite mode is
available when the PostgreSQL options are omitted.

For a PC-only browser rehearsal, use the dedicated synthetic database with
Playwright and its Chromium and WebKit browsers installed. The regression
starts a temporary loopback HTTPS preview, uses generated demo logins, and
checks the guest form, assignment and status history in both phone viewports.
The GitHub development checks run the same regression on development pushes.
It restarts the dedicated test database, so run it outside a live rehearsal.
The physical camera and Home Screen installation need a device check.

```powershell
npm install --no-save --package-lock=false playwright@1.66.1
npx playwright install chromium webkit
python scripts/test_phone_preview_postgres.py --browser-check
```

For a native PostgreSQL install, use a dedicated cluster listening only on
`127.0.0.1` with SCRAM authentication. Create a `guestpulse` database and
apply `schema_guestpulse.sql`, migrations `003` and `004`, then `008` from
`sql/`. Set a generated password on each property inbox login used for the
preview and store it in a private libpq password file. Replace `--postgres`
with `--postgres-port <port> --postgres-passfile <path>` and supply
`--psql <path>` if the client is outside PATH.

Replace the example address with the PC's private IPv4 address and prefix. The
certificate must include that exact IP in its subject alternative names, and
the phone must trust its test issuer. Share only the public CA certificate or
the iPhone trust profile through a private transfer. On iPhone, install the
profile and enable trust in **Settings → General → About → Certificate Trust
Settings**. On Android, install the test issuer as a **CA certificate** in
**Security & privacy → Encryption & credentials**. Remove the test trust entry
when the rehearsal ends. [Apple certificate trust](https://support.apple.com/en-us/102390)
· [Android certificate settings](https://support.google.com/pixelphone/answer/2844832)

The listener verifies the exact host and the LAN subnet, uses no upstream webhook
or mail service, and expires at the configured time. If Windows blocks the
connection, use a temporary inbound rule scoped to the listener's program,
local IP, interface, port and the test subnet. Remove that rule when the
listener stops. [Windows firewall rule options](https://learn.microsoft.com/en-us/powershell/module/netsecurity/new-netfirewallrule)

## One-property rehearsal checklist

Use the fictional Villa Adriatic property and synthetic feedback. The
PostgreSQL phone preview supports guest submission, assignment and status
history. Use the authenticated synthetic integration stack to rehearse
complaint routing and Mailpit alerts. Keep a second fictional property
for isolation tests.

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
