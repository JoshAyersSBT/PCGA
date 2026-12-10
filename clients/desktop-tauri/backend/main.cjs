const { resources, userData, lifecycle, event, handle, start, setProxyHost } = require('./host.cjs');
const { SocksProxyAgent } = require('socks-proxy-agent');
const path = require('path');
const os = require('os');
const fs = require('fs');
const crypto = require('crypto');
const http = require('http');
const https = require('https');
const tls = require('tls');
const net = require('net');
const { pipeline } = require('node:stream/promises');
const { Bonjour } = require('bonjour-service');
const { execFile } = require('child_process');
const { promisify } = require('util');
const execFileAsync = promisify(execFile);
const netbirdContainer = require('./netbird-container.cjs');
const bundledNetbird = require('./netbird-bundled.cjs');
const { localCandidates } = require('./lan-discovery.cjs');
const { registerOpticalIngest } = require('./optical-ingest.cjs');

const PORT = 8098;
const PAIRING_PORT = 8093;
const HTTPS_PORT = 8443;
const MOONLIGHT_HTTPS_PORT = 8101;
const SERVICE_TYPE = 'pcga';
const CLIENT_VERSION = require('../package.json').version;
const DEBUG_LOG_LIMIT = 600;
const DEBUG_FILE_MAX_BYTES = 2 * 1024 * 1024;
let proxyHost = "";
let proxyUrl = "";
let debugEntries = [];
let browser;
let scanAbort = 0;
let trustedFingerprints = new Set();
let trustedHost = null; // legacy/debug alias for the LAN host
let trustedHosts = new Set();
let showingConnectionError = false;
let activeAccessMode = 'local';
let activePortalUrl = '';
let activeUiMode = 'desktop';
const UI_MODES = new Set(['tv', 'tablet', 'desktop', 'mobile']);
const REMOTE_PROVIDER_ORDER = ['netbird', 'zerotier', 'tailscale'];
const REMOTE_PROVIDER_LABELS = { netbird: 'NetBird', zerotier: 'ZeroTier', tailscale: 'Tailscale' };

function normalizeUiMode(value, fallback = 'desktop') {
  const mode = String(value || '').trim().toLowerCase();
  return UI_MODES.has(mode) ? mode : fallback;
}

function withUiMode(rawUrl, uiMode) {
  const u = new URL(rawUrl);
  const mode = normalizeUiMode(uiMode, activeUiMode || 'desktop');
  u.searchParams.set('pcga_ui_mode', mode);
  u.searchParams.set('pcga_client', 'thin-client');
  return u.toString();
}

