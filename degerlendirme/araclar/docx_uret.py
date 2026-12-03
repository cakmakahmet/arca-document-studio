"""Sentetik TXT belgelerinden başlık stilli DOCX sürümleri ve altın set üretir.

Başlık sayılan satırlar Word'de gerçek "Heading" stiliyle yazılır; böylece sistemin
Word başlıklarını kullanıp kullanmadığı aynı içerikte TXT ile karşılaştırılabilir.
Kullanım: .venv\\Scripts\\python araclar\\docx_uret.py
"""
import json
import re
import sys
from pathlib import Path

from docx import Document

HERE = Path(__file__).resolve().parents[1]
CORPUS = HERE / "corpus"
# Üst düzey: BÖLÜM/BİRİNCİ BÖLÜM, GÜNDEM, numaralı büyük harf başlık; alt düzey: MADDE N
LEVEL1 = re.compile(r"^(?:BÖLÜM \d+|(?:BİRİNCİ|İKİNCİ|ÜÇÜNCÜ|DÖRDÜNCÜ) BÖLÜM|GÜNDEM \d+|\d+\. [A-ZÇĞİÖŞÜ ]+$|ALINAN KARARLAR|TARAFLAR)")
LEVEL2 = re.compile(r"^(?:MADDE \d+ – [A-ZÇĞİÖŞÜ ]+)$")


def is_title(line):
    letters = [c for c in line if c.isalpha()]
    return letters and sum(c.isupper() for c in letters) > 0.8 * len(letters) and len(line) < 90


def convert(txt: Path, out: Path):
    doc = Document()
    lines = txt.read_text(encoding="utf-8").splitlines()
    first = True
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if first and is_title(line):
            doc.add_heading(line, level=0)
        elif LEVEL1.match(line):
            doc.add_heading(line, level=1)
        elif LEVEL2.match(line):
            doc.add_heading(line, level=2)
        elif line.startswith("- "):
            doc.add_paragraph(line[2:], style="List Bullet")
        else:
            doc.add_paragraph(line)
        first = False
    doc.save(out)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    gold = json.loads((CORPUS / "gold_sentetik.json").read_text(encoding="utf-8"))
    entries = []
    for entry in gold["documents"]:
        txt = CORPUS / entry["document"]
        name = txt.stem + ".docx"
        convert(txt, CORPUS / name)
        entries.append({**entry, "document": name, "type": entry["type"] + "-docx"})
        print("üretildi:", name)
    (CORPUS / "gold_docx.json").write_text(json.dumps(
        {"_aciklama": "gold_sentetik.json ile aynı sorular ve olgular; belgeler başlık stilli DOCX sürümleri (araclar/docx_uret.py).",
         "documents": entries}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("gold_docx.json yazıldı:", len(entries), "belge")


if __name__ == "__main__":
    main()
