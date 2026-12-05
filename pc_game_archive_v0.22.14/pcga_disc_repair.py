"""Reclassify a published disc set using verified release and playlist evidence."""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener
import xml.etree.ElementTree as ET

from pcga_optical_series import files_at, runtime


@dataclass(frozen=True)
class Release:
    name: str
    year: str
    imdb: str
    tvdb: str
    episode_counts: tuple[int, ...]
    episode_seconds: float
    episode_names: tuple[str, ...]


# The two-disc 2018 Funimation release of the 2017 series.
KINO = Release(
    "Kino's Journey -the Beautiful World- the Animated Series", "2017", "tt6638842", "333152",
    (9, 3), 1422,
    ("A Country Where People Can Kill Others", "Colosseum", "Bothersome Country", "Ship Country",
     "Country of Liars", "In the Clouds", "Historic Country", "Country of Radio Waves",
     "Various Countries", "Kind Country", "Country of Adults", "Fields of Sheep"),
)
VIDEO = {".mkv", ".mp4", ".m4v"}
SUBTITLES = {".srt", ".ass", ".ssa", ".vtt", ".sub", ".idx", ".sup"}
USER_FIELDS = ("Played", "PlayCount", "PlaybackPositionTicks", "LastPlayedDate", "IsFavorite", "Rating", "Likes")


def normalized(value):
    value = value.casefold().replace("'", "").replace("’", "")
    return " ".join(re.findall(r"[^\W_]+", value))


def release_for(title):
    if normalized(title) not in {"kinos journey", normalized(KINO.name), normalized(f"{KINO.name} ({KINO.year})")}:
        raise ValueError(f"No verified published-disc repair profile for {title}")
    return KINO


def source_discs(tv, release):
    matches = {}
    for path in tv.iterdir():
        name = re.fullmatch(r"(.+?) (?:disc|disk|d) *(\d+)", normalized(path.name))
        if not name or name[1] not in {"kinos journey", normalized(release.name)}:
            continue
        index = int(name[2])
        if index in matches or path.is_symlink() or not path.is_dir():
            raise ValueError(f"Conflicting disc source at {path}")
        matches[index] = path
    if sorted(matches) != list(range(1, len(release.episode_counts) + 1)):
        raise ValueError("The complete numbered set is required")
    return [matches[index] for index in sorted(matches)]


def fingerprint(path, start):
    intervals = ",".join(f"{start + offset:.3f}%{start + offset + 7:.3f}" for offset in (125, 280))
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-read_intervals", intervals,
         "-show_packets", "-show_entries", "packet=data_hash", "-show_data_hash", "sha256",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True, timeout=25,
    )
    return {packet["data_hash"] for packet in json.loads(result.stdout).get("packets", []) if packet.get("data_hash")}


def ordered_playlist(videos, count, seconds, measure=runtime, sample=fingerprint):
    if len(videos) > 32:
        raise ValueError("Too many video tracks to verify this disc")
    durations = {path: measure(path) for path in videos}
    episodes = {path: duration for path, duration in durations.items() if abs(duration - seconds) < 3}
    if len(episodes) != count:
        raise ValueError(f"Expected {count} full-length episode tracks, found {len(episodes)}")
    total = sum(episodes.values())
    playlists = [path for path in durations if path not in episodes and abs(durations[path] - total) < 3]
    if len(playlists) != 1:
        raise ValueError("The complete play-all playlist could not be identified")
    playlist = playlists[0]
    samples = {path: sample(path, 0) for path in episodes}
    matched = []
    position = 0.0
    for _ in range(count):
        evidence = sample(playlist, position)
        choices = [path for path, packets in samples.items() if len(evidence & packets) >= 30]
        if len(choices) != 1 or choices[0] in matched:
            raise ValueError("The play-all playlist did not prove a unique episode order")
        matched.append(choices[0])
        position += episodes[choices[0]]
    return matched, playlist


