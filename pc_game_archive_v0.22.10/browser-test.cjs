const assert = require('node:assert/strict');
const fs = require('node:fs');
const { chromium } = require('playwright-core');

const html = fs.readFileSync(process.argv[2], 'utf8');
const item = {
  id: 'fixture-episode',
  name: 'PCGA fixture - S01E02',
  subtitle: 'S01E02',
  type: 'Episode',
  runtime_seconds: 24
};

async function sampleVideo(browser) {
  const page = await browser.newPage();
  try {
    return await page.evaluate(async () => {
      const canvas = Object.assign(document.createElement('canvas'), { width: 640, height: 360 });
      const ctx = canvas.getContext('2d');
      const stream = canvas.captureStream(12);
      const recorder = new MediaRecorder(stream, { mimeType: 'video/webm;codecs=vp8' });
      const recorded = new Promise(resolve => recorder.ondataavailable = event => resolve(event.data));
      recorder.start();
      let step = 0;
      const draw = () => {
        ctx.fillStyle = '#244753';
        ctx.fillRect(0, 0, 640, 360);
        ctx.fillStyle = '#d7ba84';
        ctx.fillRect(step++ % 40 * 16, 160, 48, 40);
      };
      draw();
      const frame = setInterval(draw, 85);
      await new Promise(resolve => setTimeout(resolve, 6300));
      recorder.stop();
      clearInterval(frame);
      stream.getTracks().forEach(track => track.stop());
      const recording = await recorded;
      return await new Promise(resolve => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.readAsDataURL(recording);
      });
    });
  } finally {
    await page.close();
  }
}

