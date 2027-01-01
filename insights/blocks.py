"""What can be copied from a report: code, tables, charts and diagrams, as Markdown and as plain text."""

import re

CODE = {"py": "python", "js": "javascript", "ts": "typescript", "json": "json", "yaml": "yaml", "yml": "yaml", "sql": "sql",
        "html": "html", "css": "css", "sh": "bash", "go": "go", "rs": "rust", "java": "java", "toml": "toml", "md": "markdown"}


def fenced(text, language="text"):
    """Show untrusted text exactly as it is. Nothing inside can end the block."""
    fence = "`" * max(3, 1 + max(map(len, re.findall("`+", text)), default=0))
    return f"{fence}{language}\n{text.rstrip()}\n{fence}"


def one_line(text):
    return " ".join(str(text).split())


def box_lines(text):
    """A box may have a heading and smaller words under it, each on its own line."""
    if "\n" not in text:                   # models sometimes write the line break as a mark
        text = re.sub(r"\\n|<br\s*/?>", "\n", text)
    return [one_line(line) for line in text.splitlines() if line.strip()]


def arrow_words(arrow):
    return " ".join(box_lines(arrow.label or ""))


def table_rows(text):
    """Rows of a table written with " | " between the cells, or None when it is not a clean table."""
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in text.splitlines() if line.strip()]
    rows = [row for row in rows if not all(re.fullmatch(r":?-{2,}:?", cell) for cell in row)]
    return rows if len(rows) > 1 and len(rows[0]) > 1 and len({len(row) for row in rows}) == 1 else None


def markdown_table(rows, clean=one_line):
    def line(cells):
        return "| " + " | ".join(re.sub(r"(?<!\\)\|", r"\\|", clean(cell)) for cell in cells) + " |"

    return "\n".join([line(rows[0]), "|" + " --- |" * len(rows[0]), *map(line, rows[1:])])


def chart_rows(chart):
    """The values of a chart. Rows that do not fit the columns are left out."""
    return [chart.columns, *(row for row in chart.rows if len(row) == len(chart.columns))]


def usable(diagram):
    """The boxes and arrows that fit together, as ({id: box}, [arrow])."""
    boxes = {box.id: box for box in diagram.boxes if box_lines(box.text)}
    return boxes, [a for a in diagram.arrows if a.start in boxes and a.end in boxes]


def paths(diagram):
    """Every arrow once, joined into the longest readable lines: [[(words on the arrow, box text), ...], ...]."""
    boxes, left = usable(diagram)
    reached = {a.end for a in left if a.end != a.start}
    lines = []
    while left:
        # Begin where nothing points to, otherwise at the first arrow that remains.
        first = next((a for a in left if a.start not in reached), left[0])
        line, here = [("", "\n".join(box_lines(boxes[first.start].text)))], first.start
        while arrow := next((a for a in left if a.start == here), None):
            left.remove(arrow)
            here = arrow.end
            line.append((arrow_words(arrow), "\n".join(box_lines(boxes[here].text))))
        lines.append(line)
    joined = {i for a in usable(diagram)[1] for i in (a.start, a.end)}
    return lines + [[("", "\n".join(box_lines(box.text)))] for i, box in boxes.items() if i not in joined]


def diagram_text(diagram):
    return "\n".join(
        "".join((f" → ({words}) " if words else " → ") * (n > 0) + text.replace("\n", ": ") for n, (words, text) in enumerate(line))
        for line in paths(diagram))


def mermaid(diagram):
    """A Mermaid flowchart. The words come from strangers, so nothing in them can act as Mermaid code."""
    def words(text):
        safe = (re.sub(r"[^\w\s.,:;!?()/+='-]", lambda m: f"#{ord(m[0])};", line) for line in box_lines(text))
        return '"' + "<br/>".join(safe) + '"'

    boxes, arrows = usable(diagram)
    names = {i: f"n{n}" for n, i in enumerate(boxes, 1)}
    groups = {}
    for i, box in boxes.items():
        groups.setdefault(one_line(box.group or ""), []).append(f"{names[i]}[{words(box.text)}]")
    out = ["flowchart " + ("LR" if len(boxes) <= 5 else "TD")]
    for n, (group, lines) in enumerate(groups.items(), 1):
        if group:
            out += [f"    subgraph g{n}[{words(group)}]", *(f"        {line}" for line in lines), "    end"]
        else:
            out += [f"    {line}" for line in lines]
    out += [f"    {names[a.start]} -->" + (f"|{words(arrow_words(a))}|" if arrow_words(a) else "") + f" {names[a.end]}" for a in arrows]
    return "\n".join(out)


def blocks(topic, clean=one_line):
    """Everything that can be copied from one topic, in the order it is shown.

    clean prepares words that are placed in Markdown outside a code block.
    """
    out = []
    for diagram in topic.diagrams:
        boxes, arrows = usable(diagram)
        if len(boxes) > 1:
            names = list(boxes)
            out.append({"kind": "diagram", "label": diagram.label, "paths": paths(diagram),
                        "boxes": [{"text": "\n".join(box_lines(box.text)), "group": one_line(box.group or "")} for box in boxes.values()],
                        "arrows": [{"start": names.index(a.start), "end": names.index(a.end), "label": arrow_words(a)} for a in arrows],
                        "text": diagram_text(diagram),
                        "markdown": fenced(mermaid(diagram), "mermaid")})
    for chart in topic.charts:
        rows = chart_rows(chart)
        if len(rows) > 1 and rows[0]:
            out.append({"kind": "chart", "label": chart.label, "rows": rows, "estimated": chart.estimated,
                        "text": "\n".join(" | ".join(map(one_line, row)) for row in rows), "markdown": markdown_table(rows, clean)})
    for snippet in topic.snippets:
        rows = table_rows(snippet.text) if snippet.kind == "table" else None
        ending = re.search(r"\.(\w+)$", snippet.label.strip())
        language = CODE.get(ending[1].lower(), "text") if ending else "text"
        out.append({"kind": snippet.kind, "label": snippet.label, "rows": rows, "text": snippet.text,
                    "markdown": markdown_table(rows, clean) if rows else fenced(snippet.text, language)})
    return out
