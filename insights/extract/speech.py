"""Step 3: timed speech, from platform captions or a local model."""

import html
import os
import re
from functools import lru_cache

from .media import SAFE_INPUT, run

STAMP = re.compile(r"(?:(\d+):)?(\d\d):(\d\d)[.,](\d{3})")


def read_vtt(path):
    """Return [(start, end, text, unclear)]."""
    segments = []
    for block in re.split(r"\n\s*\n", path.read_text(encoding="utf-8").replace("\r\n", "\n")):
        lines = block.strip().split("\n")
        index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if index is None:
            continue
        stamps = STAMP.findall(lines[index])
        text = html.unescape(re.sub(r"<[^>]*>", "", " ".join(lines[index + 1:]))).strip()
        if len(stamps) >= 2 and text:
            start, end = (
                int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000
                for h, m, s, ms in stamps[:2]
            )
            segments.append((start, end, text, False))
    return segments


@lru_cache(maxsize=1)
def _model(name):
    from faster_whisper import WhisperModel

    return WhisperModel(name, device="cpu", compute_type="int8")


def transcribe(video):
    """Transcribe on this computer. Returns [(start, end, text, unclear)]."""
    import numpy

    # ffmpeg decodes the audio, so faster-whisper never opens the untrusted file.
    samples = run("ffmpeg", *SAFE_INPUT, "-i", str(video.resolve()), "-vn", "-ac", "1",
                  "-ar", "16000", "-f", "s16le", "-")
    audio = numpy.frombuffer(samples, numpy.int16).astype(numpy.float32) / 32768
    model = _model(os.environ.get("INSIGHTS_WHISPER_MODEL", "small"))
    # The voice filter skips music and silence, where the model invents words.
    found, _info = model.transcribe(audio, vad_filter=True, condition_on_previous_text=False)
    return [
        (s.start, s.end, s.text.strip(), s.avg_logprob < -0.8 or s.no_speech_prob > 0.5)
        for s in found
        if s.text.strip()
    ]
