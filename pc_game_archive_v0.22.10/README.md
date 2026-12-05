# PCGA 0.22.10 video playback

Video covers the player viewport in the portal and in browser fullscreen.
Fit shows the entire frame and Fill crops it to match the viewport.
The header, settings and transport sit over the video and fade after three
seconds of uninterrupted playback without input. Move the pointer, tap the
video, or press a key to reveal them. Pausing, buffering and playback errors
also reveal the controls.

The header shows the title, any distinct episode metadata, and the source
resolution and codec. Quality, audio, subtitles and speed appear in their
selectors. The player reports preparation and playback errors in one place.

This upgrade starts from PCGA 0.22.9. It backs up the portal and control
source, restarts those two services, and verifies the reported version and
player markup. A failed activation restores the previous source.

```sh
sudo bash upgrade_to_v0.22.10.sh --check
sudo bash upgrade_to_v0.22.10.sh
```

The browser regression test takes the generated `INDEX_HTML` fixture as its
argument. It uses `playwright-core` and a Chromium executable supplied through
`PCGA_TEST_CHROMIUM`. It records its own short video and simulates the Jellyfin
API while exercising the portal's Play button.
