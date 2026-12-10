const { test } = require('node:test');
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { mkdtemp, mkdir, writeFile, readFile, rm } = require('node:fs/promises');
const { once } = require('node:events');
const { tmpdir } = require('node:os');
const path = require('node:path');
const readline = require('node:readline');

async function startService(base, legacy, action) {
  const child = spawn(process.execPath, [
    path.join(__dirname, 'backend', 'main.cjs'), base, path.join(base, 'data'), legacy
  ], { stdio: ['pipe', 'pipe', 'inherit'] });
  const exit = once(child, 'exit');
  const lines = readline.createInterface({ input: child.stdout });
  let id = 0;
  async function call(method, ...args) {
    const request = { id: ++id, method, args };
    child.stdin.write(JSON.stringify(request) + '\n');
    for await (const line of iterable) {
      const response = JSON.parse(line);
      if (response.id !== request.id) continue;
      if (response.error) throw new Error(response.error);
      return response.result;
    }
    throw new Error('The service exited before responding.');
  }
  const iterator = lines[Symbol.asyncIterator]();
  const iterable = {
    async *[Symbol.asyncIterator]() {
      for (;;) {
        const line = await iterator.next();
        if (line.done) return;
        yield line.value;
      }
    }
  };
  try {
    await action(call);
  } finally {
    child.stdin.end();
    await exit;
  }
}

test('carries pairing and TLS pins forward once and keeps forgetting permanent', { timeout: 10000 }, async () => {
  const base = await mkdtemp(path.join(tmpdir(), 'pcga-tauri-test-'));
  try {
    const legacy = path.join(base, 'legacy');
    await mkdir(legacy);
    const pin = 'ab'.repeat(32);
    const saved = {
      host: 'pcga.lan',
      portalUrl: 'https://pcga.lan:8443/',
      leafFingerprint256: pin,
      remoteProviders: {
        tailscale: { portal_url: 'https://pcga.test.ts.net/' },
        netbird: { portal_url: 'https://100.64.1.20:8443/' }
      }
    };
    await writeFile(path.join(legacy, 'paired-server.json'), JSON.stringify(saved));
    await writeFile(path.join(legacy, 'client-id'), '01234567-abcd-4321-abcd-012345678901');
    await startService(base, legacy, async call => {
      assert.deepEqual(await call('get-paired'), saved);
      assert.equal(await readFile(path.join(base, 'data', 'client-id'), 'utf8'),
        '01234567-abcd-4321-abcd-012345678901');
      const settings = await call('connect', saved.portalUrl, 'tv');
      assert.equal(new URL(settings.url).searchParams.get('pcga_ui_mode'), 'tv');
      assert.equal(new URL(settings.url).searchParams.get('pcga_client'), 'thin-client');
      assert.deepEqual(settings.fingerprints, [pin]);
      assert.deepEqual(settings.pinHosts, ['pcga.lan', '100.64.1.20']);
      assert.ok(settings.modeHosts.includes('pcga.test.ts.net'));
      assert.equal(settings.proxyUrl, '');
      assert.deepEqual(await call('optical:state'), { phase: 'idle' });
      assert.equal(await call('forget-paired'), true);
    });
    await startService(base, legacy, async call => {
      assert.equal(await call('get-paired'), null);
    });
  } finally {
    await rm(base, { recursive: true, force: true });
  }
});

test('NetBird PAC sends only the selected archive host through the private tunnel', { timeout: 10000 }, async () => {
  const base = await mkdtemp(path.join(tmpdir(), 'pcga-tauri-pac-test-'));
  const script = [
    'const assert = require("node:assert/strict");',
    'const vm = require("node:vm");',
    'const base = process.argv[1];',
    'process.argv = [process.execPath, "test", base, base];',
    'const { setProxyHost } = require("./backend/host.cjs");',
    'const host = "100.64.1.20";',
    '(async () => {',
    '  const url = await setProxyHost(host, 23487);',
    '  const response = await fetch(url);',
    '  assert.equal(response.status, 200);',
    '  const scope = {};',
    '  vm.runInNewContext(await response.text(), scope);',
    '  assert.equal(scope.FindProxyForURL("https://" + host, host), "SOCKS5 127.0.0.1:23487");',
    '  assert.equal(scope.FindProxyForURL("https://pcga.lan", "pcga.lan"), "DIRECT");',
    '  assert.equal(await setProxyHost("", 23487), "");',
    '  vm.runInNewContext(await (await fetch(url)).text(), scope);',
    '  assert.equal(scope.FindProxyForURL("https://" + host, host), "DIRECT");',
    '})().then(() => process.exit(0), error => { console.error(error); process.exit(1); });'
  ].join('\n');
  try {
    const child = spawn(process.execPath, ['-e', script, base], {
      cwd: __dirname, stdio: ['ignore', 'inherit', 'inherit']
    });
    const [code] = await once(child, 'exit');
    assert.equal(code, 0);
  } finally {
    await rm(base, { recursive: true, force: true });
  }
});
