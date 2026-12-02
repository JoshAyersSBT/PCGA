# PCGA 0.21.5

Console game pages share the PC game profile layout and gallery: prominent play action, compact browser availability, readable paragraphs and facts, uncropped cover/screenshots, a keyboard-accessible enlarged viewer, and collapsed Technical details & tools. Metadata matching is separate from available fields and play support. Empty descriptions/screenshots are reported honestly.

The data adapter now reads RomM 5.2 resolved `metadatum`, respects manual overrides (including explicit empty lists), and retains provider fallbacks. Companies, players, age ratings, dates, and aggregate ratings are exposed. `merged_screenshots` is collected, deduplicated and mapped to a constrained same-origin RomM asset proxy. Artwork URLs with cache-busting timestamps containing spaces are encoded correctly; covers prefer the large cached image. Source facts: https://github.com/rommapp/romm/blob/5.2.0/backend/endpoints/responses/rom.py and https://github.com/rommapp/romm/blob/5.2.0/backend/models/rom.py.

Known artwork/document/audio/video files and missing files no longer get launch URLs just because their directory has an emulator mapping. Stored ROMs and uploaded files are never removed. Existing ROM routes, emulator choices, PS2 restrictions and native installation behavior remain intact.

A game launch captures the current portal theme for same-origin EmulatorJS and Play! shell controls. Theme colors, fonts, radius and text size are inherited; emulator canvas output is unchanged. Direct player visits without a captured theme retain fallback styling. Changing the portal theme is picked up on the next launch.

Reload collected details is read-only. Scan library for metadata explicitly queues the existing RomM library scan using its enabled providers; no provider keys are changed and no automatic scan is started by installing or browsing. A matched title may still lack descriptive metadata or artwork.

Upgrade from 0.21.4 with `sudo bash upgrade_to_v0.21.5.sh`. Only portal/control code changes; compression workers and running PC sessions remain active. The installer verifies checksums and version, backs up files, validates portal/API health and restores previous files on failure. Browser fixtures and screenshots are retained in the workspace validation directory, outside the deployment package.
