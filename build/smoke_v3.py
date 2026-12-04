"""v3 paketinin duman testi: EXE'yi yalıtılmış veriyle başlatır, tarayıcı açtırmaz.

Kontroller: arayüz sunuluyor, /api/health, sabit porttaki /api/v1 köprüsü, kütüphaneye yükleme,
kütüphaneden indeksleme (gerçek paketli OCR/çıkarma yığınıyla) ve arama. Sonunda süreç kapatılır.
Kullanım: python build/smoke_v3.py [exe yolu]
"""
from pathlib import Path
import json
import os
import re
import socket
import subprocess
import sys
import time
import uuid

import httpx

ROOT = Path(__file__).resolve().parents[1]
EXE = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist/ARCA_Document_Studio_AI/ARCA_Document_Studio.exe"
DOC = ("MADDE 4 – HİZMET SEVİYESİ\nKritik hatalara iki saat içinde yanıt verilir ve dört saat içinde geçici çözüm sunulur.\n"
       "MADDE 5 – GİZLİLİK\nTaraflar ticari bilgileri gizli tutmakla yükümlüdür.\n").encode()


def port_free(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def main():
    sandbox = ROOT / "build" / ("smoke-" + uuid.uuid4().hex[:8])
    sandbox.mkdir()
    bridge_port = 47322 if port_free(47322) else 47398
    env = os.environ.copy()
    env.update(LOCALAPPDATA=str(sandbox), TEMP=str(sandbox), TMP=str(sandbox), ARCA_BRIDGE_PORT=str(bridge_port),
               BROWSER="cmd.exe /c rem %s")  # webbrowser.open bir pencere açmasın
    # Uygulama penceresi (Edge/Chrome --app) aranmasın; tarayıcı yolları yalıtılmış klasöre çevrilir.
    env.update({"PROGRAMFILES": str(sandbox), "PROGRAMFILES(X86)": str(sandbox)})
    process = subprocess.Popen([str(EXE)], cwd=sandbox, env=env, creationflags=subprocess.CREATE_NO_WINDOW)
    log = sandbox / "ARCA/DocumentStudio-AI/app.log"
    report = {"exe": str(EXE), "sandbox": str(sandbox)}
    try:
        started = time.time()
        for _ in range(240):
            content = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
            match = re.search(r"Local service ready: (http://127\.0\.0\.1:\d+/)", content)
            if match:
                break
            if process.poll() is not None:
                raise RuntimeError("EXE hazır olmadan kapandı:\n" + content[-2000:])
            time.sleep(.5)
        else:
            raise RuntimeError("EXE hazır olmadı:\n" + content[-2000:])
        base = match.group(1)
        report["ready_seconds"] = round(time.time() - started, 1)
        client = httpx.Client(base_url=base, timeout=60, trust_env=False)
        html = client.get("/").text
        report["ui"] = "<app-root>" in html
        report["logo"] = client.get("/assets/arca-simge.png").status_code == 200
        report["health"] = client.get("/api/health").json()
        report["bridge"] = httpx.get(f"http://127.0.0.1:{bridge_port}/api/v1/health", timeout=10, trust_env=False).json()
        added = client.post("/api/library/documents", files=[("files", ("sozlesme.txt", DOC, "text/plain"))]).json()
        job_id = client.post("/api/library/index", json={"document_ids": [d["id"] for d in added["added"]]}).json()["job_id"]
        for _ in range(120):
            job = client.get(f"/api/jobs/{job_id}").json()
            if job["stage"] in ("completed", "failed", "cancelled"):
                break
            time.sleep(.5)
        report["index_stage"] = job["stage"]
        found = client.post("/api/search", json={"session_id": job["result"]["session_id"], "question": "kritik hatalara yanıt süresi", "mode": "search"}).json()
        report["top_source"] = found["sources"][0]["source"]
        report["top_section"] = found["sources"][0].get("section")
        report["docx_export"] = client.post("/api/reports/export/docx", json={"title": "Duman", "date": "2026-12-03", "documents": ["sozlesme.txt"],
                                                                         "sections": [{"title": "Not", "items": [{"text": "Deneme", "origin": "user"}]}]}).status_code
        settings = client.get('/api/model/settings').json()
        report['model_settings'] = len(settings['providers']) == 2 and all('key' not in p for p in settings['providers'])
        client.put('/api/model/settings', json={'enabled': False}).raise_for_status()
        fallback = client.post('/api/ask', json={'session_id': job['result']['session_id'], 'question': 'kritik hatalara yanıt süresi'}).json()
        report['ask_fallback'] = fallback['answer'] is None and bool(fallback['sources'])
        report['model_toggle'] = client.put('/api/model/settings', json={'enabled': True}).json()['enabled'] is True
        ai_report = {'title': 'AI aktarım kontrolü', 'date': '2026-12-03', 'documents': ['sozlesme.txt'], 'sections': [
            {'title': 'Yapay zekâ cevabı', 'kind': 'user', 'items': [{'text': 'Deneme [Kaynağı zayıf; kontrol edin]',
             'origin': 'user', 'author': 'Yapay zekâ: test', 'role': 'Belgeden birebir alıntı değildir.',
             'references': [{'source': 'sozlesme.txt', 'location': 'Madde 4', 'quote': 'iki saat'}]}]}]}
        preview = client.post('/api/reports/export/html', json=ai_report)
        report['ai_report_provenance'] = preview.status_code == 200 and all(t in preview.text for t in ('Yapay zekâ: test', 'Kaynağı zayıf', 'sozlesme.txt'))
        report["log_errors"] = [line for line in log.read_text(encoding="utf-8", errors="replace").splitlines() if " ERROR " in line][:5]
    finally:
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
    (sandbox / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    ok = report.get("ui") and report.get("logo") and report.get("health", {}).get("status") == "ok" and report.get("bridge", {}).get("status") == "ok" \
        and report.get("index_stage") == "completed" and report.get("top_source") == "sozlesme.txt" and report.get("docx_export") == 200 and all(report.get(k) for k in ("model_settings", "ask_fallback", "model_toggle", "ai_report_provenance"))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
