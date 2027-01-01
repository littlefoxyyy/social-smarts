"""Step 3: read on-screen text and join repeats into time ranges."""

import re
import sys
from difflib import SequenceMatcher
from functools import lru_cache
from threading import Lock

from PIL import Image

_one_at_a_time = Lock()


def same_text(a, b):
    a, b = (" ".join(s.casefold().split()) for s in (a, b))
    if re.findall(r"\d", a) != re.findall(r"\d", b):
        return False                       # Rp300,000 is not Rp800,000
    return SequenceMatcher(None, a, b).ratio() >= 0.9


def merge_ocr(frames):
    """frames is [(time, [line, ...])] in time order. Returns text spans."""
    done, open_spans = [], []
    for time, lines in frames:
        still_open = []
        for line in lines:
            match = next((s for s in open_spans if same_text(s["text"], line)), None)
            if match:
                open_spans.remove(match)
                match["end_s"] = time
            else:
                match = {"text": line, "start_s": time, "end_s": time}
            still_open.append(match)
        done += open_spans                 # not seen in this frame
        open_spans = still_open
    return sorted(done + open_spans, key=lambda s: s["start_s"])


def reading_order(lines):
    """Sort lines the way a person reads them. Each line is (left, top, right, bottom, ...), with top < bottom.

    Cuts the picture at empty bands: first across, so a table is read row by row, then down, so a
    side note is not mixed into the text beside it.
    """
    if len(lines) < 2:
        return list(lines)
    height = sorted(line[3] - line[1] for line in lines)[len(lines) // 2]
    for low, high, gap in ((1, 3, 0.7), (0, 2, 0.8)):
        parts, end = [[]], None
        for line in sorted(lines, key=lambda line: line[low]):
            if end is not None and line[low] - end > gap * height:
                parts.append([])
            parts[-1].append(line)
            end = line[high] if end is None else max(end, line[high])
        if len(parts) > 1:
            return [line for part in parts for line in reading_order(part)]
    rows = []                              # pieces of one line may differ by a few pixels in height
    for line in sorted(lines, key=lambda line: line[1] + line[3]):
        if rows and (line[1] + line[3] - rows[-1][0][1] - rows[-1][0][3]) / 2 < 0.5 * height:
            rows[-1].append(line)
        else:
            rows.append([line])
    return [line for row in rows for line in sorted(row, key=lambda line: line[0])]


def read_text(path):
    """Read one image on this computer. Returns [(line, confidence)] in reading order."""
    return _read_with_vision(path) if sys.platform == "darwin" else _read_with_rapidocr(path)


@lru_cache(maxsize=1)
def _rapidocr():
    from rapidocr import RapidOCR

    return RapidOCR(params={"Global.log_level": "error"})


def _read_with_rapidocr(path):
    with _one_at_a_time:
        found = _rapidocr()(str(path.resolve()))
    if found.txts is None:
        return []
    lines = [
        (min(x for x, _ in box), min(y for _, y in box), max(x for x, _ in box), max(y for _, y in box), text.strip(), float(score))
        for box, text, score in zip(found.boxes.tolist(), found.txts, found.scores)
    ]
    return [(text, score) for *_, text, score in reading_order(lines) if text]


def _read_with_vision(path):
    import objc
    import Vision
    from Foundation import NSURL

    with objc.autorelease_pool():
        request = Vision.VNRecognizeTextRequest.alloc().init()
        request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
        request.setUsesLanguageCorrection_(False)   # keep prices and names as written
        request.setRecognitionLanguages_(["id-ID", "en-US"])
        handler = Vision.VNImageRequestHandler.alloc().initWithURL_options_(
            NSURL.fileURLWithPath_(str(path.resolve())), None
        )
        ok, error = handler.performRequests_error_([request], None)
        if not ok:
            raise RuntimeError(f"text recognition failed: {error}")
        with Image.open(path) as image:
            wide, high = image.size
        lines = []
        for found in request.results() or []:
            best = found.topCandidates_(1)
            if best:
                box = found.boundingBox()           # measured from the bottom left, 0 to 1
                left, bottom = box.origin.x * wide, (1 - box.origin.y) * high
                lines.append((left, bottom - box.size.height * high, left + box.size.width * wide, bottom,
                              str(best[0].string()).strip(), float(best[0].confidence())))
        return [(text, confidence) for *_, text, confidence in reading_order(lines) if text]
