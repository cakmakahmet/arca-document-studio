"""Arama mimarileri kayıt defteri.

Bir arama mimarisi şu arayüzü sağlar:  factory(docs) -> Searcher
  Searcher.search(question, k) -> [(kaynak_adi, parca_metni, skor), ...]
  Searcher.build_seconds       -> indeks kurma süresi

Yeni bir mimari (farklı parçalama, kök bulma, E5, reranker...) denemek için
register("ad", fabrika) yeterli: değerlendirme kodu değişmez, sonuçlar aynı
tabloda yan yana görünür.
"""
from __future__ import annotations

import logging
import time
from typing import Callable

import numpy as np
from sklearn.metrics.pairwise import linear_kernel

from . import extract_cache

# name -> factory(docs) -> Searcher
REGISTRY: dict[str, Callable] = {}


def register(name: str, factory: Callable) -> None:
    REGISTRY[name] = factory


class ArcaSearcher:
    """Mevcut sistemin RetrievalIndex'i; skor ağırlıkları parametrik."""

    def __init__(self, backend, docs, weights=(0.4, 0.25, 0.35), index_cache=None):
        self.weights = weights
        self.build_seconds = 0.0
        if index_cache is not None and "index" in index_cache:
            self.index = index_cache["index"]
            self.build_seconds = index_cache["seconds"]
            return
        started = time.perf_counter()
        chunks = []
        for doc in docs:
            found, _ = extract_cache.extract(backend, doc)
            base = len(chunks)
            chunks.extend(backend.Chunk(c.source, c.location, c.text, base + i + 1) for i, c in enumerate(found))
        self.index = backend.RetrievalIndex(chunks)
        self.build_seconds = time.perf_counter() - started
        if index_cache is not None:
            index_cache["index"], index_cache["seconds"] = self.index, self.build_seconds

    def _components(self, question):
        index = self.index
        word = linear_kernel(index.word.transform([question]), index.word_matrix).ravel()
        char = linear_kernel(index.char.transform([question]), index.char_matrix).ravel()
        return index._bm25_scores(question), word, char

    def search(self, question, k=5):
        bm25, word, char = self._components(question)
        w = self.weights
        score = w[0] * bm25 + w[1] * word + w[2] * char
        order = np.argsort(-score, kind="stable")[:k]
        return [(self.index.chunks[int(i)].source, self.index.chunks[int(i)].text, float(score[int(i)]))
                for i in order if score[int(i)] > 0]


def default_registry(backend, docs):
    """Mevcut sistemin ağırlık varyantları. Tek indeks kurulur, hepsi paylaşır."""
    logging.getLogger("backend.embeddings").setLevel(logging.ERROR)
    cache: dict = {}
    variants = {
        "mevcut (bm25 .40 / kelime .25 / karakter .35)": (0.4, 0.25, 0.35),
        "yalniz bm25": (1, 0, 0),
        "yalniz kelime tfidf": (0, 1, 0),
        "yalniz karakter n-gram": (0, 0, 1),
        "bm25 + karakter": (0.5, 0, 0.5),
        "bm25 + kelime": (0.6, 0.4, 0),
    }
    for name, weights in variants.items():
        register(name, lambda d, w=weights: ArcaSearcher(backend, d, w, cache))
    return REGISTRY
