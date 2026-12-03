"""Eklenti köprüsü (v1): docs/ARCA_Word_Eklentisi_Tasarim.md §4 sözleşmesi."""
import time

import pytest
from fastapi.testclient import TestClient

from backend import api

SOZLESME = ("YAZILIM BAKIM SÖZLEŞMESİ\n\nTARAFLAR\nBu sözleşme Alfa ile Beta arasında akdedilmiştir.\n\n"
            "MADDE 3 – ÜCRET VE ÖDEME\nAylık bakım bedeli 45.000 Türk Lirası artı KDV'dir. Faturalar her ayın ilk iş günü kesilir.\n\n"
            "MADDE 4 – HİZMET SEVİYESİ\nKritik hatalara iki saat içinde yanıt verilir ve dört saat içinde geçici çözüm sunulur. "
            "Kritik olmayan hatalara bir iş günü içinde yanıt verilir.\n\n"
            "MADDE 5 – GİZLİLİK\nTaraflar, sözleşme kapsamında öğrendikleri ticari ve teknik bilgileri gizli tutmakla yükümlüdür.\n").encode()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("ARCA_NO_LLM_DATA_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("ARCA_LIBRARY_DIR", str(tmp_path / "library"))
    api._sessions.clear()
    yield TestClient(api.app)
    api._sessions.clear()


def ready_workset(client):
    doc = client.post("/api/library/documents", files=[("files", ("sozlesme.txt", SOZLESME, "text/plain"))]).json()["added"][0]
    listed = client.get("/api/v1/library/documents").json()["documents"]
    assert listed[0]["state"] == "not_indexed"
    created = client.post("/api/v1/worksets", json={"document_ids": [doc["id"]]}).json()
    assert created["to_index"] == [doc["id"]]
    end = time.time() + 30
    while time.time() < end:
        job = client.get(f"/api/v1/jobs/{created['job_id']}").json()
        if job["status"] != "running":
            break
        time.sleep(0.1)
    assert job["status"] == "done", job
    return created["workset_id"], doc


def test_health_and_folders(client):
    health = client.get("/api/v1/health").json()
    assert health["status"] == "ok" and health["library"] == {"documents": 0, "searchable": 0}
    assert client.get("/api/v1/library/folders").json()["folders"][-1]["name"] == "Diğer"


def test_search_returns_focused_sentence_with_section(client):
    workset, doc = ready_workset(client)
    body = client.post("/api/v1/search", json={"workset_id": workset, "query": "kritik hatalara yanıt süresi"}).json()
    first = body["results"][0]
    assert first["quote"] == "Kritik hatalara iki saat içinde yanıt verilir ve dört saat içinde geçici çözüm sunulur."
    assert first["document_id"] == doc["id"] and first["verified"] is True
    assert "MADDE 4 – HİZMET SEVİYESİ" in first["location"]["label"]
    prompt = client.post("/api/v1/prompt", json={"workset_id": workset, "search_id": body["search_id"],
                                                 "request": "Yanıt sürelerini madde madde açıkla.", "source_ns": [1]}).json()
    assert "[KAYNAK 1]" in prompt["prompt"] and prompt["task_label"] == "Hüküm ve yükümlülük incelemesi"


def test_verify_exact_similar_not_found(client):
    workset, _ = ready_workset(client)
    body = client.post("/api/v1/verify", json={"workset_id": workset, "quotes": [
        {"id": "a", "text": "“Kritik hatalara iki saat içinde yanıt verilir”"},
        {"id": "b", "text": "Kritik hatalara üç saat içinde yanıt verilir ve dört saat içinde geçici çözüm sunulur."},
        {"id": "c", "text": "Sözleşme her yıl otomatik olarak Mars kolonisine devredilir."}]}).json()
    status = {r["id"]: r["status"] for r in body["results"]}
    assert status == {"a": "exact", "b": "similar", "c": "not_found"}
    assert body["results"][0]["match"]["document_name"] == "sozlesme.txt"


def test_reports_blocks(client):
    workset, _ = ready_workset(client)
    report = client.post("/api/v1/reports", json={"workset_id": workset, "type": "decision", "topic": "Hizmet koşulları"}).json()
    kinds = [b["kind"] for b in report["blocks"]]
    assert "action_table" in kinds and report["title"] == "Hizmet koşulları" and report["references"]


def test_highlights_of_open_document(client):
    paragraphs = [{"index": 0, "text": "Q3 Enerji Raporu", "heading_level": 1},
                  {"index": 1, "text": "Üçüncü çeyrekte toplam elektrik tüketimi 1.482 MWh olarak gerçekleşmiş ve geçen yıla göre azalmıştır. " * 2},
                  {"index": 2, "text": "Bulgular", "heading_level": 1},
                  {"index": 3, "text": "Kompresörlerin boşta çalışma oranı yüzde 22 olarak ölçülmüş ve yıllık israfa yol açmaktadır. " * 2},
                  {"index": 4, "text": "", "table": [["Bina", "Pay"], ["Merkez", "%41"]]}]
    body = client.post("/api/v1/highlights", json={"title": "Q3", "paragraphs": paragraphs}).json()
    items = [i for s in body["sections"] for i in s["items"]]
    assert items and all(i["paragraph_index"] in (1, 3) for i in items)
    assert any(f["value"].startswith("1.482") for f in body["figures"])


def test_error_shape(client):
    response = client.post("/api/v1/search", json={"workset_id": "w-yok", "query": "x"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "unknown_workset"
    assert client.get("/api/jobs/yok").json() == {"detail": "İşlem bulunamadı."}  # eski biçim korunur
