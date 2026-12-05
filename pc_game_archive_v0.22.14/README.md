# PCGA 0.22.14 published disc repair

The repair uses Jellyfin’s MediaBrowser authorization header for the library
scan and watch-state requests.

This release adds a targeted repair for the published 2017 Kino's Journey
two-disc Blu-ray set. The repair verifies the original optical sidecars and
matches video packet hashes against the authored play-all tracks. The result
is one Jellyfin series with Season 1 episodes 1–12 and separately filed
bonus clips. The complete original disc folders, including both play-all
tracks and their provenance, stay in the repair backup.

The repair captures Jellyfin watch data before publication and verifies
restoration for the mapped episodes. A private receipt records the original
item state and tracks re-indexing. It checks for active playback and existing
destinations before relocating the disc folders.

From PCGA 0.22.13:

```sh
sudo bash upgrade_to_v0.22.14.sh
sudo pcga-classify --repair-disc-series "Kino's Journey"
sudo pcga-classify --repair-disc-series "Kino's Journey" --apply
```

[Blu-ray release and episode count](https://store.crunchyroll.com/products/kinos-journey-the-beautiful-world-the-animated-series-the-complete-series-blu-ray-dvd-704400025792.html)
