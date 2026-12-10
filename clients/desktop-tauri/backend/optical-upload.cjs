const fs = require('node:fs');
const fsp = require('node:fs/promises');
const { createHash } = require('node:crypto');
const { compose, Transform } = require('node:stream');
const { SocksProxyAgent } = require('socks-proxy-agent');
const { inventoryDisc, prepareArchive, withAudioTracks } = require('./optical-media.cjs');

async function withPortal(connection, usePortal) {
  const agent = connection.socksPort
    ? new SocksProxyAgent('socks5h://127.0.0.1:' + connection.socksPort, { timeout: 10000 })
    : undefined;
  try {
    return await usePortal(async (route, { json, stream, size, signal } = {}) => {
      const body = json && JSON.stringify(json);
      const headers = { Accept: 'application/json' };
      if (body || stream) {
        headers['Content-Type'] = body ? 'application/json' : 'application/octet-stream';
        headers['Content-Length'] = body ? Buffer.byteLength(body) : size;
      }
      const response = await connection.requestText(new URL('/api/uploads/' + route, connection.base), {
        method: body || stream ? 'POST' : 'GET', timeout: 120000, headers,
        ca: connection.ca, expectedFingerprint: connection.expectedFingerprint, agent, body, stream, signal
      });
      let result;
      try { result = JSON.parse(response.body); } catch { /* Report the HTTP status below. */ }
      if (response.status === 404) throw new Error('This PCGA portal does not expose the upload API.');
      if (!result || response.status < 200 || response.status >= 300 || result.ok === false) {
        throw new Error(result?.error || 'Upload API returned HTTP ' + response.status);
      }
      return result;
    });
  } finally {
    agent?.destroy();
  }
}

async function sendFile(portal, session, name, size, stream, signal, progress) {
  const hash = createHash('sha256');
  let bytes = 0;
  let lastUpdate = 0;
  const verify = new Transform({
    transform(chunk, _encoding, callback) {
      bytes += chunk.length;
      if (bytes > size) return callback(new Error('The media changed during reading.'));
      hash.update(chunk);
      if (Date.now() - lastUpdate >= 250) {
        progress(bytes);
        lastUpdate = Date.now();
      }
      callback(null, chunk);
    },
    flush(callback) {
      callback(bytes === size ? null : new Error('The media read ended early.'));
    }
  });
  const query = new URLSearchParams({ session, path: name });
  const receipt = await portal('file?' + query, { stream: compose(stream, verify), size, signal });
  if (receipt.file?.size !== size || receipt.file?.sha256 !== hash.digest('hex')) {
    throw new Error('The server receipt did not match the uploaded file.');
  }
  progress(size);
}

async function uploadDisc(connection, { drive, mode, title }, signal, report) {
  const archive = mode === 'archive';
  const entries = archive ? await inventoryDisc(drive.root, signal) : null;
  return withPortal(connection, async portal => {
    const session = await portal('session', { json: { hint: archive ? 'disc-image' : 'music' }, signal });
    if (!/^[a-f0-9]{32}$/.test(session.session) || !Number.isSafeInteger(session.max_file_bytes)) {
      throw new Error('PCGA returned an invalid upload session.');
    }
    const checkSize = size => {
      if (size <= 0 || size > session.max_file_bytes) throw new Error('A disc file exceeds the server upload limit or is empty.');
    };
    if (archive) {
      const { stream, size, start } = await prepareArchive(entries);
      try {
        checkSize(size);
        signal.throwIfAborted();
        report({ phase: 'uploading', message: 'Reading and uploading the disc archive…', done: 0, total: size });
        start();
        await sendFile(portal, session.session, title + '.zip', size, stream, signal, done => report({ done }));
      } finally {
        stream.destroy();
      }
    } else {
      report({ phase: 'reading', message: 'Reading audio tracks from the CD…' });
      await withAudioTracks(drive, signal, async tracks => {
        let total = 0;
        for (const track of tracks) {
          track.size = (await fsp.stat(track.filename)).size;
          checkSize(track.size);
          total += track.size;
        }
        let completed = 0;
        for (const track of tracks) {
          signal.throwIfAborted();
          report({ phase: 'uploading', message: 'Uploading ' + track.name, total, done: completed });
          await sendFile(portal, session.session, title + '/' + track.name, track.size,
            fs.createReadStream(track.filename), signal, done => report({ done: completed + done }));
          completed += track.size;
        }
      });
    }
    signal.throwIfAborted();
    const jobId = 'upload-' + session.session.slice(0, 20);
    report({ phase: 'committing', message: 'Files verified. Submitting the server import…', jobId });
    try {
      const job = await portal('commit', { json: { session: session.session }, signal });
      if (job.id !== jobId) throw new Error('The server returned an unexpected import job.');
    } catch {
      report({ message: 'The server did not confirm submission. Checking its upload queue…' });
    }
    return jobId;
  });
}

async function findJob(connection, id, signal) {
  return withPortal(connection, async portal => {
    const response = await portal('jobs', { signal });
    return response.jobs?.find(job => job.id === id);
  });
}

module.exports = { uploadDisc, findJob };
