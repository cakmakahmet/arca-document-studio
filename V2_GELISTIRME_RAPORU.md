# ARCA Document Studio v2 — 12 Ekim 2026

## Durum

Kaynak kod geliştirmesi ve aşağıdaki odaklı kontroller tamamlandı. **Yeni v2 EXE/ZIP oluşturulmadı.** Angular production build, esbuild üst dizin okumasında `Cannot read directory "../../../..": Erişim engellendi` hatasıyla durdu. Angular tip/şablon derleyicisi `ngc --noEmit` başarılı. Bu oturumdaki erişim kısıtı giderilmeden güncel arayüz paketlenemiyor; eski frontend v2 adıyla paketlenmedi.

`dist/ARCA_Document_Studio/ARCA_Document_Studio.exe` (12 Ekim 15:30) ve `dist/ARCA_Document_Studio_Windows_x64.zip` (15:38) **önceki v1 dağıtımıdır**. Bu çalışmanın yeni özelliklerini içermez. Önceki Defender temiz sonucu v2 için bir tarama sonucu değildir.

## Uygulanan değişiklikler

- Frontend/backend yükleme sınırları: 500 MiB/dosya, toplam 1 GiB, en fazla 20 belge. Arayüzde MB/GB olarak gösterilir.
- Arka plan indeksleme işi, gerçek yükleme ilerlemesi, sayfa/OCR/indeksleme durumları ve iptal. Aynı anda tek ağır işlem; mevcut indeks yeni yükleme sırasında aranabilir. PDF yalnız ihtiyaç olan sayfalarda Tesseract kullanır.
- Çıkarılan metin SQLite'ta; mevcut kelime/karakter TF-IDF matrisleri float32 ve diskten bellek eşlemeli saklanır. Aramada normalize edilmiş matrisi tekrar kopyalayan işlem kaldırıldı. İçerik SHA256 + dosya adı ile önbellek kullanılır. Açılışta son indeks yeniden oluşturulmadan açılır; aynı içerik tekrar OCR'ye girmez.
- Kısa/orta/ayrıntılı çok belgeli TF-IDF/MMR özetleri. Kaynaklar korunur; belge boyunca sınırlı konum örneklemesi, benzer cümle azaltma ve kapsam/OCR uyarıları bulunur. Konum grupları gerçek bölüm başlığı gibi gösterilmez.
- Ayrı rapor ekranı, üç şablon, düzenlenebilir başlık/bölüm/metin, güncel önizleme. Kullanıcı girişi, kaynak alıntısı ve düzenlenen alıntı ayrılır; doğrulanmamış sonuç veya öneri uydurulmaz.
- Mevcut PyMuPDF ile Türkçe, ARCA logolu, A4 ve sayfa numaralı PDF. Aynı düzenlenmiş veriden gömülü CSS/logo ve HTML escaping içeren tek dosyalı HTML. Yeni bağımlılık eklenmedi.
- Onedir korunuyor. Spec eski Angular çıktısını reddeder. Paketleyici SHA256 manifesti, açıkça temiz Defender sonucu ve ZIP içeriğinin hash/klasör doğrulamasını şart koşar. `--smoke` ile temiz taramadan sonra EXE/API/OCR/özet/rapor kontrolü çalışır. Yeni paketleme kodu henüz gerçek v2 paketi üzerinde çalıştırılmadı.

## Başlıca dosyalar

- `backend/api.py`, `backend/jobs.py`: limitler, arka plan işleri, iptal, özet/rapor/export uçları.
- `backend/storage.py`, `backend/rag_core.py`: kalıcı indeks, bellek eşleme, kontrollü çıkarma, bozuk PDF tanıtıcısını kapatma.
- `backend/summarizer.py`, `backend/reports.py`: kaynaklı özet ve düzenlenebilir rapor çıktıları.
- `backend/launcher.py`: kapanışta çalışan indeks işlerine iptal bildirimi.
- `frontend/src/app/app.component.*`, `document.service.ts`, `analysis.component.ts`: mevcut Aura tasarımında menüler, ilerleme, özet ve rapor ekranları.
- `build/ARCA_Document_Studio.spec`, `build_exe_windows.bat`, `package_windows.py`, `smoke_exe.py`: güncellik, tarama ve dağıtım kontrolleri.
- `backend/tests/test_v2.py`, `README.md`: odaklı regresyonlar ve güncel kullanım/sınırlar.

## Gerçekten çalıştırılan kontroller

