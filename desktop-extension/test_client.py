"""Eklenti sunucusunu gerçek bir MCP istemcisiyle (stdio) uçtan uca dener.

ARCA köprüsü açık olmalıdır (ARCA_URL). Kullanım:
  python desktop-extension/test_client.py [sunucu komutu ...]
Varsayılan komut: python desktop-extension/server.py
"""
import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent


async def main():
    command = sys.argv[1:] or [sys.executable, str(HERE / "server.py")]
    params = StdioServerParameters(command=command[0], args=command[1:], env={**os.environ})
    report = {}
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = {t.name: t for t in (await session.list_tools()).tools}
            report["tools"] = sorted(tools)
            report["ui_meta"] = {n: (t.meta or {}).get("ui") for n, t in tools.items() if (t.meta or {}).get("ui")}
            resources = (await session.list_resources()).resources
            report["resources"] = {str(r.uri): r.mimeType for r in resources}
            page = await session.read_resource("ui://arca/kaynaklar.html")
            report["ui_resource"] = {"mime": page.contents[0].mimeType, "html_bytes": len(page.contents[0].text)}

            library = (await session.call_tool("arca_kutuphane", {})).structuredContent
            ids = [d["id"] for d in library["documents"] if d["name"] in ("sozlesme.txt", "yonetmelik.txt", "resmi_yazi.txt")]
            report["library_documents"] = len(library["documents"])
            ready = (await session.call_tool("arca_calisma_seti_hazirla", {"document_ids": ids})).structuredContent
            report["workset"] = ready
            ws = ready["workset_id"]
            found = (await session.call_tool("arca_ara", {"workset_id": ws, "sorgu": "kritik hatalara yanıt süresi"})).structuredContent
            first = found["results"][0]
            report["search_first"] = {"quote": first["quote"], "location": first["location"]["label"], "verified": first["verified"]}
            verify = (await session.call_tool("arca_dogrula", {"workset_id": ws, "alintilar": [
                "Parolalar her doksan günde bir değiştirilecek",
                "Parolalar her otuz günde bir değiştirilecek ve son beş parola yeniden kullanılmayacaktır.",
                "Şirket tüm çalışanlarına ücretsiz araba verir."]})).structuredContent
            report["verify"] = [r["status"] for r in verify["results"]]
            rapor = (await session.call_tool("arca_rapor", {"workset_id": ws, "tur": "decision", "konu": "Uyum"})).structuredContent
            report["report_blocks"] = [b["kind"] for b in rapor["blocks"]]
            failure = await session.call_tool("arca_ara", {"workset_id": "w-yok", "sorgu": "x"})
            report["error_is_reported"] = failure.isError and "Çalışma seti" in failure.content[0].text
    print(json.dumps(report, ensure_ascii=False, indent=2))
    ok = (report["report_blocks"] and report["verify"] == ["exact", "similar", "not_found"]
          and report["search_first"]["verified"] and report["error_is_reported"]
          and report["ui_resource"]["mime"] == "text/html;profile=mcp-app")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    asyncio.run(main())