def check_provenance(disc, number):
    records = list(disc.glob(".pcga-optical-source-*.json"))
    if len(records) != 1:
        raise ValueError(f"Expected the original PCGA optical sidecar in {disc.name}")
    source = json.loads(records[0].read_text(encoding="utf-8"))
    label = str(source.get("volume_label") or "")
    native = source.get("pcga_disc_structure") or {}
    fingerprint = str(source.get("fingerprint") or "")
    if (normalized(label) != f"kinos journey d{number}"
            or native.get("kind") not in (None, "bluray-video")
            or not re.fullmatch(r"[a-f0-9]{64}", fingerprint)):
        raise ValueError(f"Disc {number} has different release evidence")
    return records[0]


def plan_discs(discs, release, episode_stem):
    mapping = {}
    episode_number = 0
    for number, (disc, count) in enumerate(zip(discs, release.episode_counts, strict=True), 1):
        provenance = check_provenance(disc, number)
        files = files_at(disc)
        videos = [file for file in files if file.suffix.casefold() in VIDEO]
        ordered, playlist = ordered_playlist(videos, count, release.episode_seconds)
        mapped_episodes = {}
        for path in ordered:
            episode_number += 1
            name = episode_stem(release.name, 1, episode_number, episode_title=release.episode_names[episode_number - 1])
            target = Path("Season 01") / (name + path.suffix.lower())
            mapping[path] = target
            mapped_episodes[path] = target
        bonus = 0
        for video in videos:
            if video in ordered or video == playlist:
                continue
            bonus += 1
            mapping[video] = Path("extras") / f"Disc {number:02d} - Bonus {bonus:02d}{video.suffix.lower()}"
        for file in files:
            if file.suffix.casefold() not in SUBTITLES:
                continue
            matches = [(source, target) for source, target in mapped_episodes.items()
                       if file.parent == source.parent and file.name.startswith(source.stem + ".")]
            if len(matches) == 1:
                source, target = matches[0]
                mapping[file] = target.with_name(target.stem + file.name[len(source.stem):])
        mapping[provenance] = Path(".pcga-disc-archive") / f"Disc {number:02d}" / ".pcga-optical.json"
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("Two tracks would use the same destination")
    return mapping


def durable_json(path, value):
    pending = path.with_suffix(".pending")
    with pending.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    pending.replace(path)


def prepare(temporary, mapping, release, receipt):
    stage = temporary / "stage"
    stage.mkdir()
    (temporary / "originals").mkdir()
    for old, relative in mapping.items():
        link = stage / relative
        link.parent.mkdir(parents=True, exist_ok=True)
        os.link(old, link)
    show = ET.Element("tvshow")
    ET.SubElement(show, "title").text = release.name
    ET.SubElement(show, "year").text = release.year
    ET.SubElement(show, "uniqueid", {"type": "imdb", "default": "true"}).text = release.imdb
    ET.SubElement(show, "uniqueid", {"type": "tvdb"}).text = release.tvdb
    ET.ElementTree(show).write(stage / "tvshow.nfo", encoding="utf-8", xml_declaration=True)
    durable_json(stage / ".pcga-series.json", {"series": release.name, "year": release.year,
                                               "provider": "imdb", "provider_id": release.imdb})
    durable_json(temporary / "receipt.json", receipt)


def publish(tv, target, archive, receipt):
    stage = archive / "stage"
    originals = archive / "originals"
    if not stage.is_dir() or stage.is_symlink():
        raise ValueError("The staged season is unavailable")
    discs = [tv / name for name in receipt["sources"]]
    for disc in discs:
        saved = originals / disc.name
        if disc.exists() == saved.exists() or disc.is_symlink() or saved.is_symlink():
            raise ValueError(f"Conflicting original and backup locations for {disc.name}")
    moved = []
    try:
        if target.exists() or target.is_symlink():
            raise FileExistsError(target)
        for disc in discs:
            if disc.exists():
                disc.rename(originals / disc.name)
                moved.append(disc)
        stage.rename(target)
    except BaseException:
        for disc in reversed(moved):
            (originals / disc.name).rename(tv / disc.name)
        raise


