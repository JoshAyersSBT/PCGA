"""Exercise the patched portal route against a Jellyfin fixture."""
import json
import runpy
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit


def test_portal(server_path):
    portal = runpy.run_path(str(server_path))
    handler = portal["Handler"].do_GET
    env = handler.__globals__
    calls = []
    series = [
        {"Id": f"{index:032x}", "Type": "Series", "Name": name, "Genres": genres,
         "OfficialRating": rating, "ProductionYear": year}
        for index, (name, genres, rating, year) in enumerate([
            ("John Adams", ["Drama", "History"], "TV-14", 2008),
            ("Kino's Journey", ["Animation"], "TV-MA", 2017),
            ("District One", ["Drama"], "TV-14", 2020),
            ("District Two", ["Drama"], "TV-MA", 2022),
            ("Quiet Town", ["History"], None, 2019),
        ], start=1)
    ]
    user = "a" * 32
    parent = "b" * 32
    fail_facets = False

    def request(path, **_):
        url = urlsplit(path)
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        calls.append((url.path, query))
        if url.path == "/Items/Filters":
            assert query["UserId"] == user
            assert query["IncludeItemTypes"] == "Series"
            if fail_facets:
                return 503, {}, b"{}"
            return 200, {}, json.dumps({
                "Genres": ["History", "Drama", "Animation", "Drama", "", "invalid|value"],
                "OfficialRatings": ["TV-MA", None, "TV-14"],
            }).encode()
        assert url.path == f"/Users/{user}/Items"
        rows = [item for item in series if item["Type"] == query["IncludeItemTypes"]]
        if query.get("Genres"):
            rows = [item for item in rows if query["Genres"] in item["Genres"]]
        if query.get("OfficialRatings"):
            rows = [item for item in rows if query["OfficialRatings"] == item["OfficialRating"]]
        if query.get("HasOfficialRating") == "false":
            rows = [item for item in rows if not item["OfficialRating"]]
        if query.get("SearchTerm"):
            rows = [item for item in rows if query["SearchTerm"].lower() in item["Name"].lower()]
        order = query["SortBy"]
        if order == "SortName":
            rows.sort(key=lambda item: item["Name"])
        if order == "OfficialRating,SortName":
            rows.sort(key=lambda item: (item["OfficialRating"] or "", item["Name"]))
        if order == "ProductionYear,SortName":
            rows.sort(key=lambda item: (-item["ProductionYear"], item["Name"]))
        start = int(query["StartIndex"])
        stop = start + int(query["Limit"])
        return 200, {}, json.dumps({"Items": rows[start:stop]}).encode()

    env["jellyfin_playback_user"] = lambda: (user, "Fixture user")
    env["jellyfin_request"] = request

    class Response:
        def __init__(self, query):
            self.path = "/api/jellyfin/library?" + urlencode(query)
            self.status = None
            self.body = None

        def send_bytes(self, status, payload, content_type):
            assert content_type.startswith("application/json")
            self.status = status
            self.body = json.loads(payload)

    def get(**params):
        response = Response(params)
        handler(response)
        assert response.status == 200, response.body
        return response.body

    result = get(filter="tv", sort="title", genre="Drama", rating="TV-14", limit=1, parent_id=parent)
    assert result["items"][0]["name"] == "District One"
    assert result["items"][0]["genres"] == ["Drama"]
    assert result["items"][0]["rating"] == "TV-14"
    assert result["items"][0]["year"] == 2020
    assert result["tv_filters"] == {
        "genres": ["Animation", "Drama", "History"], "ratings": ["TV-14", "TV-MA"]
    }
    assert result["has_more"] and result["next_index"] == 1
    assert calls[0][1]["Genres"] == "Drama" and calls[0][1]["OfficialRatings"] == "TV-14"
    assert calls[0][1]["ParentId"] == calls[1][1]["ParentId"] == parent

    result = get(filter="tv", sort="title", genre="Drama", rating="TV-14", limit=1, start_index=1, parent_id=parent)
    assert result["items"][0]["name"] == "John Adams"
    assert not result["has_more"] and "tv_filters" not in result
    assert calls[-1][1]["StartIndex"] == "1"

    result = get(filter="tv", sort="year", genre="Drama")
    assert [item["name"] for item in result["items"]] == ["District Two", "District One", "John Adams"]
    assert calls[-2][1]["SortOrder"] == "Descending,Ascending"
    result = get(filter="tv", sort="rating", rating="__unrated__")
    assert [item["name"] for item in result["items"]] == ["Quiet Town"]
    assert calls[-1][1]["SortBy"] == "OfficialRating,SortName"
    assert calls[-1][1]["HasOfficialRating"] == "false"

    for rating, expected in [("TV-14", "District One"), ("TV-MA", "District Two")]:
        result = get(filter="tv", sort="recent", search="District", genre="Drama", rating=rating)
        assert [item["name"] for item in result["items"]] == [expected]
    assert get(filter="tv", sort="title", genre="Animation", rating="TV-14")["items"] == []

    # Metadata failure should still return titles. Movie and legacy TV clients keep their existing query.
    fail_facets = True
    env["_SEARCH_CACHE"].clear()
    result = get(filter="tv", sort="recent")
    assert result["tv_filters"] is None and len(result["items"]) == len(series)
    calls.clear()
    get(filter="movies", sort="rating", genre="Drama")
    assert len(calls) == 1 and "Genres" not in calls[0][1]
    result = get(filter="tv")
    assert "genres" not in result["items"][0] and "tv_filters" not in result


if __name__ == "__main__":
    test_portal(Path(sys.argv[1]))
    print("TV catalog route passed filtered pagination, sort order, search cache isolation, and metadata fallback.")
