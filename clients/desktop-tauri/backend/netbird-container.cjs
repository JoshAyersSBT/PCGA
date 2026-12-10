'use strict';

const { spawn, execFile } = require('child_process');
const { promisify } = require('util');
const execFileAsync = promisify(execFile);
const CONTAINER = 'pcga-tv-client-netbird';
const IMAGE = 'netbirdio/netbird:0.81.3';
const VOLUME = 'pcga-tv-client-netbird-state';

async function command(args, timeout = 30000) {
  try {
    const result = await execFileAsync('docker', args, { timeout, windowsHide: true, maxBuffer: 1024 * 1024 });
    return { ok: true, stdout: String(result.stdout || ''), stderr: String(result.stderr || '') };
  } catch (error) {
    return { ok: false, stdout: String(error?.stdout || ''), stderr: String(error?.stderr || ''), code: error?.code || '', message: error?.message || String(error) };
  }
}

function commandWithInput(args, input, timeout = 10000) {
  return new Promise(resolve => {
    let child;
    try { child = spawn('docker', args, { windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'] }); }
    catch (error) { resolve({ ok: false, code: error?.code || '', message: error?.message || String(error), stdout: '', stderr: '' }); return; }
    let stdout = '', stderr = '', settled = false;
    const done = result => { if (settled) return; settled = true; clearTimeout(timer); resolve(result); };
    const timer = setTimeout(() => { child.kill(); done({ ok: false, code: 'ETIMEDOUT', message: 'Docker command timed out', stdout, stderr }); }, timeout);
    child.stdout.on('data', chunk => { stdout = (stdout + chunk).slice(-65536); });
    child.stderr.on('data', chunk => { stderr = (stderr + chunk).slice(-65536); });
    child.on('error', error => done({ ok: false, code: error?.code || '', message: error?.message || String(error), stdout, stderr }));
    child.on('close', code => done({ ok: code === 0, code: code || 0, stdout, stderr }));
    child.stdin.on('error', () => {});
    child.stdin.end(input);
  });
}

function isConnected(value) {
  if (!value || typeof value !== 'object') return false;
  for (const [key, item] of Object.entries(value)) {
    if (key.toLowerCase() === 'connected' && item === true) return true;
    if (['status', 'state', 'connectionstate'].includes(key.toLowerCase()) && typeof item === 'string' && item.toLowerCase() === 'connected') return true;
    if (item && typeof item === 'object' && isConnected(item)) return true;
  }
  return false;
}

async function ensureRunning() {
  const info = await command(['info', '--format', '{{.ServerVersion}}'], 10000);
  if (!info.ok) return { ok: false, state: info.code === 'ENOENT' ? 'client-missing' : 'docker-unavailable', clientInstalled: false, detail: info.code === 'ENOENT' ? 'Install Docker Engine to enable PCGA’s NetBird container.' : (info.stderr || info.message || 'Docker Engine is unavailable.').trim().slice(0, 400) };
  const existing = await command(['inspect', '-f', '{{.State.Running}}', CONTAINER], 7000);
  if (existing.ok) {
    if (existing.stdout.trim() === 'true') return { ok: true, clientInstalled: true };
    const start = await command(['start', CONTAINER], 15000);
    return start.ok ? { ok: true, clientInstalled: true } : { ok: false, state: 'failed', clientInstalled: true, detail: (start.stderr || start.message || 'Could not start NetBird container.').trim().slice(0, 400) };
  }
  const volume = await command(['volume', 'create', VOLUME], 10000);
  if (!volume.ok) return { ok: false, state: 'failed', clientInstalled: false, detail: (volume.stderr || volume.message || 'Could not create persistent NetBird state.').trim().slice(0, 400) };
  const pull = await command(['pull', IMAGE], 180000);
  if (!pull.ok) return { ok: false, state: 'failed', clientInstalled: false, detail: (pull.stderr || pull.message || 'Could not download the NetBird image.').trim().slice(-500) };
  const run = await command(['run', '-d', '--name', CONTAINER, '--hostname', 'pcga-client', '--restart', 'unless-stopped', '--network', 'host', '--cap-add=NET_ADMIN', '--cap-add=SYS_ADMIN', '--cap-add=SYS_RESOURCE', '--device', '/dev/net/tun', '-v', `${VOLUME}:/var/lib/netbird`, IMAGE], 45000);
  return run.ok ? { ok: true, clientInstalled: true } : { ok: false, state: 'failed', clientInstalled: false, detail: (run.stderr || run.message || 'Could not start the NetBird container.').trim().slice(-500) };
}

async function status() {
  const ready = await ensureRunning();
  if (!ready.ok) return ready;
  const result = await command(['exec', CONTAINER, 'netbird', 'status', '--json'], 10000);
  if (!result.ok) return { ok: false, state: 'failed', clientInstalled: true, detail: (result.stderr || result.message || 'Could not read NetBird status.').trim().slice(0, 400) };
  let data;
  try { data = JSON.parse(result.stdout || '{}'); }
  catch (_) { return { ok: false, state: 'failed', clientInstalled: true, detail: 'NetBird returned an invalid JSON status response.' }; }
  const connected = isConnected(data);
  const ip = connected ? await command(['exec', CONTAINER, 'netbird', 'status', '--ipv4'], 7000) : null;
  return { ok: true, clientInstalled: true, configured: connected, state: connected ? 'connected' : 'disconnected', ip: ip?.ok ? ip.stdout.trim() : '', transport: 'container' };
}

async function enroll(setupKey, managementUrl = '') {
  const ready = await ensureRunning();
  if (!ready.ok) return ready;
  const keyPath = `/tmp/pcga-netbird-${require('crypto').randomUUID()}.key`;
  const copied = await commandWithInput(['exec', '-i', CONTAINER, 'sh', '-c', `umask 077; cat > ${keyPath}`], `${setupKey}\n`);
  if (!copied.ok) return { ok: false, state: 'failed', clientInstalled: true, transport: 'container', detail: (copied.stderr || copied.message || 'Could not pass setup key to NetBird container.').trim().slice(0, 400) };
  try {
    const args = ['exec', CONTAINER, 'netbird', 'up', '--setup-key-file', keyPath];
    if (managementUrl) args.push('--management-url', String(managementUrl));
    const result = await command(args, 90000);
    if (!result.ok) return { ok: false, state: 'failed', clientInstalled: true, transport: 'container', detail: (result.stderr || result.message || 'NetBird enrollment failed.').trim().slice(-500) };
    return { ok: true, state: 'enrolled', clientInstalled: true, transport: 'container' };
  } finally {
    await command(['exec', CONTAINER, 'rm', '-f', keyPath], 7000);
  }
}

module.exports = { CONTAINER, IMAGE, VOLUME, ensureRunning, status, enroll };