function firstValue(obj, names, fallback = '') {
  for (const name of names) {
    const value = obj && obj[name];
    if (value !== undefined && value !== null && value !== '') return value;
  }
  return fallback;
}
function boolish(value, fallback = false) {
  if (typeof value === 'boolean') return value;
  if (typeof value === 'number') return value !== 0;
  if (typeof value === 'string') {
    const v = value.trim().toLowerCase();
    if (['true','yes','1','ready','connected','online','ok'].includes(v)) return true;
    if (['false','no','0','disabled','offline','unavailable'].includes(v)) return false;
  }
  return fallback;
}
function cleanIp(value) {
  const v = String(value || '').trim().replace(/^\[|\]$/g, '').split('/')[0];
  return net.isIP(v) ? v : '';
}
function providerIps(name, raw = {}) {
  const candidates = [];
  const keys = name === 'netbird'
    ? ['netbird_ips','netbirdIPs','ips','addresses','assigned_addresses','assignedAddresses','overlay_ips','overlayIps','ip','address','overlay_ip','overlayIp','peer_ip','peerIp']
    : name === 'zerotier'
      ? ['zerotier_ips','zerotierIPs','ips','addresses','assigned_addresses','assignedAddresses','managed_ips','managedIPs','ip','address','overlay_ip','overlayIp']
      : ['tailscale_ips','tailscaleIPs','ips','addresses','ip','address'];
  for (const key of keys) {
    const value = raw[key];
    if (Array.isArray(value)) candidates.push(...value);
    else if (value) candidates.push(value);
  }
  return [...new Set(candidates.map(cleanIp).filter(Boolean))];
}
function normalizeRemoteProvider(name, raw = {}) {
  if (!raw || typeof raw !== 'object') raw = {};
  const provider = String(name || raw.provider || '').toLowerCase();
  const ips = providerIps(provider, raw);
  let portalUrl = String(firstValue(raw, ['portal_url','portalUrl','remote_portal_url','remotePortalUrl','https_url','httpsUrl'], ''));
  let moonlightUrl = String(firstValue(raw, ['moonlight_url','moonlightUrl','remote_moonlight_url','remoteMoonlightUrl'], ''));
  let dnsName = String(firstValue(raw, ['dns_name','dnsName','hostname','host'], '')).replace(/\.$/, '');
  if (provider === 'tailscale' && !portalUrl && dnsName) portalUrl = `https://${dnsName}/`;
  if (provider === 'tailscale' && !moonlightUrl && dnsName) moonlightUrl = `https://${dnsName}:${MOONLIGHT_HTTPS_PORT}/`;
  if ((provider === 'netbird' || provider === 'zerotier') && ips.length) {
    if (!portalUrl) portalUrl = `https://${ips[0]}:${HTTPS_PORT}/`;
    if (!moonlightUrl) moonlightUrl = `https://${ips[0]}:${MOONLIGHT_HTTPS_PORT}/`;
  }
  const state = String(firstValue(raw, ['state','status','backend_state','backendState','connection_state','connectionState'], '') || '').toLowerCase();
  const enrollment = raw.enrollment && typeof raw.enrollment === 'object' ? raw.enrollment : {};
  const setupKey = String(firstValue(raw, ['setup_key','setupKey','enrollment_key','enrollmentKey','auth_key','authKey'], '') ||
    firstValue(enrollment, ['setup_key','setupKey','enrollment_key','enrollmentKey','auth_key','authKey'], ''));
  const managementUrl = String(firstValue(raw, ['management_url','managementUrl','management_server','managementServer'], '') ||
    firstValue(enrollment, ['management_url','managementUrl','management_server','managementServer'], ''));
  const networkId = String(firstValue(raw, ['network_id','networkId','network','nwid'], ''));
  const available = raw.available !== undefined ? boolish(raw.available) : Object.keys(raw).length > 0;
  const configured = raw.configured !== undefined ? boolish(raw.configured) : ['ready','connected','online','ok'].includes(state) || !!portalUrl;
  return {
    ...raw,
    provider,
    label: REMOTE_PROVIDER_LABELS[provider] || provider,
    available,
    configured,
    state: state || (configured ? 'ready' : available ? 'available' : 'unavailable'),
    portal_url: portalUrl,
    moonlight_url: moonlightUrl,
    dns_name: dnsName,
    ips,
    setup_key: setupKey,
    management_url: managementUrl,
    network_id: networkId
  };
}
function collectRemoteProviders(data = {}) {
  const providers = {};
  const containers = [
    data.remote_providers, data.remoteProviders,
    data.remote_access?.providers, data.remoteAccess?.providers,
    data.remote_access, data.remoteAccess
  ].filter(x => x && typeof x === 'object');
  for (const name of REMOTE_PROVIDER_ORDER) {
    let raw = data[name] && typeof data[name] === 'object' ? data[name] : null;
    for (const container of containers) {
      const candidate = container[name];
      if (candidate && typeof candidate === 'object') raw = { ...(raw || {}), ...candidate };
    }
    if (!raw && name === 'tailscale' && (data.remote_portal_url || data.tailscale_state || data.tailscale_dns_name)) {
      raw = {
        state: data.tailscale_state,
        configured: data.tailscale_configured,
        dns_name: data.tailscale_dns_name,
        tailscale_ips: data.tailscale_ips,
        portal_url: data.remote_portal_url,
        moonlight_url: data.remote_moonlight_url
      };
    }
    if (raw) providers[name] = normalizeRemoteProvider(name, raw);
  }
  return providers;
}
function sanitizeRemoteProvider(provider = {}) {
  const out = { ...provider };
  const secretKeys = ['setup_key','setupKey','enrollment_key','enrollmentKey','auth_key','authKey','setup_key_file','setupKeyFile','token','access_token','accessToken'];
  for (const key of secretKeys) delete out[key];
  if (out.enrollment && typeof out.enrollment === 'object') {
    out.enrollment = { ...out.enrollment };
    for (const key of secretKeys) delete out.enrollment[key];
    if (!Object.keys(out.enrollment).length) delete out.enrollment;
  }
  return out;
}
function sanitizeRemoteProviders(providers = {}) {
  const out = {};
  for (const [name, provider] of Object.entries(providers || {})) out[name] = sanitizeRemoteProvider(provider);
  return out;
}
function remoteProviderReady(provider) {
  if (!provider) return false;
  const state = String(provider.state || '').toLowerCase();
  return !!provider.portal_url && (provider.configured === true || ['ready','connected','online','ok'].includes(state));
}
function preferredRemoteProvider(providers = {}) {
  for (const name of REMOTE_PROVIDER_ORDER) if (remoteProviderReady(providers[name])) return { name, provider: providers[name] };
  for (const name of REMOTE_PROVIDER_ORDER) if (providers[name]?.portal_url) return { name, provider: providers[name] };
  return null;
}
function pairedRemoteProviders(paired = {}) {
  if (paired.remoteProviders && typeof paired.remoteProviders === 'object') return paired.remoteProviders;
  if (paired.remote_providers && typeof paired.remote_providers === 'object') return paired.remote_providers;
  if (paired.remote && typeof paired.remote === 'object') return { tailscale: normalizeRemoteProvider('tailscale', paired.remote) };
  return {};
}
function remoteHostsForPairing(paired = {}) {
  const hosts = new Set();
  if (paired.host) hosts.add(String(paired.host));
  for (const [name, provider] of Object.entries(pairedRemoteProviders(paired))) {
    // Tailscale Serve uses a public tailnet certificate and must remain on Chromium's normal trust path.
    if (name === 'tailscale') continue;
    for (const raw of [provider?.portal_url, provider?.moonlight_url]) {
      try { if (raw) hosts.add(new URL(raw).hostname); } catch (_) {}
    }
  }
  return hosts;
}
function refreshTrustedPairing(paired) {
  trustedHost = paired?.host || null;
  trustedHosts = remoteHostsForPairing(paired || {});
  trustedFingerprints = new Set([paired?.leafFingerprint256, paired?.moonlightLeafFingerprint256].filter(Boolean).map(normalizedFp));
}
function buildBootstrapRequest(uiMode, platform) {
  const requestedUiMode = normalizeUiMode(uiMode);
  return {
    client_name: os.hostname(), client_id: getOrCreateClientId(), platform,
    version: CLIENT_VERSION, enable_remote: true,
    preferred_remote_provider: 'netbird', remote_provider: 'netbird',
    remote_providers: REMOTE_PROVIDER_ORDER,
    auto_enroll: true, request_remote_enrollment: true,
    request_netbird_setup_key: true, request_zerotier_network: true,
    ui_mode: requestedUiMode, screen_layout: requestedUiMode
  };
}
async function runCli(command, args, timeout = 30000) {
  try {
    const result = await execFileAsync(command, args, { timeout, windowsHide: true, maxBuffer: 1024 * 1024 });
    return { ok: true, stdout: String(result.stdout || ''), stderr: String(result.stderr || '') };
  } catch (error) {
    return { ok: false, stdout: String(error?.stdout || ''), stderr: String(error?.stderr || ''), code: error?.code || '', message: error?.message || String(error) };
  }
}
async function autoEnrollNetBird(provider) {
  if (!provider) return { attempted: false, state: 'not-advertised' };
  if (process.platform === 'win32') {
    const setupKey = String(provider.setup_key || '');
    if (!setupKey) return { attempted: false, state: 'setup-key-unavailable', detail: 'Server did not advertise a NetBird setup key.' };
    const result = await bundledNetbird.start({ resourcesPath: resources, packaged: true, userData, setupKey, managementUrl: provider.management_url || '' });
    return { attempted: true, ...result };
  }
  if (process.platform === 'linux') {
    const current = await netbirdContainer.status();
    if (current.ok && current.configured) return { attempted: false, state: 'already-connected', clientInstalled: true, transport: 'container' };
    const setupKey = String(provider.setup_key || '');
    if (!setupKey) return { attempted: false, state: 'setup-key-unavailable', clientInstalled: current.clientInstalled !== false, transport: 'container', detail: 'Server did not advertise a NetBird setup key.' };
    if (!current.ok && current.clientInstalled === false) return { attempted: false, state: current.state || 'client-missing', clientInstalled: false, transport: 'container', detail: current.detail || 'Docker Engine is not available for the NetBird container.' };
    debugLog('info', 'netbird', 'Attempting automatic NetBird enrollment', { managementUrl: provider.management_url || 'default', setupKey: '[ephemeral]', transport: 'container' });
    const joined = await netbirdContainer.enroll(setupKey, provider.management_url || '');
    if (!joined.ok) {
      debugLog('warning', 'netbird', 'Container NetBird enrollment failed', { detail: joined.detail || '', state: joined.state || '' });
      return { attempted: true, state: joined.state || 'failed', clientInstalled: joined.clientInstalled !== false, transport: 'container', detail: joined.detail || 'NetBird enrollment failed.' };
    }
    return { attempted: true, state: 'enrolled', clientInstalled: true, transport: 'container' };
  }
  const status = await runCli('netbird', ['status', '--json'], 7000);
  const statusText = `${status.stdout} ${status.stderr}`;
  if (status.ok && /\bconnected\b/i.test(statusText) && !/(disconnected|not\s+connected)/i.test(statusText)) return { attempted: false, state: 'already-connected', clientInstalled: true };
  if (!status.ok && status.code === 'ENOENT') return { attempted: false, state: 'client-missing', clientInstalled: false, detail: 'NetBird CLI is not installed on this client.' };
  const setupKey = String(provider.setup_key || '');
  if (!setupKey) return { attempted: false, state: 'setup-key-unavailable', clientInstalled: status.code !== 'ENOENT', detail: 'Server did not advertise a NetBird setup key.' };
  const tmp = path.join(os.tmpdir(), `pcga-netbird-${process.pid}-${crypto.randomUUID()}.key`);
  try {
    fs.writeFileSync(tmp, `${setupKey}
`, { mode: 0o600 });
    const args = ['up', '--setup-key-file', tmp];
    if (provider.management_url) args.push('--management-url', String(provider.management_url));
    debugLog('info', 'netbird', 'Attempting automatic NetBird enrollment', { managementUrl: provider.management_url || 'default', setupKey: '[ephemeral]' });
    const up = await runCli('netbird', args, 45000);
    if (!up.ok) {
      debugLog('warning', 'netbird', 'Automatic NetBird enrollment failed', { code: up.code || '', error: up.message || '', stderr: up.stderr.slice(0, 500) });
      return { attempted: true, state: 'failed', clientInstalled: true, detail: (up.stderr || up.message || 'netbird up failed').trim().slice(0, 500) };
    }
    debugLog('info', 'netbird', 'Automatic NetBird enrollment completed');
    return { attempted: true, state: 'enrolled', clientInstalled: true };
  } finally {
    try { fs.unlinkSync(tmp); } catch (_) {}
  }
}
async function autoEnrollZeroTier(provider) {
  if (!provider) return { attempted: false, state: 'not-advertised' };
  const networkId = String(provider.network_id || '').trim().toLowerCase();
  if (!/^[0-9a-f]{16}$/.test(networkId)) return { attempted: false, state: 'network-id-unavailable', detail: 'Server did not advertise a valid ZeroTier network ID.' };
  const listed = await runCli('zerotier-cli', ['-j', 'listnetworks'], 7000);
  if (!listed.ok && listed.code === 'ENOENT') return { attempted: false, state: 'client-missing', clientInstalled: false, detail: 'ZeroTier CLI is not installed on this client.' };
  try {
    const parsed = JSON.parse(listed.stdout || '[]');
    const rows = Array.isArray(parsed) ? parsed : [];
    const existing = rows.find(x => String(x.nwid || x.id || '').toLowerCase() === networkId);
    if (existing && String(existing.status || '').toUpperCase() === 'OK') return { attempted: false, state: 'already-connected', clientInstalled: true, networkId };
  } catch (_) {}
  debugLog('info', 'zerotier', 'Attempting automatic ZeroTier network join', { networkId });
  const joined = await runCli('zerotier-cli', ['join', networkId], 15000);
  if (!joined.ok) {
    debugLog('warning', 'zerotier', 'Automatic ZeroTier join failed', { networkId, code: joined.code || '', error: joined.message || '', stderr: joined.stderr.slice(0, 500) });
    return { attempted: true, state: 'failed', clientInstalled: listed.code !== 'ENOENT', networkId, detail: (joined.stderr || joined.message || 'zerotier-cli join failed').trim().slice(0, 500) };
  }
  const output = `${joined.stdout} ${joined.stderr}`;
  return { attempted: true, state: /ACCESS_DENIED/i.test(output) ? 'awaiting-authorization' : 'joined', clientInstalled: true, networkId };
}
async function autoEnrollRemoteProviders(providers = {}) {
  // NetBird is the normal PCGA remote transport. ZeroTier is enrolled as a secondary path when advertised.
  const enrollment = {};
  enrollment.netbird = await autoEnrollNetBird(providers.netbird);
  enrollment.zerotier = await autoEnrollZeroTier(providers.zerotier);
  if (providers.tailscale) enrollment.tailscale = { attempted: false, state: 'system-managed', detail: 'Tailscale remains a system-managed compatibility transport.' };
  return enrollment;
}

