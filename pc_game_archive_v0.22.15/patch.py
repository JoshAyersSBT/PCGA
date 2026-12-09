"""Upgrade PCGA 0.22.14 to 0.22.15 for TV library browsing."""
import ast
from pathlib import Path

FROM_VERSION = "0.22.14"
VERSION = "0.22.15"
MARKER = "library-tv-controls"
HERE = Path(__file__).resolve().parent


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


def portal_api(source):
    declaration = 'def jellyfin_library_items(search: str = "", media_filter: str = "all", limit: int = 48, parent_id: str = "", start_index: int = 0) -> dict:'
    source = once(source, declaration, '''def jellyfin_tv_filters(user_id: str, parent_id: str) -> dict:
    """Get the genre and content rating choices for the same catalog as the grid."""
    def load():
        params = {"UserId": user_id, "IncludeItemTypes": "Series"}
        if parent_id:
            params["ParentId"] = parent_id
        status, _, raw = jellyfin_request("/Items/Filters?" + urlencode(params), timeout=4.0)
        if not 200 <= status < 300:
            raise RuntimeError(f"Jellyfin library filters returned HTTP {status}")
        data = json.loads(raw.decode("utf-8"))
        return {
            name: sorted({value for value in data.get(field) or []
                          if isinstance(value, str) and value.strip() and "|" not in value},
                         key=str.casefold)
            for name, field in (("genres", "Genres"), ("ratings", "OfficialRatings"))
        }

    return _search_cached(f"jellyfin:tv-filters:{user_id}:{parent_id}", 60.0, load)


def jellyfin_library_items(search: str = "", media_filter: str = "all", limit: int = 48,
                           parent_id: str = "", start_index: int = 0, *,
                           tv_sort: str = "", genre: str = "", rating: str = "") -> dict:''')
    source = once(source, '''    start_index = max(0, min(10000, int(start_index or 0)))
    media_filter = str(media_filter or "all").strip().lower()
''', '''    media_filter = str(media_filter or "all").strip().lower()
    tv_browse = media_filter == "tv" and bool(tv_sort or genre or rating)
    start_index = max(0, min(2147483647 if tv_browse else 10000, int(start_index or 0)))
''')
    source = once(source, '    type_map = {\n        "movies": "Movie",\n', '''
    tv_params = {}
    tv_order = {
        "title": ("SortName", "Ascending"),
        "year": ("ProductionYear,SortName", "Descending,Ascending"),
        "rating": ("OfficialRating,SortName", "Ascending"),
    }
    if tv_browse:
        limit = min(limit, 299)  # Leave one result for the existing next-page check.
        genre = genre[:160]
        rating = rating[:160]
        if genre.strip() and "|" not in genre:
            tv_params["Genres"] = genre
        if rating == "__unrated__":
            tv_params["HasOfficialRating"] = "false"
        elif rating.strip() and "|" not in rating:
            tv_params["OfficialRatings"] = rating
    type_map = {
        "movies": "Movie",
''')
    source = once(source, '            "subtitle": " • ".join(meta),\n', '''            "subtitle": " • ".join(meta),
            **({"year": item.get("ProductionYear"),
                "rating": item.get("OfficialRating") or "",
                "genres": item.get("Genres") or []} if tv_browse else {}),
''')
    source = once(source, '        if term:\n            params["SearchTerm"] = term\n        if parent_id and valid_jellyfin_id(parent_id):', '''        if tv_browse:
            params.update(tv_params)
            params["Fields"] += ",Genres"
            if not search:
                params["SortBy"], params["SortOrder"] = tv_order.get(
                    tv_sort, ("DateCreated,SortName", "Descending,Ascending"))
        if term:
            params["SearchTerm"] = term
        if parent_id and valid_jellyfin_id(parent_id):''')
    source = once(source, '        exact_key=f"jellyfin:library:{user_id}:{include_types}:{parent_id or \'-\'}:q:{_search_norm(search)}"', '''        scope = f"jellyfin:library:{user_id}:{include_types}:{parent_id or '-'}"
        if tv_browse:
            scope += ":tv:" + urlencode(tv_params)
        exact_key = f"{scope}:q:{_search_norm(search)}"''')
    source = once(source, 'f"jellyfin:library:{user_id}:{include_types}:{parent_id or \'-\'}:all",45.0,', 'f"{scope}:all",45.0,')
    source = once(source, '    return {"available": True, "user_id": user_id, "user_name": user_name, "filter": media_filter, "search": search, "parent_id": parent_id or None, "items": out, "sections": [], "start_index": start_index, "has_more": more, "next_index": start_index + len(out)}', '''    result = {"available": True, "user_id": user_id, "user_name": user_name, "filter": media_filter, "search": search, "parent_id": parent_id or None, "items": out, "sections": [], "start_index": start_index, "has_more": more, "next_index": start_index + len(out)}
    if tv_browse and start_index == 0:
        try:
            result["tv_filters"] = jellyfin_tv_filters(user_id, parent_id)
        except (OSError, RuntimeError, ValueError):
            result["tv_filters"] = None
    return result''')
    return once(source, '                result = jellyfin_library_items(search, media_filter, limit, parent_id, int((query.get("start_index") or ["0"])[0]))', '''                result = jellyfin_library_items(
                    search, media_filter, limit, parent_id, int((query.get("start_index") or ["0"])[0]),
                    tv_sort=(query.get("sort") or [""])[0][:24],
                    genre=(query.get("genre") or [""])[0][:160],
                    rating=(query.get("rating") or [""])[0][:160],
                )''')


