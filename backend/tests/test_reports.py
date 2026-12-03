"""Rapor türleri gerçekten farklı içerik üretir; DOCX çıktısı açılır; metin üretilmez."""
from io import BytesIO

import fitz
import pytest
from docx import Document
from fastapi.testclient import TestClient

from backend import api
from backend.reports import AMOUNT, DATE, DURATION, create_report, render_docx, render_html, render_pdf


def finding(text, location):
    return {"text": text, "source": "sozlesme.txt", "location": location, "category": "Temel konular",
            "references": [{"source": "sozlesme.txt", "location": location, "quote": text}]}


FINDINGS = [
    finding("Hizmet Sağlayıcı, Müşterinin sipariş yönetim yazılımının bakım ve teknik destek hizmetini verecektir.", "Madde 1"),
    finding("Sözleşme 1 Ocak 2027 tarihinde başlar ve iki yıl sürer.", "Madde 2"),
    finding("Aylık bakım bedeli 45.000 Türk Lirası artı KDV'dir.", "Madde 3"),
    finding("Kritik hatalara iki saat içinde yanıt verilir ve dört saat içinde geçici çözüm sunulur.", "Madde 4"),
    finding("Taraflar, sözleşme kapsamında öğrendikleri bilgileri gizli tutmakla yükümlüdür.", "Madde 5"),
    finding("Geciken ödemelere aylık yüzde 2 gecikme faizi uygulanır.", "Madde 3"),
    finding("Eğitim yükümlülüğünü yerine getirmeyen işverene 8.500 Türk Lirası idari para cezası verilir.", "Madde 7"),
]
SUMMARY = {"findings": FINDINGS, "overview": FINDINGS[:1], "coverage": "7 tam cümleden 7 kaynaklı cümle seçildi.",
           "chapters": [{"title": "sozlesme.txt", "span": "Satır 1–25", "keywords": [],
                         "subsections": [{"title": "", "findings": FINDINGS}]}]}


def all_texts(report):
    return {i.text for s in report.sections for i in s.items if i.origin == "source"}


def test_extraction_is_verbatim():
    assert AMOUNT.search(FINDINGS[2]["text"]).group(0) == "45.000 Türk Lirası"
    assert DURATION.search(FINDINGS[3]["text"]).group(0).startswith("iki saat")
    assert DATE.search(FINDINGS[1]["text"]).group(0) == "1 Ocak 2027"


def test_templates_differ_and_never_invent_text():
    reports = {t: create_report(t, SUMMARY, ["sozlesme.txt"], []) for t in ("executive", "technical", "decision")}
    kinds = {t: [s.kind for s in r.sections] for t, r in reports.items()}
    assert kinds["executive"][:2] == ["summary", "figures"]
    assert "section" in kinds["technical"] and "figures" not in kinds["technical"]
    assert kinds["decision"][:2] == ["actions", "risks"] and "decision" in kinds["decision"]
    source = {f["text"] for f in FINDINGS}
    for report in reports.values():
        assert all_texts(report) <= source  # her kaynak cümlesi bulgulardan birebir
        for section in report.sections:
            for item in section.items:
                assert not item.value or item.value in item.text
                assert not item.when or item.when in item.text
    figures = next(s for s in reports["executive"].sections if s.kind == "figures")
    assert any(i.value == "45.000 Türk Lirası" for i in figures.items)
    risks = next(s for s in reports["decision"].sections if s.kind == "risks")
    assert any("idari para cezası" in i.text for i in risks.items)
    actions = next(s for s in reports["decision"].sections if s.kind == "actions")
    assert all("ceza" not in i.text for i in actions.items)
    assert len(all_texts(reports["technical"])) == len(FINDINGS)


@pytest.mark.parametrize("template", ["executive", "technical", "decision"])
def test_all_formats_render(template):
    report = create_report(template, SUMMARY, ["sozlesme.txt"], ["sozlesme.txt: 1 sayfa okunamadı"])
    html = render_html(report)
    assert "Kaynaklar" in html and "birebir alınmıştır" in html
    with fitz.open(stream=render_pdf(report), filetype="pdf") as pdf:
        text = " ".join(" ".join(page.get_text() for page in pdf).split())  # dar kartlarda satır kırılır
        assert "45.000 Türk Lirası" in text or template == "decision"
        assert f"{len(pdf)} / {len(pdf)}" in pdf[-1].get_text()
    document = Document(BytesIO(render_docx(report)))
    body = "\n".join(p.text for p in document.paragraphs) + "\n".join(
        cell.text for table in document.tables for row in table.rows for cell in row.cells)
    assert report.title in body and "Kaynaklar" in body
    assert "Kritik hatalara iki saat" in body or template == "executive"


def test_docx_export_endpoint():
    report = create_report("decision", SUMMARY, ["sozlesme.txt"], [])
    response = TestClient(api.app).post("/api/reports/export/docx", json=report.model_dump())
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/vnd.openxmlformats")
    Document(BytesIO(response.content))  # açılabilir olmalı
