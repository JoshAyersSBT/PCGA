const api = window.__TAURI__;
const call = (method, ...args) => api.core.invoke('client_operation', { method, args });
const listen = (name, listener) => api.event.listen(name, ({ payload }) => listener(payload));
const copy = text => navigator.clipboard.writeText(text);

if (location.pathname.endsWith('/optical.html')) {
  window.discImport = {
    drives: () => call('optical:drives'),
    state: () => call('optical:state'),
    start: (...args) => call('optical:start', ...args),
    cancel: () => call('optical:cancel'),
    poll: () => call('optical:poll'),
    onProgress: callback => listen('optical:progress', callback)
  };
} else {
  window.pcga = {
    platform: 'Tauri',
    discover: () => call('discover'),
    getPaired: () => call('get-paired'),
    validatePaired: mode => call('validate-paired', mode),
    pairServer: (server, mode) => call('pair-server', server, mode),
    forgetPaired: () => call('forget-paired'),
    refreshRemote: mode => call('remote-refresh', mode),
    connect: (url, mode) => call('connect', url, mode),
    openDebug: () => call('debug-open'),
    getDebugSnapshot: () => call('debug-snapshot'),
    clearDebug: () => call('debug-clear'),
    copyDebug: async () => copy(JSON.stringify(await call('debug-snapshot'), null, 2)),
    showDebugLog: () => call('debug-show-log'),
    openDevTools: () => call('debug-devtools'),
    copyText: copy,
    getServerDiagnosticsCatalog: () => call('debug-server-catalog'),
    getServerDiagnosticsLog: (...args) => call('debug-server-log', ...args),
    onServer: callback => listen('pcga:server', callback),
    onStatus: callback => listen('pcga:status', callback),
    onDebugLog: callback => listen('pcga:debug-log', callback)
  };
}
