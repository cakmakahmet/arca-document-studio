"""Kütüphane: klasörler, yükleme, seçime göre indeksleme ve istatistikler."""
import time

import pytest
from fastapi.testclient import TestClient

from backend import api


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("ARCA_NO_LLM_DATA_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("ARCA_LIBRARY_DIR", str(tmp_path / "library"))
    api._sessions.clear()
    yield
    api._sessions.clear()


@pytest.fixture
def client():
    return TestClient(api.app)


SOZLESME = "MADDE 4 – HİZMET SEVİYESİ\nKritik hatalara iki saat içinde yanıt verilir ve dört saat içinde geçici çözüm sunulur.\n".encode()
YONETMELIK = "Madde 7 – (1) Eğitim yükümlülüğünü yerine getirmeyen işverene çalışan başına 8.500 Türk Lirası idari para cezası verilir.\n".encode()


def upload(client, files, folder_id=None, index=False):
    data = {"folder_id": folder_id} if folder_id else {}
    response = client.post(f"/api/library/documents?index={'true' if index else 'false'}",
                           files=[("files", (name, content, "text/plain")) for name, content in files], data=data)
    assert response.status_code == 200, response.text
    return response.json()


def wait(client, job_id, limit=30):
    end = time.time() + limit
    while time.time() < end:
        status = client.get(f"/api/jobs/{job_id}").json()
        if status["stage"] in ("completed", "failed", "cancelled"):
            return status
        time.sleep(0.1)
    raise AssertionError("indeksleme zaman aşımı")


def test_folders_crud_and_reserved_name(client):
    created = client.post("/api/library/folders", json={"name": "Sözleşmeler"})
    assert created.status_code == 201
    folder = created.json()
    assert client.post("/api/library/folders", json={"name": "sözleşmeler"}).status_code == 422  # büyük/küçük harf duyarsız
    assert client.post("/api/library/folders", json={"name": "Diğer"}).status_code == 422
    renamed = client.patch(f"/api/library/folders/{folder['id']}", json={"name": "Anlaşmalar"}).json()
    assert renamed["name"] == "Anlaşmalar"
    names = [f["name"] for f in client.get("/api/library/folders").json()["folders"]]
    assert names == ["Anlaşmalar", "Diğer"]  # Diğer daima sonda


def test_upload_dedupe_and_unique_names(client):
    folder = client.post("/api/library/folders", json={"name": "Sözleşmeler"}).json()
    first = upload(client, [("sozlesme.txt", SOZLESME)], folder["id"])
    assert len(first["added"]) == 1 and first["added"][0]["folder"] == "Sözleşmeler"
    assert first["added"][0]["state"] == "not_indexed"
    again = upload(client, [("baska_ad.txt", SOZLESME)])
    assert again["added"] == [] and again["existing"][0]["id"] == first["added"][0]["id"]
    clash = upload(client, [("sozlesme.txt", YONETMELIK)])
    assert clash["added"][0]["name"] == "sozlesme (2).txt"
    bad = upload(client, [("resim.png", b"x")])
    assert bad["added"] == [] and "Desteklenmeyen" in bad["failed"][0]


def test_index_from_library_then_search(client):
    added = upload(client, [("sozlesme.txt", SOZLESME), ("yonetmelik.txt", YONETMELIK)])["added"]
    response = client.post("/api/library/index", json={"document_ids": [d["id"] for d in added]})
    assert response.status_code == 202
    status = wait(client, response.json()["job_id"])
    assert status["stage"] == "completed", status
    session_id = status["result"]["session_id"]
    states = {d["name"]: d["state"] for d in client.get("/api/library/documents").json()["documents"]}
    assert states == {"sozlesme.txt": "searchable", "yonetmelik.txt": "searchable"}
    found = client.post("/api/search", json={"session_id": session_id, "question": "kritik hatalara yanıt süresi"}).json()
    assert found["sources"][0]["source"] == "sozlesme.txt"
    # Aynı seçim ikinci kez: içerik önbellekte, yeniden çıkarma yapılmaz ve sonuç aynı oturuma çıkar.
    again = wait(client, client.post("/api/library/index", json={"document_ids": [d["id"] for d in added]}).json()["job_id"])
    assert again["result"]["session_id"] == session_id


def test_upload_and_index_directly(client):
    result = upload(client, [("sozlesme.txt", SOZLESME)], index=True)
    assert "job_id" in result
    assert wait(client, result["job_id"])["stage"] == "completed"


def test_move_delete_and_folder_removal(client):
    folder = client.post("/api/library/folders", json={"name": "Mevzuat"}).json()
    doc = upload(client, [("yonetmelik.txt", YONETMELIK)])["added"][0]
    assert doc["folder"] == "Diğer"
    moved = client.patch(f"/api/library/documents/{doc['id']}", json={"folder_id": folder["id"]}).json()
    assert moved["folder"] == "Mevzuat"
    assert client.delete(f"/api/library/folders/{folder['id']}").status_code == 200
    assert client.get("/api/library/documents?folder=other").json()["documents"][0]["id"] == doc["id"]
    assert client.delete(f"/api/library/documents/{doc['id']}").status_code == 200
    assert client.get("/api/library/documents").json()["documents"] == []
    assert client.delete(f"/api/library/documents/{doc['id']}").status_code == 422


def test_stats(client):
    folder = client.post("/api/library/folders", json={"name": "Sözleşmeler"}).json()
    upload(client, [("sozlesme.txt", SOZLESME)], folder["id"])
    upload(client, [("yonetmelik.txt", YONETMELIK)])
    stats = client.get("/api/library/stats").json()
    assert stats["documents"] == 2 and stats["searchable"] == 0
    assert stats["size_bytes"] == len(SOZLESME) + len(YONETMELIK)
    assert stats["states"]["not_indexed"] == 2
    assert {f["name"]: f["count"] for f in stats["by_folder"]} == {"Sözleşmeler": 1, "Diğer": 1}
    assert stats["by_type"] == [{"type": "txt", "count": 2, "size_bytes": stats["size_bytes"]}]
