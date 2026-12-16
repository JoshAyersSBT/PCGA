"""Publish the documented Evangelion Disc 2 episode playlist after a successful rip."""
from collections import Counter
import datetime
import json
import os
from pathlib import Path, PurePosixPath
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import xml.etree.ElementTree as ET


TITLE = "Neon Genesis Evangelion"
EPISODES = (
    "Asuka Strikes!", "Both of You, Dance Like You Want to Win!", "Magma Diver",
    "The Day Tokyo-3 Stood Still", "She Said, Don't Make Others Suffer for Your Personal Hatred",
    "Lilliputian Hitcher", "Weaving a Story",
)
REVIEW = ".pcga-bluray-split-review.json"
RECEIPT = "disc-02-episodes.json"
SERIES_PARENT = Path("media/episode-archive/Neon Genesis Evangelion (1995)")
UNIT = "pcga-evangelion-disc-02"


def chapter_cuts(starts, runtime):
    """Find the unique episode joins, corroborated by the credits/preview chapter pattern."""
    if abs(runtime - 10150) > 3 or len(starts) < 36 or starts[0] != 0:
        raise ValueError("Disc 2 does not match the catalog runtime and chapter structure")
    index = 0
    cuts = []
    for _ in EPISODES:
        matches = [i for i, start in enumerate(starts) if i >= index + 4
                   and 1398 <= start - starts[index] <= 1408
                   and 11 <= start - starts[i - 1] <= 24
                   and 59 <= starts[i - 1] - starts[i - 2] <= 74]
        if len(matches) != 1:
            raise ValueError("Disc 2 does not have a unique chapter join after every episode")
        index = matches[0]
        cuts.append(starts[index])
    if not 300 <= runtime - cuts[-1] <= 360:
        raise ValueError("Disc 2 trailing material does not align with the seven-episode playlist")
    return cuts


def ffprobe(path, entries, *options):
    result = subprocess.run(["ffprobe", "-v", "error", *options, "-show_entries", entries,
                             "-of", "json", str(path)], check=True, capture_output=True, timeout=35)
    return json.loads(result.stdout)


def probe(path):
    return ffprobe(path, "format=duration:chapter=start_time:"
                   "stream=codec_type,codec_name:stream_tags=language")


def keyframe(path, cut):
    report = ffprobe(path, "packet=pts_time,flags", "-select_streams", "v:0",
                     "-read_intervals", f"{cut - 3:.3f}%{cut + 3:.3f}", "-show_packets")
    keys = [float(row["pts_time"]) for row in report["packets"]
            if "K" in row.get("flags", "") and "pts_time" in row]
    near = [key for key in keys if abs(key - cut) < .125]
    if not near:
        raise ValueError(f"No keyframe at the chapter join near {cut:.3f}s")
    return min(near, key=lambda key: abs(key - cut))


def timestamp(seconds):
    millis = round(seconds * 1000) - 1
    hours, rest = divmod(millis, 3600000)
    minutes, rest = divmod(rest, 60000)
    secs, millis = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"


def tracks(report):
    return Counter((row["codec_type"], row.get("codec_name"), row.get("tags", {}).get("language", "und"))
                   for row in report["streams"])


def reference_row(decision):
    rows = decision.episodes or []
    if (decision.series == TITLE and decision.provider_id == "70350" and len(rows) == 1
            and (rows[0].get("season"), rows[0].get("episode"), rows[0].get("episode_end")) == (1, 8, 14)):
        return rows[0]
    return None


def schedule(root, item, decision, log):
    if (not reference_row(decision) or not item.is_dir()
            or not (root / SERIES_PARENT / "Disc 01/split-receipt.json").is_file()):
        return
    blocker = item / REVIEW
    if blocker.is_file():
        decision.evidence.insert(1, blocker.read_text(encoding="utf-8")[:400])
        return
    if subprocess.run(["systemctl", "is-active", "--quiet", UNIT + ".service"],
                      timeout=8, check=False).returncode == 0:
        decision.evidence.insert(1, "Automatic episode splitting is in progress.")
        return
    result = subprocess.run(["systemd-run", "--quiet", "--collect", f"--unit={UNIT}",
                             "--property=Nice=12", "--property=IOSchedulingPriority=7",
                             "/usr/bin/python3", "-B", str(Path(__file__).resolve()), str(root), str(item)],
                            capture_output=True, text=True, timeout=8)
    if result.returncode == 0:
        decision.evidence.insert(1, "Queued automatic splitting at verified episode boundaries.")
    else:
        log("Could not schedule the Evangelion Disc 2 split; the next classifier pass will retry")


