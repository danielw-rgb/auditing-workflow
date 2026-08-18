#!/usr/bin/env python3
"""annotate_brief.py — highlight compliance issues on a copy of the ORIGINAL brief.

Companion to render_report.py. render_report makes the standalone audit report;
this makes an *annotated brief*: it reproduces the original content brief, removes
the brief's own (pre-existing) highlighting, then marks each conflicting passage in
place — colored by risk — with the issue + recommendation pinned in the right margin
beside it, so a writer sees exactly where each problem is on the real content.

Inputs:
  - the ORIGINAL brief (.html/.htm preferred; .md/.txt wrapped as <pre>)
  - the findings JSON (same file render_report.py consumes)

Only Warning/Fail findings are annotated (Pass/N/A are not "issues"). Each such
finding lists the exact substrings to highlight in a `highlights` array; a finding
with no highlights (e.g. an omission like a missing disclaimer) is surfaced in a
banner at the top instead. Any highlight string that cannot be found in the brief is
reported (stderr + banner) — never silently dropped.

Matching is literal and works across the brief's inline <span> splits (Google-Docs
exports break runs mid-sentence): the visible text is concatenated, matched, then the
covered characters are wrapped with <mark> in place, splitting spans as needed.

Usage:
    python3 annotate_brief.py "<original brief>" findings.json \
        --out "compliance-audit/results/<slug>_<date>_annotated.html"
"""
import argparse
import bisect
import html
import json
import re
import sys
from pathlib import Path

RISK = {  # key -> (label, mark bg, underline/border)
    "high": ("🔴 High", "#ffd4d4", "#e5484d"),
    "medium": ("🟠 Medium", "#ffe0c2", "#f76b15"),
    "low": ("🟡 Low", "#fff3b0", "#e8b400"),
    "none": ("—", "#eeeeee", "#cccccc"),
}


def _fmt(text: str) -> str:
    esc = html.escape(str(text or ""))
    esc = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc)
    return esc


def _strip_bg(css: str) -> str:
    """Remove background fills (the brief's own highlighting) from CSS text.

    Also drops any ruleset left empty by the removal, so we don't emit `.c15 { }`
    (which trips the "Do not use empty rulesets" CSS lint)."""
    css = re.sub(r"background-color\s*:[^;{}]*;?", "", css, flags=re.I)
    css = re.sub(r"background\s*:[^;{}]*;?", "", css, flags=re.I)
    # remove selectors whose body is now empty/whitespace-only
    css = re.sub(r"[^{}]+\{\s*\}", "", css)
    return css


def _issues(data: dict) -> list:
    out = []
    for sec in data.get("sections", []):
        doc = sec.get("doc", "")
        short = re.sub(r"\.md.*$", "", doc.split("(")[0]).strip()
        short = re.sub(r"^.*?-\s*", "", short) if " - " in short else short
        for f in sec.get("findings", []):
            if str(f.get("verdict", "")).strip().lower() not in ("warning", "fail"):
                continue
            rk = str(f.get("risk", "none")).strip().lower()
            if rk not in RISK:
                rk = "none"
            out.append({
                "doc": short or doc, "rule": f.get("rule", ""), "risk": rk,
                "basis_ref": f.get("basis_ref", ""),
                "recommendation": f.get("recommendation", ""),
                "highlights": [h for h in f.get("highlights", []) if h],
            })
    # keep risk order for the top banner's grouping; inline comments get numbered
    # separately (top-to-bottom by where they land in the brief) inside annotate().
    order = {"high": 0, "medium": 1, "low": 2, "none": 3}
    out.sort(key=lambda i: order[i["risk"]])
    return out


def _comment_html(issue: dict) -> str:
    label, _, border = RISK[issue["risk"]]
    ref = f'<div class="cmt-ref">Conflicts with: {html.escape(issue["basis_ref"])}</div>' \
        if issue["basis_ref"] else ""
    return (
        f'<aside class="cmt" id="note-{issue["n"]}" data-for="anchor-{issue["n"]}" '
        f'style="border-left:5px solid {border}">'
        f'<div class="cmt-head"><span class="cmt-num">{issue["n"]}</span> '
        f'<span class="cmt-badge" style="color:{border}">{label}</span> '
        f'<b>{_fmt(issue["doc"])}</b></div>'
        f'<div class="cmt-rule">{_fmt(issue["rule"])}</div>'
        f"{ref}"
        f'<div class="cmt-fix"><b>Fix:</b> {_fmt(issue["recommendation"])}</div>'
        "</aside>")


