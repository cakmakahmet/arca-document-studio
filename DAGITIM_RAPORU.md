# Windows onedir dağıtımı — 12 Ekim 2026

Paket: `dist/ARCA_Document_Studio_Windows_x64.zip`

Tam yol: `C:\Users\ahmet\OneDrive\Masaüstü\arca_document_studio\dist\ARCA_Document_Studio_Windows_x64.zip`

Boyut: 216.203.139 bayt. SHA256: `f16667378dc8d7bcbbfa1b720c47b95b663ff3154ee5a8399de84a6eb5c7ebbe`.

ZIP 758 dosya içeriyor. Kök klasör `ARCA_Document_Studio`; içinde `ARCA_Document_Studio.exe`, `_internal` ve `KULLANIM.txt` bulunuyor. ZIP CRC kontrolü geçti; ayrı bir klasöre çıkarılan kopya çalıştırıldı. Python çalışma zamanı, 55 OCR bileşeni (Tesseract EXE, 51 DLL ve tur/eng/osd modelleri) ve Angular dosyaları doğrulandı. Paketlenmiş OCR ve web dosyalarının kaynaklarla hash eşleşmesi kontrol edildi.

Smoke test başarılı: `build/smoke-ee0e7b10/result.json`. Gerçek EXE açıldı; Angular HTML/JS/CSS ve ARCA logosu HTTP üzerinden yüklendi; API sağlık kontrolü geçti. PDF/DOCX/TXT/MD yükleme, paket içi Tesseract ile gerçek Türkçe/İngilizce OCR, arama ve sayfa atıflı prompt başarılı. Varsayılan tarayıcı açma çağrısı başarılı; tarayıcı görünümü elle incelenmedi. EXE/API temiz kapandı. Test PATH'i yalnızca Windows System32 içeriyordu; Python/Node/Tesseract kurulu olmayan temiz bir sanal makine testi yapılmadı.

Windows Defender dağıtım klasörünü ve nihai ZIP'i taradı: her ikisinde `found no threats`, çıkış kodu 0. Günlükler `build/defender-onedir.log` ve `build/defender-zip.log`. Bu sonuç belirli zamandaki yerel tarama sonucudur; tüm ürünler için güvenlik garantisi değildir.

EXE dijital imzasızdır; mevcut kullanıcı deposunda kod imzalama sertifikası bulunamadı. Onedir geçişi Drive'daki önceki tespitin sebebini kanıtlamaz. İmzalama da tek başına her güvenlik uyarısını kaldırmayı garanti etmez: https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation

Google Drive yükleme/indirme testi kullanıcının son talebiyle kapsamdan çıkarıldı; eklenti kurulmadı ve Drive'a dosya yüklenmedi. Eski `dist/ARCA_Document_Studio.exe` onefile dosyası bu ZIP'e dahil değildir. Dağıtım için yukarıdaki ZIP kullanılmalıdır; EXE ve `_internal` birlikte tutulmalıdır.

RAG, OCR ve PrimeNG uygulama kodu bu paketleme değişikliğinde değiştirilmedi. Commit/push yapılmadı.

Son i?lemde yeniden derleme veya uygulama kodu de?i?ikli?i yap?lmad?. Kontrol beti?inin iki pystray penceresinden rastgele birini se?mesi nedeniyle ilk kapan?? denemesi zaman a??m?na u?rad?; yaln?zca test beti?inde iki pencereye de stop mesaj? g?nderilerek d?zeltildi ve k?sa smoke test temiz kapan??la ge?ti. Yeni tarama g?nl?kleri build/defender-onedir-current.log ve build/defender-zip-current.log dosyalar?d?r.
