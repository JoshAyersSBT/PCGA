const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright-core');

const html = fs.readFileSync(process.argv[2], 'utf8');
const adams = {id:'adams', type:'Series', name:'John Adams', subtitle:'2008 • TV Series', overview:'The seven-part miniseries.'};
const other = {id:'river', type:'Series', name:'Long River', subtitle:'2022 • TV Series'};
const movie = {id:'movie', type:'Movie', name:'A Feature'};
const seasons = [{id:'one', name:'Season 1'}, {id:'two', name:'Season 2'}];
const names = ['Join or Die', 'Independence', "Don't Tread on Me", 'Reunion', 'Unite or Die', 'Unnecessary War', 'Peacefield'];
const episodes = names.map((name, i) => ({
  id:`episode-${i + 1}`, type:'Episode', name, subtitle:`S01E0${i + 1}`, episode:i + 1,
  overview:'The episode summary provides context before playback.', runtime_seconds:3600
}));
const finale = {...episodes[0], id:'finale', name:'River Finale', subtitle:'S02E01'};

async function run() {
  const browser = await chromium.launch({executablePath:process.env.PCGA_TEST_CHROMIUM});
  try {
    let releaseDetails;
    const waitForDetails = new Promise(resolve => { releaseDetails = resolve; });
    let failRiverGuide = true;
    let prepareCalls = 0;
    const errors = [];
    const context = await browser.newContext({viewport:{width:1440, height:900}});
    await context.route('http://pcga.test/**', async route => {
      const url = new URL(route.request().url());
      const id = url.searchParams.get('id');
      const seriesId = url.searchParams.get('series_id');
      if (url.pathname === '/') return route.fulfill({contentType:'text/html', body:html});
      if (url.pathname === '/api/jellyfin/library') return route.fulfill({json:{available:true, items:[adams, other, movie]}});
      if (url.pathname === '/api/jellyfin/title-details') {
        if (id === adams.id) await waitForDetails;
        const item = [adams, other, movie, ...episodes, finale].find(entry => entry.id === id);
        return route.fulfill({json:{...item, year:2008, rating:'TV-14', genres:['Drama'], overview:'A full overview appears beside the poster.'}});
      }
      if (url.pathname === '/api/jellyfin/title-extras') {
        const items = id === other.id ? [{id:'extra', type:'Video', name:'Behind the Scenes', category:'Featurettes'}] : [];
        return route.fulfill({json:{available:true, items}});
      }
      if (url.pathname === '/api/jellyfin/series-guide') {
        if (seriesId === other.id && failRiverGuide) {
          failRiverGuide = false;
          return route.fulfill({status:503, json:{detail:'Fixture offline'}});
        }
        const two = url.searchParams.get('season_id') === 'two';
        const listed = seriesId === adams.id ? episodes : two ? [finale] : episodes.slice(0, 2);
        return route.fulfill({json:{
          seasons:seriesId === adams.id ? seasons.slice(0, 1) : seasons,
          season_id:two ? 'two' : 'one', episodes:listed, next_up:listed[0]
        }});
      }
      if (url.pathname === '/api/jellyfin/video/prepare') prepareCalls++;
      return route.fulfill({json:{ok:true, version:'0.22.12', items:[], jobs:[], tools:[]}});
    });
    const page = await context.newPage();
    page.on('pageerror', error => errors.push(error.message));
    await page.goto('http://pcga.test/');
    await page.evaluate(() => openJellyfinLibrary('', 'all'));
    const panel = page.locator('#library-panel');
    const combined = panel.locator('.library-series-page');
    const rows = combined.locator('.library-episode');
    await panel.getByRole('button', {name:/John Adams/}).click();
    await rows.first().waitFor();
    assert.equal(await rows.count(), 7);
    assert.equal(await combined.getByRole('heading', {name:'John Adams'}).count(), 1);
    assert.equal(await combined.locator('[data-library-episodes]').count(), 0);
    assert.equal(await combined.locator('#library-season-select').isVisible(), false);
    assert.equal(await combined.locator('.library-series-season-label').textContent(), 'Season 1');
    releaseDetails();
    await combined.getByText('A full overview appears beside the poster.').waitFor();
    assert.equal(await combined.locator('.library-detail-meta').textContent(), '2008 · TV-14 · Drama');
    assert.equal(await combined.getByRole('heading', {name:'Bonus features'}).isVisible(), false);
    assert((await rows.first().boundingBox()).y < 640, 'Episodes should be visible on the first desktop screen');
    assert.equal(await combined.locator('.library-episode-list').evaluate(el => getComputedStyle(el).overflowY), 'visible');
    const screenshots = process.env.PCGA_TEST_SCREENSHOTS;
    if (screenshots) await page.screenshot({path:path.join(screenshots,'pcga-series-desktop.png')});

    const search = combined.getByRole('searchbox', {name:'Search episodes in this season'});
    await search.fill('S01E03');
    await combined.getByRole('button', {name:'Search', exact:true}).click();
    assert.equal(await rows.count(), 1);
    await rows.first().click();
    await panel.getByRole('heading', {name:"Don't Tread on Me"}).waitFor();
    assert.equal(await panel.locator('[data-library-play]').count(), 1);
    await panel.getByRole('button', {name:'← Back to series'}).click();
    await rows.first().waitFor();
    assert.equal(await rows.count(), 1);
    assert.equal(await search.inputValue(), 'S01E03');
    await combined.getByRole('button', {name:/Next up: S01E01/}).click();
    await panel.getByRole('heading', {name:'Join or Die'}).waitFor();
    await panel.locator('[data-library-back]').click();
    await combined.locator('[data-library-back]').click();

    await panel.getByRole('button', {name:/Long River/}).click();
    await combined.getByText('Episodes are unavailable right now.').waitFor();
    assert.equal(await combined.getByRole('heading', {name:'Long River'}).isVisible(), true);
    await combined.getByRole('button', {name:'Retry episodes'}).click();
    await rows.first().waitFor();
    const seasonPicker = combined.getByRole('combobox', {name:'Choose season'});
    await seasonPicker.selectOption('two');
    await rows.first().filter({hasText:'River Finale'}).waitFor();
    assert.equal(await rows.count(), 1);
    assert.equal(await seasonPicker.inputValue(), 'two');
    await combined.getByRole('heading', {name:'Bonus features'}).waitFor();
    assert.equal(await combined.getByRole('button', {name:/Play bonus feature Behind the Scenes/}).count(), 1);
    await combined.locator('[data-library-back]').click();
    await panel.getByRole('button', {name:/A Feature/}).click();
    await panel.getByRole('heading', {name:'A Feature'}).waitFor();
    assert.equal(await panel.locator('[data-library-play]').count(), 1);
    assert.equal(prepareCalls, 0, 'Opening a series or episode must not start playback');
    await panel.locator('[data-library-back]').click();

    for (const width of [390, 320]) {
      await page.setViewportSize({width, height:844});
      await panel.getByRole('button', {name:/John Adams/}).click();
      await rows.first().waitFor();
      assert.equal(await rows.count(), 7);
      assert.equal(await combined.evaluate(el => el.scrollWidth <= el.clientWidth + 1), true);
      if (screenshots && width === 390) await page.screenshot({path:path.join(screenshots,'pcga-series-phone.png')});
      await combined.locator('[data-library-back]').click();
    }
    assert.deepEqual(errors, []);
    console.log('Series page passed episode loading, filtering, back navigation, retry, season changes, extras, movies, and small-screen layout.');
  } finally {
    await browser.close();
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
