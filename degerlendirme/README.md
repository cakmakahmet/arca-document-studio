# ARCA Değerlendirme Ortamı

LLM kullanmaz; tüm metrikler algoritmiktir ve tekrarlanabilir. `kaynak_kod/` klasörüne **yazmaz**, onu salt okunur içe aktarır. Veri/önbellek her çalıştırmada geçici klasöre gider.

## Çalıştırma
```
cd degerlendirme
.venv\Scripts\python run_eval.py --etiket taban_sentetik
.venv\Scripts\python run_eval.py --etiket degisiklik-1 --taban sonuclar\taban_sentetik.json
```
`--taban` verilirse gerileme (eşik 0,02) çıkış kodu 1 döndürür. Çıktı: `sonuclar/<etiket>.md` (okunur rapor) ve `.json`.

## Metrikler
| Ölçüt | Anlamı |
|---|---|
| R@1/3/5, MRR | Doğru parça ilk k sonuçta mı (aynı belge + kanıt ifadesi) |
| Olgu kapsamı | Altın olguların kaçı özette geçiyor |
| Cümle isabeti | Seçilen cümlelerin kaçı altın olgu içeriyor (gürültü vekili, **göreli** kıyas) |
| Kaynak birebirliği | Özet cümlesi kaynakta aynen var mı (uydurma yok) |
| Atıf doğruluğu | Alıntı, gösterilen konumdaki parçada var mı |
| Alıntı cümleyi gösterir | Alıntı, seçilen cümlenin kendisini gösteriyor mu |
| Tekrar, sıkıştırma, bölüm kapsamı | Yinelenen cümle oranı, özet/belge oranı, bölümlerin temsili |

## Genişletme
- **Yeni belge/altın set:** `corpus/gold_*.json` içine kayıt ekleyin. `"path"` verirseniz belge kopyalanmaz (özel belgeleri OneDrive'a taşımamak için bunu kullanın).
- **Çeldirici belge:** `corpus/` içine altın seti olmayan dosya koyun ya da `--ek-klasor <klasör>` verin. Arama zorlaşır.
- **Yeni mimari:** `arca_eval/retrievers.py` içinde `register("ad", fabrika)`. Arayüz dosyanın başında; farklı parçalama, kök bulma, E5, reranker aynı tabloda yan yana ölçülür.

## Depodaki düzen
- Kurulum: depo kökünde `python -m venv .venv` ve `.venv\Scripts\pip install -r backend/requirements.txt pytest httpx`; ardından `cd degerlendirme` ve `..\.venv\Scripts\python run_eval.py …`.
- `corpus/gold_gercek.json` ve `sonuclar/` **depoya girmez** (`.gitignore`): gerçek belgeler bu bilgisayardaki yollarla tanımlanır ve sonuçlar o belgelerden alıntı içerir. Başka bir makinede kendi `gold_gercek.json` dosyanızı aynı biçimde oluşturun.
- `--haric <düzenli ifade>` belgeleri dışarıda bırakır. Aynı içeriğin TXT ve DOCX sürümlerini **ayrı** ölçün (`--haric '\.docx$'`); birlikte indekslenince birbirleriyle yarışıp ilk sıra ölçümünü bozarlar.
- DOCX test belgeleri `araclar/docx_uret.py` ile sentetik TXT'lerden başlık stilli olarak üretilir.

## Sınırlar
- Sentetik altın set küçüktür ve belgeleri ben yazdım; sonuçlar gerçek belgelerden iyimserdir (orta özette olgu kapsamı sentetikte %100, gerçek makalelerde %46). Mimari kararlar gerçek belgelerle doğrulanmalıdır.
- Yer imli PDF'lerde bölüm tespiti doğru çalışıyor; TXT ve DOCX'te başlıklar bölüm olarak tanınmıyor (ölçümde görünür).
- Özet kalitesi olgu kapsamı + yapısal ölçütlerle ölçülür; akıcılık ve "okunabilirlik" için insan puanı gerekir.
