"""Read Blu-ray navigation metadata and match it to an exact TheDiscDB pressing."""
import ctypes as c
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import tempfile
import time
import urllib.request

from pcga_bluray_reference import extracted_video, playlist_name, same_runtime


LIBRARY = "libudfread.so.0"
PLAYLIST = r"[0-9]{5}\.mpls"
STREAM = r"[0-9]{5}\.m2ts"
CACHE = Path("/var/lib/pc-game-archive/discdb-cache")
QUERY = """
query Pressing($hash: String!) {
  mediaItems(where: {releases: {some: {discs: {some: {disc: {contentHash: {eq: $hash}}}}}}}) {
    nodes {
      title type year externalids { imdb tmdb }
      releases { discs {
        contentHash
        titles { sourceFile segmentMap duration item { type title season episode } }
      } }
    }
  }
}
"""


class Entry(c.Structure):
    _fields_ = [("kind", c.c_uint), ("name", c.c_char_p)]


def udf_library():
    lib = c.CDLL(LIBRARY)
    pointer = c.c_void_p
    for name, result, inputs in (
        ("init", pointer, ()), ("open", c.c_int, (pointer, c.c_char_p)),
        ("close", None, (pointer,)), ("opendir", pointer, (pointer, c.c_char_p)),
        ("readdir", pointer, (pointer, c.POINTER(Entry))), ("closedir", None, (pointer,)),
        ("file_open", pointer, (pointer, c.c_char_p)), ("file_close", None, (pointer,)),
        ("file_size", c.c_int64, (pointer,)), ("file_read", c.c_ssize_t, (pointer, pointer, c.c_size_t)),
    ):
        function = getattr(lib, f"udfread_{name}")
        function.restype = result
        function.argtypes = inputs
    return lib


def disc_file(lib, disc, path, contents=False):
    file = lib.udfread_file_open(disc, path.encode("ascii"))
    if not file:
        raise OSError(f"Could not read {path} from the Blu-ray")
    try:
        size = lib.udfread_file_size(file)
        if size <= 0:
            raise OSError(f"Invalid size for {path}")
        if not contents:
            return size
        if size > 1024 * 1024:
            raise ValueError("Blu-ray playlist exceeds the metadata size limit")
        buffer = c.create_string_buffer(size)
        if lib.udfread_file_read(file, buffer, size) != size:
            raise OSError(f"Incomplete read of {path}")
        return bytes(buffer)
    finally:
        lib.udfread_file_close(file)


def play_items(data):
    if data[:4] != b"MPLS" or len(data) < 40:
        raise ValueError("Invalid Blu-ray playlist")
    offset, = struct.unpack_from(">I", data, 8)
    if not 20 <= offset <= len(data) - 10:
        raise ValueError("Invalid Blu-ray playlist offset")
    section_size, _, count = struct.unpack_from(">IHH", data, offset)
    stop = offset + 4 + section_size
    offset += 10
    if not offset <= stop <= len(data) or not 1 <= count <= 256:
        raise ValueError("Invalid Blu-ray play-item table")
    items = []
    for _ in range(count):
        if offset + 22 > stop:
            raise ValueError("Truncated Blu-ray play item")
        size, = struct.unpack_from(">H", data, offset)
        offset += 2
        clip = data[offset:offset + 5]
        flags, = struct.unpack_from(">H", data, offset + 9)
        start, end = struct.unpack_from(">II", data, offset + 12)
        if (size < 20 or offset + size > stop or not clip.isdigit() or flags & 0x10
                or data[offset + 5:offset + 9] != b"M2TS" or end <= start):
            raise ValueError("Unsupported or invalid Blu-ray play item")
        items.append([int(clip), end - start])
        offset += size
    return items


