"""Çıkarma sonuçlarını diskte önbellekler (OCR'lı 400 sayfalık kitaplar için).

Önbellek OneDrive dışında, geçici klasörde tutulur ve yalnızca belge dosyası ile
metin çıkarma kodu değişince geçersiz olur; bu sayede her ölçümde yeniden OCR yapılmaz.
"""
from __future__ import annotations

import hashlib
import os
import pickle
import tempfile
from pathlib import Path

CACHE = Path(tempfile.gettempdir()) / "arca_eval_cache"


def _key(doc, source_root: Path):
    stat = doc.path.stat()
    code = "".join(str((source_root / "backend" / f).stat().st_mtime_ns) for f in ("rag_core.py", "ocr.py"))
    raw = f"{doc.path}|{stat.st_size}|{stat.st_mtime_ns}|{doc.name}|{code}"
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def extract(backend, doc):
    CACHE.mkdir(exist_ok=True)
    file = CACHE / f"{_key(doc, backend.source_root)}.pkl"
    if file.is_file():
        return pickle.loads(file.read_bytes())
    # Büyük belgeler için dosya yolu verilir (bellek ve disk dostu); küçükler için bayt.
    chunks, warnings = backend.extract_chunks(doc.name, doc.path)
    file.write_bytes(pickle.dumps((chunks, warnings)))
    return chunks, warnings
