# Yapay zekâlı sürüm: devir notu

Bu dosya, işi yarıda bırakan ajanın (Claude) yerine devam edecek ajan (Codex ya da başka biri) içindir.
Önce bunu baştan sona okuyun, sonra **Kalan işler** bölümündeki sırayla ilerleyin.
Son güncelleme: 3 Aralık 2026.

## 1. Bu sürüm nedir

ARCA Doküman Stüdyosu'nun **yapay zekâlı** kopyası. LLM'siz sürüme bir özellik eklenir: **Soru sor**.
1. ARCA belgelerde ilgili alıntıları kendisi bulur.
2. Yalnızca bu alıntılar ve soru, ücretsiz bir bulut modeline gider.
3. Model, kaynak numaralı kısa bir Türkçe cevap yazar.
4. ARCA cevabın her cümlesini alıntılarla karşılaştırır ve kaynaksız cümleyi işaretler.

İki sürüm **kesinlikle ayrıdır, iç içe değildir**:

| | LLM'siz (dokunmayın) | Yapay zekâlı (bu dal) |
|---|---|---|
| Kod klasörü | `C:\arca-dev` | `C:\arca-dev-yz` (git worktree) |
| Git dalı | `main` | `yapay-zeka` |
| Veri ve kütüphane | `%LOCALAPPDATA%\ARCA\DocumentStudio-NoLLM` | `%LOCALAPPDATA%\ARCA\DocumentStudio-AI` |
| Eklenti köprüsü | `127.0.0.1:47321` | `127.0.0.1:47322` |
| Paket adı | `ARCA_Document_Studio_NoLLM_Hybrid` | `ARCA_Document_Studio_AI` |

**`main` dalına ve `C:\arca-dev` klasörüne bu iş için hiçbir şey eklemeyin.**

## 2. Kullanıcının kararları (değiştirmeyin)

- **Yerel model yok.** Daha önce denendi: uygulamayı şişirdi ve yanıt veremedi. Kurum bilgisayarları da kaldırmıyor. Yalnızca bulut API'si kullanılır.
- **Sağlayıcı sırası:** Önce Groq, sonra Google Gemini Flash-Lite.
  - Kotası dolan, hata veren ya da ulaşılamayan sağlayıcı **otomatik olarak** atlanır; kullanıcı hiçbir şey yapmaz.
  - Atlanan sağlayıcı, bekleme süresi bitince yeniden sıraya girer.
  - Hepsi doluysa ARCA LLM'siz devam eder ve alıntıları gösterir.
- **Ortak anahtar:** Pakette gelir. Exe'nin yanındaki `arca-model.json` dosyasındadır, böylece herkes ayarsız başlar.
- **Kişisel anahtar:** Kotası biten çalışan isterse kendi ücretsiz anahtarını alır.
  - Önce kişisel anahtar kullanılır; o dolunca ortak anahtara geçilir.
  - Uygulamanın içinde, bağlantılı ve adım adım bir anahtar alma rehberi olacak.
- **Gizlilik:** Ücretsiz katmanda Google gönderilen içeriği ürün geliştirmede kullanır. Arayüz bunu açıkça söyler. Modele belgenin tamamı değil, en fazla ~6.000 karakter alıntı gider.
- **Tasarım önce gösterilir.** Kullanıcı ekranları tasarım tuvalinde onaylar. Onaylanmamış bir ekranı kodlamayın.

## 3. Yapılanlar (dal `yapay-zeka`)

| Commit | İçerik |
|---|---|
| `59f12a9` | `backend/model_api.py`, `/api/ask` ve `/api/model/*` uçları, testler |
| `ddef8d3` | Ayrı veri klasörü, port ve paket adı; önce kişisel, sonra ortak anahtar |

Testlerin hepsi geçiyor: `C:\arca-dev\.venv\Scripts\python -m pytest backend/tests`.
- `test_ocr.py::test_real_offline_turkish_ocr` bu klasörde yalnızca OCR dosyaları eksik olduğu için başarısız olur (bkz. §5-d).
- Gerçek Groq ya da Gemini ile **hiç denenmedi**; testler `httpx.MockTransport` ile sahte ağ kullanır.

