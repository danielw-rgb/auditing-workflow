# Auditing Workflow

A workspace hosting independent **auditing skills**. Each skill audits some kind of input and is
built as a **self-contained unit**.

## Conventions

- **Skills live in `.claude/skills/<name>/`** with their `SKILL.md` and any helper scripts beside
  it. A skill is never written to at runtime.
- **Outputs live outside the skill**, in a workspace folder at the repo root (typically
  `<skill-name>/data/` for intermediate/normalized data and `<skill-name>/results/` for reports).
  Re-running a skill must never modify the skill itself.
- Skills work **independently** — no cross-skill imports; shared inputs live at the workspace root.
- Use **`python3`** (there is no bare `python` on this machine). Helper scripts do mechanical work
  only (file I/O, parsing, hashing, extraction); judgement/understanding is Claude's job.

## Skills index

| Skill | Purpose | Reads | Writes |
|-------|---------|-------|--------|
| `compliance-audit` | Audit an article (md/html/xlsx/docx) against a client's compliance rules, producing a color-coded **HTML report** (each issue by 🔴/🟠/🟡 risk level) **plus an annotated copy of the original brief** with issues highlighted in place and comments in the margin; register/index rule docs into per-client `directory.md` | `Compliance Folder/<Client>/*.md`, an input article | `Compliance Folder/<Client>/directory.md`, `compliance-audit/results/<slug>_<date>_compliance.html` + `_annotated.html`, `compliance-audit/data/` (normalized input + findings JSON) |

## Adding a new skill

1. Create `.claude/skills/<name>/SKILL.md` (frontmatter `name:` == folder name; `description:` =
   the routing trigger — the phrases a user would type).
2. Put helper scripts next to `SKILL.md`; write all output under `<name>/` at the workspace root.
3. Add a row to the **Skills index** above.
