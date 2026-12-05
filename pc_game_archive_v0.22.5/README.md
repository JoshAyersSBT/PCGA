# PCGA 0.22.5 — verified NAS original backups and HEVC space reclamation

Requires PCGA **0.22.4**, the partitioned 0.21.3 encoder/worker, existing NAS master-tier helpers, FFmpeg and FFprobe. This patch adds a separate retention worker. It does not restart compression or Archive.org workers, rewrite their job settings, or stop a running encode.

## Behavior

The encoder previously published a smaller playable MKV while retaining the exact original under `media/cold-archive/low-loss-masters`. Keeping both did not reclaim local space. The new **Original backups and local space** policy can transfer that master to the configured NAS and remove only its local copy after verification.

The policy starts **disabled**. Configure the correct NAS in **Mirror** mode, verify it mounts, then open HEVC / AV1 compression and explicitly apply the original-backup policy. Select **Also include HEVC jobs that have already finished** to include historical published jobs. Otherwise the policy includes jobs in the current queue and future jobs from the time it is enabled. AV1 jobs and untracked single-item conversions are outside this automatic policy.

For an eligible published HEVC job, the worker checks its original generation against the conversion record, checks stream/duration preservation while the local master exists, verifies the playable copy, copies and independently SHA-256 checks the original on the managed NAS, rechecks the configured/mounted endpoint, and verifies the playable copy and original again immediately before local removal. Failed, skipped, staged and incomplete conversions are excluded. If NAS is absent, full, changed, or contains conflicting bytes, the local original remains. Disabling or changing the policy during a transfer prevents that transfer from deleting its local original.

NAS masters use the existing `<base_dir>/media/cold-archive/low-loss-masters/<library-relative-path>` layout and durable tier receipts. Existing **Low-loss master storage** restore operations remain available; after restoring an original, this worker does not remove it again for the same completed job. Existing pre-encode raw-backup options remain independent. This policy backs up the published conversion's original before local reclamation and does not require an additional duplicate raw-backup copy.

Per-source locks and a shared storage lock allow other sources to keep encoding during a transfer. NAS copy/mount operations retain their existing NAS lock. A private state directory under `/var/lib/pc-game-archive/compression-retention` records policy revisions and per-item results. The published playable file is never removed by this worker. Reclaimed-byte totals describe removed local master files; other hard links, snapshots and filesystem allocation can affect physical free space.

## NAS connection UI and discovery

The NAS panel now refreshes actual mount status, connection errors and mounted capacity without overwriting edited host/share fields. Saving credentials does not establish a successful mount. A failed mount stays visibly disconnected. An explicit refresh button is available.

The old four-second portal poll also reapplied saved NAS preferences while the form was being edited. A saved disabled switch would replace the draft enabled switch, hide the dependent fields and move focus away. NAS preferences now have an independent draft: polling preserves the full form, conditional-field visibility, focus and the open settings section. Nonsecret drafts survive close/reopen and browser reload in the same tab. Passwords remain only in page memory and must be reentered after a full reload. Failed connections keep the draft and show a persistent error. Save & connect is explicit, Cancel reloads saved preferences, stale control responses are ignored, and serialized backend snapshot checks reject conflicting saves from another browser. Automatic build-version reloads wait until settings are closed and NAS edits are saved or discarded.

Discovery follows the primary private LAN's actual prefix, capped at `/22` (1,022 addresses), instead of always reducing a larger LAN to `/24`. It probes only SMB and NFS and excludes public, overlay and bridge interfaces. A file-server response does not prove the device's brand, capacity, correct share or access permissions. Enter the actual NAS IP/shared folder and verify mounted capacity before using it for backups.

## Install and recovery

```bash
sudo bash upgrade_to_v0.22.5.sh --check
sudo bash upgrade_to_v0.22.5.sh
```

The wrapper verifies hashes and runs isolated tests, including a disposable real HEVC encode → publish → simulated NAS copy → local removal → restore. That native test requires FFmpeg/FFprobe and never reads the appliance library. Installer preflight checks the supported source versions and Compose configuration. Activation backs up modified code and units, starts the separate worker, refreshes only the control plane and portal, and checks worker/portal health. Code activation failures restore the tracked originals. Existing retention policy/receipts and completed NAS transfers are data and are not undone by code rollback.

Local Linux tests and browser fixtures use temporary media and a simulated NAS; actual NAS endpoint verification is an additional deployment check. Do not treat these fixtures as proof that a particular NAS has been mounted. The policy remains disabled until explicitly applied by the operator.

Developer checks:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_*.py' -q
```

The native test is skipped locally when FFmpeg is unavailable and is mandatory in appliance preflight. Browser checks use Playwright Core and Windows Edge as configured in `tests/browser-retention.cjs`.
