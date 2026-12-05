"""Integrate the combined series page into the PCGA 0.22.11 portal."""
import ast
import re
from pathlib import Path


HERE = Path(__file__).resolve().parent
FROM_VERSION = "0.22.11"
VERSION = "0.22.12"
MARKER = "function openJellyfinSeriesPage(series)"


def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Unexpected portal source near {old[:65]}")
    return source.replace(old, new, 1)


def section(source, start, end, replacement):
    if source.count(start) != 1:
        raise ValueError(f"Unexpected portal source near {start}")
    left = source.index(start)
    right = source.index(end, left + len(start))
    return source[:left] + replacement + source[right:]


def assignment(source, name, transform):
    nodes = [node for node in ast.parse(source).body if isinstance(node, ast.Assign)
             and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)]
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
    source = assignment(source, "VERSION", bump)
    compile(source, "pcga-control", "exec")
    return source


EXTRAS = '''async function loadJellyfinExtras(itemId) {
  const generation = ++libraryExtrasSequence;
  const view = libraryCurrentView;
  const target = document.getElementById('library-extras-list');
  libraryExtras = [];
  if (!target) return;
  const section = target.closest('section');
  const active = () => generation === libraryExtrasSequence && target.isConnected &&
    libraryDetailItem?.id === itemId && libraryCurrentView === view;
  if (view !== 'series') target.textContent = 'Loading bonus features…';
  try {
    const response = await fetch('/api/jellyfin/title-extras?' + new URLSearchParams({id:itemId}), {cache:'no-store'});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw Error(data.detail || data.error || 'Bonus features unavailable');
    if (!active()) return;
    libraryExtras = Array.isArray(data.items) ? data.items : [];
    if (view === 'series') section.hidden = !libraryExtras.length;
    if (!section.hidden) target.innerHTML = libraryExtrasMarkup(data);
  } catch (_) {
    if (!active() || view === 'series') return;
    target.textContent = 'Bonus features are unavailable right now. You can still watch the main title.';
  } finally {
    if (active()) section.removeAttribute('data-loading');
  }
}
'''


HANDLERS = '''document.addEventListener('change', event => {
  if (event.target?.id !== 'library-season-select' || libraryCurrentView !== 'series') return;
  librarySearch = '';
  const page = event.target.closest('.library-series-page');
  page.querySelector('#library-series-search-input').value = '';
  loadJellyfinSeriesGuide(librarySeries, page, event.target.value);
});
document.addEventListener('submit', event => {
  if (event.target?.id === 'library-series-search-form') {
    event.preventDefault();
    const page = event.target.closest('.library-series-page');
    renderLibrarySeriesEpisodes(page, page.querySelector('#library-series-search-input').value);
  } else if (event.target?.id === 'library-search-form') {
    event.preventDefault();
    openJellyfinLibrary(document.getElementById('library-search-input')?.value || '', libraryFilter);
  }
});
'''


def playback_html(html):
    if MARKER in html:
        if f"PORTAL_BUILD_VERSION='{VERSION}'" not in html:
            raise ValueError("Series page has an unexpected version")
        return html
    html = once(html, f"PORTAL_BUILD_VERSION='{FROM_VERSION}'", f"PORTAL_BUILD_VERSION='{VERSION}'")
    html = once(html, f'id="cc-system-version">{FROM_VERSION}<', f'id="cc-system-version">{VERSION}<')
    css = (HERE / "series-page.css").read_text(encoding="utf-8")
    html = once(html, '#library-browser .library-season-toolbar{display:', css + '\n#library-browser .library-season-toolbar{display:')
    html = re.sub(r'#library-browser \.library-(?:season-toolbar(?: label)?|series-next)\{[^{}]*\}', '', html)
    html = section(html, "async function loadJellyfinExtras(itemId)", "function libraryRuntimeText(", EXTRAS)
    series_page = (HERE / "series-page.js").read_text(encoding="utf-8")
    html = section(html, "function renderJellyfinSeries(", "// Episode continuation", series_page + "\n")
    html = once(html, "async function openJellyfinDetail(item){if(!item?.id)return;librarySaveView();",
                "async function openJellyfinDetail(item){if(!item?.id)return;if(String(item.type||'').toLowerCase()==='series'||item.kind==='series'){openJellyfinSeriesPage(item);return}librarySaveView();")
    html = once(html, "let d={};try{const r=await fetch('/api/jellyfin/title-details?'+new URLSearchParams({id:item.id}),{cache:'no-store'});d=await r.json().catch(()=>({}));if(!r.ok)throw Error(d.detail||d.error||'Title details unavailable')}",
                "let d={};try{d=await fetchJellyfinTitleDetails(item.id)}")
    html = once(html, "const isSeries=String(item.type||'').toLowerCase()==='series'||item.kind==='series';", "")
    html = section(html, "const actions=isSeries?", '\x60<button class="library-detail-action primary tv-focus" data-library-play=', "const actions=")
    html = once(html, 'data-library-back type="button">← Back to library</button><div class="library-detail-layout">',
                """data-library-back type="button">← ${libraryPageStack.at(-1)?.view==='series'?'Back to series':'Back to library'}</button><div class="library-detail-layout">""")
    html = once(html, "[data-library-play],[data-library-episodes],.library-detail-back", "[data-library-play],.library-detail-back")
    html = once(html, "libraryExtras=state.extras||[];++libraryExtrasSequence;requestAnimationFrame(",
                "libraryExtras=state.extras||[];++libraryExtrasSequence;++libraryGuideSequence;resumeJellyfinSeriesPage(panel);requestAnimationFrame(")
    html = once(html, "if(e.target.closest('[data-library-episodes]')){e.preventDefault();if(libraryDetailItem)openJellyfinSeries(libraryDetailItem);return}",
                "const seriesRetry=e.target.closest('[data-series-retry]');if(seriesRetry){e.preventDefault();const page=seriesRetry.closest('.library-series-page');page.querySelector('[data-library-back]').focus({preventScroll:true});loadJellyfinSeriesGuide(librarySeries,page,page.querySelector('.library-episode-list').dataset.requestedSeason);return}")
    html = section(html, "document.addEventListener('change',e=>{if(e.target?.id==='library-season-select'",
                   "\n", HANDLERS.rstrip())
    return html


def portal(source):
    source = assignment(control(source), "INDEX_HTML", playback_html)
    compile(source, "status/server.py", "exec")
    return source
