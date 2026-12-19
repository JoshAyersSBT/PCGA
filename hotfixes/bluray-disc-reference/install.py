#!/usr/bin/env python3
"""Install Blu-ray reference matching on PCGA's optical series classifier."""

import argparse
import hashlib
import os
from pathlib import Path
import stat
import subprocess
import tempfile

from pcga_bluray_reference import load_catalog, SUBTYPE


HERE = Path(__file__).resolve().parent
BIN = Path("/usr/local/sbin")
CLASSIFIER = BIN / "pcga-classify"
REVIEW = BIN / "pcga-manual-review"
STRUCTURE = BIN / "pcga-disc-structure"
BACKUPS = Path("/var/backups/pc-game-archive/bluray-disc-reference")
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
    source = apply_changes(source, [
        (f"classification_manifest(item.path).get('subtype') == {SUBTYPE!r}",
         f"classification_manifest(item.path).get('subtype') in {{{SUBTYPE!r}, 'discdb-tv-playlist'}}"),
        (f"data.get('subtype') == {SUBTYPE!r}",
         f"data.get('subtype') in {{{SUBTYPE!r}, 'discdb-tv-playlist'}}"),
        (f"classification_manifest(source).get('subtype') == {SUBTYPE!r}",
         f"classification_manifest(source).get('subtype') in {{{SUBTYPE!r}, 'discdb-tv-playlist'}}"),
    ], DISCDB_MARKER)

    playlist = f"{{{SUBTYPE!r}, 'discdb-tv-playlist'}}"
    helpers = (HERE / "review_helpers.py").read_text(encoding="utf-8")
    return apply_changes(source, [
        ("def classification_manifest(", helpers + "\n\ndef classification_manifest("),
        (f"    combined = classification_manifest(item.path).get('subtype') in {playlist}",
         '''    mapped = disc_episode_files(item.path, classification_manifest(item.path))
    combined = mapped is not None
    if mapped:
        episode_plan = {"mode": "discdb", "rows": [
            {"file": path.relative_to(item.path).as_posix(),
             "target": f"S{ep['season']:02d}E{ep['episode']:02d}"}
            for path, ep in mapped.items()]}'''),
        ("def tv_assignment_preview(item: ReviewItem) -> str:",
         '''def tv_assignment_preview(item: ReviewItem) -> str:
    mapped = disc_episode_files(item.path, classification_manifest(item.path))
    if mapped is not None:
        if not mapped:
            return '<p>Verify episode boundaries and source files before routing.</p>'
        rows = "".join(f"<tr><td>{html.escape(str(path.relative_to(item.path)))}</td>"
                       f"<td>S{ep['season']:02d}E{ep['episode']:02d}</td></tr>"
                       for path, ep in mapped.items())
        return f'<section class="episode-plan">DiscDB episode assignment<table>{rows}</table></section>' '''),
        (f"    if kind == 'tv' and data.get('subtype') in {playlist}:",
         '''    mapped = disc_episode_files(source, data)
    if kind == 'tv':
        data['review_tv_selection'] = title
    if kind == 'tv' and mapped:
        assignment_note = f' DiscDB mapped {len(mapped)} separate episode files.'
    elif kind == 'tv' and mapped is not None:'''),
        (f"    if classification_manifest(source).get('subtype') in {playlist}:",
         '''    mapped = disc_episode_files(source, classification_manifest(source))
    if mapped is not None and (not mapped or not set(mapped).issubset(files)):'''),
        ("    parsed_flags=[parse_episode_identity(video.name) is not None for video in videos]",
         '''    if mapped:
        videos = list(mapped)
    parsed_flags=[bool(mapped) or parse_episode_identity(video.name) is not None for video in videos]'''),
        ("        parsed=parse_episode_identity(video.name)\n        if source.is_file():",
         "        parsed=mapped[video] if mapped else parse_episode_identity(video.name)\n        if source.is_file():"),
        ("        if len(logical_ids)>1 or (layout=='multi-title' and len(contents)>1):",
         '''        if (len(logical_ids)>1 or (layout=='multi-title' and len(contents)>1)) and not (
                kind == 'tv' and one_tv_disc(source, contents, files, fields)):'''),
        ("    collisions=[final for _,final,_,_,_ in plan if final.exists()]",
         '''    if len({(season, episode) for _, _, season, episode, _ in plan}) != len(plan):
        raise ValueError('Multiple videos target the same TV episode.')
    collisions=[final for _,final,_,_,_ in plan if final.exists()]'''),
    ], "# PCGA separate Blu-ray episode review")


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
    for target, patch in ((CLASSIFIER, patch_classifier), (REVIEW, patch_review), (STRUCTURE, patch_structure)):
        current, metadata = read_target(target)
        if current is None:
            raise ValueError(f"Missing {target}")
        replacement = patch(current.decode("utf-8")).encode("utf-8")
        updates[target] = current, replacement, metadata
    return {path: update for path, update in updates.items() if update[0] != update[1]}


def restart_review():
    subprocess.run(["systemctl", "restart", "pcga-manual-review.service"], check=True, timeout=45)
    subprocess.run(["systemctl", "is-active", "--quiet", "pcga-manual-review.service"], check=True, timeout=10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-only", action="store_true", help="update only the 0.22.17 review service")
    parser.add_argument("--check", action="store_true", help="validate the installed appliance source")
    args = parser.parse_args()
    if os.name != "posix":
        raise SystemExit("Run this installer on the Linux PCGA appliance")
    import fcntl
    if os.geteuid() != 0:
        raise SystemExit("Run using sudo on the PCGA appliance")
    with open("/run/pcga-classifier.lock", "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.review_only:
            current, metadata = read_target(REVIEW)
            if not current or DISCDB_MARKER.encode() not in current:
                raise ValueError("Install the 0.22.17 Blu-ray integration first")
            replacement = patch_review(current.decode("utf-8")).encode("utf-8")
            updates = {} if current == replacement else {REVIEW: (current, replacement, metadata)}
        else:
            updates = planned_changes()
            from pcga_bluray_autopublish import series_destination
            from pcga_discdb import udf_library
            udf_library()
            root = Path("/etc/pc-game-archive/archive-root").read_text().strip()
            series_destination(Path(root).resolve())
        if args.check or not updates:
            print("Blu-ray reference integration passed preflight." if args.check else "Blu-ray references already installed.")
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
            if REVIEW in replaced:
                restart_review()
        except BaseException:
            for target in reversed(replaced):
                current, _, metadata = updates[target]
                if current is None:
                    target.unlink()
                else:
                    atomic_write(target, current, metadata)
            if REVIEW in replaced:
                restart_review()
            raise
    if args.review_only:
        print("Manual Review updated. Reload the pending item in PCGA.")
        return
    print("Blu-ray references installed. Staged discs will be checked by the classifier.")


if __name__ == "__main__":
    main()
