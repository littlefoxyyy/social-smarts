"""Step 3: choose and save video frames, keeping the time of each one."""

import re
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageChops, ImageStat

from .media import SAFE_INPUT, MediaError, run


def sections(duration, size=600.0):
    """Split a long video so every part gets its own frame budget."""
    result, start = [], 0.0
    while start < duration:
        end = min(start + size, duration)
        result.append((start, end))
        start = end
    return result


def sample_times(start, end, cuts, budget=60, min_gap=0.25):
    """cuts is a list of (time, score). Returns sorted frame times."""
    length = end - start
    if length <= 0:
        return []
    step = max(1.0, length / (budget / 2))
    if length < step:
        times = [start + length / 2]
    else:
        times = [start + step * (i + 0.5) for i in range(int(length / step))]
    for cut, _score in sorted(cuts, key=lambda c: -c[1]):
        if len(times) >= budget:
            break
        t = cut + 0.2                      # just after the cut, past the blend
        if start <= t < end and all(abs(t - other) >= min_gap for other in times):
            times.append(t)
    return sorted(times)


def scene_cuts(video, threshold=0.3):
    output = run(
        "ffmpeg", *SAFE_INPUT, "-i", str(video.resolve()), "-an", "-vf",
        f"scale=320:-2,select='gt(scene,{threshold})',metadata=print:file=-",
        "-f", "null", "-",
    ).decode(errors="replace")
    times = re.findall(r"pts_time:([\d.]+)", output)
    scores = re.findall(r"scene_score=([\d.]+)", output)
    return [(float(t), float(s)) for t, s in zip(times, scores)]


def extract_frames(video, duration, folder):
    """Save full-size frames. Returns ([(time, path)], [failed times])."""
    try:
        cuts = scene_cuts(video)
    except MediaError:
        cuts = []                          # regular intervals still cover the video
    times = [t for start, end in sections(duration) for t in sample_times(start, end, cuts)]

    def save(job):
        index, time = job
        path = folder / f"frame-{index:04d}.jpg"
        try:
            run("ffmpeg", *SAFE_INPUT, "-ss", f"{time:.3f}", "-i", str(video.resolve()),
                "-frames:v", "1", "-q:v", "2", "-y", str(path), timeout=60)
        except MediaError:
            pass
        return time, path if path.exists() else None

    with ThreadPoolExecutor(max_workers=4) as pool:
        saved = list(pool.map(save, enumerate(times, 1)))
    return [(t, p) for t, p in saved if p], [t for t, p in saved if not p]


def largest_gap(times, duration):
    points = [0.0, *sorted(times), duration]
    return max(b - a for a, b in zip(points, points[1:]))


def distinct(frames, threshold=4.0):
    """Drop frames that look the same as the last one kept."""
    kept, last = [], None
    for item, path in frames:
        with Image.open(path) as image:
            small = image.convert("L").resize((32, 32))
        if last is None or ImageStat.Stat(ImageChops.difference(small, last)).mean[0] >= threshold:
            kept.append((item, path))
            last = small
    return kept


def spread(items, limit):
    """Pick up to `limit` items evenly, always keeping the first and last."""
    if len(items) <= limit:
        return list(items)
    return [items[round(i * (len(items) - 1) / (limit - 1))] for i in range(limit)]
