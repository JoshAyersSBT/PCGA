# First-run configuration

Start with the [installation guide](INSTALLATION.md) and confirm which version is installed. The paths below describe the current portal. Earlier versions can have different labels and fewer features. See [upgrade status](UPGRADING.md) for the latest verified appliance version.

## 1. Establish the appliance baseline

Open the trusted HTTPS portal and then **Control Center**. Check **Services**, **Diagnostics**, and **System** before adding bulk work. Confirm the server address, archive disk and enabled services match your installation choices.

Use **Display** to choose the screen layout, theme, colors and typography. The intent is a shared style across browsing, settings and integrated players.

For a native application login, run `sudo game-archive credentials` in your server terminal. Use **Advanced → Native application interfaces** for application-specific configuration. Avoid resetting an initialized service just because it does not accept a guessed/default password.

## 2. Confirm libraries and storage

Open **Libraries & Storage → Canonical libraries**. Confirm the archive root is on the intended mounted filesystem. Read it on the server if needed:

```bash
sudo cat /etc/pc-game-archive/archive-root
```

The standard layout under that root includes:

| Relative location | Content |
| --- | --- |
| `media/library/movies/` | Movies |
| `media/library/tv/` | TV shows |
| `media/library/music/` | Music |
| `media/library/home-videos/` | Home videos |
| `media/library/photos/` | Shared photos |
| `media/library/console-games/roms/PLATFORM/` | ROMs organized by the supported RomM platform slug |
| `media/library/console-games/bios/PLATFORM/` | Operator-supplied console firmware |
| `media/library/software/Archive Imports/` | Preserved software from Archive.org imports |
| `media/library/archive-imports/supporting-files/` | Preserved documents, save/progress files and other supporting import data |
| `ingest/archive-imports/` | Temporary/resumable Archive.org job staging |

Use the managed PC game intake/setup flows for installed games rather than moving their runtime directories by hand. The later Archive.org locations appear when that feature is installed and used. Existing libraries do not need to be moved merely to match this table; preserve your configured paths.

## 3. Configure media and photos

In **Media & Photos**, inspect **Movies, TV & Music** and **Photos**. The appliance bootstrap is intended to set up service storage paths and library mappings. Confirm those mappings before making a separate native library that points at the same files.

1. Add or import a small known media file into the intended library.
2. Allow indexing, or use the relevant library refresh control.
3. Confirm its title, artwork and library location.
4. Play it through the portal and check audio, subtitles and progress where applicable.
5. For music, check the album/artist grouping and playlist behavior.
6. For photos, confirm the configured shared library appears in the enabled photo service and portal.

Use native Jellyfin/Immich administration through **Advanced** for settings outside the PCGA panel. Configure any enabled metadata-provider credentials in their relevant service/settings surface. Indexing and metadata matching are separate from verifying playback.

## 4. Configure console games and firmware

Open **Games & Emulation → Console games & emulation** and verify RomM is available.

- Place content in the configured platform folders, such as `roms/snes/`, `roms/nds/`, or `roms/ps2/`. Use the supported platform slugs shown by the appliance.
- Supply any required firmware in the matching `bios/PLATFORM/` folder. Game content and firmware are not bundled with PCGA.
- Request a library/metadata scan. A title can be present without a complete provider match or artwork.
- Open a title and check its available cores, firmware and play action. Validate one known compatible game/homebrew before importing a large collection.

Supported EmulatorJS systems use the browser player. Play! PS2 browser play is experimental and expects a supported single-file image. Native emulator installation/platform mapping alone does not provide a complete integrated native play/streaming path.

On 0.22.3 and later, **Saved progress** lists states from the server's connected RomM account. Resume only states with an available recorded core and compatible core version. This reads existing RomM states; it does not automatically upload browser saves or convert Play! memory-card backups.

## 5. Configure PC game setup and streaming

In **Games & Emulation**, review **PC games & LAN sessions** and **PC game compatibility · Wine / Proton**. Configure the runtime and streaming components appropriate to your host's GPU and game.

Use a single known title to verify the sequence: metadata/profile → installed files or explicit setup → launcher → stream → audio/input → clean session exit. A downloaded package or library profile does not establish that the game is installed or runnable.

Store integrations need their own account authorization. Steam's optional native client handles its own sign-in, installation and Remote Play flow; it is a separate path from a Wolf catalog entry. Install/setup actions should be deliberate, especially for software preserved by an Archive.org import.

## 6. Configure NAS storage before requiring backups

Open **Libraries & Storage → Find NAS backup devices** and **NAS storage tier**. Select the intended SMB/NFS endpoint, share/export and credentials using those controls.

Verify the managed mount is the real target and that a small test copy can be read back. Start with the appropriate mirror workflow when validating original-file backups. Tier/offload modes can affect local retention and should be chosen for their documented behavior.

Compression's raw-backup option requires the configured NAS to be enabled, mounted, matched to its saved endpoint and using Mirror mode. A backup-dependent job waits when those conditions are not met. It does not treat an ordinary local directory as a substitute NAS.

The backup source is the managed video file presented to the encoder, not necessarily an original optical-disc ISO. Retaining local masters, derivatives and NAS copies has separate storage costs.

## 7. Set up compression with a small explicit batch

Open **Ingest & Review → HEVC / AV1 compression**.

1. Choose an available HEVC or AV1 codec, quality and minimum actual savings.
2. Set filters such as library, minimum size, codec, resolution or title/path.
3. Use **Preview & estimate** to inspect the matching files and estimated copy sizes.
4. Use **Apply & start encoding** for the reviewed batch when ready.
5. Watch each item's stage and progress, then inspect the result and publication state.

