# Skip Intro and Skip Credits

The PCGA TV player shows a skip button while playback is inside a validated Jellyfin Intro or Outro segment. The button works with keyboard, remote, mouse and touch controls. Intro skips and credits followed by more footage seek to the end of the marked segment. Credits ending at the episode runtime use the existing playback completion and next-episode behavior.

The player uses the Jellyfin Media Segments API. Set up a compatible provider and run its analysis task to populate markers on existing episodes. The provider can scan the local library or files exposed through the existing NAS mount. [Jellyfin Media Segments](https://jellyfin.org/docs/general/server/metadata/media-segments/) · [Intro Skipper setup](https://github.com/intro-skipper/intro-skipper/wiki/Installation)

## Install on a PCGA appliance

```sh
sudo python3 install.py
sudo python3 install.py --apply
```

The installer saves the previous portal under `/var/backups/pc-game-archive/video-segments`, recreates `pcga-status`, and verifies that the live player serves the control. The installer checks compatibility with the existing PCGA player before applying changes.

## Tests

Run `python -B test_segments.py /path/to/status/server.py` with Node.js installed. Tests cover provider response validation, ambiguous ranges, missing markers, the two seek targets and completion at the end of credits.
