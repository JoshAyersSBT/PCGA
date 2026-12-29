const videoSkipSegment = document.getElementById('video-skip-segment');

function currentVideoSkipSegment() {
  const player = videoPortalPlayer;
  if (!player.active || player.completed || videoReconfigureBusy ||
      videoPlayer.readyState < 1 || videoPlayer.ended || videoPlayer.seeking) return null;
  const position = Math.round(videoAbsoluteSeconds() * 10000000);
  const runtime = Math.round(videoRuntimeSeconds() * 10000000);
  const segments = player.segments || [];
  return segments.find(segment =>
    (segment.type === 'intro' || segment.type === 'outro') &&
    Number.isSafeInteger(segment.start_ticks) && Number.isSafeInteger(segment.end_ticks) &&
    0 <= segment.start_ticks && segment.start_ticks <= position && position < segment.end_ticks &&
    segment.end_ticks <= runtime
  ) || null;
}

function renderVideoSkipSegment() {
  const segment = currentVideoSkipSegment();
  const label = segment?.type === 'outro' ? 'Skip credits' : 'Skip intro';
  if (segment && videoSkipSegment.textContent !== label) videoSkipSegment.textContent = label;
  if (!segment && document.activeElement === videoSkipSegment) {
    videoPlayerPanel.focus({preventScroll:true});
  }
  videoSkipSegment.hidden = !segment;
}

videoSkipSegment.addEventListener('click', () => {
  const segment = currentVideoSkipSegment();
  if (!segment) return;
  if (segment.type === 'outro' && segment.end_ticks === Math.round(videoRuntimeSeconds() * 10000000)) {
    finishVideoIntentionally(true);
  } else {
    seekVideoTo(segment.end_ticks / 10000000);
  }
});
