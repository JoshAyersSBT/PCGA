"""Recognize and publish complete seasons from staged optical discs."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlencode


RECEIPT = ".pcga-optical-series.json"
MEDIA = ".pcga-media.json"
MAX_EPISODES = 32
MAX_DISCS = 16
MAX_TRACKS_PER_DISC = 32


@dataclass(frozen=True)
class Disc:
    path: Path
    number: int
    count: int | None
    season: int | None
    title: str
    year: str
    fingerprint: str
    medium: str


@dataclass(frozen=True)
class Episode:
    number: int
    title: str
    seconds: float
    disc: int | None = None


@dataclass(frozen=True)
class Season:
    title: str
    year: str
    provider: str
    identifier: str
    number: int
    episodes: tuple[Episode, ...]
    disc_count: int | None = None


def normalized(title):
    return " ".join(re.findall(r"[^\W_]+", title.casefold()))


def positive(value):
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def load_disc(path, media):
    if not path.is_dir() or path.is_symlink():
        return None
    row = media.get("contents") or []
    layout = media.get("layout")
    if not isinstance(row, list) or len(row) != 1 or not isinstance(row[0], dict):
        return None
    if layout not in {"multi-disc-title", "tv-season-disc"} or media.get("collection_id"):
        return None
    if media.get("metadata_status") == "confirmed" and row[0].get("kind") != "tv":
        return None
    native = media.get("pcga_disc_structure") or {}
    medium = native.get("kind")
    fingerprint = str(media.get("fingerprint") or "")
    number = positive(media.get("disc_number"))
    title = str(row[0].get("series") or row[0].get("title") or media.get("title") or "").strip()
    if (medium not in {"bluray-video", "dvd-video"} or not re.fullmatch(r"[a-fA-F0-9]{16,128}", fingerprint)
            or not 1 <= number <= MAX_DISCS or not title or title.casefold().startswith("unidentified")):
        return None
    return Disc(path, number, positive(media.get("disc_count")) or None,
                positive(row[0].get("season") or media.get("season")) or None, title,
                str(row[0].get("year") or media.get("year") or "")[:4], fingerprint, medium)


def group_discs(items, media_manifest):
    groups = defaultdict(list)
    for path in items:
        disc = load_disc(path, media_manifest(path))
        if disc:
            groups[normalized(disc.title), disc.season, disc.medium].append(disc)
    for discs in groups.values():
        ordered = sorted(discs, key=lambda disc: disc.number)
        counts = {disc.count for disc in ordered if disc.count}
        years = {disc.year for disc in ordered if disc.year}
        if len(counts) > 1 or len(years) > 1 or len({disc.fingerprint for disc in ordered}) != len(ordered):
            continue
        if [disc.number for disc in ordered] != list(range(1, len(ordered) + 1)):
            continue
        if counts and counts != {len(ordered)}:
            continue
        yield ordered


def release_catalog(discs):
    """Return catalog entries for a documented physical release."""
    disc = discs[0]
    if (normalized(disc.title) != "john adams" or disc.medium != "bluray-video"
            or disc.season not in (None, 1) or any(d.year and d.year != "2008" for d in discs)):
        return None
    # Spokane Public Library's 2009 Blu-ray catalog documents the 2/3/2 layout.
    # US Apple TV and HBO's episode listings supply names and reference runtimes.
    entries = (
        (1, "Join or Die", 71, 1), (2, "Independence", 92, 1),
        (3, "Don't Tread on Me", 69, 2), (4, "Reunion", 66, 2),
        (5, "Unite or Die", 64, 2), (6, "Unnecessary War", 79, 3),
        (7, "Peacefield", 62, 3),
    )
    return Season("John Adams", "2008", "omdb", "tt0472027", 1,
                  tuple(Episode(number, title, minutes * 60, slot) for number, title, minutes, slot in entries), 3)


def provider_catalog(discs, provider_config, get_json, timeout):
    """Use a unique, exact series identity and complete episode metadata."""
    provider, key = provider_config()
    if not key:
        return None
    first = discs[0]
    year = next((disc.year for disc in discs if disc.year), "")
    if provider == "omdb":
        endpoint = os.environ.get("PCGA_OMDB_ENDPOINT", "https://www.omdbapi.com/")
        def fetch(**query):
            return get_json(endpoint + "?" + urlencode({"apikey": key, **query}), timeout)
        params = {"type": "series", **({"y": year} if year else {})}
        found = fetch(s=first.title, **params)
        if positive(found.get("totalResults")) > len(found.get("Search") or []):
            return None
        candidates = [row for row in found.get("Search", [])
                      if normalized(row.get("Title") or "") == normalized(first.title)
                      and row.get("Type") == "series"]
        if len(candidates) != 1:
            return None
        identifier = candidates[0]["imdbID"]
        detail = fetch(i=identifier)
        number = first.season or (1 if positive(detail.get("totalSeasons")) == 1 else 0)
        if detail.get("Type") != "series" or detail.get("imdbID") != identifier or not number:
            return None
        rows = fetch(i=identifier, Season=number).get("Episodes") or []
        if not 1 <= len(rows) <= MAX_EPISODES:
            return None
        episodes = []
        for row in rows:
            episode = fetch(i=row["imdbID"])
            runtime = re.fullmatch(r"(\d+) min", str(episode.get("Runtime") or ""))
            if (not runtime or episode.get("seriesID") != identifier
                    or positive(episode.get("Season")) != number):
                return None
            episodes.append(Episode(positive(episode.get("Episode")), episode["Title"], int(runtime[1]) * 60))
        return Season(detail["Title"], str(detail["Year"])[:4], provider, identifier, number, tuple(episodes))

    endpoint = "https://api.themoviedb.org/3"
    def tmdb(path, **query):
        return get_json(endpoint + path + "?" + urlencode({"api_key": key, **query}), timeout)
    found = tmdb("/search/tv", query=first.title, **({"first_air_date_year": year} if year else {}))
    if positive(found.get("total_pages")) > 1:
        return None
    candidates = [row for row in found.get("results", []) if normalized(row.get("name") or "") == normalized(first.title)]
    if len(candidates) != 1:
        return None
    identifier = positive(candidates[0].get("id"))
    detail = tmdb(f"/tv/{identifier}")
    number = first.season or (1 if positive(detail.get("number_of_seasons")) == 1 else 0)
    if not identifier or not number:
        return None
    rows = tmdb(f"/tv/{identifier}/season/{number}").get("episodes") or []
    if not 1 <= len(rows) <= MAX_EPISODES:
        return None
    episodes = tuple(Episode(positive(row.get("episode_number")), row["name"], positive(row.get("runtime")) * 60)
                     for row in rows)
    return Season(detail["name"], detail.get("first_air_date", "")[:4], provider, str(identifier), number, episodes)


def runtime(path):
    data = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
         "default=noprint_wrappers=1:nokey=1", str(path)],
        check=True, capture_output=True, text=True, timeout=8,
    )
    seconds = float(data.stdout.strip())
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError(f"Unknown duration for {path.name}")
    return seconds


def match_episodes(season, tracks, disc_count):
    """Find exactly one complete assignment in disc order."""
    episodes = sorted(season.episodes, key=lambda episode: episode.number)
    if ([episode.number for episode in episodes] != list(range(1, len(episodes) + 1))
            or any(not episode.title or episode.seconds < 60 for episode in episodes)):
        return None
    choices = [
        [(disc, path) for disc, path, seconds in tracks
         if (episode.disc is None or episode.disc == disc)
         and abs(seconds - episode.seconds) <= max(75, .02 * episode.seconds)]
        for episode in episodes
    ]
    solutions = []
    steps = 0

    def search(selected, used):
        nonlocal steps
        steps += 1
        if steps > 4000 or len(solutions) > 1:
            return
        if len(selected) == len(episodes):
            if selected and selected[-1][0] == disc_count:
                solutions.append(tuple(selected))
            return
        last_disc = selected[-1][0] if selected else 0
        for disc, path in choices[len(selected)]:
            if disc not in (last_disc, last_disc + 1) or path in used:
                continue
            search([*selected, (disc, path)], used | {path})

    search([], set())
    return list(zip(episodes, (path for _, path in solutions[0]))) if len(solutions) == 1 and steps <= 4000 else None


def files_at(path):
    files = []
    for file in sorted(path.rglob("*")):
        if file.is_symlink():
            raise ValueError(f"Symbolic link at {file}")
        if file.is_file():
            files.append(file)
        elif not file.is_dir():
            raise ValueError(f"Unsupported source entry at {file}")
    return files


def plan(discs, season, video_exts, measure=runtime):
    if season.disc_count and season.disc_count != len(discs):
        return None
    if any(disc.year and disc.year != season.year for disc in discs):
        return None
    tracks = []
    for disc in discs:
        videos = [path for path in files_at(disc.path) if path.suffix.casefold() in video_exts]
        if not 1 <= len(videos) <= MAX_TRACKS_PER_DISC:
            return None
        tracks.extend((disc.number, path, measure(path)) for path in videos)
    return match_episodes(season, tracks, len(discs))


def finish_sources(season_dir, records):
    """Remove staging links only after verifying the published inode for every file."""
    finished = []
    for source, mapping in records.items():
        source = Path(source)
        if not source.exists():
            continue
        paths = files_at(source)
        for path in paths:
            relative = path.relative_to(source).as_posix()
            target = season_dir / mapping.get(relative, "")
            if (relative not in mapping or not target.resolve().is_relative_to(season_dir.resolve())
                    or not path.samefile(target)):
                raise ValueError(f"Published optical files no longer match {source}")
        for path in paths:
            path.unlink()
        for directory in sorted((p for p in source.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
            directory.rmdir()
        source.rmdir()
        finished.append(source)
    return finished


def publish(tv_root, series_root, discs, season, episodes, stem, write_identity):
    """Link into a staging directory, publish atomically, then release queue links."""
    season_name = f"Season {season.number:02d}"
    destination = series_root / season_name
    if destination.exists() or series_root.is_symlink():
        raise FileExistsError(destination)
    by_source = {path: episode for episode, path in episodes}
    records = {}
    linked_episodes = set()
    with TemporaryDirectory(prefix=".pcga-optical-", dir=tv_root) as tmp:
        staged_root = Path(tmp) / "series"
        stage = staged_root / season_name
        stage.mkdir(parents=True)
        for disc in discs:
            mapping = records[str(disc.path)] = {}
            provenance = Path(".pcga-sources") / f"Disc {disc.number:02d}"
            for source in files_at(disc.path):
                relative = source.relative_to(disc.path)
                if source in by_source:
                    episode = by_source[source]
                    name = stem(season.title, season.number, episode.number, episode_title=episode.title)
                    target = Path(name + source.suffix.lower())
                    linked_episodes.add(source)
                elif source.name.startswith(".pcga-"):
                    target = provenance / relative
                else:
                    target = Path("extras") / f"Disc {disc.number:02d}" / relative
                final = stage / target
                final.parent.mkdir(parents=True, exist_ok=True)
                os.link(source, final)
                mapping[relative.as_posix()] = target.as_posix()
            identity = stage / provenance / ".pcga-optical.json"
            if not identity.exists():
                identity.write_text(json.dumps({"fingerprint": disc.fingerprint, "disc_number": disc.number}) + "\n", encoding="utf-8")
        if linked_episodes != by_source.keys():
            raise ValueError("An episode changed before publication")
        (stage / RECEIPT).write_text(json.dumps({"sources": records}, indent=2) + "\n", encoding="utf-8")
        if series_root.exists():
            stage.rename(destination)
        else:
            write_identity(staged_root)
            staged_root.rename(series_root)
    finish_sources(destination, records)
    return destination


def recover_queue(root, tv_root, log):
    queue_roots = {root / "media/metadata-pending", root / "media/quarantine/unidentified"}
    for receipt in tv_root.glob(f"*/Season */{RECEIPT}"):
        try:
            records = json.loads(receipt.read_text(encoding="utf-8"))["sources"]
            active = {source: mapping for source, mapping in records.items()
                      if Path(source).parent in queue_roots and Path(source).is_dir()
                      and not Path(source).is_symlink()}
            finish_sources(receipt.parent, active)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            log(f"Could not finish optical series queue cleanup: {type(exc).__name__}")


def process(root, items, config, timeout, preview):
    """Run before individual discs reach the ordinary classifier."""
    tv_root = root / "media/library/tv"
    log = config["log"]
    if not preview:
        recover_queue(root, tv_root, log)
    handled = set()
    moved = 0
    eligible = [item for item in items if item.exists() and config["settled"](item)]
    for discs in group_discs(eligible, config["media_manifest"]):
        if len(discs) < 2 and discs[0].count != 1:
            continue
        try:
            season = release_catalog(discs) or provider_catalog(
                discs, config["provider_config"], config["get_json"], timeout)
            episodes = plan(discs, season, config["video_exts"]) if season else None
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            log(f"Optical series evidence unavailable for {discs[0].title}: {type(exc).__name__}")
            continue
        if not episodes:
            continue
        handled.update(disc.path for disc in discs)
        if preview:
            print(json.dumps({"series": season.title, "season": season.number, "episodes": [
                {"episode": episode.number, "title": episode.title, "file": str(path)}
                for episode, path in episodes
            ]}, ensure_ascii=False))
            continue
        decision = config["decision"]("tv", "optical-series", .99, "auto",
                                      ["Complete disc set with one catalog runtime assignment"],
                                      season.title, season.year, season.provider, season.identifier,
                                      series=season.title, season=season.number)
        series_root = tv_root / config["series_folder"](decision)
        try:
            untagged = tv_root / config["series_folder"](decision, include_provider=False)
            if (untagged != series_root and untagged.exists()) or config["auto_threshold"]() > decision.confidence:
                raise ValueError("Existing series folder or confidence policy requires review")
            destination = publish(tv_root, series_root, discs, season, episodes,
                                  config["episode_stem"], lambda path: config["write_identity"](path, decision))
        except (OSError, ValueError) as exc:
            decision.action = "review"
            decision.evidence.append(f"Automatic publication deferred: {exc}")
            for disc in discs:
                if disc.path.exists() and not (series_root / f"Season {season.number:02d}" / RECEIPT).is_file():
                    config["write_manifest"](disc.path, decision)
            log(f"Optical series {season.title} matched but needs publication review: {exc}")
            continue
        for disc in discs:
            config["update_dispatch"](disc.fingerprint, "published", classification="tv", confidence=.99,
                                      downstream=destination, detail="Complete optical TV season published")
        moved += len(discs)
        log(f"TV {season.title} season {season.number:02d}: published {len(episodes)} episodes from {len(discs)} discs")
    return handled, moved
