# Upgrading and testing PCGA

For a new host, start with the [installation guide](INSTALLATION.md), which explains the guided web setup preview and its current validation limits. After installing a supported version, use [first-run configuration](CONFIGURATION.md) to set up its enabled features.

The latest verified appliance version is **0.22.16**. The latest packaged GitHub pre-release is [0.22.17](https://github.com/JoshAyersSBT/PCGA/releases/tag/v0.22.17).

These are incremental upgrade packages for an existing PCGA appliance. The current repository contains historical snapshots and the 0.21/0.22 upgrade series; the 0.20.0 base installation is a prerequisite for the start of that series. Follow each package’s source-version checks.

The [guided setup preview](../installer/README.md) orchestrates stages through 0.22.4 for recognized 0.20.0+ appliances. It uses the original versioned installers and their checks, checkpoints Archive.org work around worker replacement, and retains a resumable private journal. Use the per-package instructions below for subsequent upgrades.

## Latest source update

On an appliance already running 0.22.16, run the [0.22.17 package](../pc_game_archive_v0.22.17/README.md):

```bash
cd pc_game_archive_v0.22.17
sudo bash upgrade_to_v0.22.17.sh --check
sudo bash upgrade_to_v0.22.17.sh
```

This update identifies cataloged Blu-ray pressings and publishes episodes after verifying the extracted playlist layout.

## 0.22.4 pre-release

See [0.22.4 instructions](../pc_game_archive_v0.22.4/README.md), [classifier rules](../pc_game_archive_v0.22.4/components/rom-classifier.py), and [routing tests](../pc_game_archive_v0.22.4/tests/test_routing.py).

For an appliance already running **0.22.3**, pause active Archive.org imports at a saved checkpoint, extract the 0.22.4 release ZIP, then run:

```bash
cd pc_game_archive_v0.22.4
sudo bash upgrade_to_v0.22.4.sh --check
sudo bash upgrade_to_v0.22.4.sh
```

Resume the imports you paused afterward. Existing review jobs can use **Recheck routing rules**. The installer backs up portal/control/worker code, verifies activation, and restores the previous code if installation fails. Compression workers continue running. Installation requires the existing PCGA appliance, Docker Compose, systemd, Python and FFprobe; see the version’s README for details.

Local validation ran 51 Linux tests: 50 passed and one native FFprobe test was skipped because the local WSL environment lacks FFprobe. Appliance preflight runs that test. Browser checks passed across 88 theme combinations, mobile and TV layouts. [Validation summary](../qa/v0.22.4-local-validation.json).

## Upgrade packages

These packages build incrementally on an existing **0.20.0** appliance. Apply the versions in order, following each version’s requirements. The retained 0.19 folders document earlier releases. Package-local notes record the verification status at the time each package was prepared; the current deployment status is stated above.

| Version | Change |
| --- | --- |
| [0.21.0](../pc_game_archive_v0.21.0/README.md) | Experimental Play! PS2 browser integration using RomM ROM records and content |
| [0.21.1](../pc_game_archive_v0.21.1/README.md) | HEVC/AV1 compression queue, ingest defaults and optional raw NAS backups |
| [0.21.2](../pc_game_archive_v0.21.2/README.md) | Shared settings themes and Apply/start encoding behavior |
| [0.21.3](../pc_game_archive_v0.21.3/README.md) | Partitioned compression workers and per-item progress |
| [0.21.4](../pc_game_archive_v0.21.4/README.md) | Cleaner PC game profiles and uncropped screenshot galleries |
| [0.21.5](../pc_game_archive_v0.21.5/README.md) | Console game profiles, RomM metadata and shared player themes |
| [0.21.6](../pc_game_archive_v0.21.6/README.md) | Correct release-date parsing |
| [0.22.0](../pc_game_archive_v0.22.0/README.md) | Durable Archive.org collection import workflow |
| [0.22.1](../pc_game_archive_v0.22.1/README.md) | Jellyfin music routing and immediate sorting of completed source files |
| [0.22.2](../pc_game_archive_v0.22.2/README.md) | Game-menu scrolling and overlapping-control fixes |
| [0.22.3](../pc_game_archive_v0.22.3/README.md) | Compatible RomM saved-state resume from console game details |
| [0.22.4](../pc_game_archive_v0.22.4/README.md) | Contextual ROM classification before manual review |
| [0.22.5](../pc_game_archive_v0.22.5/README.md) | NAS settings drafts and verified original backups |
| [0.22.6](../pc_game_archive_v0.22.6/README.md) | Shared backup and offload progress |
| [0.22.7](../pc_game_archive_v0.22.7/README.md) | Cold-file protection and verified offload |
| [0.22.8](../pc_game_archive_v0.22.8/README.md) | Shared compression, disc, and NAS activity status |
| [0.22.9](../pc_game_archive_v0.22.9/README.md) | Compact activity strip with live counts and automatic minimization |
| [0.22.10](../pc_game_archive_v0.22.10/README.md) | Full-viewport video and auto-hiding playback controls |
| [0.22.11](../pc_game_archive_v0.22.11/README.md) | Automatic classification of complete multi-disc TV seasons |
| [0.22.12](../pc_game_archive_v0.22.12/README.md) | Combined Jellyfin series overview and episode list |
| [0.22.13](../pc_game_archive_v0.22.13/README.md) | Verified repair for the published Kino’s Journey Blu-ray set |
| [0.22.14](../pc_game_archive_v0.22.14/README.md) | Jellyfin 12 authorization for published TV disc repair |
| [0.22.15](../pc_game_archive_v0.22.15/README.md) | TV library filters, sorting, and series card metadata |
| [0.22.16](../pc_game_archive_v0.22.16/README.md) | Jellyfin TV genre and age-rating metadata fixes |
| [0.22.17](../pc_game_archive_v0.22.17/README.md) | Exact Blu-ray pressing lookup and verified episode splitting |

`manifest.json` and `MANIFEST.sha256` cover package files where supplied. [UPGRADE_PACKAGES.json](../UPGRADE_PACKAGES.json) records original archive hashes. Historical package bytes are preserved so their embedded checksums continue to validate on checkout.

## Tests and included material

Run the classifier backend tests on Linux from the 0.22.4 package folder:

```bash
cd pc_game_archive_v0.22.4
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_*.py' -q
```

For the current import-panel browser check, run `python tools/prepare_browser_fixture.py` from the repository root first. The browser script uses Playwright Core and the Windows Edge executable configured in `tests/browser-archive.cjs`; adjust that path for your machine. The validation summary records the completed local run. Generated test ROM/save fixtures exercise emulator behavior. Game ROM collections, appliance credentials, private keys, SSH configuration and local maintenance logs are excluded from this upload.

Third-party components retain their package-local licenses and attribution, including the bundled Play! runtime. Dolphin browser integration remains excluded because the evaluated fork was not ready for integration.