def scan_disc(device, playlists):
    lib = udf_library()
    disc = lib.udfread_init()
    if not disc:
        raise OSError("Could not allocate Blu-ray reader")
    try:
        if lib.udfread_open(disc, device.encode()) != 0:
            raise OSError("Could not open Blu-ray UDF metadata")
        directory = lib.udfread_opendir(disc, b"/BDMV/STREAM")
        if not directory:
            raise OSError("Blu-ray stream directory is unavailable")
        try:
            names = []
            entry = Entry()
            while lib.udfread_readdir(directory, c.byref(entry)):
                if entry.name and re.fullmatch(rb"[0-9]{5}\.[mM]2[tT][sS]", entry.name):
                    names.append(entry.name.decode("ascii"))
        finally:
            lib.udfread_closedir(directory)
        if not names or len(names) > 8192:
            raise ValueError("Unexpected Blu-ray stream inventory")
        md5 = hashlib.md5(usedforsecurity=False)
        for name in sorted(names):
            md5.update(struct.pack("<q", disc_file(lib, disc, f"/BDMV/STREAM/{name}")))
        results = {}
        for name in sorted(set(playlists))[:96]:
            if re.fullmatch(PLAYLIST, name):
                try:
                    filename = name[:5] + ".mpls"
                    try:
                        data = disc_file(lib, disc, f"/BDMV/PLAYLIST/{filename}", contents=True)
                    except OSError:
                        data = disc_file(lib, disc, f"/BDMV/PLAYLIST/{filename.upper()}", contents=True)
                    results[name] = play_items(data)
                except (OSError, ValueError):
                    continue
        return {"hash": md5.hexdigest().upper(), "playlists": results}
    finally:
        lib.udfread_close(disc)


def lookup(content_hash):
    if not re.fullmatch(r"[A-F0-9]{32}", content_hash):
        return []
    path = CACHE / (content_hash + ".json")
    if path.is_file() and time.time() - path.stat().st_mtime < 7 * 86400:
        return json.loads(path.read_text())
    request = urllib.request.Request(
        "https://thediscdb.com/graphql/",
        data=json.dumps({"query": QUERY, "variables": {"hash": content_hash}}).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "PCGA read-only disc lookup"},
    )
    with urllib.request.urlopen(request, timeout=8) as response:
        data = json.loads(response.read(4 * 1024 * 1024))
    if data.get("errors"):
        raise OSError("TheDiscDB lookup returned an error")
    nodes = data["data"]["mediaItems"]["nodes"]
    matches = [{"title": node["title"], "year": node["year"], "ids": node["externalids"] or {},
                "titles": disc.get("titles") or []}
               for node in nodes if str(node.get("type", "")).casefold() in {"series", "tv", "tvshow", "show"}
               for release in node.get("releases") or []
               for disc in release.get("discs") or []
               if str(disc.get("contentHash") or "").upper() == content_hash]
    CACHE.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=CACHE, mode="w", encoding="utf-8", delete=False) as file:
        json.dump(matches, file)
        temporary = Path(file.name)
    temporary.replace(path)
    return matches


def duration(value):
    match = re.fullmatch(r"(\d{1,2}):(\d{2}):(\d{2})", str(value or ""))
    if not match:
        return 0
    hours, minutes, seconds = map(int, match.groups())
    return hours * 3600 + minutes * 60 + seconds


def episode_map(row):
    descriptor = row.get("item") or {}
    span = re.fullmatch(r"(\d{1,3})(?:\s*[-–]\s*(\d{1,3}))?", str(descriptor.get("episode", "")))
    season = str(descriptor.get("season", ""))
    if (str(descriptor.get("type", "")).casefold() != "episode" or not span
            or not re.fullmatch(r"[0-9]{1,2}", season)):
        return None
    first, last = int(span[1]), int(span[2] or span[1])
    if not 1 <= first <= last < first + 33:
        return None
    return int(season), first, last


