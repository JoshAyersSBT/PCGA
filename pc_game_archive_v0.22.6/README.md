# PCGA 0.22.6 — backup and offload notifications

NAS mirrors, Intelligent Offload, manual NAS archives, and verified original-rip
offloads now appear in the same progress notification as optical ingest. Each
active transfer shows its current file and copying, checksum verification, or
local-space reclamation phase. File percentages come from rsync or actual bytes
processed. Unknown progress uses an indeterminate bar. Completion and failures
use the existing system notification and remain visible in NAS settings.

Multiple jobs coexist with optical ingest. The notification inherits the global
theme and supports narrow screens and accessible progress bars. Polling updates
status without changing settings drafts or keyboard focus.

The separate host-side activity reader collects small atomic progress records.
It identifies processes by boot ID and process start time, so stopped jobs do not
remain falsely active. It also observes transfers started before the update,
showing their running state without restarting them. Those older transfers have
indeterminate progress; new transfers provide file-level progress. An existing
original-retention worker can keep running with its existing module; its current
phase is still reported, and detailed byte progress starts when it next loads the
updated tier helper.

Transfer ownership and verification stay in the NAS and original-tier services.
NAS serialization, rsync hard links and partial copies, checksum verification,
endpoint checks, policy checks, and pre-delete hooks remain in place. A telemetry
write failure does not affect transfer decisions. This update includes the NAS
transient-job timeout repair using `TimeoutStartSec=infinity`.

Requires deployed **0.22.5**, with or without the NAS startup hotfix. On the
appliance, run the isolated checks and preflight, then apply:

```sh
sudo bash upgrade_to_v0.22.6.sh --check
sudo python3 install.py
```

Only the control service and portal are restarted. NAS transfers, encoders,
archive ingest, and original-retention workers are preserved. Installation
backs up code and restores it if activation fails. NAS preferences, queues,
retention policy, media files, and the immutable 0.22.5 bundle remain unchanged.

Refresh the portal after deployment. Inspect **Libraries → NAS** for persistent
job status. Active jobs also appear in the shared ingest progress overlay.
