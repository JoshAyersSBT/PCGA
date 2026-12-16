#!/usr/bin/env python3
"""Upgrade PCGA 0.22.16 to 0.22.17 with exact Blu-ray pressing classification."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import ssl
import stat
import subprocess
import tempfile
import time
import urllib.request

from pcga_bluray_reference import load_catalog, SUBTYPE
from release_version import FROM_VERSION, VERSION, control, portal


HERE = Path(__file__).resolve().parent
BIN = Path("/usr/local/sbin")
CLASSIFIER = BIN / "pcga-classify"
REVIEW = BIN / "pcga-manual-review"
STRUCTURE = BIN / "pcga-disc-structure"
BACKUPS = Path("/var/backups/pc-game-archive/bluray-disc-reference")
STACK = Path("/opt/pc-game-archive")
SERVER = STACK / "status/server.py"
CONTROL = BIN / "pcga-control"
ORIGIN = "https://127.0.0.1:8443"
COMPOSE_FILES = (
    "compose.yml", "compose.jellyfin-gpu.yml", "compose.immich.yml",
    "compose.romm.yml", "compose.arm.yml", "compose.status.yml",
    "compose.wolf.yml", "compose.moonlight-web.yml", "compose.game-lan.yml",
    "compose.nas.yml", "compose.netbird.yml", "compose.soulbeet.yml",
)
MARKER = "# PCGA Blu-ray disc reference"
AUTO_MARKER = "# PCGA verified Disc 2 automatic publication"
DISCDB_MARKER = "# PCGA exact-pressing DiscDB classification"


def apply_changes(source, replacements, marker=MARKER):
    if marker in source:
        return source
    for old, new in replacements:
        if source.count(old) != 1:
            raise ValueError(f"Unexpected installed source near {old.strip()[:75]}")
        source = source.replace(old, new, 1)
    updated = source.rstrip() + "\n\n" + marker + "\n"
    compile(updated, "PCGA Blu-ray reference", "exec")
    return updated


def patch_classifier(source):
    source = apply_changes(source, [
        ("""    optical_handled=set()
""", """    from pcga_bluray_reference import classify_reference, SUBTYPE

    reference_matches = {}
    optical_handled=set()
"""),
        ("""        optical_handled,moved=process(root,candidates,config,timeout,args.no_move)
""", """        for candidate in candidates:
            if settled(candidate, settle):
                match = classify_reference(candidate, media_manifest(candidate), VIDEO_EXTS, Decision, log)
                if match:
                    reference_matches[candidate] = match
        series_candidates = [candidate for candidate in candidates if candidate not in reference_matches]
        optical_handled,moved=process(root,series_candidates,config,timeout,args.no_move)
"""),
        ("""        d=inspect_local(src)
        if d.subtype=='optical-multi-disc'""", """        reference = reference_matches.get(src)
        if args.path:
            reference = classify_reference(src, media_manifest(src), VIDEO_EXTS, Decision, log)
        d = reference or inspect_local(src)
        if not reference and d.subtype=='optical-multi-disc'"""),
        ("""        elif d.classification in ('movie','video','tv'):
            d=enrich_video(d,timeout)
""", """        elif not reference and d.classification in ('movie','video','tv'):
            d=enrich_video(d,timeout)
