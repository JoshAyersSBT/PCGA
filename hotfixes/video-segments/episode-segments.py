def jellyfin_episode_segments(item_id: str, runtime_ticks: int) -> list[dict]:
    """Read only validated intro and outro timings for this episode."""
    if not valid_jellyfin_id(item_id) or type(runtime_ticks) is not int or runtime_ticks <= 0:
        return []
    try:
        query = urlencode({"includeSegmentTypes": ["Intro", "Outro"]}, doseq=True)
        status, _, raw = jellyfin_request(f"/MediaSegments/{quote(item_id, safe='')}?{query}", timeout=1.5)
        if status != 200:
            return []
        payload = json.loads(raw)
    except (OSError, ValueError, RuntimeError):
        return []
    rows = payload.get("Items") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return []
    valid = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        kind, start, end = row.get("Type"), row.get("StartTicks"), row.get("EndTicks")
        if kind not in ("Intro", "Outro") or type(start) is not int or type(end) is not int:
            continue
        if str(row.get("ItemId") or "").replace("-", "").lower() != item_id.replace("-", "").lower():
            continue
        if 0 <= start < end <= runtime_ticks:
            valid.add((start, end, kind))
    # Ambiguous overlaps can skip content in a different segment. Keep only
    # independently valid ranges with no conflict.
    ordered = sorted(valid)
    segments = []
    latest_end = 0
    for i, (start, end, kind) in enumerate(ordered):
        overlaps_next = i + 1 < len(ordered) and end > ordered[i + 1][0]
        if latest_end <= start and not overlaps_next:
            segments.append({"type": kind.lower(), "start_ticks": start, "end_ticks": end})
        latest_end = max(latest_end, end)
    return segments