function debugLogPath() { return path.join(userData, 'client-debug.log'); }
function safePairingSummary(paired = readPairing()) {
  if (!paired) return null;
  return {
    name: paired.name || '', host: paired.host || '', port: paired.port || PORT,
    version: paired.version || '', controlUrl: paired.controlUrl || '', portalUrl: paired.portalUrl || '',
    moonlightUrl: paired.moonlightUrl || '', caSha256: paired.caSha256 || '',
    leafFingerprint256: paired.leafFingerprint256 || '',
    moonlightLeafFingerprint256: paired.moonlightLeafFingerprint256 || '',
    bootstrapSource: paired.bootstrapSource || '', pairedAt: paired.pairedAt || '',
    remote: paired.remote || null, remoteProviders: pairedRemoteProviders(paired), remoteEnrollment: paired.remoteEnrollment || null, preferredRemoteProvider: paired.preferredRemoteProvider || 'netbird', connectionMode: paired.connectionMode || '', connectUrl: paired.connectUrl || '', uiMode: paired.uiMode || ''
  };
}
function rotateDebugFileIfNeeded() {
  try {
    const file = debugLogPath();
    if (fs.existsSync(file) && fs.statSync(file).size > DEBUG_FILE_MAX_BYTES) {
      const previous = `${file}.1`;
      try { fs.unlinkSync(previous); } catch (_) {}
      fs.renameSync(file, previous);
    }
  } catch (_) {}
}
function debugLog(level, category, message, details = null) {
  const entry = { ts: new Date().toISOString(), level: String(level || 'info'), category: String(category || 'client'), message: String(message || ''), details };
  debugEntries.push(entry);
  if (debugEntries.length > DEBUG_LOG_LIMIT) debugEntries = debugEntries.slice(-DEBUG_LOG_LIMIT);
  const rendered = `[${entry.ts}] ${entry.level.toUpperCase()} ${entry.category}: ${entry.message}${details == null ? '' : ` ${JSON.stringify(details)}`}\n`;
  try {
    fs.mkdirSync(path.dirname(debugLogPath()), { recursive: true });
    rotateDebugFileIfNeeded();
    fs.appendFileSync(debugLogPath(), rendered, { mode: 0o600 });
  } catch (_) {}
  event('debug', 'pcga:debug-log', entry);
  return entry;
}
function debugSnapshot() {
  return {
    clientVersion: CLIENT_VERSION, platform: process.platform, arch: process.arch,
    engine: 'WebView2', node: process.versions.node,
    userData, logPath: debugLogPath(), paired: safePairingSummary(),
    trustedHost, trustedHosts: [...trustedHosts], trustedFingerprints: [...trustedFingerprints], activeAccessMode, activePortalUrl, activeUiMode, entries: debugEntries
  };
}

