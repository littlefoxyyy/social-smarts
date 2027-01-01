"""Step 7: Markdown and JSON from the same checked report."""

import json
import re

from .blocks import blocks
from .text import t

ESCAPE = re.compile(r"([\\`*_\[\]|~$!]|(?<!&)#)")


def plain(text):
    """Show untrusted text as text: no HTML, images, links or formatting."""
    text = " ".join((text or "").split())
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    # Same appearance, but Markdown viewers no longer turn addresses into links.
    text = text.replace("://", "&#58;//").replace("@", "&#64;")
    text = re.sub(r"(?i)\bwww\.", lambda m: m[0][:-1] + "&#46;", text)
    return ESCAPE.sub(r"\\\1", text)


def clock(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes:02d}:{seconds:02d}"


def when(item):
    if item.photo:
        return str(item.photo)
    if item.start_s is None:
        return ""
    start, end = clock(item.start_s), clock(item.end_s)
    return start if start == end else f"{start}–{end}"


def label(item, language):
    place = when(item)
    kind = "photo_text" if item.photo and item.kind == "ocr" else item.kind
    if item.photo:
        return f"{item.id} · {t(kind, language)} {place}"
    return f"{item.id} · {t(kind, language)}" + (f" · {place}" if place else "")


def coverage_rows(record, language, result=None):
    """One row per kind of evidence: name, status code, status and details."""
    rows = []
    for name in ("caption", "speech", "screen_text", "visuals", "photos", "photo_text", "other_media"):
        item = record.coverage.get(name)
        if not item:
            continue
        details = [t(item.method, language, n=item.count)] if item.method else []
        if item.largest_gap_s is not None:
            details.append(t("gap", language, s=item.largest_gap_s))
        if item.missing:
            details.append(t("missing", language, times=", ".join(clock(a) for a, _ in item.missing)))
        if result and name == ("visuals" if "visuals" in record.coverage else "photos"):
            details.append(t("images_sent", language, n=result.images_sent))
            if result.images_skipped:
                details.append(t("images_skipped", language, n=result.images_skipped))
        rows.append({
            "name": t(name, language), "status": item.status,
            "label": t(item.status, language), "details": "; ".join(details),
        })
    return rows


def coverage_lines(record, language, result=None):
    return [
        f"**{row['name']}:** {row['label']}" + (f" ({row['details']})" if row["details"] else "")
        for row in coverage_rows(record, language, result)
    ]


def answer_text(result):
    if result.answer_failed:
        return t("answer_failed", result.language)
    prefix = {"partial": "partial_answer", "unanswerable": "unanswerable"}.get(result.report.answer.status)
    text = plain(result.report.answer.text)
    return f"**{t(prefix, result.language)}.** {text}" if prefix else text


def lead_sections(question):
    """Shown before the summary: what is in the content, then what it means. An answer comes first."""
    return () if question else ("identifications", "explanations")


def section_order(question):
    """What follows. A summary leads with insights. An answer leads with what supports it."""
    first = ("conflicts", "observations", "interpretations") if question else ("interpretations", "observations", "conflicts")
    return (*first, "recommendations", "unanswered")


def to_markdown(result):
    language, record, report = result.language, result.record, result.report
    source = record.source

    def references(ids):
        items = [record.find(i) for i in dict.fromkeys(ids)]
        return " [" + "; ".join(label(i, language) for i in items if i) + "]" if ids else ""

    out = [f"# {t('title', language)}", ""]
    out.append(f"- **{t('source', language)}:** " + (f"<{source.url}>" if source.url else t("uploaded", language)))
    if source.author:
        out.append(f"- **{t('author', language)}:** {plain(source.author)}")
    out.append(f"- **{t('captured', language)}:** {source.captured_at}")
    out.append(f"- **{t('model', language)}:** {result.provider}, {result.model}")
    if result.question:
        out.append(f"- **{t('question', language)}:** {plain(result.question)}")

    for name in lead_sections(result.question):
        entries = getattr(report, name)
        if entries:
            out += ["", f"## {t(name, language)}"]
            for entry in entries:
                out += ["", f"### {plain(entry.title)}", "", plain(entry.text) + references(entry.evidence)]
                if entry.points:
                    out += ["", *(f"- {plain(point)}" for point in entry.points)]
                for block in blocks(entry, plain):
                    out += ["", f"**{plain(block['label'])}**" + (f" ({t('estimated', language)})" if block.get("estimated") else ""), "", block["markdown"]]
    heading = "answer" if result.question else "summary"
    out += ["", f"## {t(heading, language)}", "", answer_text(result) + references(report.answer.evidence)]
    for name in section_order(result.question):
        entries = getattr(report, name)
        if entries:
            out += ["", f"## {t(name, language)}", ""]
            for entry in entries:
                text = entry if isinstance(entry, str) else entry.text
                out.append(f"- {plain(text)}{references(getattr(entry, 'evidence', []))}")
    if result.claims_removed:
        out += ["", t("removed", language, n=result.claims_removed)]

    out += ["", f"## {t('coverage', language)}", ""]
    out += [f"- {line}" for line in coverage_lines(record, language, result)]
    out += ["", t("limits", language), "", f"## {t('evidence', language)}", ""]
    for item in record.evidence:
        if item.kind not in ("frame", "photo"):
            note = f" ({t('unclear', language)})" if item.unclear else ""
            out.append(f"- **{label(item, language)}**{note}: {plain(item.text)}")
    cited = {i for c in [report.answer, *report.identifications, *report.explanations, *report.observations, *report.interpretations, *report.conflicts] for i in c.evidence}
    out += [f"- **{label(e, language)}**" for e in record.evidence if e.kind in ("frame", "photo") and e.id in cited]
    return "\n".join(out) + "\n"


def to_json(result):
    return json.dumps(
        {
            "question": result.question or None,
            "model": {"provider": result.provider, "name": result.model},
            "report": result.report.model_dump(),
            "answer_failed_verification": result.answer_failed,
            "claims_removed": result.claims_removed,
            "record": record_dict(result.record),
        },
        ensure_ascii=False,
        indent=2,
    )


def record_dict(record):
    return record.model_dump(mode="json", exclude={"owner", "record_id", "video", "fingerprint"})
