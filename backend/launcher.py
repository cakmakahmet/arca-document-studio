"""Windows app entrypoint: a single bundled EXE runs the API and Angular UI.

The window is the user's normal browser (Edge/Chrome). A system-tray icon
controls the background local server. No second terminal or Node service.
"""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import socket
import sys
from threading import Thread
from threading import Event
import urllib.error
import urllib.request
import webbrowser


def setup_logging() -> None:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ARCA" / "DocumentStudio-NoLLM"
    base.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        handlers=[RotatingFileHandler(base / "app.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")],
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def show_error(message: str) -> None:
    logging.exception(message)
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, message, "ARCA Document Studio", 0x10)
    else:
        print(message, file=sys.stderr)


def _argument(name):
    """--ad değer biçimindeki komut satırı ayarı (eklentinin başlatmasında ortam değişkeni aktarılamayabilir)."""
    if name in sys.argv:
        index = sys.argv.index(name)
        if index + 1 < len(sys.argv):
            return sys.argv[index + 1]
    return None


# Eklenti ARCA'yı bağımsız bir süreç olarak başlatırken köprü portunu ve veri klasörünü argümanla verir.
if _argument("--kopru-portu"):
    os.environ["ARCA_BRIDGE_PORT"] = _argument("--kopru-portu")
if _argument("--veri-klasoru"):
    os.environ["LOCALAPPDATA"] = _argument("--veri-klasoru")

BRIDGE_PORT = int(os.environ.get("ARCA_BRIDGE_PORT", "47321"))
BACKGROUND = "--arka-plan" in sys.argv  # eklentinin başlattığı açılış: tarayıcı açılmaz, yalnızca tepsi simgesi


def state_file() -> Path:
    """Çalışan örneğin adresleri ve exe yolu; eklenti ARCA'yı bulup başlatmak için okur."""
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ARCA" / "DocumentStudio-NoLLM" / "uygulama.json"


def running_instance():
    """Yanıt veren bir ARCA örneği varsa durum bilgisi, yoksa None."""
    import json
    try:
        state = json.loads(state_file().read_text(encoding="utf-8"))
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(state["ui_url"] + "api/health", timeout=1.5) as response:
            return state if response.status == 200 else None
    except Exception:
        return None


def write_state(ui_url: str, bridge_url: str | None) -> None:
    import json
    exe = sys.executable if getattr(sys, "frozen", False) else None
    state_file().write_text(json.dumps({"pid": os.getpid(), "exe": exe, "ui_url": ui_url, "bridge_url": bridge_url},
                                       ensure_ascii=False), encoding="utf-8")


def bridge_cert_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ARCA" / "DocumentStudio-NoLLM" / "eklenti"