function statePath() { return path.join(userData, 'paired-server.json'); }
function clientIdPath() { return path.join(userData, 'client-id'); }
function getOrCreateClientId() {
  try {
    const file = clientIdPath();
    const existing = fs.existsSync(file) ? fs.readFileSync(file, 'utf8').trim() : '';
    if (/^[0-9a-f-]{20,}$/i.test(existing)) return existing;
    const value = crypto.randomUUID();
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, `${value}
`, { mode: 0o600 });
    return value;
  } catch (_) { return crypto.randomUUID(); }
}
function readPairing() {
  try { return JSON.parse(fs.readFileSync(statePath(), 'utf8')); } catch (_) { return null; }
}
function writePairing(value) {
  fs.mkdirSync(path.dirname(statePath()), { recursive: true });
  fs.writeFileSync(statePath(), JSON.stringify(value, null, 2) + '\n', { mode: 0o600 });
}
function clearPairing() { try { fs.unlinkSync(statePath()); } catch (_) {} trustedFingerprints = new Set(); trustedHost = null; trustedHosts = new Set(); debugLog('info', 'pairing', 'Saved pairing cleared'); }
function sha256(buf) { return crypto.createHash('sha256').update(buf).digest('hex'); }
function normalizedFp(value) { return String(value || '').replace(/:/g, '').toLowerCase(); }

function requestText(url, opts = {}) {
  return new Promise((resolve, reject) => {
    const u = new URL(url);
    const lib = u.protocol === 'https:' ? https : http;
    const expectedFingerprint = normalizedFp(opts.expectedFingerprint || '');
    const requestOptions = {
      method: opts.method || 'GET',
      timeout: opts.timeout || 1800,
      rejectUnauthorized: opts.rejectUnauthorized !== false,
      ca: opts.ca,
      agent: opts.agent,
      localAddress: opts.localAddress,
      signal: opts.signal,
      headers: { 'Accept': '*/*', ...(opts.headers || {}) }
    };
    if (u.protocol === 'https:' && expectedFingerprint) {
      requestOptions.checkServerIdentity = (hostname, cert) => {
        const identityError = opts.allowPinnedAlias ? undefined : tls.checkServerIdentity(hostname, cert);
        if (identityError) return identityError;
        const presented = normalizedFp(cert?.fingerprint256 || cert?.fingerprint || (cert?.raw ? sha256(cert.raw) : ''));
        if (!presented || presented !== expectedFingerprint) {
          const error = new Error(`PCGA TLS certificate pin mismatch for ${hostname}`);
          error.code = 'ERR_PCGA_CERT_PIN_MISMATCH';
          return error;
        }
        return undefined;
      };
    }
    const req = lib.request(u, requestOptions, res => {
      const chunks = [];
      let size = 0;
      res.on('data', c => { size += c.length; if (size < 1024 * 1024) chunks.push(c); });
      res.on('error', reject);
      res.on('end', () => resolve({ status: res.statusCode || 0, headers: res.headers, body: Buffer.concat(chunks).toString('utf8') }));
    });
    req.on('timeout', () => req.destroy(new Error('timeout')));
    req.on('error', reject);
    if (opts.stream) {
      pipeline(opts.stream, req).catch(reject);
      return;
    }
    if (opts.body) req.write(opts.body);
    req.end();
  });
}

function send(channel, payload) {
  event('main', channel, payload);
}

async function probe(host, port = PORT) {
  const base = `http://${host}:${port}`;
  try {
    const r = await requestText(`${base}/api/status`, { timeout: 900 });
    if (r.status !== 200) return null;
    const body = JSON.parse(r.body);
    const ids = Array.isArray(body.tools) ? body.tools.map(x => x.id) : [];
    if (!body.version || !ids.includes('jellyfin')) return null;
    const result = {
      name: 'PC Game Archive', host, port, version: String(body.version), url: `${base}/`,
      controlUrl: `${base}/`, source: 'scan', pairingPort: PAIRING_PORT,
      securePortalUrl: `https://${host}:${HTTPS_PORT}/`, moonlightUrl: `https://${host}:${MOONLIGHT_HTTPS_PORT}/`
    };
    debugLog('info', 'discovery', 'Validated PCGA server', { host, port, version: result.version });
    return result;
  } catch (_) { return null; }
}

