# Claude Desktop eklentisinin sunucusu: Python gerektirmeyen tek dosya exe.
from pathlib import Path

root = Path(SPECPATH)
a = Analysis([str(root / "server.py")], pathex=[str(root)], binaries=[],
             datas=[(str(root / "ui"), "ui")],
             hiddenimports=["mcp.server.fastmcp"],
             excludes=["numpy", "scipy", "sklearn", "fitz", "pymupdf", "PIL", "docx", "onnxruntime", "tkinter"],
             noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="arca-mcp", debug=False, strip=False, upx=False,
          console=True)  # stdio sunucusu: konsol akışları gerekli (Claude Desktop pencere açmaz)
