#!/usr/bin/env python3
"""render_report.py — render a compliance-audit findings JSON as a color-coded HTML report.

This is the *mechanical* rendering step. Claude does the judgement and writes a
findings JSON (schema below); this script turns it into a single self-contained
HTML file (inline CSS, no external assets) where every Warning/Fail is highlighted
by risk level so a reviewer can open it in a browser and spot the issues fast:

    🔴 High   -> red
    🟠 Medium -> orange
    🟡 Low    -> amber
    (Pass / N/A -> muted grey, no highlight)

It also auto-builds the "Risk triage" table (all Warning/Fail items, most
dangerous first) and the summary counts from the findings — Claude does not
hand-maintain those.

Findings JSON schema:
{
  "title": "Compliance Audit — <input name>",
  "client": "Aptamil", "product": "PHP (親熠)",
  "input": "<original path>", "normalized": "compliance-audit/data/<slug>.md",
  "docs_applied": ["Aptamil - General Notes.md (General)", "..."],
  "date": "2026-07-24",
  "overall": "NEEDS REVIEW",            # optional; PASS / NEEDS REVIEW / FAIL
  "sections": [
    {
      "doc": "Aptamil - General Notes.md (General)",
      "findings": [
        {
          "n": 2,
          "rule": "No direct product mention (HK gov reg)",
          "verdict": "Fail",             # Pass | Warning | Fail | N/A
          "risk": "High",                # High | Medium | Low | None  (Pass/N/A -> None)
          "evidence": "\"Aptamil PHP 親熠…\"",
          "location": "Title (IV)",
          "basis": "Not allowed to mention product directly due to gov regulation, only mention the engine.",
          "basis_ref": "General Notes, clause 2",
          "recommendation": "Lead with the technology, not the product name."
        }
      ]
    }
  ]
}

Every finding MUST cite the compliance clause it is based on: "basis" is a verbatim quote of the
conflicting rule from the compliance doc, "basis_ref" is which doc + clause. If a concern cannot be
tied to a quoted clause, it is out of scope — do not flag it.

Usage:
    python3 render_report.py findings.json --out compliance-audit/results/<slug>_<date>_compliance.html
"""
import argparse
import html
import json
import re
import sys
from pathlib import Path

RISK_ORDER = {"high": 0, "medium": 1, "low": 2, "none": 3, "": 3}
RISK_STYLE = {  # bg, border, label
    "high": ("#fdecec", "#e5484d", "🔴 High"),
    "medium": ("#fff4e5", "#f76b15", "🟠 Medium"),
    "low": ("#fff9e6", "#e8b400", "🟡 Low"),
    "none": ("transparent", "#d0d0d0", "—"),
}
VERDICT_STYLE = {  # bg, fg
    "fail": ("#e5484d", "#ffffff"),
    "warning": ("#f5a623", "#3a2a00"),
    "pass": ("#2f9e44", "#ffffff"),
    "n/a": ("#e0e0e0", "#555555"),
}


def _fmt(text: str) -> str:
    """Escape HTML, then honour **bold** and newlines from the source text."""
    esc = html.escape(str(text or ""))
    esc = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc)
    return esc.replace("\n", "<br>")


def _risk_key(f) -> str:
    return str(f.get("risk", "") or "").strip().lower()


def _verdict_key(f) -> str:
    return str(f.get("verdict", "") or "").strip().lower()


def _badge_risk(f) -> str:
    _, border, label = RISK_STYLE.get(_risk_key(f), RISK_STYLE["none"])
    if _risk_key(f) in ("", "none"):
        return '<span class="muted">—</span>'
    return f'<span class="badge" style="border:1px solid {border};color:{border}">{label}</span>'


def _badge_verdict(f) -> str:
    v = _verdict_key(f)
    bg, fg = VERDICT_STYLE.get(v, VERDICT_STYLE["n/a"])
    label = html.escape(str(f.get("verdict", "") or "—"))
    return f'<span class="badge" style="background:{bg};color:{fg}">{label}</span>'


