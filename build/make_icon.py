"""Create a Windows ICO from the official user-provided ARCA logo."""
from pathlib import Path
from PIL import Image

root = Path(__file__).resolve().parents[1]
with Image.open(root / "frontend" / "src" / "assets" / "arca-logo.png") as logo:
    logo.convert("RGBA").save(root / "build" / "arca.ico", format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
