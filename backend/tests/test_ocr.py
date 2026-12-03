"""Real raster PDF OCR plus mixed-page and explicit failure regressions."""
from io import BytesIO
import os
from pathlib import Path
from unittest.mock import patch

import fitz
from PIL import Image, ImageDraw, ImageFont

from backend.ocr import extract_page_text, validate_models
from backend.rag_core import extract_chunks


def scanned_pdf() -> bytes:
    # A generated fixture has no hidden PDF text layer.
    font_path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts/arial.ttf"
    if not font_path.is_file():
        font_path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    image = Image.new("RGB", (2000, 800), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(font_path), 48)
    for y, text in enumerate(("ARCA Türkçe belge arşivi", "Çığ, öğüt, şüphe, İŞLEM, ÇÖZÜM, ŞİRKET, IĞDIR", "Enerji tüketimi 125 kWh olarak ölçüldü.", "English document: energy consumption is 125 kWh.")):
        draw.text((70, 70 + 130 * y), text, font=font, fill="black")
    stream = BytesIO()
    image.save(stream, format="PNG")
    with fitz.open() as doc:
        doc.new_page().insert_text((50, 80), "Normal PDF first page.")
        page = doc.new_page(width=1000, height=400)
        page.insert_image(page.rect, stream=stream.getvalue())
        return doc.tobytes()


def test_real_offline_turkish_ocr():
    # No network connection is allowed even during lazy model initialization.
    with patch("socket.socket.connect", side_effect=AssertionError("OCR attempted network access")):
        validate_models()
        chunks, warnings = extract_chunks("tarama.pdf", scanned_pdf())
    recognized = " ".join(c.text for c in chunks if c.location == "Sayfa 2")
    assert "125" in recognized
    assert "Türkçe" in recognized
    assert "tüketimi" in recognized
    assert set("çğıİöşüÇĞIÖŞÜ").issubset(set(recognized)), recognized
    assert "English document" in recognized
    assert "energy consumption" in recognized
    assert {c.location for c in chunks} == {"Sayfa 1", "Sayfa 2"}
    assert all(c.source == "tarama.pdf" for c in chunks)
    assert any("1 sayfa çevrimdışı OCR" in w for w in warnings)


def mixed_pdf():
    with fitz.open(stream=scanned_pdf(), filetype="pdf") as doc:
        doc[1].insert_text((10, 15), "Reliable text layer " * 8, fontsize=6)
        return doc.tobytes()


def test_mixed_page_ocr_even_with_long_text_layer():
    with patch("backend.ocr.extract_page_text", return_value="Görsel içindeki enerji tüketimi 125") as ocr:
        chunks, _ = extract_chunks("karma.pdf", mixed_pdf())
    ocr.assert_called_once()
    assert any(c.location == "Sayfa 2" and "125" in c.text for c in chunks)


def test_failed_ocr_keeps_text_and_reports_page():
    with patch("backend.ocr.extract_page_text", side_effect=RuntimeError("missing model")):
        chunks, warnings = extract_chunks("karma.pdf", mixed_pdf())
    assert any("Reliable" in c.text for c in chunks)
    assert any("Sayfa 2" in w and "OCR çalışmadı" in w for w in warnings)


def test_empty_ocr_reports_partial_content():
    with patch("backend.ocr.extract_page_text", return_value=""):
        _, warnings = extract_chunks("karma.pdf", mixed_pdf())
    assert any("Sayfa 2" in w and "tanıyamadı" in w for w in warnings)


def test_rendered_page_handles_empty_ocr_result():
    with fitz.open() as doc:
        page = doc.new_page()
        with patch("backend.ocr._run_tesseract", return_value=""):
            assert extract_page_text(page) == ""


def test_native_text_page_never_runs_ocr():
    with fitz.open() as doc:
        doc.new_page().insert_text((50, 80), "Native energy report 125 kWh.")
        with patch("backend.ocr.extract_page_text") as ocr:
            chunks, _ = extract_chunks("native.pdf", doc.tobytes())
        ocr.assert_not_called()
        assert "125" in chunks[0].text


def test_searchable_scan_skips_ocr():
    with fitz.open(stream=scanned_pdf(), filetype="pdf") as doc:
        for y in (80, 160, 240):
            doc[1].insert_text((50, y), "Existing searchable layer covering the scanned image")
        with patch("backend.ocr.extract_page_text") as ocr:
            extract_chunks("searchable.pdf", doc.tobytes())
        ocr.assert_not_called()
