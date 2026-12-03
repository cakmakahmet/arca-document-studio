"""Bundled Tesseract resources, identical paths in source and onefile mode."""
import hashlib
import json
from .resources import resource_path

LANGUAGES = ("tur", "eng", "osd")


def ocr_paths():
    root = resource_path("ocr-assets")
    executable = root / "runtime" / "tesseract.exe"
    tessdata = root / "tessdata"
    for path in (executable, *(tessdata / f"{lang}.traineddata" for lang in LANGUAGES)):
        if not path.is_file():
            raise RuntimeError(f"Yerel OCR dosyası eksik: {path.name}. Uygulama paketini yeniden oluşturun.")
    return executable, tessdata


def verify_assets():
    root = resource_path("ocr-assets")
    ocr_paths()
    manifest = root / "manifest.json"
    if not manifest.is_file():
        raise RuntimeError("OCR bütünlük manifesti eksik; build/prepare_ocr.py çalıştırılmalı.")
    entries = json.loads(manifest.read_text(encoding="utf-8"))
    required = {"runtime/tesseract.exe", *(f"tessdata/{lang}.traineddata" for lang in LANGUAGES)}
    if not required.issubset(entries) or not any(name.endswith(".dll") for name in entries):
        raise RuntimeError("OCR manifesti eksik çalışma zamanı veya dil modeli içeriyor.")
    for name, expected in entries.items():
        path = root / name
        if not path.is_file():
            raise RuntimeError(f"OCR dosyası eksik: {name}")
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != expected:
            raise RuntimeError(f"OCR dosyası bütünlük kontrolünden geçemedi: {name}")
