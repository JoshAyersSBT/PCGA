# v0.19.74: PCGA Music playlists

- New My Playlists tab, creation flow, and playlist detail browser.
- Add tracks from artists/albums/search; remove entries without deleting audio files; play full playlist in order; delete playlist with confirmation.
- Upload a custom cover from any JPEG/PNG/WebP image; client downscales to maximum 900 px, converts to JPEG, and saves the primary artwork in Jellyfin.
- Uses existing Jellyfin API credentials and backend; no new service/storage paths or exposed tokens.
- Keeps existing Wave, Wii, and PS2 theme styling with square-corner playlist controls and keyboard/controller navigation.
- Upgrader installs as a guarded patch to status/server.py; preserves unrelated server functions and backs up before restart.
