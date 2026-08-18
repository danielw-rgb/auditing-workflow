# Auditing Workflow

A workspace of independent, self-contained **auditing skills** for [Claude Code](https://claude.com/claude-code).
Each skill audits some kind of input and lives on its own under `.claude/skills/<name>/`.

## Skills

| Skill | What it does |
|-------|--------------|
| **`compliance-audit`** | Audits a document (Markdown / HTML / Excel / Word) against a client's compliance rules and produces a color-coded **HTML report** (issues by 🔴 / 🟠 / 🟡 risk) plus an **annotated copy of the original brief** with each issue highlighted in place. |

## Setup

Requires **Python 3** (`python3`). Plain Markdown/text auditing needs no extra packages.
Install optional deps only for the input formats you use:

```bash
pip install -r .claude/skills/compliance-audit/requirements.txt
# beautifulsoup4 → HTML   ·   openpyxl → Excel   ·   python-docx → Word
```

## Usage (compliance-audit)

1. **Provide your own compliance docs.** Create a per-client folder of Markdown rule docs:

   ```
   Compliance Folder/
     <YourClient>/
       <some-rules>.md
   ```

2. **Register them** (first run, or after editing rule docs) — in Claude Code, ask:
   *"register the compliance docs"*. This builds a `directory.md` index per client so each
   audit reads only the relevant rules.

3. **Audit an input** — hand Claude a file to check:
   *"run a compliance audit on \<file\>"*. Outputs land in:

   ```
   compliance-audit/
     data/      # normalized input + findings JSON
     results/   # <slug>_<date>_compliance.html   (the report)
                # <slug>_<date>_annotated.html     (the marked-up brief)
   ```

The skill is never modified at runtime — all output is written to the workspace, outside the skill.

## Privacy

Only the skills and repo scaffolding are tracked in git. Client compliance docs, the inputs you
audit, and all generated output are **git-ignored** and never pushed (see `.gitignore`).

## Adding a new skill

Create `.claude/skills/<name>/SKILL.md` (with any helper scripts beside it), write all output under
`<name>/` at the workspace root, and add a row to the table above. See `CLAUDE.md` for the full
conventions.