async function subnetScan(generation) {
  const candidates = localCandidates(os.networkInterfaces(), readPairing()?.host);
  if (!candidates.length) return [];
  send('pcga:status', `mDNS search active • checking ${candidates.length} local addresses as fallback…`);
  const found = [];
  let index = 0;
  const workers = Array.from({length: 32}, async () => {
    while (generation === scanAbort && index < candidates.length) {
      const host = candidates[index++];
      const result = await probe(host);
      if (result) { found.push(result); send('pcga:server', result); }
    }
  });
  await Promise.all(workers);
  return found;
}

function startBonjour() {
  if (browser) return;
  const bonjour = new Bonjour();
  browser = bonjour.find({ type: SERVICE_TYPE, protocol: 'tcp' }, async service => {
    const host = (service.referer && service.referer.address) || service.addresses?.find(a => /^\d+\.\d+\.\d+\.\d+$/.test(a));
    if (!host) return;
    const result = await probe(host, service.port || PORT);
    if (result) {
      result.name = service.name || result.name;
      result.source = 'mdns';
      if (service.txt?.pairing_port) result.pairingPort = Number(service.txt.pairing_port) || PAIRING_PORT;
      if (service.txt?.https_port) result.securePortalUrl = `https://${host}:${Number(service.txt.https_port) || HTTPS_PORT}/`;
      if (service.txt?.moonlight_port) result.moonlightUrl = `https://${host}:${Number(service.txt.moonlight_port) || MOONLIGHT_HTTPS_PORT}/`;
      send('pcga:server', result);
    }
  });
  lifecycle.once('shutdown', () => { try { browser?.stop(); bonjour.destroy(); } catch (_) {} });
}

async function discover() {
  const generation = ++scanAbort;
  debugLog('info', 'discovery', 'Starting PCGA discovery', { generation });
  startBonjour();
  const quick = [];
  for (const host of ['pcga.local', 'pc-game-archive.local']) {
    const result = await probe(host);
    if (result) { result.source = 'hostname'; quick.push(result); send('pcga:server', result); }
  }
  subnetScan(generation).catch(() => {});
  return quick;
}

async function getPeerFingerprint(host, port, caPem) {
  return await new Promise((resolve, reject) => {
    const socket = tls.connect({ host, port, ca: caPem || undefined, rejectUnauthorized: !!caPem, servername: net.isIP(host) ? undefined : host }, () => {
      try {
        const cert = socket.getPeerCertificate(true);
        const fp = normalizedFp(cert.fingerprint256 || cert.fingerprint || '');
        socket.end();
        if (!fp) reject(new Error('No TLS fingerprint returned'));
        else { debugLog('info', 'tls', 'Read peer certificate fingerprint', { host, port, fingerprint256: fp }); resolve(fp); }
      } catch (e) { socket.destroy(); reject(e); }
    });
    socket.setTimeout(2500, () => socket.destroy(new Error('TLS timeout')));
    socket.on('error', reject);
  });
}

async function bootstrapCertificate(server, uiMode = 'desktop') {
  const host = server.host || new URL(server.url).hostname;
  const pairingPort = Number(server.pairingPort || PAIRING_PORT);
  let caPem = '';
  let securePortalUrl = server.securePortalUrl || `https://${host}:${HTTPS_PORT}/`;
  let moonlightUrl = server.moonlightUrl || `https://${host}:${MOONLIGHT_HTTPS_PORT}/`;
  let source = 'legacy';
  let remote = null;
  let remoteProviders = {};
  let remoteEnrollment = {};

  try {
    const requestedUiMode = normalizeUiMode(uiMode);
    const body = JSON.stringify(buildBootstrapRequest(requestedUiMode, `tauri-${process.platform}`));
    const r = await requestText(`http://${host}:${pairingPort}/v1/bootstrap`, {
      method: 'POST', timeout: 2500, body,
      headers: { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(body) }
    });
    if (r.status === 200) {
      const data = JSON.parse(r.body);
      caPem = String(data.ca_pem || '');
      securePortalUrl = data.portal_url || securePortalUrl;
      moonlightUrl = data.moonlight_url || moonlightUrl;
      remoteProviders = collectRemoteProviders(data);
      remoteEnrollment = await autoEnrollRemoteProviders(remoteProviders);
      const preferred = preferredRemoteProvider(remoteProviders);
      remote = preferred?.provider || null;
      source = 'pairing-agent';
    }
  } catch (e) { debugLog('warning', 'pairing', 'Pairing bootstrap agent request failed', { host, pairingPort, error: e?.message || String(e) }); }

  if (!caPem) {
    try {
      const r = await requestText(`http://${host}:${server.port || PORT}/pcga-ca.crt`, { timeout: 1800 });
      if (r.status === 200 && /BEGIN CERTIFICATE/.test(r.body)) { caPem = r.body; source = 'portal-ca'; }
    } catch (e) { debugLog('warning', 'pairing', 'Portal CA fallback request failed', { host, error: e?.message || String(e) }); }
  }

  debugLog('info', 'pairing', 'Certificate bootstrap result', { host, source, hasCa: !!caPem, securePortalUrl, moonlightUrl, remoteProviders: sanitizeRemoteProviders(remoteProviders), remoteEnrollment });

  let leafFingerprint256 = '';
  let moonlightLeafFingerprint256 = '';
  if (caPem) {
    const u = new URL(securePortalUrl);
    leafFingerprint256 = await getPeerFingerprint(u.hostname, Number(u.port || 443), caPem);
    try {
      const m = new URL(moonlightUrl);
      moonlightLeafFingerprint256 = await getPeerFingerprint(m.hostname, Number(m.port || 443), caPem);
    } catch (e) { debugLog('warning', 'tls', 'Moonlight-Web TLS fingerprint unavailable', { moonlightUrl, error: e?.message || String(e) }); }
  }

  return {
    caPem,
    caSha256: caPem ? sha256(Buffer.from(caPem)) : '',
    leafFingerprint256,
    moonlightLeafFingerprint256,
    securePortalUrl,
    moonlightUrl,
    bootstrapSource: source,
    remote,
    remoteProviders: sanitizeRemoteProviders(remoteProviders),
    remoteEnrollment
  };
}

