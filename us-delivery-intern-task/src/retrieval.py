"""
Lightweight retrieval over the Markdown knowledge base.

Design choice (see Task 4 / design note "latency vs quality"): this uses a pure-Python
BM25-style lexical index built once at process start, instead of embeddings.
- No network call, no embedding API cost or latency per query.
- Fully deterministic (same query -> same ranking every time), which Task 2 requires.
- Error codes, product names, and module names in this KB are near-verbatim between
  tickets and docs (e.g. "ERR_CONNECTION_TIMEOUT", "SecureVault"), so lexical overlap is
  a strong signal here. Semantic embeddings would help most with paraphrased queries,
  which is a real limitation noted in the design note.

Chunking follows DATA_SCHEMA.md's recommendation: split on `---` horizontal rules, and
carry the nearest heading forward as metadata for each chunk.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from functools import lru_cache

from src.config import settings

# Error codes/identifiers use underscores as word separators (e.g. SCHEMA_MISMATCH,
# ERR_CONNECTION_TIMEOUT). Splitting on underscores (rather than keeping them as part of
# the token) means "schema mismatch" in plain prose and "SCHEMA_MISMATCH" in a code block
# land on the same tokens, which matters a lot for this KB's error-code-heavy content.
_TOKEN_RE = re.compile(r"[a-z0-9]+")

STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "are", "be",
    "this", "that", "with", "as", "at", "by", "from", "it", "its", "your", "you",
    "if", "will", "can", "not", "no", "into", "than", "then", "when", "which", "each",
}


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in STOPWORDS and len(t) > 1]


@dataclass
class Chunk:
    doc_path: str
    doc_title: str
    heading: str
    text: str
    chunk_id: str
    tokens: list[str] = field(default_factory=list, repr=False)

    def __post_init__(self):
        if not self.tokens:
            self.tokens = tokenize(f"{self.heading} {self.text}")


def _chunk_markdown(path) -> list[Chunk]:
    raw = path.read_text(encoding="utf-8")
    rel = path.relative_to(settings.kb_root).as_posix()
    title_match = re.search(r"^#\s+(.+)$", raw, flags=re.MULTILINE)
    doc_title = title_match.group(1).strip() if title_match else rel

    sections = re.split(r"\n-{3,}\n", raw)
    chunks: list[Chunk] = []
    for i, section in enumerate(sections):
        section = section.strip()
        if not section:
            continue
        heading_match = re.search(r"^#{1,3}\s+(.+)$", section, flags=re.MULTILINE)
        heading = heading_match.group(1).strip() if heading_match else doc_title
        if len(section) > 1400:
            # further split long sections on ### subheadings so chunks stay atomic
            sub_parts = re.split(r"(?=^###\s+.+$)", section, flags=re.MULTILINE)
            for j, sub in enumerate(sub_parts):
                sub = sub.strip()
                if not sub:
                    continue
                sub_heading_match = re.search(r"^#{1,3}\s+(.+)$", sub, flags=re.MULTILINE)
                sub_heading = sub_heading_match.group(1).strip() if sub_heading_match else heading
                chunks.append(Chunk(rel, doc_title, sub_heading, sub, f"{rel}#{i}.{j}"))
        else:
            chunks.append(Chunk(rel, doc_title, heading, section, f"{rel}#{i}"))
    return chunks


@lru_cache(maxsize=1)
def load_chunks() -> tuple[Chunk, ...]:
    chunks: list[Chunk] = []
    for path in sorted(settings.kb_root.rglob("*.md")):
        chunks.extend(_chunk_markdown(path))
    return tuple(chunks)


class BM25Index:
    """Minimal, dependency-free BM25 implementation."""

    def __init__(self, chunks: tuple[Chunk, ...], k1: float = 1.5, b: float = 0.75):
        self.chunks = chunks
        self.k1 = k1
        self.b = b
        self.doc_freq: dict[str, int] = {}
        self.doc_lens = [len(c.tokens) for c in chunks]
        self.avg_len = sum(self.doc_lens) / max(len(self.doc_lens), 1)
        for c in chunks:
            for term in set(c.tokens):
                self.doc_freq[term] = self.doc_freq.get(term, 0) + 1
        self.n_docs = len(chunks)

    def _idf(self, term: str) -> float:
        n_qi = self.doc_freq.get(term, 0)
        return math.log(1 + (self.n_docs - n_qi + 0.5) / (n_qi + 0.5))

    def search(self, query: str, top_k: int = 3) -> list[tuple[Chunk, float]]:
        q_terms = tokenize(query)
        scores = []
        for chunk, doc_len in zip(self.chunks, self.doc_lens):
            if doc_len == 0:
                continue
            term_counts: dict[str, int] = {}
            for t in chunk.tokens:
                term_counts[t] = term_counts.get(t, 0) + 1
            score = 0.0
            for term in q_terms:
                if term not in term_counts:
                    continue
                f = term_counts[term]
                idf = self._idf(term)
                denom = f + self.k1 * (1 - self.b + self.b * doc_len / self.avg_len)
                score += idf * (f * (self.k1 + 1)) / denom
            if score > 0:
                scores.append((chunk, score))
        scores.sort(key=lambda x: x[1], reverse=True)
        return scores[:top_k]


@lru_cache(maxsize=1)
def get_index() -> BM25Index:
    return BM25Index(load_chunks())


def retrieve(query: str, top_k: int = 3) -> list[dict]:
    """Public entry point used by triage.py. Returns JSON-serialisable hits."""
    hits = get_index().search(query, top_k=top_k)
    return [
        {
            "doc": chunk.doc_path,
            "doc_title": chunk.doc_title,
            "section": chunk.heading,
            "chunk_id": chunk.chunk_id,
            "score": round(score, 3),
            "excerpt": chunk.text[:600],
        }
        for chunk, score in hits
    ]