def app_window_browser() -> Path | None:
    """Uygulama penceresi kipini destekleyen tarayıcı: önce Edge (Windows 10/11'de hazır gelir), sonra Chrome."""
    if sys.platform != "win32":
        return None
    roots = [os.environ.get(name) for name in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
    for relative in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
        for root in filter(None, roots):
            candidate = Path(root) / relative
            if candidate.is_file():
                return candidate
    return None


def open_window(url: str) -> bool:
    """Arayüzü sekme ve adres çubuğu olmayan ayrı bir uygulama penceresinde açar.

    Pencere kendi tarayıcı profilini kullanır; kullanıcının açık tarayıcısına sekme eklemez ve görev
    çubuğunda ayrı görünür. Uygun tarayıcı yoksa ya da açılamazsa varsayılan tarayıcıya düşer."""
    import subprocess
    browser = app_window_browser()
    if browser is not None:
        profile = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ARCA" / "DocumentStudio-NoLLM" / "pencere"
        try:
            subprocess.Popen([str(browser), f"--app={url}", f"--user-data-dir={profile}", "--window-size=1360,900",
                              "--no-first-run", "--no-default-browser-check"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
            logging.info("Uygulama penceresi açıldı: %s", browser.name)
            return True
        except OSError:
            logging.warning("Uygulama penceresi açılamadı; varsayılan tarayıcı kullanılıyor.", exc_info=True)
    return webbrowser.open(url)


def start_bridge(app):
    """Eklentiler için sabit portlu dinleyici (aynı uygulama). Sertifika varsa HTTPS.

    Port doluysa (başka bir ARCA açık) uygulama yine çalışır; yalnızca eklenti bağlanamaz."""
    import uvicorn
    certs = bridge_cert_dir()
    tls = {}
    if (certs / "cert.pem").is_file() and (certs / "key.pem").is_file():
        tls = {"ssl_certfile": str(certs / "cert.pem"), "ssl_keyfile": str(certs / "key.pem")}
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        listener.bind(("127.0.0.1", BRIDGE_PORT))
    except OSError:
        listener.close()
        logging.warning("Eklenti köprüsü başlatılamadı: %s portu kullanımda.", BRIDGE_PORT)
        return None, None
    listener.listen(256)
    config = uvicorn.Config(app, host="127.0.0.1", log_config=None, access_log=False, loop="asyncio",
                            http="h11", ws="none", timeout_graceful_shutdown=3, **tls)
    server = uvicorn.Server(config)
    Thread(target=lambda: server.run(sockets=[listener]), daemon=True, name="arca-bridge").start()
    logging.info("Eklenti köprüsü: %s://127.0.0.1:%s/api/v1", "https" if tls else "http", BRIDGE_PORT)
    return server, listener


def run_application() -> None:
    import pystray
    from PIL import Image
    import uvicorn
    from backend.api import app, frontend_directory
    from backend.ocr import validate_models

    if not (frontend_directory() / "index.html").is_file():
        raise RuntimeError("Arayüz dosyaları eksik: EXE hazırlanırken Angular derlemesi dahil edilmemiş.")

    # Tek örnek: ARCA zaten çalışıyorsa (ör. eklenti arka planda başlattıysa) ikinci kopya açılmaz.
    existing = running_instance()
    if existing:
        logging.info("ARCA zaten çalışıyor (pid %s); mevcut örnek kullanılıyor.", existing.get("pid"))
        if not BACKGROUND:
            open_window(existing["ui_url"])
        return

    validate_models()
    from backend.ocr_models import ocr_paths
    logging.info("Bundled OCR executable: %s", ocr_paths()[0])
    logo = frontend_directory() / "assets" / "arca-logo.png"
    with Image.open(logo) as source:
        tray_image = source.convert("RGBA")

    # Allocate an actual available ephemeral loopback port to avoid collisions.
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(2048)
    port = listener.getsockname()[1]
    url = f"http://127.0.0.1:{port}/"

    config = uvicorn.Config(app, host="127.0.0.1", log_config=None, access_log=False,
                            loop="asyncio", http="h11", ws="none", timeout_graceful_shutdown=3)
    server = uvicorn.Server(config)
    thread = Thread(target=lambda: server.run(sockets=[listener]), daemon=True, name="arca-api")
    thread.start()
    bridge_server, bridge_listener = start_bridge(app)
    stopped = Event()

    def open_browser():
        logging.info("Arayüz açma isteği: %s", open_window(url))

    def quit_application(icon, _item):
        from backend.api import cancel_all_jobs
        cancel_all_jobs()
        stopped.set()
        server.should_exit = True
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Uygulamayı Aç", lambda icon, item: open_browser(), default=True),
        pystray.MenuItem("Kapat", quit_application),
    )
    icon = pystray.Icon("ARCA Document Studio NoLLM", tray_image, "ARCA Document Studio · LLM'siz", menu)

    def open_when_ready():
        # A machine-wide proxy must never intercept the loopback health check.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(100):
            if stopped.is_set():
                return
            if not thread.is_alive():
                break
            try:
                with opener.open(f"http://127.0.0.1:{port}/api/health", timeout=0.5) as response:
                    if response.status == 200:
                        logging.info("Local service ready: %s", url)
                        scheme = "https" if (bridge_cert_dir() / "cert.pem").is_file() else "http"
                        write_state(url, f"{scheme}://127.0.0.1:{BRIDGE_PORT}/api/v1" if bridge_server else None)
                        if not BACKGROUND:
                            open_browser()
                        return
            except (urllib.error.URLError, TimeoutError, OSError):
                stopped.wait(0.1)
        show_error("Yerel servis başlatılamadı. Ayrıntılar ARCA/DocumentStudio/app.log dosyasında.")
        quit_application(icon, None)

    def tray_ready(tray):
        tray.visible = True
        open_when_ready()

    try:
        icon.run(setup=tray_ready)  # Start readiness polling only after the tray is running.
    finally:
        from backend.api import cancel_all_jobs
        cancel_all_jobs()
        stopped.set()
        server.should_exit = True
        if bridge_server is not None:
            bridge_server.should_exit = True
        thread.join(timeout=4)
        listener.close()
        if bridge_listener is not None:
            bridge_listener.close()
        # Durum dosyası bilerek silinmez: eklenti exe yolunu oradan bulup ARCA'yı yeniden başlatır.
        # Eski adres zararsızdır; running_instance() sağlık kontrolü yapar.
        logging.info("Application stopped; API thread alive: %s", thread.is_alive())


def main() -> None:
    # PyInstaller --windowed has no standard output handles. Some dependencies
    # still write diagnostics, so give them valid sinks before importing them.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    try:
        setup_logging()
        run_application()
    except Exception as exc:
        show_error(f"ARCA Document Studio açılamadı: {exc}")
        raise


if __name__ == "__main__":
    from multiprocessing import freeze_support
    freeze_support()
    main()
