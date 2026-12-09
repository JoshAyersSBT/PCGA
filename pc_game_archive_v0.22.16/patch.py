"""Upgrade PCGA 0.22.15 to 0.22.16 for reliable TV genre and rating filters."""
import ast

FROM_VERSION = "0.22.15"
VERSION = "0.22.16"
MARKER = "library-tv-controls"


def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Unexpected source near {old[:75]}")
    return source.replace(old, new, 1)


def replace_assignment(source, name, transform):
    nodes = [
        node for node in ast.parse(source).body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)
    ]
    if len(nodes) != 1:
        raise ValueError(f"Expected one {name} assignment")
    node = nodes[0]
    value = ast.literal_eval(node.value)
    updated = transform(value)
    if updated == value:
        return source
    lines = source.splitlines(keepends=True)
    lines[node.lineno - 1:node.end_lineno] = [f"{name} = {updated!r}\n"]
    return "".join(lines)


def bump(value):
    if value not in (FROM_VERSION, VERSION):
        raise ValueError(f"Expected PCGA {FROM_VERSION}, found {value}")
    return VERSION


def control(source):
    return replace_assignment(source, "VERSION", bump)


def update_html(html):
    if f"PORTAL_BUILD_VERSION='{VERSION}'" in html and f'id="cc-system-version">{VERSION}<' in html:
        return html
    html = once(html, f"PORTAL_BUILD_VERSION='{FROM_VERSION}'", f"PORTAL_BUILD_VERSION='{VERSION}'")
    return once(html, f'id="cc-system-version">{FROM_VERSION}<', f'id="cc-system-version">{VERSION}<')


def update_catalog(source):
    start = source.index("def jellyfin_tv_filters(")
    end = source.index("def jellyfin_library_items(", start)
    source = once(source, source[start:end], "")
    source = once(source, '    tv_params = {}\n    tv_order = {', '    tv_order = {')
    source = once(source, '''    if tv_browse:
        limit = min(limit, 299)  # Leave one result for the existing next-page check.
        genre = genre[:160]
        rating = rating[:160]
        if genre.strip() and "|" not in genre:
            tv_params["Genres"] = genre
        if rating == "__unrated__":
            tv_params["HasOfficialRating"] = "false"
        elif rating.strip() and "|" not in rating:
            tv_params["OfficialRatings"] = rating
''', "")
    source = once(source, '''        if tv_browse:
            params.update(tv_params)
            params["Fields"] += ",Genres"
            if not search:
                params["SortBy"], params["SortOrder"] = tv_order.get(
                    tv_sort, ("DateCreated,SortName", "Descending,Ascending"))
''', '''        if tv_browse:
            params["Fields"] = "Genres,PrimaryImageItemId"
            params["EnableTotalRecordCount"] = "false"
''')
    source = once(source, '''        if tv_browse:
            scope += ":tv:" + urlencode(tv_params)
''', "")
    source = once(source, '''    include_types = type_map.get(media_filter, "Movie,Series,Video,MusicVideo,Trailer")
    if search:
''', '''    include_types = type_map.get(media_filter, "Movie,Series,Video,MusicVideo,Trailer")
    if tv_browse:
        # Read actual item metadata. Jellyfin's separate filter endpoint can
        # return empty options for the root library, and OfficialRatings can
        # match values other than the displayed rating.
        sort_by, sort_order = tv_order.get(tv_sort, ("DateCreated,SortName", "Descending,Ascending"))
        if search:
            sort_by, sort_order = "SortName", "Ascending"

        def load_tv_catalog():
            rows = []
            page_size = 300
            for offset in range(0, 2147483647, page_size):
                page = query_items("Series", page_size, sort_by=sort_by, sort_order=sort_order,
                                   parent_id=parent_id, start=offset)
                rows.extend(page)
                if len(page) < page_size:
                    break
            return rows

        cache_key = f"jellyfin:tv-catalog:{user_id}:{parent_id}:{sort_by}:{sort_order}"
        catalog = _search_cached(cache_key, 30.0, load_tv_catalog)
        genre_key = genre.strip().casefold()
        rating_key = rating.strip().casefold()
        ranked = [
            item for item in catalog
            if (not genre_key or any(label.strip().casefold() == genre_key for label in item["genres"]))
            and (not rating_key or item["rating"].strip().casefold() ==
                 ("" if rating_key == "__unrated__" else rating_key))
        ]
        if search:
            ranked = _fuzzy_rank(ranked, search, lambda item: f"{item['name']} {item['subtitle']}")
        out = ranked[start_index:start_index + limit]
        more = len(ranked) > start_index + limit
    elif search:
''')
    return once(source, '''    if tv_browse and start_index == 0:
        try:
            result["tv_filters"] = jellyfin_tv_filters(user_id, parent_id)
        except (OSError, RuntimeError, ValueError):
            result["tv_filters"] = None
''', '''    if tv_browse and start_index == 0:
        genres = {}
        ratings = {}
        for item in catalog:
            for label in item["genres"]:
                if label.strip():
                    genres.setdefault(label.strip().casefold(), label.strip())
            label = item["rating"].strip()
            if label:
                ratings.setdefault(label.casefold(), label)
        result["tv_filters"] = {
            "genres": [genres[key] for key in sorted(genres)],
            "ratings": [ratings[key] for key in sorted(ratings)],
        }
''')


def portal(source):
    versioned = replace_assignment(control(source), "INDEX_HTML", update_html)
    updated = update_catalog(versioned) if "def jellyfin_tv_filters(" in versioned else versioned
    if 'cache_key = f"jellyfin:tv-catalog:' not in updated:
        raise ValueError("TV catalog filtering code was not found")
    compile(updated, "pcga-status", "exec")
    return updated
