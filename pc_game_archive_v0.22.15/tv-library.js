const libraryTvOptions = {genre:'', rating:'', sort:'recent'};
let libraryTvFilters = null;

function renderLibraryTvControls() {
  return `<div class="library-tv-controls" role="group" aria-label="TV series filters">
    <div class="library-tv-field"><label for="library-tv-genre">Genre</label>
    <select class="tv-focus" id="library-tv-genre" data-group="library-tv-controls">
      <option value="">All genres</option>
    </select></div>
    <div class="library-tv-field"><label for="library-tv-rating">Age rating</label>
    <select class="tv-focus" id="library-tv-rating" data-group="library-tv-controls">
      <option value="">All ratings</option>
    </select></div>
    <div class="library-tv-field"><label for="library-tv-sort">Sort by</label>
    <select class="tv-focus" id="library-tv-sort" data-group="library-tv-controls">
      <option value="recent">Recently added</option>
      <option value="title">Title A–Z</option>
      <option value="year">Newest release year</option>
      <option value="rating">Age rating, lowest first</option>
      <option value="match" hidden>Best match</option>
    </select></div>
    <button class="library-filter tv-focus" data-library-tv-clear data-group="library-tv-controls" type="button">Clear filters</button>
  </div>
  <div class="library-tv-status" role="status"></div>`;
}

function syncLibraryTvControls(panel) {
  for (const [key, values, label] of [
    ['genre', libraryTvFilters?.genres || [], 'All genres'],
    ['rating', libraryTvFilters?.ratings || [], 'All ratings']
  ]) {
    const select = panel.querySelector('#library-tv-' + key);
    const selected = libraryTvOptions[key];
    const choices = values.map(value => [value, value]);
    if (key === 'rating' && libraryTvFilters) choices.push(['__unrated__', 'Unrated']);
    if (selected && !choices.some(([value]) => value === selected)) {
      choices.push([selected, selected === '__unrated__' ? 'Unrated' : selected]);
    }
    const options = JSON.stringify(choices);
    if (select.dataset.choices !== options) {
      select.replaceChildren(new Option(label,''), ...choices.map(([value, text]) => new Option(text,value)));
      select.dataset.choices = options;
    }
    select.value = selected;
    select.disabled = choices.length === 0;
  }
  const sorting = panel.querySelector('#library-tv-sort');
  sorting.disabled = !!librarySearch;
  sorting.options[sorting.options.length - 1].hidden = !librarySearch;
  sorting.value = librarySearch ? 'match' : libraryTvOptions.sort;
  panel.querySelector('[data-library-tv-clear]').disabled = !libraryTvOptions.genre && !libraryTvOptions.rating;
}

function setLibraryTvStatus(panel) {
  let message = `${libraryItems.length}${libraryHasMore ? '+' : ''} series`;
  if (!libraryTvFilters) message += ' · Filter choices unavailable';
  panel.querySelector('.library-tv-status').textContent = message;
}

function libraryLoadMarkup() {
  return libraryHasMore ? '<div class="library-load-wrap"><button class="library-load-more tv-focus" data-library-more type="button">Load more titles</button></div>' : '';
}

function libraryGridContents() {
  if (libraryItems.length) return libraryItems.map((item, index) => libraryCard(item, index)).join('') + libraryLoadMarkup();
  let message = 'No media found.';
  if (libraryFilter === 'tv') {
    message = librarySearch || libraryTvOptions.genre || libraryTvOptions.rating
      ? 'No TV series match.'
      : 'No TV series found.';
  }
  return `<div class="library-empty">${esc(message)}</div>${libraryLoadMarkup()}`;
}

function resetLibraryLoadButton(panel) {
  const button = panel.querySelector('[data-library-more]');
  if (button?.disabled) {
    button.disabled = false;
    button.textContent = 'Load more titles';
  }
}

document.addEventListener('change', event => {
  const control = event.target.closest?.('.library-tv-controls select');
  if (!control) return;
  libraryTvOptions[control.id.slice('library-tv-'.length)] = control.value;
  openJellyfinLibrary(document.getElementById('library-search-input').value, 'tv');
});

