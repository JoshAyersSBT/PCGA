# NAS mirror startup repair for 0.22.5

Manual NAS jobs passed `TimeoutStartSec=0` to the transient systemd-unit API.
The appliance journal showed these jobs immediately failing with a startup
timeout. This repair uses the documented `infinity` value instead.

The repair first reproduces the failure and correction with two harmless
`sleep` commands on the actual appliance. It aborts if that diagnosis is not
confirmed. It backs up the current control executable, changes only the NAS
launcher, restarts the control service, and verifies that compression, archive
ingest, and original-retention workers retain their PIDs. NAS settings and media
are unchanged. Activation failures restore the previous control executable.

From a copy of this directory on the appliance, first check, then apply:

```sh
sudo python3 repair.py --expected-host NAS_IP --expected-share SHARE
sudo python3 repair.py --expected-host NAS_IP --expected-share SHARE --apply
```

Use the configured target, then start **Mirror now** through the normal PCGA
action. The existing mirror helper mounts the NAS in the job's namespace when
needed and copies the selected media libraries. It does not delete local files.
The original-rip backup and cleanup policy is separate and remains unchanged.

The machine-readable result is stored at
`/var/lib/pc-game-archive/nas/mirror-startup-repair.json`. This hotfix leaves the
0.22.5 release bundle and its published hashes unchanged.
