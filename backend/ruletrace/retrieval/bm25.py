"""Okapi BM25, implemented directly so the scoring is transparent and testable.

score(q, d) = sum over terms t in q of
    idf(t) * tf(t, d) * (k1 + 1) / (tf(t, d) + k1 * (1 - b + b * |d| / avgdl))
idf(t) = ln(1 + (N - df(t) + 0.5) / (df(t) + 0.5))      (the non-negative BM25+ style idf)
"""

from __future__ import annotations

import math
from collections import Counter


class BM25Index:
    def __init__(self, documents: list[list[str]], k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.doc_freqs: list[Counter[str]] = [Counter(doc) for doc in documents]
        self.doc_lengths = [len(doc) for doc in documents]
        self.n_docs = len(documents)
        self.avgdl = (sum(self.doc_lengths) / self.n_docs) if self.n_docs else 0.0
        df: Counter[str] = Counter()
        for freqs in self.doc_freqs:
            df.update(freqs.keys())
        self.idf = {
            term: math.log(1 + (self.n_docs - n + 0.5) / (n + 0.5)) for term, n in df.items()
        }

    def score(self, query_terms: list[str], doc_index: int) -> float:
        freqs = self.doc_freqs[doc_index]
        length_norm = 1 - self.b + self.b * self.doc_lengths[doc_index] / (self.avgdl or 1)
        total = 0.0
        for term in query_terms:
            tf = freqs.get(term, 0)
            if tf:
                total += self.idf[term] * tf * (self.k1 + 1) / (tf + self.k1 * length_norm)
        return total

    def scores(self, query_terms: list[str]) -> list[float]:
        return [self.score(query_terms, i) for i in range(self.n_docs)]
