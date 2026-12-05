#!/usr/bin/env python3
"""Install the PCGA 0.22.14 Jellyfin 12 disc repair fix on the appliance."""
import argparse
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import ssl
import stat
import subprocess
import tempfile
import time
import urllib.request

from patch import FROM_VERSION, VERSION, classifier, control, portal

HERE = Path(__file__).resolve().parent
STACK = Path("/opt/pc-game-archive")
SERVER = STACK / "status/server.py"
CONTROL = Path("/usr/local/sbin/pcga-control")
CLASSIFIER = Path("/usr/local/sbin/pcga-classify")
MODULE = CLASSIFIER.with_name("pcga_disc_repair.py")
ORIGIN = "https://127.0.0.1:8443"
PREVIOUS_REPAIR_SHA256 = "a630aceda69c08e7708aa00a57bbc6e354c2c2dfdc20eb8445eca4bec6d7117d"
OVERLAY_MARKER = 'class="video-overlay video-player-top"'
COMPOSE_FILES = (
    "compose.yml", "compose.jellyfin-gpu.yml", "compose.immich.yml",
    "compose.romm.yml", "compose.arm.yml", "compose.status.yml",
    "compose.wolf.yml", "compose.moonlight-web.yml", "compose.game-lan.yml",
    "compose.nas.yml", "compose.netbird.yml", "compose.soulbeet.yml",
)


def compose(*args):
    files = [str(STACK / name) for name in COMPOSE_FILES if (STACK / name).is_file()]
    command = ["docker", "compose", *[flag for file in files for flag in ("-f", file)], *args]
    subprocess.run(command, check=True, timeout=120, cwd=STACK)


def replace_file(target, content, metadata):
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".disc-repair-", delete=False) as temp:
        pending = Path(temp.name)
        try:
            temp.write(content)
            temp.flush()
            os.fsync(temp.fileno())
            if metadata is None:
                os.fchmod(temp.fileno(), 0o644)
            else:
                os.fchown(temp.fileno(), metadata.st_uid, metadata.st_gid)
                os.fchmod(temp.fileno(), stat.S_IMODE(metadata.st_mode))
            os.replace(pending, target)
        finally:
            pending.unlink(missing_ok=True)


def verify(client, version, attempts=1):
    for attempt in range(attempts):
        try:
            for endpoint in ("/api/status", "/api/control/logs/catalog"):
                with client.open(ORIGIN + endpoint, timeout=8) as response:
                    if json.load(response).get("version") != version:
                        raise RuntimeError(f"{endpoint} is running an unexpected version.")
            with client.open(ORIGIN + "/", timeout=8) as response:
                page = response.read().decode("utf-8")
            if f"PORTAL_BUILD_VERSION='{version}'" not in page:
                raise RuntimeError("The page is serving an unexpected build version.")
            if version == VERSION and (OVERLAY_MARKER not in page or 'id="video-stream-badge"' in page):
                raise RuntimeError("The portal is serving unexpected player markup.")
            return
        except (OSError, ValueError, RuntimeError):
            if attempt + 1 == attempts:
                raise
            time.sleep(2)


def read_updates():
    changes = {}
    module = (HERE / MODULE.name).read_bytes()
    compile(module, MODULE.name, "exec")
    previous_module = MODULE.read_bytes() if MODULE.exists() else None
    if MODULE.is_symlink() or (previous_module not in (None, module) and
                              hashlib.sha256(previous_module).hexdigest() != PREVIOUS_REPAIR_SHA256):
        raise ValueError("Unexpected installed disc repair module.")
    changes[MODULE] = previous_module, module, MODULE.stat() if MODULE.exists() else None
    for target, patch in ((SERVER, portal), (CONTROL, control), (CLASSIFIER, classifier)):
        metadata = target.lstat()
        if not stat.S_ISREG(metadata.st_mode):
            raise ValueError(f"Expected a regular file at {target}.")
        original = target.read_bytes()
        updated = patch(original.decode("utf-8")).encode("utf-8")
        changes[target] = original, updated, metadata
    return changes


def restart():
    subprocess.run(["systemctl", "restart", "pcga-control.service"], check=True, timeout=45)
    compose("up", "-d", "--no-deps", "--no-build", "--pull", "never", "--force-recreate", "pcga-status")


def check_package():
    manifest = json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))
    if manifest["version"] != VERSION:
        raise ValueError("Unexpected package version.")
    for name, expected in manifest["files"].items():
        if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Package checksum mismatch for {name}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit("Run using sudo on the PCGA appliance.")
    check_package()
    ca = ssl.create_default_context(cafile="/etc/pc-game-archive/tls/pcga-ca.crt")
    client = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ca)
    )
    with open("/run/pcga-ui-upgrade.lock", "a", encoding="utf-8") as lock, \
            open("/run/pcga-classifier.lock", "a", encoding="utf-8") as classifier_lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(classifier_lock, fcntl.LOCK_EX)
        changes = read_updates()
        compose("config", "--quiet")
        print(f"PCGA {VERSION} preflight passed. Portal and control will restart.", flush=True)
        if args.check:
            return
        if all(original == updated for original, updated, _ in changes.values()):
            try:
                verify(client, VERSION)
            except (OSError, ValueError, RuntimeError):
                restart()
                verify(client, VERSION, attempts=20)
            print(f"PCGA {VERSION} is active.", flush=True)
            return
        verify(client, FROM_VERSION)

        timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup = Path("/var/backups/pc-game-archive") / (f"v{VERSION}-" + timestamp)
        backup.mkdir(mode=0o700, parents=True)
        for target, (original, _, _) in changes.items():
            if original is not None:
                (backup / target.name).write_bytes(original)
        print(f"Installing PCGA {VERSION}.", flush=True)
        replaced = []
        try:
            for target, (original, updated, metadata) in changes.items():
                current = target.read_bytes() if target.exists() else None
                if current != original or target.is_symlink():
                    raise RuntimeError(f"Source changed during preflight at {target}.")
                replace_file(target, updated, metadata)
                replaced.append(target)
            restart()
            verify(client, VERSION, attempts=20)
        except BaseException:
            print(f"Activation failed. Restoring source from {backup}.", flush=True)
            for target in replaced:
                original, _, metadata = changes[target]
                if original is None:
                    target.unlink()
                else:
                    replace_file(target, original, metadata)
            if replaced:
                restart()
                verify(client, FROM_VERSION, attempts=20)
            raise
        print(f"PCGA {VERSION} verified on the appliance. Backup at {backup}.", flush=True)


if __name__ == "__main__":
    main()
