def jellyfin_next_episode(item_id: str) -> dict:
    """Resolve the next available numbered episode from this user's server guide.

    Never substitute NextUp (which may point backwards), a different show, a
    virtual item, or a special when continuing a regular season.
    """
    if not valid_jellyfin_id(item_id):
        raise ValueError("Invalid Jellyfin episode id")
    user_id, _ = jellyfin_playback_user()

    def fetch(path):
        status, _, raw = jellyfin_request(path, timeout=12.0)
        if not 200 <= status < 300:
            raise RuntimeError(f"Jellyfin episode lookup returned HTTP {status}")
        value = json.loads(raw.decode("utf-8", "replace") or "{}")
        if not isinstance(value, dict):
            raise ValueError("Invalid Jellyfin episode response")
        return value

    current = fetch(f"/Users/{quote(user_id, safe='')}/Items/{quote(item_id, safe='')}")
    series_id = str(current.get("SeriesId") or "")
    if current.get("Type") != "Episode" or not valid_jellyfin_id(series_id):
        return {"next_episode": None}

    def number(value):
        # Unknown or malformed numbering must not trigger an automatic guess.
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return None
        return value

    season, index = number(current.get("ParentIndexNumber")), number(current.get("IndexNumberEnd", current.get("IndexNumber")))
    if season is None or index is None:
        return {"next_episode": None}
    candidates = []
    for start in range(0, 5000, 100):
        args = {"UserId": user_id, "StartIndex": start, "Limit": 100,
                "Fields": "Overview,ProviderIds",
                "EnableUserData": "true", "IsMissing": "false"}
        data = fetch(f"/Shows/{quote(series_id, safe='')}/Episodes?" + urlencode(args))
        batch = data.get("Items") or []
        if not isinstance(batch, list):
            raise ValueError("Invalid Jellyfin episode list")
        for row in batch:
            if not isinstance(row, dict) or row.get("IsMissing") or row.get("IsVirtualItem"):
                continue
            sid, eid = str(row.get("SeriesId") or ""), str(row.get("Id") or "")
            s, n = number(row.get("ParentIndexNumber")), number(row.get("IndexNumber"))
            if sid != series_id or not valid_jellyfin_id(eid) or eid == item_id or s is None or n is None:
                continue
            if (season == 0 and s != 0) or (season > 0 and s == 0) or (s, n) <= (season, index):
                continue
            candidates.append((s, n, eid, row))
        if len(batch) < 100 or start + len(batch) >= int(data.get("TotalRecordCount") or 5001):
            break
    else:
        # An incomplete guide cannot establish the next episode safely.
        return {"next_episode": None, "truncated": True}
    if not candidates:
        return {"next_episode": None}
    candidates.sort(key=lambda x: x[:3])
    s, n, eid, row = candidates[0]
    # Duplicate numbering may represent conflicting cuts. Require a manual choice.
    if len({c[2] for c in candidates if c[:2] == (s, n)}) > 1:
        return {"next_episode": None, "ambiguous": True}
    return {"next_episode": {"id": eid, "name": str(row.get("Name") or "Episode")[:200],
            "type": "Episode", "kind": "video", "series_id": series_id,
            "season_id": str(row.get("SeasonId") or ""), "season": s, "episode": n,
            "subtitle": f"S{s:02d}E{n:02d}", "overview": str(row.get("Overview") or "")[:1600],
            "runtime_ticks": row.get("RunTimeTicks") or 0,
            "art_url": f"/api/jellyfin/art/{quote(eid, safe='')}"}}

