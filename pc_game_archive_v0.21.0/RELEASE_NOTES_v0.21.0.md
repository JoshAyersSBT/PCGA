# PCGA 0.21.0

Play! PS2 browser integration is now a PCGA feature release, superseding the 0.1.0 development add-on label. Upgrade target: 0.20.0 → 0.21.0.

- Launch supported PS2 images from the existing RomM-backed Console Games library.
- Host the official Play! JS/WASM locally and stream disc ranges through the authenticated server proxy.
- Preserve existing EmulatorJS mappings and native PCSX2 metadata.
- Report 0.21.0 in the portal API, frontend build and displayed PCGA version.
- Provide preflight checks, checksums, backups and failure rollback.

Validation: 11 Python integration checks, 4 Node disc-adapter tests, and a real Edge runtime check booting generated ELF and ISO homebrew. No live appliance installation or commercial-game compatibility claim. Save export/import is manual. See README.md for installation and limitations.

Installer correction (2026-12-02): accept the verified legacy `0.19.30` static Control Center label on a `0.20.0` backend/frontend build. Upgrade all three portal version fields to `0.21.0`. The earlier preflight refusal did not modify the stack.
