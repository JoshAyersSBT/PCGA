# Project goals and development directions

PCGA's product goal is a game and media server that people can operate through understandable library views and workflows. The supporting goals below guide development; future directions do not have committed release dates.

## One coherent library experience

Bring games, media, playback entry points, and appliance controls into a consistent portal. Keep the content people came to see prominent: titles, descriptions, artwork, screenshots, and relevant actions. Put detailed diagnostics where they remain available without crowding everyday browsing.

Shared themes, readable layouts, responsive controls, and consistent settings behavior should carry across panels and integrated player shells. Saving defaults, previewing work, and starting a batch should have clear and distinct effects.

## Automation with useful judgment

Handle recognizable cases automatically using evidence that can be explained: signatures, file formats, companion relationships, metadata, and folder context. Preserve mixed collections and use the correct destination for each content type.

When evidence conflicts or a format cannot be handled, show the reason and keep the source recoverable. Manual review should concentrate on exceptions. Completed items should continue through the pipeline while unresolved items wait.

The contextual classifier in 0.22.4 advances this goal. Future work can broaden supported signatures, validate more container formats, improve optical-set handling, and reduce generic fallbacks using reproducible examples.

## Preservation and traceability

Make the relationship between a source, an imported file, a playable derivative, and a backup visible. Keep checksums and provenance, avoid replacing unrelated library files, and retain interrupted work for recovery.

Treat emulator states, in-game saves, and memory-card backups as distinct formats. Expand progress management only where platform and core compatibility can be established.

## Predictable use of home-server resources

Expose the files a batch will affect, estimated storage implications, per-item progress, and configured worker limits. Let operators choose when to apply defaults and when to start work on an existing library.

Keep preservation choices explicit: compression, retaining originals, NAS copies, publication, and freeing local storage have different consequences. Future work should improve estimate quality and broaden eligible media through validated stream-preservation behavior.

## Practical play and access

Support the device and playback paths that can be made reliable on the configured hardware: local browser play, streamed PC games, and configured clients/remote access. Record compatibility limits instead of treating an installed emulator or a catalog record as proof of working gameplay.

Future integration work includes complete native-emulator launch lifecycles, graphics/input/audio forwarding, per-title runtime checks, and more physical-device testing of controllers, NAS workflows, pairing, and remote networks. The evaluated Dolphin web fork remains outside the integrated stack.

## Operator ownership and maintainability

Keep storage, service accounts, hardware choices, and network access under the operator's control. Keep runtime credentials and private state outside published source and release artifacts.

Improve reproducible packaging, tests, source-version checks, backups, and recovery. The guided setup preview now provides preferences, preflight, guarded migrations and recovery for new operators. A complete clean-machine installation test remains required before promoting that fresh-host path beyond preview.

## Services with bounded responsibilities

Prefer independent services for library management, intake, compression, game runtimes and setup. Keep their APIs narrow, persistent job state owned by its worker, and credentials on the service side. The portal presents a consistent experience across those domains. Do not add shell execution or direct Docker control to a browser-facing service.

The setup preview follows this direction with an unprivileged web service and a separate local installation worker. Existing portal/control code still contains shared responsibilities; extracting those domains is incremental development work, with compatibility and data recovery preserved at each step.

## Where contributions help

- Small, reproducible classification failures with filenames, formats, expected platforms, and non-sensitive context.
- Generated or redistributable fixtures that demonstrate a format or recovery behavior.
- Improvements to library-index confirmation and pagination for large collections.
- Hardware-backed verification of streaming, native launch, optical intake, NAS recovery, and client controls.
- Documentation that distinguishes implemented behavior, local validation, appliance activation, and actual runtime tests.
- A more reproducible installation and release process that preserves existing libraries and settings.

For current package status, prerequisites, and validation evidence, see the [upgrade guide](UPGRADING.md). For component responsibilities and workflows, see the [architecture guide](ARCHITECTURE.md).
