# Shared by local Windows builds and CI; fail instead of shipping missing assets.
from pathlib import Path

root = Path(SPECPATH).parent
web = root / "frontend/dist/arca-document-studio/browser"
for required in (web / "index.html", web / "assets/arca-logo.png", root / "build/arca.ico"):
    if not required.is_file():
        raise SystemExit(f"Required build asset missing: {required}")

frontend_inputs = [p for p in (root / "frontend/src").rglob("*") if p.is_file()]
frontend_inputs.extend(root / "frontend" / name for name in ("angular.json", "package-lock.json", "tsconfig.app.json"))
if any(p.stat().st_mtime_ns > (web / "index.html").stat().st_mtime_ns for p in frontend_inputs):
    raise SystemExit("Angular output is older than frontend sources. Run the production build before packaging.")

import sys
sys.path.insert(0, str(root))
from backend.ocr_models import verify_assets
verify_assets()
import hashlib
import json
embedding_assets = root / 'embedding-assets'
manifest = json.loads((embedding_assets / 'manifest.json').read_text(encoding='utf-8'))
for name, expected in manifest.items():
    path = embedding_assets / name
    if not path.is_file():
        # E5 modeli (model.onnx) yoksa uygulama sözcüksel aramayla çalışır (embeddings.passages geri düşer).
        # v2 dağıtımı da modelsizdi; sessiz kalmasın diye derleme çıktısına yazılır.
        print(f"UYARI: E5 varlığı eksik, pakete anlamsal arama girmeyecek: {name}")
        continue
    with path.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != expected:
            raise SystemExit('E5 asset hash mismatch: ' + name)

a = Analysis(
    [str(root / "backend/launcher.py")], pathex=[str(root)],
    binaries=[],
    datas=[(str(web), "web"), (str(root / "ocr-assets"), "ocr-assets"), (str(embedding_assets), "embedding-assets")],
    hiddenimports=["pystray._win32", "uvicorn.loops.asyncio",
        "uvicorn.protocols.http.h11_impl", "uvicorn.lifespan.on"],
    hookspath=[], runtime_hooks=[], excludes=["rapidocr_onnxruntime", "cv2", "torch", "transformers", "optimum"], noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], name="ARCA_Document_Studio", exclude_binaries=True,
          debug=False, strip=False, upx=False, console=False,
          icon=str(root / "build/arca.ico"))
distribution = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False,
                       name="ARCA_Document_Studio_NoLLM_Hybrid")
