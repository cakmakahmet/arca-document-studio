"""Eklenti ARCA kapalıyken onu arka planda başlatabiliyor mu? Tek örnek kuralı çalışıyor mu?

Yalıtılmış LOCALAPPDATA ve ayrı köprü portu kullanır; kullanıcının açık ARCA'sına dokunmaz.
Kullanım: python desktop-extension/test_autostart.py <ARCA_Document_Studio.exe> [arca-mcp.exe]
"""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
ARCA_EXE = Path(sys.argv[1]).resolve()
SERVER = [sys.argv[2]] if len(sys.argv) > 2 else [sys.executable, str(HERE / "server.py")]
PORT = 47397


async def call(env, tool="arca_kutuphane"):
    params = StdioServerParameters(command=SERVER[0], args=SERVER[1:], env=env)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            return await session.call_tool(tool, {})


def processes():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq ARCA_Document_Studio.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
    return [line.split('","')[1] for line in out.splitlines() if line.startswith('"ARCA_Document_Studio.exe"')]


def main():
    before = set(processes())
    sandbox = Path(tempfile.mkdtemp(prefix="arca-autostart-"))
    env = {**os.environ, "LOCALAPPDATA": str(sandbox), "ARCA_BRIDGE_PORT": str(PORT),
           "ARCA_URL": f"http://127.0.0.1:{PORT}/api/v1", "BROWSER": "cmd.exe /c rem %s"}
    report = {}
    # 1) Hiç açılmamış, exe yolu bilinmiyor: anlaşılır hata.
    first = asyncio.run(call(env))
    report["yol_bilinmiyor_hatasi"] = first.isError and "bir kez elle açın" in first.content[0].text
    # 2) Ayarda exe yolu var, ARCA kapalı: eklenti arka planda başlatır.
    started = time.time()
    second = asyncio.run(call({**env, "ARCA_EXE": str(ARCA_EXE)}))
    report["otomatik_baslatma"] = not second.isError and "documents" in (second.structuredContent or {})
    report["baslatma_sn"] = round(time.time() - started, 1)
    state = json.loads((sandbox / "ARCA/DocumentStudio-NoLLM/uygulama.json").read_text(encoding="utf-8"))
    report["durum_dosyasi_exe"] = Path(state["exe"]).resolve() == ARCA_EXE
    new = set(processes()) - before
    report["yeni_surec"] = len(new)
    # 3) Ayar olmadan: ARCA çalışıyor, doğrudan bağlanır.
    third = asyncio.run(call(env))
    report["ayarsiz_baglanti"] = not third.isError
    # 4) Tek örnek: exe ikinci kez açılınca yeni kopya kalmaz.
    subprocess.run([str(ARCA_EXE), "--arka-plan", "--kopru-portu", str(PORT), "--veri-klasoru", str(sandbox)], env=env, timeout=60)
    time.sleep(2)
    report["tek_ornek"] = len(set(processes()) - before) == len(new)
    # 5) ARCA kapatılınca (durum dosyasındaki yolla) eklenti yeniden başlatır.
    for pid in new:
        subprocess.run(["taskkill", "/PID", pid, "/T", "/F"], capture_output=True)
    time.sleep(2)
    fourth = asyncio.run(call(env))
    report["kapandiktan_sonra_yeniden_baslatma"] = not fourth.isError
    for pid in set(processes()) - before:
        subprocess.run(["taskkill", "/PID", pid, "/T", "/F"], capture_output=True)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0 if all(v for k, v in report.items() if k not in ("baslatma_sn", "yeni_surec")) and report["yeni_surec"] == 1 else 1)


if __name__ == "__main__":
    main()
