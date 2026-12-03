"""Validate onedir contents and produce an ordinary, unencrypted distribution ZIP."""
from pathlib import Path
import hashlib
import json
import zipfile
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PACKAGE = Path(os.environ.get('ARCA_PACKAGE_DIR', str(ROOT / 'dist/ARCA_Document_Studio_AI'))).resolve()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    internal = PACKAGE / "_internal"
    if (internal / 'llm-assets').exists():
        raise RuntimeError('Yerel üretken model varlıkları bulut AI paketine giremez.')
    embeddings = internal / 'embedding-assets'
    embedding_manifest = json.loads((embeddings / 'manifest.json').read_text(encoding='utf-8'))
    semantic = (embeddings / 'model.onnx').is_file()
    for name, expected in embedding_manifest.items():
        asset = embeddings / name
        if not asset.is_file() and not semantic:
            print('Sözcüksel arama paketi: isteğe bağlı E5 varlığı yok: ' + name)
            continue
        if digest(asset) != expected:
            raise RuntimeError('E5 package hash mismatch: ' + name)
    if semantic and (not list((internal / 'tokenizers').glob('*.pyd')) or not list((internal / 'onnxruntime/capi').glob('*.pyd'))):
        raise RuntimeError('Missing tokenizer/ONNX native runtime')
    for path in (PACKAGE / "ARCA_Document_Studio.exe", internal / "python312.dll"):
        if not path.is_file():
            raise RuntimeError(f"Missing runtime: {path}")
    assets = internal / "ocr-assets"
    manifest = json.loads((assets / "manifest.json").read_text(encoding="utf-8"))
    required = {"runtime/tesseract.exe", *(f"tessdata/{lang}.traineddata" for lang in ("tur", "eng", "osd"))}
    if not required.issubset(manifest) or not any(name.endswith(".dll") for name in manifest):
        raise RuntimeError("Incomplete OCR manifest")
    for name, expected in manifest.items():
        if digest(assets / name) != expected:
            raise RuntimeError(f"OCR hash mismatch: {name}")
    web = ROOT / "frontend/dist/arca-document-studio/browser"
    for source in web.rglob("*"):
        if source.is_file() and digest(source) != digest(internal / "web" / source.relative_to(web)):
            raise RuntimeError(f"Web asset mismatch: {source}")
    if not (internal / "web/index.html").is_file():
        raise RuntimeError("Missing Angular entrypoint")
    (PACKAGE / "KULLANIM.txt").write_text(
        "ARCA Document Studio - Windows x64\n\n"
        "ZIP dosyasinin tamamini bir klasore cikarin. ARCA_Document_Studio.exe dosyasini acin.\n"
        "_internal klasorunu silmeyin veya EXE'den ayirmayin; yalnizca EXE'yi kopyalamayin.\n"
        "Python, Node.js, Tesseract, Ollama veya LM Studio kurulumu gerekmez.\n"
        "OCR, kalici indeks ve kaynak arama bu bilgisayarda calisir.\nYapay zeka cevabi icin internet ve Ayarlar ekranindan API anahtari gerekir.\n"
        "Kapatmak icin sistem tepsisindeki ARCA simgesinden Kapat'i secin.\n"
        "Guvenlik uyarisi alirsaniz korumayi kapatmayin; tespit ayrintisini yayinciya iletin.\n",
        encoding="utf-8",
    )
    # Scan this exact distribution, not a previously built executable. Exit 0
    # alone can also mean a threat was remediated; require an explicit clean log.
    manifest_path = PACKAGE / "SHA256SUMS.json"
    hashes = {path.relative_to(PACKAGE).as_posix(): digest(path)
              for path in PACKAGE.rglob("*") if path.is_file() and path != manifest_path}
    manifest_path.write_text(json.dumps(hashes, ensure_ascii=False, indent=2), encoding="utf-8")
    platform = Path(os.environ.get("ProgramData", "C:/ProgramData")) / "Microsoft/Windows Defender/Platform"
    scanners = sorted(platform.glob("*/MpCmdRun.exe"), key=lambda p: p.parent.name)
    if not scanners:
        raise RuntimeError("Windows Defender scanner unavailable; distribution stopped.")
    env = os.environ.copy()
    env.update(TEMP=str(ROOT / "build"), TMP=str(ROOT / "build"))
    scan = subprocess.run([str(scanners[-1]), "-Scan", "-ScanType", "3", "-File", str(PACKAGE)],
                          capture_output=True, env=env)
    log = (scan.stdout + scan.stderr).decode(errors="replace")
    (ROOT / "build/defender-distribution.log").write_text(log, encoding="utf-8")
    if scan.returncode != 0 or "found no threats" not in log.lower():
        raise RuntimeError("Defender did not explicitly confirm no threats. Distribution stopped; see build/defender-distribution.log.")
    if "--smoke" in sys.argv:
        subprocess.run([sys.executable, str(ROOT / "build/smoke_exe.py"),
                        str(PACKAGE / 'ARCA_Document_Studio.exe')], check=True, env=env)
    for name, expected in hashes.items():
        if digest(PACKAGE / name) != expected:
            raise RuntimeError(f"Package changed after scan: {name}")
    archive = ROOT / "dist" / f"{PACKAGE.name}_Windows_x64.zip"
    files = [path for path in PACKAGE.rglob("*") if path.is_file()]
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as output:
        for path in files:
            output.write(path, path.relative_to(PACKAGE.parent).as_posix())
    with zipfile.ZipFile(archive) as check:
        if check.testzip() is not None:
            raise RuntimeError("ZIP CRC verification failed")
        if len(check.namelist()) != len(files):
            raise RuntimeError("ZIP file count mismatch")
        prefix = PACKAGE.name + "/"
        if not all(name.startswith(prefix) and ".." not in name.split("/") for name in check.namelist()):
            raise RuntimeError("ZIP directory structure invalid")
        for name, expected in hashes.items():
            with check.open(prefix + name) as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise RuntimeError(f"ZIP content hash mismatch: {name}")
    checksum = digest(archive)
    archive.with_suffix(".zip.sha256").write_text(f"{checksum}  {archive.name}\n", encoding="ascii")
    print(f"Verified {len(manifest)} OCR assets, no local generative LLM, Angular files and Python runtime.")
    print(f"ZIP: {archive}; {len(files)} files; {archive.stat().st_size} bytes; SHA256 {checksum}")


if __name__ == "__main__":
    main()
