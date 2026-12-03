"""Değerlendirmeyi çalıştırır, sonuçları dict olarak döndürür."""
from __future__ import annotations

import os
import statistics
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from . import corpus as corpus_mod
from . import extract_cache, metrics, retrievers

# Depo düzeninde backend/ kök dizindedir; eski OneDrive düzeninde kaynak_kod/ altındaydı.
_ROOT = Path(__file__).resolve().parents[2]
ORIGINAL = _ROOT if (_ROOT / "backend").is_dir() else _ROOT / "kaynak_kod"
SOURCE = ORIGINAL


def load_backend(source: Path | None = None):
    """Sistemin kaynak kodunu salt okunur içe aktarır; veri klasörü geçici.

    source: ölçülecek kod (varsayılan: orijinal kaynak_kod). Kopyalarda yalnızca backend/
    bulunur; OCR/model varlıkları orijinal klasörden okunur (resource_path, _MEIPASS'e bakar).
    """
    global SOURCE
    SOURCE = Path(source).resolve() if source else ORIGINAL
    if SOURCE != ORIGINAL:
        sys._MEIPASS = str(ORIGINAL)  # yalnızca varlık yolu; paketli EXE davranışı (frozen) değişmez
    sys.path.insert(0, str(SOURCE))
    os.environ["ARCA_NO_LLM_DATA_DIR"] = tempfile.mkdtemp(prefix="arca_eval_")
    import logging
    logging.disable(logging.WARNING)
    from backend import rag_core, summarizer, coverage
    import types
    backend = types.SimpleNamespace(
        extract_chunks=rag_core.extract_chunks, Chunk=rag_core.Chunk,
        RetrievalIndex=rag_core.RetrievalIndex, summarize=summarizer.summarize,
        LENGTHS=summarizer.LENGTHS, VERSION=summarizer.VERSION, source_root=SOURCE,
        analyse=coverage.analyse, pdf_outline=coverage.pdf_outline)
    return backend


def run(corpus_dir: Path, extra_dirs, lengths=("short", "medium", "detailed"), label="deneme", k=5, source=None,
        exclude=None):
    backend = load_backend(source)
    docs = corpus_mod.load(corpus_dir, extra_dirs, exclude)
    gold_docs = [d for d in docs if d.has_gold]
    registry = retrievers.default_registry(backend, docs)

    # ---- arama ----
    retrieval = {}
    for name, factory in registry.items():
        searcher = factory(docs)
        rows, latencies = [], []
        for doc in gold_docs:
            for query in doc.queries:
                started = time.perf_counter()
                rows.append(metrics.retrieval_for_query(searcher, doc, query, k))
                latencies.append((time.perf_counter() - started) * 1000)
        by_type = {}
        for t in sorted({r["tur"] for r in rows}):
            by_type[t] = metrics.retrieval_summary([r for r in rows if r["tur"] == t])
        retrieval[name] = {**metrics.retrieval_summary(rows), "tur": by_type,
                           "indeks_sn": searcher.build_seconds,
                           "sorgu_ms_medyan": statistics.median(latencies) if latencies else None,
                           "basarisiz": [r for r in rows if not r["rank"] or r["rank"] > 3]}

    # ---- özet ----
    summaries = {}
    for doc in gold_docs:
        if not doc.facts:
            continue
        chunks, _ = extract_cache.extract(backend, doc)
        index = backend.RetrievalIndex(chunks)
        full_text = "\n".join(c.text for c in chunks)
        for length in lengths:
            started = time.perf_counter()
            try:
                # Uygulamadaki gibi: PDF yer imleri bölüm tespitine verilir (api.py).
                outline = backend.pdf_outline(doc.path) if doc.path.suffix.lower() == ".pdf" else None
                structure = backend.analyse(index, [doc.name], {doc.name: outline} if outline else None)
                result = backend.summarize(index, [doc.name], length, structure=structure)
            except Exception as exc:  # özetleyici hatası da bir bulgudur
                summaries.setdefault(doc.name, {})[length] = {"hata": f"{type(exc).__name__}: {exc}", "tur": doc.type}
                continue
            seconds = time.perf_counter() - started
            m = metrics.summary_metrics(result, doc, full_text, chunks, backend.LENGTHS[length])
            m.update(sure_sn=seconds, tur=doc.type)
            summaries.setdefault(doc.name, {})[length] = m

    return {"etiket": label, "zaman": datetime.now().isoformat(timespec="seconds"), "kaynak": str(SOURCE),
            "ozetleyici_surumu": backend.VERSION,
            "belge_sayisi": len(docs), "altin_belge": len(gold_docs),
            "celdirici": len(docs) - len(gold_docs),
            "arama": retrieval, "ozet": summaries}
