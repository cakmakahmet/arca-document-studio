"""End-to-end MCP stdio smoke with isolated real ARCA API and bilingual documents."""
import asyncio
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]

async def check(url):
    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "plugin/server.py")],
                                   env={**os.environ, "ARCA_API_URL": url})
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            assert len(tools.tools) == 8
            async def call(name, **args):
                result = await session.call_tool(name, args)
                assert not result.isError, result
                return json.loads(result.content[0].text)
            assert (await call("arca_health"))["status"] == "ok"
            assert (await call("arca_latest_session"))["session"] is None
            await call("arca_list_folders")
            with httpx.Client(base_url=url, trust_env=False) as client:
                upload = client.post("/api/library/documents", files=[
                    ("files", ("tr.txt", "Ankara projesinin teslim tarihi 15 Mayis. Projenin butcesi 250000 liradir.".encode(), "text/plain")),
                    ("files", ("en.txt", b"The London project delivery date is 20 June. Its budget is 450000 pounds.", "text/plain"))])
                upload.raise_for_status()
                ids = [d["id"] for d in upload.json()["added"]]
            docs = await call("arca_list_documents")
            assert len(docs["documents"]) == 2
            started = await call("arca_index_documents", document_ids=ids)
            async def wait(job_id):
                for _ in range(120):
                    result = await call("arca_job_status", job_id=job_id)
                    if result["stage"] == "completed":
                        return result["result"]
                    assert result["stage"] not in {"failed", "cancelled"}, result
                    await asyncio.sleep(.25)
                raise AssertionError("job timeout")
            indexed = await wait(started["job_id"])
            sid = indexed["session_id"]
            for question, name, evidence in [("Ankara teslim tarihi", "tr.txt", "15 Mayis"),
                                              ("London delivery date", "en.txt", "20 June")]:
                found = await call("arca_search", session_id=sid, question=question, documents=[name])
                assert found["sources"], found
                assert all(s["source"] == name and s["location"] for s in found["sources"])
                assert evidence in str(found)
            await call("arca_search", session_id=sid, question="Whole document", mode="overview")
            summary = await call("arca_summarize", session_id=sid, documents=["tr.txt"])
            assert await wait(summary["job_id"])
            for name, args in [("arca_index_documents", {"document_ids":[]}),
                               ("arca_search", {"session_id":sid, "question":"x", "top_k":21}),
                               ("arca_search", {"session_id":"missing", "question":"x"})]:
                assert (await session.call_tool(name, args)).isError
            print("PASS: 8 tools; MCP initialization; real TR/EN indexing/search/citations; overview; summary; invalid input/session")

def main():
    with tempfile.TemporaryDirectory(prefix="arca-mcp-test-") as tmp:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        env = {**os.environ, "ARCA_NO_LLM_DATA_DIR": str(Path(tmp)/"data"),
               "ARCA_LIBRARY_DIR": str(Path(tmp)/"library")}
        with open(Path(tmp)/"api.log", "w+", encoding="utf-8") as log:
            process = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.api:app",
                                        "--host", "127.0.0.1", "--port", str(port)],
                                       cwd=ROOT, env=env, stdout=log, stderr=log)
            try:
                for _ in range(120):
                    try:
                        with httpx.Client(trust_env=False) as client:
                            if client.get(url+"/api/health").status_code == 200:
                                break
                    except httpx.RequestError:
                        pass
                    if process.poll() is not None:
                        log.seek(0)
                        raise RuntimeError(log.read())
                    time.sleep(.25)
                else:
                    raise RuntimeError("API startup timeout")
                asyncio.run(check(url))
            finally:
                process.terminate()
                process.wait(timeout=15)

if __name__ == "__main__":
    main()
