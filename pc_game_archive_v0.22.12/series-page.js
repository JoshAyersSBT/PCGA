async function fetchJellyfinTitleDetails(id) {
  const response = await fetch('/api/jellyfin/title-details?' + new URLSearchParams({id}), {cache:'no-store'});
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Error(data.detail || data.error || 'Title details unavailable');
  return data;
}

function librarySeriesIntro(series, details = {}) {
  const name = details.name || series.name || 'TV Series';
  const year = details.year || series.year || String(series.subtitle || '').match(/\b(?:19|20)\d{2}\b/)?.[0];
  const metadata = [year, details.rating, ...(details.genres || []).slice(0, 3)].filter(Boolean);
  const artwork = artStack(details.art_url || series.art_url, fallbackMarkup('series', series), 'library-series-poster', name);
  const overview = details.overview || series.overview;
  return `${artwork}<div class="library-series-copy">
    <h1 class="library-detail-title">${esc(name)}</h1>
    ${metadata.length ? `<p class="library-detail-meta">${esc(metadata.join(' · '))}</p>` : ''}
    ${overview ? `<p class="library-detail-summary">${esc(overview)}</p>` : ''}
    ${details.cast?.length ? `<p class="library-detail-people">Cast: ${esc(details.cast.join(', '))}</p>` : ''}
  </div>`;
}

async function loadLibrarySeriesIntro(series, page) {
  const intro = page.querySelector('.library-series-intro');
  try {
    const details = await fetchJellyfinTitleDetails(series.id);
    if (page.isConnected) intro.innerHTML = librarySeriesIntro(series, details);
  } catch (_) {
    // The library card still provides the series summary when details are unavailable.
  } finally {
    intro.removeAttribute('data-loading');
  }
}

function renderLibrarySeriesEpisodes(page, search = librarySearch) {
  librarySearch = search.trim();
  const input = page.querySelector('#library-series-search-input');
  input.defaultValue = librarySearch;
  const list = page.querySelector('.library-episode-list');
  if (list.getAttribute('aria-busy') === 'true') return;
  const query = librarySearch.toLowerCase();
  libraryItems = libraryEpisodes.filter(episode =>
    !query || `${episode.name || ''} ${episode.subtitle || ''} ${episode.overview || ''}`.toLowerCase().includes(query));
  const empty = query ? 'No episodes match this search.' : 'No episodes are available for this season.';
  list.innerHTML = libraryItems.length ? libraryItems.map(seriesEpisodeMarkup).join('') : `<p class="library-empty">${empty}</p>`;
  page.querySelector('.library-series-limit').hidden = list.dataset.truncated !== 'true';
}

async function loadJellyfinSeriesGuide(series, page, seasonId = '') {
  const generation = ++libraryGuideSequence;
  const list = page.querySelector('.library-episode-list');
  const form = page.querySelector('#library-series-search-form');
  const next = page.querySelector('#library-series-next');
  const loading = state => list.setAttribute('aria-busy', String(state));
  const active = () => generation === libraryGuideSequence && page.isConnected;
  const params = new URLSearchParams({series_id:series.id});
  if (seasonId) params.set('season_id', seasonId);
  list.dataset.requestedSeason = seasonId;
  loading(true);
  libraryItems = [];
  libraryNextUp = null;
  next.hidden = true;
  form.hidden = true;
  page.querySelector('.library-series-limit').hidden = true;
  list.innerHTML = '<p class="library-empty" role="status">Loading episodes…</p>';
  try {
    const response = await fetch('/api/jellyfin/series-guide?' + params, {cache:'no-store'});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw Error(data.detail || data.error || 'Series guide unavailable');
    if (!active()) return;
    librarySeasonId = data.season_id || '';
    librarySeasons = data.seasons || [];
    libraryEpisodes = data.episodes || [];
    libraryNextUp = data.next_up || null;
    const select = page.querySelector('#library-season-select');
    select.innerHTML = librarySeasons.map(season =>
      `<option value="${esc(season.id)}"${season.id === librarySeasonId ? ' selected' : ''}>${esc(season.name)}</option>`).join('');
    page.querySelector('.library-series-season-picker').hidden = librarySeasons.length < 2;
    const label = page.querySelector('.library-series-season-label');
    label.textContent = librarySeasons.length === 1 ? librarySeasons[0].name : '';
    label.hidden = !label.textContent;
    if (libraryNextUp) {
      next.textContent = `Next up: ${[libraryNextUp.subtitle, libraryNextUp.name].filter(Boolean).join(' · ')}`;
      next.hidden = false;
    }
    form.hidden = !libraryEpisodes.length;
    list.dataset.truncated = String(!!data.truncated);
    loading(false);
    renderLibrarySeriesEpisodes(page);
  } catch (_) {
    if (!active()) return;
    loading(false);
    libraryEpisodes = [];
    list.innerHTML = '<div class="library-empty"><p>Episodes are unavailable right now.</p><button class="library-detail-action tv-focus" data-series-retry type="button">Retry episodes</button></div>';
  }
}

