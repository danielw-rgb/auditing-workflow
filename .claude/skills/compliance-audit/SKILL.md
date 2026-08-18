---
name: compliance-audit
description: Audit a document (Markdown, Excel, or Word) against a client's compliance rules, and register/index compliance docs on first run. Use when the user asks to "run a compliance audit", "check this doc/page/content against compliance", "does this comply", "audit against the compliance folder", or "register/index the compliance docs".
---

# Compliance Audit

Checks whether an input document (a page brief, content draft, etc.) complies with a **client's**
compliance rules, and maintains a per-client `directory.md` index so each audit reads only the
*relevant* rule docs instead of all of them.

**Self-contained + workspace-separated.** The skill lives in `.claude/skills/compliance-audit/`
and is never written to at runtime. All output goes to the workspace, **outside** the skill:
`compliance-audit/data/` (normalized inputs) and `compliance-audit/results/` (reports).

**Understanding is Claude's job; the scripts are mechanical.** `scan_compliance.py` only lists +
hashes + diffs files; `extract_doc.py` only converts docs to markdown. Distilling what a rule doc
means, choosing which docs apply, and judging compliance are done by you (Claude) — never scripted.

## Layout this skill assumes

```
<workspace>/
  Compliance Folder/            # compliance ROOT (default; overridable)
    <Client>/                   # one folder per client
      <rules>.md                # compliance rule docs
      directory.md              # generated index of this client's rule docs
  compliance-audit/
    data/<slug>.md              # normalized input text (xlsx/docx extraction)
    results/<slug>_<YYYY-MM-DD>_compliance.md
```

Run commands from the workspace root. `SKILL_DIR` below = `.claude/skills/compliance-audit`.
Use `python3` (there is no bare `python` on this machine).

## When to use — pick a mode

- **Register** (Mode A): first run, or after compliance docs are added/edited. Build/refresh each
  client's `directory.md`.
- **Audit** (Mode B): user hands you a file to check. Audit it against the matching client's
  relevant rules and write a report.

If the user asks to audit but the target client has no `directory.md` yet, run Mode A for that
client first, then Mode B.

---

## Mode A — Register compliance docs

### A1. Diff what changed (mechanical)

```bash
python3 "$SKILL_DIR/scan_compliance.py" "Compliance Folder"
```

