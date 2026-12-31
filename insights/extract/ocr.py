"""Step 3: read on-screen text and join repeats into time ranges."""

import re
import sys
from difflib import SequenceMatcher
from functools import lru_cache
from threading import Lock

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


def read_text(path):
    """Read one image on this computer. Returns [(line, confidence)], top to bottom."""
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
    lines = sorted(
        (min(y for _, y in box), text.strip(), float(score))
        for box, text, score in zip(found.boxes.tolist(), found.txts, found.scores)
    )
    return [(text, score) for _, text, score in lines if text]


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
        lines = []
        for found in request.results() or []:
            best = found.topCandidates_(1)
            if best:
                top = found.boundingBox().origin.y + found.boundingBox().size.height
                lines.append((-top, str(best[0].string()).strip(), float(best[0].confidence())))
        return [(text, confidence) for _, text, confidence in sorted(lines) if text]