async function pairServer(server, uiMode = 'desktop') {
  const normalized = typeof server === 'string' ? { url: server } : { ...(server || {}) };
  if (!normalized.host && normalized.url) normalized.host = new URL(normalized.url).hostname;
  if (!normalized.port) {
    const parsed = new URL(normalized.url || `http://${normalized.host}:${PORT}/`);
    normalized.port = parsed.protocol === 'http:' ? Number(parsed.port || PORT) : PORT;
  }
  const requestedUiMode = normalizeUiMode(uiMode);
  activeUiMode = requestedUiMode;
  debugLog('info', 'pairing', 'Pairing requested', { host: normalized.host, port: normalized.port, url: normalized.url || '', uiMode: requestedUiMode });
  const verified = await probe(normalized.host, normalized.port);
  if (!verified) throw new Error('PCGA server did not pass /api/status validation');
  const cert = await bootstrapCertificate({ ...verified, ...normalized }, requestedUiMode);
  const paired = {
    name: normalized.name || verified.name,
    host: verified.host,
    port: verified.port,
    version: verified.version,
    controlUrl: verified.controlUrl,
    portalUrl: cert.caPem ? cert.securePortalUrl : verified.url,
    moonlightUrl: cert.moonlightUrl,
    caPem: cert.caPem,
    caSha256: cert.caSha256,
    leafFingerprint256: cert.leafFingerprint256,
    moonlightLeafFingerprint256: cert.moonlightLeafFingerprint256,
    bootstrapSource: cert.bootstrapSource,
    remote: cert.remote || null,
    remoteProviders: cert.remoteProviders || {},
    remoteEnrollment: cert.remoteEnrollment || {},
    preferredRemoteProvider: 'netbird',
    uiMode: requestedUiMode,
    pairedAt: new Date().toISOString()
  };
  writePairing(paired);
  refreshTrustedPairing(paired);
  activeAccessMode = 'local';
  activePortalUrl = paired.portalUrl || '';
  const result = { ...paired, connectUrl: paired.portalUrl, connectionMode: 'local', uiMode: requestedUiMode };
  debugLog('info', 'pairing', 'Pairing saved', safePairingSummary(result));
  return result;
}

async function setNetbirdProxy(hostname = '') {
  proxyUrl = await setProxyHost(hostname, bundledNetbird.PORT);
  proxyHost = hostname;
}
async function validateNativeNetbird(paired) {
  if (process.platform !== 'win32' || !paired.caPem || !paired.leafFingerprint256 || !paired.portalUrl) return null;
  const base = new URL(paired.portalUrl);
  if (base.protocol !== 'https:' || base.hostname !== paired.host || !net.isIPv4(base.hostname)) return null;
  const programFiles = process.env.ProgramFiles || 'C:\\Program Files';
  const netbird = path.join(programFiles, 'NetBird', 'netbird.exe');
  const result = await runCli(netbird, ['status', '--json'], 2300);
  if (!result.ok) return null;
  const status = JSON.parse(result.stdout);
  const localAddress = String(status.netbirdIp || '').split('/')[0];
  const route = `${base.hostname}/32`;
  if (!status.management?.connected || !status.signal?.connected || !net.isIPv4(localAddress)
      || !status.peers?.details?.some(peer => peer.networks?.includes(route))) return null;

  const target = new URL('/api/status', base.origin);
  const response = await requestText(target.toString(), {
    timeout: 5500, agent: false, localAddress, ca: paired.caPem, expectedFingerprint: paired.leafFingerprint256,
    headers: { Accept: 'application/json' }
  });
  if (response.status !== 200) return null;
  const body = JSON.parse(response.body || '{}');
  if (!body.version || !Array.isArray(body.tools) || !body.tools.some(tool => tool.id === 'jellyfin')) return null;
  return { portalUrl: base.toString(), version: String(body.version) };
}

async function validateRemoteStatus(paired, providerName, provider) {
  const raw = String(provider?.portal_url || provider?.portalUrl || '');
  if (!raw) return null;
  const base = new URL(raw);
  if (base.protocol !== 'https:') throw new Error(`${REMOTE_PROVIDER_LABELS[providerName] || providerName} remote endpoint must use HTTPS`);
  const target = new URL('/api/status', base.origin);
  const usePublicTls = providerName === 'tailscale' && base.hostname.endsWith('.ts.net');
  const useBundledNetbird = providerName === 'netbird' && process.platform === 'win32';
  if (!usePublicTls && (!paired.caPem || !paired.leafFingerprint256)) {
    throw new Error('The private endpoint requires an existing appliance certificate pin.');
  }
  if (useBundledNetbird && base.hostname !== proxyHost) throw new Error('The private tunnel was not configured for this endpoint.');
  const r = await requestText(target.toString(), {
    timeout: 5500,
    signal: AbortSignal.timeout(6500),
    agent: useBundledNetbird ? new SocksProxyAgent(`socks5h://127.0.0.1:${bundledNetbird.PORT}`, { timeout: 5500 }) : undefined,
    ca: usePublicTls ? undefined : paired.caPem,
    expectedFingerprint: usePublicTls ? '' : paired.leafFingerprint256,
    allowPinnedAlias: useBundledNetbird,
    headers: { Accept: 'application/json' }
  });
  if (r.status !== 200) return null;
  const body = JSON.parse(r.body || '{}');
  const ids = Array.isArray(body.tools) ? body.tools.map(x => x.id) : [];
  if (!body.version || !ids.includes('jellyfin')) return null;
  return { version: String(body.version), portalUrl: base.toString(), providerName };
}

