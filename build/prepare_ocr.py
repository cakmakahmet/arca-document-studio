"""Stage the installed Windows Tesseract runtime; never download at app runtime."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.ocr_models import LANGUAGES


def main():
    source = Path(os.environ.get("TESSERACT_BUILD_DIR", "C:/Program Files/Tesseract-OCR"))
    assets = ROOT / "ocr-assets"
    runtime = assets / "runtime"
    if not (source / "tesseract.exe").is_file():
        raise RuntimeError(f"Build bilgisayarında Tesseract bulunamadı: {source}")
    runtime.mkdir(parents=True, exist_ok=True)
    binaries = [source / "tesseract.exe", *source.glob("*.dll")]
    if len(binaries) < 2:
        raise RuntimeError("Tesseract DLL dosyaları bulunamadı.")
    for path in binaries:
        shutil.copy2(path, runtime / path.name)
    if (source / "doc").is_dir():
        shutil.copytree(source / "doc", assets / "licenses", dirs_exist_ok=True)
    paths = [runtime / path.name for path in binaries]
    paths += [assets / "tessdata" / f"{lang}.traineddata" for lang in LANGUAGES]
    manifest = {}
    for path in paths:
        if not path.is_file():
            raise RuntimeError(f"OCR dosyası eksik: {path}")
        with path.open("rb") as stream:
            manifest[path.relative_to(assets).as_posix()] = hashlib.file_digest(stream, "sha256").hexdigest()
    (assets / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    from backend.ocr import validate_models
    validate_models()
    print(f"Bundled Tesseract verified: {len(binaries)} runtime files; tur, eng, osd; real OCR OK.")


if __name__ == "__main__":
    main()
