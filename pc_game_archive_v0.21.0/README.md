# PC Game Archive 0.21.0 — Play! PS2 browser integration

Adds experimental PlayStation 2 browser playback to the existing **Console Games** library. RomM remains the source of ROM records, metadata, covers and content. Single-file PS2 ISO, CSO, CHD, ISZ, BIN and ELF records gain a **Play game** action. Native PCSX2 metadata stays available. Other emulator mappings are preserved.

This is the incremental **0.20.0 → 0.21.0** upgrade for the supplied stack. It updates the portal API version, displayed PCGA version and frontend build version to 0.21.0. The original release ZIP and its manifest are unchanged. It has been implemented and tested locally; it has **not been installed on the live appliance**. Install using the commands below; this package is not a fresh installation bundle or a portal-upload release.

## Install on the PCGA Linux server

Extract this package, change into its directory and run:

```sh
sudo python3 install.py --check
sudo python3 install.py
```

The installer verifies bundled checksums, requires the existing 0.20.0 portal APIs, backs up `status/server.py` and `compose.status.yml`, installs a read-only runtime mount, patches the portal and recreates only `pcga-status`. It uses the existing stack's Compose files and container image; no new emulator container or port is needed. Installation requires root, Docker Compose v2 and the existing trusted PCGA HTTPS service. `--check` validates local inputs without changing files; it does not prove that Docker or live RomM is healthy.

The default stack is `/opt/pc-game-archive`; use `--stack /actual/stack` if needed. The installer validates portal and Play! endpoints through the existing CA at `/etc/pc-game-archive/tls/pcga-ca.crt` and canonical local listener `https://127.0.0.1:8443`. Custom TLS listeners need installer adjustment.

After installation, open the trusted **HTTPS** PCGA portal → **Console Games** → **PlayStation 2** → select an image → **Play game** → **Start game**. Existing `/games/play/ROM_ID` bookmarks redirect PS2 records to the new player. If PS2 records are absent, scan the existing library in RomM; this add-on does not copy, rename, import or rescan ROMs automatically.

## Data and browser behavior

The browser fetches metadata from `/api/games/rom/ID`. Disc reads use the existing `/api/games/rom/ID/content/FILENAME` proxy with HTTP byte ranges. RomM credentials remain on the server. Images stay in the canonical RomM library; the browser keeps up to sixteen 1 MiB chunks in memory. ELF loading uses a full download with a 64 MiB limit. An upstream that ignores byte ranges is rejected instead of downloading a multi-gigabyte disc.

The official runtime is hosted locally at `/api/games/playjs/`; gameplay does not load code from a public CDN. Only the isolated player route receives the existing COOP/COEP policy. Use recent desktop Chrome, Edge or Firefox with WebGL 2, SharedArrayBuffer and a trusted HTTPS origin. Keyboard controls follow upstream. Gamepad and touch controls are not implemented by this wrapper.

Play! uses its built-in HLE BIOS; no PS2 BIOS upload is needed. The web emulator is experimental, and native Play!/PCSX2 compatibility does not guarantee browser compatibility. ZIP/7z archives, CUE/M3U playlists, folder records and multi-file ROM bundles are not offered as playable discs. BIN support is for a self-contained image; there is no CUE track assembly.

Saves currently live in the browser page's in-memory filesystem. Use **Controls and compatibility → Download saves** before closing or reloading, and **Restore saves** after preparation and before starting. This exports files under `/home` and `/work`; it does not synchronize saves with RomM. Automatic durable memory-card storage and mobile gameplay have not been validated.

## Recovery

Installation failure restores the original portal and Compose files and recreates `pcga-status`. Versioned runtime assets can remain for retry. Backups are printed under `/var/backups/pc-game-archive/v0.21.0-TIMESTAMP`. To manually roll back, restore `server.py` to `STACK/status/server.py` and `compose.status.yml` to `STACK/compose.status.yml` from the same backup, then use the stack's usual Compose command to recreate only `pcga-status`. Preserve your complete existing `-f` file list. The unused runtime directory may remain.

Reapplying the 0.21.0 upgrade is idempotent. A stock 0.20.0 installer may reject or overwrite the modified portal; roll back this upgrade before rerunning that installer, then reapply afterward. The earlier 0.1.0 development add-on was not deployed and is superseded by this release. The base reference and QR adapter protocol remain identified as 0.20.0 because those components have not changed.

## Validation

```sh
python3 -m unittest discover -s . -p test_integration.py -v
node --test test_disc.mjs
```

The Python integration tests use the bundled unmodified 0.20.0 portal reference. They cover PS2 routing, library visibility, format/folder rejection, absent runtime, native fallback metadata, existing emulators, Compose scope, asset traversal rejection and real HTTP player/asset/content routes with a mock authenticated RomM upstream. Node tests exercise cross-block reads, caching, truncation, unexpected full responses and network failures.

To repeat the browser check, run `npm install --ignore-scripts` and `npm run test:browser`. It defaults to Windows Edge; set `PLAYJS_BROWSER` to a Chromium-family browser executable on other systems. This is a local test server with generated homebrew data; it does not contact the appliance or use a commercial ROM. Node/npm and Playwright are development dependencies only and are not needed to install or run the appliance integration.

`validation/browser-result.json` records a real headless Edge run with the bundled WASM, module workers, the production player CSP, a generated MIPS ELF and a generated ISO containing that ELF. Both reached upstream `Starting...` and produced frame events; the ISO used HTTP 206 reads. The generated program is a CPU loop, not a commercial game or visual rendering benchmark. Live Docker installation/rollback and real RomM credentials, large discs, commercial games, audible output, actual game saves and physical controls remain unverified.

Runtime: official published snapshot from [playjs.purei.org](https://playjs.purei.org/), reports `0.77-17-g1f272327`. [Upstream source](https://github.com/jpd002/Play-) at `1f27232772e484bfb79364b751b84f41f4c87481` was inspected for the API. JS and WASM are pinned by SHA-256 in `manifest.json`; these are downloaded upstream binaries, not a locally reproduced build. See `assets/Play-LICENSE.txt` for the upstream redistribution license.
