"""Match extracted Blu-ray playlists against local disc reference data."""

from functools import lru_cache
import json
from pathlib import Path, PurePosixPath
import re


SUBTYPE = "bluray-episode-playlist"
CATALOG = Path(__file__).with_name("bluray_reference.json")
LABEL = re.compile(r"^(.*) (?:disc|disk|d) ?([0-9]{1,2})$")
RUNTIME_TOLERANCE = 3


@lru_cache(maxsize=1)
def load_catalog():
    data = json.loads(CATALOG.read_text(encoding="utf-8"))
    if data.get("schema") != 1 or not isinstance(data.get("releases"), list):
        raise ValueError("Unsupported Blu-ray reference catalog")
    for release in data["releases"]:
        if (not all(isinstance(release[key], str) and release[key] for key in
                    ("title", "year", "imdb", "tvdb", "edition", "source"))
                or not re.fullmatch(r"[0-9]{4}", release["year"])
                or not re.fullmatch(r"tt[0-9]+", release["imdb"])
                or not re.fullmatch(r"[0-9]+", release["tvdb"])
                or not isinstance(release["aliases"], list)
                or not all(isinstance(alias, str) and alias for alias in release["aliases"])):
            raise ValueError("Invalid Blu-ray release identity")
        if not isinstance(release["discs"], list) or not release["discs"]:
            raise ValueError("Missing Blu-ray disc references")
        for disc in release["discs"]:
            if (not re.fullmatch(r"[0-9]{5}\.mpls", disc["playlist"])
                    or not all(type(disc[key]) is int and disc[key] > 0 for key in
                               ("number", "seconds", "season", "first", "last"))
                    or not disc["first"] < disc["last"] <= 999):
                raise ValueError("Invalid Blu-ray playlist reference")
    return data["releases"]


def normalized(value):
    return " ".join(re.findall(r"[^\W_]+", str(value or "").casefold()))


def same_runtime(observed, expected):
    try:
        return abs(float(observed) - expected) <= RUNTIME_TOLERANCE
    except (TypeError, ValueError, OverflowError):
        return False


def playlist_name(row):
    source = row.get("bluray_playlist") or row.get("source_file") or ""
    return PurePosixPath(str(source).replace("\\", "/")).name.casefold()


def extracted_video(item, native, logical, expected, video_exts):
    """Resolve a unique measured file, including ARM's renamed main title."""
    checks = native.get("extracted_title_checks")
    if not isinstance(checks, list):
        return None
    candidates = set()
    for row in checks:
        if not isinstance(row, dict) or not same_runtime(row.get("duration_seconds"), expected):
            continue
        relative = PurePosixPath(str(row.get("file") or "").replace("\\", "/"))
        if relative.is_absolute() or ".." in relative.parts or ":" in str(relative):
            continue
        if item.is_file() and relative.as_posix() != item.name:
            continue
        file = item.joinpath(*relative.parts) if item.is_dir() else item
        if (file.suffix.casefold() not in video_exts or file.is_symlink()
                or not file.is_file() or not file.resolve().is_relative_to(item.resolve())):
            continue
        index = row.get("makemkv_index")
        candidates.add((relative.as_posix(), str(index) if index is not None else ""))
    if len(candidates) != 1:
        return None
    relative, index = candidates.pop()
    return relative if not index or index == str(logical.get("makemkv_index")) else None


def classify_reference(item, media, video_exts, decision, log):
    native = media.get("pcga_disc_structure")
    if (not isinstance(native, dict) or native.get("kind") != "bluray-video"
            or media.get("metadata_status") == "confirmed" or item.is_symlink()):
        return None
    if native.get("disc_fingerprint") and native["disc_fingerprint"] != media.get("fingerprint"):
        return None

    names = set()
    numbers = set()
    recorded_number = media.get("disc_number")
    if recorded_number is not None:
        if not re.fullmatch(r"[0-9]{1,2}", str(recorded_number)):
            return None
        numbers.add(int(recorded_number))
    for field in ("volume_label", "title"):
        name = normalized(media.get(field))
        label = LABEL.fullmatch(name)
        if label:
            name = label[1]
            if field == "volume_label" or numbers:
                numbers.add(int(label[2]))
        if name:
            names.add(name)
    if len(numbers) != 1:
        return None
    disc_number = numbers.pop()
    year = str(media.get("year") or "")
    logical_titles = native.get("logical_titles")
    if not isinstance(logical_titles, list):
        return None
    try:
        catalog = load_catalog()
    except (OSError, AttributeError, KeyError, TypeError, ValueError) as exc:
        log(f"Blu-ray reference catalog unavailable: {type(exc).__name__}")
        return None

    matches = []
    for release in catalog:
        aliases = {normalized(name) for name in (release["title"], *release["aliases"])}
        if not names.intersection(aliases) or (year and year != release["year"]):
            continue
        for disc in release["discs"]:
            if disc["number"] != disc_number:
                continue
            rows = [row for row in logical_titles if isinstance(row, dict) and playlist_name(row) == disc["playlist"]]
            if len(rows) != 1 or not same_runtime(rows[0].get("duration_seconds"), disc["seconds"]):
                continue
            matches.append((release, disc, rows[0]))
    if len(matches) != 1:
        return None
    release, disc, logical = matches[0]
    relative = extracted_video(item, native, logical, disc["seconds"], video_exts)
    if not relative:
        return None

    title = release["title"]
    season, first, last = disc["season"], disc["first"], disc["last"]
    episodes = [{"path": relative, "series": title, "season": season,
                 "episode": first, "episode_end": last}]
    evidence = [
        f"TheDiscDB Blu-ray reference: {release['edition']}, Disc {disc_number}, {disc['playlist']}.",
        f"{relative} contains S{season:02d}E{first:02d}–E{last:02d} as one playlist. Verify episode boundaries before routing.",
        f"Series identity: IMDb {release['imdb']}, TVDB {release['tvdb']}.",
        release["source"],
    ]
    return decision("tv", SUBTYPE, .98, "review", evidence, title, release["year"],
                    "tvdb", release["tvdb"], series=title, season=season, episodes=episodes)
