import math


def source_lock(root, rel):
    directory = root / 'media/cold-archive/.encode-locks'
    ensure_inside(root, directory, root / 'media/cold-archive')
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (hashlib.sha256(str(rel).encode()).hexdigest() + '.lock')
    descriptor = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    handle = os.fdopen(descriptor, 'a+')
    fcntl.flock(handle, fcntl.LOCK_EX)
    return handle


def stage_progress(progress, rel, phase, state='preparing'):
    started = time.monotonic()
    def callback(done, total):
        if not progress: return
        elapsed = time.monotonic() - started
        rate = done / elapsed if elapsed > 0 and done else 0
        progress(new_state('encode', rel, state, phase=phase,
                           percent=round(min(100, 100*done/total), 1) if total else None,
                           bytes_done=done, bytes_total=total, elapsed_seconds=round(elapsed, 1),
                           speed_bytes_per_sec=round(rate), eta_seconds=round((total-done)/rate) if rate else None))
    return callback


def ffmpeg_progress(stream, duration, rel):
    started = time.monotonic(); metrics = {}
    def number(value, default=0):
        try:
            value = float(str(value).removesuffix('x'))
            return value if math.isfinite(value) else default
        except (ValueError, TypeError): return default
    for line in stream or []:
        key, separator, value = line.strip().partition('=')
        if not separator: continue
        metrics[key] = value
        if key != 'progress': continue
        elapsed = max(0, time.monotonic()-started)
        seconds = max(0, number(metrics.get('out_time_us'))/1000000)
        speed = max(0, number(metrics.get('speed')))
        eta = max(0, duration-seconds)/speed if duration and speed else None
        yield new_state('encode', rel, 'encoding', phase='encoding',
                        percent=round(min(99, 100*seconds/duration), 1) if duration else None,
                        encoded_seconds=round(seconds, 1), duration_seconds=duration,
                        speed_x=round(speed, 2), fps=number(metrics.get('fps')),
                        output_bytes=max(0, int(number(metrics.get('total_size')))),
                        elapsed_seconds=round(elapsed, 1), eta_seconds=round(eta) if eta is not None else None)


def checksum_with_progress(path, progress=None):
    total = regular(path).st_size; done = 0; last = 0
    h = hashlib.sha256()
    if progress: progress(0, total)
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(4 << 20), b''):
            h.update(chunk); done += len(chunk)
            if progress and time.monotonic()-last >= .5:
                progress(done, total); last = time.monotonic()
    if progress: progress(done, total)
    return h.hexdigest()
