"""Functions embedded into pcga-manual-review by the installer."""


def disc_episode_files(source, data):
    """None uses ordinary review, an empty map blocks unresolved playlists."""
    if data.get("subtype") == "bluray-episode-playlist":
        return {}
    if data.get("subtype") != "discdb-tv-playlist":
        return None
    rows = data.get("episodes")
    if not isinstance(rows, list) or not rows or not source.is_dir():
        return {}
    mapped = {}
    targets = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("path"), str):
            return {}
        season, episode = row.get("season"), row.get("episode")
        if (type(season) is not int or not 0 <= season <= 999
                or type(episode) is not int or not 1 <= episode <= 9999
                or row.get("episode_end", episode) != episode):
            return {}
        relative = Path(row["path"])
        path = source / relative
        if (relative.is_absolute() or ".." in relative.parts or path in mapped
                or (season, episode) in targets or path.suffix.lower() not in VIDEO_EXTS
                or path.is_symlink() or not path.is_file()
                or not path.resolve().is_relative_to(source.resolve())):
            return {}
        mapped[path] = {"season": season, "episode": episode}
        targets.add((season, episode))
    return mapped


def one_tv_disc(source, contents, files, fields):
    data = classification_manifest(source)
    mapped = disc_episode_files(source, data)
    if mapped is not None:
        return bool(mapped) and set(mapped).issubset(files)
    media = optical_media_manifest(source)
    videos = [path for path in files if path.suffix.lower() in VIDEO_EXTS]
    if (not contents or len(videos) != len(contents)
            or not all(isinstance(row, dict) for row in contents)):
        return False
    series = {str(row.get("series") or row.get("title") or "").strip().casefold() for row in contents}
    if len(series) == 1 and "" not in series and all(row.get("kind") == "tv" for row in contents):
        return True
    # Intake may label individually named tracks as provisional movies. Require
    # an explicit TV metadata selection plus a complete, consistent track set.
    if (media.get("metadata_status") == "confirmed" or data.get("classification") != "tv"
            or not data.get("review_tv_selection") or not fields.get("series")
            or fields["series"] != data["review_tv_selection"]
            or not all(row.get("kind") == "movie" and row.get("status") == "provisional" for row in contents)):
        return False
    structure = media.get("pcga_disc_structure") or {}
    checks = structure.get("extracted_title_checks") or []
    if len(checks) != len(videos) or not all(isinstance(row, dict) for row in checks):
        return False
    if {row.get("file") for row in checks} != {v.relative_to(source).as_posix() for v in videos}:
        return False
    indexes = [row.get("makemkv_index") for row in checks]
    if not all(type(i) is int for i in indexes) or len(set(indexes)) != len(indexes):
        return False
    if not all(any(row.get("source_title_indexes") == [i] for row in contents) for i in indexes):
        return False
    times = [row.get("duration_seconds") for row in checks]
    return (all(isinstance(t, (int, float)) and 420 <= t <= 5400 for t in times)
            and max(times) <= min(times) * 1.35)
