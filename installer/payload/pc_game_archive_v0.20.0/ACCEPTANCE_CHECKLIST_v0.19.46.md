# v0.19.46 acceptance

## Packaging checks

- Guarded transformations, matching versions, idempotent retries and unknown-edit rejection.
- Simulated image-pull failure restores tracked files and leaves restore.json.
- Raw admin ports bind to loopback; account changes require HTTPS.
- Python/JavaScript syntax and standard builder manifest/ZIP/line-ending checks.

## Pending appliance checks after SSH upgrade

- upgrade.sh completes and control/portal report 0.19.46.
- Audio → Sources reports three running services.
- https://SERVER:8445 opens Soulbeet and appliance sign-in succeeds.
- Set Soulseek account, connect slskd/API key and add /music in Soulbeet.
- Verify an authorized import appears beneath music/soulbeet and in Jellyfin.
- Check theme persistence, TV focus, Control Center and phone header.
- Confirm existing media/game services remain healthy.

Live checks remain pending until run on the appliance.
