import Play from './Play.js';
import {RomMDisc} from './romm-disc.mjs';
const status = document.querySelector('#status'), start = document.querySelector('#start');
const canvas = document.querySelector('#outputCanvas');
let info, module, started = false, failed = false;
function fail(error) { failed = true; status.textContent = 'Unable to play: ' + (error?.message || error); start.disabled = true; }
window.addEventListener('unhandledrejection', e => fail(e.reason));
window.addEventListener('error', e => fail(e.error || e.message));
function saveFiles(path, result = {}) {
  for (const name of module.FS.readdir(path).filter(x => x !== '.' && x !== '..')) {
    const child = path + '/' + name, stat = module.FS.stat(child);
    if (module.FS.isDir(stat.mode)) saveFiles(child, result);
    else if (stat.size <= 32 * 1024 * 1024) result[child] = Array.from(module.FS.readFile(child));
  }
  return result;
}
document.querySelector('#export').onclick = () => {
  if (!module) return;
  const data = {...saveFiles('/home'), ...saveFiles('/work')};
  const url = URL.createObjectURL(new Blob([JSON.stringify({format:'pcga-play-saves-1',files:data})], {type:'application/json'}));
  const a = document.createElement('a'); a.href = url; a.download = 'pcga-ps2-saves.json'; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
};
document.querySelector('#restore').onchange = async e => {
  try {
    if (!module || started) throw Error('Restore saves after preparation and before starting a game.');
    const file = e.target.files[0]; if (!file) return;
    if (file.size > 64 * 1024 * 1024) throw Error('Save backup is too large.');
    const data = JSON.parse(await file.text());
    if (data.format !== 'pcga-play-saves-1' || !data.files || typeof data.files !== 'object') throw Error('Invalid save backup.');
    for (const [path, bytes] of Object.entries(data.files)) {
      if (!/^\/(home|work)\/.+/.test(path) || path.split('/').some(x => x === '..' || x === '.') ||
          !Array.isArray(bytes) || bytes.length > 32*1024*1024 || !bytes.every(x => Number.isInteger(x) && x >= 0 && x <= 255)) throw Error('Invalid save file.');
    }
    for (const [path, bytes] of Object.entries(data.files)) {
      module.FS.mkdirTree(path.slice(0, path.lastIndexOf('/'))); module.FS.writeFile(path, new Uint8Array(bytes));
    }
    status.textContent = 'Saves restored. Press Start game.';
  } catch (e) { status.textContent = e.message; }
};
document.querySelector('#fullscreen').onclick = () => canvas.requestFullscreen().catch(fail);
async function prepare() {
  if (!isSecureContext || !crossOriginIsolated || typeof SharedArrayBuffer === 'undefined') throw Error('Open the trusted PCGA HTTPS portal. Play! requires cross-origin isolation.');
  const id = /^\/games\/ps2\/([0-9]+)$/.exec(location.pathname)?.[1];
  if (!id) throw Error('Invalid PS2 player URL.');
  const r = await fetch('/api/games/rom/' + id, {cache:'no-store'});
  info = await r.json();
  if (!r.ok || info.engine !== 'playjs' || !info.playable) throw Error(info.detail || info.play_reason || 'This ROM is not a supported PS2 image.');
  document.querySelector('#title').textContent = info.name + ' · Play! PS2';
  status.textContent = 'Preparing Play!…';
  module = await Play({canvas, locateFile: p => '/api/games/playjs/' + p,
    mainScriptUrlOrBlob: location.origin + '/api/games/playjs/Play.js', onAbort: fail,
    print: text => { console.log(text); if (/Failed to start:/i.test(text)) fail(text); },
    printErr: text => { console.error(text); if (/failed|error/i.test(text)) status.textContent = text; }});
  module.FS.mkdirTree('/work');
  // Match upstream initialization order: attach the disc before initVm.
  if (!info.fs_name.toLowerCase().endsWith('.elf')) module.discImageDevice = await RomMDisc.open(module, info.content_url, fail);
  module.ccall('initVm', '', [], []);
  status.textContent = 'Ready. Restore a save backup if needed, then press Start game.'; start.disabled = false;
}
start.onclick = async () => {
  if (started) return; started = true; start.disabled = true;
  document.querySelector('#restore').disabled = true;
  try {
    status.textContent = 'Starting Play!…';
    if (info.fs_name.toLowerCase().endsWith('.elf')) {
      const r = await fetch(info.content_url);
      if (!r.ok) throw Error('RomM could not deliver the ELF.');
      const reader = r.body.getReader(), chunks = []; let total = 0;
      while (true) { const {done,value} = await reader.read(); if (done) break; total += value.length;
        if (total > 64*1024*1024) { await reader.cancel(); throw Error('ELF exceeds the 64 MiB browser limit.'); } chunks.push(value); }
      const bytes = new Uint8Array(total); let offset=0; for (const chunk of chunks) {bytes.set(chunk,offset); offset+=chunk.length;}
      module.FS.writeFile('/work/game.elf', bytes); module.bootElf('/work/game.elf');
    } else module.bootDiscImage(info.fs_name);
    canvas.focus(); status.textContent = 'Boot requested. Click the screen for keyboard controls. Compatibility varies by game.';
    fetch('/api/control/game-activity', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind:'console-game',id:String(info.id),title:info.name,platform:info.platform,platform_slug:info.platform_slug})}).catch(()=>{});
    let frames = 0, seconds = 0;
    setInterval(() => { if (failed) return; frames += module.getFrames(); module.clearStats(); seconds++;
      if (frames) status.textContent = 'Play! running · ' + info.name + ' · Download saves before leaving.';
      else if (seconds === 30) status.textContent = 'No frames yet. This game may be unsupported; check the browser console or try native PCSX2.';
    }, 1000);
  } catch (e) { fail(e); }
};
prepare().catch(fail);