### `backend/model_api.py`
- `DEFAULT_PROVIDERS`: Groq (`openai/gpt-oss-120b`) ve Gemini (`gemini-3.5-flash-lite`). İkisi de OpenAI uyumlu `/chat/completions` ucuyla çağrılır.
  - **Model adları doğrulanmadı.** Sağlayıcı 404 dönerse `_discover_model` adı `/models` listesinden `prefer` sırasına göre seçer.
- `ask(messages)`: Sağlayıcıları sırayla dener. Hata türüne göre sağlayıcıyı bir süre bekletir:

  | Hata | Bekleme |
  |---|---|
  | 429 | `retry-after` başlığı, yoksa gövdedeki `retryDelay`; "per day" geçiyorsa 1 saat; hiçbiri yoksa 60 sn |
  | 401 / 403 | 10 dk |
  | 5xx | 60 sn |
  | Zaman aşımı | 120 sn |

  Hepsi başarısızsa `ModelUnavailable(attempts)` fırlatır.
- `verify_answer(text, used)`: Her cümle için `dayanakli / zayif / kaynaksiz / bilgi` döndürür. Karar, kelime kökü örtüşmesine (eşik 0,5) ve sayıların alıntıda geçip geçmediğine göre verilir.
- Anahtar saklama:
  - Kişisel anahtar Windows DPAPI ile şifrelenip `data_dir().parent / "model.json"` dosyasına yazılır.
  - Ortak anahtar `arca-model.json` dosyasından okunur. Yeri `ARCA_MODEL_CONFIG` ortam değişkeni; değişken yoksa exe'nin yanı.

