"""In-memory copy of the Parquet vector database, with cosine-similarity search."""
from __future__ import annotations

import threading
from pathlib import Path

import numpy as np

from . import config as C


class StoreMissing(RuntimeError):
    pass


class Store:
    def __init__(self, path: Path | None = None):
        self.path = Path(path or C.PARQUET_PATH)
        self.lock = threading.Lock()
        self.load()

    def load(self) -> None:
        import pyarrow.parquet as pq
        if not self.path.exists():
            raise StoreMissing(f"{self.path} not found. Build it first: .venv/bin/python -m nsf_agent.ingest")
        t = pq.read_table(self.path, columns=["chunk_id", "source", "title", "page", "text", "embedding"])
        emb = t.column("embedding").combine_chunks()
        matrix = emb.flatten().to_numpy().reshape(len(emb), emb.type.list_size).astype(np.float32)
        with self.lock:
            self.matrix = matrix
            self.chunk_id = t.column("chunk_id").to_pylist()
            self.source = t.column("source").to_pylist()
            self.title = t.column("title").to_pylist()
            self.page = t.column("page").to_pylist()
            self.text = t.column("text").to_pylist()

    def __len__(self) -> int:
        return len(self.text)

    def search(self, qvec: np.ndarray, k: int, exclude: set[str] = frozenset(),
               min_score: float | None = None) -> list[dict]:
        """Top-k chunks by cosine similarity, at most MAX_CHUNKS_PER_DOC per file, none below the floor.

        `exclude` holds chunk ids already shown to the model (so a tool search finds something new).
        """
        floor = C.MIN_SCORE if min_score is None else min_score
        with self.lock:
            scores = self.matrix @ qvec
            hits, per_doc = [], {}
            for i in np.argsort(-scores)[: k * 20]:
                s = float(scores[i])
                if s < floor or len(hits) >= k:
                    break
                if self.chunk_id[i] in exclude:
                    continue
                src = self.source[i]
                if per_doc.get(src, 0) >= C.MAX_CHUNKS_PER_DOC:
                    continue
                per_doc[src] = per_doc.get(src, 0) + 1
                hits.append({"id": self.chunk_id[i], "score": s, "source": src, "title": self.title[i],
                             "page": self.page[i], "text": self.text[i]})
            return hits
