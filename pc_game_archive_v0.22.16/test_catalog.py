"""Check the catalog route with a match beyond Jellyfin's first page."""
import json
from pathlib import Path
import runpy
import sys
from urllib.parse import parse_qs, urlencode, urlsplit


def test_catalog(server):
    handler = runpy.run_path(str(server))["Handler"].do_GET
    portal = handler.__globals__
    user = "a" * 32
    calls = []
    items = [
        {"Id": f"{i:032x}", "Name": f"District {i:03d}", "Type": "Series",
         "ProductionYear": 2022, "OfficialRating": "TV-MA", "Genres": ["Drama"]}
        for i in range(1, 301)
    ]
    items.extend([
        {"Id": "b" * 32, "Name": "John Adams", "Type": "Series", "ProductionYear": 2008,
         "OfficialRating": "TV-14", "Genres": ["Drama", "History"]},
        {"Id": "c" * 32, "Name": "Kino's Journey", "Type": "Series", "ProductionYear": 2017,
         "OfficialRating": "TV-MA", "Genres": ["Drama", "Animation"]},
        {"Id": "d" * 32, "Name": "Quiet Town", "Type": "Series", "ProductionYear": 2020,
         "Genres": ["history"]},
        {"Id": "e" * 32, "Name": "River Town", "Type": "Series", "ProductionYear": 2015,
         "OfficialRating": "TV-14", "Genres": ["Drama"]},
    ])

    def request(path, **_):
        url = urlsplit(path)
        assert url.path == f"/Users/{user}/Items"
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        assert "OfficialRatings" not in query and "Genres" not in query
        calls.append(query)
        rows = [item for item in items if item["Type"] == query["IncludeItemTypes"]]
        if query["SortBy"] == "ProductionYear,SortName":
            rows.sort(key=lambda item: (-item["ProductionYear"], item["Name"]))
        else:
            rows.sort(key=lambda item: item["Name"])
        offset = int(query["StartIndex"])
        return 200, {}, json.dumps({"Items": rows[offset:offset + int(query["Limit"])]}).encode()

    portal["jellyfin_request"] = request
    portal["jellyfin_playback_user"] = lambda: (user, "Fixture")

    class Response:
        def __init__(self, query):
            self.path = "/api/jellyfin/library?" + urlencode(query)

        def send_bytes(self, status, payload, _):
            assert status == 200, payload
            self.body = json.loads(payload)

    def get(**query):
        response = Response({"filter": "tv", "sort": "title", **query})
        handler(response)
        return response.body

    result = get(genre="Drama", rating="TV-14", limit=1)
    assert result["tv_filters"] == {
        "genres": ["Animation", "Drama", "History"], "ratings": ["TV-14", "TV-MA"],
    }
    assert [item["name"] for item in result["items"]] == ["John Adams"]
    assert result["has_more"] and result["next_index"] == 1
    assert [call["StartIndex"] for call in calls] == ["0", "300"]
    result = get(genre="Drama", rating="TV-14", limit=1, start_index=1)
    assert [item["name"] for item in result["items"]] == ["River Town"]
    assert not result["has_more"] and len(calls) == 2
    assert get(genre="Drama", rating="TV-14", search="Kino")["items"] == []
    assert [item["name"] for item in get(genre="Animation", search="Kino")["items"]] == ["Kino's Journey"]
    assert [item["name"] for item in get(genre="History", rating="__unrated__")["items"]] == ["Quiet Town"]
    result = get(genre="Drama", rating="TV-14", sort="year")
    assert [item["name"] for item in result["items"]] == ["River Town", "John Adams"]
    assert calls[-1]["SortOrder"] == "Descending,Ascending"
    result = get(filter="movies")
    assert "tv_filters" not in result


if __name__ == "__main__":
    test_catalog(Path(sys.argv[1]))
    print("TV catalog route passed complete choices, exact ratings, combined search, and pagination.")
