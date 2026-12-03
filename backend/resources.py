"""Read-only assets in the checkout or PyInstaller extraction directory."""
from pathlib import Path
import sys


def resource_path(name: str) -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / name

