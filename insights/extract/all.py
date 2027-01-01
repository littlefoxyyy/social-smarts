"""Step 3: run each extractor on its own, so one failure stops nothing else."""

import logging

from ..errors import Blocked
from ..record import Coverage, Evidence
from . import frames as frames_module
from . import ocr as ocr_module
from . import speech as speech_module
from .media import MediaError, probe

log = logging.getLogger(__name__)
MAX_DURATION = 60 * 60


def extract(assets, folder, read_text=None, transcribe=None):
    """Returns (evidence, coverage, duration)."""
    items, coverage = [], {}
    metadata = assets.metadata
    if metadata.caption:
        items.append(Evidence(kind="caption", text=metadata.caption, method=assets.caption_method))
        coverage["caption"] = Coverage(status="available", method=assets.caption_method)
    else:
        # An upload cannot tell us whether the original post had a caption.
        known = assets.caption_method == "platform"
        coverage["caption"] = Coverage(status="absent" if known else "unavailable")

    duration, has_video, has_audio = metadata.duration, False, False
    status = "unavailable"
    if assets.video:
        try:
            probed, has_video, has_audio = probe(assets.video)
            duration = probed or duration
        except MediaError:
            status = "failed"
    if duration and duration > MAX_DURATION:
        raise Blocked("too_long")

    speech, coverage["speech"] = _speech(
        assets, has_audio, has_video, status, transcribe or speech_module.transcribe
    )
    items += speech
    if has_video and duration:
        visual, coverage["visuals"], coverage["screen_text"] = _visual(
            assets.video, duration, folder, read_text or ocr_module.read_text
        )
        items += visual
    else:
        coverage["visuals"] = coverage["screen_text"] = Coverage(
            status="failed" if has_video else status
        )
    if assets.photos or assets.photos_failed:
        if not assets.video:
            del coverage["visuals"], coverage["screen_text"]     # there is no video to speak of
        photos, coverage["photos"], coverage["photo_text"] = _photos(assets, read_text or ocr_module.read_text)
        items += photos
    if assets.other_media:
        coverage["other_media"] = Coverage(status="unavailable", method="first_video_only", count=assets.other_media)
    return items, coverage, duration


def _photos(assets, read_text):
    items, unread, found = [], 0, 0
    for position, path in assets.photos:
        items.append(Evidence(kind="photo", method="post_photo", photo=position, image=path.name))
        try:
            lines = [(text, score) for text, score in read_text(path) if score >= 0.3]
        except Exception as error:
            log.warning("text recognition failed: %s", type(error).__name__)
            unread += 1
            continue
        if lines:
            found += 1
            items.append(Evidence(kind="ocr", text="\n".join(text for text, _ in lines), method="local_ocr",
                                  photo=position, unclear=any(score < 0.5 for _, score in lines)))
    if not assets.photos:
        return [], Coverage(status="failed"), Coverage(status="failed")
    photos = Coverage(status="partial" if assets.photos_failed else "available", method="post_photo", count=len(assets.photos))
    incomplete = unread or assets.photos_failed
    text = Coverage(status="failed" if unread == len(assets.photos) else "partial" if incomplete else "available" if found else "absent",
                    method="local_ocr", count=found)
    return items, photos, text


def _speech(assets, has_audio, has_video, status, transcribe):
    method = "platform_captions" if assets.timed_captions else "local_transcription"
    if not assets.timed_captions and not has_audio:
        if has_video:
            return [], Coverage(status="absent", method="no_audio_track")
        return [], Coverage(status=status)
    try:
        if assets.timed_captions:
            segments = speech_module.read_vtt(assets.timed_captions)
        else:
            segments = transcribe(assets.video)
    except Exception as error:  # any extractor may fail; the rest must continue
        log.warning("speech extraction failed: %s", type(error).__name__)
        return [], Coverage(status="failed", method=method)
    items = [
        Evidence(kind="speech", text=text, start_s=round(start, 2), end_s=round(end, 2),
                 method=method, unclear=unclear)
        for start, end, text, unclear in segments
    ]
    return items, Coverage(status="available" if items else "absent", method=method, count=len(items))


def _visual(video, duration, folder, read_text):
    frames, failed = frames_module.extract_frames(video, duration, folder)
    if not frames:
        return [], Coverage(status="failed"), Coverage(status="failed")
    gap = round(frames_module.largest_gap([t for t, _ in frames], duration), 1)
    items = [
        Evidence(kind="frame", start_s=round(t, 2), end_s=round(t, 2), method="sampled_frame",
                 image=path.name)
        for t, path in frames
    ]
    visuals = Coverage(
        status="partial" if failed else "sampled", method="sampled_frame", count=len(frames),
        largest_gap_s=gap, missing=tuple((round(t, 2), round(t, 2)) for t in failed),
    )

    read, unread, confidence = [], [], {}
    for time, path in frames:
        try:
            lines = [(t, c) for t, c in read_text(path) if c >= 0.3]
        except Exception as error:
            log.warning("text recognition failed: %s", type(error).__name__)
            unread.append(round(time, 2))
            continue
        for text, score in lines:
            confidence[text] = max(score, confidence.get(text, 0))
        read.append((round(time, 2), [text for text, _ in lines]))
    if not read:
        return items, visuals, Coverage(status="failed", method="local_ocr")
    spans = ocr_module.merge_ocr(read)
    items += [
        Evidence(kind="ocr", method="local_ocr", unclear=confidence[s["text"]] < 0.5, **s)
        for s in spans
    ]
    text = Coverage(
        status="partial" if unread or failed else "sampled", method="local_ocr", count=len(spans),
        largest_gap_s=gap, missing=tuple((t, t) for t in unread),
    )
    return items, visuals, text
