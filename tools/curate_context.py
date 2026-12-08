#!/usr/bin/env python3
"""Keep only approved material in a context/ subfolder; move everything else to an archive.

    .venv/bin/python tools/curate_context.py                      # dry run: print the plan
    .venv/bin/python tools/curate_context.py --apply              # do it
    .venv/bin/python tools/curate_context.py --rules other.json   # different rules file

The rules file (default tools/nsf_curation.json) names one folder inside context/ and lists:
  keep     files that stay exactly as they are
  extract  PDFs from which only some pages are kept (written as a new PDF next to the source)
  notes    optional per-file reasons, written to the log
Every other file in that folder is MOVED, keeping its sub-path, to <archive_dir>/<folder>/.
Nothing is deleted. Each move is checked by SHA-256, logged to
<archive_dir>/<folder>/_curation_log.csv, and the run can be repeated safely.

Needs PyMuPDF only when there is something to extract.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import shutil
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RULES = PROJECT_ROOT / "tools" / "nsf_curation.json"
DEFAULT_CONTEXT = PROJECT_ROOT / "context"
LOG_NAME = "_curation_log.csv"
LOG_FIELDS = ["time", "action", "path", "destination", "sha256", "reason"]


class CurationError(Exception):
    pass


@dataclass
class Extract:
    source: str
    output: str
    pages: list[tuple[int, int]]
    sections: str = ""


@dataclass
class Rules:
    folder: str
    archive_dir: Path
    keep: set[str]
    extracts: list[Extract]
    notes: dict[str, str] = field(default_factory=dict)


def _safe_rel(rel: str, what: str) -> str:
    """Reject absolute paths and '..' so rules can never reach outside the curated folder."""
    p = Path(rel)
    if not rel or p.is_absolute() or ".." in p.parts:
        raise CurationError(f"{what} must be a relative path inside the folder: {rel!r}")
    return p.as_posix()


def load_rules(path: Path) -> Rules:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CurationError(f"cannot read rules {path}: {exc}") from exc
    try:
        folder = _safe_rel(raw["folder"], "folder")
        archive = Path(os.path.expanduser(raw["archive_dir"]))
        keep = {_safe_rel(k, "keep entry") for k in raw.get("keep", [])}
        extracts = []
        for e in raw.get("extract", []):
            pages = [(int(a), int(b)) for a, b in e["pages"]]
            if not pages or any(a < 1 or b < a for a, b in pages):
                raise CurationError(f"bad page ranges for {e['source']}: {e['pages']}")
            extracts.append(Extract(_safe_rel(e["source"], "extract source"),
                                    _safe_rel(e["output"], "extract output"), pages, e.get("sections", "")))
        notes = {_safe_rel(k, "notes key"): str(v) for k, v in raw.get("notes", {}).items()}
    except (KeyError, TypeError, ValueError) as exc:
        raise CurationError(f"malformed rules file {path}: {exc!r}") from exc
    if not archive.is_absolute():
        raise CurationError("archive_dir must be an absolute path (or start with ~)")
    return Rules(folder, archive, keep, extracts, notes)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def list_files(root: Path) -> list[str]:
    out = []
    for dirpath, dirs, files in os.walk(root, followlinks=False):
        dirs.sort()
        for name in sorted(files):
            p = Path(dirpath) / name
            if p.is_file() or p.is_symlink():
                out.append(p.relative_to(root).as_posix())
    return out


@dataclass
class Plan:
    extracts: list[Extract]
    extracts_done: list[Extract]
    keep_present: list[str]
    keep_missing: list[str]
    moves: list[str]


def make_plan(rules: Rules, folder: Path) -> Plan:
    files = set(list_files(folder))
    outputs = {e.output for e in rules.extracts}
    todo, done = [], []
    for e in rules.extracts:
        if e.output in files:
            done.append(e)                       # already extracted on an earlier run
        elif e.source in files:
            todo.append(e)
        else:
            raise CurationError(f"extract source not found: {e.source}")
    stays = rules.keep | outputs
    return Plan(
        extracts=todo,
        extracts_done=done,
        keep_present=sorted(rules.keep & files),
        keep_missing=sorted(rules.keep - files),
        moves=sorted(f for f in files if f not in stays),
    )


def page_count(pdf: Path) -> int:
    import pymupdf
    with pymupdf.open(pdf) as doc:
        return doc.page_count


def extract_pages(src: Path, dst: Path, pages: list[tuple[int, int]]) -> int:
    """Write the given 1-based inclusive page ranges of src to dst. Returns pages written."""
    import pymupdf
    with pymupdf.open(src) as doc:
        n = doc.page_count
        if any(b > n for _, b in pages):
            raise CurationError(f"{src.name} has {n} pages; ranges {pages} go past the end")
        out = pymupdf.open()
        for a, b in pages:
            out.insert_pdf(doc, from_page=a - 1, to_page=b - 1)
        tmp = dst.with_name(dst.name + ".tmp")
        out.save(tmp, garbage=3, deflate=True)
        written = out.page_count
        out.close()
    os.replace(tmp, dst)
    return written


def append_log(log: Path, rows: list[dict]) -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    new = not log.exists()
    with log.open("a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=LOG_FIELDS)
        if new:
            w.writeheader()
        w.writerows(rows)


def remove_empty_dirs(root: Path) -> int:
    removed = 0
    for dirpath, _, _ in sorted(os.walk(root), key=lambda t: -len(Path(t[0]).parts)):
        p = Path(dirpath)
        if p != root and not any(p.iterdir()):
            p.rmdir()
            removed += 1
    return removed


def apply(rules: Rules, plan: Plan, folder: Path) -> dict:
    archive_root = rules.archive_dir / rules.folder
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    rows: list[dict] = []

    # Refuse before touching anything if any destination already exists.
    clashes = [m for m in plan.moves if (archive_root / m).exists()]
    if clashes:
        raise CurationError(f"{len(clashes)} file(s) already exist in the archive, e.g. {clashes[0]!r}; "
                            "nothing was changed")

    for e in plan.extracts:
        src, dst = folder / e.source, folder / e.output
        n = extract_pages(src, dst, e.pages)
        rows.append({"time": now, "action": "extract", "path": e.output, "destination": "",
                     "sha256": sha256_of(dst), "reason": f"{n} pages from {e.source}: {e.sections}"})

    for rel in plan.moves:
        src, dst = folder / rel, archive_root / rel
        before = sha256_of(src)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        if sha256_of(dst) != before:
            raise CurationError(f"checksum mismatch after moving {rel}; stopping")
        rows.append({"time": now, "action": "move", "path": rel, "destination": str(dst),
                     "sha256": before, "reason": rules.notes.get(rel, "not scientific/technical")})

    if rows:
        append_log(archive_root / LOG_NAME, rows)
    return {"extracted": len(plan.extracts), "moved": len(plan.moves), "empty_dirs_removed": remove_empty_dirs(folder)}


def print_plan(plan: Plan, rules: Rules) -> None:
    print(f"Folder: {rules.folder}")
    print(f"Archive: {rules.archive_dir / rules.folder}\n")
    print(f"KEEP ({len(plan.keep_present)})")
    for k in plan.keep_present:
        print(f"  = {k}")
    for k in plan.keep_missing:
        print(f"  ! missing (listed in keep): {k}")
    print(f"\nEXTRACT ({len(plan.extracts)} to do, {len(plan.extracts_done)} already done)")
    for e in plan.extracts:
        print(f"  + {e.output}\n      pages {e.pages} of {e.source}")
    print(f"\nMOVE TO ARCHIVE ({len(plan.moves)})")
    for m in plan.moves:
        note = rules.notes.get(m)
        print(f"  > {m}" + (f"   [{note}]" if note else ""))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Keep approved files in a context subfolder; archive the rest.")
    ap.add_argument("--rules", type=Path, default=DEFAULT_RULES)
    ap.add_argument("--context", type=Path, default=DEFAULT_CONTEXT)
    ap.add_argument("--apply", action="store_true", help="carry out the plan (default is a dry run)")
    args = ap.parse_args(argv)
    try:
        rules = load_rules(args.rules)
        folder = (args.context / rules.folder).resolve()
        if not folder.is_dir():
            raise CurationError(f"folder not found: {folder}")
        if rules.archive_dir.resolve().is_relative_to(args.context.resolve()):
            raise CurationError("archive_dir must be outside the context folder, or archived files would be ingested")
        plan = make_plan(rules, folder)
        print_plan(plan, rules)
        if not args.apply:
            print("\nDry run: nothing changed. Re-run with --apply to carry out this plan.")
            return 0
        result = apply(rules, plan, folder)
        print(f"\nDone: {result}")
        return 0
    except CurationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
