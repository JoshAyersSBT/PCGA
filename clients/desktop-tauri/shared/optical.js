const ui = Object.fromEntries([
  'import-form', 'destination', 'drive', 'refresh', 'mode', 'format', 'title',
  'start', 'cancel', 'status', 'progress', 'transferred', 'job'
].map(id => [id, document.getElementById(id)]));

let server = '';
let drives = [];
let scanning = false;
let autoTitle = '';
let snapshot = { phase: 'idle' };
const active = () => ['reading', 'uploading', 'committing', 'processing'].includes(snapshot.phase);
const selectedDrive = () => drives.find(drive => drive.id === ui.drive.value);
const size = bytes => bytes >= 1024 ** 3
  ? (bytes / 1024 ** 3).toFixed(2) + ' GiB'
  : (bytes / 1024 ** 2).toFixed(1) + ' MiB';

function sync() {
  const drive = selectedDrive();
  const archive = ui.mode.value === 'archive';
  ui.format.textContent = archive
    ? 'Uploads a ZIP of the mounted disc’s readable files to the server’s Disc Images inbox. Blu-ray menus and playlists are stored as files.'
    : 'Reads the CD into lossless WAV tracks and sends the album to the server’s music sorter.';
  if (archive && drive && !drive.mounted) ui.format.textContent += ' Mount the disc in your file manager, then refresh drives.';
  ui.start.disabled = active() || scanning || !server || !drive || (archive && !drive.mounted);
  ui.refresh.disabled = active() || scanning;
  ui.drive.disabled = active() || scanning || drives.length === 0;
  ui.mode.disabled = ui.title.disabled = active();
  ui.cancel.hidden = !['reading', 'uploading'].includes(snapshot.phase);
}

function render(state) {
  snapshot = state;
  if (ui.status.textContent !== (state.message || '')) ui.status.textContent = state.message || '';
  ui.progress.hidden = !state.total;
  if (state.total) {
    ui.progress.max = state.total;
    ui.progress.value = state.done || 0;
  }
  ui.transferred.textContent = state.total ? size(state.done || 0) + ' of ' + size(state.total) + ' transferred' : '';
  ui.job.textContent = state.jobId ? 'Server job ' + state.jobId : '';
  sync();
}

function suggestTitle() {
  if (!ui.title.value || ui.title.value === autoTitle) {
    autoTitle = selectedDrive()?.label?.trim() || '';
    ui.title.value = autoTitle;
  }
}

async function refresh() {
  if (scanning || active()) return;
  scanning = true;
  sync();
  try {
    const selected = ui.drive.value;
    ({ drives, server } = await window.discImport.drives());
    ui.destination.textContent = server ? 'Paired server · ' + server : 'Pair this client with a PCGA server to import discs.';
    const options = drives.map(drive => new Option(drive.id + (drive.label ? ' · ' + drive.label : drive.mounted ? ' · Mounted disc' : ' · No mounted volume'), drive.id));
    ui.drive.replaceChildren(...(options.length ? options : [new Option('No optical drives found', '')]));
    if (drives.some(drive => drive.id === selected)) ui.drive.value = selected;
    suggestTitle();
  } catch (error) {
    drives = [];
    ui.drive.replaceChildren(new Option('Drive scan failed', ''));
    ui.status.textContent = error.message;
  } finally {
    scanning = false;
    sync();
  }
}

ui.refresh.onclick = refresh;
ui.drive.onchange = () => { suggestTitle(); sync(); };
ui.mode.onchange = sync;
ui.cancel.onclick = () => window.discImport.cancel();
ui['import-form'].onsubmit = async event => {
  event.preventDefault();
  if (ui.start.disabled) return;
  const { value: id } = ui.drive;
  const mode = ui.mode.value;
  const title = ui.title.value;
  render({ phase: 'reading', message: 'Checking the disc and paired server…' });
  try { render(await window.discImport.start(id, mode, title, server)); }
  catch (error) { render({ phase: 'error', message: error.message }); }
};

window.discImport.onProgress(render);
window.discImport.state().then(state => {
  render(state);
  // Populate the controls after opening the window during a running import too.
  if (!active()) refresh();
  else ui.destination.textContent = 'Import in progress';
});
let wasActive = false;
setInterval(async () => {
  if (snapshot.phase === 'processing') await window.discImport.poll();
  if (wasActive && !active()) await refresh();
  wasActive = active();
}, 2500);
