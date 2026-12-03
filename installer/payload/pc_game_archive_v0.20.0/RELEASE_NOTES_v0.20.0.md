# v0.20.0 — self-hosted NetBird and trusted QR pairing

## Version reporting repair — 2026-12-01

Control Center now starts at 0.20.0 and refreshes its version from the portal status. The control plane and its patch ZIP comparison also use 0.20.0, so same-version and older archives are rejected. The full updater installs and restarts both services and verifies both reported versions.

For an appliance already on 0.20.0, extract this refreshed release and run `sudo python3 repair_versions.py --check`, then `sudo python3 repair_versions.py`. This focused repair updates only the portal display and control-plane version, preserves local code outside the recognized portal HTML, backs up both files, restarts the control and portal services, and restores both files if validation fails. Refresh the browser afterward. It does not run the NetBird installer.

- Launch and enable a real local management, signal, relay and STUN stack with a local-auth dashboard. All three images are pinned by digest; secrets, SQLite state and PCGA-issued TLS identity survive retries/reboots.
- Bind only the selected RFC1918 IPv4 address at HTTPS 9443 and STUN UDP 13478. Add the requested `netbird.pcga.<LAN-IP>` DNS alias through the recognized existing PCGA DNS helper; canonical management uses the IP to avoid private-DNS dependencies.
- Require successful trusted HTTPS OIDC discovery and HTTP/2 management RPC, plus running containers, before reporting startup success. A service that is running is still not enrollment-ready until its local API token and mobile group are configured.
- Preserve existing providers, tokens, peer enrollment and media containers. A stable enrollment-management URL survives the host peer helper's temporary enrollment-file cleanup. The peer container receives the PCGA public root without changing the host trust store; an existing running peer must be restarted during a deliberate migration.
- Deliver the public management CA through the certificate-pinned pairing broker, only for its own LAN host. Android 0.6 adds the CA to its native NetBird and private-media TLS trust while retaining hostname/date verification. No Play Services or microG is required.
- Retain the standard full-release upgrade entry points, guarded portal/Compose/helper edits, rollback records, QR lifecycle, HTTPS credential boundary, and the venv/ensurepip/pip recovery fix.

## Scope and validation

This deployment is LAN-only. No public IP, DNS label, reachable gateway or external route is created. Mobile data through Proton requires additional reachable infrastructure and testing; offline saved playback remains available.

The exact pinned stack passed a real disposable Linux CI launch with dashboard, OIDC and TLS/HTTP2 management checks. Local tests cover configuration/provider preservation, identity reuse, readiness failure, DNS/peer guards, venv recovery, rollback, authenticated pairing and existing media journeys. See VALIDATION_v0.20.0.json. Live appliance setup and server-side checks are recorded separately in VALIDATION_SERVER_2026-11-24.json; physical phone enrollment and carrier/Proton handoff remain pending.

Follow README.md for the local administrator password location, management token/group setup and Android 0.6 pairing. Credentials remain on the host; an API/group and the server peer's local enrollment are explicit administrator tasks.

## Login repair and live acceptance — 2026-11-24

Correct the owner seed from plain text to bcrypt and omit static reseeding after the IdP database exists. The prior HTTP-only readiness check did not catch the bad login; CI now completes real local OIDC login and authenticated API access, changes the test owner's password through the official CLI, restarts management, and verifies that the changed password still works. The specified appliance's invalid initial hash was repaired once with guarded backups and its existing password preserved whenever valid. Its local API credential, mobile/server groups and HTTPS-only media policy are configured, its server peer is enrolled, and real pinned QR/key issuance/revocation passes after a management restart. No credentials are included in release artifacts.
