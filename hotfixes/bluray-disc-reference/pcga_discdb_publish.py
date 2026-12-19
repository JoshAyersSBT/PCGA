"""Losslessly publish episodes from a verified DiscDB pressing."""
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

from pcga_bluray_autopublish import keyframe, probe, timestamp, tracks
from pcga_discdb import find_plan


MARKER = ".pcga-discdb-review"
SUBTYPE = "discdb-tv-playlist"


def decision_for(item, media, video_exts, decision):
    plan = find_plan(item, media, video_exts)
    if not plan:
        return None
    title = plan["title"]
    episodes = [{"path": source["path"], **episode}
                for source in plan["sources"] for episode in source["episodes"]]
    return decision("tv", SUBTYPE, .99, "review",
                    [f"TheDiscDB exact Blu-ray pressing {plan['content_hash']}",
                     f"Matched {len(episodes)} episodes to the disc's extracted playlists"],
                    title, plan["year"], plan["provider"], plan["provider_id"],
                    series=title, season=plan["season"], episodes=episodes)


def schedule(root, item, fingerprint, decision, log):
    marker = item / MARKER
    if marker.is_file():
        decision.evidence.insert(1, marker.read_text(encoding="utf-8")[:320])
        return
    if not re.fullmatch(r"[a-f0-9]{64}", fingerprint or ""):
        return
    unit = f"pcga-discdb-{fingerprint[:24]}"
    if subprocess.run(["systemctl", "is-active", "--quiet", unit + ".service"], timeout=8).returncode == 0:
        decision.evidence.insert(1, "Verified-disc episode processing is in progress.")
        return
    status = subprocess.run(["systemd-run", "--quiet", "--collect", f"--unit={unit}",
                             "--property=Nice=12", "--property=IOSchedulingPriority=7", "/usr/bin/python3",
                             "-B", str(Path(__file__).resolve()), str(root), str(item)],
                            capture_output=True, timeout=8)
    if status.returncode:
        log("Could not queue DiscDB publishing; the next classifier pass will retry")
    else:
        decision.evidence.insert(1, "Queued verification and lossless episode handling.")


def write_nfo(path, kind, fields):
    root = ET.Element(kind)
    for key, value in fields.items():
        ET.SubElement(root, key).text = str(value)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def output_parts(source, spec, build):
    info = probe(source)
    runtime = float(info["format"]["duration"])
    episodes = spec["episodes"]
    if abs(runtime - spec["runtime"]) > 3:
        raise ValueError("The extracted runtime changed after the pressing was matched")
    if len(episodes) == 1:
        return [source], None
    chapters = [float(chapter["start_time"]) for chapter in info.get("chapters", [])]
    offsets = []
    elapsed = 0
    for entry in episodes:
        elapsed += entry["seconds"]
        offsets.append(elapsed)
    has_tail = runtime - offsets[-1] >= 5
    if not has_tail and abs(runtime - offsets[-1]) > 3:
        raise ValueError("The playlist duration does not match its episode segments")
    joins = offsets if has_tail else offsets[:-1]
    if not all(any(abs(chapter - join) <= .12 for chapter in chapters) for join in joins):
        raise ValueError("The Blu-ray clip joins do not agree with the MKV chapter markers")
    cuts = [keyframe(source, join) for join in joins]
    split = "timestamps:" + ",".join(timestamp(cut) for cut in cuts)
    build.mkdir()
    subprocess.run(["mkvmerge", "--quiet", "--output", str(build / "part-%02d.mkv"),
                    "--split", split, str(source)], check=True, timeout=5400)
    parts = sorted(build.glob("part-*.mkv"))
    if len(parts) != len(episodes) + int(has_tail):
        raise ValueError("The remux did not produce the expected episode count")
    bounds = [0, *cuts, runtime]
    for index, part in enumerate(parts):
        checked = probe(part)
        if abs(float(checked["format"]["duration"]) - (bounds[index + 1] - bounds[index])) > .4:
            raise ValueError("A split output did not end at its expected episode boundary")
        if index < len(episodes) and tracks(checked) != tracks(info):
            raise ValueError("A split episode did not retain every source track")
    return parts[:len(episodes)], parts[-1] if has_tail else None


def snapshot(item, plan):
    result = {}
    for spec in plan["sources"]:
        relative = spec["path"]
        path = item / relative
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(item):
            raise ValueError("An extracted playlist is no longer at its verified path")
        state = path.stat()
        result[relative] = [state.st_dev, state.st_ino, state.st_size, state.st_mtime_ns]
    return result


