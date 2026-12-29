"""Embedded in pcga-manual-review. These hints never change routing."""


def review_file_hints(item, optical, plan):
    tracks = {row["key"]: row for row in optical}
    mapped = {row["file"]: row["target"] for row in plan["rows"]} if plan["mode"] == "discdb" else {}
    videos = [p for p in item.files if p.suffix.lower() in VIDEO_EXTS]
    tokens = {}
    for path in videos:
        for pattern in EPISODE_TOKEN_PATTERNS:
            match = pattern.search(path.stem)
            if match:
                tokens[path] = match.groupdict()
                break
    tv = bool(item.series or item.media_kind == "tv" or mapped or tokens)
    lengths = sorted((row.get("duration_seconds") or 0 for row in optical), reverse=True)
    longest = lengths[0] if lengths else 0
    runner_up = lengths[1] if len(lengths) > 1 else 0

    def classify(path, key):
        ext = path.suffix.lower()
        if ext in AUDIO_EXTS:
            return "Audio", ext
        if ext in {".srt", ".ass", ".vtt", ".sub", ".sup"}:
            return "Subtitles", ext
        if ext not in VIDEO_EXTS:
            return "Other", ext or "Unknown format"
        if key in mapped:
            return "Episode", "Disc map · " + mapped[key]
        row = tracks.get(key, {})
        seconds = row.get("duration_seconds") or 0
        name = re.sub(r"[._/-]+", " ", key + " " + str(row.get("name") or "")).lower()
        extra = re.search(r"\b(trailers?|teasers?|extras?|bonus|featurettes?|deleted scenes?|behind the scenes|making of|interviews?|bloopers?|outtakes?|gag reel)\b", name)
        if extra:
            return "Extra", extra.group().capitalize()
        ep = tokens.get(path)
        if ep:
            target = f"S{int(ep['season']):02d}E{int(ep['episode']):02d}"
            if ep.get("episode_end"):
                return "Episodes", target + f"–E{int(ep['episode_end']):02d} · filename"
            return "Episode", target + " · filename"
        if ext in {".vob", ".m2ts"}:
            return "Check manually", "Possible disc segment"
        if seconds and seconds <= 480 and longest >= 1200:
            return "Likely extra", "Short track · %d min" % max(1, round(seconds / 60))
        if (tv or longest <= 4200) and 900 <= seconds <= 4200 and sum(abs(t - seconds) <= seconds * .12 for t in lengths) >= 2:
            return "Likely episode", "Similar runtimes · %d min" % round(seconds / 60)
        if tv:
            if seconds > 4200 or plan["mode"] == "none":
                return "Check manually", "Possible combined episodes"
            return "Possible episode", "Series context · verify numbering"
        if seconds >= 4200 and seconds > runner_up * 1.5 and seconds == longest:
            return "Likely movie", "Longest track · %d min" % round(seconds / 60)
        if len(videos) == 1 and item.media_kind == "movie":
            return "Likely movie", "Single video with movie or year metadata"
        if re.search(r"\b(?:19|20)\d{2}\b", name) and not re.search(r"\b(?:disc|part|cd)\s*\d+", name):
            return "Possible movie", "Release year in filename"
        return "Check manually", "Insufficient evidence"

    hints = []
    for path in item.files:
        key = path.relative_to(item.path).as_posix() if path != item.path else path.name
        label, reason = classify(path, key)
        hints.append({"file": key, "label": label, "reason": reason})
    remaining = [h for h in hints if h["label"] == "Check manually" and h["reason"] == "Insufficient evidence"]
    extras = sum(h["label"] in {"Extra", "Likely extra"} for h in hints)
    if not tv and len(remaining) == 1 and extras and extras + 1 == len(videos):
        remaining[0].update(label="Likely movie", reason="Only video besides extras")
    return hints
