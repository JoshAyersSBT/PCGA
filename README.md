# PCGA — PC Game Archive

**A self-hosted Linux appliance for organizing, preserving, and enjoying your games and media.**

PCGA brings PC games, console games, movies, TV, music, and photos together through a shared web portal. It connects the work behind a home library—importing files, identifying content, organizing storage, checking jobs, and preparing playback—with the libraries and players used to enjoy it.

The aim is to make a server feel like a useful household appliance: add content, see what is happening, resolve the items that need attention, and return to your library. Operators choose which services run, where files live, and when background work starts.

[Features](#what-pcga-does) · [Install](docs/INSTALLATION.md) · [Configure](docs/CONFIGURATION.md) · [Workflow](#how-it-works) · [Goals](#project-goals) · [Status](#project-status) · [Latest pre-release](https://github.com/JoshAyersSBT/PCGA/releases/tag/v0.22.4)

## What PCGA does

### Game libraries and play

- **PC game library:** browse game profiles with covers, descriptions, screenshots, readiness information, and the available setup, play, or resume actions. Technical and compatibility details remain accessible without dominating the game page.
- **Console game library:** use RomM for ROM records, platform information, metadata, artwork, and content. Supported systems can launch through the integrated EmulatorJS browser player.
- **Experimental PS2 browser play:** use the locally hosted Play! runtime with supported single-file PS2 images referenced by RomM. Compatibility varies by title.
- **RomM saved-state resume:** open compatible saved states from a console game's Saved progress section. The player selects the recorded emulator core. This reads states from the connected RomM account; browser quick saves and Play! memory-card backups remain separate.
- **PC game streaming:** integrate Wolf and Moonlight-based streaming with configured game runtimes. PC game intake and store helpers support installation and catalog preparation; readiness depends on the particular game, runtime, graphics hardware, and streaming setup.

### Movies, TV, music, and photos

- **Jellyfin integration:** browse movies, TV, and music through the portal, with playback controls, progress, music playlists, and supported download actions.
- **Photo libraries:** connect the configured photo library and Immich service as part of the appliance.
- **Shared presentation:** use common themes, colors, typography, and settings controls across the portal, game profiles, and integrated player shells. Responsive layouts support desktop, smaller screens, and TV-oriented browsing.

### Ingestion and library automation

- **Disc and file intake:** optical-disc detection, configured ingest workflows, uploads, and metadata helpers feed the managed libraries. Progress and items requiring attention are visible through the portal.
- **Archive.org collection imports:** preview an item, collection, or file link; inspect the inventory and exclusions; then start a persistent import job. Completed source files can be extracted and sorted while the remaining files download.
- **Content-aware routing:** route recognizable ROMs and firmware into the managed RomM folders, validated music into the Jellyfin music library, and software or supporting files into their appropriate archive locations.
- **Contextual classification in 0.22.4:** combine cartridge signatures, standard extensions, folder names, and Archive.org metadata before requesting a manual destination. Previously unresolved staged items can be rechecked with the new rules.
- **Recoverable work:** retain unresolved or interrupted staging, support pause/retry behavior, and clean up temporary downloads only after the relevant files are verified or explicitly discarded. Import receipts retain file hashes and source provenance.

Downloaded software is preserved for review. Archive.org import does not run arbitrary installers or claim that a copied game has been installed or tested.

### Storage, compression, and operations

- **HEVC/AV1 compression:** preview eligible managed MKV files, filter batches, estimate potential savings, and explicitly start encoding. Per-file stages and progress appear in the compression panel and home-screen activity.
- **Bounded parallel workers:** configure one to four compression workers, with partitioned CPU resources and checks that defer new work when resources are insufficient.
- **Ingest defaults:** optionally compress newly ingested matching videos, with defaults kept separate from a deliberate batch conversion of the existing library.
- **NAS storage and backups:** configure supported NAS storage workflows and optional verified original-file backups before compression. Backup-dependent jobs wait when the required NAS is unavailable.
- **Pipeline notifications:** follow disc ingest, compression, NAS backups, and offload in a short horizontal strip. It minimizes after five seconds to live active/queued counts, with no subtitle rows, internal scrolling, or queue-management controls. Completion and failures use the existing system notifications.
- **Cold-file offload protection:** protect files modified within 14 days or accessed within 60 days. Eligible files are verified on the NAS before local removal, with available space and protected-file counts reported after each job.
- **Appliance controls:** inspect service health, job queues, ingest activity, storage, and configured remote-access services. NetBird integration supports access beyond the local network when its networking and access policies are configured.
- **Guarded upgrades:** package checksums, source-version checks, backups, activation checks, and recovery paths support incremental appliance updates.

Retaining an original and a smaller playable copy can increase total storage use. Compression estimates describe expected copy sizes; preservation and storage-reclamation choices remain explicit. See the [compression documentation](pc_game_archive_v0.21.1/README.md) and [worker-pool update](pc_game_archive_v0.21.3/README.md).

## How it works

PCGA coordinates specialist services and its own intake, control, and worker components. Jellyfin handles media libraries, RomM handles console-game records, and configured game runtimes and streaming services provide additional play options.

```mermaid
flowchart TD
    Sources["Discs, uploaded files, and Archive.org links"] --> Intake["PCGA intake and background workers"]
    Intake --> Classify["Identify, classify, and verify"]
    Classify --> Library["Managed game and media storage"]
    Classify --> Review["Review ambiguous or failed items"]
    Review --> Library
    Library --> Services["Jellyfin, RomM, photos, and game runtimes"]
    Services --> Portal["PCGA portal, players, and streaming clients"]
    Library --- NAS["Optional NAS storage and backups"]
```

For an Archive.org import, the typical path is: **preview → download a source file → extract → classify → publish and verify → request library indexing → clean up that source's temporary files**. Files needing review remain staged while recognized items continue through the pipeline.

PCGA distinguishes **downloaded**, **identified**, **imported**, **indexed**, **installed**, and **playable**. A successful file copy establishes something different from a successful game launch. [Read the architecture and workflow guide](docs/ARCHITECTURE.md).

## Project goals

1. **Make one library experience useful across devices.** Bring discovery, playback, game browsing, and appliance controls into a consistent interface.
2. **Reduce repetitive sorting and setup.** Automate recognizable cases using formats and context, while giving people clear controls for ambiguous cases.
3. **Preserve collections and progress.** Keep provenance, verified bytes, recoverable jobs, and deliberate handling of originals, backups, and save data.
4. **Make resource use understandable.** Show the scope of a job, its progress, and its storage implications; keep background workers within configured limits.
5. **Keep ownership and operation local.** Let operators manage their own storage, service accounts, hardware, and network access.
6. **Grow through verifiable integrations.** Tie readiness labels to evidence, document compatibility boundaries, and make upgrades reproducible and recoverable.

The longer-term direction includes broader format recognition, more complete game-launch integrations, and a clearer installation path for new operators. These are development goals rather than scheduled release promises. [Project goals and development directions](docs/PROJECT_GOALS.md).

## Project status

PCGA is under active development. The latest published GitHub package is **[0.22.4, a pre-release](https://github.com/JoshAyersSBT/PCGA/releases/tag/v0.22.4)**. The development appliance is verified on **0.22.16**, with TV library genre and age-rating filters, Jellyfin 12 support for the published TV disc repair command, combined series and episode browsing, automatic classification of complete optical TV seasons, full-viewport video, auto-hiding playback controls, compact pipeline notifications, and 14-day modification / 60-day access protection. The newer source packages are available in this checkout and have not yet been published as GitHub releases.

Important capability boundaries:

- Browser play covers the available EmulatorJS mappings; Play! PS2 playback is experimental. A catalog entry alone does not establish game compatibility.
- Native console-emulator installation and platform mapping are available for selected systems. A complete integrated native launch/streaming path is still development work. The evaluated Dolphin web fork is excluded. See [native emulator scope](pc_game_archive_v0.19.43/NATIVE_EMULATORS.md).
- RomM state resume needs a compatible original core/version. The integration reads existing states; automatic state upload is outside the current feature.
- Archive.org extraction supports the implemented ZIP/TAR variants. Unsupported formats such as 7z/RAR are retained for manual handling. Some indexing checks and hardware-dependent workflows still have verification limits.
- HEVC/AV1 batch conversion applies to eligible managed video files. Hardware, stream layout, storage configuration, and enabled services determine which actions are available.

Each package README describes its prerequisites and validation limits. Local tests, service-health checks, and actual hardware/gameplay tests are reported separately.

## Getting started

Start with the [installation guide](docs/INSTALLATION.md) to choose the correct host/bootstrap/upgrade path, then follow [first-run configuration](docs/CONFIGURATION.md) for libraries, accounts, certificate trust, games, compression, NAS storage, ingest and remote access.

This repository currently contains **versioned upgrade packages and historical source snapshots**. The 0.21/0.22 upgrade series starts from an existing **0.20.0 appliance**; 0.22.4 specifically requires 0.22.3. Use the [upgrade and testing guide](docs/UPGRADING.md) to choose the correct package and follow its preflight steps.

For a new server, the [guided setup preview](installer/README.md) bundles the bootstrap and guarded migration chain. It offers a web preferences page, a review step, an explicit Install button, verified stage progress and resume. From a checkout on Ubuntu Server 24.04 x86-64:

```bash
bash install.sh --web --experimental-fresh
```

**Fresh setup remains experimental:** source, recovery and browser tests have run; a complete clean-machine installation and hardware activation have not. [Local setup validation](qa/setup-0.1-preview-local-validation.json). The latest application upgrade ZIP remains an incremental package. See the [installation guide](docs/INSTALLATION.md) for host preparation and the [setup guide](installer/README.md) for SSH forwarding and recovery.

A configured installation uses a Linux host, Docker Compose, systemd-managed helpers, persistent library storage, and the dependencies required by its enabled services. Optical workflows need supported drives; streaming and encoding depend on the configured graphics/CPU capabilities. Game content, firmware, account credentials, and private network configuration are supplied by the operator.

## Repository guide

| Location | Purpose |
| --- | --- |
| [Guided setup preview](installer/README.md) | Web preferences, preflight, explicit installation, checkpointed recovery and service boundaries |
| [Installation](docs/INSTALLATION.md) | Host preparation, storage, available bootstrap paths, HTTPS trust and installation checks |
| [First-run configuration](docs/CONFIGURATION.md) | Library/service setup, games, ingest, NAS backups, compression, remote access and troubleshooting |
| [Architecture and workflows](docs/ARCHITECTURE.md) | How the portal, services, workers, storage, and review paths fit together |
| [Project goals](docs/PROJECT_GOALS.md) | Product principles and future development directions |
| [Upgrading and testing](docs/UPGRADING.md) | Current upgrade instructions, package history, and test commands |
| [`pc_game_archive_v0.22.4/`](pc_game_archive_v0.22.4/) | Current classifier package, installer, rules, and tests |
| [`pc_game_archive_v0.22.5/`](pc_game_archive_v0.22.5/) | NAS settings drafts and verified original-backup policy |
| [`pc_game_archive_v0.22.6/`](pc_game_archive_v0.22.6/) | Shared backup/offload notifications and transfer telemetry |
| [`pc_game_archive_v0.22.7/`](pc_game_archive_v0.22.7/) | Cold-file offload protection and incremental verified reclamation |
| [`pc_game_archive_v0.22.8/`](pc_game_archive_v0.22.8/) | Initial shared compression/disc/NAS status component |
| [`pc_game_archive_v0.22.9/`](pc_game_archive_v0.22.9/) | Horizontal informational status, live counts, and automatic minimization |
| [`pc_game_archive_v0.22.10/`](pc_game_archive_v0.22.10/) | Full-viewport video, auto-hiding controls, and streamlined playback information |
| [`pc_game_archive_v0.22.11/`](pc_game_archive_v0.22.11/) | Automatic classification of complete multi-disc TV seasons |
| [`pc_game_archive_v0.22.12/`](pc_game_archive_v0.22.12/) | Combined Jellyfin series overview and episode list |
| [`pc_game_archive_v0.22.13/`](pc_game_archive_v0.22.13/) | Verified repair workflow for the published Kino’s Journey Blu-ray set |
| [`pc_game_archive_v0.22.14/`](pc_game_archive_v0.22.14/) | Jellyfin 12 authorization for published TV disc repair |
| [`pc_game_archive_v0.22.15/`](pc_game_archive_v0.22.15/) | TV library genre and age-rating filters, sorting, and series card metadata |
| [`pc_game_archive_v0.22.16/`](pc_game_archive_v0.22.16/) | Genre choices and exact age-rating matches from Jellyfin series metadata |
| [`hotfixes/storage-legacy-progress/`](hotfixes/storage-legacy-progress/) | Observer correction for transfers that predate 0.22.6 |
| [`pc_game_archive_v0.21.*` and `pc_game_archive_v0.22.*`](UPGRADE_PACKAGES.json) | Incremental upgrade source and original archive hashes |
| [`pc_game_archive_v0.19.*`](pc_game_archive_v0.19.43/) | Earlier appliance snapshots and component history |
| [`qa/`](qa/) | Published validation summaries |
| [`tools/`](tools/) | Repository-level development helpers |

Package-local manifests verify the supplied files. Historical package bytes are preserved so their embedded checksums continue to validate. Third-party components retain their included licenses and attribution; the repository includes the Play! runtime license alongside its assets.

Contributions are especially useful when they include a reproducible case: the input format, expected routing or behavior, relevant platform/runtime, and a test or diagnostic result. Keep credentials, private keys, personal libraries, and commercial game/firmware files out of reports and commits.
