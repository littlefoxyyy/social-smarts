"""Step 6: check every reference before a claim is shown."""

import re


def clean(text):
    return " ".join((text or "").casefold().split())


def verify(report, record):
    """Return a list of (path, problem). An empty list means it passed."""
    evidence = {item["id"]: item for item in record["evidence"]}
    duration = record["source"].get("duration_seconds")
    errors = []

    def check(path, claim, minimum):
        ids = claim.get("evidence", [])
        if len(set(ids)) < minimum:
            errors.append((path, f"needs {minimum} reference(s)"))
        unknown = [i for i in ids if i not in evidence]
        if unknown:
            errors.append((path, f"unknown evidence {unknown}"))
        cited = [evidence[i] for i in ids if i in evidence]
        for item in cited:
            end = item.get("end_s")
            if duration is not None and end is not None and end > duration + 0.5:
                errors.append((path, f"{item['id']} is after the end of the video"))
        quote = clean(claim.get("quote"))
        if quote and not any(quote in clean(item.get("text")) for item in cited):
            errors.append((path, "quote is not in the cited evidence"))

    answer = report["answer"]
    check("answer", answer, 0 if answer["status"] == "unanswerable" else 1)
    for name, minimum in (("identifications", 1), ("explanations", 1), ("observations", 1), ("interpretations", 1), ("conflicts", 2)):
        for index, claim in enumerate(report.get(name, [])):
            check(f"{name}[{index}]", claim, minimum)
    return errors


def unidentified(report, record):
    """For a report without a question: what the model saw but did not identify."""
    cited = {i for item in report["identifications"] for i in item["evidence"]}
    missing = [e["id"] for e in record["evidence"] if e["kind"] == "photo" and e["id"] not in cited]
    if missing:
        return [("identifications", f"no entry for photo(s) {', '.join(missing)}")]
    if not report["identifications"] or not report["explanations"]:
        return [("identifications", "identifications and explanations must not be empty")]
    return []


def words(text):
    return re.findall(r"\w+", (text or "").casefold())


def remove_invented(report, record):
    """Drop snippets that are not in the evidence they come from. Returns (report, removed count).

    The text read by the computer has small mistakes, so most of the words must match, not all of them.
    """
    texts = {e.id: e.text or "" for e in record.evidence}
    photos = {e.id: e.photo for e in record.evidence if e.photo}
    topics, removed = [], 0
    for topic in report.identifications:
        shown = {photos[i] for i in topic.evidence if i in photos}
        sources = [text for i, text in texts.items() if i in topic.evidence or photos.get(i) in shown]
        known = set(words(" ".join(sources)))
        kept = []
        for snippet in topic.snippets:
            wanted = words(snippet.text)
            if wanted and (not known or sum(w in known for w in wanted) >= 0.6 * len(wanted)):
                kept.append(snippet)
        removed += len(topic.snippets) - len(kept)
        topics.append(topic.model_copy(update={"snippets": kept}))
    return report.model_copy(update={"identifications": topics}), removed


def remove_failed(report, errors):
    """Drop claims that failed. Returns (report, removed count, answer failed)."""
    failed = {path for path, _ in errors}
    changes, removed = {}, 0
    for name in ("identifications", "explanations", "observations", "interpretations", "conflicts"):
        claims = getattr(report, name)
        kept = [c for i, c in enumerate(claims) if f"{name}[{i}]" not in failed]
        removed += len(claims) - len(kept)
        changes[name] = kept
    return report.model_copy(update=changes), removed, "answer" in failed
