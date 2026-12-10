'use strict';

const readline = require('node:readline');
const { EventEmitter } = require('node:events');
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const { randomUUID } = require('node:crypto');

const [resources, userData, legacyData] = process.argv.slice(2);
if (!resources || !userData) throw new Error('Missing PCGA resource or data directory');

fs.mkdirSync(userData, { recursive: true });
// Copy the old pairing once. Forgetting a pairing must not restore it on restart.
const migration = path.join(userData, '.electron-pairing-imported');
if (legacyData && !fs.existsSync(migration)) {
  for (const name of ['paired-server.json', 'client-id', 'netbird']) {
    const source = path.join(legacyData, name);
    const target = path.join(userData, name);
    if (fs.existsSync(source) && !fs.existsSync(target)) {
      fs.cpSync(source, target, { recursive: true, errorOnExist: true, force: false });
    }
  }
  fs.writeFileSync(migration, '');
}

const lifecycle = new EventEmitter();
const handlers = new Map();
function output(message) {
  process.stdout.write(JSON.stringify(message) + '\n');
}

function event(window, name, payload) {
  output({ window, event: name, payload });
}

function handle(name, handler) {
  handlers.set(name, handler);
}

let pac;
let pacHost = '';
const pacPath = '/' + randomUUID() + '.pac';
function proxyScript(host, port) {
  return `function FindProxyForURL(url, host) { return host === ${JSON.stringify(host)} ? 'SOCKS5 127.0.0.1:${port}' : 'DIRECT'; }`;
}
async function setProxyHost(host, port) {
  pacHost = host;
  if (!host) return '';
  if (!pac) {
    pac = http.createServer((req, res) => {
      if (req.method !== 'GET' || req.url !== pacPath) {
        res.writeHead(404).end();
        return;
      }
      res.writeHead(200, { 'Content-Type': 'application/x-ns-proxy-autoconfig', 'Cache-Control': 'no-store' });
      res.end(proxyScript(pacHost, port));
    });
    try {
      await new Promise((resolve, reject) => {
        pac.once('error', reject);
        pac.listen(0, '127.0.0.1', resolve);
      });
    } catch (error) {
      pac = undefined;
      throw error;
    }
  }
  return `http://127.0.0.1:${pac.address().port}${pacPath}`;
}

function start() {
  const input = readline.createInterface({ input: process.stdin });
  input.on('line', async line => {
    let request;
    try {
      request = JSON.parse(line);
      const handler = handlers.get(request.method);
      if (!handler || !Array.isArray(request.args)) throw new Error('Unknown client operation');
      const result = await handler(...request.args);
      output({ id: request.id, result: result ?? null });
    } catch (error) {
      if (request?.id != null) output({ id: request.id, error: error.message });
    }
  });
  input.on('close', () => {
    lifecycle.emit('shutdown');
    pac?.close();
    process.exit(0);
  });
}

module.exports = { resources, userData, lifecycle, event, handle, start, setProxyHost };
