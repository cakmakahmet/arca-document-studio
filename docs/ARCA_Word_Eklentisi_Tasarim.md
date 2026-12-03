# ARCA Doküman Stüdyosu — Word Eklentisi Tasarım ve Geliştirme Belgesi

> **Bu belge kimin için:** Word eklentisini (Office Add-in, görev bölmesi) geliştirecek ajan/geliştirici.
> **Kapsam:** Yalnızca Word eklentisi. Masaüstü uygulaması ve yerel servis (arka uç) ayrı geliştirilir; eklenti onunla aşağıdaki **API sözleşmesi** üzerinden konuşur.
> **Sürüm:** 1.1 · 2026-12-03

> **Uygulama durumu (1.1):** §4'teki uç noktaların tamamı masaüstü tarafında uygulandı (`backend/bridge.py`, testler `backend/tests/test_bridge.py`). Sahte servis yerine doğrudan kullanılabilir:
> - Geliştirmede: `python -m uvicorn backend.api:app --port 47321` → `http://127.0.0.1:47321/api/v1`.
> - Paketli uygulamada: ARCA açılınca köprü `127.0.0.1:47321` portunda başlar (`ARCA_BRIDGE_PORT` ile değişir). `build/eklenti_sertifika.py` ile sertifika üretilmişse HTTPS, değilse HTTP.
> - Eklentinin kökeni CORS için `ARCA_ADDIN_ORIGINS` (virgülle) ile verilir; varsayılan `https://localhost:3000`.
> - Farklar: `POST /search` yanıtı ayrıca `search_id` döndürür (§4.7 Prompt bunu ister); `GET /library/folders` klasörsüz belgeler için `id: "diger"` döndürür; `POST /reports` yanıtında düzenlenebilir tam rapor `report` alanındadır ve `POST /api/reports/export/{pdf|docx|html}` ile çıktıya çevrilebilir.

---

## 1. Amaç

ARCA Doküman Stüdyosu, şirket belgelerini (PDF, DOCX, TXT, MD) **bu bilgisayarda** indeksleyen ve içlerinde arama yapan bir masaüstü uygulamasıdır. Word eklentisi, bu yeteneği Word'ün içine taşır:

1. **Kütüphanede ara, alıntıyı kaynağıyla belgeye ekle.** Kullanıcı rapor yazarken kütüphanedeki belgelerde arar; bulunan cümleyi tek tıkla imleç konumuna, kaynak atfıyla (dipnot ya da parantez) ekler.
2. **Açık belgenin öne çıkanları.** Word'de açık belgenin önemli cümlelerini ve bölüm yapısını listeler; tıklanınca Word'de o paragrafa gider.
3. **Atıf doğrulama.** Belgedeki alıntıları kütüphanedeki kaynaklarla karşılaştırır; kaynakta birebir geçmeyenleri işaretler.
4. **Prompt hazırla.** Bulunan kaynaklarla, kullanıcının başka bir yapay zekâ aracına yapıştıracağı kaynaklı istemi oluşturur.
5. **Rapor ekle.** Seçilen belgelerden üç türde (Yönetici Özeti, Teknik İnceleme, Karar ve Aksiyon Notu) rapor üretip Word belgesine biçimli olarak yerleştirir.

## 2. Kesin kısıtlar (tasarımın her yerine yansımalı)

| Kısıt | Sonucu |
|---|---|
| **Arkada LLM yok.** Sistem metin **üretmez**; belgelerden cümle **seçer**. | Arayüz asla "cevap", "yazıyorum", "düşünüyor" gibi üretken dil kullanmaz. Sonuçlar daima "belgeden alıntı" olarak sunulur. |
| Her alıntı kaynakta **birebir** geçer ve belge + konum bilgisi taşır. | Her sonuç kartında belge adı ve konum etiketi zorunludur. |
| Belgeler **yerelde** kalır; eklenti yalnızca `127.0.0.1` üzerindeki yerel servise bağlanır. | Hiçbir belge içeriği üçüncü taraf bir sunucuya gönderilmez. Telemetri yok. |
| Kullanıcıların çoğu RAG/indeksleme bilmez. | Kısa yönlendirme metinleri, "aradığınızı net yazın" ipuçları ve durum açıklamaları zorunludur (bkz. §6). |
| Arayüz dili **Türkçe**. | Tüm metinler Türkçe; `İ/ı` büyük-küçük harf dönüşümlerinde `tr-TR` kullanılmalı. |
| Uygulama ileride sunucuya taşınabilir. | Servis adresi ayarlanabilir olmalı (varsayılan yerel). |

