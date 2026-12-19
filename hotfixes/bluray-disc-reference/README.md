# Blu-ray disc references for PCGA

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

Run against the appliance with the PCGA 0.22.11 optical-series integration
installed. The installer checks both source files before applying changes, backs
them up, and reloads Manual Review.

```sh
sudo python3 install.py --check
sudo python3 install.py
```

## Separate episode review on 0.22.17

For an appliance with the Blu-ray integration already installed, run these
commands from the extracted directory. The review-only update backs up the
review service, patches it and restarts it. It does not move media.

```sh
sudo python3 install.py --review-only --check
sudo python3 install.py --review-only
```

Reopen the pending item in PCGA. Check the episode targets before confirming.
For a DiscDB match, each mapped file must have a unique episode number and
each episode must have its own file. The mapping takes precedence over the
starting episode field. The existing portal can describe fixed numbers as
coming from filenames even when they came from DiscDB. Unmapped files are
preserved under extras. Combined playlists still need verified splits.

If intake marked individual episodes as provisional movies, apply the series
from TV metadata search, check the season and starting episode, and confirm.
This correction requires one measured video per indexed title, each 7–90
minutes long and within 35% of the shortest video. Confirmed anthologies stay
blocked. No new rip is required for an intact pending item with this evidence.
