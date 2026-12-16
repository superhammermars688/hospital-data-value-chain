"""Method documents for the website: title, summary, section headings and references.

The website shows a short overview of each layer and links to the full document; the
text is taken from the documents themselves, so there is one source.
"""

from __future__ import annotations

import re
from pathlib import Path

LAYER_DOCS = [
    ("L1", "docs/methods/L1_simulation.md"),
    ("L2", "docs/methods/L2_source_systems.md"),
    ("L3", "docs/methods/L3_integration.md"),
    ("L4", "docs/methods/L4_data_platform.md"),
    ("L5", "docs/methods/L5_costing.md"),
    ("L6", "docs/methods/L6_decisions.md"),
    ("L7", "docs/methods/L7_website.md"),
]


def _section(lines: list[str], heading: str) -> list[str]:
    """Lines under a level-2 heading, up to the next one."""
    out, inside = [], False
    for line in lines:
        if line.startswith("## "):
            if inside:
                break
            inside = line[3:].strip().lower() == heading.lower()
            continue
        if inside:
            out.append(line)
    return out


def _bullets(lines: list[str]) -> list[str]:
    """Bulleted items, continuation lines joined."""
    items: list[str] = []
    for line in lines:
        if line.startswith("- "):
            items.append(line[2:].strip())
        elif line.startswith("  ") and items and line.strip():
            items[-1] += " " + line.strip()
    return items


def method_doc(root: Path, layer: str, rel: str) -> dict:
    lines = (root / rel).read_text(encoding="utf-8").splitlines()
    title = next(x[2:].strip() for x in lines if x.startswith("# "))
    summary = next((x for x in lines if x.startswith("**In one paragraph.**")), "")
    summary = summary.removeprefix("**In one paragraph.**").strip()
    sections = [re.sub(r"^\d+(\.\d+)*\.?\s+", "", x[3:].strip()) for x in lines if x.startswith("## ")]
    sections = [s for s in sections if s.lower() != "references"]
    return {"layer": layer, "title": title, "file": rel, "summary": summary, "sections": sections,
            "references": _bullets(_section(lines, "References"))}


def privacy_doc(root: Path) -> dict:
    text = (root / "docs/privacy.md").read_text(encoding="utf-8")
    body = text.split("\n", 1)[1].lstrip("\n")  # without the level-1 title
    return {"file": "docs/privacy.md", "markdown": body}


def decision_log(root: Path) -> dict:
    """Number and range of the logged decisions (docs/decisions.md)."""
    ids = re.findall(r"^#+\s*(D-\d{3})", (root / "docs/decisions.md").read_text(encoding="utf-8"), flags=re.M)
    return {"file": "docs/decisions.md", "count": len(set(ids)), "first": min(ids), "last": max(ids)}


def _table(lines: list[str]) -> list[list[str]]:
    """Rows of the first Markdown table in the lines, header row included, separator left out."""
    rows = [x.strip() for x in lines if x.strip().startswith("|")]
    rows = [r for r in rows if not re.fullmatch(r"\|[\s:|-]+\|", r)]
    return [[c.strip() for c in r.strip("|").split("|")] for r in rows]


PROJECT = "docs/project.md"


def _project_table(root: Path, heading: str, width: int) -> list[list[str]]:
    """Rows, without the header, of the table under a heading of docs/project.md."""
    rows = _table(_section((root / PROJECT).read_text(encoding="utf-8").splitlines(), heading))
    if len(rows) < 2 or any(len(r) != width for r in rows):
        raise ValueError(f"{PROJECT}: table under '{heading}' not found")
    return rows[1:]


def courses(root: Path) -> list[dict]:
    """Leiden courses whose methods the model uses."""
    return [{"course": c, "used_in": u} for c, u in _project_table(root, "Methods from the Leiden courses", 2)]


def practice(root: Path) -> list[dict]:
    """What European hospitals use per layer, and the stand-in here."""
    rows = _project_table(root, "Practice in European hospitals, and what stands in for it here", 3)
    return [{"layer": a, "practice": b, "here": c} for a, b, c in rows]


def export_docs(root: Path) -> dict:
    return {"layers": [method_doc(root, layer, rel) for layer, rel in LAYER_DOCS if (root / rel).exists()],
            "privacy": privacy_doc(root), "decisions": decision_log(root),
            "courses": courses(root), "practice": practice(root)}
