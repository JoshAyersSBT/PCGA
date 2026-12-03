# Guided PCGA setup — preview

One launcher opens a web preferences page, checks the host and bundled sources, and runs a checkpointed installation after you review and confirm the plan. The target application version is **0.22.4**; the installer has its own **0.1-preview** version.

**Fresh installation is experimental.** Local source-transition, recovery, security-boundary and browser tests have run. A complete clean Ubuntu VM installation, Docker activation and real GPU/optical/NAS tests have not. Use a disposable VM first. This preview does not establish production readiness.

## Start web setup

Use a dedicated **Ubuntu Server 24.04 LTS, x86-64, systemd** host with Python 3.11+, internet access and a regular sudo administrator. Mount the intended library filesystem first. Setup does not format disks or migrate libraries. It checks for at least 20 GiB free on the host and storage filesystems; content and staging need additional capacity.

From the checked-out repository or extracted setup bundle, as the regular administrator:

```bash
bash install.sh --web --experimental-fresh
```

Sudo authentication happens in the server terminal. Open the one-use loopback URL printed there. Choose storage, administrator, graphics hardware, optional Immich, and any optical drives. Select **Check installation plan**, review the changes, then confirm **Install PCGA**. Preferences remain a draft until that final action. Optical ingestion is off unless a drive is selected. Existing appliance upgrades retain their service, graphics and ingest configuration.

For a remote server, forward the setup port from your client before opening the printed URL in your client browser:

```bash
ssh -L 8787:127.0.0.1:8787 YOUR_ADMIN@YOUR_SERVER
```

Run the launcher inside that SSH session. Keep the same local and remote port: the web service validates its origin. Use `--setup-port 8788` and forward 8788 on both ends if necessary. Setup listens only on server loopback; it is not published on the LAN. The one-use link starts a browser session; reopening that consumed link requires the same authenticated browser or a restarted setup session. No account passwords are collected in the page.

Keep the setup terminal open. Closing the browser does not stop an active installation. A terminal/session interruption can stop a stage; use the saved recovery path below. The UI shows verified stage counts, rather than a guessed time or percentage.

## CLI and existing appliances

Read-only planning needs no sudo or journal creation:

```bash
bash install.sh --check --experimental-fresh --admin-user "$USER"
```

Apply the same preferences from the CLI, with explicit confirmation:

```bash
bash install.sh --apply --yes --experimental-fresh --admin-user "$USER" \
  --storage /srv/pc-game-archive --gpu auto
```

CLI options include `--no-immich`, repeated `--media-drive /dev/srN`, `--skip-nvidia-driver`, and `--lan-ip PRIVATE_RESERVED_IPV4`. Interactive CLI setup is also available with `bash install.sh --experimental-fresh`. The web page is the preferred preferences flow.

For a recognized **0.20.0 through 0.22.3** appliance, use `bash install.sh --web` and review the remaining upgrade stages. The storage path is read from its configuration and cannot be moved through this UI. Unsupported older versions and unknown partial installations are rejected; no source-version guards are bypassed. Existing settings and libraries remain managed by each versioned upgrader.

## Recovery and verification

The root worker records a private journal and stage logs under `/var/lib/pc-game-archive/installer/`. A stage becomes complete only after the expected TLS portal version responds. Final checks also require the expected compression and Archive.org workers. The setup lock prevents simultaneous installs.

If a stage fails, inspect the named private log in the server terminal. Correct the reported issue, keep the **same checkout or extracted bundle**, and run:

```bash
bash install.sh --resume
```

Resume loads the original preferences from the private journal; additional preference flags do not replace that plan. The web page also offers **Resume setup** for an incomplete plan. Installer-source changes invalidate resume. A driver reboot pauses installation; reboot first, then resume from the same source. Do not delete the journal to force a different plan over an unfinished stack.

Source checks and health checks complement backups. Host package installation, Docker volumes and external services are not covered by a global transaction or automatic whole-host rollback. Native versioned upgrades keep their own code backups and guards. Retain a host snapshot and data backup before an appliance upgrade. Active Archive.org jobs are checkpointed for worker replacement and only the jobs paused by setup are resumed automatically; staging and review items are retained. Compression worker replacement uses its native safe-requeue upgrade.

After success, follow [first-run configuration](../docs/CONFIGURATION.md): trust the public appliance CA, create service accounts, configure libraries, select compression/NAS preferences, supply any legally obtained firmware, and test an import and playback path. Setup does not silently enable raw-file deletion or NAS backups.

## Service architecture

The setup UI/API runs as the regular administrator. A separate root worker accepts only state, plan, install and resume operations over a protected local Unix socket. It checks the connecting UID and executes fixed, validated installer arguments. The browser has no shell endpoint, Docker socket, host credentials or raw stage-log access. Browser sessions use a one-use bootstrap link, HttpOnly cookie, origin/Host validation and CSRF protection.

The worker orchestrates independent runtime services and persistent job workers. This establishes the service boundary for setup; it does not claim that the existing portal and every legacy host helper have already been split into small services. See [architecture and development boundaries](../docs/ARCHITECTURE.md#service-boundaries-and-setup).

## Reproducible inputs and local checks

`manifest.json` locks the exact source files consumed by setup. The original historical release directories are unchanged. Fresh setup generates a private bootstrap program from the historical base, seeds a complete 0.19.76 component baseline **before first activation**, then uses the supplied 0.20.0 migration and the guarded 0.21/0.22 sequence. The baseline overlay is allowed only for the owned fresh-bootstrap journal. Source provenance is recorded in [payload/SOURCE.json](payload/SOURCE.json).

Developer checks, without installing PCGA:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s installer/tests -p 'test_*.py' -q
python3 tools/build_setup_bundle.py
```

Tests use temporary state and injected execution for recovery, real guarded portal source transitions, and local HTTP/Unix-socket fixtures. Browser tests use Playwright Core with Windows Edge as configured in `tests/browser_setup.cjs` and `tests/browser_upgrade_setup.cjs`. They simulate installer progress; they do not activate a host. Rebuild the source manifest with `tools/build_installer_manifest.py` only when intentionally changing the packaged inputs.
