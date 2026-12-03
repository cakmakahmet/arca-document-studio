"""Word girdisi: başlık stilleri yapıya, tablolar yerinde; sayfasız belgelerde bölüm tespiti."""
from io import BytesIO

import pytest
from docx import Document
from fastapi.testclient import TestClient

from backend import api, coverage
from backend.rag_core import RetrievalIndex, extract_chunks, heading_level


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("ARCA_NO_LLM_DATA_DIR", str(tmp_path / "cache"))
    api._sessions.clear()
    yield
    api._sessions.clear()


def contract_docx() -> bytes:
    doc = Document()
    doc.add_heading("YAZILIM BAKIM SÖZLEŞMESİ", level=0)
    doc.add_paragraph("Bu sözleşme Alfa Teknoloji ile Beta Lojistik arasında akdedilmiştir. " * 3)
    for number, (title, body) in enumerate([
            ("KONU", "Hizmet Sağlayıcı bakım ve teknik destek hizmetini verecektir."),
            ("ÜCRET", "Aylık bakım bedeli 45.000 Türk Lirası artı KDV'dir."),
            ("HİZMET SEVİYESİ", "Kritik hatalara iki saat içinde yanıt verilir ve dört saat içinde geçici çözüm sunulur."),
            ("GİZLİLİK", "Taraflar ticari bilgileri gizli tutmakla yükümlüdür.")], start=1):
        doc.add_heading(f"MADDE {number} – {title}", level=1)
        doc.add_paragraph((body + " ") * 4)
        if title == "ÜCRET":
            table = doc.add_table(rows=2, cols=2)
            table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Kalem", "Tutar"
            table.rows[1].cells[0].text, table.rows[1].cells[1].text = "Bakım", "45.000 TL"
    output = BytesIO()
    doc.save(output)
    return output.getvalue()


def test_heading_levels():
    assert heading_level("BİRİNCİ BÖLÜM") == 1
    assert heading_level("BÖLÜM 1: DİKKAT NEDEN KISITLI BİR KAYNAKTIR") == 1
    assert heading_level("MADDE 4 – HİZMET SEVİYESİ") == 2
    assert heading_level("Madde 3 – (1) İşveren, çalışanlarına eğitim vermekle yükümlüdür.") == 2
    assert heading_level("GÜNDEM 2: TASARIM GÜNCELLEMESİ") == 2
    assert heading_level("1. YÖNETİCİ ÖZETİ") == 2
    assert heading_level("# Giriş") == 1 and heading_level("## Yöntem") == 2
    assert heading_level("Kritik hatalara iki saat içinde yanıt verilir.") == 0
    assert heading_level("1. Parola politikası: Kurumsal hesap parolaları en az on iki karakterden oluşacak.") == 0


def test_docx_headings_tables_and_chunk_boundaries():
    chunks, _ = extract_chunks("sozlesme.docx", contract_docx())
    text = "\n".join(c.text for c in chunks)
    assert "# MADDE 2 – ÜCRET" in text
    # Tablo, sonda değil kendi maddesinin içinde.
    assert text.index("Kalem | Tutar") < text.index("MADDE 3 – HİZMET SEVİYESİ")
    # Her madde başlığı yeni bir parçanın başında.
    starts = [c.text.split("] ", 1)[1].splitlines()[0] for c in chunks]
    assert sum(s.startswith("# MADDE") for s in starts) == 4


def test_sections_and_search_labels_for_docx():
    client = TestClient(api.app)
    response = client.post("/api/index", files=[("files", ("sozlesme.docx", contract_docx(),
                                                           "application/vnd.openxmlformats-officedocument.wordprocessingml.document"))])
    assert response.status_code == 200, response.text
    session_id = response.json()["session_id"]
    session = api._sessions[session_id]
    structure = coverage.analyse(session.index, ["sozlesme.docx"])
    titles = [s.title for s in structure.content_sections()]
    assert sum(t.startswith("MADDE") for t in titles) == 4, titles
    found = client.post("/api/search", json={"session_id": session_id, "question": "kritik hatalara yanıt süresi", "mode": "search"}).json()
    assert found["sources"][0]["section"] == "MADDE 3 – HİZMET SEVİYESİ"


def test_txt_section_hierarchy_prefers_chapters():
    text = ("İŞ SAĞLIĞI YÖNETMELİĞİ\n\nBİRİNCİ BÖLÜM\nAmaç ve Kapsam\n" + "Madde 1 – (1) Amaç eğitim esaslarını belirlemektir. " * 6 +
            "\n\nİKİNCİ BÖLÜM\nYükümlülükler\n" + "Madde 2 – (1) İşveren eğitim vermekle yükümlüdür. " * 6 +
            "\n\nÜÇÜNCÜ BÖLÜM\nYaptırımlar\n" + "Madde 3 – (1) Aykırılığa idari para cezası verilir. " * 6).encode()
    chunks, _ = extract_chunks("yonetmelik.txt", text)
    structure = coverage.analyse(RetrievalIndex(chunks), ["yonetmelik.txt"])
    titles = [s.title for s in structure.content_sections() if "BÖLÜM" in s.title]
    assert titles == ["BİRİNCİ BÖLÜM — Amaç ve Kapsam", "İKİNCİ BÖLÜM — Yükümlülükler", "ÜÇÜNCÜ BÖLÜM — Yaptırımlar"], titles
