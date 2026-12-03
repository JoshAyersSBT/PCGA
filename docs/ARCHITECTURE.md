# Architecture and workflows

PCGA is an appliance integration layer. It combines a shared portal, specialist library services, managed storage, and background jobs so that content can move from intake to browsing and playback through a visible workflow.

## Main parts

| Part | Responsibility |
| --- | --- |
| Portal and Control Center | Library views, game profiles, playback entry points, settings, job progress, service status, and operator actions |
| Host control helpers | Carry out supported appliance operations through the portal's control API; service credentials remain server-side |
| Intake and classification | Detect source types, collect metadata, extract supported archives, group related files, select destinations, and retain uncertain items for review |
| Persistent workers | Run Archive.org imports and compression jobs, record progress, and retain state for recovery |
| Managed storage | Hold library files, staged work, original/master copies, supporting files, and verification receipts in their designated locations |
| Jellyfin | Movies, TV, music, media metadata, and playback integration |
| RomM | Console-game records, platform metadata, artwork, ROM content, firmware records, and compatible saved states |
| Photos and Immich | Configured photo-library integration |
| Game runtimes and streaming | Prepare supported PC games and expose configured streaming paths through Wolf/Moonlight integrations |
| Optional NAS and remote networking | Extend configured storage/backup workflows and access through services such as NetBird |

The service mix depends on the installation. PCGA does not require every optional integration to be enabled for a library to be useful.

## Service boundaries and setup

PCGA should follow a microservices architecture where independent domains benefit from separate deployment, privileges, resource control or failure recovery. Jellyfin, RomM and the other library/runtime services already run independently; persistent Archive.org and compression workers own their durable jobs. The portal coordinates user actions. Existing portal/control code still combines several responsibilities, so the entire legacy application is not yet a fully separated microservices system.

The [guided setup preview](../installer/README.md) adds a concrete boundary:

```mermaid
flowchart LR
    B[Browser preferences and review] --> W[Unprivileged loopback setup UI/API]
    W -->|Protected Unix socket: state / plan / install / resume| I[Privileged installation worker]
    I -->|Guarded installers and health checks| P[Portal and host helpers]
    I --> L[Jellyfin / RomM / optional libraries]
    I --> J[Persistent import and compression workers]
```

The web process runs as the regular administrator and has no shell endpoint, Docker socket or installation credentials. Its worker validates the connecting UID, preference schema, reviewed plan, source hashes and installed version. A root-only journal records verified stages and recovery settings. The worker orchestrates fixed commands; it does not accept arbitrary scripts or source URLs from the page. The temporary setup service listens only on loopback and stops when its launcher exits.

For future service extraction, keep commands and status APIs explicit, make retry/recovery behavior part of each contract, and avoid shared write access to another service's job database. Preserve common UI tokens and interaction patterns without coupling service internals. The setup boundary is implemented now; broader legacy service extraction remains a development goal.

## Archive.org imports

1. **Preview the link.** Read item/collection metadata and build a file inventory. Let the operator review scope and exclusions before payload downloads begin.
2. **Download a source.** Record progress and available upstream checksums. Resume partial downloads when supported.
3. **Extract supported containers.** Keep extraction within staging, enforce size/count limits, and retain recoverable data when extraction cannot complete.
4. **Classify each unit.** Use file signatures, standard extensions, folder/archive names, and source metadata. Preserve optical companion sets. Separate music, ROMs, firmware, software, supporting files, and uncertain items.
5. **Publish verified copies.** Reuse the managed library routes, avoid overwriting unrelated content, and record checksums and provenance.
6. **Request library updates.** Ask the appropriate service to index the published content. Report whether indexing was confirmed.
7. **Clean up completed staging.** Remove temporary source data after its relevant units are verified or explicitly discarded. Retain unresolved items for review.

Each completed source can move through these stages while later collection files are still downloading. This describes processing completed files/ZIPs; extraction of entries from an incomplete ZIP is outside the current workflow.

The [0.22.4 classifier](../pc_game_archive_v0.22.4/components/rom-classifier.py) adds contextual rules and rechecks unresolved, unreviewed staged items. An imported file, an explicit user decision, or a publication error is not silently replaced by a new classifier guess.

## Compression and preservation

Compression begins with an explicit preview/batch action or an enabled ingest default. Jobs retain their selected settings, identify the source they apply to, and show per-item stages. Configured worker limits divide CPU resources and defer work when resource checks fail.

When verified raw-file backup is selected, the required NAS must be available before encoding proceeds. Output verification, publication, original/master retention, and storage reclamation are separate decisions. A smaller derivative plus a retained original can use more space than the original alone.

See [compression scope and storage behavior](../pc_game_archive_v0.21.1/README.md) and [parallel workers](../pc_game_archive_v0.21.3/README.md).

## Playing games

- **Supported browser consoles:** the portal reads RomM metadata/content through its server endpoints and starts the selected EmulatorJS core.
- **Compatible RomM saved states:** a selected state must belong to the game and use an available recorded core. The player downloads it and waits for emulator startup before supplying it to the core. This is a read-only state integration.
- **Experimental PS2 browser play:** Play! reads supported single-file images through the RomM content path. Its memory-card backup mechanism is separate from EmulatorJS/RomM states.
- **PC games:** intake, metadata, setup, compatibility, and streaming helpers prepare the supported paths. Unknown interactive installers remain setup-required. Archive-imported software is preserved without automatic execution.
- **Other native consoles:** platform mappings and installation tooling provide a foundation; the full native display/input/audio and launch lifecycle remain a separate integration task.

## What status labels establish

| State | What it establishes |
| --- | --- |
| Downloaded | A source transfer completed and its configured transfer checks passed |
| Identified/classified | Evidence suggests a content type, title, platform, or route |
| Imported/verified | A payload was published to its destination and the configured byte/hash checks passed |
| Indexed | The library service was observed to contain the relevant record within the implemented confirmation checks |
| Installed | A supported installation workflow established the expected installed files/state |
| Playable/ready | The relevant launch/streaming path meets its implemented readiness checks; title-specific compatibility may still vary |
| Runtime-tested | An actual runtime/gameplay test was performed within its stated scope |

These states answer different questions. Metadata matching, copying bytes, indexing a title, and successfully running it should remain distinguishable in the interface and documentation.

## Upgrade boundaries

The repository's current delivery model is versioned, incremental packages. Installers check the source version and file hashes, prepare backups, activate their scoped changes, and run health checks. Package-specific recovery restores tracked code when activation fails. Queue and library data are kept separately from the application binaries.

The newest package is prepared locally and published as a pre-release; appliance activation remains pending. [Upgrade requirements and test evidence](UPGRADING.md).
