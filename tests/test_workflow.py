"""The order of steps, checked with stand-ins for TikTok and the model."""

import io
import json

import pytest

import cli
from conftest import LINK, FakeModel, FakeSource, report
from insights.errors import Blocked, ModelError, Unreachable
from insights.models.base import BadFormat, Claim, Topic
from insights.render import to_json, to_markdown
from insights.workflow import ask, prepare, prepare_upload


def ready(store, source=None, **options):
    source = source or FakeSource()
    return prepare(LINK, "me", store, sources={"tiktok": source}, **options), source


def test_blocked_post_stops_before_any_model_call(store, monkeypatch, capsys):
    monkeypatch.setattr("insights.workflow.SOURCES", {"tiktok": FakeSource(error=Blocked("post_blocked"))})
    model = FakeModel(report())
    assert cli.main([LINK], model, store) == 1
    assert model.requests == []
    assert "Unggah video" in capsys.readouterr().err
    assert list(store.root.iterdir()) == []


def test_post_with_nothing_readable_is_blocked(store):
    with pytest.raises(Blocked):
        ready(store, FakeSource(caption=None))
    assert list(store.root.iterdir()) == []


def test_follow_up_and_model_change_make_no_platform_request(store):
    record, source = ready(store)
    before = list(source.calls)
    for model in (FakeModel(report()), FakeModel(report())):
        ask(record, "Why?", model, store)
        ask(record, "And then?", model, store)
    assert source.calls == before == ["fetch"]


def test_same_link_is_reused_until_the_post_changes(store):
    first, source = ready(store)
    assert ready(store, source)[0].record_id == first.record_id
    assert source.calls == ["fetch", "metadata"]
    source.caption = "Edited"
    changed, _ = ready(store, source)
    assert changed.record_id != first.record_id and changed.evidence[0].text == "Edited"
    assert ready(store, source, refresh=True)[0].record_id != changed.record_id


def test_another_user_never_gets_a_saved_record(store):
    first, source = ready(store)
    other = prepare(LINK, "someone-else", store, sources={"tiktok": source})
    assert other.record_id != first.record_id


def test_saved_copy_is_offered_when_the_platform_is_down_but_not_when_blocked(store):
    first, source = ready(store)
    source.error = Unreachable()
    with pytest.raises(Unreachable) as caught:
        ready(store, source)
    assert caught.value.saved.record_id == first.record_id
    source.error = Blocked("post_blocked")
    with pytest.raises(Blocked):
        ready(store, source)


def test_missing_counts_stay_unknown(store):
    record, _ = ready(store)
    assert record.source.like_count is None


def test_one_correction_then_the_claim_is_removed(store):
    record, _ = ready(store)
    bad = report(observations=[Claim(text="made up", evidence=["E99"], quote=None)])
    model = FakeModel(bad)
    result = ask(record, "", model, store)
    assert len(model.requests) == 2 and "unknown evidence ['E99']" in model.requests[1][1]
    assert result.claims_removed == 1 and result.report.observations == []
    assert "1 klaim dihapus" in to_markdown(result)

    model = FakeModel(bad, report())
    assert ask(record, "", model, store).claims_removed == 0


def test_unverified_answer_is_replaced(store):
    record, _ = ready(store)
    result = ask(record, "Q?", FakeModel(report(evidence=["E99"])), store)
    assert result.answer_failed and "diverifikasi" in to_markdown(result)


def test_model_failure_keeps_the_record(store):
    record, source = ready(store)
    for failure in (ModelError("model_limit"), BadFormat("cut short")):
        with pytest.raises(ModelError):
            ask(record, "", FakeModel(failure), store)
    assert ask(record, "", FakeModel(report()), store).report.answer.text == "ok"
    assert source.calls == ["fetch"]


def test_exports_keep_link_coverage_and_references(store):
    record, _ = ready(store)
    claim = Claim(text="Asks for a flight number", evidence=["E1"], quote="flight number")
    result = ask(record, "What?", FakeModel(report(observations=[claim])), store, "en")
    text = to_markdown(result)
    assert LINK in text and "## Coverage" in text and "[E1 · Caption]" in text
    assert "Send your flight number." in text
    data = json.loads(to_json(result))
    assert data["record"]["source"]["url"] == LINK and data["record"]["coverage"]["speech"]["status"] == "unavailable"
    assert "owner" not in data["record"]


def test_command_line_writes_a_report(store, tmp_path, monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    out = tmp_path / "r.md"
    assert cli.main(["--text", "Halo", "-o", str(out)], FakeModel(report()), store) == 0
    assert "# Laporan postingan" in out.read_text()
    assert cli.main(["--delete-all"], None, store) == 0
    assert list(store.root.iterdir()) == []


def test_no_question_asks_for_a_summary_with_insights_first(store):
    record, _ = ready(store)
    lists = dict(interpretations=[Claim(text="Pesan", evidence=["E1"], quote=None)],
                 observations=[Claim(text="Poin", evidence=["E1"], quote=None)],
                 identifications=[Topic(title="Isi", text="Teks", evidence=["E1"])],
                 explanations=[Topic(title="Arti", text="Teks", evidence=["E1"])])
    model = FakeModel(report(**lists))
    text = to_markdown(ask(record, "", model, store))
    assert "summary of three to five sentences" in model.requests[0][1]
    assert text.index("## Identifikasi isi") < text.index("## Penjelasan") < text.index("## Ringkasan") < text.index("## Insight") < text.index("## Poin utama")
    text = to_markdown(ask(record, "Berapa?", model, store))
    assert "Question: Berapa?" in model.requests[1][1] and "insights" not in model.requests[1][1]
    assert text.index("## Jawaban") < text.index("## Poin utama") < text.index("## Insight")


def test_threads_is_recognized_and_explained(store):
    with pytest.raises(Blocked) as caught:
        prepare("https://www.threads.com/@a/post/CuXFPIeLLod", "me", store)
    assert caught.value.code == "platform_unreadable"


def test_every_platform_has_a_reader():
    from insights.platforms import PLATFORMS
    from insights.workflow import SOURCES
    assert SOURCES.keys() == PLATFORMS.keys()