class Jellyfin:
    def __init__(self):
        existing = runpy.run_path("/usr/local/sbin/pcga-manual-review")
        self.token = existing["jellyfin_token"]()
        if not self.token:
            raise ValueError("The configured Jellyfin API token is required")
        self.url = f'http://127.0.0.1:{existing["jellyfin_port"]()}'
        self.client = build_opener(ProxyHandler({}))
        self.users = self.request("/Users")
        active = [user for user in self.users if not (user.get("Policy") or {}).get("IsDisabled")]
        if not active:
            raise ValueError("No enabled Jellyfin user is available")
        self.user = next((user["Id"] for user in active if (user.get("Policy") or {}).get("IsAdministrator")), active[0]["Id"])

    def request(self, path, *, query=None, body=None, method="GET"):
        url = self.url + path
        if query:
            url += "?" + urlencode(query)
        data = None if body is None else json.dumps(body).encode()
        headers = {
            "Accept": "application/json",
            "Authorization": (
                'MediaBrowser Client="PCGA Disc Repair", Device="PCGA appliance", '
                f'DeviceId="pcga-disc-repair", Version="0.22.14", Token="{self.token}"'
            ),
        }
        if data is not None:
            headers["Content-Type"] = "application/json"
        try:
            with self.client.open(Request(url, data=data, headers=headers, method=method), timeout=15) as response:
                raw = response.read()
        except HTTPError as exc:
            raise RuntimeError(f"Jellyfin returned HTTP {exc.code} for {method} {path}") from exc
        return json.loads(raw) if raw else None

    def shows(self):
        return self.request("/Items", query={"Recursive": "true", "IncludeItemTypes": "Series",
                                             "SearchTerm": "Kino", "Fields": "Path,ProviderIds", "UserId": self.user})["Items"]

    def episodes(self, series, user=None):
        query = {"Fields": "Path", "EnableUserData": "true", "UserId": user or self.user}
        return self.request(f"/Shows/{series['Id']}/Episodes", query=query)["Items"]

    def userdata(self, user, item, value=None):
        return self.request(f"/UserItems/{item}/UserData", query={"userId": user}, body=value,
                            method="POST" if value is not None else "GET")


def saved_fields(data):
    data = data or {}
    return {key: data[key] for key in USER_FIELDS
            if data.get(key) not in (None, False, 0, "") or (key == "Likes" and data.get(key) is False)}


def capture(jellyfin, discs, mapping, target):
    by_name = {disc.name: disc for disc in discs}
    library = jellyfin.shows()
    shows = [show for show in library if Path(show.get("Path") or "").name in by_name]
    if {Path(show["Path"]).name for show in shows} != by_name.keys() or len(shows) != len(discs):
        raise ValueError("Jellyfin has not indexed both original disc folders uniquely")
    for show in library:
        ids = {key.casefold(): value for key, value in (show.get("ProviderIds") or {}).items()}
        if show not in shows and (ids.get("imdb") == KINO.imdb or ids.get("tvdb") == KINO.tvdb):
            raise ValueError("Jellyfin already has another entry for this release")
    all_ids = {show["Id"] for show in shows}
    episode_targets = {}
    for show in shows:
        original = by_name[Path(show["Path"]).name]
        for row in jellyfin.episodes(show):
            all_ids.add(row["Id"])
            rel = Path(row["Path"]).relative_to(Path(show["Path"]))
            destination = mapping.get(original / rel)
            if destination and destination.parts[0] == "Season 01":
                episode_targets[row["Id"]] = destination.name
    if len(episode_targets) != len(KINO.episode_names):
        raise ValueError("Jellyfin did not identify all twelve files for watch-state capture")
    playing = {(row.get("NowPlayingItem") or {}).get("Id") for row in jellyfin.request("/Sessions")}
    if all_ids & playing:
        raise ValueError("Playback is active on the disc set")
    backup = {}
    for user in jellyfin.users:
        user_id = user["Id"]
        records = {item: saved_fields(jellyfin.userdata(user_id, item)) for item in all_ids}
        transfers = {filename: records[item] for item, filename in episode_targets.items() if records[item]}
        if any(records[show["Id"]].get("IsFavorite") for show in shows):
            transfers["@series"] = {"IsFavorite": True}
        backup[user_id] = {"original": records, "transfers": transfers}
    return {"target": target.name, "sources": sorted(by_name), "watch_state": backup, "complete": False}


