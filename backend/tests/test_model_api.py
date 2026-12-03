"""Bulut modeli: sırayla otomatik geçiş, LLM'siz geri dönüş, cümle doğrulaması, anahtar saklama.

Gerçek ağa çıkılmaz; sağlayıcılar httpx.MockTransport ile taklit edilir."""
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import api, model_api

SOZLESME = ("YAZILIM BAKIM SÖZLEŞMESİ\n\nMADDE 3 – ÜCRET VE ÖDEME\nAylık bakım bedeli 45.000 Türk Lirası artı KDV'dir. "
            "Faturalar her ayın ilk iş günü kesilir.\n\nMADDE 4 – HİZMET SEVİYESİ\nKritik hatalara iki saat içinde yanıt "
            "verilir ve dört saat içinde geçici çözüm sunulur. Kritik olmayan hatalara bir iş günü içinde yanıt verilir.\n").encode()

ANSWER = ("Kritik hatalara iki saat içinde yanıt verilir [1]. "
          "Dört saat içinde geçici çözüm sunulur [1].")


class FakeNetwork:
    """Sağlayıcı adresine göre sırayla verilen cevapları döndürür ve gelen istekleri kaydeder."""

    def __init__(self, plan):
        self.plan = {host: list(responses) for host, responses in plan.items()}
        self.calls = []

    def __call__(self, request: httpx.Request):
        host = request.url.host
        body = json.loads(request.content) if request.content else {}
        self.calls.append((host, request.url.path, body, request.headers.get("authorization")))
        queue = self.plan.get(host) or [httpx.Response(500)]
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        return item