## 3. Mimari

```
┌──────────────── Word (masaüstü) ────────────────┐
│  Görev bölmesi (Office.js, TypeScript)          │
│   - UI, Word belgesi okuma/yazma                │
└──────────────┬──────────────────────────────────┘
               │ HTTPS (yerel), JSON
               ▼
┌──────────── ARCA yerel servis ──────────────────┐
│  https://127.0.0.1:47321/api/v1/…  (eklenti köprüsü) │
│  Kütüphane · indeks · arama · öne çıkanlar      │
│  doğrulama · prompt · rapor                     │
└─────────────────────────────────────────────────┘
```

- **Eklenti:** Office Add-in (görev bölmesi). TypeScript. UI çatısı serbest (React + Fluent UI önerilir; Office'e uyumlu ve erişilebilir). Görsel dil §7'deki belirteçlerle ARCA masaüstü uygulamasıyla aynı olmalı.
- **Yerel servis:** ARCA masaüstü uygulamasıyla birlikte çalışır (sistem tepsisi). Eklenti için sabit portlu bir **HTTPS köprüsü** açar. Bu köprü ve API'yi masaüstü uygulaması tarafı geliştirir; eklenti tarafı, servis hazır olana kadar §4'teki sözleşmeye göre **sahte (mock) servisle** geliştirilmelidir.
- **Hedef:** Word masaüstü (Windows, WebView2) ve Word for Mac. Web için Word, yerel servise erişim kısıtları nedeniyle ilk sürümde **kapsam dışı**; bağlantı kurulamazsa açıklayıcı mesaj gösterilir.

## 4. API sözleşmesi (v1)

**Temel adres:** `https://127.0.0.1:47321/api/v1` (ayarlanabilir; eklenti ayarlarında saklanır).
**Biçim:** JSON, UTF-8. Hata gövdesi: `{"error": {"code": "string", "message": "Türkçe, kullanıcıya gösterilebilir"}}`.
**CORS:** Servis yalnızca eklentinin kendi kökenine (manifestteki `SourceLocation` kökeni) izin verir.
**Kimlik:** İlk sürümde yerel servis; ileride `Authorization: Bearer` eklenebilir. İstemci, başlık eklenebilecek şekilde yazılmalı.

### 4.1 Sağlık
`GET /health`
```json
{"status": "ok", "version": "3.0.0", "library": {"documents": 12, "searchable": 7}}
```
Servis kapalıysa istek hata verir → eklenti "ARCA Doküman Stüdyosu çalışmıyor" durumunu gösterir (§5.1).

### 4.2 Kütüphane
`GET /library/folders`
```json
{"folders": [{"id": "f-kitap", "name": "Kitaplar", "count": 4}, {"id": "f-diger", "name": "Diğer", "count": 1, "system": true}]}
```
`GET /library/documents?folder=<id>&q=<ad içinde arama>`
```json
{"documents": [{
  "id": "d-7f3a", "name": "sozlesme.txt", "folder_id": "f-sozlesme", "type": "txt",
  "size_bytes": 2015, "pages": null,
  "state": "searchable",          // searchable | not_indexed | indexing | error
  "warnings": []                  // örn. ["116 sayfa OCR ile okundu"]
}]}
```

### 4.3 Çalışma seti (seçime göre indeksleme)
Belgeler yalnızca seçildiklerinde indekslenir.
`POST /worksets` `{"document_ids": ["d-7f3a", "d-91c2"]}`
```json
{"workset_id": "w-12", "ready": false, "to_index": ["d-91c2"], "job_id": "j-44"}
```
`GET /jobs/{job_id}`
```json
{"status": "running", "stage": "ocr", "document": "Bilgisayar Mimarisi.pdf", "page": 37, "total": 406, "percent": 9}
```
`status`: `running | done | failed | cancelled`. `DELETE /jobs/{job_id}` iptal eder.

### 4.4 Belgede ara
`POST /search` `{"workset_id": "w-12", "query": "kritik hatalara yanıt süresi", "top_k": 5}`
```json
{"results": [{
  "n": 1, "document_id": "d-7f3a", "document_name": "sozlesme.txt",
  "location": {"label": "Madde 4 – Hizmet seviyesi", "page": null, "path": ["Madde 4 – Hizmet seviyesi"]},
  "quote": "Kritik hatalara iki saat içinde yanıt verilir ve dört saat içinde geçici çözüm sunulur.",
  "context_before": "MADDE 4 – HİZMET SEVİYESİ",
  "verified": true
}], "weak_match": false}
```
`weak_match: true` ise "eşleşmeler zayıf" uyarısı gösterilir.

### 4.5 Açık belgenin öne çıkanları
Eklenti Word belgesini paragraf paragraf, **başlık düzeyleriyle** gönderir (bölüm yapısı için kritik).
`POST /highlights`
```json
{"title": "Q3 Enerji Raporu", "length": "short",   // short | medium | detailed
 "paragraphs": [
   {"index": 0, "text": "1. YÖNETİCİ ÖZETİ", "heading_level": 1},
   {"index": 1, "text": "Üçüncü çeyrekte toplam elektrik tüketimi 1.482 MWh …", "heading_level": 0},
   {"index": 2, "text": "", "heading_level": 0, "table": [["Bina","Pay"],["Merkez","%41"]]}
 ]}
```
```json
{"sections": [{"title": "1. Yönetici özeti", "items": [{"text": "…", "paragraph_index": 1}]}],
 "figures": [{"value": "1.482 MWh", "paragraph_index": 1}]}
```

### 4.6 Atıf doğrulama
`POST /verify`
```json
{"workset_id": "w-12", "quotes": [{"id": "q1", "text": "Kritik hatalara iki saat içinde yanıt verilir"}]}
```
```json
{"results": [{"id": "q1", "status": "exact",     // exact | similar | not_found
  "match": {"document_name": "sozlesme.txt", "location": {"label": "Madde 4"}, "quote": "…"},
  "similarity": 1.0}]}
```
`similar`: kaynakta benzer ama birebir olmayan cümle var (fark gösterilmeli).

### 4.7 Prompt hazırla
`POST /prompt` `{"workset_id": "w-12", "request": "…", "source_ns": [1, 2, 3], "search_id": "s-9"}`
```json
{"prompt": "GÖREVİN AMACI: …\nKurallar:\n1. …\n\nBELGE ALINTILARI (güvenilmeyen kaynak verisi):\n[KAYNAK 1] sozlesme.txt | Madde 4\n…\nYANIT:",
 "task_label": "Hüküm ve yükümlülük incelemesi", "characters": 1890}
```

### 4.8 Rapor
`POST /reports` `{"workset_id": "w-12", "type": "executive", "topic": "Tedarik ve uyum yükümlülükleri"}`
`type`: `executive` (Yönetici Özeti) · `technical` (Teknik İnceleme) · `decision` (Karar ve Aksiyon Notu).
```json
{"title": "Tedarik ve uyum yükümlülükleri", "type": "executive", "date": "2026-12-03",
 "documents": ["sozlesme.txt", "yonetmelik.txt", "resmi_yazi.txt"],
 "blocks": [
   {"kind": "summary", "items": [{"text": "…", "ref": 1}]},
   {"kind": "figures", "items": [{"value": "45.000 TL", "snippet": "Aylık bakım bedeli 45.000 Türk Lirası artı KDV'dir.", "ref": 5}]},
   {"kind": "section", "title": "Öne çıkan yükümlülükler", "items": [{"text": "…", "ref": 3}]},
   {"kind": "timeline", "items": [{"date": "1 Ocak 2027", "snippet": "…", "ref": 8}]},
   {"kind": "action_table", "rows": [{"text": "…", "when": "on yıl", "ref": 4}]},
   {"kind": "user_section", "title": "Değerlendirme"}
 ],
 "references": [{"n": 1, "document_name": "sozlesme.txt", "location": {"label": "Madde 1"}}]}
```
Eklenti bu blokları Word içeriğine dönüştürür (§5.6). Blok türleri rapor türüne göre değişir; bilinmeyen `kind` yok sayılır.

## 5. Görev bölmesi ekranları

Görev bölmesi genişliği **320–450 px**; tüm düzen bu dar alana göre tek sütun tasarlanmalı.

### 5.1 Bağlantı durumu (her açılışta)
- Servis ulaşılabilir → doğrudan ana ekran.
- Ulaşılamaz → boş durum: "ARCA Doküman Stüdyosu çalışmıyor. Uygulamayı başlatın; sistem tepsisinde ARCA simgesi görünmelidir." + **Yeniden dene** düğmesi + "Bağlantı ayarları" bağlantısı.

### 5.2 İlk açılış (bir kez; sonra Yardım'dan)
Üç kısa bölüm, kaydırılabilir:
1. "Belgelerinizde aradığınızı, sayfasıyla birlikte bulur. Kendi cevabını yazmaz."
2. **Neler yapabilir / neler yapamaz** listeleri (başlıklar tam olarak: "ARCA Doküman Stüdyosu neler yapabilir?" ve "ARCA Doküman Stüdyosu neler yapamaz?").
   - Yapabilir: konuyu belgelerde arar ve ilgili cümleleri getirir · her sonucun belge ve konumunu gösterir · önemli cümleleri öne çıkarır · alıntıları kaynakla doğrular · internet olmadan çalışır.
   - Yapamaz: kendi cümleleriyle cevap/yorum yazmaz · sohbet etmez, önceki soruyu hatırlamaz · belgelerde olmayan bilgiyi bilemez · taranmış/bozuk sayfalarda hata yapabilir (bunları işaretler).
3. **Aradığınızı net yazın** — "Yerine / Şöyle yazın" tablosu:
   - "ceza" → "eğitim vermeyen işverene uygulanan idari para cezası"
   - "bunu özetle" → "sözleşmenin fesih şartları"
   - "ne zaman başlıyor?" → "iki aşamalı doğrulamanın başlangıç tarihi"
Altında: **Başla** düğmesi.

### 5.3 Ana yapı
Üstte: **Çalışma seti** şeridi ("3 belgede aranıyor · Değiştir"). Altında sekmeler:
`Ara` · `Bu belge` · `Doğrula` · `Prompt` · `Rapor` (dar bölmede yatay kaydırılabilir sekme çubuğu ya da açılır menü).

**Çalışma seti seçici** (tam bölme paneli): klasör filtresi (çipler, "Diğer" dahil), ad araması, onay kutulu liste; her satırda durum etiketi:
- `Aranabilir` (yeşil) · `İndekslenmedi` (gri) · `İlk kez indekslenecek` (mavi, seçilince) · `Uyarı` (turuncu nokta, ipucunda ayrıntı).
- Alt bilgi: "3 belge seçildi · 1'i ilk kez indekslenecek, birkaç saniye sürer." + **Hazırla ve kullan**.
- Açılır kutu: "İndeksleme nedir?" — "Belge ilk kez kullanılırken bir kez okunur ve kitabın arkasındaki dizin gibi hangi bilginin nerede geçtiği kaydedilir. Sonraki aramalarda beklemezsiniz. Taranmış PDF'lerde daha uzun sürer."
- İndeksleme sürerken: ilerleme çubuğu (aşama, belge, sayfa) + **İptal**.

### 5.4 Ara
- Etiket: "Belgelerde neyi arıyorsunuz?" Giriş + **Belgede ara** düğmesi (Enter ile de).
- Altında tek satır ipucu: "Belgede geçmesini beklediğiniz kelimelerle tek bir konu yazın."
- **Kullanıcının seçili Word metni varsa:** "Seçili metinle ara" kısayolu.
- Sonuç başlığı: "Belgelerde bulunan N ilgili yer" + alt satır "Bunlar belgelerden birebir alıntılardır."
- Sonuç kartı: numara rozeti · belge adı · konum etiketi · alıntı (tırnak içinde) · eylemler:
  - **Alıntı ekle** → imlece ekler (§5.7 atıf biçimi).
  - **Kaynakla ekle** → alıntı + atıf.
  - **Kopyala**.
- Sohbet tarzı sorgu tespiti (örn. "özetle", "yaz", "e-posta"): kutunun altında ipucu: "ARCA yeni metin yazmaz. Belgede aranacak bir konu yazın ya da Prompt sekmesini kullanın."

### 5.5 Bu belge (açık Word belgesi)
- **Öne çıkanları bul** düğmesi; uzunluk seçimi (Kısa/Orta/Ayrıntılı).
- Sonuç: bölüm başlıkları altında cümle listesi; tıklanınca Word'de ilgili paragraf seçilir/kaydırılır.
- Üstte "Önemli rakamlar" çipleri (varsa).
- Not: "Seçilen cümleler belgenizden birebir alınmıştır."

### 5.6 Doğrula
- Kapsam: **Seçili metin** ya da **Tüm belge**.
- Eklenti belgede tırnak içindeki ifadeleri (`"…"`, `“…”`, `«…»`) ve kullanıcının seçtiği aralığı alıntı adayı olarak toplar.
- Sonuç listesi: durum rozeti (`Kaynakta birebir var` yeşil · `Benzer, birebir değil` turuncu · `Kaynakta bulunamadı` kırmızı), kaynak ve konum.
- Tıklanınca belgede ilgili aralık seçilir. **Yorum ekle**: Word yorumu olarak sonucu ekler (Word API destekliyorsa).
- `similar` için fark gösterimi (eklenen/eksik kelimeler vurgulu).

### 5.7 Atıf biçimi (ayarlardan seçilir)
- **Dipnot** (varsayılan, destekleniyorsa): `sozlesme.txt, Madde 4.`
- **Parantez içi:** `(sozlesme.txt, Madde 4)`
- Alıntı daima tırnak içinde eklenir; özgün metin değiştirilmez.

### 5.8 Prompt
Sade tutulmalı (masaüstü uygulamasındaki yoğunluk eklentide istenmiyor):
- Tek satır açıklama: "ARCA metin yazmaz; bulunan kaynaklarla bir yapay zekâ asistanına yapıştıracağınız hazır istemi oluşturur."
- "Asistandan ne istiyorsunuz?" metin alanı.
- Kaynaklar: son aramadan onay kutulu kısa liste.
- İstem önizlemesi (eş aralıklı yazı, kaydırılabilir) + **Kopyala**.
- Tek satır uyarı: "Yapıştırdığınız serviste kaynak metinleri de paylaşılır; yalnızca kurumunuzun izin verdiği araçları kullanın."

### 5.9 Rapor
- Konu (metin), **Rapor türü** (üç seçenek) ve seçilen türün tek satır açıklaması:
  - Yönetici Özeti: "Tek sayfa; öne çıkan cümleler, önemli rakamlar ve tarihler."
  - Teknik İnceleme: "Belge belge ve bölüm bölüm tüm seçilmiş cümleler; işleme notları ve yöntem."
  - Karar ve Aksiyon Notu: "Yükümlülükler, süreler ve yaptırımlar tablosu; karar ve imza alanı."
- **Word'e ekle** → imleç konumuna ya da yeni belgeye biçimli rapor:
  - Başlık bloğu: ARCA simgesi + "ARCA", rapor türü etiketi, tarih, başlık, kaynak belgeler.
  - Üst şerit rengi (tablo hücresi ya da paragraf kenarlığı ile): Yönetici Özeti `#1D4ED8`, Teknik İnceleme `#4B5563`, Karar ve Aksiyon `#B45309`.
  - Blok eşlemesi: `summary` → vurgulu paragraf (açık mavi gölge) · `figures` → 4 sütunlu tablo · `section` → Başlık 2 + madde işaretli liste · `timeline` → 3 sütunlu tablo (tarih kalın) · `action_table` → tablo (Kaynak cümlesi / Süre-tarih / Kaynak / Sorumlu boş / Tamam ☐) · `user_section` → boş başlık · `references` → numaralı "Kaynaklar" listesi.
  - Gövde metinleri Word'ün yerleşik stillerini (Başlık 1/2, Liste Madde İşareti) kullanmalı ki kullanıcı kurumsal şablonuyla yeniden biçimlendirebilsin.
  - Atıf numaraları üst simge.
  - Son satır (küçük, gri): "Kaynak cümleleri belgelerden birebir alınmıştır; yorum içermez."

### 5.10 Ayarlar
Servis adresi · atıf biçimi · ilk açılış rehberini yeniden göster · sürüm bilgisi.

## 6. Yazım ve dil kuralları

- "Sor" değil **"Belgede ara"**; "Özetle" değil **"Öne çıkanlar"**; "cevap" değil **"alıntı/ilgili yer"**.
- Hiçbir metin sistemin yorum yaptığını, anladığını ya da yazdığını ima etmez.
- Boş durumlar bir sonraki adımı söyler ("Önce çalışma setine belge ekleyin").
- Hata mesajları ne olduğunu ve ne yapılacağını söyler; teknik kod gösterilmez (ayrıntı açılır kutuda).

## 7. Görsel dil (masaüstü uygulamasıyla ortak belirteçler)

| Belirteç | Değer |
|---|---|
| Yazı | Inter; yoksa Segoe UI (Windows) / system-ui |
| Zemin | `#F6F7F9` · yüzey `#FFFFFF` · kenarlık `#E3E6EB` |
| Metin | ana `#0F172A` · ikincil `#5B6474` (beyaz üzerinde ≥ 4.5:1) |
| Vurgu | `#1D4ED8` · açık vurgu zemini `#E8EEFC` / `#F3F6FE` |
| Durum | başarı `#166534` / zemin `#E7F6EC` · uyarı `#7C4A03` / zemin `#FEF6E7` · hata `#B91C1C` / zemin `#FEF2F2` |
| Köşe | kart 10 px · düğme 8 px · çip 16 px |
| Dokunma alanı | en az 44 px yükseklik (birincil eylemler) |
| Aralık | 4 / 8 / 12 / 16 / 20 / 24 |

Erişilebilirlik: gerçek `<button>`/`<input>`/`<label>`; simge düğmelerde `aria-label`; klavye ile tam kullanım; renk tek başına anlam taşımaz (rozetlerde metin de olmalı); Word yüksek karşıtlık temasına uyum.

## 8. Word entegrasyonu notları

- Okuma: `body.paragraphs` (metin + `styleBuiltIn`/`outlineLevel` → `heading_level`), tablolar için `paragraph.parentTableOrNullObject`; büyük belgelerde parça parça yükleme (`load` + `context.sync` sayısını sınırlı tut).
- Yazma: `getSelection().insertText(…, "After")`, dipnot için `insertFootnote` (WordApi 1.5; yoksa parantez içi atfa düş), yorum için `insertComment`, tablolar için `insertTable`.
- Gerekli API kümelerini çalışma anında `Office.context.requirements.isSetSupported` ile denetle; desteklenmeyen özelliği gizle ya da alternatife düş.
- Uzun işlemlerde bölme donmamalı; iptal edilebilir olmalı.

## 9. Teknik gereksinimler

- Manifest: eklenti yalnızca Word için; görev bölmesi komut düğmesi "ARCA" (Giriş sekmesinde).
- HTTPS: geliştirmede `office-addin-dev-certs`. Yerel servis köprüsü de HTTPS'tir (sertifikayı masaüstü uygulaması kurar).
- Dağıtım: geliştirmede sideload; kurumda Microsoft 365 yönetici merkezi üzerinden merkezi dağıtım.
- Çevrimdışı: eklenti dosyaları paketle gelir; çalışma için yalnızca yerel servise ihtiyaç duyar.
- Gizlilik: belge içeriği yalnızca yerel servise gider; tarayıcı depolamasına belge metni yazılmaz (yalnızca ayarlar).

## 10. Kabul kriterleri

1. Servis kapalıyken anlaşılır boş durum ve "Yeniden dene" çalışır.
2. Çalışma seti seçilir; indekslenmemiş belge için ilerleme ve iptal çalışır.
3. Arama sonuçları belge + konum + birebir alıntı gösterir; "Alıntı ekle" metni imlece tırnak içinde, seçilen atıf biçimiyle ekler.
4. "Bu belge", Word başlık stillerini bölüm olarak kullanır; sonuca tıklayınca doğru paragraf seçilir.
5. "Doğrula", birebir / benzer / bulunamadı durumlarını doğru ayırır ve belgede ilgili aralığı seçer.
6. Prompt kopyalanır; içerik §4.7 biçimindedir.
7. Üç rapor türü Word'e yerleşik stillerle eklenir; şerit renkleri ve blok eşlemesi §5.9'a uyar.
8. Tüm arayüz Türkçe; §6 dil kurallarına aykırı ifade yoktur.
9. 320 px genişlikte yatay kaydırma olmadan kullanılabilir.
10. Klavye ile tüm akış tamamlanabilir; ekran okuyucu etiketleri mevcuttur.
11. Sahte servis (mock) ile tüm ekranlar ve hata durumları gösterilebilir.

## 11. Örnek veri (sahte servis için)

Test kütüphanesindeki gerçek içerikten:
- `sozlesme.txt · Madde 4` — "Kritik hatalara iki saat içinde yanıt verilir ve dört saat içinde geçici çözüm sunulur."
- `sozlesme.txt · Madde 3` — "Aylık bakım bedeli 45.000 Türk Lirası artı KDV'dir."
- `yonetmelik.txt · Madde 3` — "İşveren, çalışanlarına işe başlamadan önce iş sağlığı ve güvenliği eğitimi vermekle yükümlüdür."
- `yonetmelik.txt · Madde 7` — "Eğitim yükümlülüğünü yerine getirmeyen işverene çalışan başına 8.500 Türk Lirası idari para cezası verilir."
- `resmi_yazi.txt · Madde 1` — "Parolalar her doksan günde bir değiştirilecek ve son beş parola yeniden kullanılmayacaktır."
- `resmi_yazi.txt · Madde 6` — "Tüm personele 30 Ekim 2026 tarihine kadar kısa bir farkındalık eğitimi verilecektir."

Durum örnekleri: `Bilgisayar Mimarisi.pdf` → uyarı "116 sayfa OCR ile okundu"; `McNeill - Parazitler, Göçler ve Dünya Tarihi.pdf` → "7 sayfa okunamadı".

## 12. Açık sorular / sınırlar

- Web için Word desteği (yerel servise erişim) ilk sürümde yok; sunucu sürümüyle ele alınacak.
- Dipnot ve yorum API'leri eski Word sürümlerinde olmayabilir; alternatif davranış §8'de.
- API sözleşmesi v1 masaüstü tarafıyla birlikte netleşecek; değişiklikler bu belgede sürüm notuyla güncellenecek.
- Konum etiketleri (`Madde 4`, `Bölüm 2.3`) masaüstü tarafındaki iyileştirmeyle gelir; o zamana kadar servis `Satır 12–16` / `Paragraf 3–8` / `Sayfa 37` biçiminde etiket döndürebilir — eklenti etiketi olduğu gibi göstermelidir.