def build_outputs(item, archive, plan, make_name, sources):
    remux_bytes = sum(sources[spec["path"]][2] for spec in plan["sources"] if len(spec["episodes"]) > 1)
    if remux_bytes and shutil.disk_usage(archive).free < remux_bytes + 8 * 1024**3:
        raise OSError("Waiting for free space to keep both the original and split files")
    ready = archive / ".verified"
    receipt = {"plan": plan, "sources": sources}
    if ready.exists():
        if json.loads((ready / "receipt.json").read_text()) != receipt:
            raise ValueError("The verified staging directory belongs to different source files")
        return ready
    with tempfile.TemporaryDirectory(prefix=".build-", dir=archive) as temporary:
        work = Path(temporary)
        outputs = work / "verified"
        outputs.mkdir()
        for index, spec in enumerate(plan["sources"], 1):
            parts, tail = output_parts(item / spec["path"], spec, work / str(index))
            if tail:
                tail.rename(outputs / f"Playlist {index:02d} trailing material.mkv.backup")
            for part, episode in zip(parts, spec["episodes"]):
                name = make_name(plan["title"], episode["season"], episode["episode"],
                                 episode_title=episode["title"] or None)
                target = outputs / (name + ".mkv")
                os.link(part, target)
                if len(spec["episodes"]) > 1:
                    os.chmod(target, 0o644)
                if episode["title"]:
                    write_nfo(target.with_suffix(".nfo"), "episodedetails",
                              {"title": episode["title"], "season": episode["season"], "episode": episode["episode"]})
        (outputs / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
        outputs.rename(ready)
    return ready


def finish(root, item, plan, source_state, archive, ready, classifier):
    import fcntl

    decision = classifier["Decision"]("tv", SUBTYPE, .99, "auto", [], plan["title"], plan["year"],
                                      plan["provider"], plan["provider_id"], series=plan["title"], season=plan["season"])
    tv = root / "media/library/tv"
    series = tv / classifier["tv_series_folder_name"](decision)
    untagged = tv / classifier["tv_series_folder_name"](decision, include_provider=False)
    original = archive / "Original rip"
    with open("/run/pcga-classifier.lock", "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if original.exists() or snapshot(item, plan) != source_state:
            raise ValueError("Source files changed before disc publication")
        if untagged.exists() and not series.exists():
            raise ValueError("An unverified folder for this series already exists")
        season = series / f"Season {plan['season']:02d}"
        if (series.is_symlink() or season.is_symlink() or season.resolve().parent != series
                or archive.stat().st_dev != (series if series.exists() else tv).stat().st_dev):
            raise ValueError("The episode archive and TV library must share a verified filesystem")
        prepared = [source for source in ready.iterdir() if source.suffix in {".mkv", ".nfo"}]
        actual = list(season.glob("*.mkv"))
        for source in prepared:
            destination = season / source.name
            number = re.search(r"S\d+E\d+", source.name, re.IGNORECASE)
            if source.suffix == ".mkv" and number and any(
                    row.name != source.name and number[0].casefold() in row.name.casefold() for row in actual):
                raise ValueError(f"{number[0]} already exists under a different filename")
            if destination.is_symlink() or (destination.exists() and not destination.samefile(source)):
                raise ValueError(f"The library already contains {destination.name}")
        season.mkdir(parents=True, exist_ok=True)
        nfo = series / "tvshow.nfo"
        if not nfo.exists():
            write_nfo(nfo, "tvshow", {"title": plan["title"], "year": plan["year"],
                                     f"{plan['provider']}id": plan["provider_id"]})
        classifier["write_series_identity"](series, decision)
        for source in prepared:
            if not (season / source.name).exists():
                os.link(source, season / source.name)
        for source in ready.iterdir():
            if source not in prepared and not (archive / source.name).exists():
                os.link(source, archive / source.name)
        item.rename(original)
    shutil.rmtree(ready)


def main():
    import fcntl

    root, raw_item = map(Path, sys.argv[1:])
    root = root.resolve()
    item = raw_item.resolve()
    if raw_item.is_symlink() or item.parent not in {root / "media/metadata-pending", root / "media/quarantine/unidentified"}:
        raise ValueError("Only a staged optical rip can be automatically published")
    with open("/run/pcga-discdb-publish.lock", "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not item.is_dir():
            return
        classifier = runpy.run_path("/usr/local/sbin/pcga-classify")
        media = classifier["media_manifest"](item)
        plan = find_plan(item, media, classifier["VIDEO_EXTS"])
        if not plan or classifier["auto_threshold"]() > .99:
            return
        archive = root / "media/episode-archive/discdb" / plan["content_hash"]
        try:
            if not archive.resolve().is_relative_to(root / "media") or (archive / "Original rip").exists():
                raise ValueError("The pressing is already archived or its archive path is unavailable")
            archive.mkdir(parents=True, exist_ok=True)
            if archive.stat().st_dev != item.stat().st_dev:
                raise ValueError("The staged disc and archive must share a filesystem")
            sources = snapshot(item, plan)
            ready = build_outputs(item, archive, plan, classifier["canonical_episode_stem"], sources)
            finish(root, item, plan, sources, archive, ready, classifier)
        except ValueError as exc:
            (item / MARKER).write_text(f"Automatic disc publishing deferred: {exc}\n")
            raise
        refresh = Path("/usr/local/sbin/pcga-jellyfin-refresh")
        if refresh.is_file():
            subprocess.run([str(refresh)], check=True, timeout=45)
        print(f"Published verified episodes for {plan['title']} ({plan['year']}).", flush=True)


if __name__ == "__main__":
    main()
