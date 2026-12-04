"""Arayüz ayrı uygulama penceresinde açılır; uygun tarayıcı yoksa varsayılan tarayıcıya düşer."""
import subprocess
import sys

import pytest

from backend import launcher


@pytest.mark.skipif(sys.platform != "win32", reason="Windows'a özgü")
def test_edge_uygulama_penceresi_kipinde_acilir(tmp_path, monkeypatch):
    edge = tmp_path / "x86" / "Microsoft/Edge/Application/msedge.exe"
    edge.parent.mkdir(parents=True)
    edge.write_bytes(b"")
    monkeypatch.setenv("PROGRAMFILES(X86)", str(tmp_path / "x86"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    calls = []
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kw: calls.append(args))
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: pytest.fail("varsayılan tarayıcı açılmamalı"))
    assert launcher.open_window("http://127.0.0.1:5000/") is True
    args = calls[0]
    assert args[0] == str(edge) and "--app=http://127.0.0.1:5000/" in args
    assert any(a.startswith("--user-data-dir=") and "DocumentStudio-NoLLM" in a for a in args)


def test_uygun_tarayici_yoksa_varsayilan_tarayici(tmp_path, monkeypatch):
    for name in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(tmp_path / "bos"))
    opened = []
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: opened.append(url) or True)
    assert launcher.open_window("http://127.0.0.1:5000/") is True
    assert opened == ["http://127.0.0.1:5000/"]
