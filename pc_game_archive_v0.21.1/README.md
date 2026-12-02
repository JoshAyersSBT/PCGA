# PC Game Archive 0.21.1 — compression queue and ingest defaults

Incremental upgrade from the deployed **0.21.0** Play! release. Retains Play!, RomM and the existing stack. Adds bulk compression, per-file activity, future ingest defaults and verified original backups to the configured NAS. The new panel uses the shared settings contract in `SETTINGS_INTERACTIONS.md`.

## Install

Upload `pc_game_archive_v0.21.1.zip` in Control Center → System → Install PCGA patch, or extract it on the Linux appliance and run:

```sh
sudo bash upgrade_to_v0.21.1.sh
```

On the currently verified appliance the existing native patch runner times out before executing its installer. The ZIP layout and checksums pass its native validation, but this deployment uses the direct SSH method above. The failed native attempts did not update stack files. Repairing that existing runner is outside this compression update.

The updater verifies checksums, runs the Linux regression suite, validates existing helper APIs and Compose configuration, backs up modified files, updates the portal and host control dispatcher, enables `pcga-compression.service`, and recreates only `pcga-status`. It changes the portal and control version to 0.21.1. The live control's verified legacy 0.19.49 identity is accepted, as are 0.20.0/0.21.0; the portal must already be 0.21.0. Automatic ingest compression, NAS backup and publication all start **off**. Installation does not queue or change any media.

`sudo python3 install.py --check` validates without installing. Requirements are the existing Linux PCGA stack, Python 3.11+, systemd, Docker Compose v2, the trusted portal at `https://127.0.0.1:8443`, the existing PCGA CA, and installed `pcga-low-loss-encode` / `pcga-low-loss-tier` helpers. No new Python runtime dependencies or containers are required.

## Use

Open Control Center → Ingest → **HEVC / AV1 compression**. Choose the output codec, quality and minimum actual savings. Filter by library, minimum file size, source codec, resolution and title/path. Set size to zero and all filters to Any/All to select all eligible files. Current supported inputs are settled managed **MKV** files in Movies, TV and Home Videos, following the existing encoder's storage and stream-preservation rules. Other containers, HDR/Dolby Vision, complex unsupported streams and existing conversion/master records are excluded. HEVC/AV1 sources are excluded unless explicitly included.

**Preview matching files** performs background FFprobe analysis without starting compression or saving defaults. Results show every match in pages of 50. Estimates are explicitly rough codec/quality models, not trial encodes or guaranteed savings. The panel separates smaller playable-copy estimates from actual archive storage: retaining an original and a derivative grows total local usage. NAS backups consume an additional original's size on the NAS. Publishing retains the original locally as a cold master; the existing advanced master offload tools remain available for deliberate reclamation.

**Queue N matching files** queues the reviewed snapshot; new or changed files do not silently join that batch. The worker rechecks each file's size and nanosecond modification time and the existing encoder independently verifies checksums, output streams, duration and chapters. Jobs run serially. They preserve the original during conversion, reject changed inputs and skip outputs below the configured minimum actual savings. Auto publication is a separate explicit option; with it off, copies are staged for manual review using the existing single-item tools below.

Each item shows its phase and encoding/backup percentage. Activity is visible in the panel and a compact home-screen ingest indicator. Jobs continue after the panel closes; queued/waiting jobs can be cancelled. Failed/interrupted jobs can be retried. A worker restart marks active jobs interrupted rather than assuming a prior conversion finished. Settings are snapshotted per job, so later defaults do not rewrite queued work.

## Ingest and raw backups

Enable **Compress newly ingested matching videos automatically**, then **Save defaults**. Existing library files are baselined, including files still settling, and are not implicitly swept into the queue. Newly arriving or changed matching files become eligible after the existing settling delay (normally one hour). Turning the default off stops future discovery; already queued jobs keep running unless cancelled.

Enable **Back up the raw original to NAS before making compressed copies** to copy the original managed MKV before encoding. This means the file presented to the encoder, not a raw optical-disc ISO. The configured NAS must be enabled, mounted at PCGA's managed mount point, match the configured SMB/NFS endpoint, and use Mirror mode. Jobs wait when it is unavailable. A global NAS lock coordinates mount operations, content-addressed filenames preserve prior generations, and the source and remote bytes are SHA-256 checked independently. The worker never deletes the source or the local original master. New backups go to `<NAS>/<base_dir>/media/raw-backups/<library-relative-file>.<sha256>`.

These are opt-in defaults; saving them never starts a retroactive full-library conversion. Individual jobs retain the reviewed backup/publication settings. Disabling backup later does not bypass the backup requirement on already queued jobs.

## Settings interaction standard

Profile/filter/default changes are drafts until **Save defaults**. Cancel reloads saved settings without writing them. Dirty drafts survive refreshes, closing the panel and browser reloads on that browser. Failed saves preserve edits and show persistent inline errors. Concurrent saves from another browser are rejected using revisions; **Reload saved settings** explicitly discards the draft and loads the latest server settings. Polling preserves filters, drafts and keyboard focus. Preview and Queue are separate actions with explicit scope and consequences.

The reusable `PcgaSettingsDraft` helper and documented contract establish the behavior for future panels. Existing unrelated settings panels are preserved; this release does not silently retrofit every old settings flow.

## Recovery and validation

Backups are printed under `/var/backups/pc-game-archive/v0.21.1-TIMESTAMP`, with an owner/mode manifest mapping numbered files to destinations. Installation failure stops the new worker, restores original files and service state, then restarts the old control plane and portal. No media jobs are created during installation. Queue/config data persists separately under `/var/lib/pc-game-archive/compression`; it is root-only and retained for recovery. Existing encoder/conversion/tier manifests are preserved.

Tests: `python3 -m unittest discover -s tests -p test_compression.py -v`; `node --test tests/settings_behavior.test.cjs`. The backend suite passes in Debian with real Linux locks, file copies, hashing and directory fsync; FFmpeg calls are mocked in that suite. `tests/test_real_encode.py` additionally runs a disposable generated-video encode, verified publish, raw NAS backup and rollback when FFmpeg/libx265 is present. NAS mount identity checks are inherited from the existing tier helper; test NAS directories are mocked endpoints, not an actual attached device.

Browser checks use Playwright Core 1.65.1 and an installed Chromium-family browser. Run `npm install --ignore-scripts` then `npm run test:browser` after generating `validation/portal.html` with the installer patch function, or use the bundled validation HTML. Set `PLAYJS_BROWSER` for a non-default browser executable. Checks cover drafts surviving polling/reload, cancel without writes, explicit save, non-mutating preview, pagination, single queue submission, optimistic conflict handling, focus preservation, progress and mobile overflow. Validation screenshots are in `validation/`.
