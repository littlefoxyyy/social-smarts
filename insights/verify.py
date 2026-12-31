"""Step 6: check every reference before a claim is shown."""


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
    for name, minimum in (("observations", 1), ("interpretations", 1), ("conflicts", 2)):
        for index, claim in enumerate(report.get(name, [])):
            check(f"{name}[{index}]", claim, minimum)
    return errors


def remove_failed(report, errors):
    """Drop claims that failed. Returns (report, removed count, answer failed)."""
    failed = {path for path, _ in errors}
    changes, removed = {}, 0
    for name in ("observations", "interpretations", "conflicts"):
        claims = getattr(report, name)
        kept = [c for i, c in enumerate(claims) if f"{name}[{i}]" not in failed]
        removed += len(claims) - len(kept)
        changes[name] = kept
    return report.model_copy(update=changes), removed, "answer" in failed
