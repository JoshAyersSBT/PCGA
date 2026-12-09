const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require('playwright-core');

const html = fs.readFileSync(process.argv[2], 'utf8');
const extra = Array.from({length:61}, (_, i) => ({
  id: 'district-' + i, type:'Series', name:'District ' + String(i).padStart(2,'0'),
  year:1990 + i % 10, genres:['Drama'], rating:'TV-14'
}));
const library = [
  {id:'adams', type:'Series', name:'John Adams', year:2008, genres:['Drama', 'History'], rating:'TV-14'},
  {id:'kino', type:'Series', name:'Kino’s Journey', year:2017, genres:['Animation'], rating:'TV-MA'},
  {id:'unrated', type:'Series', name:'Quiet Town', year:2020, genres:['History'], rating:''},
  ...extra,
];
const facets = {genres:['Animation','Drama','History'], ratings:['TV-14','TV-MA']};

async function run() {
  const browser = await chromium.launch({executablePath:process.env.PCGA_TEST_CHROMIUM});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:900}});
    const errors = [];
    const queries = [];
    let delayedPage, releasePage;
    let failFacets = false;
    let failItems = false;
    page.on('pageerror', error => errors.push(error.message));
    await page.route('http://pcga.test/**', async route => {
      const url = new URL(route.request().url());
      const query = url.searchParams;
      if (url.pathname === '/') return route.fulfill({contentType:'text/html', body:html});
      if (url.pathname === '/api/jellyfin/library') {
        queries.push(query);
        if (query.get('filter') !== 'tv') return route.fulfill({json:{items:[], sections:[]}});
        if (failItems) return route.fulfill({status:502, json:{detail:'Catalog unavailable'}});
        const genre = query.get('genre');
        const rating = query.get('rating');
        const search = query.get('search');
        const start = Number(query.get('start_index'));
        const rows = library.filter(item => (!genre || item.genres.includes(genre))
          && (!rating || item.rating === (rating === '__unrated__' ? '' : rating))
          && (!search || item.name.toLowerCase().includes(search.toLowerCase())));
        if (query.get('sort') === 'title') rows.sort((a, b) => a.name.localeCompare(b.name));
        if (query.get('sort') === 'year') rows.sort((a, b) => b.year - a.year);
        if (query.get('sort') === 'rating') rows.sort((a, b) => a.rating.localeCompare(b.rating));
        const items = rows.slice(start, start + 60);
        if (start && delayedPage) {
          delayedPage();
          await new Promise(resolve => { releasePage = resolve; });
        }
        return route.fulfill({json:{items, tv_filters:failFacets ? null : facets,
          next_index:start + items.length, has_more:start + items.length < rows.length}});
      }
      if (url.pathname === '/api/jellyfin/title-details') {
        const item = library.find(row => row.id === query.get('id'));
        return route.fulfill({json:{...item, overview:'Series synopsis'}});
      }
      if (url.pathname === '/api/jellyfin/series-guide') return route.fulfill({json:{
        seasons:[{id:'season1',name:'Season 1'}], season_id:'season1',
        episodes:[{id:'episode',name:'Join or Die',subtitle:'S01E01',type:'Episode'}]
      }});
      return route.fulfill({json:{ok:true, version:'0.22.15', items:[], jobs:[], tools:[]}});
    });
    await page.goto('http://pcga.test/');
    await page.evaluate(() => openJellyfinLibrary('', 'all'));
    const panel = page.locator('#library-panel');
    const tv = panel.getByRole('button',{name:'TV Series', exact:true});
    const genre = panel.getByLabel('Genre', {exact:true});
    const rating = panel.getByLabel('Age rating', {exact:true});
    const sort = panel.getByLabel('Sort by', {exact:true});
    const cards = panel.locator('.library-tv-card');
    const status = panel.locator('.library-tv-status');
    const matches = async text => status.getByText(text,{exact:true}).waitFor();
    await tv.click();
    await matches('60+ series');
    assert.equal(await cards.count(), 60);
    assert.equal(await cards.first().locator('.library-item-meta').first().textContent(), '2008 · TV-14');
    assert.equal(await cards.first().locator('.library-tv-genres').textContent(), 'Drama · History');
    assert.equal(await cards.first().getByText('Series',{exact:true}).count(), 0);
    await genre.selectOption('Drama');
    await matches('60+ series');
    await rating.selectOption('TV-14');
    await matches('60+ series');
    await sort.selectOption('title');
    await matches('60+ series');
    assert.equal(await cards.first().locator('.library-item-title').textContent(), 'District 00');
    const more = panel.getByRole('button',{name:'Load more titles'});
    await more.click();
    await matches('62 series');
    assert.equal(await cards.count(), 62);
    const next = queries.at(-1);
    assert.equal(next.get('start_index'), '60');
    assert.equal(next.get('genre'), 'Drama');
    assert.equal(next.get('rating'), 'TV-14');
    assert.equal(next.get('sort'), 'title');

    const johnAdams = panel.getByRole('button',{name:/John Adams/});
    await johnAdams.click();
    await panel.getByRole('heading',{name:'John Adams',exact:true}).waitFor();
    await panel.getByRole('button',{name:'← Back to library'}).click();
    assert.equal(await genre.inputValue(), 'Drama');
    assert.equal(await rating.inputValue(), 'TV-14');
    assert.equal(await sort.inputValue(), 'title');
    assert.equal(await cards.count(), 62);
    await page.waitForFunction(() => document.activeElement.textContent.includes('John Adams'));

    await genre.selectOption('Animation');
    await matches('0 series');
    assert.equal(await panel.getByText('No TV series match.').isVisible(), true);
    await panel.getByRole('button',{name:'Clear filters'}).click();
    await matches('60+ series');
    assert.equal(await genre.inputValue(), '');
    assert.equal(await rating.inputValue(), '');
    assert.equal(await sort.inputValue(), 'title');

    const pageRequested = new Promise(resolve => { delayedPage = resolve; });
    await more.click();
    await pageRequested;
    await genre.selectOption('Animation');
    await matches('1 series');
    releasePage();
    delayedPage = null;
    await panel.getByRole('button',{name:/Kino’s Journey/}).waitFor();
    assert.equal(await cards.count(), 1);
    await rating.selectOption('TV-MA');
    await matches('1 series');
    const search = panel.getByLabel('Search TV series');
    await search.fill('Kino');
    await panel.getByRole('button',{name:'Search',exact:true}).click();
    await matches('1 series');
    assert.equal(queries.at(-1).get('search'), 'Kino');
    assert.equal(queries.at(-1).get('genre'), 'Animation');
    assert.equal(await sort.inputValue(), 'match');
    assert.equal(await sort.isEnabled(), false);
    await search.fill('');
    await panel.getByRole('button',{name:'Search',exact:true}).click();
    await matches('1 series');
    assert.equal(await sort.inputValue(), 'title');

    await panel.getByRole('button',{name:'Clear filters'}).click();
    await matches('60+ series');
    await sort.selectOption('year');
    await matches('60+ series');
    assert.equal(await cards.first().locator('.library-item-title').textContent(),'Quiet Town');
    await rating.selectOption('__unrated__');
    await matches('1 series');
    assert.equal(await cards.first().locator('.library-item-title').textContent(),'Quiet Town');

    failItems = true;
    await sort.selectOption('rating');
    await matches('TV series could not be loaded.');
    failItems = false;
    await panel.getByRole('button',{name:'Retry', exact:true}).click();
    await matches('1 series');

    failFacets = true;
    await panel.getByRole('button',{name:'Clear filters'}).click();
    await matches('60+ series · Filter choices unavailable');
    assert.equal(await genre.isEnabled(), false);
    assert.equal(await sort.isEnabled(), true);
    assert.equal(await cards.count(), 60);
    failFacets = false;
    await sort.selectOption('recent');
    await matches('60+ series');

    await page.setViewportSize({width:390,height:844});
    await matches('60+ series');
    assert.equal(await genre.isVisible(), true);
    assert.equal(await cards.first().isVisible(), true);
    const bounds = await cards.first().boundingBox();
    assert(bounds.y < 600 && bounds.x >= 0 && bounds.x + bounds.width <= 390);
    assert.equal(await panel.evaluate(el => el.scrollWidth <= el.clientWidth), true);
    if (process.env.PCGA_TEST_SCREENSHOT) await page.screenshot({path:process.env.PCGA_TEST_SCREENSHOT});
    await panel.getByRole('button',{name:'Movies',exact:true}).click();
    await panel.getByText('No media found.').waitFor();
    assert.equal(await genre.count(), 0);
    assert.deepEqual(errors, []);
    console.log('TV library passed filters, sorting, search, pagination, stale requests, Back, retries, and mobile layout.');
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
