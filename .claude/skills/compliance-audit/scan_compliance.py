#!/usr/bin/env python3
"""scan_compliance.py — mechanical index-diff for the compliance-audit skill.

Walks a compliance ROOT (whose immediate subfolders are clients), lists each
client's compliance markdown files, computes a SHA-256 for each, and compares
those hashes against the ones recorded in that client's `directory.md`. It then
prints JSON telling the caller which files are new / changed / unchanged /
removed, so Claude only has to (re-)read the docs that actually changed.

This script does NO understanding of the rules — that is Claude's job. It only
does file listing + hashing + diffing. Read-only: it never writes anything.

Usage:
    python3 scan_compliance.py "Compliance Folder"
    python3 scan_compliance.py "Compliance Folder" --client Aptamil

The SHA of a file is expected to appear verbatim inside a `directory.md` row
(e.g. in a `` `a1b2c3…` `` code span). We just substring-match the full hash,
so the exact table layout Claude writes does not matter — only that the hash
string is present somewhere in that client's directory.md.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

INDEX_NAME = "directory.md"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def scan_client(client_dir: Path) -> dict:
    """Return {new, changed, unchanged, removed, files} for one client folder."""
    index_path = client_dir / INDEX_NAME
    index_text = index_path.read_text(encoding="utf-8") if index_path.exists() else ""

    md_files = sorted(
        p for p in client_dir.glob("*.md") if p.name != INDEX_NAME
    )

    new, changed, unchanged = [], [], []
    file_hashes = {}
    for p in md_files:
        digest = sha256(p)
        file_hashes[p.name] = digest
        if not index_path.exists():
            new.append(p.name)
        elif digest in index_text:
            unchanged.append(p.name)
        elif p.name in index_text:
            changed.append(p.name)  # named in index but hash differs
        else:
            new.append(p.name)

    # Files still listed in directory.md but no longer present on disk.
    # The index lists each doc as the first cell of a markdown table row, so we
    # read whole cells (filenames may contain spaces) rather than whitespace
    # tokens — otherwise "Aptamil - General Notes.md" would split into pieces.
    removed = []
    if index_path.exists():
        present = {p.name for p in md_files}
        for line in index_text.splitlines():
            if not line.lstrip().startswith("|"):
                continue
            cells = [c.strip(" `*_") for c in line.strip().strip("|").split("|")]
            for cell in cells:
                if cell.endswith(".md") and cell != INDEX_NAME and cell not in present:
                    if cell not in removed:
                        removed.append(cell)

    return {
        "client": client_dir.name,
        "index_exists": index_path.exists(),
        "index_path": str(index_path),
        "new": new,
        "changed": changed,
        "unchanged": unchanged,
        "removed": removed,
        "files": file_hashes,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", help="Compliance root folder (subfolders = clients)")
    ap.add_argument("--client", help="Only scan this one client subfolder")
    args = ap.parse_args()

    root = Path(args.root)
    if not root.is_dir():
        print(json.dumps({"error": f"not a directory: {root}"}))
        return 1

    if args.client:
        client_dirs = [root / args.client]
    else:
        client_dirs = sorted(p for p in root.iterdir() if p.is_dir())

    # Loose .md directly under root (not in a client folder) — flag so the
    # caller can reorganize them into a client folder.
    loose = sorted(p.name for p in root.glob("*.md") if p.name != INDEX_NAME)

    clients = [scan_client(d) for d in client_dirs if d.is_dir()]
    result = {
        "root": str(root),
        "clients": clients,
        "loose_md_in_root": loose,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
