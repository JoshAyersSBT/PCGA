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