- Mevcut 5 RAG testi geçti.
- 6 v2 + 8 API + 7 OCR testi: **21 geçti**, yaklaşık 10 saniye. Toplam 26 ilgili test başarılı. TestClient bağımlılığından bir deprecation uyarısı var; işlev hatası değil.
- V2 testleri: kalıcı matriste `numpy.memmap`, oturum belleği temizlendikten sonra yeniden açma ve aynı dosyada çıkarma/indeks oluşturma çağrılmadığının doğrulanması; arka plan API yanıtı, tek ağır iş, iptal ve geçici dosya temizliği; küçültülmüş limitlerle 413/20 dosya sınırı ve bozuk PDF; farklı sayfalardan çok belgeli üç özet uzunluğu ve birebir kaynak doğruluğu; üç rapor şablonu ve düzenlenmiş PDF/HTML; çok sayfalı Türkçe PDF ve XSS escaping.
- Gerçek Tesseract OCR testinde taranmış Türkçe/İngilizce PDF, `ç ğ ı İ ö ş ü Ç Ğ I Ö Ş Ü`, normal/karma sayfa davranışı ve OCR hatası uyarıları doğrulandı. Normal metinli Türkçe PDF ve gerçek sayfa atıfları kontrol edildi.
- Angular `ngc --noEmit -p tsconfig.app.json` geçti; **production build geçmedi** (yukarıdaki erişim hatası).
- `build/v2-verification/rapor.pdf`: dört sayfalı örnek üretildi. İlk sayfa görsel olarak incelendi; logo, Türkçe, boşluklar ve sayfa numarası düzgün. `rapor.html` kendinden yeterli içerikle üretildi; Chrome headless açılışı bu ortamda GPU alt süreci erişim hatasıyla çöktü. Bu nedenle HTML'in tarayıcıda açılması ve yeni Angular ekranlarının görsel davranışı doğrulanmış sayılmıyor.
- Sentetik 600 parçalık metinde indeks oluşturma 90 ms, kayıtlı indeks açma 35 ms, arama medyanı 16,5 ms. Sekiz parçalık bellekteki indekste arama medyanı 0,75 ms. Ölçümler bu makine ve küçük, tekrarlı sentetik içerikle sınırlıdır; üretim donanımı performans garantisi değildir. Ham sonuçlar `build/v2-verification/results.json`.

## Kaynak sınırları ve doğrulanamayanlar

- Gerçek 500 MB veya 1 GB dosyayla test yapılmadı. Yükleme limiti tüm dosyaların sorunsuz işleneceği garantisi değildir.
- İşleme sınırı seçim başına 24 milyon metin karakteri / 24.000 parça. DOCX açılmış XML toplamı 100 MB, TXT/MD 24 MB ile sınırlı. DOCX XML ve ilk TF-IDF eğitimi hâlâ RAM kullanır; sabit bir RSS üst sınırı garanti edilmez.
- Multipart ve işleme geçici dosyaları birlikte yükleme boyutunun yaklaşık iki katı disk alanı gerektirebilir; bunlara indeks ve OCR alanı eklenir. OCR bir sayfa üzerinde en fazla 12 milyon piksel işler. İptal o anki OCR/TF-IDF adımı sonrasında tamamlanır.
- Kalıcı metin/indeks `%LOCALAPPDATA%/ARCA/DocumentStudio/data` altında tutulur. Otomatik disk kotası yoktur. Temizle seçimi kapatır, önbelleği silmez; tüm önbelleği silme yönergesi README'dedir.
- Yeni EXE açılışı, paketlenmiş PDF kütüphanesi, yeni Defender taraması ve yeni ZIP/SHA256 sonucu **henüz yok**. Temiz Windows 10/11 makine testi yapılmadı. Google Drive bağlantısı kurulmadı; başka bilgisayarlarda antivirüs kabulü varsayılmadı.
- Testlerin oluşturduğu `build/v2-verification/browser-profile`, `benchmark-cache` ve `build/v2-test-cache` klasörlerini kaldırma komutu otomatik onay denetimince reddedildi (`sandbox_approval` kapalı). Bu geçici klasörler bırakıldı; kaynak dosyalar etkilenmedi.

## Kalan adım

Erişim engelinin olmadığı yetkili build ortamında önce `frontend` içinde `npm.cmd run build`, ardından mevcut Python ortamıyla `python -m PyInstaller --noconfirm build/ARCA_Document_Studio.spec` ve `python build/package_windows.py --smoke` çalıştırılmalı. Bu adımlar henüz başarılı olmuş gibi raporlanamaz. İzinler veya antivirüs korumaları bu çalışma sırasında değiştirilmedi. Commit/push yapılmadı.
