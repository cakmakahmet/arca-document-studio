# ARCA Doküman Stüdyosu — Claude Desktop eklentisi

Claude Desktop'ta, bilgisayarınızdaki ARCA kütüphanesinde arama yapar. Sohbetin içinde **belge seçici** ve
**kaynak kartları** gösterir (MCP Apps). Arama ve indeksleme ARCA'da, bu bilgisayarda yapılır; Claude'a
yalnızca bulunan alıntılar gider. Bu yüzden kurumunuzun Claude kullanım politikasına uygun olduğundan emin olun.

> Codex'in `plugin/` eklentisinden farkı: o, verilen dosya yollarını ARCA uygulaması olmadan doğrudan açar;
> bu eklenti ARCA masaüstü uygulamasının **kütüphanesine** bağlanır ve arayüz gösterir.

## Kurulum (kullanıcı)
1. ARCA Doküman Stüdyosu v3'ü açın (sistem tepsisinde ARCA simgesi görünmeli). Eklenti köprüsü `127.0.0.1:47321`'de açılır.
2. `arca-dokuman-studyosu.mcpb` dosyasına çift tıklayın ya da Claude Desktop → Ayarlar → Uzantılar → Gelişmiş → Uzantı yükle.
3. Sohbette örneğin: “ARCA kütüphanemdeki belgeleri göster” → belgeleri seçip **Seçilenleri hazırla** → “kritik hatalara yanıt süresi ne?”

Ayarlar: **ARCA köprü adresi** (varsayılan `http://127.0.0.1:47321/api/v1`). `build/eklenti_sertifika.py` ile sertifika kurduysanız `https://` kullanın.

## Araçlar
| Araç | Ne yapar | Arayüz |
|---|---|---|
| `arca_kutuphane` | Kütüphanedeki belgeleri listeler | Belge seçici |
| `arca_calisma_seti_hazirla` | Seçilen belgeleri aramaya hazırlar (`workset_id`) | — |
| `arca_ara` | Birebir alıntı + belge + konum (bölüm adıyla) | Kaynak kartları |
| `arca_dogrula` | Alıntılar kaynakta birebir mi / benzer mi / yok mu | — |
| `arca_rapor` | Üç rapor türünün blokları | — |

Arayüzdeki her eylem sunucunun normal araçlarıyla yapılır; arayüzden araç çağrısı desteklenmezse belge seçici Claude'a
yazılacak cümleyi gösterir (Claude aynı aracı çağırır).

## Geliştirme
```
..\.venv\Scripts\pip install "mcp>=1.12,<2" httpx pyinstaller
..\.venv\Scripts\python test_client.py                       # ARCA köprüsü açıkken uçtan uca MCP testi
..\.venv\Scripts\python -m PyInstaller --noconfirm --distpath build/dist --workpath build/work arca-mcp.spec
mkdir build\paket\server; copy manifest.json, icon.png → build\paket; copy build\dist\arca-mcp.exe → build\paket\server
npx @anthropic-ai/mcpb validate build/paket/manifest.json
npx @anthropic-ai/mcpb pack build/paket build/arca-dokuman-studyosu.mcpb
```

## Doğrulananlar ve sınırlar
- Gerçek MCP istemcisiyle (stdio) hem `server.py` hem paketli `arca-mcp.exe` üzerinde: araç ve arayüz kaynakları, kütüphane → hazırla → ara → doğrula → rapor, Türkçe hata mesajı.
- Arayüzler, Claude'un protokolünü taklit eden sahte bir host içinde gerçek veriyle çizildi; açık ve koyu tema, otomatik yükseklik.
- **Claude Desktop içinde henüz denenmedi.** Belgeye göre yerel sunucuların arayüzü Claude Desktop'ta görünür; arayüzün kendi kaydettiği araçları Claude'un çağırması ise yalnızca uzak bağlayıcılarda vardır (burada kullanılmıyor).
- claude.ai web'de çalışmaz: web bağlayıcıları Anthropic bulutundan çağrılır, yerel ARCA'ya ulaşamaz (sunucu sürümü gerekir).
- Windows içindir (`platforms: win32`).
