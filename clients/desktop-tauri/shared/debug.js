(() => {
  const bridge = window.pcga;
  const logEl = document.getElementById('log');
  const countEl = document.getElementById('count');
  const errorsOnly = document.getElementById('errors-only');
  const serverGrid = document.getElementById('server-grid');
  const serverStatus = document.getElementById('server-status');
  const profileEl = document.getElementById('server-profile');
  const windowEl = document.getElementById('server-window');
  const linesEl = document.getElementById('server-lines');
  const autoEl = document.getElementById('server-auto');
  let snapshot = null;
  let entries = [];
  let catalog = null;
  let catalogAt = 0;
  let serverLogs = {};
  let serverBusy = false;
  let serverTimer = null;

  function short(value, n=18) {
    const s = String(value || '');
    return s ? (s.length > n ? `${s.slice(0,n)}…` : s) : '(none)';
  }
  function format(obj) { return obj == null ? '(none)' : JSON.stringify(obj, null, 2); }
  function renderSummary() {
    if (!snapshot) return;
    document.getElementById('client').textContent = format({
      version: snapshot.clientVersion, platform: snapshot.platform, arch: snapshot.arch,
      engine: snapshot.engine, node: snapshot.node,
      userData: snapshot.userData, logPath: snapshot.logPath,
      activeAccessMode: snapshot.activeAccessMode, activePortalUrl: snapshot.activePortalUrl, activeUiMode: snapshot.activeUiMode
    });
    const p = snapshot.paired;
    document.getElementById('pairing').textContent = p ? format({
      name:p.name,host:p.host,port:p.port,version:p.version,portalUrl:p.portalUrl,
      moonlightUrl:p.moonlightUrl,bootstrapSource:p.bootstrapSource,pairedAt:p.pairedAt,uiMode:p.uiMode||null,preferredRemoteProvider:p.preferredRemoteProvider||'netbird',remoteProviders:p.remoteProviders||null,remoteEnrollment:p.remoteEnrollment||null,remote:p.remote||null
    }) : '(no paired server)';
    document.getElementById('tls').textContent = format({
      trustedHost: snapshot.trustedHost || '(none)',
      trustedHosts: snapshot.trustedHosts || [],
      caSha256: p ? short(p.caSha256,64) : '(none)',
      portalLeafSha256: p ? short(p.leafFingerprint256,64) : '(none)',
      moonlightLeafSha256: p ? short(p.moonlightLeafFingerprint256,64) : '(none)',
      activePins: snapshot.trustedFingerprints || []
    });
  }
  function visibleEntries() {
    return errorsOnly.checked ? entries.filter(e => e.level === 'error' || e.level === 'warning') : entries;
  }
  function renderLog(stickToBottom=false) {
    const list = visibleEntries();
    logEl.innerHTML = '';
    for (const e of list) {
      const row = document.createElement('div');
      row.className = `entry ${e.level || 'info'}`;
      const cells = [
        ['ts', e.ts || ''], ['level', String(e.level || '').toUpperCase()], ['cat', e.category || ''],
        ['msg', `${e.message || ''}${e.details == null ? '' : `\n${JSON.stringify(e.details, null, 2)}`}`]
      ];
      for (const [cls,text] of cells) { const span=document.createElement('div'); span.className=cls==='msg'?'detail':cls; span.textContent=text; row.appendChild(span); }
      logEl.appendChild(row);
    }
    countEl.textContent = `${list.length} shown • ${entries.length} total`;
    if (stickToBottom) logEl.scrollTop = logEl.scrollHeight;
  }
  async function refresh() {
    snapshot = await bridge.getDebugSnapshot();
    entries = Array.isArray(snapshot.entries) ? snapshot.entries.slice() : [];
    renderSummary(); renderLog(true);
  }

  function setServerStatus(text, kind='') {
    serverStatus.textContent = text;
    serverStatus.className = `server-status ${kind}`.trim();
  }
  function serviceById(id) { return catalog?.services?.find(s => s.id === id) || null; }
  function selectedServiceIds() {
    if (!catalog) return [];
    const profile = profileEl.value || 'streaming';
    return catalog.profiles?.[profile]?.services || [];
  }
  function renderProfiles() {
    if (!catalog?.profiles) return;
    const wanted = profileEl.value || 'streaming';
    profileEl.innerHTML = '';
    for (const [id, meta] of Object.entries(catalog.profiles)) {
      const option = document.createElement('option');
      option.value = id; option.textContent = `${meta.label || id} (${meta.services?.length || 0})`;
      profileEl.appendChild(option);
    }
    profileEl.value = catalog.profiles[wanted] ? wanted : (catalog.profiles.streaming ? 'streaming' : Object.keys(catalog.profiles)[0] || '');
  }
  function renderServerLogs() {
    const ids = selectedServiceIds();
    serverGrid.innerHTML = '';
    if (!ids.length) {
      const empty=document.createElement('div'); empty.className='server-empty'; empty.textContent='No services are currently in this diagnostics profile.'; serverGrid.appendChild(empty); return;
    }
    for (const id of ids) {
      const meta = serviceById(id) || serverLogs[id]?.service || { id, name:id, state:'unknown' };
      const data = serverLogs[id];
      const pane = document.createElement('article'); pane.className='server-pane';
      const head = document.createElement('div'); head.className='server-pane-head';
      const titleWrap=document.createElement('div');
      const title=document.createElement('h3'); title.textContent=meta.name || id;
      const sub=document.createElement('div'); sub.className='server-pane-sub'; sub.textContent=`${id} • ${meta.state || 'unknown'}${meta.health ? ` • ${meta.health}` : ''}`;
      titleWrap.append(title,sub);
      const copy=document.createElement('button'); copy.textContent='Copy'; copy.addEventListener('click',()=>bridge.copyText(data?.log || ''));
      head.append(titleWrap,copy);
      const pre=document.createElement('pre'); pre.className='server-log';
      if (!data) pre.textContent='Waiting for log data…';
      else if (data.__error) pre.textContent=`ERROR: ${data.__error}`;
      else pre.textContent=data.log || '(no log output in selected window)';
      pane.append(head,pre); serverGrid.appendChild(pane);
      pre.scrollTop = pre.scrollHeight;
    }
  }
  async function mapLimit(items, limit, fn) {
    const result = new Array(items.length); let index = 0;
    const workers = Array.from({length:Math.min(limit,items.length)}, async()=>{ while(index<items.length){ const i=index++; try{result[i]=await fn(items[i],i);}catch(e){result[i]={__error:e?.message||String(e)};} } });
    await Promise.all(workers); return result;
  }
  async function ensureCatalog(force=false) {
    const now=Date.now();
    if (!force && catalog && now-catalogAt < 8000) return catalog;
    catalog = await bridge.getServerDiagnosticsCatalog();
    if (!catalog?.ok) throw new Error(catalog?.error || 'Server diagnostics catalog unavailable');
    catalogAt=now; renderProfiles(); return catalog;
  }
  async function refreshServer(forceCatalog=false) {
    if (serverBusy) return;
    serverBusy=true;
    try {
      setServerStatus('Loading service catalog…');
      await ensureCatalog(forceCatalog);
      const ids=selectedServiceIds();
      renderServerLogs();
      const lines=Number(linesEl.value||160), seconds=Number(windowEl.value||900);
      setServerStatus(`Refreshing ${ids.length} service${ids.length===1?'':'s'}…`);
      const values=await mapLimit(ids,4,id=>bridge.getServerDiagnosticsLog(id,lines,seconds));
      const next={}; ids.forEach((id,i)=>{next[id]=values[i];}); serverLogs={...serverLogs,...next};
      renderServerLogs();
      const failures=ids.filter(id=>serverLogs[id]?.__error || serverLogs[id]?.ok===false).length;
      const stamp=new Date().toLocaleTimeString();
      setServerStatus(`${catalog.version || 'PCGA'} • ${ids.length} panes • refreshed ${stamp}${failures?` • ${failures} error${failures===1?'':'s'}`:''}`, failures?'warn':'good');
    } catch (e) {
      setServerStatus(`Server diagnostics unavailable: ${e?.message || e}`, 'bad');
      serverGrid.innerHTML=''; const empty=document.createElement('div'); empty.className='server-empty'; empty.textContent='The client could not read /api/diagnostics from the paired HTTPS PCGA portal. Check the client log below for TLS/network details.'; serverGrid.appendChild(empty);
    } finally { serverBusy=false; }
  }
  function resetServerTimer() {
    if (serverTimer) clearInterval(serverTimer);
    serverTimer = autoEl.checked ? setInterval(()=>refreshServer(false),4000) : null;
  }
  async function copyServerSnapshot() {
    const ids=selectedServiceIds();
    const bundle={captured_at:new Date().toISOString(),profile:profileEl.value,catalog,logs:Object.fromEntries(ids.map(id=>[id,serverLogs[id]||null]))};
    await bridge.copyText(JSON.stringify(bundle,null,2));
    setServerStatus('Server diagnostic snapshot copied to clipboard', 'good');
  }

  bridge?.onDebugLog?.((entry) => { entries.push(entry); if (entries.length > 600) entries = entries.slice(-600); renderLog(true); });
  document.getElementById('refresh').addEventListener('click', async()=>{ await refresh(); await refreshServer(true); });
  document.getElementById('copy').addEventListener('click', async () => { await bridge.copyDebug(); });
  document.getElementById('log-file').addEventListener('click', async () => { await bridge.showDebugLog(); });
  document.getElementById('devtools').addEventListener('click', async () => { await bridge.openDevTools(); });
  document.getElementById('clear').addEventListener('click', async () => { snapshot = await bridge.clearDebug(); entries = snapshot.entries || []; renderSummary(); renderLog(true); });
  document.getElementById('server-refresh').addEventListener('click',()=>refreshServer(true));
  document.getElementById('server-copy').addEventListener('click',copyServerSnapshot);
  profileEl.addEventListener('change',()=>{serverLogs={};refreshServer(false);});
  windowEl.addEventListener('change',()=>refreshServer(false));
  linesEl.addEventListener('change',()=>refreshServer(false));
  autoEl.addEventListener('change',resetServerTimer);
  errorsOnly.addEventListener('change', () => renderLog(false));
  refresh().then(()=>refreshServer(true)).catch(err => { logEl.textContent = `Unable to load debug snapshot: ${err?.message || err}`; });
  resetServerTimer();
})();
