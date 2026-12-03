# ARCA Document Studio — doğrulama, 12 Ekim 2026

## Teslim

**Gerçek Windows onefile EXE oluşturuldu ve EXE üzerinden işlev kontrolleri geçti.** Önceki RapidOCR ve bağımlılık engellerini anlatan raporun yerine bu güncel sonuçlar geçerlidir.

- Dosya: `C:\Users\ahmet\OneDrive\Masaüstü\arca_document_studio\dist\ARCA_Document_Studio.exe`
- Boyut: 215.398.917 bayt (yaklaşık 205,4 MiB).
- SHA256: `AEB6A35D821D514750CB733240BBBE6DEBAFE829E95852966CBC2B302D676AF6`
- Paketleme günlüğü: `build/pyinstaller.log` — `Building EXE from EXE-00.toc completed successfully`, ardından `Build complete!`.
- Gerçek EXE test raporu: `build/smoke-1f9853a4/result.json`.
- EXE açılış/kapanış günlüğü: `build/smoke-1f9853a4/ARCA/DocumentStudio/app.log`.

## Yapılan değişiklikler

- RapidOCR/ONNX bağımlılığı kaldırıldı. `backend/ocr.py` yalnızca paketlenmiş Tesseract 5.4 EXE'sini gizli alt işlem olarak çalıştırıyor; `tur+eng` ile PNG girdisinden metin okuyor. Belge görüntüsü stdin, metin stdout üzerinden aktarılıyor. Sayfa başına 90 saniye zaman aşımı var.
- `backend/ocr_models.py` çalışma zamanı EXE, DLL ve `tur/eng/osd` modellerini SHA256 manifestiyle doğruluyor. `validate_models()` dosya varlığına ek olarak gerçek bir OCR çıkarımı yapıyor.
- `build/prepare_ocr.py`, kurulu Tesseract'ın EXE ve 51 DLL'ini proje içine hazırlıyor; dil modelleri indirmiyor. Lisans dokümanlarını da kopyalıyor.
- PyInstaller spec, Tesseract çalışma zamanı ve dil modellerini `ocr-assets` altında tek EXE'ye dahil ediyor. RapidOCR, ONNX Runtime ve OpenCV paketten dışlandı.
- PDF normal metin katmanı ve sayfa referansları korunuyor. Normal metin sayfaları OCR'ye alınmıyor; büyük görsellerde yeterli metin katmanı bulunmayan karma sayfalarda OCR çalışıyor. Küçük dekoratif görseller atlanıyor.
- Başlatıcı paketlenmiş OCR yolunu ve tarayıcı açma isteğinin sonucunu logluyor.
- Windows build betiğine `--reuse-web` eklendi. CI hazırlığı ve README yeni altyapıya uyarlandı. `build/smoke_exe.py` gerçek EXE kontrollerini tekrar çalıştırılabilir hale getiriyor.
- Angular/PrimeNG kaynakları, mevcut production build, CSS ve ARCA logosu bu geçişte değiştirilmedi. `index.html` SHA256'sı önce ve sonra aynı: `AEEA9344742B096E06D4575CF1734A205023D5C29B7B530C939F8E4EBFA96BF8`.

## Çalıştırılan ilgili kontroller

```powershell
.\.build-venv\Scripts\python.exe build/prepare_ocr.py
.\.build-venv\Scripts\python.exe -m pytest backend/tests/test_ocr.py -q
.\.build-venv\Scripts\python.exe -m PyInstaller --noconfirm --clean build/ARCA_Document_Studio.spec
.\.build-venv\Scripts\python.exe build/smoke_exe.py
```

- Hazırlama: `52 runtime files; tur, eng, osd; real OCR OK`.
- OCR testleri: **7 passed in 22.06s**. Gerçek raster PDF, Türkçe özel karakterler ve İngilizce çıkarımı; karma sayfa OCR'si; hata/boş sonuç; normal ve önceden aranabilir sayfalarda OCR atlama.
- Önceden başarılı Angular production build yeniden çalıştırılmadı. Gereksiz tam test tekrarı yapılmadı.
- Gerçek EXE `PATH` yalnızca Windows System32 içerirken ve dış `TESSDATA_PREFIX` geçersiz bir yolu gösterirken başlatıldı. Çalışma dizini ayrı test klasörüydü. Log, kullanılan Tesseract yolunun EXE'nin `_MEI.../ocr-assets/runtime/tesseract.exe` dosyası olduğunu doğruladı.
- Sağlık API'si, Angular HTML/JS/CSS ve orijinal logo sunumu başarılı.
- PDF (normal metinli ilk sayfa ve taranmış ikinci sayfa), DOCX, TXT, MD yükleme başarılı: 4 belge, 5 parça, başarısız belge yok.
- Gerçek EXE'deki OCR şu metni çıkardı:

```text
ARCA Türkçe belge arşivi

Çığ, öğüt, şüphe, İŞLEM, ÇÖZÜM, ŞİRKET, IĞDIR
Enerji tüketimi 125 kWh olarak ölçüldü.

English document: energy consumption is 125 kWh.
```

- `ç, ğ, ı, İ, ö, ş, ü, Ç, Ğ, I, Ö, Ş, Ü` karakterlerinin tamamı sonuçta doğrulandı.
- Arama ve kaynaklı prompt başarılı; OCR kaynağı `scan.pdf | Sayfa 2` olarak korundu. Oturum silme başarılı.
- Varsayılan tarayıcı açma çağrısı `True` döndü ve loglandı.
- Tepsi altyapısının stop mesajıyla kapanış: EXE çıkış kodu 0; `API thread alive: False`. Test uygulamayı açık bırakmadı.

## Kalan doğrulama sınırları

- Bu test mevcut Windows bilgisayarında yapıldı. Python/Node/Tesseract gerçekten kaldırılmış temiz Windows 10 ve Windows 11 sanal makinelerinde ayrı kabul testi yapılmadı. Minimal PATH ve paket içi OCR yolu doğrulandı.
- Tarayıcı arayüzüne elle tıklayarak dosya seçme, panoya kopyalama ve tepsi menüsündeki **Kapat** öğesine fiziksel tıklama doğrulanmadı. HTTP akışı, tarayıcı açma isteği ve tepsi stop/kapanış yolu test edildi.
- OCR genel belgelerde %100 doğruluk garantisi vermez. Metin katmanı tespiti geometrik sezgiseldir. Model dosyaları internetsiz kullanılır; bu test sistem genelinde ağ güvenlik duvarını kapatıp açmadı.
- PyInstaller `tzdata` ve `scipy.special._cdflib` için isteğe bağlı hidden-import uyarıları verdi. Doğrulanan OCR/RAG/API akışında çalışma hatası görülmedi.
- Güncellenen GitHub Actions akışı bu oturumda çalıştırılmadı.

Commit veya push yapılmadı.