def annotate(brief_path: Path, data: dict) -> str:
    from bs4 import BeautifulSoup, NavigableString

    raw = brief_path.read_text(encoding="utf-8", errors="replace")
    if brief_path.suffix.lower() in (".html", ".htm"):
        soup = BeautifulSoup(raw, "html.parser")
    else:
        soup = BeautifulSoup(f"<html><body><pre></pre></body></html>", "html.parser")
        soup.pre.string = raw
    if soup.body is None:
        soup.html.append(soup.new_tag("body"))

    # Remove the brief's OWN highlighting at the source (its <style> rules, inline
    # style="" backgrounds, and bgcolor attrs) so only our compliance marks show —
    # and so we don't need a global !important reset that would also wipe the colors
    # off our own annotation badges/marks.
    for st in soup.find_all("style"):
        if st.string:
            st.string = _strip_bg(st.string)
    for el in soup.find_all(style=True):
        cleaned = _strip_bg(el["style"]).strip().strip(";").strip()
        if cleaned:
            el["style"] = cleaned
        else:
            del el["style"]
    for el in soup.find_all(attrs={"bgcolor": True}):
        del el["bgcolor"]

    issues = _issues(data)

    # Collect visible text nodes in order (skip script/style, and any pre-existing marks).
    nodes = [t for t in soup.find_all(string=True)
             if t.parent.name not in ("style", "script", "mark", "aside")]
    texts = [str(t) for t in nodes]
    glob = "".join(texts)
    starts, acc = [], 0
    for tx in texts:
        starts.append(acc)
        acc += len(tx)

    # Find every occurrence of every highlight string; greedily keep non-overlapping.
    raw_matches = []
    for issue in issues:
        for hs in issue["highlights"]:
            idx = glob.find(hs)
            while idx != -1:
                raw_matches.append((idx, idx + len(hs), issue))
                idx = glob.find(hs, idx + len(hs))
    raw_matches.sort(key=lambda m: (m[0], -(m[1] - m[0])))
    matches, taken_to = [], -1
    for a, b, issue in raw_matches:
        if a < taken_to:
            continue
        matches.append((a, b, issue))
        taken_to = b

    matched_ids = {id(i) for _, _, i in matches}

    # Number the inline issues 1..N by first appearance in the brief, so the margin
    # comments read top-to-bottom with no gaps and each superscript in the content
    # points to the comment card with the same number.
    first_pos = {}
    for a, _b, issue in matches:
        if id(issue) not in first_pos or a < first_pos[id(issue)]:
            first_pos[id(issue)] = a
    for k, i in enumerate(sorted((i for i in issues if id(i) in matched_ids),
                                 key=lambda i: first_pos[id(i)]), 1):
        i["n"] = k

    anchored = set()

    # Map each accepted match to per-node character segments.
    seg_by_node = {}  # node_index -> list[(local_start, local_end, issue, is_anchor)]
    for a, b, issue in matches:
        ni = bisect.bisect_right(starts, a) - 1
        first = True
        while ni < len(nodes) and starts[ni] < b:
            ns = starts[ni]
            ls = max(0, a - ns)
            le = min(len(texts[ni]), b - ns)
            if le > ls:
                is_anchor = first and (id(issue) not in anchored)
                if is_anchor:
                    anchored.add(id(issue))
                seg_by_node.setdefault(ni, []).append((ls, le, issue, is_anchor))
                first = False
            ni += 1

    def mark_for(content, issue, is_anchor):
        _, bg, border = RISK[issue["risk"]]
        m = soup.new_tag("mark")
        m["class"] = "cann"
        m["style"] = f"background:{bg};box-shadow:inset 0 -0.18em 0 {border}55;"
        if is_anchor:
            m["id"] = f"anchor-{issue['n']}"
        sup = soup.new_tag("sup")
        sup["class"] = "cann-n"
        sup.string = str(issue["n"])
        m.string = content
        m.append(sup)
        return m

    # Rewrite affected text nodes, splitting around each highlighted segment.
    for ni, segs in seg_by_node.items():
        text = texts[ni]
        segs.sort()
        pieces, cursor = [], 0
        for ls, le, issue, is_anchor in segs:
            if ls < cursor:
                continue
            if ls > cursor:
                pieces.append(NavigableString(text[cursor:ls]))
            pieces.append(mark_for(text[ls:le], issue, is_anchor))
            cursor = le
        if cursor < len(text):
            pieces.append(NavigableString(text[cursor:]))
        nodes[ni].replace_with(*pieces)

    unmatched = [i for i in issues if i["highlights"] and id(i) not in matched_ids]
    omissions = [i for i in issues if not i["highlights"]]

    # ---- inject styling, banner, comment layer, positioning script ----
    head = soup.head or soup.new_tag("head")
    if soup.head is None:
        soup.html.insert(0, head)
    style = soup.new_tag("style")
    style.string = """
    body { position: relative; padding: 24px 380px 60px 24px !important;
           box-sizing: border-box; max-width: none !important; }
    mark.cann { border-radius: 2px; padding: 0 1px; -webkit-print-color-adjust: exact;
                print-color-adjust: exact; }
    mark.cann .cann-n { font-size: .62em; font-weight: 700; color: #fff; background: #222;
                        vertical-align: super; display: inline-block; min-width: 1.15em;
                        height: 1.15em; line-height: 1.15em; text-align: center; border-radius: 999px;
                        padding: 0 3px; margin-left: 2px; }
    #cann-layer { position: absolute; top: 0; right: 0; width: 350px; }
    .cmt { position: absolute; right: 14px; width: 322px; background: #fff;
           border: 1px solid #e2e2e2; border-radius: 8px; padding: 10px 12px;
           box-shadow: 0 1px 4px rgba(0,0,0,.1); font-size: 12.5px; line-height: 1.45;
           font-family: -apple-system, "Segoe UI", "PingFang HK", "Microsoft JhengHei", sans-serif;
           color: #1a1a1a; }
    .cmt-head { display: flex; align-items: center; gap: 6px; margin-bottom: 4px; }
    .cmt-num { background: #333; color: #fff; border-radius: 999px; width: 22px; height: 22px;
               display: inline-flex; align-items: center; justify-content: center; font-size: 13px;
               font-weight: 800; flex: 0 0 auto; }
    .cmt-badge { font-weight: 700; font-size: 11.5px; }
    .cmt-rule { font-weight: 600; margin-bottom: 3px; }
    .cmt-ref { color: #666; font-style: italic; margin-bottom: 4px; }
    .cmt-fix { color: #222; }
    .cann-banner { position: relative; font-family: -apple-system, "Segoe UI", sans-serif;
        background: #fffbe6; border: 1px solid #f0d98c; border-radius: 8px;
        padding: 12px 16px; margin: 0 0 20px; font-size: 13px; color: #4a3f00; }
    .cann-banner h3 { margin: 0 0 6px; font-size: 14px; }
    .cann-banner li { margin: 3px 0; }
    """
    head.append(style)

    # top banner: legend + omissions + unmatched
    banner = soup.new_tag("div")
    banner["class"] = "cann-banner"
    bits = ["<h3>Compliance annotations</h3>",
            "<div>The brief's original highlighting was removed. Compliance issues are "
            "highlighted below — 🔴 red = High, 🟠 orange = Medium, 🟡 amber = Low — with the "
            "issue &amp; fix pinned in the right margin. Advisory only, not a legal determination.</div>"]
    if omissions:
        bits.append("<h3 style='margin-top:10px'>Missing content (nothing to highlight inline)</h3><ul>")
        for i in omissions:
            label, _, _ = RISK[i["risk"]]
            bits.append(f"<li><b>{label} · {_fmt(i['doc'])} — {_fmt(i['rule'])}:</b> "
                        f"{_fmt(i['recommendation'])}</li>")
        bits.append("</ul>")
    if unmatched:
        bits.append("<h3 style='margin-top:10px'>Could not locate in brief (please check manually)</h3><ul>")
        for i in unmatched:
            bits.append(f"<li>{_fmt(i['doc'])} — {_fmt(i['rule'])}</li>")
        bits.append("</ul>")
    banner.append(BeautifulSoup("".join(bits), "html.parser"))
    soup.body.insert(0, banner)

    # comment layer (positioned by script on load)
    layer = soup.new_tag("div")
    layer["id"] = "cann-layer"
    inline = sorted((i for i in issues if id(i) in matched_ids), key=lambda i: i["n"])
    layer.append(BeautifulSoup("".join(_comment_html(i) for i in inline), "html.parser"))
    soup.body.append(layer)

    script = soup.new_tag("script")
    script.string = """
    window.addEventListener('load', function () {
      var notes = Array.prototype.slice.call(document.querySelectorAll('.cmt'));
      var bodyTop = document.body.getBoundingClientRect().top;
      notes.forEach(function (n) {
        var m = document.getElementById(n.getAttribute('data-for'));
        n.dataset.top = m ? (m.getBoundingClientRect().top - bodyTop) : 0;
      });
      notes.sort(function (a, b) { return a.dataset.top - b.dataset.top; });
      var last = -1e9;
      notes.forEach(function (n) {
        var t = Math.max(parseFloat(n.dataset.top), last + 10);
        n.style.top = t + 'px';
        last = t + n.offsetHeight;
      });
    });
    """
    soup.body.append(script)

    if unmatched:
        print("warning: could not locate these highlights: "
              + "; ".join(f"{i['rule']}" for i in unmatched), file=sys.stderr)
    return str(soup)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("brief", help="Path to the ORIGINAL brief (.html/.htm/.md/.txt)")
    ap.add_argument("findings", help="Path to the findings JSON")
    ap.add_argument("--out", help="Write the annotated HTML here (else stdout)")
    args = ap.parse_args()

    brief = Path(args.brief)
    fjson = Path(args.findings)
    for p in (brief, fjson):
        if not p.is_file():
            print(f"error: not a file: {p}", file=sys.stderr)
            return 1
    data = json.loads(fjson.read_text(encoding="utf-8"))

    out_html = annotate(brief, data)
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
