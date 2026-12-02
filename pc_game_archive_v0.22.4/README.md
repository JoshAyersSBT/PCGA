# PCGA 0.22.4 — contextual ROM classification

Prepared locally; not deployed. Upgrade requires portal/control 0.22.3 and archive worker 0.22.1 (or an idempotent rerun of 0.22.4).

The old importer recognized only NES, N64, some SNES and Lynx headers. Everything else fell through to review, and every cue/playlist set required a manual platform. This update checks deterministic rules before asking for a routing decision:

1. Existing known firmware hashes and validated audio/album routing remain in place.
2. Cartridge signatures identify NES/N64/SNES/Lynx, GB/GBC, GBA, DS and Sega cartridge payloads. DS sections must fit the file; truncated/mismatched headers remain in review.
3. Standard, platform-specific extensions provide a fallback with plausible-size checks. SNES `.smc`/`.sfc` files can route even when a modified ROM has an unusable internal checksum.
4. Shared types such as `.bin`, `.iso`, `.chd`, `.cso` and `.pbp` need compatible platform context. Context comes from the filename, nearest folders, source archive name, then Archive.org title, subjects, collection, identifier and description. Specific names override contained generic names: PlayStation 2 does not imply PS1, and Game Boy Color does not imply Game Boy. Ambiguous same-level context goes to review.
5. Cue/playlist sets with valid, contained, complete references stay together and use that context to select a supported platform. Missing, unsafe, unrelated or unsupported companions remain staged for review.
6. Explicit BIOS/firmware context can route a plausible firmware file to the matching platform. Generic small disc binaries are not guessed to be games. Firmware without a known hash is labelled as context-based, not checksum-identified.
7. `.srm`, `.sav`, `.state` and other recognized progress files are preserved as supporting files, outside the ROM tree. This does not upload or overwrite RomM saves/states. Markdown is distinguished from `.md` Mega Drive images.

PC installer directories keep their companions; a broad collection title alone cannot split an installer's data.bin into a console ROM. Music still uses FFprobe validation and Jellyfin routing. Unknown files are retained with an explanation. No payload is executed and byte/hash verification does not imply emulator compatibility.

On resume, unresolved, unreviewed staged units are checked against the new rules without re-downloading their source. IDs, verified digests, imported files, user decisions and publication errors are preserved. The import panel also offers **Recheck routing rules**; genuinely ambiguous items keep the existing manual category/platform picker. Per-completed-file sorting continues while later files download.

Observed regression cases reproduced locally: `CornBustere.smc` (2,031,616 bytes) now routes to SNES using its type, size and “My SNES roms” context; `FinalFantasyViGoldu.srm` is preserved as a save/progress supporting file. The actual staged files have not been changed while the appliance is offline.

Validation: 51 Linux tests run locally: 50 passed and one native FFprobe test was skipped because WSL lacks FFprobe; the appliance preflight runs it. Browser checks passed across 88 theme combinations, mobile and TV sizes, including explicit rules retry, retained classification drafts, keyboard focus and the previous import workflow. The portal patch preserves all backend functions, including RomM saved-state resume. Unsupported extraction formats such as 7z/RAR retain the existing manual handling; this release does not add an extractor.

When connected, the prepared deployment script runs native tests and preflight before pausing active archive jobs at a saved checkpoint. It backs up and replaces portal/control/worker code, restarts the archive worker, checks health, resumes only jobs it paused, and queues existing review jobs for the new rules. Already-paused jobs stay paused. Compression workers are not restarted. Original code is restored on installation failure. Follow-up verification checks queues, compression settings and worker versions. Run `sudo bash upgrade_to_v0.22.4.sh` only after active archive jobs are paused, or use the prepared PowerShell deployment script.

Header references: [Pan Docs cartridge headers](https://github.com/gbdev/pandocs/blob/master/src/The_Cartridge_Header.md), [GBATEK GBA cartridge header](https://mgba-emu.github.io/gbatek/#gbacartridgeheader), and [GBATEK DS cartridge header](https://mgba-emu.github.io/gbatek/#dscartridgeheader). Routing decisions record their evidence in the existing unit details.
