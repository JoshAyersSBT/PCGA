const videoModal = document.getElementById('video-player-modal');
const videoPlayerPanel = videoModal.querySelector('.video-player-panel');
const videoOverlays = videoModal.querySelectorAll('.video-overlay');
const videoPlayerNote = document.getElementById('video-player-note');
const videoFullscreenButton = document.getElementById('video-fullscreen');
const VIDEO_IDLE_DELAY_MS = 3000;
const videoPickerSelector = CSS.supports('selector(select:open)') ? 'select:open' : 'select:focus';
let videoIdleTimer;
let videoPlaying = false;

function videoRuntimeSeconds() {
  const item = videoPortalPlayer.item || {};
  const ticks = Number(item.runtime_ticks) || 0;
  const seconds = Number(item.runtime_seconds) || 0;
  return ticks > 0 ? ticks / 10000000 : Math.max(0, seconds);
}

function videoAbsoluteSeconds() {
  const position = (Number(videoPortalPlayer.start_ticks) || 0) / 10000000 + (videoPlayer.currentTime || 0);
  const runtime = videoRuntimeSeconds();
  return Math.max(0, runtime > 0 ? Math.min(runtime, position) : position);
}

function renderVideoSelectors() {
  const {active, quality_options, quality, audio_streams, audio_stream_index, subtitle_streams, subtitle_stream_index} = videoPortalPlayer;
  const enabled = active && !videoReconfigureBusy;
  videoQuality.innerHTML = (quality_options.length ? quality_options : [{id:'auto', label:'Auto'}])
    .map(option => `<option value="${esc(option.id)}">${esc(option.label || option.id)}</option>`).join('');
  videoQuality.value = quality || videoPrefs.quality || 'auto';
  videoQuality.disabled = !enabled;

  const trackOptions = (tracks, kind) => tracks.map(track =>
    `<option value="${Number(track.index)}">${esc(track.label || `${kind} ${track.index}`)}</option>`).join('');
  videoAudioTrack.innerHTML = trackOptions(audio_streams, 'Audio') || '<option value="">Default audio</option>';
  if (audio_stream_index != null) videoAudioTrack.value = String(audio_stream_index);
  videoAudioTrack.disabled = !enabled || !audio_streams.length;
  videoSubtitleTrack.innerHTML = '<option value="-1">Off</option>' + trackOptions(subtitle_streams, 'Subtitle');
  videoSubtitleTrack.value = String(subtitle_stream_index ?? -1);
  videoSubtitleTrack.disabled = !enabled || !subtitle_streams.length;
  videoSpeed.value = String(videoPrefs.speed || 1);
  videoSpeed.disabled = !enabled;
}

function renderVideoHeading(item, source = {}) {
  const title = item.name || 'Jellyfin Video';
  const words = value => ' ' + value.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim() + ' ';
  const titleWords = words(title);
  const detail = String(item.subtitle || item.type || '').split('•').map(part => part.trim())
    .filter(part => part && !titleWords.includes(words(part)));
  if (source.width && source.height) detail.push(`${source.width}×${source.height}`);
  if (source.codec) detail.push(String(source.codec).toUpperCase());
  document.getElementById('video-player-title').textContent = title;
  const meta = document.getElementById('video-player-meta');
  meta.textContent = detail.join(' · ');
  meta.hidden = !detail.length;
}

function applyVideoFit() {
  const fill = videoPrefs.fit === 'cover';
  videoPlayer.classList.toggle('video-fill', fill);
  videoFit.textContent = fill ? 'Fill' : 'Fit';
  videoFit.setAttribute('aria-pressed', String(fill));
  videoFit.setAttribute('aria-label', fill ? 'Use fit-to-window video' : 'Fill the player window');
}