def jellyfin(path, method="GET"):
    lines = Path("/opt/pc-game-archive/.env").read_text().splitlines()
    port = next((int(line.split("=", 1)[1].strip().strip('"').strip("'"))
                 for line in lines if line.startswith("JELLYFIN_PORT=")), 8096)
    token = Path("/etc/pc-game-archive/jellyfin-api-key").read_text().strip()
    if not token:
        raise OSError("Jellyfin API credential is unavailable")
    authorization = ('MediaBrowser Client="PCGA TV Portal", Device="media-stripe1", '
                     'DeviceId="pcga-tv-portal", Version="0.19.0", Token="' + token + '"')
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                     headers={"Authorization": authorization})
    with urllib.request.urlopen(request, timeout=25) as response:
        data = response.read()
    return json.loads(data) if data else None


def series_destination(root):
    receipt = json.loads((root / SERIES_PARENT / "Disc 01/split-receipt.json").read_text())
    series_id = str(receipt.get("series_id") or "")
    if not re.fullmatch(r"[a-f0-9]{32}", series_id):
        raise ValueError("The Disc 1 series identity is invalid")
    item = jellyfin(f"/Items/{series_id}")
    ids = {key.casefold(): str(value) for key, value in (item.get("ProviderIds") or {}).items()}
    path = PurePosixPath(item.get("Path") or "")
    if (item.get("Type") != "Series" or item.get("Name") != TITLE or ids.get("tvdb") != "70350"
            or path.parent != PurePosixPath("/media/tv") or path.name in (".", "..")):
        raise ValueError("Could not verify the existing Jellyfin series destination")
    season = root / "media/library/tv" / path.name / "Season 01"
    if season.is_symlink() or not season.is_dir() or not season.resolve().is_relative_to(root / "media/library/tv"):
        raise ValueError("The existing Season 01 directory could not be verified")
    return series_id, season


def write_metadata(path, number, title):
    episode = ET.Element("episodedetails")
    aired = datetime.date(1995, 10, 4) + datetime.timedelta(weeks=number - 1)
    for field, value in (("title", title), ("showtitle", TITLE), ("season", "1"),
                         ("episode", str(number)), ("aired", aired.isoformat())):
        ET.SubElement(episode, field).text = value
    ET.ElementTree(episode).write(path, encoding="utf-8", xml_declaration=True)


def remux(source, build, expected):
    source_report = probe(source)
    runtime = float(source_report["format"]["duration"])
    starts = [float(chapter["start_time"]) for chapter in source_report.get("chapters", [])]
    cuts = chapter_cuts(starts, runtime)
    keys = [keyframe(source, cut) for cut in cuts]
    split = "timestamps:" + ",".join(timestamp(point) for point in keys)
    subprocess.run(["mkvmerge", "--quiet", "--output", str(build / "part-%02d.mkv"),
                    "--split", split, str(source)], check=True, timeout=3600)
    parts = sorted(build.glob("part-*.mkv"))
    if len(parts) != len(EPISODES) + 1:
        raise ValueError("The remux did not produce seven episodes and one trailing segment")
    boundaries = [0.0, *keys, runtime]
    for index, part in enumerate(parts):
        report = probe(part)
        if abs(float(report["format"]["duration"]) - (boundaries[index + 1] - boundaries[index])) > .4:
            raise ValueError(f"Split part {index + 1} has an unexpected runtime")
        if index == len(EPISODES):
            part.rename(build / "Disc 02 trailing segment.mkv")
            break
        if tracks(report) != tracks(source_report) or len(report.get("chapters", [])) < 4:
            raise ValueError(f"Split episode {index + 8} is missing tracks or chapters")
        target = build / expected[index]
        part.rename(target)
        write_metadata(target.with_suffix(".nfo"), index + 8, EPISODES[index])
    return keys


def source_identity(source):
    info = source.stat()
    return {"source_size": info.st_size, "source_mtime_ns": info.st_mtime_ns, "source_inode": info.st_ino}


