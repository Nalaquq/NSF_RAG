"""Build the Parquet vector database from context/.

    .venv/bin/python -m nsf_agent.ingest             # incremental: only new or changed files are embedded
    .venv/bin/python -m nsf_agent.ingest --rebuild   # re-embed everything
    .venv/bin/python -m nsf_agent.ingest --dry-run   # extract and chunk only; no embedding, nothing written

Parquet schema (one row per chunk):
    chunk_id, source (path relative to context/), title, page (null for non-PDF), chunk_index, text,
    file_sha256, embed_model, embedding (fixed-size list<float32>, L2-normalised: dot product = cosine)
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys
import time
from pathlib import Path

import numpy as np

from . import config as C
from .extract import display_title, extract, textbook_titles

EMBED_BATCH = 32
MIN_CHUNK_CHARS = 40          # shorter fragments (page numbers, running headers) are noise
COLUMNS = ("chunk_id", "source", "title", "page", "chunk_index", "text", "file_sha256")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def chunk(text: str, size: int, overlap: int) -> list[str]:
    """Split text into ~size-character windows with overlap, breaking on whitespace."""
    if len(text) <= size:
        return [text] if len(text) > MIN_CHUNK_CHARS else []
    out, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            cut = text.rfind(" ", start + size // 2, end)
            end = cut if cut != -1 else end
        out.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
        sp = text.find(" ", start)
        start = sp + 1 if sp != -1 and sp < end else start
    return [c for c in out if len(c) > MIN_CHUNK_CHARS]


def skip_name(name: str) -> bool:
    return name.startswith((".", "~$")) or name.endswith(":Zone.Identifier")


def find_files(root: Path) -> tuple[list[Path], list[Path]]:
    """(files to ingest, files skipped because of their type). Never follows symlinks."""
    use, other = [], []
    for dirpath, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not skip_name(d) and d != "__MACOSX")
        for name in sorted(files):
            p = Path(dirpath) / name
            if skip_name(name) or p.is_symlink() or not p.is_file():
                continue
            (use if p.suffix.lower() in C.INGEST_SUFFIXES else other).append(p)
    return use, other


def embed_texts(client, texts: list[str]) -> np.ndarray:
    r = client.post(f"{C.OLLAMA_URL}/api/embed", timeout=600,
                    json={"model": C.EMBED_MODEL, "input": [C.DOC_PREFIX + t for t in texts], "truncate": True})
    r.raise_for_status()
    v = np.asarray(r.json()["embeddings"], dtype=np.float32)
    return v / np.clip(np.linalg.norm(v, axis=1, keepdims=True), 1e-12, None)


def collect_chunks(files: list[Path], root: Path, known: set[str], books: dict[str, str],
                   log=print) -> tuple[dict[str, list], set[str], list[str], list[str]]:
    """Extract and chunk new files. Returns (rows, unchanged hashes to keep, duplicates, problems)."""
    rows: dict[str, list] = {k: [] for k in COLUMNS}
    keep, seen, duplicates, problems = set(), set(), [], []
    for path in files:
        rel = path.relative_to(root).as_posix()
        digest = sha256_file(path)
        if digest in seen:
            duplicates.append(rel)
            continue
        seen.add(digest)
        if digest in known:
            keep.add(digest)
            continue
        try:
            own_title, sections = extract(path)
        except Exception as exc:                       # corrupt or encrypted files: report, keep going
            problems.append(f"{rel}: could not read ({exc})")
            continue
        title = display_title(rel, own_title, books)
        before = len(rows["text"])
        for page, text in sections:
            for i, piece in enumerate(chunk(text, C.CHUNK_SIZE, C.CHUNK_OVERLAP)):
                rows["chunk_id"].append(hashlib.sha1(f"{digest}:{page}:{i}".encode()).hexdigest()[:16])
                rows["source"].append(rel)
                rows["title"].append(title)
                rows["page"].append(page)
                rows["chunk_index"].append(i)
                rows["text"].append(piece)
                rows["file_sha256"].append(digest)
        added = len(rows["text"]) - before
        if added == 0:
            problems.append(f"{rel}: no extractable text" + (" (scanned? needs OCR)" if path.suffix.lower() == ".pdf" else ""))
        log(f"  + {rel}: {len(sections)} section(s), {added} chunks")
    return rows, keep, duplicates, problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rebuild", action="store_true", help="ignore the existing database and re-embed everything")
    ap.add_argument("--dry-run", action="store_true", help="extract and chunk only; embed and write nothing")
    args = ap.parse_args(argv)

    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    if not C.CONTEXT_DIR.is_dir():
        print(f"error: context folder not found: {C.CONTEXT_DIR}", file=sys.stderr)
        return 2
    files, other = find_files(C.CONTEXT_DIR)
    print(f"Found {len(files)} files to index under {C.CONTEXT_DIR} ({len(other)} other files skipped by type)")

    existing = None
    if not args.rebuild and C.PARQUET_PATH.exists():
        existing = pq.read_table(C.PARQUET_PATH)
        if existing.num_rows and existing.column("embed_model")[0].as_py() != C.EMBED_MODEL:
            print("Embedding model changed; rebuilding from scratch.")
            existing = None
    known = set(existing.column("file_sha256").to_pylist()) if existing is not None else set()

    rows, keep, duplicates, problems = collect_chunks(files, C.CONTEXT_DIR, known, textbook_titles(C.TEXTBOOK_MANIFEST))
    new_n = len(rows["text"])
    print(f"\n{new_n} new chunks to embed; {len(keep)} unchanged files reused.")
    if args.dry_run:
        for p in problems:
            print(f"  ! {p}")
        print("Dry run: nothing embedded or written.")
        return 0

    vectors = np.zeros((0, 0), dtype=np.float32)
    if new_n:
        import httpx
        t0, parts = time.time(), []
        with httpx.Client() as client:
            for s in range(0, new_n, EMBED_BATCH):
                parts.append(embed_texts(client, rows["text"][s:s + EMBED_BATCH]))
                print(f"\r  embedding {min(s + EMBED_BATCH, new_n)}/{new_n}  ({time.time() - t0:.0f}s)", end="", flush=True)
        print()
        vectors = np.vstack(parts)

    tables = []
    if existing is not None and keep:
        tables.append(existing.filter(pc.is_in(existing.column("file_sha256"), value_set=pa.array(sorted(keep)))))
    if new_n:
        tables.append(pa.table({
            "chunk_id": pa.array(rows["chunk_id"], pa.string()),
            "source": pa.array(rows["source"], pa.string()),
            "title": pa.array(rows["title"], pa.string()),
            "page": pa.array(rows["page"], pa.int32()),
            "chunk_index": pa.array(rows["chunk_index"], pa.int32()),
            "text": pa.array(rows["text"], pa.string()),
            "file_sha256": pa.array(rows["file_sha256"], pa.string()),
            "embed_model": pa.array([C.EMBED_MODEL] * new_n, pa.string()),
            "embedding": pa.FixedSizeListArray.from_arrays(pa.array(vectors.ravel(), pa.float32()), vectors.shape[1]),
        }))
    if not tables:
        print("Nothing to write (no indexable text in context/).")
        return 1
    table = pa.concat_tables(tables) if len(tables) > 1 else tables[0]
    C.PARQUET_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = C.PARQUET_PATH.with_suffix(".tmp")
    pq.write_table(table, tmp, compression="zstd")
    tmp.replace(C.PARQUET_PATH)

    print(f"\nWrote {table.num_rows} chunks from {len(set(table.column('source').to_pylist()))} files -> {C.PARQUET_PATH}")
    if duplicates:
        print(f"Skipped {len(duplicates)} identical copies (e.g. {duplicates[0]})")
    for p in problems:
        print(f"  ! {p}")
    if other:
        print("Not indexed (unsupported type): " + ", ".join(sorted({p.suffix or p.name for p in other})))
    return 0


if __name__ == "__main__":
    sys.exit(main())
