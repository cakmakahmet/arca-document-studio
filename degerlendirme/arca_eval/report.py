"""Sonuçlardan Markdown rapor ve taban çizgisi karşılaştırması."""
from __future__ import annotations

import statistics

MEASURES = ["olgu_kapsami", "cumle_isabeti", "kaynak_birebirligi", "atif_dogrulugu", "alinti_cumleyi_gosterir",
            "bagimsiz_anlasilirlik", "tekrar_orani", "sikistirma", "bolum_kapsami"]
HIGHER_IS_BETTER = {"olgu_kapsami", "cumle_isabeti", "kaynak_birebirligi", "atif_dogrulugu",
                    "alinti_cumleyi_gosterir", "bagimsiz_anlasilirlik", "bolum_kapsami"}


def pct(x):
    return "-" if x is None else f"{x * 100:.0f}%"


def mean(values):
    values = [v for v in values if v is not None]
    return statistics.fmean(values) if values else None


def summary_means(results, length, tur=None):
    rows = [m for per in results["ozet"].values() for l, m in per.items()
            if l == length and "hata" not in m and (tur is None or m["tur"] == tur)]
    return {key: mean(r.get(key) for r in rows) for key in MEASURES}, len(rows)


def headline(results):
    """Karşılaştırma için tek satırlık sayılar."""
    base = results["arama"].get(next(iter(results["arama"])))
    out = {"arama_recall@5": base["recall@5"], "arama_mrr": base["mrr"]}
    for length in ("short", "medium", "detailed"):
        means, n = summary_means(results, length)
        if n:
            for key in ("olgu_kapsami", "atif_dogrulugu", "alinti_cumleyi_gosterir", "bagimsiz_anlasilirlik",
                        "kaynak_birebirligi", "tekrar_orani"):
                out[f"ozet_{length}_{key}"] = means[key]
    return out


def markdown(results):
    L = []
    add = L.append
    add(f"# ARCA Değerlendirme Raporu — {results['etiket']}")
    add(f"_{results['zaman']} · özetleyici: {results['ozetleyici_surumu']} · "
        f"{results['altin_belge']} altın belge, {results['celdirici']} çeldirici_\n")

    add("## 1. Arama doğruluğu\n")
    add("| Mimari | Sorgu | R@1 | R@3 | R@5 | MRR | Sorgu ms | İndeks sn |")
    add("|---|---|---|---|---|---|---|---|")
    for name, r in results["arama"].items():
        add(f"| {name} | {r['sorgu']} | {pct(r['recall@1'])} | {pct(r['recall@3'])} | {pct(r['recall@5'])} | "
            f"{r['mrr']:.3f} | {r['sorgu_ms_medyan']:.1f} | {r['indeks_sn']:.1f} |")
    first = next(iter(results["arama"].values()))
    add("\n**Belge türüne göre (mevcut mimari)**\n")
    add("| Tür | Sorgu | R@1 | R@5 | MRR |")
    add("|---|---|---|---|---|")
    for tur, r in first["tur"].items():
        add(f"| {tur} | {r['sorgu']} | {pct(r['recall@1'])} | {pct(r['recall@5'])} | {r['mrr']:.3f} |")

    add("\n## 2. Özet kalitesi\n")
    add("| Uzunluk | Olgu kapsamı | Cümle isabeti* | Kaynak birebirliği | Atıf doğruluğu | Alıntı cümleyi gösterir | Bağımsız anlaşılırlık | Tekrar | Sıkıştırma | Bölüm kapsamı |")
    add("|---|---|---|---|---|---|---|---|---|---|")
    for length in ("short", "medium", "detailed", "comprehensive"):
        means, n = summary_means(results, length)
        if n:
            add(f"| {length} (n={n}) | " + " | ".join(pct(means[k]) for k in MEASURES) + " |")
    add("\n*Cümle isabeti: seçilen cümlelerin kaçı altın olgu içeriyor. Altın set tam olmadığı için "
        "mutlak değil, **sürümler arası göreli** kıyas içindir.\n")

    add("**Belge türüne göre (medium)**\n")
    add("| Tür | Olgu kapsamı | Cümle isabeti | Bağımsız anlaşılırlık | Tekrar | Bölüm kapsamı |")
    add("|---|---|---|---|---|---|")
    types = sorted({m["tur"] for per in results["ozet"].values() for m in per.values()})
    for tur in types:
        means, n = summary_means(results, "medium", tur)
        if n:
            add(f"| {tur} | {pct(means['olgu_kapsami'])} | {pct(means['cumle_isabeti'])} | "
                f"{pct(means['bagimsiz_anlasilirlik'])} | {pct(means['tekrar_orani'])} | {pct(means['bolum_kapsami'])} |")

    add("\n**Yapı tespiti (bölüm sayısı)**\n")
    add("| Belge | Beklenen | Tespit edilen |")
    add("|---|---|---|")
    for name, per in results["ozet"].items():
        m = per.get("medium", {})
        if "hata" not in m:
            expected = m.get("beklenen_bolum")
            flag = "" if expected is None or expected == m.get("tespit_edilen_bolum") else " ⚠"
            add(f"| {name} | {expected if expected is not None else '-'} | {m.get('tespit_edilen_bolum')}{flag} |")

    add("\n## 3. Zayıf noktalar\n")
    add("### Arama: ilk 3'te bulunamayan sorgular (mevcut mimari)\n")
    bad = first["basarisiz"]
    if not bad:
        add("Yok.")
    for r in bad:
        add(f"- **{r['q']}** ({r['belge']}, sıra: {r['rank'] or 'yok'}) → ilk sonuç: {r['ilk_kaynak']}: "
            f"“{r['ilk_metin']}”")
    add("\n### Özet: kaçan olgular (medium)\n")
    any_missed = False
    for name, per in results["ozet"].items():
        m = per.get("medium", {})
        if m.get("hata"):
            add(f"- **{name}**: ÖZETLEYİCİ HATASI — {m['hata']}")
            any_missed = True
        elif m.get("kacan_olgular"):
            any_missed = True
            add(f"- **{name}**: {', '.join(m['kacan_olgular'])}")
    if not any_missed:
        add("Yok.")
    add("\n### Özet: tek başına anlaşılmayan cümleler (medium)\n")
    from collections import Counter
    total = Counter()
    for per in results["ozet"].values():
        total.update(per.get("medium", {}).get("anlasilirlik_nedenleri", {}))
    add("Nedenler (cümle sayısı): " + (", ".join(f"{k} {v}" for k, v in total.most_common()) or "yok") + "\n")
    for name, per in results["ozet"].items():
        for reason, sample in per.get("medium", {}).get("ornek_anlasilmaz", []):
            add(f"- {name} [{reason}]: “{sample}”")
    add("\n### Özet: olgu içermeyen örnek cümleler (medium)\n")
    for name, per in results["ozet"].items():
        for sample in per.get("medium", {}).get("ornek_gurultu", []):
            add(f"- {name}: “{sample}”")
    return "\n".join(L) + "\n"


def compare(new, old, tolerance=0.02):
    """(satırlar, gerileme_var_mı)"""
    a, b = headline(new), headline(old)
    lines, regressed = [], False
    for key in sorted(set(a) & set(b)):
        delta = a[key] - b[key]
        better = delta >= 0 if any(h in key for h in HIGHER_IS_BETTER) or key.startswith("arama") else delta <= 0
        bad = (not better) and abs(delta) > tolerance
        regressed |= bad
        lines.append((key, b[key], a[key], delta, "GERİLEME" if bad else ("iyi" if abs(delta) > tolerance else "aynı")))
    return lines, regressed
