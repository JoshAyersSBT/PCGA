# PCGA 0.21.3

Upgrade from 0.21.2: per-file loading and stage progress plus a bounded compression worker pool.

Two workers are enabled by default; choose one to four in Compression settings and Save defaults. Worker changes apply when current jobs finish. CPU sets do not overlap, encoder threads are bounded, and disk/memory checks defer new jobs when resources are insufficient. NAS backups share one copy lane. Separate analysis work does not block encoders.

Each active file reports its current stage, measured percent, bytes and throughput for checksum/copy stages, and speed and estimated remaining time for encoding. Unknown-duration work uses an indeterminate indicator. These are stage estimates, not a prediction of the entire job. Activity also appears on the main screen. Controls inherit global theme settings; Preview & estimate and Apply & start encoding remain explicit.

The authorized service restart safely requeues running jobs and preserves saved settings, selected files, and local originals. A verified staged copy can resume at verification/publication. Unfinished temporary output is retained for review; a restarted encode begins from the source rather than resuming an incomplete video. Existing media eligibility and publication safeguards remain in force.

The installer creates private backups, pauses new claims while activating, validates portal and worker health, and restores previous binaries on failure. The preflight uses disposable generated clips to prove simultaneous HEVC and AV1 encoding, per-thread CPU isolation, progress events, original preservation, and publication/rollback before changing the running stack.

Run `sudo bash upgrade_to_v0.21.3.sh`. Requires the existing 0.21.2 stack, both FFmpeg encoders, and taskset. No emulator integration changes.
