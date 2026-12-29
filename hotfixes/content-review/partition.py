def disc_partition(structure, episodes, files):
    """Partition a fully mapped single-episode pressing. Unknown tracks block automatic publication."""
    checks = structure.get("extracted_title_checks") or []
    titles = structure.get("logical_titles") or []
    durations = {row.get("file"): row.get("duration_seconds") for row in checks}
    if (len(checks) != len(durations) or set(durations) != set(files)
            or not episodes or not set(episodes) <= set(files)
            or any(type(t) not in (float, int) or not 0 < t < 86400 for t in durations.values())):
        return {}
    total = sum(durations[key] for key in episodes)
    shortest = min(durations[key] for key in episodes)
    result = {}
    for row in checks:
        key = row["file"]
        seconds = durations[key]
        index = row.get("makemkv_index")
        if key in episodes:
            role = "Episode"
        elif (len(episodes) >= 2 and abs(seconds - total) <= 2 and
              sum(abs(float(t.get("duration_seconds") or 0) - seconds) <= 2 for t in titles) == 1):
            role = "Play-all"
        elif (type(index) is int and seconds < min(300, shortest / 3)
              and sum(t.get("makemkv_index") == index and
                      abs(float(t.get("duration_seconds") or 0) - seconds) <= 2 for t in titles) == 1):
            role = "Extra"
        else:
            role = "Unresolved"
        result[key] = {"role": role, "seconds": seconds}
    return result


def verify_disc_tracks(item, media, plan, video_exts):
    keys = [spec["path"] for spec in plan["sources"]]
    paths = [p for p in item.rglob("*") if p.suffix.lower() in video_exts]
    files = [p.relative_to(item).as_posix() for p in paths]
    if set(files) == set(keys):
        return {}
    if any(len(spec["episodes"]) != 1 for spec in plan["sources"]):
        return {}  # Existing multi-episode remux workflow.
    roles = disc_partition(media["pcga_disc_structure"], keys, files)
    if not roles or any(r["role"] == "Unresolved" for r in roles.values()):
        raise ValueError("Incomplete disc map or unidentified video. Check the routing plan.")
    for path, key in zip(paths, files):
        if (path.is_symlink() or path.resolve() != path or not path.is_file()
                or path.suffix.lower() != ".mkv"):
            raise ValueError("Unexpected disc source")
        if abs(float(probe(path)["format"]["duration"]) - roles[key]["seconds"]) > 1:
            raise ValueError("Disc runtime changed since extraction")
    return roles
