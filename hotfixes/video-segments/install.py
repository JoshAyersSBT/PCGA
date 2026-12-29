"""Validate and deploy the PCGA player segment controls."""
import argparse
import datetime
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import time
from urllib.request import urlopen

import patch


STACK = Path("/opt/pc-game-archive")
PORTAL = STACK / "status/server.py"
COMPOSE = (
    "compose.yml", "compose.jellyfin-gpu.yml", "compose.immich.yml", "compose.romm.yml",
    "compose.arm.yml", "compose.status.yml", "compose.wolf.yml", "compose.moonlight-web.yml",
    "compose.game-lan.yml", "compose.nas.yml", "compose.netbird.yml", "compose.soulbeet.yml",
)


def replace(content, metadata):
    with tempfile.NamedTemporaryFile(dir=PORTAL.parent, delete=False) as handle:
        pending = Path(handle.name)
        try:
            handle.write(content)
            handle.flush()
            os.fchown(handle.fileno(), metadata.st_uid, metadata.st_gid)
            os.fchmod(handle.fileno(), stat.S_IMODE(metadata.st_mode))
            os.fsync(handle.fileno())
            os.replace(pending, PORTAL)
        finally:
            pending.unlink(missing_ok=True)


def restart():
    files = [flag for name in COMPOSE if (STACK / name).is_file() for flag in ("-f", name)]
    subprocess.run(["docker", "compose", *files, "up", "-d", "--no-deps", "--no-build",
                    "--pull", "never", "--force-recreate", "pcga-status"], cwd=STACK, check=True, timeout=120)


def verify():
    import ssl
    context = ssl.create_default_context(cafile="/etc/pc-game-archive/tls/pcga-ca.crt")
    for _ in range(20):
        try:
            with urlopen("https://127.0.0.1:8443/", context=context, timeout=4) as response:
                page = response.read()
            if b'id="video-skip-segment"' in page and b"function currentVideoSkipSegment()" in page:
                return
        except OSError:
            pass
        time.sleep(1)
    raise RuntimeError("The live player did not serve the segment controls.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    old = PORTAL.read_bytes()
    new = patch.portal(old.decode("utf-8")).encode("utf-8")
    if not args.apply:
        print("PCGA player segment patch validated.")
        return
    if new == old:
        verify()
        print("PCGA player segment controls are already installed.")
        return
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = Path("/var/backups/pc-game-archive/video-segments") / stamp
    backup.mkdir(parents=True, mode=0o700)
    (backup / "server.py").write_bytes(old)
    metadata = PORTAL.stat()
    try:
        replace(new, metadata)
        restart()
        verify()
    except Exception:
        replace(old, metadata)
        restart()
        raise
    print("PCGA player segment controls are live.")


if __name__ == "__main__":
    main()