function renderVideoControls() {
  const runtime = videoRuntimeSeconds();
  const position = videoAbsoluteSeconds();
  if (!videoSeekDragging) {
    videoTimeCurrent.textContent = fmt(position);
    videoSeek.disabled = runtime <= 0 || videoReconfigureBusy;
    videoSeek.max = runtime > 0 ? String(Math.max(1, Math.round(runtime))) : '1';
    videoSeek.value = String(position);
    videoSeek.style.setProperty('--pcga-seek-fill', `${runtime > 0 ? 100 * position / runtime : 0}%`);
  }
  videoTimeTotal.textContent = runtime > 0 ? fmt(runtime) : '—';
  videoPlayPause.textContent = videoPlayer.paused ? '▶' : 'Ⅱ';
  videoPlayPause.setAttribute('aria-label', videoPlayer.paused ? 'Play' : 'Pause');
  videoPlayPause.disabled = !videoPortalPlayer.active || videoReconfigureBusy;
  videoMute.textContent = videoPlayer.muted ? '◉' : '○';
  videoMute.setAttribute('aria-label', videoPlayer.muted ? 'Unmute' : 'Mute');
  videoVolume.value = String(Math.round(videoPlayer.volume * 100));
  const fullscreen = videoFullscreenActive();
  videoFullscreenButton.textContent = fullscreen ? '🗗' : '⛶';
  videoFullscreenButton.setAttribute('aria-label', fullscreen ? 'Exit fullscreen player' : 'Fullscreen player');
}

function videoFullscreenActive() {
  return (document.fullscreenElement || document.webkitFullscreenElement) === videoPlayerPanel;
}

function setVideoIdle(idle) {
  if (videoPlayerPanel.classList.contains('video-idle') === idle) return;
  if (idle) {
    const focused = document.activeElement;
    if (Array.from(videoOverlays).some(overlay => overlay.contains(focused))) {
      focused.classList.remove('pcga-nav-selected');
      videoPlayerPanel.focus({preventScroll:true});
    }
  }
  videoPlayerPanel.classList.toggle('video-idle', idle);
  for (const overlay of videoOverlays) overlay.toggleAttribute('inert', idle);
}

function cancelVideoIdle() {
  clearTimeout(videoIdleTimer);
  setVideoIdle(false);
}

function scheduleVideoIdle() {
  clearTimeout(videoIdleTimer);
  if (!videoPlaying || videoPlayer.paused || videoPlayer.ended || videoPlayer.seeking ||
      !videoPortalPlayer.active || videoReconfigureBusy || !videoModal.classList.contains('show')) return;
  videoIdleTimer = setTimeout(() => {
    if (videoSeekDragging || videoPlayerPanel.querySelector(videoPickerSelector + ', input[type="range"]:active')) {
      scheduleVideoIdle();
      return;
    }
    setVideoIdle(true);
  }, VIDEO_IDLE_DELAY_MS);
}

function wakeVideoControls() {
  if (!videoModal.classList.contains('show')) return;
  setVideoIdle(false);
  scheduleVideoIdle();
}

function setVideoPlayerNote(message) {
  videoPlayerNote.textContent = message;
  if (message) wakeVideoControls();
}

function videoPlaybackPayload(event) {
  return {
    event, item_id:videoPortalPlayer.item?.id || '',
    play_session_id:videoPortalPlayer.play_session_id || '',
    media_source_id:videoPortalPlayer.media_source_id || '',
    position_ticks:Math.max(0, Math.round(videoAbsoluteSeconds() * 10000000)),
    paused:videoPlayer.paused, muted:videoPlayer.muted,
    volume:Math.round(videoPlayer.volume * 100), play_method:'Transcode'
  };
}

async function sendVideoPlaybackEvent(payload) {
  try {
    await fetch('/api/jellyfin/playback/event', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify(payload), keepalive:payload.event === 'stopped'
    });
  } catch (_) {}
}

async function reportVideoPortal(event) {
  if (videoPortalPlayer.active && videoPortalPlayer.play_session_id) {
    await sendVideoPlaybackEvent(videoPlaybackPayload(event));
  }
}

