"""Reference export (BibTeX / RIS) and import (.bib / .ris — e.g. from Zotero)."""

import re
import os


# ── helpers ───────────────────────────────────────────────────────────────────

def _authors_list(a):
    if isinstance(a, list):
        return [str(x).strip() for x in a if str(x).strip()]
    if not a:
        return []
    return [p.strip() for p in re.split(r";|,| and ", str(a)) if p.strip()]


def _cite_key(entry, i):
    first = _authors_list(entry.get("authors"))
    last = (first[0].split()[-1] if first else "ref").lower()
    last = re.sub(r"[^a-z]", "", last) or "ref"
    return f"{last}{entry.get('year', '')}{i}"


# ── EXPORT ────────────────────────────────────────────────────────────────────

def to_bibtex(entries) -> str:
    out = []
    for i, e in enumerate(entries, 1):
        authors = " and ".join(_authors_list(e.get("authors"))) or "Unknown"
        fields = {
            "title": e.get("title", ""),
            "author": authors,
            "year": e.get("year", ""),
            "journal": e.get("journal", e.get("source", "")),
            "doi": e.get("doi", ""),
            "url": e.get("url", e.get("pdf_url", "")),
        }
        body = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields.items() if v)
        out.append(f"@article{{{_cite_key(e, i)},\n{body}\n}}")
    return "\n\n".join(out) + "\n"


def to_ris(entries) -> str:
    out = []
    for e in entries:
        lines = ["TY  - JOUR"]
        for au in _authors_list(e.get("authors")):
            lines.append(f"AU  - {au}")
        if e.get("title"):
            lines.append(f"TI  - {e['title']}")
        if e.get("year"):
            lines.append(f"PY  - {e['year']}")
        jrnl = e.get("journal", e.get("source", ""))
        if jrnl:
            lines.append(f"JO  - {jrnl}")
        if e.get("doi"):
            lines.append(f"DO  - {e['doi']}")
        if e.get("url") or e.get("pdf_url"):
            lines.append(f"UR  - {e.get('url', e.get('pdf_url'))}")
        if e.get("abstract"):
            lines.append(f"AB  - {e['abstract']}")
        lines.append("ER  - ")
        out.append("\n".join(lines))
    return "\n\n".join(out) + "\n"


def save_references(entries, out_path: str, fmt: str) -> str:
    text = to_ris(entries) if fmt.lower().startswith("ris") or out_path.endswith(".ris") else to_bibtex(entries)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text)
    return out_path


# ── IMPORT (Zotero / other managers) ──────────────────────────────────────────

def parse_bib(path: str):
    """Parse a .bib file into entries with optional local file paths."""
    with open(path, encoding="utf-8", errors="ignore") as f:
        text = f.read()
    entries = []
    for block in re.split(r"@\w+\s*\{", text)[1:]:
        entry = {}
        for m in re.finditer(r"(\w+)\s*=\s*[{\"](.+?)[}\"]\s*,?", block, re.DOTALL):
            entry[m.group(1).lower()] = " ".join(m.group(2).split())
        if entry:
            entry["authors"] = entry.get("author", "")
            entry["file"] = _extract_file_path(entry.get("file", ""))
            entries.append(entry)
    return entries


def parse_ris(path: str):
    with open(path, encoding="utf-8", errors="ignore") as f:
        text = f.read()
    entries, cur, authors = [], {}, []
    for line in text.splitlines():
        m = re.match(r"^([A-Z][A-Z0-9])\s+-\s*(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            cur, authors = {}, []
        elif tag == "AU":
            authors.append(val)
        elif tag == "TI" or tag == "T1":
            cur["title"] = val
        elif tag == "PY" or tag == "Y1":
            cur["year"] = val[:4]
        elif tag == "JO" or tag == "JF" or tag == "T2":
            cur["journal"] = val
        elif tag == "DO":
            cur["doi"] = val
        elif tag == "UR":
            cur["url"] = val
        elif tag == "L1" or tag == "file":
            cur["file"] = _extract_file_path(val)
        elif tag == "ER":
            cur["authors"] = "; ".join(authors)
            entries.append(cur)
    return entries


def _extract_file_path(raw: str) -> str:
    """Zotero stores file fields like 'Title:/path/to.pdf:application/pdf'."""
    if not raw:
        return ""
    for part in raw.split(":"):
        if part.lower().strip().endswith(".pdf"):
            p = part.strip()
            # Zotero may escape backslashes / use forward slashes
            if os.path.exists(p):
                return p
    if raw.lower().strip().endswith(".pdf") and os.path.exists(raw.strip()):
        return raw.strip()
    return ""


def import_file(path: str):
    """Detect format and return entries."""
    if path.lower().endswith(".ris"):
        return parse_ris(path)
    return parse_bib(path)
