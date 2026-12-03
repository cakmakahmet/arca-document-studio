"""Algoritmik metrikler (LLM hakem yok)."""
from __future__ import annotations

import re
from collections import Counter

from .textnorm import fold, strip_markers, words


# ---------- arama ----------
def retrieval_for_query(searcher, doc, query, k=5):
    """Sıralı sonuçlarda doğru parçanın (aynı belge + kanıt ifadesi) sırası."""
    evidence = [fold(e) for e in query["evidence"]]
    results = searcher.search(query["q"], k)
    rank = None
    for position, (source, text, _) in enumerate(results, start=1):
        if source == doc.name and any(e in fold(strip_markers(text)) for e in evidence):
            rank = position
            break
    top = results[0] if results else None
    return {"q": query["q"], "belge": doc.name, "tur": doc.type, "rank": rank,
            "ilk_kaynak": top[0] if top else None,
            "ilk_metin": (strip_markers(top[1])[:140] if top else None),
            "beklenen": query["evidence"]}


def retrieval_summary(rows):
    n = len(rows) or 1
    def at(k):
        return sum(1 for r in rows if r["rank"] and r["rank"] <= k) / n
    return {"sorgu": len(rows), "recall@1": at(1), "recall@3": at(3), "recall@5": at(5),
            "mrr": sum(1 / r["rank"] for r in rows if r["rank"]) / n}


# ---------- bağımsız anlaşılırlık ----------
_FIGURE = re.compile(r"\b(?:şekil|sekil|tablo|grafik|resim|figure|fig\.|table|chart|plot)\s*\d", re.I)
_DANGLING = re.compile(
    r"^[\"“‘«(]?(?:Bu(?:nun|nu|na|nda|ndan|nlar\w*)?|Şu\w*|O(?:nun|nu|na|nlar\w*)?|Ama|Ancak|Fakat|Çünkü|Ve|Yani|"
    r"Peki|Öte yandan|Ayrıca|Böylece|Dolayısıyla|Yine|Hatta|Üstelik|Oysa|"
    r"But|And|So|This|These|That|Those|It|They|Such|However|Therefore|Thus|Also)\b")
_WEB_JUNK = re.compile(r"https?://|www\.|©|\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\s+\d{1,2}:\d{2}\b")
_HEADING_GLUE = re.compile(r"^(?:[A-ZÇĞİÖŞÜ0-9][A-ZÇĞİÖŞÜ0-9:.\-–]*\s+){3,}[A-ZÇĞİÖŞÜa-zçğıöşü]")


# "Bu sözleşme", "This paper": belgenin kendisine gönderme, önceki cümleye bağlı değil.
_SELF_REFERENCE = re.compile(
    r"^[\"“‘«(]?(?:Bu|This)\s+(?:sözleşme|yönetmelik|kitab|kitap|makale|rapor|belge|genelge|kanun|tez|"
    r"paper|article|document|report|thesis|blog|post|book)", re.I)

# Cümlenin ortasında "Madde 1 – (1)", "GÜNDEM 2:" gibi bir bölüm/madde işareti: başlık yapışmış.
_EMBEDDED_MARKER = re.compile(r"(?<=\S\s)(?:Madde|MADDE|Bölüm|BÖLÜM|Gündem|GÜNDEM)\s+\d+\s*[–—:\-(]")


def standalone_problems(text: str) -> list[str]:
    """Cümle tek başına okunduğunda anlamsız kalma nedenleri (boşsa bağımsız)."""
    problems = []
    stripped = text.strip()
    if stripped.rstrip("\"”’»)").endswith("?"):
        problems.append("soru")
    if _FIGURE.search(stripped):
        problems.append("şekil/tablo göndermesi")
    if _DANGLING.match(stripped) and not _SELF_REFERENCE.match(stripped):
        problems.append("gönderme sözcüğüyle başlıyor")
    if _WEB_JUNK.search(stripped):
        problems.append("web/sayfa kalıntısı")
    if _HEADING_GLUE.match(stripped) or _EMBEDDED_MARKER.search(stripped):
        problems.append("başlık yapışmış")
    letters = [c for c in stripped if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) > 0.5 * len(letters):
        problems.append("büyük harf yoğun")
    if len(stripped.split()) < 6:
        problems.append("çok kısa")
    return problems


# ---------- özet ----------
def jaccard(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def summary_metrics(result, doc, full_text, chunks, budget_words):
    findings = result.get("findings", [])
    texts = [f["text"] for f in findings]
    joined = fold(" ".join(texts))
    n = len(texts)

    facts = doc.facts
    covered = [f for f in facts if any(fold(v) in joined for v in f["any"])]
    missed = [f["id"] for f in facts if f not in covered]
    hit_sentences = sum(1 for t in texts if any(fold(v) in fold(t) for f in facts for v in f["any"]))

    clean_source = fold(strip_markers(full_text))
    verbatim = sum(1 for t in texts if fold(t) in clean_source)
    by_location: dict = {}
    for c in chunks:
        by_location.setdefault((c.source, c.location), []).append(fold(strip_markers(c.text)))
    cited = checked = covers = 0
    for finding in findings:
        head = fold(finding["text"])[:40]
        for ref in finding.get("references", []):
            checked += 1
            quote = fold(strip_markers(ref["quote"]))
            if any(quote[:60] in text for text in by_location.get((ref["source"], ref["location"]), [])):
                cited += 1
            if head in quote:
                covers += 1  # alıntı seçilen cümlenin kendisini gösteriyor mu

    problems = [(t, standalone_problems(t)) for t in texts]
    independent = sum(1 for _, p in problems if not p)
    reasons = Counter(r for _, p in problems for r in p)
    bad_examples = [(p[0], t[:110]) for t, p in problems if p][:4]

    sets = [set(words(t)) for t in texts]
    redundant = sum(1 for i, s in enumerate(sets) if any(jaccard(s, o) > 0.6 for j, o in enumerate(sets) if j != i))

    summary_words = sum(len(t.split()) for t in texts)
    doc_words = max(1, len(full_text.split()))
    chapters = result.get("chapters", [])
    with_findings = sum(1 for c in chapters if any(s["findings"] for s in c["subsections"]))
    detected = sum(1 for o in result.get("outline", []) if not o.get("auxiliary"))

    return {
        "olgu_kapsami": len(covered) / len(facts) if facts else None,
        "cumle_isabeti": hit_sentences / n if n else 0.0,  # gürültü vekili: göreli kıyas için
        "kaynak_birebirligi": verbatim / n if n else 0.0,
        "atif_dogrulugu": cited / checked if checked else 0.0,
        "alinti_cumleyi_gosterir": covers / checked if checked else 0.0,
        "bagimsiz_anlasilirlik": independent / n if n else 0.0,
        "anlasilirlik_nedenleri": dict(reasons),
        "ornek_anlasilmaz": bad_examples,
        "tekrar_orani": redundant / n if n else 0.0,
        "cumle_sayisi": n,
        "ozet_kelime": summary_words,
        "sikistirma": summary_words / doc_words,
        "uzunluk_uyumu": summary_words / budget_words if budget_words else None,
        "bolum_kapsami": with_findings / len(chapters) if chapters else None,
        "tespit_edilen_bolum": detected,
        "beklenen_bolum": doc.expected_sections,
        "kacan_olgular": missed,
        "ornek_gurultu": [t[:120] for t in texts if not any(fold(v) in fold(t) for f in facts for v in f["any"])][:3],
    }