### API sözleşmesi
- `POST /api/ask {session_id, question, top_k=6, documents?}` her zaman 200 döner.
  - Başarılıysa: `{answer, sentences:[{text, citations, status, support}], provider, model, seconds, attempts:[{provider, outcome}], unsupported, sources, weak_match, question}`
  - Model yoksa ya da hiçbiri cevap veremezse: `answer: null`, `reason`, `attempts`, `sources` (LLM'siz sonuç).
- `GET /api/model/settings` yanıtı:
  - `{enabled, providers:[{id, name, base_url, model, has_key, key_origin: "kullanici"|"kurulum"|"", key_hint, paused_seconds, pause_reason}]}`
  - Kişisel anahtar girilmiş bir sağlayıcı iki satır olarak gelir: önce `groq`, hemen ardından `groq-ortak`.
- `PUT /api/model/settings {enabled?, order?: ["gemini","groq"], providers?: {groq: {key?, model?, base_url?}}}`
  - `key` alanı: `null` değiştirmez, `""` siler.
  - `base_url` `https://` ile başlamalıdır.
- `POST /api/model/test/{provider_id}` yanıtı: `{ok, message}`.

`arca-model.json` biçimi (depoya **asla** girmez; `.gitignore`'da):
```json
{"providers": [{"id": "groq", "key": "gsk_..."}, {"id": "gemini", "key": "AIza..."}]}
```

## 4. Onaylanacak tasarım

Tasarım tuvali: https://claude.ai/artifact/9REdbrgCFdHSpjWK3HGGvZ ("Yapay zekâ ile soru sor" satırı). Tuval yalnızca kullanıcıya açıktır. Erişiminiz yoksa ekranlar aşağıdaki maddelerdeki tariflere göre yapılır.

- **M-SoruSor:** Analiz'deki sekmeler: Belgede ara · **Soru sor** · Öne çıkanlar · Rapor · Prompt hazırla.
  - Cevap kartının başlığı: "Yapay zekâ cevabı · Groq yazdı · 4 sn · 3 alıntıdan". Yanında Kopyala ve Rapora ekle düğmeleri.
  - Her cümle ayrı satırdadır ve yanında alıntı numarası çipleri vardır. Durum rengi: yeşil ✓ kaynakta var, turuncu ! kaynağı zayıf, kırmızı ! kaynakta yok. Kırmızı satırda şu uyarı çıkar: "Bu bilgi alıntılarda yok. Yapay zekâ eklemiş olabilir; kullanmadan önce belgeden kontrol edin."
  - Altta "Cevabın dayandığı N alıntı" kartları ve şu not: "Sorunuz ve bu N alıntı <sağlayıcı>'ya gönderildi; belgenin tamamı gönderilmez."
- **M-Yedek** (`answer: null`): Turuncu bir durum kutusu.
  - Başlık: "Yapay zekâ şu anda cevap veremiyor; belgelerde bulunan yerler aşağıda."
  - Altında sağlayıcıların durumu ve "Kendi ücretsiz anahtarımı al" düğmesi; ardından alıntı kartları.
- **M-Ayarlar:** Kenar menüsüne yeni öğe: **Ayarlar**.
  - "Yapay zekâ ile soru sorma" aç/kapa.
  - Sağlayıcı listesi: sıra numarası, yukarı/aşağı okları, durum rozeti ("Kota doldu · 42 dk sonra", "Hazır · şu an bu kullanılıyor"). Ortak anahtarın notu: "Ortak anahtar · uygulamayla birlikte geldi, ayar gerekmez."
  - "Kendi anahtarınız (isteğe bağlı) · Anahtar al ve ekle" bölümü.
  - "Neler gönderilir" kutusu ve gizlilik uyarısı.
- **M-Anahtar** (rehber): Groq ve Gemini için birer kart.
  - Sayfayı açan düğme: https://console.groq.com/keys ve https://aistudio.google.com/apikey
  - Dört adım. Groq'ta: giriş → "Create API Key", ad "ARCA" → `gsk_` ile başlayan anahtarı kopyala (yalnızca bir kez gösterilir) → yapıştır, "Kaydet ve dene". Gemini'de: giriş, koşulları onayla → "Create API key", gerekirse yeni proje → `AIza` ile başlayan anahtarı kopyala → yapıştır.
  - Yapıştırma kutusu ve "Kaydet ve dene" düğmesi (`PUT` ve ardından `POST /api/model/test/{id}`).
  - En altta "Bilmeniz gerekenler" notları.

Ön yüz stili mevcut A2 tasarımıdır (Inter, vurgu rengi `#1D4ED8`). Bkz. `frontend/src/styles.css`.

## 5. Kalan işler (sırayla)

a. **Kullanıcı tasarımı onaylasın.** Onay gelmeden ön yüzü kodlamayın.

b. **Ön yüz** (`frontend/src/app`):
   1. `api.service.ts`: `ask()`, `modelSettings()`, `saveModelSettings()`, `testModel()` ve tipleri.
   2. `analysis.component.ts`: `Tab` türüne `'ask'` ekleyin. Yeni bileşen `ask.component.ts` (M-SoruSor ve M-Yedek). `CHATTY` uyarısındaki "ARCA yeni metin yazmaz" metni, model açıkken "Soru sor sekmesini deneyin" olmalı.
   3. `state.service.ts`: `Page` türüne `'settings'` ve `'keys'` ekleyin. `app.component.ts`'teki `pages` listesine "Ayarlar" ekleyin.
   4. Yeni bileşenler: `settings.component.ts` (M-Ayarlar) ve `keys.component.ts` (M-Anahtar). Harici bağlantılar `target="_blank" rel="noopener"` ile açılır.
   5. `help.component.ts`: "neler yapabilir / yapamaz" listesine Soru sor ve sınırlarını ekleyin.
   6. Derleme: `cd frontend && npm ci && npx ng build`. Bu klasörde `node_modules` yoktur; `npm ci` gerekir.

c. **Gerçek sağlayıcı testi:** Kullanıcı ortak anahtarları verince yapın.
   - Anahtarlar sohbete ya da depoya yazılmaz; kullanıcı dosya yolunu verir.
   - `ARCA_MODEL_CONFIG=<yol>` ile şunları doğrulayın:
     - `/api/model/test/groq` ve `/api/model/test/gemini` çalışıyor mu;
     - model adları doğru mu (yanlışsa `DEFAULT_PROVIDERS` güncellenir);
     - Türkçe cevap ve `[n]` atıfları geliyor mu;
     - kaynaksız cümle oranı ne.
   - İsteğe bağlı: `degerlendirme/` altına "kaynaksız cümle oranı" ölçüsü ekleyin.

d. **Paket:**
   1. OCR dosyaları git'te yok; `C:\arca-dev\ocr-assets\` içindeki `runtime`, `licenses` ve `manifest.json`'u bu klasördeki `ocr-assets\` altına kopyalayın.
   2. `npx ng build`, ardından PyInstaller (`build/ARCA_Document_Studio.spec`), ardından `build/smoke_v3.py dist/ARCA_Document_Studio_AI/ARCA_Document_Studio.exe`.
   3. `arca-model.json` paketlemede exe'nin yanına konur. Depoya girmez.

e. **Teslim:** Masaüstünde `ARCA Doküman Stüdyosu v3` klasörünün **yanına** ayrı bir klasör açılır: `ARCA Doküman Stüdyosu v3 Yapay Zekâlı`. İçeriği: `Uygulama\`, `BENİOKU.txt` ve kullanıcılar için kısa bir anahtar alma rehberi (`.md` ya da `.pdf`). LLM'siz klasöre dokunulmaz.

f. **Claude Desktop eklentisi:** `desktop-extension/` LLM'siz sürüme (port 47321) bağlıdır. Bu sürüm için ayrı bir eklenti istenmedi; istenmeden yapmayın.

## 6. Çalışma kuralları

- `git add -A` kullanmayın; dosyaları adıyla ekleyin. `plugin/` klasörü Codex'in önceki işidir.
- Kullanıcının belgelerini, dosya yollarını ve anahtarlarını depoya, commit mesajına ya da dış servislere koymayın.
- Kullanıcının kendi açtığı ARCA'yı kapatmayın. Testlerde yalıtılmış `LOCALAPPDATA` ve ayrı port kullanın (bkz. `build/smoke_v3.py`).
- Commit mesajları Türkçe yazılır. Her commit'ten önce testler koşulur.
- Kullanıcı Türkçe, kısa ve sade cevap ister. "Belki" yerine ne yapıldığını ve neyin doğrulandığını söyleyin.


## 7. Codex devamı — 3 Aralık 2026

Kullanıcı tasarım bağlantısını paylaşıp ona uyarak devam edilmesini istedi; tasarım uygulama onayı alınmıştır. Mevcut kaydedilmemiş arayüz çalışması korundu. Soru sor, Ayarlar ve anahtar rehberi derleniyor. Rapora ekle eklendi; kaynaklar, AI kimliği ve cümle kontrol uyarıları rapora taşınır. Rapor taslağı sekmeler arasında korunur. Yinelenen soru/anahtar gönderimi engellendi.

OCR runtime, lisans ve manifest ile embedding metadata mevcut LLM'siz kopyadan bu worktree'ye kopyalandı; kaynak kopya değiştirilmedi. Angular derlemesi, 78 backend testi ve gerçek EXE duman testi geçti. Ek EXE kontrolleri: ayarlar, aç/kapa, LLM'siz geri dönüş ve rapor kaynak/AI işaretleri. DOGRULAMA_AI.txt ve build/smoke-6216c82f/result.json sonuçları içerir.

Masaüstünde ayrı “ARCA Doküman Stüdyosu v3 Yapay Zekâlı” klasörüne EXE, kullanım notu ve anahtar rehberi teslim edildi. Ortak anahtar verilmedi; pakette arca-model.json yoktur. Gerçek sağlayıcı çağrıları ve temiz Windows testi açık kalır. Tasarım bağlantısı tarayıcı sunucusu yokluğu ve native etkinleştirme hatası nedeniyle görsel olarak karşılaştırılamadı; devir notundaki ekran tarifleri kullanıldı. E5 model.onnx mevcut kopyada da yok; sözcüksel arama çalışır. Bu kayıttan sonra kullanıcı GitHub üzerinde normal sürüm olarak yayımlanmasını açıkça onayladı; hedef sürüm v3.0.0 ve kaynak dal yapay-zeka.
