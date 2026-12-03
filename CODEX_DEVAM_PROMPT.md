# Codex için devam görevi — ARCA Document Studio

Bu klasördeki **mevcut kodu önce okuyarak** geliştirmeye devam et. Yeni proje açma ve çalışan RAG/PrimeNG arayüzünü sıfırdan yazma.

## Hedef

ARCA logosu ve mavi renklerine uyarlanmış **Angular 20 + PrimeNG 20 Aura** arayüzünü, **FastAPI/Python RAG motorunu** ve **yerel OCR** özelliğini, Windows 10/11 x64'te çift tıklanınca açılan **tek bir `ARCA_Document_Studio.exe`** olarak teslim et. EXE'nin çalışacağı kullanıcı bilgisayarında ayrıca Python, Node.js, npm, Tesseract, komut satırı veya internet gerekmemeli. Uygulama tek bir yerel servis başlatsın, varsayılan tarayıcıda açılsın; sistem tepsisinden yeniden açılıp tamamen kapatılabilsin. Kullanıcıya iki terminal/two dev server gösterme.

## Önce incele

- `frontend/`: mevcut Angular/PrimeNG arayüzü, ARCA logosu, belge yükleme ve prompt kopyalama.
- `backend/api.py`: `/api/index`, `/api/search`, `/api/sessions/{id}`, `/api/health`; üretimde statik Angular dosyalarını sunma denemesi.
- `backend/rag_core.py`: sayfa/konum atıfları, TF-IDF + karakter n-gram arama, kaynaklı prompt.
- `backend/ocr.py`: RapidOCR/ONNX ile taranmış PDF sayfalarını yerel OCR işleme denemesi.
- `backend/launcher.py`: tek servis, dinamik 127.0.0.1 portu, tarayıcı açma, pystray sistem tepsisi.
- `build/build_exe_windows.bat`, `build/make_icon.py`, `.github/workflows/windows-exe.yml`: Windows PyInstaller onefile derleme taslağı.
- `backend/tests/`: mevcut odaklı backend testleri.

## Yapılacaklar

1. Gerçek kodu inceleyip eksik/hatalı bağımlılık, Angular derleme yolu, `StaticFiles` yönlendirmesi, paketlenen logo/icon, PyInstaller gizli import/ONNX model dosyaları ve EXE başlangıç-kapanış davranışını düzelt. Dosya yollarını geliştirme/EXE modunda doğru çöz.
2. OCR'yi gerçekten çalışır ve çevrimdışı hale getir. Metin katmanı olan PDF sayfalarını normal oku; taranmış veya görsel metin içeren sayfalarda OCR kullan. Hem normal hem tarama sayfaları için **belge adı + doğru sayfa numarası** korunsun; başarısız OCR açıkça uyarı versin. Türkçe metinleri ve en az bir küçük taranmış PDF örneğini doğrula. Özellikle OCR model ağırlıklarının EXE'ye gömülü olduğundan emin ol.
3. Mevcut PrimeNG Aura tasarımını ve yüklenen ARCA logosunu koru. Belge yükleme/indeksleme, arama, kaynak görüntüleme, prompt kopyalama ve hata bildirimlerini uçtan uca çalışır hale getir. Gerekli olmayan görsel yeniden tasarım yapma.
4. Tek `ARCA_Document_Studio.exe` derle. Kaynak dosyalar ayrı olabilir; **son kullanıcı tek EXE** ile başlayabilmeli. Uygulama yalnızca `127.0.0.1` üzerinde dinlesin. EXE açılınca HTTP servisi hazır olduğunda tarayıcı açılsın. Uygulama hata verdiğinde kullanıcıya anlaşılır bir hata ve yerel log bırak.
5. `README.md` dosyasını geliştirici kurulumu ile son kullanıcı EXE kullanımı arasındaki farkı açıklayacak şekilde güncelle. İndeksin yalnızca bellekte olduğunu ve OCR'nin her taramada %100 garanti vermediğini belirt.

## Kontrol ve teslim

- Önce `npm run build`, sonra `python -m pytest backend/tests -q`, ardından Windows'ta gerçek PyInstaller build ve EXE'den bir smoke test yap. Sadece ilgili testleri çalıştır; gereksiz uzun test suiteleri başlatma.
- Normal PDF, taranmış PDF, DOCX, TXT/MD yükleme; kaynaklı prompt; sistem tepsisinden kapatma; Node/Python kurulu olmayan hedef makine koşullarında çalışma gereksinimlerini kontrol et. Otomatik test yapılamayanları açıkça belirt.
- **Çalıştırmadığın testi geçmiş, üretmediğin EXE'yi hazır gibi bildirme.** Engel varsa ilk gerçek hata satırını, nedeni ve çözümünü raporla.
- Gereksiz refactor, yeni harici AI API'si/abonelik, uzak OCR servisi, alakasız dosya değişikliği, otomatik commit/push yapma.
- Son çıktıda değişen dosyaları, kullanılan komutları, doğrulanmış sonuçları ve EXE'nin gerçek dosya yolunu kısaca belirt.
