# PCGA 0.22.7 — cold-file offload protection

**Pending deployment: let the current NAS offload finish first.**

Intelligent Offload and manual NAS archive now filter files before transferring
them. A file must meet both limits:

- Last modification at least **14 days** ago.
- Last filesystem access at least **60 days** ago.

The limits have separate settings in the NAS panel and use the existing draft,
save, and cancel behavior. Recent files, unknown timestamps, symlinks, and files
in use by the encoder remain local. A filesystem mounted with `noatime` cannot
prove recent access, so offload refuses to remove its files.

Access protection uses filesystem `atime`, not Jellyfin playback history. Reads
by other programs, encoders, or older backup jobs may have updated it. Existing
access dates are preserved conservatively. New NAS mirrors use rsync's
[`--open-noatime`](https://download.samba.org/pub/rsync/rsync.1), and verification
and original-copy reads use Linux `O_NOATIME`, so these operations do not reset
local access protection. An already-running worker keeps its loaded code until
its normal restart; this upgrade does not interrupt it.

Offload reclaims one eligible file at a time after checksum verification. It can
reuse an identical NAS copy rather than recopying the whole library first. A
different existing NAS file is not overwritten. It verifies that Jellyfin can
read the same NAS file, rechecks the source, NAS endpoint, and protection policy,
then removes the local copy. Encoder source locks and the shared storage lock
prevent interference with active conversion work. Smart offload stops when
available local space meets the configured reserve; manual archive keeps both
age protections while allowing more eligible files to move.

The last result reports protected files, logical bytes removed, and actual local
available space before and after the job. These can differ when files are hard
linked, snapshots retain blocks, a reader still has an open file, or other jobs
are writing. Backups and mirrors remain separate from cold-file offload rules.
The original-rip retention policy is unchanged.

After the current NAS job has finished:

```sh
sudo bash upgrade_to_v0.22.7.sh --check --min-age-days 14 --min-access-days 60
sudo python3 install.py --min-age-days 14 --min-access-days 60
```

The installer takes the same NAS lock as transfer jobs and refuses to apply if
one is still running. It never stops or restarts a NAS transfer. It backs up code
and any explicitly requested policy edits, and restores them if activation
fails. Compression, Archive.org ingest, and original-retention workers remain
running. Historical release packages are unchanged.