document.addEventListener('click', event => {
  const clear = event.target.closest?.('[data-library-tv-clear]');
  if (!clear) return;
  const panel = clear.closest('#library-panel');
  libraryTvOptions.genre = '';
  libraryTvOptions.rating = '';
  const focus = panel.querySelector('.library-tv-controls select:not(:disabled)') || panel.querySelector('#library-search-input');
  focus?.focus({preventScroll:true});
  openJellyfinLibrary(document.getElementById('library-search-input').value, 'tv');
});

// Replace: fetchJellyfinLibrary
async function fetchJellyfinLibrary(search='',filter='all',parentId='',startIndex=0) {
  const query = new URLSearchParams({limit:filter === 'episodes' ? '300' : '60', filter, start_index:String(startIndex)});
  if (search) query.set('search', search);
  if (parentId) query.set('parent_id', parentId);
  if (filter === 'tv') {
    for (const [key, value] of Object.entries(libraryTvOptions)) {
      if (value) query.set(key, value);
    }
  }
  const response = await fetch('/api/jellyfin/library?' + query, {cache:'no-store'});
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Error(data.detail || data.error || response.status);
  return data;
}

// Replace: libraryCard
function libraryCard(item, index, group='library-grid') {
  const resume = Number(item.played_percent) || 0;
  const type = String(item.type || 'video').toLowerCase();
  const typeClass = 'media-' + type.replace(/[^a-z0-9_-]+/g,'-');
  const art = artStack(item.art_url, fallbackMarkup(type, item), 'library-art', item.name || 'Media artwork');
  const tvCard = libraryFilter === 'tv' && type === 'series';
  const meta = tvCard ? [item.year, item.rating].filter(Boolean).join(' · ') : item.subtitle || item.type || '';
  const genres = tvCard ? (item.genres || []).slice(0, 2).join(' · ') : '';
  const tail = type === 'series' ? 'Browse episodes' : fmt(item.runtime_seconds);
  return `<button class="library-item ${typeClass}${tvCard ? ' library-tv-card' : ''} tv-focus" data-group="${group}" data-library-index="${index}" type="button">
    ${art}<span class="library-item-title">${esc(item.name)}</span>
    ${meta ? `<span class="library-item-meta">${esc(meta)}</span>` : ''}
    ${tvCard ? (genres ? `<span class="library-item-meta library-tv-genres">${esc(genres)}</span>` : '')
      : `<span class="library-item-foot"><span>${esc(item.type || 'Video')}</span><span>${esc(tail)}</span></span>`}
    ${resume > 0 && resume < 98 ? `<span class="library-resume" title="Resume ${Math.round(resume)}%"><span style="width:${Math.max(1,Math.min(100,resume))}%"></span></span>` : ''}
  </button>`;
}

// Replace: loadMoreJellyfinLibrary
async function loadMoreJellyfinLibrary() {
  const grid = document.querySelector('#library-panel .library-grid');
  const button = grid?.querySelector('[data-library-more]');
  if (!button || button.disabled || !libraryHasMore || libraryCurrentView !== 'browse') return;
  const generation = libraryRequestGeneration;
  button.disabled = true;
  button.textContent = 'Loading…';
  try {
    const data = await fetchJellyfinLibrary(librarySearch, libraryFilter, '', libraryNextIndex);
    if (generation !== libraryRequestGeneration || !button.isConnected) return;
    const seen = new Set(libraryItems.map(item => item.id));
    const incoming = (data.items || []).filter(item => !seen.has(item.id));
    const previous = libraryItems.length;
    libraryItems.push(...incoming);
    const nextIndex = Number(data.next_index);
    libraryHasMore = !!data.has_more && nextIndex > libraryNextIndex;
    libraryNextIndex = nextIndex || libraryNextIndex;
    const restoreFocus = document.activeElement === button || document.activeElement === document.body;
    const wrapper = button.closest('.library-load-wrap');
    wrapper.insertAdjacentHTML('beforebegin', incoming.map((item, offset) => libraryCard(item, previous + offset)).join(''));
    wrapper.outerHTML = libraryLoadMarkup();
    if (libraryFilter === 'tv') setLibraryTvStatus(document.getElementById('library-panel'));
    if (restoreFocus) {
      const next = grid.querySelector(`[data-library-index="${previous}"]`)
        || grid.querySelector('[data-library-more]')
        || grid.querySelector(`[data-library-index="${previous - 1}"]`);
      next?.focus();
    }
  } catch (error) {
    if (generation !== libraryRequestGeneration || !button.isConnected) return;
    button.disabled = false;
    button.textContent = 'Retry loading';
    showStatus('More titles unavailable', String(error.message || error), 'warn', 6000);
  }
}