async function stopVideoPortal(failed = false, hide = true) {
  if (hide) {
    ++tvPlayGeneration; ++tvFinishGeneration; ++tvEpisodeGeneration;
    hideVideoFinished();
    videoPendingNext = null;
  }
  const stopped = videoPortalPlayer.active && !videoPortalPlayer.completed
    ? {...videoPlaybackPayload('stopped'), failed}
    : null;

  videoPlaying = false;
  cancelVideoIdle();
  videoPlayer.pause();
  videoPlayer.removeAttribute('src');
  videoPlayer.load();
  videoPortalPlayer = {
    active:false, item:null, play_session_id:'', media_source_id:'', started:false, start_ticks:0,
    quality:videoPrefs.quality || 'auto', audio_stream_index:null, subtitle_stream_index:-1,
    audio_streams:[], subtitle_streams:[], quality_options:[], video_stream:null
  };
  videoReconfigureBusy = false;
  videoSeekDragging = false;
  setVideoPlayerNote('');
  renderVideoControls();
  renderVideoSelectors();

  if (hide) {
    if (videoFullscreenActive()) {
      const exit = document.exitFullscreen || document.webkitExitFullscreen;
      try { await exit?.call(document); } catch (_) {}
    }
    videoModal.classList.remove('show');
    const returnFocus = libraryPlaybackReturnFocus;
    libraryPlaybackReturnFocus = null;
    if (returnFocus?.isConnected) requestAnimationFrame(() => returnFocus.focus({preventScroll:true}));
    applyBackgroundVideo();
    if (homeMediaOpen() && homeMediaLastFocus?.isConnected) {
      const homeFocus = homeMediaLastFocus;
      requestAnimationFrame(() => pcgaSetSelection(homeFocus, {focus:true, scroll:true}));
      homeMediaLastFocus = null;
    }
  }
  if (stopped) await sendVideoPlaybackEvent(stopped);
}

async function playVideoItem(item, forcedStartTicks = null, options = {}) {
  if (!item?.id) return;
  const request = ++tvPlayGeneration;
  tvEpisodeStarted(item);
  hideVideoFinished();
  cancelVideoIdle();
  const previous = videoPortalPlayer;
  const sameItem = previous.active && previous.item?.id === item.id;
  const quality = (options.quality ?? (previous.active ? previous.quality : videoPrefs.quality)) || 'auto';
  const audioIndex = options.audio_stream_index !== undefined ? options.audio_stream_index : sameItem ? previous.audio_stream_index : null;
  const subtitleIndex = options.subtitle_stream_index !== undefined ? options.subtitle_stream_index : sameItem ? previous.subtitle_stream_index : null;
  const sourceId = options.media_source_id ?? (sameItem ? previous.media_source_id : item.media_source_id) ?? '';
  if (previous.active) await stopVideoPortal(false, false);
  if (request !== tvPlayGeneration) return;
  if (portalSettings.pattern === 'video') stopBackgroundVideo();
  const resume = Number(item.resume_ticks) || 0;
  const runtime = Number(item.runtime_ticks) || 0;
  const startTicks = forcedStartTicks !== null ? Math.max(0, Number(forcedStartTicks) || 0)
    : resume > 300000000 && (!runtime || resume < runtime * .95) ? resume : 0;

  videoPlaying = false;
  videoReconfigureBusy = true;
  renderVideoHeading(item);
  videoModal.classList.add('show');
  if (!options.reconfigure && !options.episodeTransition) videoPlayerPanel.focus({preventScroll:true});
  setVideoPlayerNote('Preparing video…');
  renderVideoControls();
  renderVideoSelectors();
  try {
    const response = await fetch('/api/jellyfin/video/prepare', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({
        item_id:item.id, start_ticks:startTicks, quality, media_source_id:sourceId,
        audio_stream_index:audioIndex, subtitle_stream_index:subtitleIndex
      })
    });
    const data = await response.json().catch(() => ({}));
    if (request !== tvPlayGeneration) return;
    if (!response.ok) throw Error(data.detail || data.error || response.status);
    videoPortalPlayer = {
      active:true, item:{...item, ...data.item}, play_session_id:data.play_session_id || '',
      media_source_id:data.media_source_id || '', started:false, start_ticks:Number(data.start_ticks) || 0,
      quality:data.quality || quality, audio_stream_index:data.audio_stream_index ?? null,
      subtitle_stream_index:data.subtitle_stream_index ?? -1,
      audio_streams:Array.isArray(data.audio_streams) ? data.audio_streams : [],
      subtitle_streams:Array.isArray(data.subtitle_streams) ? data.subtitle_streams : [],
      quality_options:Array.isArray(data.quality_options) ? data.quality_options : [],
      video_stream:data.video_stream || null
    };
    videoPrefs.quality = videoPortalPlayer.quality;
    saveVideoPrefs();
    videoPlayer.src = data.stream_url;
    videoPlayer.load();
    videoPlayer.playbackRate = Math.max(.25, Math.min(4, Number(videoPrefs.speed) || 1));
    applyVideoFit();
    videoReconfigureBusy = false;
    renderVideoHeading(videoPortalPlayer.item, videoPortalPlayer.video_stream || {});
    renderVideoControls();
    renderVideoSelectors();
    if (options.preservePaused) setVideoPlayerNote('');
    else await requestVideoPlay();
  } catch (error) {
    if (request !== tvPlayGeneration) return;
    cancelTvCountdown();
    videoReconfigureBusy = false;
    renderVideoControls();
    renderVideoSelectors();
    setVideoPlayerNote(`Playback error: ${error.message || error}`);
  }
}