function openJellyfinSeriesPage(series) {
  librarySaveView();
  libraryDetailItem = series;
  librarySeries = series;
  libraryCurrentView = 'series';
  librarySeasonId = '';
  librarySeasons = [];
  libraryEpisodes = [];
  librarySearch = '';
  libraryHasMore = false;
  libraryNextIndex = 0;
  const panel = document.getElementById('library-panel');
  panel.innerHTML = `<div class="library-detail library-series-page">
    <nav class="library-series-nav" aria-label="Series navigation">
      <button class="library-detail-action tv-focus" data-library-back type="button">← Back to library</button>
      <button class="library-close tv-focus" data-library-close type="button" aria-label="Close">×</button>
    </nav>
    <div class="library-series-content">
      <div class="library-series-intro" data-loading>${librarySeriesIntro(series)}</div>
      <section class="library-series-episodes" aria-labelledby="library-series-episodes-heading">
        <div class="library-series-toolbar">
          <div class="library-series-heading">
            <h2 id="library-series-episodes-heading">Episodes</h2>
            <span class="library-series-season-label" hidden></span>
            <label class="library-series-season-picker" hidden>Season
              <select id="library-season-select" class="library-season-select tv-focus" aria-label="Choose season"></select>
            </label>
          </div>
          <form class="library-series-search" id="library-series-search-form" hidden>
            <input class="tv-focus" id="library-series-search-input" type="search" placeholder="Find an episode" aria-label="Search episodes in this season" autocomplete="off">
            <button class="library-detail-action tv-focus" type="submit">Search</button>
          </form>
          <button id="library-series-next" class="library-detail-action primary tv-focus" data-series-next-up type="button" hidden></button>
        </div>
        <div class="library-episode-list" aria-live="polite" aria-busy="true"></div>
        <p class="library-sub library-series-limit" hidden>Showing the first 500 episodes in this season.</p>
      </section>
      <section class="library-extras" aria-labelledby="library-extras-heading" hidden data-loading>
        <h2 id="library-extras-heading">Bonus features</h2>
        <div id="library-extras-list" class="library-extras-list" aria-live="polite"></div>
      </section>
    </div>
  </div>`;
  const page = panel.querySelector('.library-series-page');
  page.querySelector('[data-library-back]').focus({preventScroll:true});
  loadLibrarySeriesIntro(series, page);
  loadJellyfinSeriesGuide(series, page);
  loadJellyfinExtras(series.id);
}

function resumeJellyfinSeriesPage(panel) {
  const page = panel.querySelector('.library-series-page');
  if (!page || !librarySeries) return;
  const list = page.querySelector('.library-episode-list');
  if (page.querySelector('.library-series-intro[data-loading]')) loadLibrarySeriesIntro(librarySeries, page);
  if (list.getAttribute('aria-busy') === 'true') loadJellyfinSeriesGuide(librarySeries, page, list.dataset.requestedSeason || '');
  if (page.querySelector('.library-extras[data-loading]')) loadJellyfinExtras(librarySeries.id);
}
