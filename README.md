# ARCA Doküman Stüdyosu — Yapay Zekâlı Windows Sürümü

## İndir ve çalıştır

[Windows x64 uygulamasını indir](https://github.com/cakmakahmet/arca-document-studio/releases/download/v3.0.0/ARCA_Document_Studio_AI_Windows_x64.zip)

1. ZIP dosyasının tamamını bir klasöre çıkarın.
2. `ARCA_Document_Studio_AI/ARCA_Document_Studio.exe` dosyasını çift tıklayın.
3. Belgelerinizi Kütüphane ekranından ekleyin; Analiz ekranında arayın.
4. Yapay zekâ cevabı için **Ayarlar → Anahtar al ve ekle** yolundan kendi Groq veya Gemini anahtarınızı ekleyin.

Python, Node.js ve Tesseract kurulumu gerekmez. `_internal` klasörünü EXE'nin yanında tutun. Uygulama yerel tarayıcıda açılır; sistem tepsisindeki ARCA menüsünden kapatılır. Depo özel olduğu için indirmek için depo erişimi olan GitHub hesabıyla giriş yapmanız gerekir.

Bu sürümde **yerel üretken model bulunmaz**. Arama ve OCR bilgisayarda çalışır. Soru sor özelliği internet üzerinden Groq/Gemini kullanır; sağlayıcı yanıt veremezse kaynak alıntıları gösterilir. Paket ortak API anahtarı içermez. Soru ve yaklaşık en fazla 6.000 karakter alıntı buluta gönderilir; belgenin tamamı gönderilmez. Ücretsiz katmanda sağlayıcı gönderilen içeriği ürün geliştirmede kullanabilir.

Cevaplardaki dayanak işaretleri otomatik bir kontroldür; kesin doğruluk garantisi değildir. Gerçek sağlayıcı çağrısı ve temiz Windows kurulumu henüz doğrulanmadı. Angular derlemesi, 78 sunucu testi ve paketli EXE duman testleri geçti. E5 modeli dahil değildir; arama sözcüksel motoru kullanır. LLM'siz sürümün veri klasörü ve paketi ayrıdır.

SHA256 dosyası Release ekinde yer alır. Paket içindeki `BENIOKU.txt` ve `ANAHTAR_REHBERI.txt` kullanım adımlarını içerir.

---

Aşağıdaki eski geliştirme notlarında yer alan Qwen/yerel üretken model adımları bu bulut AI sürümüne uygulanmaz. Bu sürümü derlemek için `frontend` altında `npm ci` ve `npm run build`, ardından Python ortamında `python -m pytest backend/tests -q`, `python -m PyInstaller --noconfirm build/ARCA_Document_Studio.spec` ve `python build/package_windows.py` kullanılır. OCR varlıkları `build/prepare_ocr.py` ile hazırlanır. Ortak anahtar dosyası `arca-model.json` isteğe bağlıdır ve depoya eklenmez.

# ARCA Doküman Stüdyosu

> **Bu dal (`yapay-zeka`) yapay zekâlı sürümdür.** Durum ve sıradaki işler: [YAPAY_ZEKA_DEVAM.md](YAPAY_ZEKA_DEVAM.md). LLM'siz sürüm `main` dalındadır.

## v3 (güncel) — LLM'siz, yerel

Belgeleri bu bilgisayarda saklar, seçilenleri indeksler ve içlerinde arama yapar. **Metin üretmez**; sonuçlar belgelerden birebir alıntıdır ve konumunu (belge, sayfa/madde) taşır.

- **Arayüz:** Genel Bakış (kütüphane istatistikleri), Kütüphane (klasörler, raf/liste, sürükle-bırak), Analiz (Belgede ara · Öne çıkanlar · Rapor · Prompt hazırla), Yardım/ilk açılış rehberi.
- **Kütüphane:** `%LOCALAPPDATA%\ARCA\DocumentStudio-NoLLM\library\` (indeks önbelleğinden ayrı). Yalnızca analiz için seçilen belgeler indekslenir.
- **Raporlar:** Yönetici Özeti / Teknik İnceleme / Karar ve Aksiyon Notu; PDF, Word (.docx), HTML.
- **Word girdisi:** başlık stilleri bölüm yapısına, tablolar yerinde; TXT/DOCX'te BÖLÜM/MADDE/GÜNDEM başlıkları bölüm olur.
- **Eklenti köprüsü:** `127.0.0.1:47321/api/v1` — sözleşme `docs/ARCA_Word_Eklentisi_Tasarim.md`.
- **Ölçüm:** `degerlendirme/` (LLM hakemi yok; `run_eval.py --taban` ile gerileme kontrolü).

**Geliştirme:** `python -m venv .venv` → `.venv\Scripts\pip install -r backend/requirements.txt pytest httpx` → `.venv\Scripts\python -m pytest backend/tests`. Arayüz: `cd frontend && npm ci && npx ng build`. Çalıştırma: `.venv\Scripts\python -m uvicorn backend.api:app --port 8765`.

**Paket:** `.venv\Scripts\pip install pyinstaller pystray` → `npx ng build` → `.venv\Scripts\python -m PyInstaller --noconfirm --distpath dist --workpath build/pyinstaller-work build/ARCA_Document_Studio.spec` → duman testi `build/smoke_v3.py`. E5 modeli (`embedding-assets/model.onnx`) depoda yok; paket sözcüksel aramayla çalışır ve derleme bunu uyarı olarak yazar.

---

## Geçmiş sürüm notları (v1/v2; güncel değildir)

Angular 20 + PrimeNG 20 Aura arayüzü, ARCA logosu ve mavi tema korunmuştur. FastAPI motoru PDF/DOCX/TXT/MD belgelerini yerel OCR ile okuyup kalıcı indeksler ve kaynaklı arama yapar. Qwen3 4B Q4_K_M, bu kaynaklar üzerinde Türkçe yanıt, özet ve rapor üretir. Harici AI API'si kullanılmaz.

## Son kullanıcı

Windows 10/11 x64 dağıtımı `dist/ARCA_Document_Studio_Windows_x64.zip` içindedir. ZIP'in tamamını çıkarıp `ARCA_Document_Studio/ARCA_Document_Studio.exe` dosyasını açın; `_internal` klasörü aynı yerde kalmalıdır. Kaynak klasörünün kökündeki eski EXE bu paket değildir.

13 Ekim 2026 yerel dağıtımı: ZIP 2.676.856.188 bayt, SHA256 `a6c6e51b1395c73e0e45a563270552063bc8de44a3b863ecc7f0b40b6d1c90de`. Paketlenmiş EXE ile OCR, indeksleme, kaynak arama ve kısa Türkçe Qwen yanıtı doğrulandı. Temiz Windows 10/11 kurulumunda ayrıca kabul testi yapılmadı. Model işlemleri sırasında yalnızca model süreci 4,67–5,04 GB RAM kullandı; işletim sistemi ve diğer uygulamalar için alan bırakmak üzere 16 GB RAM önerilir. `dist/ARCA_Document_Studio` klasörü önceki çalışan sürüme ait olabilir; güncel dağıtım için ZIP'i kullanın.

EXE'ye çift tıklayın. Uygulama, yalnızca `127.0.0.1` üzerinde boş bir portta tek FastAPI servisi başlatır; servis hazır olduğunda varsayılan tarayıcıda Angular arayüzünü açar. Sistem tepsisindeki ARCA simgesinden **Uygulamayı Aç** veya **Kapat** seçilir. Tarayıcı sekmesini kapatmak uygulamadan çıkmaz.

Python, Node.js, Tesseract, Ollama, LM Studio veya llama.cpp kurulumu ve internet bağlantısı son kullanıcıda gerekmez: Python çalışma zamanı, arayüz, OCR ve Qwen3 4B GGUF + CPU motoru paket içindedir. Loglar `%LOCALAPPDATA%\ARCA\DocumentStudio\app.log` konumundadır.

## Kullanım ve sınırlar

1. En fazla 20 PDF, DOCX, TXT veya MD seçin (dosya başına 500 MB, toplam 1 GB).
2. Belgeleri indeksleyin. OCR uyarılarını ve başarısız belgeleri kontrol edin.
3. Belge Arama'da ilgili kaynakları bulun; belge ve sayfa/paragraf atıflarını inceleyin.
4. Yapay Zekâ Asistanı'nda belgelerden kaynaklı yanıt alın veya Genel Sohbet'i kullanın. Belge Özetleme ve Rapor Oluşturucu da indekslenmiş kaynaklarla çalışır.

Metinler SQLite içinde, TF-IDF matrisleri bellek eşlemeli dosyalarda `%LOCALAPPDATA%/ARCA/DocumentStudio/data` altında kalıcı tutulur. Aynı isim ve içerikteki belgeler yeniden OCR işlemine girmez. Son seçim açılışta geri yüklenir; yeniden indeksleme yapılmaz. Temizle yalnızca çalışma seçimini kapatır, belge önbelleğini silmez. Önbelleği kaldırmak için uygulama kapalıyken yalnızca bu `data` klasörünü silin (diğer ARCA dosyalarını silmeyin). Testlerde `ARCA_DATA_DIR` ile ayrı konum kullanılır.

Yerel Tesseract 5.4, `tur+eng` ile taranmış PDF metnini tanır. Normal metin katmanlı sayfalar OCR'ye girmez. Karma sayfalarda büyük görsellerin metinle kaplanıp kaplanmadığına bakılır; mevcut aranabilir taramalarda yeniden OCR'den kaçınılır. Bu bir geometrik sezgiseldir; sıra dışı sayfa düzenlerinde eksik veya gereksiz OCR olabilir. Sayfa numaraları korunur. OCR düşük kaliteli taramalarda, el yazısında ve karmaşık tablolarda hata yapabilir; %100 doğruluk garantisi yoktur. DOCX için sayfa yerine paragraf konumu kullanılır.

## V2 özet, rapor ve performans

Belge Özetleme, indekslenmiş parçaların tümünü bölümler halinde yerel modelle işler ve uzun belgelerde aşamalı olarak birleştirir. Kısa/orta/ayrıntılı seçenekleri, kaynak konumları, birebir kanıt ve sayı denetimi bulunur. Denetim, anlamın kesin doğruluğunu veya mevzuatın güncelliğini garanti etmez. Okunamayan sayfalar özet kapsamına girmez.

### Bölüm bazlı genel özet

“Kitabın genel özeti”, “belgenin tamamını özetle”, “bölüm bölüm özetle” gibi istekler tek sorguya en çok benzeyen parçalarla yanıtlanmaz. `backend/coverage.py` belge yapısını sırasıyla PDF yer imlerinden, İçindekiler sayfasından (basılı sayfa numarası ile PDF sayfası arasındaki kayma sayfa üst/alt satırlarındaki numaralardan hesaplanır), tekrarlanan sayfa üst/alt başlıklarından, “BÖLÜM n / Chapter n / #” başlıklarından veya bunlar yoksa eşit sayfa aralıklarından çıkarır. Notlar, Sözlük, Dizin, Kaynakça, Teşekkür gibi yardımcı bölümler ve künye/içindekiler sayfaları özet dışında tutulur. Her içerik bölümünden en az bir, büyük bölümlerden daha fazla parça, bölüm içine yayılarak seçilir; temsil gücü indeksin mevcut E5 vektörleriyle (E5 yoksa TF-IDF) ölçülür. BM25/E5 arama sırası değişmez. Prompt Oluşturucu bu modu istekten otomatik tanır veya “Belgenin tamamını kapsa” seçeneğiyle zorlanır; prompt, belge yapısını ve her bölümün alıntılarını ayrı başlıklarla verir. Belge Özetleme de cümleleri aynı bölüm kotalarıyla seçer. Görev şablonu kelime sınırıyla seçilir; “farklı” gibi kelimeler artık karşılaştırma görevi açmaz.

### Kapsamlı özet ve Hibrit Özet Paketi

Belge Özetleme yapay zekâ kullanmaz; belgenin kendi cümlelerini seçer. Bölüm metni sayfa üst/alt başlıklarından, parça örtüşmelerinden ve satır sonunda bölünmüş kelimelerden arındırılarak yeniden kurulur; kitabın kendi alt başlıkları bulunur. Her bölüm ve alt başlıktan, o kısmı en iyi temsil eden cümleler okuma sırasıyla seçilir. Anekdot, soru, geçiş cümleleri ile şekil/kutu yazısıyla karışmış cümleler geri planda kalır. Çıktıda ana fikirler, belge ve bölüm anahtar kavramları, bölüm/alt başlık düzeninde kaynaklı cümleler yer alır. "Kapsamlı" uzunluk yaklaşık 3.200 kelimedir.

Hibrit Özet Paketi, harici bir yapay zekâya kullanıcının kendisinin yapıştıracağı hazır promptlar üretir; uygulama hiçbir yere metin göndermez. "Tek prompt" seçeneği belge yapısını, kapsamlı özetin kaynak cümlelerini ve bölüm içine yayılmış ek metin parçalarını seçilen boyuta (30 / 60 / 150 bin karakter) sığdırır. "Bölüm bölüm paket" her bölümün temizlenmiş tam metnini ayrı promptlarda verir ve bölüm özetlerini birleştiren son bir prompt ekler. Promptlar dışarıya yapıştırıldığında belge metni o servise aktarılır; gizli belgelerde kurum kurallarına uyulmalıdır.

Metin çıkarma artık yumuşak tireyle bölünmüş kelimeleri birleştirir. Bu nedenle daha önce indekslenmiş bir dosya yeniden yüklendiğinde bir kez yeniden işlenir (taranmış belgelerde OCR tekrarlanır).

Rapor Oluşturucu üç şablon sunar. Yerel model kaynaklı rapor bölümleri hazırlar; başlıklar ve metinler düzenlenebilir, kullanıcı değerlendirmeleri ayrı işaretlenir. Boş alanlar çıktıya alınmaz. Önizleme ve PDF aynı rapor verisinden üretilir. PDF mevcut PyMuPDF ile üretilir.

Tek ağır işlem çalışır. Yükleme parça parça diske yazılır; PDF sayfaları sırayla işlenir. Büyük yükleme sürerken önceki indeks aranabilir. OCR, indeksleme ve model işleri için ilerleme ve iptal vardır. Model gerektiğinde yüklenir, boşta bekleme sonrasında kapatılır. Varsayılan CPU ayarları 4096 context ve işlemciye göre en fazla 4 iş parçacığıdır; gelişmiş ayarlar yalnızca ortam değişkenleriyle değiştirilebilir. Gerçek kısa Türkçe inference testinde model sürecinin en yüksek bellek kullanımı 4,67 GB, soğuk başlatma dahil süre 16,6 saniyeydi; daha uzun gerçek özet testinde 5,04 GB ve 398 saniye ölçüldü. Diğer uygulama ve işletim sistemi belleği bu değerlere dahil değildir.

Varsayılan model Qwen3 4B olarak kalır. Geliştirme karşılaştırması için `ARCA_LLM_VARIANT=0.6b` ve `ARCA_LLM_MODEL_PATH=<yerel Qwen3-0.6B-Q4_K_M.gguf dosyası>` ayarlanabilir. Bu seçenek yalnızca resmî SHA256 değerine uyan yerel dosyayı kabul eder; model otomatik indirilmez. Mevcut Windows dağıtımı 0.6B dosyasını içermez ve bu karşılaştırma kapsamında yeniden paketlenmedi.

Yükleme boyutu işlenebilir metin miktarıyla aynı değildir: seçim başına 24 milyon çıkarılmış karakter / 24.000 parça sınırı vardır. DOCX açılmış XML toplamı 100 MB, TXT/MD dosyası 24 MB ile sınırlıdır. DOCX XML ayrıştırma ve ilk TF-IDF oluşturma hâlâ RAM kullanır; her donanımda sabit bellek üst sınırı garanti edilmez. Büyük yüklemelerde multipart geçici dosyaları ve işleme dosyaları birlikte yaklaşık iki kat dosya boyutu kadar disk, ayrıca indeks/OCR alanı gerektirebilir. Kaynak dosyalar kalıcı kopyalanmaz; çıkarılan metin ve indeks saklanır. Önbellek için otomatik disk kotası yoktur.

## Geliştirme ve Windows build

Derleme bilgisayarında Python 3.12 x64, Node.js 22 LTS/npm ve Tesseract gerekir. Tesseract varsayılan yolu `C:\Program Files\Tesseract-OCR`; farklı kurulum için `TESSERACT_BUILD_DIR` ortam değişkenini ayarlayın. `ocr-assets/tessdata` altında `tur.traineddata`, `eng.traineddata`, `osd.traineddata` bulunmalıdır.

```powershell
py -3.12 -m venv .build-venv
.\.build-venv\Scripts\python.exe -m pip install -r backend/requirements.txt pytest httpx "pyinstaller>=6.10,<7"
.\.build-venv\Scripts\python.exe build/prepare_ocr.py
# Qwen3 4B GGUF ve resmî llama.cpp Windows CPU ZIP'ini derleme aşamasında doğrular/kopyalar.
.\.build-venv\Scripts\python.exe build/prepare_llm.py --offline --model <Qwen3-4B-Q4_K_M.gguf-yolu> --runtime-archive <llama-cpu-zip-yolu>
# Frontend değiştiyse frontend klasöründe npm ci ve npm run build.
.\.build-venv\Scripts\python.exe -m pytest backend/tests/test_ocr.py -q
.\.build-venv\Scripts\python.exe build/make_icon.py
.\.build-venv\Scripts\python.exe -m PyInstaller --noconfirm --clean build/ARCA_Document_Studio.spec
.\.build-venv\Scripts\python.exe build/package_windows.py --smoke
```

Tam akış `build\build_exe_windows.bat`; başarılı mevcut Angular çıktısını yeniden kullanmak için `build\build_exe_windows.bat --reuse-web`. Güncelliğinden emin olmadığınız frontend çıktısını yeniden kullanmayın.

`prepare_ocr.py`, Tesseract EXE'sini ve kurulum yanındaki DLL'leri `ocr-assets/runtime` altına kopyalar. Dil modelleri dahil dosyaların SHA256 manifestini oluşturur, dil listesini kontrol eder ve gerçek OCR çalıştırır. PyInstaller bu dizini onedir _internal klasörüne alır. Çalışma zamanında yalnızca paket içindeki mutlak yollar kullanılır; PATH veya kurulu Tesseract aranmaz. OCR işlemleri konsol açmadan, 90 saniye sayfa zaman aşımıyla çalışır. Kullanıcının belgeleri Tesseract'a bellekte PNG olarak aktarılır.

`smoke_exe.py` gerçek EXE'yi sınırlı PATH ile başlatır; web/API/logo, yükleme, gerçek OCR, kaynak arama ve kapanışı kontrol eder. `build/smoke-*/result.json` raporu üretir. Temiz Windows 10/11 sanal makine testi ayrıca gereklidir.

Geliştirmede `python -m uvicorn backend.api:app --host 127.0.0.1 --port 8000` ve frontend klasöründe `npm start` kullanılabilir. Bu iki-terminal biçimi son kullanıcı EXE kullanımından ayrıdır.

Paketleyici güncel Angular çıktısı gerektirir. `package_windows.py`, EXE/_internal için SHA256 manifesti üretir, Defender özel taramasında açıkça “found no threats” sonucu gelmezse ZIP üretimini durdurur; ZIP içeriği ve hashleri tekrar doğrulanır. Yerel temiz tarama başka bilgisayarlarda veya Google Drive üzerinde kabul garantisi değildir.