def finish_publish(item, source, identity, ready, archive, season, targets, original):
    import fcntl

    with open("/run/pcga-classifier.lock", "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if source_identity(source) != {key: val for key, val in identity.items() if key != "fingerprint"}:
            raise ValueError("The source changed between staging and publication")
        for name in targets:
            destination = season / name
            if destination.is_symlink() or (destination.exists() and not destination.samefile(ready / name)):
                raise ValueError(f"Publication would overwrite {destination.name}")
        for name in targets:
            destination = season / name
            if not destination.exists():
                os.link(ready / name, destination)
        for name in ("Disc 02 trailing segment.mkv", RECEIPT):
            if not (archive / name).exists():
                os.link(ready / name, archive / name)
        item.rename(original)


def publish(root, item, row, fingerprint):
    archive = root / SERIES_PARENT / "Disc 02"
    original = archive / "Original rip"
    ready = archive / ".verified"
    archive.mkdir(parents=True, exist_ok=True)
    series_id, season = series_destination(root)
    source = item / row["path"]
    if not source.resolve().is_relative_to(item) or source.is_symlink() or not source.is_file():
        raise ValueError("The verified playlist is unavailable")
    identity = {"fingerprint": fingerprint, **source_identity(source)}
    expected = [f"{TITLE} - S01E{number:02d} - {title}.mkv"
                for number, title in enumerate(EPISODES, 8)]
    targets = [name for mkv in expected for name in (mkv, str(Path(mkv).with_suffix(".nfo")))]
    if original.exists():
        raise ValueError("An original Disc 2 rip is already archived")
    if not archive.resolve().is_relative_to(root / "media") or len({
            archive.stat().st_dev, season.stat().st_dev, item.stat().st_dev}) != 1:
        raise ValueError("The queued disc, archive and season must share a filesystem")
    if not ready.exists():
        if any((season / path).exists() for path in targets):
            raise ValueError("Episode 8–14 output already exists")
        if shutil.disk_usage(archive).free < identity["source_size"] + 8 * 1024**3:
            raise OSError("Waiting for enough space to publish Disc 2 without removing its master")
        with tempfile.TemporaryDirectory(dir=archive, prefix=".building-") as temp:
            build = Path(temp) / "parts"
            build.mkdir()
            keys = remux(source, build, expected)
            (build / RECEIPT).write_text(json.dumps({**identity, "series_id": series_id, "episodes": list(range(8, 15)),
                                                     "keyframes": keys}, indent=2) + "\n")
            for name in targets:
                os.chmod(build / name, 0o644)
            build.rename(ready)
    receipt = json.loads((ready / RECEIPT).read_text())
    if any(receipt.get(key) != value for key, value in identity.items()):
        raise ValueError("The source changed between staging and publication")
    finish_publish(item, source, identity, ready, archive, season, targets, original)
    shutil.rmtree(ready)
    jellyfin(f"/Items/{series_id}/Refresh?Recursive=true&ImageRefreshMode=Default&MetadataRefreshMode=Default", "POST")
    print("Evangelion Disc 2: published seven verified episodes as S01E08–S01E14.", flush=True)


def main():
    import fcntl

    root, item = map(Path, sys.argv[1:])
    root = root.resolve()
    if item.is_symlink() or not item.is_dir() or item.resolve().parent not in {
            root / "media/metadata-pending", root / "media/quarantine/unidentified"}:
        raise ValueError("Disc 2 must be a directory in a staged video queue")
    item = item.resolve()
    with open("/run/pcga-evangelion-disc-02.lock", "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        from pcga_bluray_reference import classify_reference
        classifier = runpy.run_path("/usr/local/sbin/pcga-classify")
        media = classifier["media_manifest"](item)
        decision = classify_reference(item, media, classifier["VIDEO_EXTS"], classifier["Decision"], print)
        if not decision or not reference_row(decision) or decision.confidence < classifier["auto_threshold"]():
            return
        try:
            publish(root, item, reference_row(decision), media["fingerprint"])
        except ValueError as exc:
            if item.is_dir():
                (item / REVIEW).write_text(f"Automatic split deferred: {exc}\n", encoding="utf-8")
            raise


if __name__ == "__main__":
    main()