def indexed_season(jellyfin, receipt):
    shows = jellyfin.shows()
    if any(Path(show.get("Path") or "").name in receipt["sources"] for show in shows):
        return None
    matching = [show for show in shows if Path(show.get("Path") or "").name == receipt["target"]]
    if len(matching) != 1:
        return None
    show = matching[0]
    episodes = jellyfin.episodes(show)
    numbers = sorted(row.get("IndexNumber") or 0 for row in episodes)
    if numbers != list(range(1, len(KINO.episode_names) + 1)) or any(row.get("ParentIndexNumber") != 1 for row in episodes):
        return None
    return {"@series": show["Id"], **{Path(row["Path"]).name: row["Id"] for row in episodes}}


def verify_library(jellyfin, receipt_path, receipt):
    jellyfin.request("/Library/Refresh", method="POST")
    for _ in range(36):
        items = indexed_season(jellyfin, receipt)
        if items:
            break
        time.sleep(5)
    else:
        raise RuntimeError("Jellyfin is still indexing the repaired season. Retry this repair to finish verification.")
    for user, record in receipt["watch_state"].items():
        for name, value in record["transfers"].items():
            item = items[name]
            current = jellyfin.userdata(user, item)
            if not all(current.get(key) == expected for key, expected in value.items()):
                jellyfin.userdata(user, item, value)
                verified = jellyfin.userdata(user, item)
                if not all(verified.get(key) == expected for key, expected in value.items()):
                    raise RuntimeError("Watch state was saved in the repair receipt. Jellyfin has not confirmed its restoration.")
    receipt["complete"] = True
    durable_json(receipt_path, receipt)


def run(root, title, apply, episode_stem):
    release = release_for(title)
    tv = root / "media/library/tv"
    target = tv / f"{release.name} ({release.year}) [imdbid-{release.imdb}]"
    archive = root / f"media/library-repair/{release.imdb}"
    receipt_path = archive / "receipt.json"
    if receipt_path.is_file():
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        if receipt.get("target") != target.name or any(
                not re.fullmatch(r"kinos journey (?:disc|disk|d) *[12]", normalized(name)) or Path(name).name != name
                for name in receipt.get("sources", [])):
            raise ValueError("The repair receipt has unexpected source folders")
        if apply and not target.exists() and not receipt["complete"]:
            publish(tv, target, archive, receipt)
        if target.is_dir() and receipt.get("target") == target.name:
            if apply and not receipt["complete"]:
                verify_library(Jellyfin(), receipt_path, receipt)
            print(f"Repaired season: {target}. Original disc folders: {archive / 'originals'}")
            return 0
        raise ValueError(f"An interrupted repair is recorded at {archive}. Inspect the saved disc folders before retrying.")
    if target.exists() or target.is_symlink() or archive.exists():
        raise ValueError("The repaired destination or backup directory already exists")
    discs = source_discs(tv, release)
    mapping = plan_discs(discs, release, episode_stem)
    for old, new in mapping.items():
        print(f"{old.relative_to(tv)} -> {new}", flush=True)
    if not apply:
        return 0

    jellyfin = Jellyfin()
    receipt = capture(jellyfin, discs, mapping, target)
    transfers = sum(len(state["transfers"]) for state in receipt["watch_state"].values())
    print(f"Captured Jellyfin watch state for {len(receipt['watch_state'])} account(s). "
          f"Recorded {transfers} item state transfer(s).", flush=True)
    archive.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".disc-repair-", dir=archive.parent) as directory:
        temporary = Path(directory)
        prepare(temporary, mapping, release, receipt)
        temporary.rename(archive)
    publish(tv, target, archive, receipt)
    print("Published the combined season. Waiting for Jellyfin to index it.", flush=True)
    verify_library(jellyfin, receipt_path, receipt)
    print(f"Repaired and verified {release.name}. Original disc folders: {archive / 'originals'}")
    return 0
