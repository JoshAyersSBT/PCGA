# PCGA 0.22.17 Blu-ray episode classification

PCGA can classify a single Blu-ray title as a combined TV playlist using a local
release reference. The first entries cover the four TV discs of the 2021
*Neon Genesis Evangelion* Complete Series Blu-ray, UPC 826663220216. The catalog
records the disc number, MakeMKV playlist, runtime, episode range, and series IDs.
[TheDiscDB release reference](https://thediscdb.nuro.dev/series/neon-genesis-evangelion-1995)

A match requires a recognized title or volume label, a consistent disc number,
a unique playlist with a corroborating runtime, and a unique extracted video
with a matching measured runtime. Short titles retain their source filenames
and remain with the rip. Manual Review shows which file contains the episodes
and keeps the item in review pending independently verified episode boundaries.
The playlist reference supplies an episode range. It does not supply cut times.

After a completed Disc 2 rip, PCGA can remux S01E08–S01E14 automatically into the
existing series. It verifies seven chapter joins against video keyframes, verifies
the output runtimes and source tracks, and retains the original rip. Discs that do
not meet the playlist or chapter checks remain available in Manual Review. The
automatic publishing path currently covers Disc 2 of this release.

The classifier reads `bluray_reference.json` from the installed module directory.
It uses the same matching rules for additional release records in that file.
Already-published library items fall outside the staged classification scan.

For other Blu-ray series, PCGA captures a pressing fingerprint from the stream
file sizes and reads playlist play items before ripping. A completed rip can be
matched against TheDiscDB by that fingerprint. Automatic publication requires an
unambiguous episode assignment and matching extracted runtimes. Combined
playlists must also match the Blu-ray segment map, MKV chapters, and keyframes.
The lookup sends the pressing fingerprint to TheDiscDB and makes no submissions.
Unlisted pressings and unsupported episode layouts stay in the existing review flow.

Upgrade from PCGA 0.22.16. The appliance needs Python 3, Docker Compose, systemd,
FFprobe, MKVToolNix (`mkvmerge`), and the `libudfread.so.0` library. The
installer validates the package, backs up changed files, then reloads the portal,
Control Center, and Manual Review as required. The next Blu-ray insertion
captures playlist evidence once the upgrade is active.

```sh
sudo bash upgrade_to_v0.22.17.sh --check
sudo bash upgrade_to_v0.22.17.sh
```

Validation covered a live TheDiscDB lookup and the pre-release classifier
integration on the development appliance. Disc 1 was remuxed and verified in the
PCGA TV Client. Tests exercise an unrelated series fixture and reject conflicting
episode boundaries. The versioned upgrade and an unfamiliar physical disc still
need end-to-end appliance verification.
