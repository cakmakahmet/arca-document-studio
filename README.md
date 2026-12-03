# ARCA Doküman Stüdyosu — Yapay Zekâlı Sürüm

PDF, DOCX, TXT ve Markdown belgelerinizi bir kütüphanede toplayın, kaynaklarıyla arayın ve bulunan alıntılardan yapay zekâya cevap yazdırın. Arama ve OCR bilgisayarınızda çalışır; **Soru sor** özelliği bulut API'si kullanır.

## İndir ve çalıştır

**[Windows x64 uygulamasını indir](https://github.com/cakmakahmet/arca-document-studio/releases/download/v3.0.0/ARCA_Document_Studio_AI_Windows_x64.zip)** · [v3.0.0 sürüm sayfası](https://github.com/cakmakahmet/arca-document-studio/releases/tag/v3.0.0)

1. ZIP dosyasının **tamamını** bir klasöre çıkarın.
2. `ARCA_Document_Studio_AI/ARCA_Document_Studio.exe` dosyasını çift tıklayın.
3. Açılan tarayıcıda **Kütüphane** ekranından belgelerinizi ekleyin.
4. **Analiz** ekranında çalışacağınız belgeleri seçin ve aramaya başlayın.

Python, Node.js veya Tesseract kurmanız gerekmez. `_internal` klasörünü EXE'nin yanında tutun; yalnızca EXE'yi başka yere kopyalamayın. Depo özel olduğu için indirmek için depoya erişimi olan GitHub hesabınızla giriş yapmanız gerekir.

Tarayıcı sekmesini kapatmak uygulamayı kapatmaz. Tamamen çıkmak için sistem tepsisindeki ARCA simgesinden **Kapat** seçeneğini kullanın. **Uygulamayı Aç** seçeneği arayüzü yeniden açar.

Release ekindeki `.zip.sha256` dosyası ZIP'in doğrulama değerini içerir. Windows'ta `Get-FileHash` ile hesapladığınız SHA256 değerini bu dosyadaki değerle karşılaştırabilirsiniz. Paket içinde kullanım notu ve anahtar rehberi de bulunur.

## Yapay zekâyı etkinleştirme

Bu sürümün paketinde ortak API anahtarı bulunmaz. Kaynak arama ve OCR'yi anahtar eklemeden kullanabilirsiniz. Bulut cevabı almak için internet bağlantısı ve kendi sağlayıcı anahtarınız gerekir.

1. **Ayarlar → Anahtar al ve ekle** ekranını açın.
2. Uygulamadaki rehberi izleyerek [Groq](https://console.groq.com/keys) veya [Google Gemini](https://aistudio.google.com/apikey) anahtarınızı alın.
3. Anahtarı ilgili kutuya yapıştırıp **Kaydet ve dene** düğmesine basın.
4. **Analiz → Soru sor** ekranından sorunuzla devam edin.

Varsayılan sıra **Groq → Gemini** şeklindedir; Ayarlar ekranından değiştirilebilir. Kota, bağlantı veya sağlayıcı hatasında ARCA sıradaki kullanılabilir sağlayıcıyı dener. Hiçbiri cevap veremezse belgelerde bulunan alıntıları gösterir. Ortak anahtar ayrıca sağlanmışsa kişisel anahtar, aynı sağlayıcının ortak anahtarından önce kullanılır. Kişisel anahtar Windows DPAPI ile bu bilgisayarda şifrelenerek saklanır.

## Neler yapabilirsiniz?

| Ekran | Kullanım |
|---|---|
| Kütüphane | Belgeleri ekleyin, klasörlerde düzenleyin ve analiz için seçin. |
| Belgede ara | İlgili alıntıları belge adı ve sayfa/paragraf konumuyla bulun. |
| Soru sor | Bulunan alıntılardan kaynak numaralı bir yapay zekâ cevabı alın. |
| Öne çıkanlar | Belgelerden seçilen önemli cümleleri inceleyin. |
| Rapor | Kaynaklı raporu düzenleyin; PDF, Word veya HTML olarak dışa aktarın. |
| Prompt hazırla | Seçtiğiniz kaynaklardan başka bir yapay zekâya aktarabileceğiniz istem hazırlayın. |

Yapay zekâ cevabının yanındaki **Kopyala** düğmesi kaynakları da kopyalar. **Rapora ekle**, cevabı yapay zekâ kimliği, kaynakları ve kontrol uyarılarıyla rapora taşır.

Cümlelerde yeşil işaret kaynakla örtüşmeyi, turuncu işaret zayıf dayanağı, kırmızı işaret alıntılarda bulunmayan bilgiyi gösterir. Bu denetim kelime ve sayı karşılaştırmasına dayanır; anlamın doğruluğunu garanti etmez. Özellikle uyarılı cümleleri kullanmadan önce asıl belgeden kontrol edin.

## Gizlilik ve yerel veriler

- Belge arama, OCR ve indeksleme yerelde çalışır. Bu işlemler bulut modeli gerektirmez.
- **Soru sor** kullanıldığında sorunuz, ilgili alıntılar ve alıntıların belge adı/konumu sağlayıcıya gönderilir. Alıntı bağlamı yaklaşık en fazla **6.000 karakterdir**; soruyla aynı anda belgenin tamamı gönderilmez.
- Google'ın ücretsiz katmanında gönderilen içerik ürün geliştirmede kullanılabilir. Gizli veya kişisel veri içeren belgeler için bulut özelliğini kullanmadan önce sağlayıcının koşullarını değerlendirin. Özelliği **Ayarlar** ekranından kapatabilirsiniz.
- Anahtarlarınızı kaynak koduna, sohbetlere veya GitHub'a koymayın. `arca-model.json` depoya dahil edilmez.

Uygulamanın veri, kütüphane ve logları `%LOCALAPPDATA%\ARCA\DocumentStudio-AI` altında tutulur. Arayüz yalnızca `127.0.0.1` üzerinde açılır. Eklenti köprüsünün varsayılan adresi `127.0.0.1:47322/api/v1` şeklindedir.

Yayımlanan v3.0.0 uygulaması Groq ve Gemini API’leri üzerinden LLM kullanır; bilgisayara üretken model kurulmaz. Yayımlanan uygulamanın kaynak kodu `yapay-zeka` dalındadır. `main` dalındaki kod önceki sürüme aittir. Bu yayın için ayrı bir Claude Desktop eklentisi hazırlanmadı.

## Doğrulama ve sınırlar

v3.0.0 için Angular üretim derlemesi ve **78 sunucu testi** geçti; bunlara gerçek çevrimdışı OCR testi dahildir. Paketli Windows EXE'sinde açılış, arayüz dosyaları, belge yükleme, indeksleme, kaynak arama, Word çıktısı, model ayarları, alıntılara geri dönüş ve rapordaki yapay zekâ/kaynak işaretleri doğrulandı. Dağıtım ZIP'inin bütünlüğü ve Defender taraması geçti.

Gerçek Groq/Gemini çağrısı (API anahtarı sağlanmadı), tasarımla görsel karşılaştırma ve temiz Windows 10/11 makinesinde çalıştırma henüz doğrulanmadı. EXE dijital olarak imzalanmadı.

Paket E5 `model.onnx` dosyasını içermez; arama mevcut sözcüksel motoru kullanır. OCR düşük kaliteli taramalarda, el yazısında veya karmaşık tablolarda hata yapabilir. İşleme uyarılarını ve kaynak konumlarını kontrol edin. DOCX belgelerinde sayfa yerine paragraf konumu kullanılabilir.

## Geliştirme ve paketleme

Hazır Windows paketini kullanmak için bu bölüm gerekmez. Kaynak geliştirmesinde Windows, Python **3.12 x64** ve Node.js **22**/npm kullanılır. Bu sürümün kaynakları `yapay-zeka` dalındadır.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt pytest "pyinstaller>=6.10,<7"
cd frontend
npm ci
npm run build
cd ..
```

Geliştirmede depo kökünde `.venv\Scripts\python.exe -m uvicorn backend.api:app --host 127.0.0.1 --port 8000`, ayrı terminalde `frontend` altında `npm start` çalıştırılır. Arayüz `http://127.0.0.1:4200` adresindedir; `/api` istekleri 8000 portuna gider. Yayımlanan EXE bu iki sunucuyu ayrı başlatmayı gerektirmez.

**Derleme varlıkları Git'te yoktur.** OCR için derleme bilgisayarında Tesseract ve `ocr-assets/tessdata` altında `tur`, `eng`, `osd` dil dosyaları gerekir. `build/prepare_ocr.py` kurulu EXE/DLL/lisans dosyalarını kopyalayıp doğrular. Varsayılan Tesseract yolu `C:\Program Files\Tesseract-OCR`; farklı yol için `TESSERACT_BUILD_DIR` ayarlanır. PyInstaller ayrıca `embedding-assets/manifest.json` bekler; yalnız sözcüksel arama paketinde UTF-8 kodlu `{}` manifesti kullanılabilir. İsteğe bağlı `build/prepare_embeddings.py` indirme yapmaz; `ARCA_E5_DIR` konumundaki mevcut tam E5 dosya setini kopyalar.

Varlıklar ve güncel Angular çıktısı hazırken depo kökünde:

```powershell
.\.venv\Scripts\python.exe build/prepare_ocr.py
.\.venv\Scripts\python.exe -m pytest backend/tests -q
.\.venv\Scripts\python.exe build/make_icon.py
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm build/ARCA_Document_Studio.spec
.\.venv\Scripts\python.exe build/smoke_v3.py dist/ARCA_Document_Studio_AI/ARCA_Document_Studio.exe
.\.venv\Scripts\python.exe build/package_windows.py
```

Çıktı `dist/ARCA_Document_Studio_AI_Windows_x64.zip` ve `.zip.sha256` dosyasıdır. Paketleyici Defender'ın temiz tarama sonucunu, varlık hashlerini ve ZIP içeriğini doğrular. Testleri yalıtılmış veriyle çalıştırın; kullanıcının açık uygulamasını veya kütüphanesini değiştirmeyin. Teknik notlar: [YAPAY_ZEKA_DEVAM.md](YAPAY_ZEKA_DEVAM.md) · [DOGRULAMA_AI.txt](DOGRULAMA_AI.txt).
