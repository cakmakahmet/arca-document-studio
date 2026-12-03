from io import BytesIO
import fitz
from docx import Document
from backend.rag_core import Chunk, RetrievalIndex, extract_chunks, make_prompt, normalize_text, split_text


def test_pdf_line_wrap_does_not_split_words():
    assert normalize_text('güven-\nlik ilkesi') == 'güvenlik ilkesi'
    assert normalize_text('risk -\n değerlendirme') == 'risk -\n değerlendirme'


def test_split_text_finite_overlap():
    text = ("Türkçe metin araması yapılacaktır. " * 150)
    parts = split_text(text, size=300, overlap=40)
    assert len(parts) > 3
    assert max(map(len, parts)) <= 300


def test_pdf_page_citations():
    pdf = fitz.open()
    pdf.new_page().insert_text((60, 70), "Rapor birinci sayfa: karbon ayak izi.")
    pdf.new_page().insert_text((60, 70), "Rapor ikinci sayfa: enerji tuketimi.")
    chunks, warnings = extract_chunks("rapor.pdf", pdf.tobytes())
    assert len(chunks) == 2
    assert [c.location for c in chunks] == ["Sayfa 1", "Sayfa 2"]
    assert not warnings


def test_scanned_pdf_warning():
    pdf = fitz.open()
    pdf.new_page()
    chunks, warnings = extract_chunks("scan.pdf", pdf.tobytes())
    assert not chunks
    assert any("OCR" in w for w in warnings)


def test_docx_paragraphs():
    doc = Document()
    doc.add_paragraph("Birinci adım proje kapsamı.")
    doc.add_paragraph("İkinci adım bütçe analizi.")
    stream = BytesIO()
    doc.save(stream)
    chunks, warnings = extract_chunks("proje.docx", stream.getvalue())
    assert chunks
    assert "Paragraf" in chunks[0].location
    assert "bütçe" in chunks[0].text
    assert not warnings


def test_search_and_prompt_sources():
    chunks = [Chunk("a.pdf", "Sayfa 3", "Enerji tüketimi 125 kWh olarak kaydedildi.", 1),
              Chunk("b.pdf", "Sayfa 8", "Depoda barkod sistemi uygulanmıştır.", 2)]
    index = RetrievalIndex(chunks)
    results = index.search("enerji tüketimi", limit=2)
    assert results[0].chunk.source == "a.pdf"
    prompt, used = make_prompt("Enerji tüketimi nedir?", results, 10000)
    assert "a.pdf | Sayfa 3" in prompt
    assert len(used) == 2
    prompt2, used2 = make_prompt("Enerji tüketimi nedir?", results, 15)
    assert prompt2 == ""
    assert used2 == []
