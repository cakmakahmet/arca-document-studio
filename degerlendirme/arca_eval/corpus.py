"""Belge ve altın set yükleme.

corpus/ içindeki gold*.json dosyaları altın setleri tanımlar. Altın seti olmayan
belgeler (corpus/ içinde ya da --ek-klasor ile verilen) aramada "çeldirici" olarak
indekslenir: gerçek belgelerle zorluk artar.

Bir kayıtta "path" verilirse belge o yoldan okunur (kopyalanmaz). Özel belgeleri
OneDrive'a taşımamak için bu yol önerilir.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

SUPPORTED = {".pdf", ".docx", ".txt", ".md"}


@dataclass
class Doc:
    name: str
    path: Path
    type: str = "diger"
    expected_sections: int | None = None
    queries: list[dict] = field(default_factory=list)
    facts: list[dict] = field(default_factory=list)

    @property
    def has_gold(self) -> bool:
        return bool(self.queries or self.facts)


def load(corpus_dir: Path, extra_dirs: list[Path] | None = None, exclude: str | None = None) -> list[Doc]:
    docs = _load(corpus_dir, extra_dirs)
    if exclude:
        import re
        pattern = re.compile(exclude, re.I)
        docs = [d for d in docs if not pattern.search(d.name)]
    return docs


def _load(corpus_dir: Path, extra_dirs: list[Path] | None = None) -> list[Doc]:
    docs: dict[str, Doc] = {}
    for gold_file in sorted(corpus_dir.glob("gold*.json")):
        data = json.loads(gold_file.read_text(encoding="utf-8"))
        for entry in data["documents"]:
            path = Path(entry["path"]) if entry.get("path") else corpus_dir / entry["document"]
            name = entry.get("name") or path.name
            if not path.is_file():
                print(f"UYARI: belge bulunamadı, atlandı: {path}")
                continue
            docs[name] = Doc(name, path, entry.get("type", "diger"), entry.get("expected_sections"),
                             entry.get("queries", []), entry.get("facts", []))
    for folder in [corpus_dir, *(extra_dirs or [])]:
        for path in sorted(folder.iterdir()):
            if path.suffix.lower() in SUPPORTED and path.name not in docs:
                docs[path.name] = Doc(path.name, path)  # çeldirici
    return list(docs.values())