async function restartVideoWithSettings(changes = {}) {
  if (!videoPortalPlayer.active || videoReconfigureBusy) return;
  await playVideoItem(videoPortalPlayer.item, Math.round(videoAbsoluteSeconds() * 10000000), {
    reconfigure:true, preservePaused:videoPlayer.paused, ...changes
  });
}

async function seekVideoTo(seconds) {
  if (!videoPortalPlayer.active || videoReconfigureBusy) return;
  const runtime = videoRuntimeSeconds();
  const target = Math.max(0, runtime > 0 ? Math.min(runtime, Number(seconds) || 0) : Number(seconds) || 0);
  await playVideoItem(videoPortalPlayer.item, Math.round(target * 10000000), {
    reconfigure:true, preservePaused:videoPlayer.paused
  });
}

async function requestVideoPlay() {
  const request = tvPlayGeneration;
  try {
    await videoPlayer.play();
  } catch (error) {
    if (request !== tvPlayGeneration) return;
    if (error.name === 'AbortError') return;
    setVideoPlayerNote(error.name === 'NotAllowedError' ? 'Select Play to start playback.' : `Playback error: ${error.message || error}`);
  }
}

function toggleVideoPlayback() {
  if (!videoPortalPlayer.active || videoReconfigureBusy) return;
  if (videoPlayer.paused) requestVideoPlay();
  else videoPlayer.pause();
}

function toggleVideoFit() {
  videoPrefs.fit = videoPrefs.fit === 'cover' ? 'contain' : 'cover';
  saveVideoPrefs();
  applyVideoFit();
}

async function toggleVideoFullscreen() {
  try {
    if (videoFullscreenActive()) {
      const exit = document.exitFullscreen || document.webkitExitFullscreen;
      await exit?.call(document);
    } else {
      const enter = videoPlayerPanel.requestFullscreen || videoPlayerPanel.webkitRequestFullscreen;
      if (!enter) throw Error('This browser does not support player fullscreen.');
      await enter.call(videoPlayerPanel);
    }
  } catch (error) {
    setVideoPlayerNote(`Fullscreen unavailable. ${error.message || error}`);
  }
  renderVideoControls();
  wakeVideoControls();
}

videoPlayerPanel.addEventListener('pointermove', wakeVideoControls);
videoPlayerPanel.addEventListener('pointerdown', wakeVideoControls);
// The overlay appearing beneath a parked pointer must leave keyboard focus in place.
videoPlayerPanel.addEventListener('pointerover', event => {
  if (event.target.closest('.video-overlay')) event.stopPropagation();
});
videoPlayerPanel.addEventListener('focusin', event => {
  if (event.target !== videoPlayerPanel) wakeVideoControls();
});

