# Wii WAD routing

This hotfix applies to the PCGA Archive.org import worker version 0.22.4, including appliances running portal 0.22.16. It recognizes installable Wii packages by their header and section bounds, and accepts them for publication to `media/library/console-games/roms/wii`. The format check follows the [Wii WAD layout](https://wiibrew.org/wiki/WAD).

Run the installer on the appliance while the archive worker is idle.

```sh
sudo python3 -I repair.py --check
sudo python3 -I repair.py
```

The installer backs up the worker under `/var/backups/pc-game-archive`, restarts its service, and queues review jobs with an affected WAD. It retries existing manual Wii selections that failed the old file-type check. The worker verifies the staged digest and the published copy before releasing staging. Paused jobs can be resumed from the import panel. The installer can be run again if interrupted.

Run the regression tests from the repository root on Linux.

```sh
python3 -B hotfixes/wii-wad-routing/test_wad_routing.py -v
```