// Replace: openJellyfinLibrary
async function openJellyfinLibrary(search='',filter='all') {
  search = String(search).trim();
  librarySeasonId = '';
  librarySeasons = [];
  libraryEpisodes = [];
  libraryNextUp = null;
  ++libraryGuideSequence;
  ++libraryExtrasSequence;
  libraryPageStack = [];
  const box = document.getElementById('library-browser');
  const panel = document.getElementById('library-panel');
  if (!box.classList.contains('show')) {
    libraryReturnFocus = document.activeElement?.closest?.('[data-tool]') || lastToolFocus || libraryReturnFocus;
  }
  const sameTvView = filter === 'tv' && libraryCurrentView === 'browse' && panel.querySelector('.library-tv-grid');
  libraryCurrentView = 'browse';
  libraryFilter = filter;
  librarySearch = search;
  const generation = ++libraryRequestGeneration;
  box.classList.add('show');
  if (filter === 'tv') {
    if (!sameTvView) renderJellyfinLibrary({},search,filter);
    libraryHasMore = false;
    libraryItems = [];
    syncLibraryTvControls(panel);
    panel.querySelector('.library-tv-status').textContent = 'Loading TV series…';
    panel.querySelector('.library-tv-grid').outerHTML = '<div class="library-grid library-tv-grid" aria-busy="true"></div>';
    if (!sameTvView) panel.querySelector('[data-library-filter="tv"]')?.focus({preventScroll:true});
  } else {
    panel.innerHTML = '<div class="library-empty">Loading media library…</div>';
  }
  try {
    const data = await fetchJellyfinLibrary(search, filter);
    if (generation !== libraryRequestGeneration) return;
    if (filter === 'tv') {
      libraryTvFilters = data.tv_filters || null;
      libraryItems = data.items || [];
      libraryHasMore = !!data.has_more;
      libraryNextIndex = Number(data.next_index) || libraryItems.length;
      panel.querySelector('.library-tv-grid').outerHTML = `<div class="library-grid library-tv-grid">${libraryGridContents()}</div>`;
      const subtitle = panel.querySelector('.library-sub');
      if (subtitle) subtitle.textContent = 'Your collection, at your pace · ' + (data.user_name || 'Jellyfin');
      syncLibraryTvControls(panel);
      setLibraryTvStatus(panel);
      return;
    }
    renderJellyfinLibrary(data, search, filter);
    panel.querySelector('.tv-focus')?.focus();
  } catch (error) {
    if (generation !== libraryRequestGeneration) return;
    if (filter === 'tv') {
      panel.querySelector('.library-tv-status').textContent = 'TV series could not be loaded.';
      panel.querySelector('.library-tv-grid').outerHTML = `<div class="library-grid library-tv-grid"><div class="library-empty">
        <p class="library-error-detail">${esc(error.message || error)}</p>
        <button class="control-button tv-focus" type="button" data-library-retry>Retry</button>
      </div></div>`;
      return;
    }
    panel.innerHTML = `<div class="library-head"><div><div class="library-title">Movies & TV</div><div class="library-sub">Portal playback</div></div><button class="library-close tv-focus" data-library-close aria-label="Close Movies and TV">×</button></div>
      <div class="library-empty"><strong>Media library unavailable</strong><p>PCGA could not reach Jellyfin or load your library.</p>
      <p class="library-error-detail">${esc(error.message || error)}</p><div class="control-actions"><button class="control-button tv-focus" type="button" data-library-retry>Retry</button>
      <button class="control-button tv-focus" type="button" data-library-diagnostics>Media diagnostics</button></div></div>`;
  }
}