Prints JSON per client: `new` / `changed` / `unchanged` / `removed` md files (by SHA-256 vs the
hashes stored in that client's `directory.md`), plus `loose_md_in_root` for any rule docs sitting
directly under the root instead of in a client folder. Scope to one client with `--client <Name>`.

- If `loose_md_in_root` is non-empty, tell the user and offer to move those docs into a client
  folder (e.g. `Compliance Folder/<Client>/`) — the skill groups rules per client.
- Only **read** the docs listed in `new` + `changed`. `unchanged` docs keep their existing
  `directory.md` rows verbatim (that is the whole point — don't re-read them).

### A2. Distil each new/changed doc (you)

Read each new/changed md and determine:
- **Scope** — `General` (applies to all of the client's content) or `Product` (one product line).
- **Applies to** — product name(s), e.g. for Aptamil: NEO (至熠) / APF (白金版) / PHP (親熠) / All.
- **Summary** — one line capturing the doc's key rules.
- **Match keywords** — terms in an input that signal this doc applies (product names, slugs, topic
  words).

### A3. Write `<Client>/directory.md`

Regenerate the file, keeping unchanged rows as-is and updating only new/changed ones. Each row's
**SHA must be the exact hash** `scan_compliance.py` printed for that file (paste it verbatim) — the
diff on the next run substring-matches that hash to detect changes. Template:

```markdown
# Compliance Directory — <Client>
_Auto-generated index by the compliance-audit skill. A row is re-distilled only when the file's
SHA changes. Registered <YYYY-MM-DD>._

| File | Scope | Applies to | Summary | SHA | Registered |
|------|-------|-----------|---------|-----|-----------|
| Aptamil - General Notes.md | General | All (NEO, APF, PHP) | Naming; no direct product mention (HK gov reg); avoid hedged language; Traditional-Chinese-HK tone; breastfeeding-first (HK Code) | `064f1e94…` | 2026-07-24 |
| Aptamil - PHP Product.md | Product | PHP (親熠) | PHP = sensitivity-risk prevention, not for diagnosed CMPA; 敏感≠過敏; not a treatment | `be5bf6d9…` | 2026-07-24 |

## Matching guide
- **General** docs apply to every audit for this client.
- **Product** docs apply when the input targets that product. Keywords:
  - PHP → 親熠 / 部分水解 / 低敏 / 防敏 / allergy
  - NEO → 至熠     · APF → 白金版
```

Tell the user which docs were registered/updated and where the index is.

---

## Mode B — Audit an input file

### B1. Normalize the input to markdown

The user hands you an **article** (a page/content draft) to check — most often **Markdown or
HTML**, sometimes Excel/Word. Normalize whatever they give you to markdown first:

```bash
python3 "$SKILL_DIR/extract_doc.py" "<input path>" --out "compliance-audit/data/<slug>.md"
```

Handles `.md/.markdown/.txt` (passthrough), `.html/.htm` (`<title>` + meta description, then
headings/text/lists/tables), `.xlsx/.xls` (sheets → tables), `.docx`
(headings/paragraphs/tables). `<slug>` = a short kebab-case name for the input. For HTML the
extracted **Title** and **Meta description** lines matter for compliance — banned direct product
mentions and unproven claims often live there, so audit them like body copy.

### B2. Pick the client + relevant docs (cheap)

1. Identify the **client** from the input's filename/content (e.g. "Aptamil"). If unclear, ask.
2. If `Compliance Folder/<Client>/directory.md` is missing, run **Mode A** for that client first.
3. Read that `directory.md` (only the index, not every rule doc) and select docs to apply:
   **all `General` docs + any `Product` doc whose match keywords appear in the input.**
   Name the selected docs to the user before reading them.

### B3. Audit (you) — read only the selected docs

Read the selected compliance md(s) **in full** and check the normalized input against each rule.

**Compliance docs are the only source of truth.** Check the input rule-by-rule against what the
compliance docs actually say. Only flag something if it conflicts with a **specific clause you can
quote from a selected doc** — do *not* raise general marketing/SEO/writing best-practice concerns,
house style, or your own judgement that isn't written in the docs. If you cannot point to a quoted
clause, it is out of scope: leave it out. Work through the docs clause by clause so nothing is
invented and nothing in the docs is missed.

For every rule produce:
- **Verdict** — `Pass` / `Warning` / `Fail` / `N/A`.
- **Risk** — the *degree of danger* of the conflict, so the reader can triage at a glance. Assign
  one of (Pass / N/A get `—`):
  - 🔴 **High** — likely regulatory/legal breach, or a point the client's own brief already flags
    as unsafe; must be fixed before publishing. (e.g. banned direct product mention under HK gov
    reg, missing breastfeeding-first per the HK Code, product-scope overreach the client warned
    against.)
  - 🟠 **Medium** — a real compliance conflict that needs sign-off but is not a hard legal breach
    (e.g. a hedged claim sitting on a statistic, an unstated multi-source caveat).
  - 🟡 **Low** — minor wording/tone issue; copy-tightening, not a blocker.

  Verdict answers *does it comply*; Risk answers *how dangerous if it ships*. They usually track
  (`Fail` → High/Medium, `Warning` → Medium/Low) but judge each on its own — a `Fail` on a stray
  colloquialism is Low, a `Warning` that borders a regulatory line can be Medium.
- **Evidence** — a short quote from the input **and its location** (the section/heading it sits in).
- **Compliance basis** — the *exact clause you are checking against*, quoted verbatim from the
  compliance doc, plus which doc + clause it is (e.g. `General Notes, clause 2`). Every finding —
  including Passes — carries this, so the reader can see each flag is grounded in the docs and
  verify it. **No basis quote → no finding.**
- **Recommendation** — what to change (only for Warning/Fail). **Point to the exact spot:** open the
  recommendation by quoting the exact conflicting text **verbatim** and naming precisely where it
  sits (the input section — e.g. `IV. Page title`, `V. Meta description`, `VI. Body` — and the H1/H2/H3
  heading it falls under), then say the fix. If the same conflict recurs in several places, list each
  quote + location. For an *omission* (nothing to quote), name the exact place(s) the missing content
  should be added. The reader should be able to jump straight to the words to change without hunting.

Verdicts and risk levels are advisory flags for human review, **not** legal rulings — say so in the report.
Watch especially for rules that the content commonly trips: direct product mentions where the
client bans them, hedged claims ("may help") on statistic-backed points, breastfeeding-first
omissions, and product-scope overreach (e.g. PHP implying it treats/serves diagnosed allergy).

### B4. Write findings JSON, then render the highlighted HTML report

The report is a **color-coded HTML file** so the reader can open it in a browser and spot the risky
items instantly. You do **not** hand-write HTML: write your findings as JSON, then let
`render_report.py` render it (rendering is mechanical — it also auto-builds the risk-triage table
and the summary/risk counts from your findings, so you never maintain those by hand).

**1. Write the findings JSON** to `compliance-audit/data/<slug>_findings.json`:

```json
{
  "title": "Compliance Audit — <input name>",
  "client": "<Client>", "product": "<Product>",
  "input": "<original path>", "normalized": "compliance-audit/data/<slug>.md",
  "docs_applied": ["<doc> (General)", "<doc> (Product — matched on …)"],
  "date": "<YYYY-MM-DD>",
  "overall": "NEEDS REVIEW",
  "sections": [
    {
      "doc": "<Compliance doc name> (General)",
      "findings": [
        {
          "n": 1,
          "rule": "<rule name — plain words, **bold** allowed>",
          "verdict": "Pass | Warning | Fail | N/A",
          "risk": "High | Medium | Low | None",
          "evidence": "\"<short quote from the input>\"",
          "location": "<section/heading it sits in, e.g. Title (IV) / FAQ H3>",
          "basis": "<verbatim quote of the conflicting clause from the compliance doc>",
          "basis_ref": "<which doc + clause, e.g. General Notes, clause 2>",
          "recommendation": "<what to change — only for Warning/Fail>",
          "highlights": ["<exact substring(s) of the conflicting text, copied verbatim from the input>"]
        }
      ]
    }
  ],
  "notes": "<writer notes — name each item by doc + rule, never a bare code like G2/P4>"
}
```

Rules for the JSON:
- One `sections[]` entry per applied compliance doc; `findings[].n` is just the row number **within
  that doc**. `risk` is `None` for Pass/N/A.
- **Every finding must have a `basis`** — a verbatim quote of the clause it is checked against, from
  the compliance doc. If you can't quote a clause, don't create the finding (it's out of scope).
- **`highlights`** (Warning/Fail only) — the exact conflicting text **copied verbatim from the input**,
  so the annotator can find and highlight it on the original brief. Copy it character-for-character
  (no `…`, no `**bold**`, no paraphrase); add one entry per distinct passage. Leave it empty `[]` for
  an *omission* (missing content with nothing to point at) — those surface in the annotated brief's
  top banner instead. Pass/N/A findings need no `highlights`.
- **Refer to every item in plain words** (its doc + rule name), in `notes` and anywhere else — never
  cryptic codes like `G2` / `P4`. A reader who never opened the compliance docs should understand it.
- `verdict` answers *does it comply*; `risk` answers *how dangerous if it ships* — set both.

**2. Render the HTML report:**

```bash
python3 "$SKILL_DIR/render_report.py" "compliance-audit/data/<slug>_findings.json" \
  --out "compliance-audit/results/<slug>_<YYYY-MM-DD>_compliance.html"
```

The HTML highlights every Warning/Fail by risk (🔴 red = High, 🟠 orange = Medium, 🟡 amber = Low;
Pass/N/A unhighlighted), leads with a most-dangerous-first triage table, and shows one detail table
per compliance doc.

**3. Annotate the original brief** — a second file that highlights the issues *on the brief itself*
so the writer sees them in context:

```bash
python3 "$SKILL_DIR/annotate_brief.py" "<original input path>" \
  "compliance-audit/data/<slug>_findings.json" \
  --out "compliance-audit/results/<slug>_<YYYY-MM-DD>_annotated.html"
```

Pass the **original** input file (not the normalized markdown) so the brief looks familiar. The
annotator reproduces it and applies a fixed presentation (all handled by the script — don't
re-implement or restyle it):

- **Removes the brief's own highlighting** by stripping background fills from its `<style>` rules,
  inline `style=""`, and `bgcolor` attrs at the source (never a global `!important` reset — that would
  also wipe our annotation colors). The brief's text colors/borders are left intact.
- **Marks each Warning/Fail passage in place**, colored by risk (🔴 red = High, 🟠 orange = Medium,
  🟡 amber = Low) using each finding's `highlights`; every occurrence of a phrase is marked.
- **Numbers the issues 1..N top-to-bottom** by where they first appear in the brief. Each highlighted
  passage carries a superscript number that matches its comment card; numbers use a **dark badge with
  white text** so they stay readable on any highlight color (do not color the number badge by risk).
- **Pins each finding's issue + fix in the right margin** beside its highlight (a small on-load script
  positions the cards, since the brief is table-based and CSS floats can't escape the cells).
- **Omissions** (empty `highlights`) and any passage it **can't locate** go in a banner at the top —
  check stderr for a `could not locate` warning and fix the `highlights` string (copy it verbatim from
  the input) if one appears.

Then give the user a short chat summary (risk + verdict counts, the top Fails/High-risk items) and the
paths to **both** outputs — the `_compliance.html` report and the `_annotated.html` brief. Do not write
anything inside the skill folder.

## Notes

- New client → just add `Compliance Folder/<Client>/` with rule docs and run Mode A.
- Adding/editing a rule doc → re-run Mode A; only the changed doc is re-distilled.
- Record recurring per-client audit findings or tuning in the workspace `MEMORY.md` if present.
