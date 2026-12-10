'use strict';
// PCGA-owned NetBird process. No service, system routes or system DNS changes.
const fs = require('fs');
const path = require('path');
const net = require('net');
const { spawn } = require('child_process');
const PORT = 23487;
let child = null;
let starting = null;
function binaryPath(resourcesPath, packaged) {
  return packaged ? path.join(resourcesPath, 'netbird', 'netbird.exe') : path.join(__dirname, '..', 'vendor', 'netbird', 'win32-x64', 'netbird.exe');
}
function isListening() {
  return new Promise(resolve => {
    const socket = net.connect({ host: '127.0.0.1', port: PORT });
    socket.setTimeout(500);
    socket.once('connect', () => { socket.destroy(); resolve(true); });
    socket.once('error', () => resolve(false));
    socket.once('timeout', () => { socket.destroy(); resolve(false); });
  });
}
async function start({ resourcesPath, packaged, userData, setupKey = '', managementUrl = '' }) {
  if (child && child.exitCode === null) return { ok: true, state: 'running', transport: 'bundled-userspace', port: PORT };
  if (starting) return starting;
  starting = (async () => {
    const binary = binaryPath(resourcesPath, packaged);
    if (!fs.existsSync(binary)) return { ok: false, state: 'client-missing', detail: 'Bundled NetBird executable is missing.' };
    if (await isListening()) return { ok: false, state: 'port-in-use', detail: 'The private tunnel port is already in use.' };
    const stateDir = path.join(userData, 'netbird');
    fs.mkdirSync(stateDir, { recursive: true, mode: 0o700 });
    const env = { ...process.env, NB_USE_NETSTACK_MODE: 'true', NB_DISABLE_DNS: 'true', NB_SOCKS5_LISTENER_ADDRESS: '127.0.0.1', NB_SOCKS5_LISTENER_PORT: String(PORT), NB_STATE_DIR: stateDir, NB_CONFIG: path.join(stateDir, 'config.json'), APPDATA: stateDir };
    if (setupKey) env.NB_SETUP_KEY = setupKey;
    else delete env.NB_SETUP_KEY;
    if (managementUrl) env.NB_MANAGEMENT_URL = managementUrl;
    const proc = spawn(binary, ['up', '--foreground-mode', '--no-browser', '--log-file', 'console'], { env, windowsHide: true, stdio: ['ignore', 'ignore', 'ignore'] });
    child = proc;
    let failure = '';
    proc.once('error', e => { failure = e.message; });
    proc.once('exit', () => { if (child === proc) child = null; });
    for (let i = 0; i < 40; i++) {
      await new Promise(resolve => setTimeout(resolve, 500));
      if (failure || proc.exitCode !== null || child !== proc) return { ok: false, state: 'failed', detail: failure || 'Bundled NetBird exited before the tunnel became ready.' };
      if (await isListening()) return { ok: true, state: 'running', transport: 'bundled-userspace', port: PORT };
    }
    proc.kill();
    return { ok: false, state: 'timeout', detail: 'Bundled NetBird did not start its local proxy. Check enrollment and connectivity.' };
  })();
  try { return await starting; } finally { starting = null; }
}
function stop() { if (child) { child.kill(); child = null; } }
module.exports = { PORT, start, stop, binaryPath };
