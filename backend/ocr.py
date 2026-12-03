"""Offline Turkish/English OCR using only the bundled Tesseract executable."""
from __future__ import annotations

import os
import subprocess
from threading import Lock
import fitz

from .ocr_models import LANGUAGES, ocr_paths, verify_assets

_engine_lock = Lock()


def _run_tesseract(arguments: list[str], image: bytes | None = None) -> str:
    executable, tessdata = ocr_paths()
    env = os.environ.copy()
    # Never resolve Tesseract or its models from the target machine's PATH.
    env["TESSDATA_PREFIX"] = str(tessdata)
    env["OMP_THREAD_LIMIT"] = "2"
    env["PATH"] = str(executable.parent) + os.pathsep + str(
        os.path.join(os.environ.get("SystemRoot", "C:/Windows"), "System32")
    )
    try:
        result = subprocess.run(
            [str(executable), *arguments],
            input=image, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=executable.parent, env=env, timeout=90,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("OCR sayfa işlemi 90 saniye içinde tamamlanamadı.") from exc
    if result.returncode:
        raise RuntimeError("Tesseract OCR hatası: " + result.stderr.decode("utf-8", errors="replace").strip()[:1500])
    return result.stdout.decode("utf-8", errors="replace").strip()


def validate_models() -> None:
    """Check every bundled asset and let Tesseract inspect the local language set."""
    verify_assets()
    with _engine_lock:
        available = _run_tesseract(["--list-langs"]).splitlines()
        missing = set(LANGUAGES) - {line.strip() for line in available}
        if missing:
            raise RuntimeError("OCR dilleri yüklenemedi: " + ", ".join(sorted(missing)))
        # Real inference loads and validates both recognition models, not just filenames.
        with fitz.open() as document:
            page = document.new_page(width=500, height=100)
            page.insert_text((20, 55), "ARCA Document Studio 125", fontsize=24)
            text = _recognize(page)
        if "125" not in text or "ARCA" not in text:
            raise RuntimeError("Tesseract başlangıç OCR kontrolü başarısız: " + text)


def _recognize(page: fitz.Page) -> str:
    rect = page.rect
    if rect.is_infinite or rect.is_empty:
        return ""
    scale = min(3.0, (12_000_000 / max(1.0, rect.width * rect.height)) ** 0.5)
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB, alpha=False)
    return _run_tesseract(
        ["stdin", "stdout", "-l", "tur+eng", "--psm", "3"],
        pix.tobytes("png"),
    )


def extract_page_text(page: fitz.Page) -> str:
    with _engine_lock:
        return _recognize(page)


def needs_ocr(page: fitz.Page, text: str) -> bool:
    """Skip native text pages and scans already covered by a searchable text layer."""
    images = page.get_image_info()
    if not text.strip():
        return bool(images or page.get_drawings())
    words = page.get_text("words")
    for info in images:
        rect = fitz.Rect(info["bbox"]) & page.rect
        # Ignore small decorations/logos. Mixed documents with substantial scans remain eligible.
        if rect.is_empty or rect.get_area() < page.rect.get_area() * 0.05:
            continue
        covered_words = [word for word in words if rect.contains(fitz.Point(
            (word[0] + word[2]) / 2, (word[1] + word[3]) / 2))]
        text_height = (max(w[3] for w in covered_words) - min(w[1] for w in covered_words)) if covered_words else 0
        if len(covered_words) < 8 or text_height < rect.height * 0.2:
            return True
    return False