async function test() {
  const browser = await chromium.launch({ executablePath: process.env.PCGA_TEST_CHROMIUM });
  try {
    const stream = await sampleVideo(browser);
    let rejectPrepare = false;
    const preparations = [];
    const reports = [];
    const errors = [];

    async function openPortal(options) {
      const context = await browser.newContext(options);
      await context.route('http://pcga.test/**', async route => {
        const request = route.request();
        const { pathname } = new URL(request.url());
        if (pathname === '/') return route.fulfill({ contentType: 'text/html', body: html });
        if (pathname === '/api/jellyfin/playback/event') reports.push(request.postDataJSON());
        if (pathname === '/api/jellyfin/video/prepare') {
          const payload = request.postDataJSON();
          preparations.push(payload);
          if (rejectPrepare) return route.fulfill({ status: 502, json: { detail: 'Fixture stream unavailable' } });
          return route.fulfill({ json: {
            item, stream_url: stream, play_session_id: 'fixture-session', start_ticks: payload.start_ticks,
            quality: payload.quality, media_source_id: 'fixture-source',
            audio_stream_index: payload.audio_stream_index ?? 1,
            subtitle_stream_index: payload.subtitle_stream_index ?? -1,
            quality_options: [{ id: 'auto', label: 'Auto' }, { id: '720p', label: '720p' }],
            audio_streams: [{ index: 1, label: 'Surround 5.1 - English - TRUEHD - Default' }, { index: 2, label: 'Stereo - English' }],
            subtitle_streams: [{ index: 3, label: 'English subtitles' }],
            video_stream: { width: 640, height: 360, codec: 'vp8' }
          } });
        }
        return route.fulfill({ json: { ok: true, version: '0.22.10', items: [], jobs: [], tools: [], seasons: [], episodes: [] } });
      });

      const page = await context.newPage();
      page.on('pageerror', error => errors.push(error.message));
      await page.goto('http://pcga.test/');
      assert.equal(await page.locator('#cc-system-version').textContent(), '0.22.10');
      await page.evaluate(fixture => {
        videoPrefs.speed = .25;
        document.getElementById('library-browser').classList.add('show');
        openJellyfinDetail(fixture);
      }, item);
      await page.locator('[data-library-play="resume"]').click();
      return page;
    }

    const panel = page => page.locator('.video-player-panel');
    async function waitForIdle(page) {
      await page.locator('.video-player-panel.video-idle').waitFor();
      await page.locator('.video-player-top').waitFor({ state: 'hidden' });
      assert.equal(await page.locator('.video-overlay[inert]').count(), 2);
    }
    async function assertFullFrame(page) {
      const { width, height } = page.viewportSize();
      assert.deepEqual(await page.locator('#jellyfin-video-player').boundingBox(),
        { x: 0, y: 0, width, height });
    }

    const desktop = await openPortal({ viewport: { width: 1271, height: 672 } });
    await desktop.waitForFunction(() => document.querySelector('video#jellyfin-video-player').currentTime > 0);
    await assertFullFrame(desktop);
    assert.equal(await desktop.locator('#video-player-meta').innerText(), '640×360 · VP8');
    assert.equal(await desktop.getByText('Surround 5.1 - English - TRUEHD - Default', { exact: true }).count(), 1);
    assert.equal(await desktop.locator('#video-player-note').innerText(), '');
    await desktop.locator('#video-quality option:checked').evaluate(option => { window.originalQualityOption = option; });
    await waitForIdle(desktop);
    await assertFullFrame(desktop);
    assert.equal(await desktop.locator('#video-quality option:checked').evaluate(option => option === window.originalQualityOption), true);

    await desktop.mouse.move(600, 300);
    await desktop.locator('.video-player-top').waitFor();
    const fullscreen = desktop.locator('#video-fullscreen');
    await fullscreen.click();
    await desktop.waitForFunction(() => document.fullscreenElement === document.querySelector('.video-player-panel'));
    assert.equal(await desktop.locator('#video-audio-track').isVisible(), true);
    await waitForIdle(desktop);
    assert.deepEqual(await desktop.locator('#jellyfin-video-player').evaluate(video => {
      const frame = video.getBoundingClientRect();
      return [frame.x, frame.y, frame.width, frame.height, innerWidth, innerHeight];
    }), await desktop.evaluate(() => [0, 0, innerWidth, innerHeight, innerWidth, innerHeight]));

    await desktop.keyboard.press('ArrowDown');
    await desktop.locator('.video-player-bottom').waitFor();
    assert.equal(await desktop.evaluate(() => document.activeElement.id), 'video-playpause');
    await desktop.keyboard.press('Enter');
    await desktop.waitForTimeout(3300);
    assert.equal(await desktop.locator('.video-player-top').isVisible(), true);
    await fullscreen.click();
    await desktop.waitForFunction(() => !document.fullscreenElement);
    await desktop.locator('#video-fit').click();
    assert.equal(await desktop.locator('#jellyfin-video-player').evaluate(video => getComputedStyle(video).objectFit), 'cover');
    await desktop.locator('#video-quality').selectOption('720p');
    await desktop.waitForFunction(() => document.querySelector('#video-quality').value === '720p' && !document.querySelector('#video-quality').disabled);
    assert.equal(preparations.at(-1).quality, '720p');
    assert.equal(await desktop.locator('#jellyfin-video-player').evaluate(video => video.paused), true);
    await desktop.locator('#video-player-close').click();
    await panel(desktop).waitFor({ state: 'hidden' });

    const phone = await openPortal({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
    await waitForIdle(phone);
    await assertFullFrame(phone);
    await phone.touchscreen.tap(190, 400);
    await phone.locator('.video-player-top').waitFor();
    const fit = await phone.locator('#video-fit').boundingBox();
    assert(fit.width >= 44 && fit.x + fit.width < 390);
    await waitForIdle(phone);
    await phone.touchscreen.tap(190, 400);
    await phone.locator('#video-playpause').tap();
    await phone.waitForFunction(() => document.getElementById('jellyfin-video-player').paused);
    await phone.locator('#video-player-close').tap();
    await panel(phone).waitFor({ state: 'hidden' });

    rejectPrepare = true;
    await phone.locator('[data-library-play="resume"]').tap();
    await phone.waitForFunction(() => document.getElementById('video-player-note').textContent.includes('Fixture stream unavailable'));
    assert.equal(await phone.getByText(/Fixture stream unavailable/).count(), 1);
    assert.equal(await phone.locator('#video-player-note').isVisible(), true);
    assert.equal(await phone.locator('#video-playpause').isDisabled(), true);
    assert(reports.some(report => report.event === 'start'));
    assert(reports.some(report => report.event === 'stopped'));
    assert.deepEqual(errors, []);
    console.log('Playback passed on desktop, browser fullscreen, and touch with a recorded video fixture.');
  } finally {
    await browser.close();
  }
}

test().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
