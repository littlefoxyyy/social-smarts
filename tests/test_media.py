"""Real clips, real transcription and real text recognition on this Mac."""

import subprocess

import pytest

from conftest import FakeModel, make_clip, report
from insights.errors import Blocked
from insights.models.base import build_request
from insights.workflow import ask, prepare_upload

pytestmark = pytest.mark.media
WORDS = "Biaya parkir dibayar terpisah oleh penumpang."


def kinds(record, kind):
    return [e for e in record.evidence if e.kind == kind]


def test_speech_only_detail_disappears_with_the_audio(store, tmp_path):
    clip = make_clip(tmp_path, "spoken", [(6, "Bandara ke Ubud\nRp300.000")], WORDS)
    record = prepare_upload("me", store, clip)
    speech = kinds(record, "speech")
    assert "parkir" in " ".join(e.text for e in speech).lower()
    assert 0.5 <= speech[0].start_s <= 2 and speech[-1].end_s <= 6.5

    muted = tmp_path / "muted.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(clip), "-an", "-c:v", "copy", str(muted)], check=True)
    silent = prepare_upload("me", store, muted)
    assert "parkir" not in " ".join(e.text or "" for e in silent.evidence).lower()
    assert silent.coverage["speech"].status == "absent"


def test_silent_text_is_tied_to_the_right_frames(store, tmp_path):
    clip = make_clip(tmp_path, "silent", [(3, "Bandara ke Ubud\nRp300.000"), (3, "Bandara ke Ubud\nRp800.000")])
    record = prepare_upload("me", store, clip)
    found = {e.text: (e.start_s, e.end_s) for e in kinds(record, "ocr")}
    first = next(v for k, v in found.items() if "300.000" in k)
    second = next(v for k, v in found.items() if "800.000" in k)
    assert first[1] < 3 <= second[0]
    assert kinds(record, "speech") == []

    # Identical frames are sent once, and frames that were not sent cannot be cited.
    request = build_request(record, store.folder(record), "", "id", 20)
    assert len(request.images) == 2 and len(kinds(record, "frame")) >= 6
    unsent = next(e.id for e in kinds(record, "frame") if e.id not in dict(request.images))
    assert ask(record, "", FakeModel(report(evidence=[unsent])), store).answer_failed


def test_one_failed_extractor_does_not_stop_the_others(store, tmp_path):
    clip = make_clip(tmp_path, "part", [(3, "Promo Rp50.000")], "Halo")

    def broken(*_):
        raise RuntimeError("boom")

    record = prepare_upload("me", store, clip, transcribe=broken)
    assert record.coverage["speech"].status == "failed" and kinds(record, "ocr")


def test_disguised_playlist_cannot_read_other_files(store, tmp_path):
    secret = make_clip(tmp_path, "secret", [(2, "SECRET 123")])
    trap = tmp_path / "trap.mp4"
    trap.write_text(f"#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\n{secret}\n#EXT-X-ENDLIST\n")
    with pytest.raises(Blocked):
        prepare_upload("me", store, trap)
    trap.write_text(f"ffconcat version 1.0\nfile '{secret}'\n")
    with pytest.raises(Blocked):
        prepare_upload("me", store, trap)