def render(data: dict) -> str:
    sections = data.get("sections", [])
    all_findings = []
    for sec in sections:
        for f in sec.get("findings", []):
            all_findings.append((sec.get("doc", ""), f))

    counts = {"pass": 0, "warning": 0, "fail": 0, "n/a": 0}
    risk_counts = {"high": 0, "medium": 0, "low": 0}
    for _, f in all_findings:
        counts[_verdict_key(f)] = counts.get(_verdict_key(f), 0) + 1
        if _risk_key(f) in risk_counts:
            risk_counts[_risk_key(f)] += 1

    overall = data.get("overall") or (
        "FAIL" if counts["fail"] else "NEEDS REVIEW" if counts["warning"] else "PASS")

    # Triage = every Warning/Fail, most dangerous first (then by verdict, then doc order).
    triage = [(doc, f) for (doc, f) in all_findings if _verdict_key(f) in ("warning", "fail")]
    triage.sort(key=lambda df: (RISK_ORDER.get(_risk_key(df[1]), 3),
                                0 if _verdict_key(df[1]) == "fail" else 1))

    def short_doc(doc: str) -> str:
        # "Aptamil - General Notes.md (General)" -> "General Notes"
        base = doc.split("(")[0].strip()
        base = re.sub(r"\.md$", "", base)
        base = re.sub(r"^.*?-\s*", "", base) if " - " in base else base
        return base or doc

    meta_rows = []
    for label, key in [("Client / Product", None), ("Input", "input"),
                       ("Normalized", "normalized"), ("Date", "date")]:
        if key is None:
            val = " / ".join(x for x in [data.get("client"), data.get("product")] if x)
        else:
            val = data.get(key, "")
        if val:
            meta_rows.append(f"<tr><th>{html.escape(label)}</th><td>{_fmt(val)}</td></tr>")
    docs = data.get("docs_applied", [])
    if docs:
        meta_rows.append("<tr><th>Compliance docs applied</th><td>"
                         + "<br>".join(_fmt(d) for d in docs) + "</td></tr>")

    # Triage table rows.
    triage_rows = []
    for i, (doc, f) in enumerate(triage, 1):
        _, border, _ = RISK_STYLE.get(_risk_key(f), RISK_STYLE["none"])
        triage_rows.append(
            f'<tr style="border-left:6px solid {border}">'
            f"<td>{i}</td><td>{_badge_risk(f)}</td>"
            f"<td>{_fmt(f.get('rule',''))}</td>"
            f"<td>{html.escape(short_doc(doc))}</td>"
            f"<td>{_badge_verdict(f)}</td>"
            f"<td>{_fmt(f.get('issue') or f.get('recommendation',''))}</td></tr>")
    triage_html = (
        '<h2>Risk triage <span class="muted">(most dangerous first)</span></h2>'
        '<table class="triage"><thead><tr>'
        "<th>#</th><th>Risk</th><th>Compliance rule</th><th>From which doc</th>"
        "<th>Verdict</th><th>One-line issue</th></tr></thead><tbody>"
        + "".join(triage_rows) + "</tbody></table>"
        if triage_rows else
        '<h2>Risk triage</h2><p class="ok">✅ No Warnings or Fails — nothing to triage.</p>')

    # Per-doc detail tables.
    section_html = []
    for sec in sections:
        rows = []
        for f in sec.get("findings", []):
            bg, border, _ = RISK_STYLE.get(_risk_key(f), RISK_STYLE["none"])
            ev = _fmt(f.get("evidence", ""))
            loc = f.get("location", "")
            if loc:
                ev += f'<div class="loc">— {html.escape(str(loc))}</div>'
            basis = f'<span class="quote">{_fmt(f.get("basis", ""))}</span>'
            basis_ref = f.get("basis_ref", "")
            if basis_ref:
                basis += f'<div class="loc">— {html.escape(str(basis_ref))}</div>'
            rows.append(
                f'<tr style="background:{bg};border-left:6px solid {border}">'
                f'<td class="num">{html.escape(str(f.get("n","")))}</td>'
                f"<td>{_fmt(f.get('rule',''))}</td>"
                f"<td>{_badge_verdict(f)}</td>"
                f"<td>{_badge_risk(f)}</td>"
                f"<td>{ev}</td>"
                f'<td class="basis">{basis}</td>'
                f"<td>{_fmt(f.get('recommendation',''))}</td></tr>")
        section_html.append(
            f"<h2>{_fmt(sec.get('doc',''))}</h2>"
            '<table class="detail"><thead><tr>'
            "<th>#</th><th>Rule checked</th><th>Verdict</th><th>Risk</th>"
            "<th>Content flagged (quote + location)</th>"
            "<th>Conflicts with — compliance basis</th><th>Recommendation</th>"
            "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>")

    notes = data.get("notes", "")
    notes_html = f"<h2>Notes for the writer</h2><p>{_fmt(notes)}</p>" if notes else ""

    title = html.escape(data.get("title", "Compliance Audit"))
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  :root {{ font-family: -apple-system, "Segoe UI", Roboto, "Helvetica Neue", "PingFang HK", "Microsoft JhengHei", sans-serif; }}
  body {{ margin: 0; padding: 2rem; color: #1a1a1a; background: #f7f7f8; line-height: 1.5; }}
  .wrap {{ max-width: 1100px; margin: 0 auto; background: #fff; padding: 2rem 2.25rem 3rem;
           border-radius: 10px; box-shadow: 0 1px 4px rgba(0,0,0,.08); }}
  h1 {{ font-size: 1.5rem; margin: 0 0 1rem; }}
  h2 {{ font-size: 1.15rem; margin: 2rem 0 .6rem; border-bottom: 2px solid #eee; padding-bottom: .3rem; }}
  table {{ border-collapse: collapse; width: 100%; font-size: .9rem; margin-bottom: .5rem; }}
  th, td {{ text-align: left; padding: .55rem .7rem; vertical-align: top; border-bottom: 1px solid #eee; }}
  thead th {{ background: #f0f0f2; border-bottom: 2px solid #ddd; position: sticky; top: 0; }}
  table.meta th {{ width: 190px; color: #555; font-weight: 600; background: transparent; }}
  table.meta td, table.meta th {{ border: none; padding: .2rem .5rem; }}
  .num {{ color: #888; font-variant-numeric: tabular-nums; }}
  .loc {{ color: #777; font-size: .82rem; margin-top: .25rem; }}
  td.basis {{ background: rgba(0,0,0,.03); }}
  td.basis .quote {{ font-style: italic; color: #333; }}
  td.basis {{ border-left: 3px solid #cbd3e0; }}
  .badge {{ display: inline-block; padding: .12rem .5rem; border-radius: 999px; font-size: .8rem;
            font-weight: 600; white-space: nowrap; }}
  .muted {{ color: #999; font-weight: 400; }}
  .chips {{ display: flex; flex-wrap: wrap; gap: .5rem; margin: .75rem 0 1rem; }}
  .chip {{ padding: .3rem .7rem; border-radius: 8px; font-weight: 600; font-size: .85rem; border: 1px solid; }}
  .chip.high {{ background:#fdecec; border-color:#e5484d; color:#b3262a; }}
  .chip.medium {{ background:#fff4e5; border-color:#f76b15; color:#b34a00; }}
  .chip.low {{ background:#fff9e6; border-color:#e8b400; color:#8a6d00; }}
  .chip.overall {{ background:#eef; border-color:#88a; color:#334; }}
  .legend {{ font-size: .82rem; color: #666; margin: .25rem 0 1.25rem; }}
  .advisory {{ font-size: .82rem; color: #777; font-style: italic; margin-top: .5rem; }}
  .ok {{ color: #2f9e44; font-weight: 600; }}
  tr:hover td {{ background: rgba(0,0,0,.02); }}
</style></head>
<body><div class="wrap">
<h1>{title}</h1>
<div class="chips">
  <span class="chip overall">Overall: {html.escape(overall)}</span>
  <span class="chip high">🔴 {risk_counts['high']} High</span>
  <span class="chip medium">🟠 {risk_counts['medium']} Medium</span>
  <span class="chip low">🟡 {risk_counts['low']} Low</span>
</div>
<div class="legend">Verdicts: {counts['pass']} Pass · {counts['warning']} Warning · {counts['fail']} Fail
  &nbsp;|&nbsp; rows are highlighted by risk — 🔴 red = high, 🟠 orange = medium, 🟡 amber = low.</div>
<table class="meta"><tbody>{''.join(meta_rows)}</tbody></table>
<p class="advisory">Advisory only — flags for human/regulatory review, not a legal determination.</p>
{triage_html}
{''.join(section_html)}
{notes_html}
</div></body></html>"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("findings", help="Path to the findings JSON")
    ap.add_argument("--out", help="Write the HTML to this path (else stdout)")
    args = ap.parse_args()

    src = Path(args.findings)
    if not src.is_file():
        print(f"error: not a file: {src}", file=sys.stderr)
        return 1
    try:
        data = json.loads(src.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"error: invalid JSON in {src}: {e}", file=sys.stderr)
        return 2

    out_html = render(data)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(out_html, encoding="utf-8")
        print(f"[wrote {out}]", file=sys.stderr)
    else:
        print(out_html)
    return 0


if __name__ == "__main__":
    sys.exit(main())
