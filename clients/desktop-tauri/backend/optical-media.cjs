const { resources } = require('./host.cjs');
const fs = require('node:fs');
const fsp = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');
const { execFile } = require('node:child_process');
const { promisify } = require('node:util');
const { ZipFile } = require('yazl');

const run = promisify(execFile);
const powershell = path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');

async function listDrives() {
  if (process.platform === 'win32') {
    const { stdout } = await run(powershell, [
      '-NoProfile', '-NonInteractive', '-Command',
      [
        '[Console]::OutputEncoding = [Text.Encoding]::UTF8;',
        '$drives = @([IO.DriveInfo]::GetDrives() | Where-Object DriveType -eq CDRom | ForEach-Object {',
        '  $drive = @{ id = $_.Name.Substring(0,2) };',
        '  try { if ($_.IsReady) { $drive.root = $_.RootDirectory.FullName; $drive.label = $_.VolumeLabel } } catch {};',
        '  $drive',
        '}); ConvertTo-Json -InputObject $drives -Compress'
      ].join(' ')
    ], { windowsHide: true, timeout: 20000 });
    return JSON.parse(stdout);
  }
  const { stdout } = await run('/usr/bin/lsblk', ['--json', '--list', '--output', 'PATH,TYPE,LABEL,MOUNTPOINT'], { timeout: 10000 });
  return JSON.parse(stdout).blockdevices
    .filter(drive => drive.type === 'rom' && /^\/dev\/sr[0-9]+$/.test(drive.path))
    .map(drive => ({ id: drive.path, root: drive.mountpoint, label: drive.label }));
}

function archiveTitle(value) {
  const title = String(value || '').replace(/[<>:"/\\|?*\x00-\x1f]/g, ' ').replace(/\s+/g, ' ').trim()
    .replace(/^[. ]+|[. ]+$/g, '').slice(0, 140).trim();
  if (!title || title.toLowerCase().startsWith('.pcga-')) throw new Error('Enter a disc title.');
  return title;
}

async function inventoryDisc(root, signal) {
  const entries = [];
  async function visit(directory, parent = '') {
    signal.throwIfAborted();
    for (const entry of await fsp.readdir(directory, { withFileTypes: true })) {
      signal.throwIfAborted();
      if (entry.name.includes('\\')) throw new Error('The disc contains a filename that cannot be preserved in ZIP.');
      const filename = path.join(directory, entry.name);
      const relative = parent + entry.name;
      const stat = await fsp.lstat(filename);
      if (stat.isDirectory() && !stat.isSymbolicLink()) {
        entries.push({ relative, directory: true, mtime: stat.mtime });
        await visit(filename, relative + '/');
      } else if (stat.isFile() && !stat.isSymbolicLink()) {
        entries.push({ relative, filename, size: stat.size, mtime: stat.mtime });
      } else {
        throw new Error('The disc contains a link or special file that cannot be safely archived.');
      }
    }
  }
  await visit(await fsp.realpath(root));
  if (!entries.some(entry => !entry.directory)) throw new Error('The disc has no readable files.');
  if (entries.every(entry => entry.directory || /\.cda$/i.test(entry.relative))) {
    throw new Error('This looks like an audio CD. Select Audio CD to read the tracks.');
  }
  return entries;
}

async function prepareArchive(entries) {
  const zip = new ZipFile();
  const source = new AbortController();
  let start;
  const ready = new Promise(resolve => { start = resolve; });
  zip.on('error', error => zip.outputStream.destroy(error));
  // The stream can fail between creation and the HTTP request attaching its pipeline.
  zip.outputStream.on('error', () => {});
  zip.outputStream.once('close', () => { source.abort(); start(); });
  for (const entry of entries) {
    if (entry.directory) {
      zip.addEmptyDirectory(entry.relative, { mtime: entry.mtime });
      continue;
    }
    zip.addReadStreamLazy(entry.relative, { compress: false, size: entry.size, mtime: entry.mtime }, callback => {
      ready.then(() => {
        if (source.signal.aborted) return callback(source.signal.reason);
        callback(null, fs.createReadStream(entry.filename, { signal: source.signal }));
      });
    });
  }
  const size = await new Promise(resolve => zip.end(resolve));
  if (!Number.isSafeInteger(size) || size <= 0) {
    zip.outputStream.destroy();
    throw new Error('Could not calculate the disc archive size.');
  }
  return { stream: zip.outputStream, size, start };
}

async function ripAudio(drive, directory, signal) {
  if (process.platform === 'win32') {
    const script = await fsp.readFile(path.join(resources, 'optical', 'rip-audio.ps1'), 'utf8');
    await run(powershell, [
      '-NoProfile', '-NonInteractive', '-EncodedCommand', Buffer.from(script, 'utf16le').toString('base64')
    ], {
      env: { ...process.env, PCGA_OPTICAL_DRIVE: drive.id, PCGA_OPTICAL_OUTPUT: directory },
      windowsHide: true, signal, timeout: 90 * 60 * 1000
    });
  } else {
    try {
      await run('/usr/bin/cdparanoia', ['-d', drive.id, '-X', '-B'], {
        cwd: directory, signal, timeout: 90 * 60 * 1000, maxBuffer: 4 * 1024 * 1024
      });
    } catch (error) {
      if (error.code === 'ENOENT') throw new Error('Install cdparanoia to read audio CDs.');
      throw error;
    }
  }
  const tracks = (await fsp.readdir(directory)).filter(name => /^track\d+\.(?:cdda\.)?wav$/i.test(name)).sort();
  if (!tracks.length) throw new Error('No audio tracks could be read from this disc.');
  return tracks.map(name => ({
    filename: path.join(directory, name),
    name: 'Track ' + name.match(/\d+/)[0].padStart(2, '0') + '.wav'
  }));
}

async function withAudioTracks(drive, signal, upload) {
  const directory = await fsp.mkdtemp(path.join(os.tmpdir(), 'pcga-audio-'));
  try {
    let tracks;
    try {
      tracks = await ripAudio(drive, directory, signal);
    } catch (error) {
      signal.throwIfAborted();
      // execFile errors can include the entire encoded Windows helper.
      if (!error.cmd) throw error;
      const detail = process.platform === 'win32'
        ? error.stderr?.split(/\r?\n/).map(line => line.trim()).find(line => line && line !== '#< CLIXML' && !line.startsWith('<'))
        : '';
      throw new Error(detail || 'Could not read the audio CD. Check the disc and drive access.');
    }
    return await upload(tracks);
  } finally {
    await fsp.rm(directory, { recursive: true, force: true, maxRetries: 5 });
  }
}

module.exports = { listDrives, archiveTitle, inventoryDisc, prepareArchive, withAudioTracks };
