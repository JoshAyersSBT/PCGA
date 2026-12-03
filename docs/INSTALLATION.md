# Installing PCGA

This guide covers host preparation, the available bootstrap, version selection, and checking the installation. Continue with [first-run configuration](CONFIGURATION.md) once the appliance is running.

## Choose the correct installation path

| Starting point | Path |
| --- | --- |
| Existing PCGA 0.22.3 | Apply the [0.22.4 upgrade](UPGRADING.md#current-update) after its preflight and an archive-job checkpoint |
| Existing PCGA 0.20.0 through 0.22.2 | Use the [guided setup preview](../installer/README.md) to orchestrate the remaining guarded stages, or follow the [versioned sequence](UPGRADING.md#upgrade-packages) manually |
| An earlier PCGA installation | Check the exact source versions accepted by its next upgrader; preserve its data and configuration |
| A new Ubuntu 24.04 x86-64 server | Prepare the host below, then use the opt-in [web setup preview](../installer/README.md). A complete clean-machine activation test remains outstanding |

**Delivery status:** the application 0.22.4 ZIP remains an incremental pre-release requiring 0.22.3. The separate **0.1-preview guided installer** now bundles the historical bootstrap, a complete 0.19.76 baseline, the 0.20.0 migration and the guarded current upgrade sequence. It provides web preferences and resumable orchestration. Local source-transition, recovery and browser checks have passed; a complete fresh Ubuntu VM/hardware installation has **not** been run. Start with a disposable VM and retain backups for existing appliances.

## 1. Prepare the host

The bundled base installer targets **Ubuntu Server 24.04 LTS**. Use a dedicated host or a VM with the device passthrough needed by your chosen features. Other operating systems and architectures need separate validation; do not use `--force-os` as a substitute for that work.

| Requirement | What to plan |
| --- | --- |
| Administrator | A regular Linux user with sudo access and a reliable SSH or local console session |
| CPU and memory | Capacity for the services you enable; simultaneous game sessions, photo indexing, ripping and encoding add load |
| Library storage | Space for final content **and** staging, extracted archives, original/master copies and derivatives |
| Network | A stable LAN address, working DNS/time, and internet access for packages, container images and optional metadata services |
| Graphics | A supported GPU/driver/render node for the streaming or acceleration paths you intend to use |
| Optical drives | Optional; the actual `/dev/srN` devices intended for disc ingest must be accessible to the host |
| NAS | Optional; configure it after local storage works and verify the mount before enabling backup-dependent jobs |

There is no single verified minimum RAM/disk specification for every service combination. Start with the services you need and increase concurrency after checking their real resource use.

Install the OS using the [official Ubuntu Server installation instructions](https://ubuntu.com/server/docs/installation/). Reserve the server's LAN address in DHCP, or configure a stable address through your network's normal administration tools.

On the server, install the tools needed to obtain and inspect the source:

```bash
sudo apt update
sudo apt install -y git ca-certificates curl python3 openssl unzip
```

The historical base installer installs its Docker/Compose and media dependencies itself. Review existing Docker workloads and occupied ports before using it on a shared machine.

## 2. Select and verify storage

The default archive root is `/srv/pc-game-archive`. Choose the actual mounted data filesystem before installing. The stack configuration and private service state are stored separately from that library root.

```bash
lsblk -f
findmnt
```

If you use a dedicated data disk, configure its persistent mount using your host's storage administration tools. Then check the selected location, replacing the path below if needed:

```bash
findmnt --target /srv/pc-game-archive
df -hT /srv/pc-game-archive
```

Check that the reported filesystem is the disk you intended. Creating a directory does not mount a data disk. Disk formatting and migration of an existing library are outside these setup commands.

## 3. Obtain the repository

```bash
git clone https://github.com/JoshAyersSBT/PCGA.git
cd PCGA
git rev-parse HEAD
```

Retain the commit ID with your installation notes. Read the selected package's README before executing its installer. Downloaded release ZIPs also include a checksum alongside the release where supplied.

## 4. Select an installer or upgrade

### Existing appliance

Check the installed version from the portal or, on an already configured HTTPS appliance, from the server:

```bash
curl --fail --show-error --cacert /etc/pc-game-archive/tls/pcga-ca.crt \
  https://127.0.0.1:8443/api/status
```

Use the [upgrade guide](UPGRADING.md). Each source-version check is a prerequisite, not a version string to edit around. For 0.22.4, pause active Archive.org jobs and wait for their checkpoint before replacing the worker; retain the IDs of jobs you intend to resume.

### New appliance

From the repository root, launch the separate setup web service:

```bash
bash install.sh --web --experimental-fresh
```

Use the one-use URL printed in the terminal. For remote setup, use SSH port forwarding as described in the [setup guide](../installer/README.md#start-web-setup). Choose preferences, check the plan, and explicitly confirm **Install PCGA**. Keep the terminal open; verified stage progress and recovery are available in the page. The same guide covers a read-only CLI plan and `bash install.sh --resume` after a failure or driver reboot.

The preview performs the consolidated bootstrap before running guarded migrations. It does not format disks or skip version checks. After installation, complete certificate trust, service accounts and libraries below. The [historical bootstrap appendix](#appendix-historical-01913-bootstrap) remains reference material for older releases; run the consolidated launcher for the current preview path.

## 5. Open the portal and establish certificate trust

After a successful bootstrap, use the addresses printed by that installer. Default entry points are:

| Address | Purpose |
| --- | --- |
| `https://SERVER_IP:8443/` | Main trusted portal |
| `http://SERVER_IP:8098/` | Initial LAN status/trust bootstrap |
| `http://SERVER_IP:8098/pcga-ca.crt` | Download the appliance's public local CA certificate |

Replace `SERVER_IP` with the actual reserved address. Custom-port installations should use their printed endpoints.

On the server, inspect the public CA fingerprint:

```bash
openssl x509 -in /etc/pc-game-archive/tls/pcga-ca.crt \
  -noout -subject -fingerprint -sha256
```

Download the public CA to the client, compare its fingerprint with the server through your trusted console/SSH session, and import it into that client's trusted root-CA store. On an Ubuntu client, after obtaining the verified `pcga-ca.crt`:

```bash
sudo cp pcga-ca.crt /usr/local/share/ca-certificates/pcga-ca.crt
sudo update-ca-certificates
```

See [Ubuntu's CA trust-store instructions](https://ubuntu.com/server/docs/how-to/security/install-a-root-ca-certificate-in-the-trust-store/). Other clients use their operating system/browser certificate management; some browsers maintain their own certificate store. Reopen the browser and confirm the HTTPS portal loads without a certificate error.

Only the **public certificate** belongs on clients. Private CA/server keys stay on the appliance. Browser game/streaming features need the intended trusted HTTPS context; disabling certificate checks is not a setup step.

## 6. Retrieve the appliance login and check services

On an installation that has completed the appliance-credential bootstrap, display its managed service login in your own server terminal:

```bash
sudo game-archive credentials
```

Use Control Center as the main setup surface. Native service interfaces are available through **Advanced** for service-specific administration. Keep generated credentials and service configuration private.

Read-only checks on the server:

```bash
sudo game-archive status
sudo game-archive doctor
sudo game-archive pipeline-status
sudo cat /etc/pc-game-archive/archive-root
```

On a current upgraded appliance, check the additional workers you have installed:

```bash
sudo systemctl status pcga-control.service pcga-compression.service \
  pcga-archive-import.service --no-pager
```

The older historical bootstrap does not include every newer worker. Services deliberately disabled or not yet introduced in your installed version need not be present. Component versions can also differ: for example, the verified 0.22.3 portal uses the 0.21.3 compression worker.

## 7. Configure and verify one workflow at a time

Follow the [configuration guide](CONFIGURATION.md) in this order:

1. Confirm local storage, trusted HTTPS, and service health.
2. Check the Jellyfin/RomM/photo libraries you enabled.
3. Add one known file and confirm the intended library record appears.
4. Test the relevant playback or game path.
5. Configure NAS storage and verify a small backup before making it a job requirement.
6. Preview a small compression batch before enabling automatic ingest defaults.
7. Configure optical ingest and remote access only for the devices/networks you intend to use.

Retain the backup locations printed by upgraders. Back up library data, host configuration and private service state through your normal backup process; installer code rollback is not a full data backup.

## Appendix: historical 0.19.13 bootstrap

This is an advanced/reference path for the older appliance, **not a clean install of 0.22.4**. Its changing upstream packages/images and a new host's devices require validation. Run it only on a host you intend to configure as that appliance.

From the repository root:

```bash
cd pc_game_archive_v0.19.13
sha256sum --check --quiet MANIFEST.sha256
chmod +x pc_game_archive_setup_v0.17.53-base.sh \
  upgrade_to_v0.19.13.sh pc_game_archive_setup_v0.19.13.sh
bash ./pc_game_archive_setup_v0.17.53-base.sh --help
```

The executable-bit step is needed for the wrapper's child-script checks when these files are checked out without executable modes. It does not alter their byte checksums.

Example with default library storage and GPU detection:

```bash
sudo bash ./pc_game_archive_setup_v0.19.13.sh \
  --storage /srv/pc-game-archive \
  --admin-user "$USER" \
  --gpu auto
```

`$USER` should be your regular administrator account, not root. If you are in a root shell, substitute the intended username explicitly. The installer changes host packages, groups, configuration and services; it is not a read-only preflight.

Options implemented by this base script include:

| Option | Meaning |
| --- | --- |
| `--storage /path` | Set the archive root |
| `--gpu auto`, `nvidia`, `amd`, `intel`, or `none` | Select GPU handling; `none` leaves GPU-dependent features unavailable |
| `--render-node /dev/dri/renderD128` | Select the actual DRM render node when automatic detection is insufficient |
| `--media-drive /dev/sr0` | Assign an optical ingest drive; repeat for each intended drive |
| `--no-media-ripper` | Omit automatic optical media ripping |
| `--no-jellyfin`, `--no-romm`, `--no-immich` | Omit a service from this base installation |
| `--skip-nvidia-driver` | Keep the installer from installing the Ubuntu NVIDIA driver |

Inspect your devices with `ls -l /dev/dri` and `lsblk` before selecting render nodes or optical drives. If the installer reports that a driver reboot is required, follow its printed recovery/rerun directions before continuing. The base script's `--no-start` option is not a dry run, and the wrapper's subsequent upgrader can still activate services.

Afterward, use the printed portal URL and the [configuration guide](CONFIGURATION.md) for features present in that version. **Stop at the version boundary:** the repository does not provide a verified sequence from this historical result to the current 0.20.0 prerequisite. Record the actual installed version before planning any further migration.
