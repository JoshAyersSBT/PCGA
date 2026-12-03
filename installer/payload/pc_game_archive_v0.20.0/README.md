# PC Game Archive v0.20.0 — self-hosted NetBird and trusted QR pairing

A full update from the supplied v0.19.76 release, retaining its media, TV, playlists and downloads. It now includes a PCGA-owned NetBird management/signal/relay/STUN service, its local administrator dashboard, and authenticated QR pairing. No Google identity provider or Play Services is required.

## Upgrade

Extract the updated ZIP and run from its top-level directory:

```sh
sudo bash upgrade.sh --check
sudo bash upgrade.sh
sudo systemctl status pcga-netbird-server.service pcga-pairing.service --no-pager
sudo /usr/local/sbin/pcga_netbird_server.py status
```

The recognized v0.19.76 and intact earlier v0.20.0 pairing release are supported. The familiar `sudo python3 upgrade_ui.py` forwards to this installer. Historical setup scripts are retained for reference, not fresh 0.20.0 installation entry points.

Requirements: systemd, Python 3.11+, OpenSSL, curl with HTTP/2, Docker Compose v2, existing PCGA secure-context provisioning, and outbound access for pinned container images and Python dependencies. Debian/Ubuntu venv support is repaired automatically when an unused runtime is incomplete; a broken active runtime requires explicit recovery. Read-only `--check` installs nothing. Use `--lan-ip PRIVATE_SERVER_IP` if needed. Reserve that address in DHCP: the local control-plane identity refuses a silent address change.

The update guards recognized portal/helper/Compose changes, prepares the Python runtime, and backs up tracked files/modes/owners under `/var/backups/pc-game-archive/v0.20.0-*`. It starts and enables `pcga-netbird-server.service` and `pcga-pairing.service`, then recreates only `pcga-status`. Existing active PCGA LAN DNS is refreshed for the NetBird alias. Activation must pass portal, pairing, OIDC and TLS/HTTP2 management health checks. Failure restores tracked files and previous service states. Newly provisioned identities, persistent databases and installed dependencies remain for safe retries. Existing media containers and the enrolled host NetBird peer are not restarted or migrated automatically.

## Finish local NetBird setup

1. Open `https://SERVER_LAN_IP:9443` using a browser that trusts the existing PCGA CA. This is the canonical endpoint. `netbird.pcga.SERVER_LAN_IP` is an alias served by PCGA LAN DNS and redirects to that numeric endpoint; it is not public DNS.
2. Sign in as `admin@pcga.local`. Read the initial password locally with `sudo cat /etc/pc-game-archive/netbird-server/admin-password`. Keep it out of chat and change it in the dashboard. The root-only seed file is retained for repeat installation and is not updated by later password changes.
3. Create the intended mobile access group and media policy in this local NetBird instance. Create a management API token permitted to create/revoke setup keys. This is a management token, not a reverse-proxy token.
4. In the trusted PCGA HTTPS portal, open **Control Center → Remote Access**. Explicitly enter `https://SERVER_LAN_IP:9443` as the management URL, the local API token, and the **Mobile access group ID**, then **Save enrollment & pairing**. Existing external credentials are preserved until you explicitly choose the local provider; the installer does not silently send them elsewhere.
5. The PCGA server's peer must also be enrolled in this same NetBird instance and covered by the intended media policy. A fresh peer uses the supplied container entry point, which trusts the PCGA CA inside that container. For an already-running peer, plan migration explicitly; once ready, restart only `pcga-netbird` to load that trust support before enrolling with a local setup key. Existing peer enrollment is never reset by this upgrade.

Service health and enrollment readiness are separate. Until the API token and explicit group are saved, the pairing daemon refuses invitations and enrollment. No broad network policy or administrative token is guessed or auto-created.

## Pair Android

Use **PCGA Android 0.6.0 or later** for this private-CA deployment. Version 0.5 supports the v1 QR format but lacks the native private-CA binding. On a connected trusted browser choose **Pair a device → Show pairing QR code**. On Android choose **Scan pairing QR code**, scan, and confirm the server and in-app CA trust. Initial pairing requires the same LAN and Proton's LAN access setting.

The QR carries the server identity, TLS leaf pin and a five-minute one-use invitation. Only that pinned HTTPS broker can supply the public CA for its own private management IP. The app adds it to its NetBird/media trust; hostname and certificate validity checks remain enabled. No Android-wide CA installation or Play Services/microG is required. The broker retains the administrative token on the host and issues scoped, one-use setup keys. Codes support expiry, replacement, cancellation and redemption feedback.

## LAN-only reachability

There is currently no public IP or reachable external endpoint. This control plane works on the LAN; naming it does not make it reachable over mobile data. App-level NetBird through Proton still requires a route to management/signal/relay when away. A reachable gateway/endpoint and separate Proton/carrier acceptance are required before claiming off-LAN access. Previously saved media remains playable offline.

Only the chosen private address binds TCP 9443 and UDP 13478 for NetBird; pairing uses TCP 8446 and mDNS UDP 5353. Restrict these to the trusted LAN. Firewall rules are not changed. The existing HTTPS Control Center trust boundary still applies.

## Configuration, recovery and evidence

Control-plane identity/config is root-only under `/etc/pc-game-archive/netbird-server`, persistent state is under `/var/lib/pc-game-archive/netbird-server`, and its Compose stack is under `/opt/pc-game-archive/netbird-server`. Combined server 0.81.3, dashboard and nginx are pinned by digest. It reuses the PCGA root CA without rotating it. The local administrator, cookie, relay and store secrets persist across restarts.

Pairing config is `/etc/pc-game-archive/device-pairing`, root-owned and dedicated-group-readable; private key/API credential remain restricted. Standalone legacy `/etc/pcga-pairing` identities require explicit migration. `python3 upgrade_pairing.py --source /path/to/server.py --output /tmp/server-0200.py` writes a review candidate only. Keep the backup path printed by installation.

See `VALIDATION_v0.20.0.json`, release notes and acceptance checklist. A disposable Linux CI deployment passed actual HTTPS dashboard/OIDC and HTTP/2 management checks. Live appliance configuration and server-side protocol checks are recorded in VALIDATION_SERVER_2026-11-24.json. Physical phone enrollment and Proton/mobile handoff remain unverified. The Android APK and corresponding source are separate downloads.

## Administrator seed correction (2026-11-24)

The initial local administrator seed now uses bcrypt, as required by the pinned NetBird server. Once its IdP database exists, the generated config omits the static owner seed so later password changes survive restarts. New provisioning requires Linux Python crypt/Blowfish support, or `htpasswd` from `apache2-utils` on newer Python versions. The root-only initial password file remains a recovery reference; changing a password does not rewrite that file.

An already-installed early 0.20.0 instance with the invalid plain-text seed needs its existing owner hash repaired once using the same-version official `admin user change-password --password-file -` command after removing the malformed static seed. Back up the configuration and SQLite databases first. Do not reset a valid changed password. The instructed appliance was repaired with these guards and now passes actual owner login, local peer reconnect, QR redemption/replay refusal, and one-use key creation/revocation tests. See VALIDATION_SERVER_2026-11-24.json. Physical Android enrollment and off-LAN Proton/carrier access remain unverified.
