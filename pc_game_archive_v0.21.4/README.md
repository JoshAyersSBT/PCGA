# PCGA 0.21.4

PC game detail pages now prioritize the game title, a compact readiness badge, and the existing play/resume/setup actions. Metadata match scores, stream internals, compatibility evidence, and repair tools are retained under a collapsed Technical details & tools section.

A single scrolling body keeps screenshots, descriptions, and details reachable inside the dialog. Screenshots and cover art use contain sizing rather than cropping. All supplied screenshots appear in a responsive grid and open in an enlarged modal viewer with Previous/Next, arrow keys, Escape, focus trapping, and focus restoration. Paragraphs and simple metadata headings are readable without rendering arbitrary HTML.

Visuals inherit global theme colors, typography, radius and buttons. Ready, setup, unavailable, retry, multiple launch variants, active session, missing media, failed images, and stale requests are handled. Native play, session, metadata, compatibility, and maintenance action attributes remain intact.

This is an upgrade from 0.21.3. Only portal code and the control-plane version are updated; compression worker binaries, settings, queue and running encoders are left running. The installer checks the version and package checksums, creates private backups and restores portal/control files if health checks fail.

Run `sudo bash upgrade_to_v0.21.4.sh` on the appliance. Browser validation used the five current catalog profiles and their cached assets, four viewport sizes, light/dark themes, and launch-state fixtures. Validation images remain in the workspace rather than the deployment archive.
