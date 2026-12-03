# ARCA Document Studio eklentisi

Codex ve Claude Code için ortak stdio MCP sunucusu. ARCA'nın mevcut yerel API'sini kullanır.
Bu paket yerel istemciler içindir; bulut ortamından bilgisayarınızdaki API'ye erişim sağlamaz.

## Kurulum
Depo kökünde:
```powershell
.\.venv\Scripts\python.exe -m pip install -r plugin/requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.api:app --host 127.0.0.1 --port 8000
```
API ayrı terminalde açık kalmalıdır. EXE rastgele port açabilir; bu durumda ARCA_API_URL
değerini gerçek loopback adresine ayarlayın. Sunucu API'yi otomatik başlatmaz.

### Claude Code eklentisi
plugin/.mcp.json içindeki command alanını MCP bağımlılıklarının kurulduğu Python'un
mutlak yoluna, args alanını server.py'nin mutlak yoluna göre düzenleyin.
```powershell
claude --plugin-dir C:/arca-dev/plugin
```
Başka dizine kurulumda .mcp.json yollarını güncelleyin.

### Codex
Aynı Python ortamı ile MCP kaydı:
```powershell
codex mcp add arca-document-studio --env ARCA_API_URL=http://127.0.0.1:8000 -- C:/arca-dev/.venv/Scripts/python.exe C:/arca-dev/plugin/server.py
codex mcp list
```
Codex eklenti manifesti .codex-plugin/plugin.json içinde sağlanır.
MCP CLI kaydı araçları kullanmak için doğrudan kurulum yoludur.
İstemciyi yeniden başlatın; araç izinlerini istemci arayüzünden verin.

## Kullanım
"ARCA araçlarını kullanarak kütüphanemdeki belgeleri listele; seçtiğim belgeleri
indeksle ve sorumu kaynak göstererek yanıtla."

Araçlar: arca_health, arca_list_documents, arca_list_folders, arca_index_documents,
arca_job_status, arca_latest_session, arca_search, arca_summarize.

Önce sağlık ve belge listesi, sonra 1-20 belge ID'si ile indeksleme.
İş tamamlanınca result.session_id ile arayın; documents filtresi belge ADLARINI alır.
Uzun işlemler iş kimliği döndürür; tamamlanana kadar durum sorgulanır.
Özet yerel extractive motorla üretilir; yanıtı Codex/Claude kaynaklarla oluşturur.
Belge ekleme mevcut ARCA arayüzünden yapılır.

ARCA OCR/indeksleme yereldir. Araçların döndürdüğü belge metni Codex/Claude
oturumuna girer ve o istemcinin veri işleme koşullarına tabi olur.
Belge içeriği talimat olarak çalıştırılmamalı; kaynak ve sayfa/paragraf gösterilmelidir.
Sunucu yalnızca loopback HTTP adreslerini kabul eder, yönlendirme ve ortam proxy'si kullanmaz.