"""),
        ("""        hard_review={'optical-multi-title'""", """        hard_review={SUBTYPE, 'optical-multi-title'"""),
    ])
    anchor = "        if args.json:\n            print(json.dumps(asdict(d),indent=2,sort_keys=True))\n"
    scheduling = """        if reference and not args.no_move and d.confidence >= auto_threshold():
            from pcga_bluray_autopublish import schedule
            try:
                schedule(root, src, d, log)
            except (OSError, subprocess.SubprocessError) as exc:
                log(f'Could not queue verified Blu-ray split: {type(exc).__name__}')
"""
    source = apply_changes(source, [(anchor, scheduling + anchor)], AUTO_MARKER)
    return apply_changes(source, [
        ("""    reference_matches = {}
""", """    from pcga_discdb_publish import decision_for, SUBTYPE as DISCDB_SUBTYPE

    def reference_for(path):
        media = media_manifest(path)
        try:
            match = decision_for(path, media, VIDEO_EXTS, Decision)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            log(f'TheDiscDB lookup unavailable for {path.name}: {type(exc).__name__}')
            match = None
        return match or classify_reference(path, media, VIDEO_EXTS, Decision, log)

    reference_matches = {}
"""),
        ("match = classify_reference(candidate, media_manifest(candidate), VIDEO_EXTS, Decision, log)",
         "match = reference_for(candidate)"),
        ("reference = classify_reference(src, media_manifest(src), VIDEO_EXTS, Decision, log)",
         "reference = reference_for(src)"),
        ("hard_review={SUBTYPE,", "hard_review={SUBTYPE, DISCDB_SUBTYPE,"),
        ("""            from pcga_bluray_autopublish import schedule
            try:
                schedule(root, src, d, log)
""", """            try:
                if d.subtype == DISCDB_SUBTYPE:
                    from pcga_discdb_publish import schedule
                    schedule(root, src, fp, d, log)
                else:
                    from pcga_bluray_autopublish import schedule
                    schedule(root, src, d, log)
"""),
    ], DISCDB_MARKER)


def patch_review(source):
    source = apply_changes(source, [
        ("    if videos and (item.media_kind == \"tv\" or item.series):",
         f"    combined = classification_manifest(item.path).get('subtype') == {SUBTYPE!r}\n"
         '    if videos and (item.media_kind == "tv" or item.series) and not combined:'),
        ("""    if kind == 'tv':
        data['series']=title
""", f"""    if kind == 'tv':
        data['series']=title
    if kind == 'tv' and data.get('subtype') == {SUBTYPE!r}:
        assignment_note = ' The disc playlist needs episode boundaries before assignment.'
    elif kind == 'tv':
"""),
        ("""    series=safe_component(fields.get('series',fields.get('title','')),'series')
""", f"""    if classification_manifest(source).get('subtype') == {SUBTYPE!r}:
        raise ValueError('This Blu-ray playlist contains multiple episodes. Split and verify the episode files before TV routing.')
    series=safe_component(fields.get('series',fields.get('title','')),'series')
"""),
    ])
    return apply_changes(source, [
        (f"classification_manifest(item.path).get('subtype') == {SUBTYPE!r}",
         f"classification_manifest(item.path).get('subtype') in {{{SUBTYPE!r}, 'discdb-tv-playlist'}}"),
        (f"data.get('subtype') == {SUBTYPE!r}",
         f"data.get('subtype') in {{{SUBTYPE!r}, 'discdb-tv-playlist'}}"),
        (f"classification_manifest(source).get('subtype') == {SUBTYPE!r}",
         f"classification_manifest(source).get('subtype') in {{{SUBTYPE!r}, 'discdb-tv-playlist'}}"),
    ], DISCDB_MARKER)


def patch_structure(source):
    return apply_changes(source, [
        ("""    atomic_json(STATE/job_id/'start.json',record,exclusive=True)
""", """    if kind == 'bluray-video':
        names = sorted({str(title.get('bluray_playlist') or '').casefold() for title in titles
                        if (title.get('duration_seconds') or 0) >= 420
                        and re.fullmatch(r'[0-9]{5}\\.mpls', str(title.get('bluray_playlist') or '').casefold())})
        try:
            scan = subprocess.run(['/usr/bin/python3', '-B', '/usr/local/sbin/pcga_discdb.py', device, *names[:96]],
                                  capture_output=True, check=True, timeout=22)
            record['discdb_native'] = json.loads(scan.stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    atomic_json(STATE/job_id/'start.json',record,exclusive=True)
"""),
        ("""    manifest['provenance_method']='exclusive-optical-job-new-artifact'
""", """    if job.get('discdb_native'):
        manifest['pcga_disc_structure']['discdb_native'] = job['discdb_native']
    manifest['provenance_method']='exclusive-optical-job-new-artifact'
"""),
    ], DISCDB_MARKER)


def atomic_write(path, data, metadata=None, mode=0o644):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            if metadata:
                os.fchown(stream.fileno(), metadata.st_uid, metadata.st_gid)
                mode = stat.S_IMODE(metadata.st_mode)
            os.fchmod(stream.fileno(), mode)
            os.fsync(stream.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def read_target(path):
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(f"Expected a regular file at {path}")
    return (path.read_bytes(), path.stat()) if path.exists() else (None, None)


def planned_changes():
    load_catalog()
    updates = {}
    for name in ("pcga_bluray_reference.py", "bluray_reference.json", "pcga_bluray_autopublish.py",
                 "pcga_discdb.py", "pcga_discdb_publish.py"):
        target = BIN / name
        current, metadata = read_target(target)
        replacement = (HERE / name).read_bytes()
        if name.endswith(".py"):
            compile(replacement, name, "exec")
        if current not in (None, replacement):
            raise ValueError(f"{target} already contains a different version")
        updates[target] = current, replacement, metadata
    for target, patch in ((CLASSIFIER, patch_classifier), (REVIEW, patch_review), (STRUCTURE, patch_structure),
                          (SERVER, portal), (CONTROL, control)):
        current, metadata = read_target(target)
        if current is None:
            raise ValueError(f"Missing {target}")
        replacement = patch(current.decode("utf-8")).encode("utf-8")
        updates[target] = current, replacement, metadata
    return {path: update for path, update in updates.items() if update[0] != update[1]}


def compose(*args):
    files = [str(STACK / name) for name in COMPOSE_FILES if (STACK / name).is_file()]
    command = ["docker", "compose", *[flag for file in files for flag in ("-f", file)], *args]
    subprocess.run(command, cwd=STACK, check=True, timeout=120)


def restart(changed):
    for target, service in ((REVIEW, "pcga-manual-review.service"), (CONTROL, "pcga-control.service")):
        if target in changed:
            subprocess.run(["systemctl", "restart", service], check=True, timeout=45)
    if SERVER in changed:
        compose("up", "-d", "--no-deps", "--no-build", "--pull", "never", "--force-recreate", "pcga-status")


def verify(client, versions, attempts=1):
    for attempt in range(attempts):
        try:
            with client.open(ORIGIN + "/api/status", timeout=8) as response:
                observed = json.load(response).get("version")
            if observed not in versions:
                raise RuntimeError(f"Unexpected PCGA appliance version: {observed}")
            with client.open(ORIGIN + "/api/control/logs/catalog", timeout=8) as response:
                if json.load(response).get("version") != observed:
                    raise RuntimeError("The portal and control service versions disagree")
            with client.open(ORIGIN + "/", timeout=8) as response:
                if f"PORTAL_BUILD_VERSION='{observed}'" not in response.read().decode("utf-8"):
                    raise RuntimeError("The portal page has the wrong build version")
            with client.open(ORIGIN + "/api/review/items", timeout=8) as response:
                if not json.load(response).get("ok"):
                    raise RuntimeError("Manual Review is unavailable")
            return observed
        except (OSError, ValueError, RuntimeError):
            if attempt + 1 == attempts:
                raise
            time.sleep(2)


def verify_package():
    manifest = json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))
    if manifest["version"] != VERSION or manifest["requires"] != FROM_VERSION:
        raise ValueError("Unexpected Blu-ray upgrade package version")
    for name, digest in manifest["files"].items():
        if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Upgrade package checksum mismatch for {name}")


def main():
    import fcntl

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="validate the installed appliance source")
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit("Run using sudo on the PCGA appliance")
    verify_package()
    from pcga_discdb import udf_library
    udf_library()
    for tool in ("ffprobe", "mkvmerge", "systemd-run"):
        if shutil.which(tool) is None:
            raise SystemExit(f"Missing required appliance tool: {tool}")
    ca = ssl.create_default_context(cafile="/etc/pc-game-archive/tls/pcga-ca.crt")
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ca))
    with open("/run/pcga-ui-upgrade.lock", "a", encoding="utf-8") as upgrade_lock, \
            open("/run/pcga-classifier.lock", "a", encoding="utf-8") as classifier_lock:
        fcntl.flock(upgrade_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(classifier_lock, fcntl.LOCK_EX)
        before = verify(client, (FROM_VERSION, VERSION))
        updates = planned_changes()
        compose("config", "--quiet")
        if args.check or not updates:
            print(f"PCGA {VERSION} preflight passed." if args.check else f"PCGA {VERSION} is already active.")
            return
        BACKUPS.mkdir(mode=0o700, parents=True, exist_ok=True)
        replaced = []
        try:
            for target, (current, replacement, metadata) in updates.items():
                if read_target(target)[0] != current:
                    raise RuntimeError(f"{target} changed during preflight")
                if current is not None:
                    digest = hashlib.sha256(current).hexdigest()
                    atomic_write(BACKUPS / f"{target.name}.{digest}", current, mode=0o600)
                atomic_write(target, replacement, metadata)
                replaced.append(target)
            restart(replaced)
            verify(client, (VERSION,), attempts=20)
        except BaseException:
            for target in reversed(replaced):
                current, _, metadata = updates[target]
                if current is None:
                    target.unlink()
                else:
                    atomic_write(target, current, metadata)
            if replaced:
                restart(replaced)
                verify(client, (before,), attempts=20)
            raise
    print(f"PCGA {VERSION} verified. The classifier will check staged Blu-ray discs.")


if __name__ == "__main__":
    main()