async function refreshRemoteConfiguration(paired, uiMode = paired?.uiMode || 'desktop') {
  if (!paired?.host) return paired;
  try {
    const requestedUiMode = normalizeUiMode(uiMode);
    const body = JSON.stringify(buildBootstrapRequest(requestedUiMode, `tauri-${process.platform}`));
    const r = await requestText(`http://${paired.host}:${PAIRING_PORT}/v1/bootstrap`, {
      method: 'POST', timeout: 5000, body,
      headers: { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(body) }
    });
    if (r.status !== 200) return paired;
    const data = JSON.parse(r.body || '{}');
    const transientProviders = collectRemoteProviders(data);
    const enrollment = await autoEnrollRemoteProviders(transientProviders);
    const storedProviders = sanitizeRemoteProviders(transientProviders);
    if (Object.keys(storedProviders).length) {
      paired.remoteProviders = storedProviders;
      paired.remoteEnrollment = enrollment;
      paired.preferredRemoteProvider = 'netbird';
      const preferred = preferredRemoteProvider(storedProviders);
      paired.remote = preferred?.provider || null; // compatibility with <=0.2.5 UI/state
      paired.uiMode = requestedUiMode;
      writePairing(paired);
      refreshTrustedPairing(paired);
      debugLog('info', 'remote', 'Refreshed remote provider configuration from local pairing agent', { providers: storedProviders, enrollment });
    }
  } catch (e) {
    debugLog('warning', 'remote', 'Unable to refresh remote provider configuration', { error: e?.message || String(e) });
  }
  return paired;
}

async function validatePaired(paired, uiMode = paired?.uiMode || 'desktop') {
  if (!paired?.host) return null;
  const requestedUiMode = normalizeUiMode(uiMode);
  activeUiMode = requestedUiMode;
  paired.uiMode = requestedUiMode;
  debugLog('info', 'pairing', 'Validating remembered server', { host: paired.host, portalUrl: paired.portalUrl || '', remoteProviders: pairedRemoteProviders(paired), uiMode: requestedUiMode });
  try {
    const p = await probe(paired.host, paired.port || PORT);
    if (p) {
      if (paired.caPem && paired.portalUrl?.startsWith('https://')) {
        const u = new URL(paired.portalUrl);
        const fp = await getPeerFingerprint(u.hostname, Number(u.port || 443), paired.caPem);
        if (paired.leafFingerprint256 && fp !== normalizedFp(paired.leafFingerprint256)) throw new Error('Server TLS certificate changed');
        paired.leafFingerprint256 = fp;
      }
      const providers = pairedRemoteProviders(paired);
      if (!providers.netbird || !remoteProviderReady(providers.netbird)) paired = await refreshRemoteConfiguration(paired, requestedUiMode);
      refreshTrustedPairing(paired);
      if (process.platform === 'win32') await setNetbirdProxy();
      activeAccessMode = 'local';
      activePortalUrl = paired.portalUrl || p.url;
      writePairing(paired);
      const result = { ...paired, connectUrl: activePortalUrl, connectionMode: 'local', uiMode: requestedUiMode };
      debugLog('info', 'pairing', 'Remembered server validation passed over LAN', { host: paired.host, leafFingerprint256: paired.leafFingerprint256 || '', remoteProviders: pairedRemoteProviders(paired) });
      return result;
    }
  } catch (e) {
    debugLog('warning', 'pairing', 'LAN validation failed; trying private overlay transports', { host: paired.host, error: e?.message || String(e) });
  }

  try {
    const native = await validateNativeNetbird(paired);
    if (native) {
      await setNetbirdProxy();
      refreshTrustedPairing(paired);
      activeAccessMode = 'netbird-native';
      activePortalUrl = native.portalUrl;
      debugLog('info', 'netbird', 'Remembered server validation passed over Windows NetBird', { portalUrl: native.portalUrl });
      return { ...paired, version: native.version, connectUrl: native.portalUrl, connectionMode: 'netbird', uiMode: requestedUiMode };
    }
  } catch (e) {
    debugLog('warning', 'netbird', 'Windows NetBird validation failed', { error: e?.message || String(e), code: e?.code || '' });
  }

  const providers = pairedRemoteProviders(paired);
  for (const name of REMOTE_PROVIDER_ORDER) {
    const provider = providers[name];
    if (!provider?.portal_url) continue;
    try {
      if (name === 'netbird' && process.platform === 'win32') {
        const tunnel = await bundledNetbird.start({ resourcesPath: resources, packaged: true, userData });
        if (!tunnel.ok) throw new Error(tunnel.detail || 'Bundled NetBird could not start');
        await setNetbirdProxy(new URL(provider.portal_url).hostname);
      } else if (process.platform === 'win32') await setNetbirdProxy();
      const remote = await validateRemoteStatus(paired, name, provider);
      if (remote) {
        activeAccessMode = name;
        activePortalUrl = remote.portalUrl;
        refreshTrustedPairing(paired);
        writePairing(paired);
        const result = { ...paired, version: remote.version || paired.version, connectUrl: remote.portalUrl, connectionMode: name, uiMode: requestedUiMode };
        debugLog('info', name, `Remembered server validation passed over ${REMOTE_PROVIDER_LABELS[name] || name}`, { portalUrl: remote.portalUrl, provider });
        return result;
      }
    } catch (e) {
      debugLog('warning', name, `${REMOTE_PROVIDER_LABELS[name] || name} remote validation failed`, { provider, error: e?.message || String(e), code: e?.code || '' });
    }
  }
  if (process.platform === 'win32') await setNetbirdProxy();
  return null;
}

function diagnosticsRequestConfig() {
  const paired = readPairing();
  if (!paired?.portalUrl) throw new Error('No paired PCGA server');
  const providers = pairedRemoteProviders(paired);
  const activeProvider = activeAccessMode !== 'local' ? providers[activeAccessMode] : null;
  const remoteUrl = activeProvider?.portal_url || activeProvider?.portalUrl || '';
  const useRemote = activeAccessMode !== 'local' && !!remoteUrl;
  const base = new URL(useRemote ? remoteUrl : paired.portalUrl);
  if (base.protocol !== 'https:') throw new Error('Server diagnostics require an HTTPS PCGA portal');
  if (!useRemote) {
    if (!paired.caPem) throw new Error('Paired server has no PCGA CA certificate');
    if (!paired.leafFingerprint256) throw new Error('Paired server has no pinned portal certificate');
  }
  const usePublicRemoteTls = useRemote && activeAccessMode === 'tailscale' && base.hostname.endsWith('.ts.net');
  return { paired, base, useRemote, usePublicRemoteTls };
}

