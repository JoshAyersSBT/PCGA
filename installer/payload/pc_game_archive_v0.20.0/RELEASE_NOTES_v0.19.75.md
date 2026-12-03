# PCGA v0.19.75 — Album downloads for offline listening

PCGA's Music browser now offers **Download** directly on each album card and **Download album ZIP** within the album detail view. The archive contains **original audio files in their existing formats** (FLAC, MP3, Opus, OGG, M4A, etc.) with disc/track ordering and a copy of album artwork when available. The ZIP is streamed to the browser; no server-side ZIP is stored.

## Backend and safety

- Route: `GET /api/jellyfin/music/albums/<Jellyfin album ID>/download`.
- PCGA checks that the ID refers to a MusicAlbum accessible to the configured Jellyfin playback user, then uses a paginated, album-scoped Jellyfin query to collect its tracks.
- Original audio is read using Jellyfin's `/Items/{id}/Download` endpoint. The Jellyfin credential is kept on the server. No caller-provided URL or filesystem path is accepted.
- Archive names are sanitized to prevent ZIP path traversal. Duplicate track filenames are disambiguated, and a 500-track limit applies.
- ZIP_STORED preserves bytes, avoids transcoding, and needs no temporary disk space. Two simultaneous album downloads are supported; others receive HTTP 429.
- Interrupted downloads are not finalized as valid ZIP archives.
- Existing playlist creation, cover-art upload, playback, and console theme behavior remain unchanged.

## Installation

Extract and run `sudo bash upgrade.sh`. The upgrade checks checksums, runs album-download regression tests, backs up the current `status/server.py`, and recreates **only** the `pcga-status` container. It accepts v0.19.74 and the supported earlier unmodified UI baselines from the v0.19.74 upgrader, but rejects unrecognized or locally altered music UIs. The upgrade does not modify Jellyfin media files or databases.

**Requirements:** A running Jellyfin instance and PCGA Jellyfin credentials with permission to access/download the album. Downloads go to the browser's normal download location. Some TV-only browsers do not support file downloads; use a computer or phone on the PCGA portal in that case. Live server behavior has not been verified in this environment.
