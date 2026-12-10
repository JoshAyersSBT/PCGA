(() => {
  const serversEl = document.getElementById('servers');
  const statusEl = document.getElementById('status');
  const emptyEl = document.getElementById('empty');
  const platformEl = document.getElementById('platform');
  const manualDialog = document.getElementById('manual-dialog');
  const manualUrl = document.getElementById('manual-url');
  const forgetBtn = document.getElementById('forget');
  const debugBtn = document.getElementById('debug');
  const remoteBtn = document.getElementById('remote');
  const remoteDialog = document.getElementById('remote-dialog');
  const remoteSummary = document.getElementById('remote-summary');
  const remoteDetails = document.getElementById('remote-details');
  const uiModeBtn = document.getElementById('ui-mode');
  const uiModeDialog = document.getElementById('ui-mode-dialog');
  const known = new Map();
  let emptyTimer = null;
  let paired = null;
  const bridge = window.pcga || window.PCGA;
  const isAndroid = !!window.PCGA && !window.pcga;
  const platformName = typeof bridge?.platform === 'string' ? bridge.platform : (typeof bridge?.getPlatform === 'function' ? bridge.getPlatform() : 'browser');
  const startupParams = new URLSearchParams(window.location.search);
  const navigationError = startupParams.get('loadError') || '';
  const UI_MODE_KEY = 'pcga-client-ui-mode';
  const UI_MODES = new Set(['tv', 'tablet', 'desktop', 'mobile']);
  const defaultUiMode = isAndroid ? 'tv' : 'desktop';
  const normalizeUiMode = (value) => UI_MODES.has(String(value || '').toLowerCase()) ? String(value).toLowerCase() : defaultUiMode;
  let uiMode = normalizeUiMode(localStorage.getItem(UI_MODE_KEY));
  if (debugBtn && bridge?.openDebug) debugBtn.classList.remove('hidden');

  const maybe = async (value) => (value && typeof value.then === 'function') ? await value : value;
  const invoke = async (name, ...args) => bridge && typeof bridge[name] === 'function' ? await maybe(bridge[name](...args)) : null;
  function decode(value) {
    if (!value) return null;
    if (typeof value === 'object') return value;
    try { return JSON.parse(String(value)); } catch (_) { return null; }
  }

  const REMOTE_ORDER = ['netbird', 'zerotier', 'tailscale'];
  const REMOTE_LABEL = {netbird:'NetBird',zerotier:'ZeroTier',tailscale:'Tailscale'};
  function remoteProvidersOf(value = paired) {
    if (value?.remoteProviders && typeof value.remoteProviders === 'object') return value.remoteProviders;
    if (value?.remote_providers && typeof value.remote_providers === 'object') return value.remote_providers;
    if (value?.remote && typeof value.remote === 'object') return {tailscale:value.remote};
    return {};
  }
  function providerReady(p) {
    if (!p) return false;
    const state=String(p.state||'').toLowerCase();
    return !!(p.portal_url||p.portalUrl) && (p.configured===true || ['ready','connected','online','ok'].includes(state));
  }
  function bestRemote(value = paired) {
    const providers=remoteProvidersOf(value);
    for (const name of REMOTE_ORDER) if (providerReady(providers[name])) return {name,provider:providers[name]};
    for (const name of REMOTE_ORDER) if (providers[name]) return {name,provider:providers[name]};
    return null;
  }
  function remoteStatusText(value = paired) {
    const providers=remoteProvidersOf(value);
    const ready=REMOTE_ORDER.filter(name=>providerReady(providers[name]));
    if (ready.length) return `${ready.map(name=>REMOTE_LABEL[name]).join(' + ')} ready`;
    const advertised=REMOTE_ORDER.filter(name=>providers[name]?.available || providers[name]);
    if (advertised.length) return `${REMOTE_LABEL[advertised[0]]} ${providers[advertised[0]]?.state || 'pending'}`;
    return '';
  }

  function normalizeUrl(raw) {
    let value = String(raw || '').trim();
    if (!value) return '';
    const hadScheme = /^https?:\/\//i.test(value);
    if (!hadScheme) value = `http://${value}`;
    try {
      const u = new URL(value);
      // Bare/manual appliance addresses default to the discovery/control port.
      // Fully-qualified HTTPS URLs (notably Tailscale Serve) retain the normal
      // HTTPS default port instead of being rewritten to local portal :8443.
      if (!hadScheme && !u.port) u.port = '8098';
      if (!u.pathname) u.pathname = '/';
      return u.toString();
    } catch (_) { return ''; }
  }

  function serverKey(s) { return s.controlUrl || s.url || `${s.host}:${s.port || 8098}`; }
  function uiModeLabel(mode = uiMode) { return ({tv:'TV',tablet:'Tablet',desktop:'Desktop',mobile:'Mobile'})[normalizeUiMode(mode)]; }
  function refreshUiModeControls() {
    if (uiModeBtn) uiModeBtn.textContent = `Interface: ${uiModeLabel()}`;
    document.querySelectorAll('[data-ui-mode]').forEach((el) => {
      const selected = el.getAttribute('data-ui-mode') === uiMode;
      el.classList.toggle('selected', selected);
      el.setAttribute('aria-checked', selected ? 'true' : 'false');
    });
  }
  function setUiMode(mode) {
    uiMode = normalizeUiMode(mode);
    localStorage.setItem(UI_MODE_KEY, uiMode);
    refreshUiModeControls();
    updatePairedUi();
    return uiMode;
  }
  function updatePairedUi() {
    forgetBtn?.classList.toggle('hidden', !paired);
    remoteBtn?.classList.toggle('hidden', !paired);
    if (paired && platformEl) {
      const secure = paired.caSha256 ? ` • TLS ${String(paired.caSha256).slice(0, 12)}…` : ' • legacy HTTP';
      const remoteText = remoteStatusText(paired);
      const remote = remoteText ? ` • ${remoteText}` : '';
      platformEl.textContent = `Client: ${platformName} • ${uiModeLabel()}${secure}${remote}`;
    } else if (platformEl) platformEl.textContent = `Client: ${platformName} • ${uiModeLabel()}`;
  }


  function renderRemoteDialog() {
    const providers = remoteProvidersOf(paired);
    const names = REMOTE_ORDER.filter(name => providers[name]);
    if (!names.length) {
      remoteSummary.textContent = 'This pairing does not have remote-provider metadata yet. Use Refresh / enroll while connected to the PCGA LAN.';
      remoteDetails.textContent = '';
      return;
    }
    const best = bestRemote(paired);
    remoteSummary.textContent = best && providerReady(best.provider)
      ? `${REMOTE_LABEL[best.name]} is ready as the preferred remote path.`
      : 'Remote providers were advertised, but no private overlay is ready yet.';
    remoteDetails.innerHTML = '';
    for (const name of names) {
      const r = providers[name] || {};
      const enrollment = paired?.remoteEnrollment?.[name] || {};
      const ips = Array.isArray(r.ips) ? r.ips : Array.isArray(r[`${name}_ips`]) ? r[`${name}_ips`] : [];
      const group=document.createElement('section'); group.className='remote-provider';
      const title=document.createElement('h3'); title.textContent=`${REMOTE_LABEL[name]}${name==='netbird'?' • Primary':''}`; group.appendChild(title);
      const rows = [
        ['State', r.state || (r.configured ? 'ready' : 'unknown')],
        ['Portal', r.portal_url || r.portalUrl || '(not available)'],
        ['Moonlight-Web', r.moonlight_url || r.moonlightUrl || '(not available)'],
        ['Overlay addresses', ips.length ? ips.join(', ') : '(none)'],
        ['Client enrollment', enrollment.state || '(not attempted)'],
        ['Detail', enrollment.detail || r.detail || '']
      ];
      if (name==='netbird' && (r.management_url || r.managementUrl)) rows.splice(3,0,['Management', r.management_url || r.managementUrl]);
      if (name==='zerotier' && (r.network_id || r.networkId)) rows.splice(3,0,['Network ID', r.network_id || r.networkId]);
      for (const [label,value] of rows) {
        const row=document.createElement('div'); row.className='remote-row';
        const b=document.createElement('strong'); b.textContent=label;
        const span=document.createElement('span'); span.textContent=String(value || '');
        row.append(b,span); group.appendChild(row);
      }
      remoteDetails.appendChild(group);
    }
  }
  function render() {
    const list = [...known.values()].sort((a,b) => (a.name || a.host || '').localeCompare(b.name || b.host || ''));
    serversEl.innerHTML = '';
    for (const s of list) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'server tv-focus';
      const label = s.name || 'PC Game Archive';
      const where = s.host ? `${s.host}:${s.port || 8098}` : s.url;
      const version = s.version ? `Version ${s.version}` : 'PCGA appliance';
      const remembered = paired?.host && paired.host === s.host;
      btn.innerHTML = `<div><h2></h2><div class="meta"></div></div><div class="row"><span class="badge"></span><span class="arrow">→</span></div>`;
      btn.querySelector('h2').textContent = label;
      btn.querySelector('.meta').textContent = `${where} • ${version}`;
      btn.querySelector('.badge').textContent = remembered ? 'Paired' : 'Ready to pair';
      btn.addEventListener('click', () => pairAndConnect(s));
      serversEl.appendChild(btn);
    }
    emptyEl.classList.toggle('hidden', list.length !== 0);
    if (list.length) {
      statusEl.textContent = list.length === 1 ? 'PCGA server found. Press OK to pair and connect.' : `${list.length} PCGA servers found. Choose one.`;
      setTimeout(() => serversEl.querySelector('.server')?.focus(), 0);
    }
  }

  function addServer(server) {
    if (!server) return;
    let s = decode(server) || server;
    const url = normalizeUrl(s.url || s.controlUrl || (s.host ? `http://${s.host}:${s.port || 8098}/` : ''));
    if (!url) return;
    s = {...s, url};
    known.set(serverKey(s), s);
    render();
  }

  function connect(raw) {
    const url = normalizeUrl(raw);
    if (!url) return;
    statusEl.textContent = `Connecting to ${url}…`;
    if (bridge?.connect) {
      const result = bridge.connect(url, uiMode);
      result?.catch?.(error => { statusEl.textContent = `Connection failed: ${error?.message || error}`; });
    }
    else window.location.href = url;
  }

  async function pairAndConnect(server) {
    try {
      statusEl.textContent = `Establishing trusted handshake with ${server.host || server.name || 'PCGA'}…`;
      const result = decode(await invoke('pairServer', isAndroid ? JSON.stringify(server) : server, uiMode));
      if (result) {
        paired = result;
        updatePairedUi();
        const transport = result.caSha256 ? 'Secure certificate exchanged and pinned.' : 'Older server detected; using legacy HTTP.';
        const remoteText = remoteStatusText(result);
        const remote = remoteText ? ` Remote access: ${remoteText}.` : ' Remote access is not configured.';
        statusEl.textContent = `${transport} Requesting ${uiModeLabel()} interface.${remote} Connecting…`;
        connect(result.connectUrl || result.portalUrl || result.url || server.url);
        return;
      }
      connect(server.url);
    } catch (e) {
      statusEl.textContent = `Pairing failed: ${e?.message || e}. The server remains available for retry.`;
    }
  }

  async function startDiscovery() {
    known.clear();
    render();
    emptyEl.classList.add('hidden');
    statusEl.textContent = 'Searching your local network…';
    clearTimeout(emptyTimer);
    emptyTimer = setTimeout(() => {
      if (!known.size) {
        emptyEl.classList.remove('hidden');
        statusEl.textContent = 'Still searching. You can also enter the server address manually.';
        document.getElementById('rescan')?.focus();
      }
    }, 5000);
    try {
      if (bridge?.discover) {
        const result = await invoke('discover');
        if (Array.isArray(result)) result.forEach(addServer);
      } else statusEl.textContent = 'Native discovery bridge unavailable. Enter the server address manually.';
    } catch (e) { statusEl.textContent = `Discovery error: ${e?.message || e}. You can still connect manually.`; }
  }

  async function boot() {
    try {
      paired = decode(await invoke('getPaired'));
      updatePairedUi();

      // If Electron returned to the local shell because a remote navigation
      // failed, do not immediately auto-navigate to the same URL again. Keep a
      // visible recovery UI on screen and rediscover the appliance instead.
      if (navigationError) {
        statusEl.textContent = `The PCGA portal could not be displayed: ${navigationError}`;
        emptyEl.classList.remove('hidden');
        if (paired?.host) {
          addServer({
            name: paired.name || 'PC Game Archive',
            host: paired.host,
            port: paired.port || 8098,
            version: paired.version || '',
            url: paired.controlUrl || `http://${paired.host}:${paired.port || 8098}/`,
            controlUrl: paired.controlUrl || `http://${paired.host}:${paired.port || 8098}/`,
            pairingPort: paired.pairingPort || 8093,
            securePortalUrl: paired.portalUrl,
            moonlightUrl: paired.moonlightUrl,
            source: 'paired-recovery'
          });
        }
        return;
      }

      if (paired) {
        statusEl.textContent = `Reconnecting to ${paired.name || paired.host}…`;
        const valid = decode(await invoke('validatePaired', uiMode));
        if (valid) {
          paired = valid;
          updatePairedUi();
          const via = valid.connectionMode && valid.connectionMode !== 'local' ? (REMOTE_LABEL[valid.connectionMode] || valid.connectionMode) : 'local network';
          statusEl.textContent = `Paired PCGA server is online via ${via}. Requesting ${uiModeLabel()} interface…`;
          connect(valid.connectUrl || valid.portalUrl || valid.url);
          return;
        }
        statusEl.textContent = 'Remembered server is offline. Searching for PCGA on this network…';
      }
    } catch (e) {
      statusEl.textContent = `Saved pairing could not be validated: ${e?.message || e}. Searching…`;
    }
    startDiscovery();
  }

  window.PCGA_DISCOVERY_RESULT = addServer;
  if (bridge?.onServer) bridge.onServer(addServer);
  if (bridge?.onStatus) bridge.onStatus(msg => { if (msg) statusEl.textContent = String(msg); });

  document.getElementById('rescan').addEventListener('click', startDiscovery);
  document.getElementById('manual').addEventListener('click', () => { manualDialog.showModal(); setTimeout(() => manualUrl.focus(), 0); });
  document.getElementById('manual-form').addEventListener('submit', async (event) => {
    if (event.submitter?.value === 'cancel') return;
    event.preventDefault();
    const url = normalizeUrl(manualUrl.value);
    if (!url) return;
    manualDialog.close();
    const u = new URL(url);
    await pairAndConnect({ name: 'PC Game Archive', host: u.hostname, port: u.protocol === 'http:' ? Number(u.port || 8098) : 8098, url });
  });
  uiModeBtn?.addEventListener('click', () => {
    refreshUiModeControls();
    uiModeDialog?.showModal();
    setTimeout(() => document.querySelector(`[data-ui-mode="${uiMode}"]`)?.focus(), 0);
  });
  document.querySelectorAll('[data-ui-mode]').forEach((button) => {
    button.addEventListener('click', () => {
      const selected = setUiMode(button.getAttribute('data-ui-mode'));
      uiModeDialog?.close();
      statusEl.textContent = `${uiModeLabel(selected)} interface selected. PCGA will receive this mode on the next connect.`;
      setTimeout(() => uiModeBtn?.focus(), 0);
    });
  });
  debugBtn?.addEventListener('click', async () => { await invoke('openDebug'); });
  remoteBtn?.addEventListener('click', () => { renderRemoteDialog(); remoteDialog?.showModal(); setTimeout(()=>document.getElementById('remote-refresh')?.focus(),0); });
  document.getElementById('remote-form')?.addEventListener('submit', async (event) => {
    if (event.submitter?.value === 'cancel') return;
    event.preventDefault();
    try {
      remoteSummary.textContent = 'Refreshing PCGA remote providers and attempting enrollment…';
      const result = decode(await invoke('refreshRemote', uiMode));
      if (result) { paired = result; updatePairedUi(); renderRemoteDialog(); }
      else remoteSummary.textContent = 'No updated remote configuration was returned.';
    } catch (e) { remoteSummary.textContent = `Remote access refresh failed: ${e?.message || e}`; }
  });

  forgetBtn?.addEventListener('click', async () => {
    await invoke('forgetPaired');
    paired = null;
    updatePairedUi();
    statusEl.textContent = 'Pairing forgotten. Searching for servers…';
    startDiscovery();
  });

  refreshUiModeControls();
  updatePairedUi();
  boot();
})();