document.addEventListener('keydown', event => {
  if (!videoModal.classList.contains('show')) return;
  const wasIdle = videoPlayerPanel.classList.contains('video-idle');
  wakeVideoControls();
  if (wasIdle && ['Enter','ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(event.key)) {
    event.preventDefault();
    pcgaSetSelection(videoPlayPause, {focus:true});
  }
}, true);
document.addEventListener('keydown', event => {
  if (event.defaultPrevented || !videoModal.classList.contains('show')) return;
  const focused = document.activeElement;
  if (pcgaTextEditingTarget(focused) || focused?.tagName === 'SELECT') return;
  const key = event.key.toLowerCase();
  if (key === 'k' || (key === ' ' && !focused?.matches('button,input'))) {
    event.preventDefault();
    toggleVideoPlayback();
  } else if (key === 'f') {
    event.preventDefault();
    toggleVideoFullscreen();
  } else if (key === 'm') {
    event.preventDefault();
    videoPlayer.muted = !videoPlayer.muted;
  } else if (['arrowleft','arrowright'].includes(key) && focused === videoPlayerPanel) {
    event.preventDefault();
    seekVideoTo(videoAbsoluteSeconds() + (key === 'arrowleft' ? -10 : 10));
  }
});

for (const event of ['fullscreenchange','webkitfullscreenchange']) {
  document.addEventListener(event, () => {
    renderVideoControls();
    wakeVideoControls();
  });
}
videoPlayer.addEventListener('dblclick', toggleVideoFullscreen);
videoPlayer.addEventListener('play', () => {
  renderVideoControls();
  wakeVideoControls();
  if (!videoPortalPlayer.active) return;
  if (videoPortalPlayer.play_session_id && !videoPortalPlayer.started) {
    videoPortalPlayer.started = true;
    reportVideoPortal('start');
  } else reportVideoPortal('progress');
});
videoPlayer.addEventListener('playing', () => {
  videoPlaying = true;
  setVideoPlayerNote('');
  wakeVideoControls();
});
for (const event of ['pause','waiting','ended','error']) {
  videoPlayer.addEventListener(event, () => {
    videoPlaying = false;
    cancelVideoIdle();
  });
}
videoPlayer.addEventListener('pause', () => {
  if (videoPlayerNote.textContent === 'Preparing video…') setVideoPlayerNote('');
  renderVideoControls();
  if (videoPortalPlayer.active) reportVideoPortal('progress');
});
videoPlayer.addEventListener('timeupdate', renderVideoControls);
videoPlayer.addEventListener('loadedmetadata', () => {
  videoPlayer.playbackRate = Math.max(.25, Math.min(4, Number(videoPrefs.speed) || 1));
  renderVideoControls();
});
videoPlayer.addEventListener('ratechange', () => {
  if (Math.abs(videoPlayer.playbackRate - (Number(videoPrefs.speed) || 1)) > .001) {
    videoPrefs.speed = videoPlayer.playbackRate;
    saveVideoPrefs();
  }
  renderVideoControls();
});
videoPlayer.addEventListener('volumechange', () => {
  renderVideoControls();
  if (videoPortalPlayer.active) reportVideoPortal('progress');
});
videoPlayer.addEventListener('seeking', cancelVideoIdle);
videoPlayer.addEventListener('seeked', () => {
  renderVideoControls();
  wakeVideoControls();
  if (videoPortalPlayer.active) reportVideoPortal('progress');
});
videoPlayer.addEventListener('ended', () => {
  if (videoPortalPlayer.active) finishVideoIntentionally();
});
videoPlayer.addEventListener('error', () => {
  if (!videoPortalPlayer.active || videoReconfigureBusy) return;
  setVideoPlayerNote('The portal could not continue this Jellyfin video stream.');
  reportVideoPortal('stopped');
});

videoSeek.addEventListener('input', () => {
  videoSeekDragging = true;
  videoTimeCurrent.textContent = fmt(Number(videoSeek.value) || 0);
  videoSeek.style.setProperty('--pcga-seek-fill', `${100 * Number(videoSeek.value) / Math.max(1, Number(videoSeek.max))}%`);
  wakeVideoControls();
});
videoSeek.addEventListener('change', () => {
  const target = Number(videoSeek.value) || 0;
  videoSeekDragging = false;
  seekVideoTo(target);
});
for (const event of ['pointercancel','blur']) {
  videoSeek.addEventListener(event, () => {
    videoSeekDragging = false;
    renderVideoControls();
  });
}
videoVolume.addEventListener('input', () => { videoPlayer.volume = Number(videoVolume.value) / 100; });
videoQuality.addEventListener('change', () => {
  videoPrefs.quality = videoQuality.value || 'auto';
  saveVideoPrefs();
  restartVideoWithSettings({quality:videoPrefs.quality});
});
videoAudioTrack.addEventListener('change', () => restartVideoWithSettings({audio_stream_index:Number(videoAudioTrack.value)}));
videoSubtitleTrack.addEventListener('change', () => restartVideoWithSettings({subtitle_stream_index:Number(videoSubtitleTrack.value)}));
videoSpeed.addEventListener('change', () => {
  videoPrefs.speed = Number(videoSpeed.value) || 1;
  saveVideoPrefs();
  videoPlayer.playbackRate = videoPrefs.speed;
});
setInterval(() => {
  if (videoPortalPlayer.active && !videoPlayer.paused) reportVideoPortal('progress');
}, 10000);
window.addEventListener('beforeunload', () => {
  if (videoPortalPlayer.active && videoPortalPlayer.play_session_id) {
    navigator.sendBeacon('/api/jellyfin/playback/event', new Blob(
      [JSON.stringify(videoPlaybackPayload('stopped'))], {type:'application/json'}
    ));
  }
});
