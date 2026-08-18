#!/usr/bin/env python3
"""extract_doc.py — normalize an input document to markdown for auditing.

The compliance-audit skill audits documents supplied as markdown, Excel, or
Word. This script converts any of those into a single normalized markdown file
so the audit step always reads plain markdown:

    .md / .markdown / .txt  -> copied through unchanged
    .html / .htm            -> <title>/meta description + headings, text, tables
    .xlsx / .xls            -> each sheet rendered as a markdown table
    .docx                   -> headings, paragraphs, and tables as markdown

It only extracts text — it makes no compliance judgements (that is Claude's
job). It prints the markdown to stdout and, with --out, also writes it to disk.

Usage:
    python3 extract_doc.py "Input file to check/foo.xlsx" --out compliance-audit/data/foo.md
    python3 extract_doc.py "Input file to check/foo.docx"          # stdout only
"""
import argparse
import sys
from pathlib import Path


def from_markdown(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _md_table(rows: list[list[str]]) -> str:
    """Render a list of row-lists as a GitHub markdown table."""
    rows = [[("" if c is None else str(c)).replace("\n", " ").replace("|", "\\|").strip()
             for c in r] for r in rows]
    rows = [r for r in rows if any(cell for cell in r)]  # drop fully blank rows
    if not rows:
        return "_(empty)_"
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    header = rows[0]
    body = rows[1:] if len(rows) > 1 else []
    out = ["| " + " | ".join(header) + " |",
           "| " + " | ".join(["---"] * width) + " |"]
    for r in body:
        out.append("| " + " | ".join(r) + " |")
    return "\n".join(out)


def from_xlsx(path: Path) -> str:
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True, read_only=True)
    parts = [f"# {path.name}\n"]
    for ws in wb.worksheets:
        parts.append(f"## Sheet: {ws.title}\n")
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        parts.append(_md_table(rows))
        parts.append("")
    return "\n".join(parts)


def from_docx(path: Path) -> str:
    import docx  # python-docx
    from docx.document import Document as _Doc
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = docx.Document(str(path))
    parts = [f"# {path.name}\n"]

    def emit_paragraph(p: Paragraph):
        text = p.text.strip()
        if not text:
            return
        style = (p.style.name or "").lower() if p.style else ""
        if "heading 1" in style:
            parts.append(f"# {text}")
        elif "heading 2" in style:
            parts.append(f"## {text}")
        elif "heading" in style or "title" in style:
            parts.append(f"### {text}")
        else:
            parts.append(text)

    def emit_table(tbl: Table):
        rows = [[cell.text for cell in row.cells] for row in tbl.rows]
        parts.append(_md_table(rows))
        parts.append("")

    # Walk body in document order so tables land where they belong.
    body = doc.element.body
    for child in body.iterchildren():
        if isinstance(child, CT_P):
            emit_paragraph(Paragraph(child, doc))
        elif isinstance(child, CT_Tbl):
            emit_table(Table(child, doc))
    return "\n".join(parts)


def from_html(path: Path) -> str:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(path.read_text(encoding="utf-8", errors="replace"), "html.parser")
    for junk in soup(["script", "style", "noscript", "template"]):
        junk.decompose()

    parts = [f"# {path.name}\n"]

    # SEO/meta fields matter for compliance (title & meta description are often
    # where a banned direct product mention or claim lives), so surface them up top.
    if soup.title and soup.title.get_text(strip=True):
        parts.append(f"**Title:** {soup.title.get_text(strip=True)}")
    meta = soup.find("meta", attrs={"name": "description"}) or \
        soup.find("meta", attrs={"property": "og:description"})
    if meta and meta.get("content", "").strip():
        parts.append(f"**Meta description:** {meta['content'].strip()}")
    if len(parts) > 1:
        parts.append("")

    root = soup.find("article") or soup.find("main") or soup.body or soup

    def emit(el):
        name = getattr(el, "name", None)
        if name in ("h1", "h2", "h3", "h4", "h5", "h6"):
            text = el.get_text(" ", strip=True)
            if text:
                parts.append("#" * int(name[1]) + f" {text}")
        elif name == "table":
            rows = [[c.get_text(" ", strip=True) for c in r.find_all(["th", "td"])]
                    for r in el.find_all("tr")]
            parts.append(_md_table(rows))
            parts.append("")
        elif name in ("ul", "ol"):
            for li in el.find_all("li", recursive=False):
                text = li.get_text(" ", strip=True)
                if text:
                    parts.append(f"- {text}")
            parts.append("")
        elif name in ("p", "blockquote", "li"):
            text = el.get_text(" ", strip=True)
            if text:
                parts.append(text)
        else:
            for child in getattr(el, "children", []):
                if getattr(child, "name", None):
                    emit(child)

    for child in getattr(root, "children", []):
        if getattr(child, "name", None):
            emit(child)
    return "\n".join(parts)


EXTRACTORS = {
    ".md": from_markdown, ".markdown": from_markdown, ".txt": from_markdown,
    ".html": from_html, ".htm": from_html,
    ".xlsx": from_xlsx, ".xls": from_xlsx,
    ".docx": from_docx,
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", help="Path to the document to normalize")
    ap.add_argument("--out", help="Write the markdown to this path as well as stdout")
    args = ap.parse_args()

    src = Path(args.input)
    if not src.is_file():
        print(f"error: not a file: {src}", file=sys.stderr)
        return 1

    ext = src.suffix.lower()
    extractor = EXTRACTORS.get(ext)
    if extractor is None:
        print(f"error: unsupported extension {ext!r} "
              f"(supported: {', '.join(sorted(EXTRACTORS))})", file=sys.stderr)
        return 2

    try:
        markdown = extractor(src)
    except ImportError as e:
        print(f"error: missing library for {ext}: {e}. "
              f"Install with: pip3 install openpyxl python-docx beautifulsoup4", file=sys.stderr)
        return 3

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(markdown, encoding="utf-8")
        print(f"[wrote {out}]", file=sys.stderr)

    print(markdown)
    return 0


if __name__ == "__main__":
    sys.exit(main())