def update_html(html):
    if MARKER in html:
        if f"PORTAL_BUILD_VERSION='{VERSION}'" not in html:
            raise ValueError("TV library markup belongs to another portal version")
        return html
    html = once(html, f"PORTAL_BUILD_VERSION='{FROM_VERSION}'", f"PORTAL_BUILD_VERSION='{VERSION}'")
    html = once(html, f'id="cc-system-version">{FROM_VERSION}<', f'id="cc-system-version">{VERSION}<')
    # The current implementations are each on one line in the embedded template.
    def replace_function(html, name, replacement):
        matches = [line for line in html.splitlines() if line.startswith(
            (f"function {name}(", f"async function {name}("))]
        if len(matches) != 1:
            raise ValueError(f"Expected one browser function {name}")
        return once(html, matches[0] + "\n", replacement + "\n")

    sections = (HERE / "tv-library.js").read_text(encoding="utf-8").rstrip().split("\n// Replace: ")
    html = once(html, "let libraryItems=[];", sections[0] + "\nlet libraryItems=[];")
    html = once(html, "let libraryLoadingMore=false;", "")
    for section in sections[1:]:
        name, body = section.split("\n", 1)
        html = replace_function(html, name, body)
    start = "const more=libraryHasMore?'<div class=\"library-load-wrap\">"
    begin = html.index(start, html.index("function renderJellyfinLibrary("))
    end = html.index(";panel.innerHTML=", begin)
    html = once(html, html[begin:end], """const tv=filter==='tv';const content=overview?renderLibraryOverview(data):`<div class="library-grid${tv?' library-tv-grid':''}">${libraryGridContents()}</div>`""")
    html = once(html, 'placeholder="Find a movie, series, or video" aria-label="Search your media"',
                '''placeholder="${tv?'Find a TV series':'Find a movie, series, or video'}" aria-label="${tv?'Search TV series':'Search your media'}"''')
    html = once(html, "${libraryFilterButton('videos','Other Video')}</div>${content}`}",
                "${libraryFilterButton('videos','Other Video')}</div>${tv?renderLibraryTvControls():''}${content}`}")
    html = once(html, "document.getElementById('library-search-input')?.value||librarySearch,filter.dataset.libraryFilter",
                "document.getElementById('library-search-input')?.value??librarySearch,filter.dataset.libraryFilter")
    html = once(html, "function closeJellyfinLibrary(){++libraryGuideSequence;",
                "function closeJellyfinLibrary(){++libraryRequestGeneration;++libraryGuideSequence;")
    html = once(html, "panel.innerHTML=state.html;libraryItems=state.items;",
                "panel.innerHTML=state.html;resetLibraryLoadButton(panel);libraryItems=state.items;")
    html = once(html, "libraryExtras=state.extras||[];++libraryExtrasSequence;",
                """libraryExtras=state.extras||[];
if(panel.querySelector('.library-tv-controls')){
  panel.querySelector('#library-search-input').value=librarySearch;
  syncLibraryTvControls(panel);
}
++libraryExtrasSequence;""")
    html = once(html, "const input=e.target,q=input.value,filter=libraryFilter,seq=++searchSeq;",
                "const input=e.target,q=input.value,filter=libraryFilter,seq=++searchSeq,generation=libraryRequestGeneration;")
    html = once(html, "searchTimer=setTimeout(async()=>{try{const data=await fetchJellyfinLibrary(q,filter);",
                """searchTimer=setTimeout(async()=>{if(generation!==libraryRequestGeneration||document.getElementById('library-search-input')!==input)return;if(filter==='tv'){openJellyfinLibrary(q,filter);return}try{const data=await fetchJellyfinLibrary(q,filter);""")
    html = once(html, "if(seq!==searchSeq||filter!==libraryFilter||document.getElementById('library-search-input')!==input",
                "if(seq!==searchSeq||generation!==libraryRequestGeneration||filter!==libraryFilter||document.getElementById('library-search-input')!==input")
    html = once(html, "selectCard(panel.querySelector('[data-library-index]'))}",
                "const first=panel.querySelector('[data-library-index]');info.hidden=!first;selectCard(first)}")
    css = (HERE / "tv-library.css").read_text(encoding="utf-8").rstrip()
    return once(html, '</head>\n<body', f'<style>\n{css}\n</style>\n</head>\n<body')


def portal(source):
    html_patched = "def jellyfin_tv_filters(" in source
    versioned = control(source)
    updated = replace_assignment(versioned, "INDEX_HTML", update_html)
    if not html_patched:
        updated = portal_api(updated)
    compile(updated, "pcga-status", "exec")
    return updated