def ok(text=ANSWER):
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": text}}]})


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("ARCA_NO_LLM_DATA_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("ARCA_LIBRARY_DIR", str(tmp_path / "library"))
    provision = tmp_path / "arca-model.json"
    provision.write_text(json.dumps({"providers": [{"id": "groq", "key": "gsk_kurulum_anahtari_1234"},
                                                   {"id": "gemini", "key": "AIza_kurulum_anahtari_5678"}]}), encoding="utf-8")
    monkeypatch.setenv("ARCA_MODEL_CONFIG", str(provision))
    model_api._blocked.clear()
    model_api._discovered.clear()
    api._sessions.clear()

    def network(plan):
        fake = FakeNetwork(plan)
        monkeypatch.setattr(model_api, "transport", httpx.MockTransport(fake))
        return fake

    client = TestClient(api.app)
    yield client, network, provision
    api._sessions.clear()
    model_api._blocked.clear()


def session_id(client):
    doc = client.post("/api/library/documents", files=[("files", ("sozlesme.txt", SOZLESME, "text/plain"))]).json()["added"][0]
    job_id = client.post("/api/library/index", json={"document_ids": [doc["id"]]}).json()["job_id"]
    end = time.time() + 30
    while time.time() < end:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["stage"] in ("completed", "failed"):
            break
        time.sleep(0.1)
    assert job["stage"] == "completed", job
    return job["result"]["session_id"]


GROQ, GEMINI = "api.groq.com", "generativelanguage.googleapis.com"


def test_kotasi_dolan_saglayici_otomatik_atlanir(setup):
    client, network, _ = setup
    fake = network({GROQ: [httpx.Response(429, headers={"retry-after": "7200"}, json={"error": {"message": "tokens per day"}})],
                    GEMINI: [ok()]})
    sid = session_id(client)
    reply = client.post("/api/ask", json={"session_id": sid, "question": "kritik hatalara yanıt süresi"}).json()
    assert reply["provider"] == "Google Gemini"
    assert [a["outcome"] for a in reply["attempts"]] == ["kota doldu", "cevap verdi"]
    assert reply["unsupported"] == 0 and {s["status"] for s in reply["sentences"]} == {"dayanakli"}
    # Modele yalnızca alıntılar gider; belge adı ve soru var, sınır aşılmaz.
    host, path, body, auth = fake.calls[-1]
    assert path.endswith("/chat/completions") and auth == "Bearer AIza_kurulum_anahtari_5678"
    assert "kritik hatalara yanıt süresi" in body["messages"][1]["content"]
    assert len(body["messages"][1]["content"]) < model_api.CONTEXT_CHARS + 500
    # Kotası dolan sağlayıcı bekleme süresince hiç denenmez.
    before = len([c for c in fake.calls if c[0] == GROQ])
    again = client.post("/api/ask", json={"session_id": sid, "question": "aylık bakım bedeli"}).json()
    assert again["provider"] == "Google Gemini"
    assert again["attempts"][0]["outcome"].startswith("beklemede")
    assert len([c for c in fake.calls if c[0] == GROQ]) == before


def test_hepsi_basarisizsa_llmsiz_alintilar_doner(setup):
    client, network, _ = setup
    network({GROQ: [httpx.ConnectError("ağ yok")], GEMINI: [httpx.Response(503)]})
    sid = session_id(client)
    reply = client.post("/api/ask", json={"session_id": sid, "question": "kritik hatalara yanıt süresi"})
    assert reply.status_code == 200
    data = reply.json()
    assert data["answer"] is None and data["sources"] and "MADDE 4" in data["sources"][0]["text"]
    assert [a["outcome"] for a in data["attempts"]] == ["bağlantı kurulamadı", "sağlayıcı hatası"]


def test_anahtar_yoksa_kapali_ve_ag_kullanilmaz(setup):
    client, network, provision = setup
    provision.unlink()
    fake = network({})
    sid = session_id(client)
    settings = client.get("/api/model/settings").json()
    assert settings["enabled"] is False and not any(p["has_key"] for p in settings["providers"])
    data = client.post("/api/ask", json={"session_id": sid, "question": "kritik hatalara yanıt süresi"}).json()
    assert data["answer"] is None and data["sources"] and fake.calls == []


def test_ayarlar_anahtari_aciga_vermez_ve_sirayi_degistirir(setup):
    client, network, _ = setup
    settings = client.get("/api/model/settings").json()
    assert settings["enabled"] is True
    assert [p["id"] for p in settings["providers"]] == ["groq", "gemini"]
    assert all(p["key_origin"] == "kurulum" for p in settings["providers"])
    assert "kurulum_anahtari" not in json.dumps(settings)
    updated = client.put("/api/model/settings", json={"order": ["gemini", "groq"],
                                                      "providers": {"groq": {"key": "gsk_kullanici_9999"}}}).json()
    # Kişisel anahtar önce, aynı sağlayıcının ortak anahtarı hemen ardından denenir.
    assert [p["id"] for p in updated["providers"]] == ["gemini", "groq", "groq-ortak"]
    groq = next(p for p in updated["providers"] if p["id"] == "groq")
    assert groq["key_origin"] == "kullanici" and groq["key_hint"] == "…9999"
    stored = (model_api._settings_path()).read_text(encoding="utf-8")
    assert "gsk_kullanici_9999" not in stored  # Windows'ta DPAPI ile şifreli
    assert client.put("/api/model/settings", json={"providers": {"groq": {"base_url": "http://kotu"}}}).status_code == 422


def test_kisisel_anahtarin_kotasi_dolunca_ortak_anahtara_gecilir(setup, monkeypatch):
    client, network, _ = setup
    client.put("/api/model/settings", json={"providers": {"groq": {"key": "gsk_kisisel_1111"}}})
    replies = {"Bearer gsk_kisisel_1111": httpx.Response(429, headers={"retry-after": "7200"}),
               "Bearer gsk_kurulum_anahtari_1234": ok()}
    seen = []

    def handler(request):
        seen.append(request.headers["authorization"])
        return replies.get(request.headers["authorization"], httpx.Response(500))

    monkeypatch.setattr(model_api, "transport", httpx.MockTransport(handler))
    sid = session_id(client)
    data = client.post("/api/ask", json={"session_id": sid, "question": "kritik hatalara yanıt süresi"}).json()
    assert seen == ["Bearer gsk_kisisel_1111", "Bearer gsk_kurulum_anahtari_1234"]
    assert data["provider"] == "Groq (ortak anahtar)"


def test_model_bulunamazsa_listeden_secilir(setup):
    client, network, _ = setup
    fake = network({GROQ: [httpx.Response(404, json={"error": {"message": "model not found"}}),
                           httpx.Response(200, json={"data": [{"id": "llama-3.3-70b-versatile"}, {"id": "openai/gpt-oss-120b-v2"}]}),
                           ok()]})
    sid = session_id(client)
    data = client.post("/api/ask", json={"session_id": sid, "question": "kritik hatalara yanıt süresi"}).json()
    assert data["provider"] == "Groq" and data["model"] == "openai/gpt-oss-120b-v2"
    assert fake.calls[-1][2]["model"] == "openai/gpt-oss-120b-v2"


def test_cumle_dogrulamasi():
    used = [{"number": 1, "text": "Kritik hatalara iki saat içinde yanıt verilir ve dört saat içinde geçici çözüm sunulur."},
            {"number": 2, "text": "Aylık bakım bedeli 45.000 Türk Lirası artı KDV'dir."}]
    answer = ("Kritik hatalara iki saat içinde yanıt verilir [1]. Aylık bedel 60.000 Türk Lirasıdır [2]. "
              "Sözleşme her yıl otomatik olarak yenilenir ve fesih bildirimi gerekir. Belgelerde ceza bilgisi yer almıyor.")
    statuses = [s["status"] for s in model_api.verify_answer(answer, used)]
    assert statuses == ["dayanakli", "zayif", "kaynaksiz", "bilgi"]
    assert model_api.verify_answer("Ücret 45.000 TL artı KDV [1, 2].", used)[0]["citations"] == [1, 2]
    # Atıf çıkarılınca noktadan önce boşluk kalmaz.
    assert model_api.verify_answer("Kritik hatalara iki saat içinde yanıt verilir [1].", used)[0]["text"].endswith("verilir.")


def test_anahtar_saklama_geri_donusu():
    stored = model_api.protect_key("gizli-anahtar-123")
    assert "gizli-anahtar-123" not in stored
    assert model_api.reveal_key(stored) == "gizli-anahtar-123"
    assert model_api.reveal_key("dpapi:bozuk") == ""
