from pathlib import Path
HERE = Path(__file__).resolve().parent


def change(text, old, new):
    if text.count(old) != 1:
        raise ValueError('Incompatible routing source near ' + old[:65])
    return text.replace(old, new, 1)


def review_service(text):
    if 'def disc_partition(' in text:
        return text
    shared = (HERE / 'partition.py').read_text('utf8').split('def verify_disc_tracks')[0]
    text = change(text, 'def review_file_hints(', shared + '\ndef review_file_hints(')
    return change(text, '    return hints\n', '''    if mapped:
        structure = optical_media_manifest(item.path).get("pcga_disc_structure") or {}
        roles = disc_partition(structure, mapped, tracks)
        for hint in hints:
            key = hint["file"]
            if key not in tracks or key in mapped:
                continue
            role = roles.get(key, {}).get("role", "Unresolved")
            if key in roles:
                tracks[key]["duration_seconds"] = round(roles[key]["seconds"])
            hint.update(label=role, reason={"Extra": "Short disc title", "Play-all": "Matches combined episode runtime",
                                          "Unresolved": "Verify before routing"}[role])
    return hints
''')


def ui(html):
    if 'function reviewRoutingPlan(' in html:
        return html
    start = html.index('<div class="review-block"><h3>Suggested file types</h3>')
    end = html.index('<form id="review-route-form">', start)
    html = html[:start] + '<div class="review-block"><h3>Routing plan</h3>${reviewRoutingPlan(x)}' + html[end:]
    html = change(html, 'function renderReviewDetail(x)', (HERE / 'routing.js').read_text('utf8') + '\nfunction renderReviewDetail(x)')
    html = change(html, "const kind=reviewDefaultKind(x),files=", "const fixed=x.episode_plan?.mode==='discdb',kind=reviewDefaultKind(x),files=")
    for label in ('Season','Starting episode','Episode title'):
        html = change(html, 'data-review-for="tv">'+label+'<input', 'data-review-for="${fixed?\'manual-only\':\'tv\'}">'+label+'<input')
    html = change(html, 'id="review-episode-title" value="${esc(x.episode_title', 'id="review-episode-title" value="${fixed?\'\':esc(x.episode_title')
    return html.replace('</head>', '''<style>
.disc-routing{padding:0;list-style:none;container-type:inline-size}
.disc-routing li{display:grid;grid-template-columns:minmax(9rem,1fr) minmax(0,2fr) minmax(7rem,1fr);align-items:center;gap:12px;padding:12px 0;border-bottom:1px solid var(--line);overflow-wrap:anywhere}
.disc-routing small{display:block;color:var(--muted);margin-top:4px}
.disc-routing strong{color:var(--accent);margin-right:6px}
.disc-routing summary{cursor:pointer;min-height:44px;display:flex;align-items:center;text-decoration:underline}
.disc-routing video{width:100%}
.disc-routing div:has(>details[open]){grid-column:1/-1}
.disc-tools{gap:8px;flex-wrap:wrap;align-items:center}
.disc-tools input[type=number]{width:60px}
.disc-tools select{max-width:100%}
@container(max-width:650px){.disc-routing li{grid-template-columns:1fr;gap:4px}}
</style></head>''', 1)


def publisher(text):
    if 'def verify_disc_tracks(' in text:
        return text
    shared = (HERE / 'partition.py').read_text('utf8')
    text = change(text, 'def decision_for(', shared + '\n\ndef decision_for(')
    text = change(text, '    if not re.fullmatch(r"[a-f0-9]{64}", fingerprint or ""):\n        return',
                  '''    import hashlib
    fingerprint = hashlib.sha256(str(item.resolve()).encode()).hexdigest()''')
    text = change(text, '    for spec in plan["sources"]:\n        relative = spec["path"]',
                  '''    for relative in sorted(set(plan.get("tracks", {})) | {s["path"] for s in plan["sources"]}):''')
    text = change(text, '            sources = snapshot(item, plan)', '''            roles = verify_disc_tracks(item, media, plan, classifier["VIDEO_EXTS"])
            if roles:
                plan["tracks"] = roles
            sources = snapshot(item, plan)''')
    text = change(text, '        season.mkdir(parents=True, exist_ok=True)', '''        extras = series / "extras"
        links = []
        if plan.get("tracks"):
            current = {p.relative_to(item).as_posix() for p in item.rglob("*")
                       if p.suffix.lower() in classifier["VIDEO_EXTS"]}
            if current != set(plan["tracks"]):
                raise ValueError("Disc contents changed during verification")
            if extras.is_symlink() or (extras.exists() and not extras.is_dir()):
                raise ValueError("Invalid series extras directory")
            for key, row in plan["tracks"].items():
                if row["role"] != "Extra":
                    continue
                source = item / key
                target = extras / source.name
                if (target.is_symlink() or (target.exists() and not target.samefile(source))
                        or any(t.name.casefold() == target.name.casefold() for _, t in links)):
                    raise ValueError("Conflicting series extra: " + source.name)
                links.append((source, target))
        season.mkdir(parents=True, exist_ok=True)
        if links:
            extras.mkdir(exist_ok=True)''')
    text = change(text, '        item.rename(original)', '''        for source, target in links:
            if not target.exists():
                os.link(source, target)
        item.rename(original)''')
    return text
