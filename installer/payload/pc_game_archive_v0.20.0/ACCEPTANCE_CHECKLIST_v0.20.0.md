# PCGA v0.20.0 acceptance

## Packaged checks

- Verify the external ZIP SHA-256 and all MANIFEST.sha256 entries.
- Run the focused release, pairing, HTTPS boundary, TV, album and playlist suites; run both Node lifecycle suites and all extracted portal-script syntax checks.
- Check guard refusal, repeat application, retained custom host code, read-only host planning and file/service rollback under injected failures.
- Inspect desktop/mobile Pair a device and NetBird API/group controls using inert fixtures.

## On the intended appliance

- Take the usual appliance backup; run `sudo bash upgrade.sh --check`, then `sudo bash upgrade.sh` from the extracted 0.20.0 root.
- Verify `/api/status` reports 0.20.0, existing media/views/preferences remain present, `pcga-status` is healthy and the pairing service's protected health check passes.
- Confirm a missing API credential or mobile group gives an explicit setup message and produces no QR invitation.
- Save/reuse the server enrollment credential and approved group through HTTPS; verify that HTTP cannot accept it and no credential is returned to the browser or logged.
- Show QR on a connected client; scan with a Google-free Android client on LAN; confirm the server; finish enrollment with Proton active. Check successful redemption, replay rejection, expiry, cancellation and replacement.
- Check camera denial/cancellation and paste recovery; verify no frames or tokens are retained by scanning.
- Reopen/reboot and confirm the server TLS identity/device state and saved media persist. Confirm NetBird/Proton access over mobile data and Wi-Fi transitions under the intended policies.
- Exercise saved playback without connectivity. Test rollback and restoration on a disposable appliance snapshot before production rollout.

Live deployment and device/network acceptance are pending; local fixtures are not a substitute for these checks.

## Self-hosted NetBird acceptance

- Confirm `pcga-netbird-server.service` is enabled after upgrade/reboot; run `sudo /usr/local/sbin/pcga_netbird_server.py status` and verify ready=true, mode=LAN-only, public_reachability=false.
- Confirm only the selected private IP binds 9443/TCP and 13478/UDP; check trusted TLS, dashboard/OIDC and management RPC. Do not bypass certificate checks.
- Sign into the dashboard, change the initial admin password, create the explicit media policy/mobile group and management API token. Save the explicit local management URL in Remote Access. Confirm an existing external token is not silently reused for the local server.
- Deliberately enroll the PCGA peer in the local instance; restart an existing peer container to load the new CA support only when migration is ready. Confirm media policy permits the intended ports.
- Scan with Android 0.6+, approve the server/CA, and test live TLS enrollment and private media through Proton. Check invalid CA, different-host CA, expired certificate and hostname mismatch fail closed.
- Keep the control-plane secrets/database and existing PCGA CA backed up. Retry/reboot must preserve identities. A planned IP change requires explicit migration.
- Before attempting mobile data, provision and verify a reachable route to management/signal/relay. The current LAN-only configuration cannot provide that by itself.