async function serverDiagnosticsRequest(pathname, query = null) {
  const { paired, base, useRemote, usePublicRemoteTls } = diagnosticsRequestConfig();
  const target = new URL(pathname, base.origin);
  if (query) for (const [key, value] of Object.entries(query)) target.searchParams.set(key, String(value));
  let response;
  try {
    response = await requestText(target.toString(), {
      timeout: 28000,
      ca: usePublicRemoteTls ? undefined : paired.caPem,
      expectedFingerprint: usePublicRemoteTls ? '' : paired.leafFingerprint256,
      headers: { 'Accept': 'application/json' }
    });
  } catch (error) {
    debugLog('error', 'server-diagnostics', 'Server diagnostics request failed', { url: target.toString(), error: error?.message || String(error), code: error?.code || '' });
    throw error;
  }
  let body;
  try { body = JSON.parse(response.body || '{}'); }
  catch (_) { throw new Error(`Server diagnostics returned invalid JSON (HTTP ${response.status})`); }
  if (response.status < 200 || response.status >= 300) {
    const detail = body?.detail || body?.error || `HTTP ${response.status}`;
    throw new Error(`Server diagnostics error: ${detail}`);
  }
  return body;
}

async function getServerDiagnosticsCatalog() {
  return serverDiagnosticsRequest('/api/diagnostics/catalog');
}

async function getServerDiagnosticsLog(serviceId, lines = 160, seconds = 900) {
  const id = String(serviceId || '').slice(0, 200);
  if (!id) throw new Error('Diagnostics service id is required');
  const boundedLines = Math.max(20, Math.min(1000, Number(lines) || 160));
  const boundedSeconds = Math.max(15, Math.min(86400, Number(seconds) || 900));
  return serverDiagnosticsRequest('/api/diagnostics/logs', { service: id, lines: boundedLines, seconds: boundedSeconds });
}

function portalSettings(url, uiMode) {
  const target = new URL(url);
  if (!['http:', 'https:'].includes(target.protocol) || target.username || target.password) {
    throw new Error('Invalid portal URL');
  }
  const paired = readPairing();
  activeUiMode = normalizeUiMode(uiMode);
  const staysOnNativePortal = activeAccessMode === 'netbird-native' && new URL(activePortalUrl).origin === target.origin;
  if (!staysOnNativePortal) {
    activeAccessMode = 'local';
    for (const [name, provider] of Object.entries(pairedRemoteProviders(paired || {}))) {
      try {
        if (provider?.portal_url && new URL(provider.portal_url).hostname === target.hostname) {
          activeAccessMode = name;
          break;
        }
      } catch (_) {}
    }
  }
  const modeHosts = new Set([target.hostname, paired?.host].filter(Boolean));
  for (const provider of Object.values(pairedRemoteProviders(paired || {}))) {
    for (const raw of [provider?.portal_url, provider?.moonlight_url]) {
      try { if (raw) modeHosts.add(new URL(raw).hostname); } catch (_) {}
    }
  }
  activePortalUrl = withUiMode(target.toString(), activeUiMode);
  debugLog('info', 'navigation', 'Loading portal', { url: activePortalUrl, accessMode: activeAccessMode, uiMode: activeUiMode });
  return {
    url: activePortalUrl,
    mode: activeUiMode,
    modeHosts: [...modeHosts],
    pinHosts: [...trustedHosts],
    fingerprints: [...trustedFingerprints],
    proxyUrl: target.hostname === proxyHost ? proxyUrl : ''
  };
}

handle('discover', discover);
handle('get-paired', readPairing);
handle('validate-paired', uiMode => validatePaired(readPairing(), uiMode));
handle('pair-server', pairServer);
handle('forget-paired', async () => {
  clearPairing();
  await setNetbirdProxy();
  return true;
});
handle('remote-refresh', uiMode => {
  const paired = readPairing();
  if (!paired) throw new Error('No paired PCGA server');
  return refreshRemoteConfiguration(paired, uiMode);
});
handle('connect', portalSettings);
handle('debug-snapshot', debugSnapshot);
handle('debug-clear', () => {
  debugEntries = [];
  fs.writeFileSync(debugLogPath(), '', { mode: 0o600 });
  debugLog('info', 'debug', 'Debug log cleared');
  return debugSnapshot();
});
handle('debug-log-path', () => {
  const file = debugLogPath();
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.closeSync(fs.openSync(file, 'a', 0o600));
  return file;
});
handle('debug-server-catalog', getServerDiagnosticsCatalog);
handle('debug-server-log', getServerDiagnosticsLog);
handle('portal-log', (level, message, details) => debugLog(level, 'webview2', message, details));

const remembered = readPairing();
if (remembered?.host) {
  activeUiMode = normalizeUiMode(remembered.uiMode || 'desktop');
  refreshTrustedPairing(remembered);
}
debugLog('info', 'startup', 'PCGA Client ready', { version: CLIENT_VERSION, engine: 'WebView2', node: process.versions.node, platform: process.platform, arch: process.arch, userData });
registerOpticalIngest({
  getConnection: () => {
    const { paired, base, usePublicRemoteTls } = diagnosticsRequestConfig();
    if (!usePublicRemoteTls && (!paired.caPem || !paired.leafFingerprint256)) {
      throw new Error('Pair this client with a PCGA server before importing a disc.');
    }
    return {
      base,
      requestText,
      ca: usePublicRemoteTls ? undefined : paired.caPem,
      expectedFingerprint: usePublicRemoteTls ? undefined : paired.leafFingerprint256,
      socksPort: process.platform === 'win32' && activeAccessMode === 'netbird' ? bundledNetbird.PORT : null
    };
  }
});
lifecycle.on('shutdown', () => bundledNetbird.stop());
start();