def play_plan(row, coordinates, items):
    season, first, last = coordinates
    count = last - first + 1
    if count == 1:
        return [{"season": season, "episode": first, "seconds": duration(row["duration"]),
                 "title": str((row.get("item") or {}).get("title") or "")}]
    clips = [int(clip) for clip in re.findall(r"\d+", str(row.get("segmentMap") or ""))]
    if not items or clips != [clip for clip, _ in items] or len(set(clips)) != len(clips):
        return None
    seconds = [ticks / 45000 for _, ticks in items]
    if abs(sum(seconds) - duration(row["duration"])) > 3 or len(seconds) not in (count, count + 1):
        return None
    episodes = seconds[:count]
    if min(episodes) < 420 or max(episodes) / min(episodes) > 1.35:
        return None
    if len(seconds) > count and seconds[-1] > min(episodes) / 3:
        return None
    return [{"season": season, "episode": first + i, "seconds": seconds[i], "title": ""}
            for i in range(count)]


def catalog_plan(item, native, pressing, video_exts):
    logical_titles = native.get("logical_titles") or []
    source_data = native["discdb_native"]
    assignments = {}
    for row in pressing["titles"]:
        coordinates = episode_map(row)
        if coordinates is None:
            continue
        name = playlist_name(row | {"source_file": row.get("sourceFile")})
        seconds = duration(row.get("duration"))
        if not re.fullmatch(f"(?:{PLAYLIST}|{STREAM})", name) or seconds < 420:
            continue
        logical = [record for record in logical_titles if playlist_name(record) == name
                   and same_runtime(record.get("duration_seconds"), seconds)]
        if len(logical) != 1:
            continue
        title_index = logical[0].get("makemkv_index")
        indexed = [check for check in native.get("extracted_title_checks", [])
                   if title_index is not None and check.get("makemkv_index") == title_index]
        evidence = native | {"extracted_title_checks": indexed} if indexed else native
        file = extracted_video(item, evidence, logical[0], seconds, video_exts)
        episodes = play_plan(row, coordinates, source_data["playlists"].get(name))
        if file and episodes:
            assignment = {"path": file, "runtime": seconds, "episodes": episodes}
            if file in assignments and assignments[file] != assignment:
                return None
            assignments[file] = assignment
    needed = {(season, number) for row in pressing["titles"] if (coords := episode_map(row))
              for season, first, last in (coords,) for number in range(first, last + 1)}
    singles = [plan for plan in assignments.values() if len(plan["episodes"]) == 1]
    if {(x["episodes"][0]["season"], x["episodes"][0]["episode"]) for x in singles} == needed:
        assignments = {plan["path"]: plan for plan in singles}
    rows = sorted(assignments.values(), key=lambda a: a["path"])
    keys = [(ep["season"], ep["episode"]) for row in rows for ep in row["episodes"]]
    if not keys or len(keys) != len(set(keys)) or set(keys) != needed or len({key[0] for key in keys}) != 1:
        return None
    ids = pressing["ids"]
    if re.fullmatch(r"tt[0-9]+", str(ids.get("imdb") or "")):
        provider, identifier = "imdb", ids["imdb"]
    elif re.fullmatch(r"[0-9]+", str(ids.get("tmdb") or "")):
        provider, identifier = "tmdb", str(ids["tmdb"])
    else:
        return None
    title = str(pressing["title"] or "").strip()
    year = str(pressing["year"] or "")
    if not title or not re.fullmatch(r"[0-9]{4}", year):
        return None
    return {"title": title, "year": year, "provider": provider, "provider_id": identifier,
            "content_hash": source_data["hash"], "season": keys[0][0], "sources": rows}


def find_plan(item, media, video_exts):
    native = media.get("pcga_disc_structure") or {}
    metadata = native.get("discdb_native") or {}
    if (native.get("kind") != "bluray-video" or not metadata or item.is_symlink()
            or media.get("metadata_status") == "confirmed" or not item.is_dir()
            or native.get("disc_fingerprint") != media.get("fingerprint")):
        return None
    matches = [catalog_plan(item, native, pressing, video_exts) for pressing in lookup(metadata["hash"])]
    plans = [match for match in matches if match]
    return plans[0] if plans and all(plan == plans[0] for plan in plans) else None


if __name__ == "__main__":
    if len(sys.argv) < 2 or not re.fullmatch(r"/dev/sr[0-9]+", sys.argv[1]):
        raise SystemExit("Expected an optical device")
    print(json.dumps(scan_disc(sys.argv[1], sys.argv[2:])))
