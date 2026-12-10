const { lifecycle, event, handle: register } = require('./host.cjs');
const { archiveTitle, listDrives } = require('./optical-media.cjs');
const { uploadDisc, findJob } = require('./optical-upload.cjs');

function registerOpticalIngest({ getConnection }) {
  let controller;
  let connection;
  let polling = false;
  let missedJobAt;
  let state = { phase: 'idle' };

  function report(update) {
    state = { ...state, ...update };
    event('optical', 'optical:progress', state);
  }

  const handle = (name, handler) => register('optical:' + name, handler);

  handle('drives', async () => {
    let server = '';
    try { server = getConnection().base.host; } catch { /* The user can pair from the main window. */ }
    const drives = await listDrives();
    // The renderer chooses a drive ID and never supplies a local path.
    return { server, drives: drives.map(({ id, root, label }) => ({ id, mounted: !!root, label })) };
  });
  handle('state', () => state);
  handle('start', async (id, mode, label, expectedServer) => {
    if (controller || state.phase === 'processing') throw new Error('A disc import is already running.');
    if (mode !== 'audio' && mode !== 'archive') throw new Error('Choose a supported disc type.');
    const title = archiveTitle(label);
    const signal = (controller = new AbortController()).signal;
    state = { phase: 'reading', message: 'Checking the disc and paired server…' };
    report({});
    try {
      connection = getConnection();
      if (connection.base.host !== expectedServer) throw new Error('The paired server changed. Refresh drives and confirm the destination.');
      const drive = (await listDrives()).find(drive => drive.id === id);
      signal.throwIfAborted();
      if (!drive) throw new Error('The selected optical drive is no longer available.');
      if (mode === 'archive' && !drive.root) throw new Error('Mount the disc in your file manager and refresh the drive list.');
      const jobId = await uploadDisc(connection, { drive, mode, title }, signal, report);
      missedJobAt = Date.now();
      report({ phase: 'processing', jobId });
    } catch (error) {
      if (signal.aborted) {
        report({ phase: 'cancelled', message: 'Transfer cancelled. The server import was not submitted.' });
      } else {
        report({ phase: 'error', message: error.message });
      }
    } finally {
      controller = null;
    }
    return state;
  });
  handle('cancel', () => {
    if (['reading', 'uploading'].includes(state.phase)) controller?.abort();
  });
  handle('poll', async () => {
    if (polling || state.phase !== 'processing') return state;
    polling = true;
    try {
      const job = await findJob(connection, state.jobId, AbortSignal.timeout(10000));
      if (job) {
        missedJobAt = Date.now();
        const phase = ['complete', 'review', 'error'].includes(job.state) ? job.state : 'processing';
        report({ phase, message: job.message || 'The server is sorting the uploaded media.' });
      } else if (Date.now() - missedJobAt > 60000) {
        report({ phase: 'error', message: 'The import could not be confirmed. Check the server upload queue for this job before retrying.' });
      }
    } catch {
      report({ message: 'Cannot reach the server upload queue. Retrying…' });
      if (Date.now() - missedJobAt > 60000) {
        report({ phase: 'error', message: 'The server upload queue is unreachable. Check this job in the portal when the connection returns.' });
      }
    } finally {
      polling = false;
    }
    return state;
  });
  lifecycle.on('shutdown', () => controller?.abort());
}

module.exports = { registerOpticalIngest };
