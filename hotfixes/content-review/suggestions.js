let reviewLookupVersion = 0;
const reviewLookupCache = new Map();

function reviewGuess(x) {
  const episode = (x.file_hints || []).some(h => /episode/i.test(h.label));
  const tv = x.series || x.media_kind === 'tv' || episode;
  const namedEpisode = (x.file_hints || []).find(h => /^Episodes?$/.test(h.label) && h.reason.includes('filename'));
  const seriesName = namedEpisode?.file.split('/').pop().split(/[ ._-]+(?:s\d+e\d+|\d+x\d+)/i);
  const query = String(x.series || (seriesName?.length > 1 && seriesName[0]) || x.title || '')
    .replace(/\.(mkv|mp4|avi|mov|m4v|webm)$/i, '')
    .replace(/[._]+/g, ' ')
    .replace(/\s+(?:s\d+e\d+|\d+x\d+|season\s+\d+|disc\s*\d+|1080p|720p|2160p)\b.*$/i, '')
    .replace(/\s+\((?:19|20)\d\d\)$/, '').trim();
  return {query, kind: tv ? 'tv' : x.media_kind === 'movie' ? 'movie' : 'all'};
}

function reviewRank(rows, guess, x) {
  const clean = s => String(s || '').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
  const query = clean(guess.query);
  return rows.map(row => {
    const ids = {...row.provider_ids};
    if (row.provider && row.provider_id) ids[row.provider] = row.provider_id;
    const entries = Object.entries(ids).filter(([,id]) => id);
    const preferred = row.kind === 'tv' ? ['tvdb','imdb'] : ['imdb','tvdb'];
    const match = preferred.map(p => entries.find(([k]) => k.toLowerCase() === p)).find(Boolean);
    const title = clean(row.title);
    const exactId = x.provider_id && entries.some(([k,id]) =>
      k.toLowerCase() === String(x.provider).toLowerCase() && String(id) === String(x.provider_id));
    let score = exactId ? 100 : 0;
    if (title === query) score += 20;
    else if (title && query && (title.includes(query) || query.includes(title))) score += 6;
    if (guess.kind === row.kind) score += 8;
    if (x.year && row.year) score += String(x.year) === String(row.year) ? 5 : -4;
    if (match) score += match[0].toLowerCase() === preferred[0] ? 2 : 1;
    return {...row, score, ...(match ? {provider:match[0].toLowerCase(), provider_id:match[1]} : {})};
  }).sort((a,b) => b.score - a.score);
}

function reviewStartLookup(x) {
  const version = ++reviewLookupVersion;
  reviewMetadataResults = [];
  const box = document.getElementById('review-match');
  if (!x || !box) return;
  const guess = reviewGuess(x);
  if (!guess.query || !['tv','movie','video','unknown',''].includes(x.media_kind || '') ||
      /^(?:untitled|unknown|title\s*\d+|t\d+|disc\s*\d+|video_ts)$/i.test(guess.query)) {
    box.textContent = 'Enter a movie or series title to search.';
    return;
  }
  box.textContent = 'Looking for a match…';
  setTimeout(() => {
    if (version === reviewLookupVersion && box.isConnected) reviewFindMatches(x, guess, true);
  }, 350);
}

async function reviewMetadataSearch() {
  const x = reviewItems.find(v => v.id === reviewSelectedId);
  if (x) await reviewFindMatches(x, {
    query: document.getElementById('review-meta-query').value.trim(),
    kind: document.getElementById('review-meta-kind').value
  }, false);
}

async function reviewFindMatches(x, guess, automatic) {
  const version = ++reviewLookupVersion;
  const box = document.getElementById('review-match');
  const current = () => version === reviewLookupVersion && box.isConnected && x.id === reviewSelectedId;
  const payload = {item:x.id, ...guess, year:x.year || ''};
  const key = JSON.stringify(payload);
  reviewMetadataResults = [];
  box.textContent = 'Searching metadata…';
  try {
    const cached = reviewLookupCache.get(key);
    const data = automatic && cached && Date.now() - cached.time < 300000
      ? cached.data : await reviewRequest('metadata-search', payload);
    if (!current()) return;
    const rows = reviewRank(data.results || [], guess, x);
    if (!rows.length) {
      box.textContent = 'No matches found. Try another title or type.';
      return;
    }
    if (reviewLookupCache.size >= 50) reviewLookupCache.delete(reviewLookupCache.keys().next().value);
    reviewLookupCache.set(key, {data, time:Date.now()});
    reviewMetadataResults = automatic ? rows.slice(0,1) : rows;
    reviewMetadataSource = data.source || '';
    box.innerHTML = '<strong>' + (automatic ? 'Suggested match' : 'Search results') +
      '</strong>' + reviewMetadataHtml();
    if (!automatic) box.querySelector('[data-review-use-meta]')?.focus();
  } catch {
    if (current()) box.textContent = 'No metadata returned. Try another title or check provider access.';
  }
}

function reviewHintList(x) {
  const hints = x.file_hints || [];
  const warning = x.episode_plan?.mode === 'sequential' && hints.some(h => /extra|check manually/i.test(h.label));
  return (warning ? '<li>Check before routing. Sequential TV numbering includes possible extras or unresolved tracks.</li>' : '') +
    hints.map(h => '<li class="review-hint"><span>' + esc(h.file) +
      '</span><div><strong>' + esc(h.label) + '</strong><small>' + esc(h.reason) + '</small></div></li>').join('');
}
