# v0.19.47

- Supports the confirmed v0.19.42 portal and v0.19.43 baseline, plus the earlier UI-only candidate.
- Carries forward v0.19.43 radio search, favorites, progress handling and API endpoints.
- Carries forward NetBird client auto-enrollment controls and the corresponding remote and thin-client bootstrap scripts.
- Adds the v0.19.45 UI changes and Soulbeet/slskd/Navidrome integration from the v0.19.46 release.
- Uses the standard upgrade.sh, manifest, backup and rollback flow. Existing independently modified target functions or scripts cause a preflight stop before writes.
- Soulseek credentials and the first Soulbeet slskd/library connection remain required after installation.