Eligible inputs are settled managed MKV videos under the implemented stream-preservation rules. The estimate is a model, not a trial encode or guaranteed reclaimed space. Publication and original/master retention affect actual disk use.

Choose one to four workers under Compression settings; the bounded pool uses two by default. Save worker defaults explicitly. Repartitioning normally waits for current jobs to finish.

Only after checking the batch behavior, enable **Compress newly ingested matching videos automatically** if wanted, then **Save defaults**. This governs future eligible arrivals rather than starting a retroactive whole-library conversion. The optional raw-original NAS backup setting is also explicit; queued jobs retain the settings captured for them.

See the [settings interaction contract](../pc_game_archive_v0.21.1/SETTINGS_INTERACTIONS.md) for draft/save/cancel behavior and the [compression details](../pc_game_archive_v0.21.1/README.md) for eligibility and preservation limits. Earlier button wording differs; use the controls in your installed version.

## 8. Configure disc ingest and review

Under **Ingest & Review → Optical ingest**, verify the selected drive roles and enabled ingest behavior. Use only the optical devices you intend PCGA to process.

Start with one disc. Inspect identification, extraction/ripping progress, metadata and the resulting library location. Use **Classification & review** when evidence is insufficient. A copy/rip finishing and a correct playable/indexed item are separate checks.

A machine without optical drives can use file uploads and the installed digital-import features; it does not need automatic optical ripping enabled.

## 9. Try an Archive.org import

Available after the 0.22.0 import feature is installed; music and per-completed-source sorting require 0.22.1. The broader contextual classifier is in 0.22.4.

1. In **Console Games** or **PC Games**, choose **Import Archive.org link**.
2. Paste the item, collection or file link and select **Preview link**.
3. Review the inventory and exclusions, then choose **Start import**.
4. Watch **Downloads** and the sorted-item view as completed sources are processed.
5. Resolve only items still needing a category/platform after automatic rules have been applied.
6. On 0.22.4, use **Recheck routing rules** for retained unresolved items when appropriate.

ROMs/firmware use managed RomM routes, validated music goes to the Jellyfin music library, and software/support files are preserved separately. ZIP/TAR extraction is implemented; 7z/RAR need the existing manual handling. Keep a paused/review job's staging until you decide how to resolve it. **Discard staged files** is an explicit disposal action and retains already imported library copies.

## 10. Configure remote access after LAN access works

In **Remote Access**, check **LAN portal identity**, **Remote networking**, and the provider you intend to use. NetBird, Tailscale and ZeroTier controls depend on the components installed on your appliance; choose the path you are actually configuring.

Establish local trusted HTTPS and a working local game/media session first. Then enroll the server and client through the selected provider's supported flow, configure its access policy, and test access to the portal over that network. Test game-streaming connectivity separately from opening the portal page.

Use the appliance's actual address/identity and retain certificate trust on the client. Keep native administrative service ports on the intended private network rather than forwarding the entire service-port list to the public internet.

## Default service ports

These are troubleshooting defaults, not a list of ports to expose. Installer overrides and your actual Compose configuration take precedence. The main setup surface remains the portal.

| Port | Service/path |
| --- | --- |
| 8443 HTTPS | PCGA portal |
| 8098 HTTP | Initial status and public CA download |
| 8096 HTTP | Jellyfin native interface |
| 8082 HTTP | RomM native interface |
| 2283 HTTP | Immich native interface |
| 8081 HTTP | ARM native interface when enabled |
| 8080 HTTP | Wolf Den native administration |
| 8101 HTTPS | Moonlight Web path when configured |

Streaming transports and optional remote-management services have additional requirements; use their configured diagnostics instead of assuming this table covers them.

## NetBird off-LAN validation

The bundled self-hosted control plane starts on the LAN. For persistent off-LAN access, the client needs an enrolled peer and a reachable management address with valid TLS, plus reachable signaling and relay services. Limit the peer policy to the PCGA services it needs and keep the portal behind the overlay.

A temporary Windows peer reached PCGA 0.22.14 from outside the LAN over NetBird. Sixteen checks passed across portal and service status, game and media catalogs, artwork, series browsing, MP4 startup and seeking, and a FLAC byte range. Continuous client playback, live game streaming, and permanent WAN enrollment require separate validation.

## Troubleshooting and acceptance checks

| Symptom | First checks |
| --- | --- |
| HTTPS warning or browser player fails to initialize | Correct server identity, verified CA trusted on the client, HTTPS URL and secure browser context |
| Library appears empty | Correct disk/mount, enabled service health, configured mapping, platform/folder naming and scan/indexing state |
| A NAS backup waits | Saved endpoint, real managed mount, credentials, Mirror mode and free space |
| Compression cannot find files | Installed feature version, filters, settled managed MKV eligibility and encoder availability |
| A standard ROM still asks for review | Installed classifier/worker version, evidence shown for the unit, unsupported container, damaged header or conflicting platform context |
| Downloaded PC software has no Play action | Installed/setup state and supported runtime/launch path; file import alone does not install it |
| Upgrade rejects a version | Follow the required source version and inspect local modifications; do not edit the version declaration to bypass the guard |
| Service fails repeatedly | Relevant service status/logs and its bootstrap state before attempting a reset |

Useful server-side diagnostics on the versions that include them:

```bash
sudo game-archive status
sudo game-archive doctor
sudo game-archive pipeline-status
sudo journalctl -u pcga-control.service -n 80 --no-pager
sudo journalctl -u pcga-compression.service -n 80 --no-pager
sudo journalctl -u pcga-archive-import.service -n 80 --no-pager
```

Before treating setup as complete, confirm a real library record, a real playback/launch path, one recoverable test import, and any storage/backup behavior you enabled. Record the versions and hardware used. Service health alone does not validate all games, clients or devices.
