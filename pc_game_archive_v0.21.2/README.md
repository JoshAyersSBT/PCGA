# PCGA 0.21.2 — global theme inheritance and explicit encode Apply

UI correction for the deployed 0.21.1 compression panel. The panel and home activity indicator now follow global interface theme, light/dark mode, palette, surface style, font, corner radius and TV sizing. Existing compression settings, dirty browser drafts, ingest defaults, queued/running jobs and media are preserved.

## Start an encode

1. Open Control Center → Ingest → HEVC / AV1 compression.
2. Choose the compression profile and filters.
3. Press **Preview & estimate** beneath those filters.
4. Review the count and estimated storage impact, then press **Apply & start encoding (N files)** beside Preview.

The Apply action is always visible. It is disabled until a current preview contains matching files, with an explanation beside it. Changing filters invalidates that preview. Late responses from an outdated preview cannot enable Apply. Repeated clicks cannot submit the same request twice. The estimate is shown alongside the action; the full file list remains paginated below.

**Save defaults** remains separate: it saves future ingest behavior and does not start a bulk encode of existing files. Job percentages and results remain in Compression activity.

## Theme correction

The previous panel used undefined `--panel` / `--border` variables with fixed brown fallbacks, fixed accent/error colors and fixed type/radius overrides. Its fields also missed the shared `.settings-control` wrappers, so the portal's theme, light mode, surface and TV selectors could not reach them.

All fields now use shared settings control markup. The Name filter uses the shared text-input styling. Buttons use shared control classes; checkboxes and progress use the global accent. Extra borders, surfaces and radii read existing portal tokens. Error text inherits the active text color, with a semantic error border. The home indicator participates in the shared settings-card surface styles. Mobile checkbox wrappers keep their intrinsic width so label text does not overflow.

## Install

This patch requires PCGA 0.21.1. Extract it on the Linux appliance and run:

```sh
sudo bash upgrade_to_v0.21.2.sh
```

The versioned ZIP also passes PCGA's native archive layout, but the currently verified server has an existing transient patch-runner timeout, so its direct SSH deployment method is used. `sudo python3 install.py --check` performs preflight without modifying stack files.

Only the portal component markup/CSS/JS and version declarations are patched. The compression service and encoder are not replaced or restarted, and no compression settings are reset or jobs submitted. The control plane restarts to report the new release version; only `pcga-status` is recreated. Originals and media are untouched. The installer verifies hashes, validates structure and Compose, backs up both changed files under `/var/backups/pc-game-archive/v0.21.2-TIMESTAMP`, and restores them if activation fails.

Refresh the portal after deployment to load the new inline UI.

## Validation

`python3 -m unittest discover -s tests -p test_patch.py -v` verifies guarded/idempotent patching, preservation of all other portal Python code, shared theme markup, absence of hard-coded component colors/fixed pixel typography, and a persistent Apply control outside hidden preview results. `node --test tests/settings_behavior.test.cjs` checks the inherited settings draft contract.

The Edge fixture executes the actual portal theme function and compares the new fields against shared reference controls for every interface theme, light/dark mode and all four surface settings (88 combinations). It also checks live palette/font/radius/TV-scale changes, responsive layout, draft preservation, revision conflicts, non-mutating preview, stale preview invalidation, pagination, duplicate-click suppression and progress. The fixture stubs unrelated media/background behavior and compression API data; it does not transcode user media. Screenshots and the browser result are under `validation/`.

To rerun browser checks: `npm install --ignore-scripts`, then `npm run test:browser`. Set `PLAYJS_BROWSER` to an installed Chromium-family executable if Windows Edge is unavailable.
