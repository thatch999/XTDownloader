import os
import sys
import threading
import time
import urllib.request
import webbrowser
import winreg
from pathlib import Path

# Prevent crashes when running in PyInstaller --noconsole mode where stdout/stderr may be None
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from backend.paths import APP_DIR, activate_installed_addons

activate_installed_addons()

HOST = "127.0.0.1"
PORT = 8000
APP_URL = f"http://localhost:{PORT}"
REG_RUN_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
REG_VALUE_NAME = "XTDownloader"


def is_server_running() -> bool:
    try:
        with urllib.request.urlopen(f"http://{HOST}:{PORT}/api/health", timeout=1.2) as r:
            return r.status == 200
    except Exception:
        return False


def get_autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, REG_VALUE_NAME)
            return bool(val)
    except OSError:
        return False


def set_autostart(enabled: bool) -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                if getattr(sys, "frozen", False):
                    cmd = f'"{sys.executable}" --minimized'
                else:
                    pyw = Path(sys.executable).with_name("pythonw.exe")
                    exe = str(pyw) if pyw.exists() else sys.executable
                    cmd = f'"{exe}" "{Path(__file__).resolve()}" --minimized'
                winreg.SetValueEx(key, REG_VALUE_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, REG_VALUE_NAME)
                except FileNotFoundError:
                    pass
    except OSError:
        pass


def open_download_folder() -> None:
    try:
        from backend.idm_downloader import get_download_dir

        os.startfile(str(get_download_dir()))
    except Exception:
        pass


def main() -> None:
    minimized = "--minimized" in sys.argv

    # Single-instance guard: if already running, just open the UI and exit
    if is_server_running():
        if not minimized:
            webbrowser.open(APP_URL)
        return

    import uvicorn
    from backend.main import app as fastapi_app

    config = uvicorn.Config(
        fastapi_app,
        host=HOST,
        port=PORT,
        log_config=None,
        access_log=False,
    )
    server = uvicorn.Server(config)

    srv_thread = threading.Thread(target=server.run, daemon=True)
    srv_thread.start()

    # Wait briefly for server readiness, then open UI unless started minimized with Windows
    for _ in range(40):
        if is_server_running():
            break
        time.sleep(0.15)

    if not minimized:
        webbrowser.open(APP_URL)

    # Start Windows System Tray icon (runs silently in background for XT Downloader Extension!)
    try:
        import pystray
        from PIL import Image

        logo_path = APP_DIR / "frontend" / "logo.png"
        icon_img = Image.open(logo_path).convert("RGBA") if logo_path.exists() else Image.new("RGBA", (64, 64), (37, 99, 235, 255))

        def on_open(icon, item):
            webbrowser.open(APP_URL)

        def on_open_dir(icon, item):
            open_download_folder()

        def on_open_guide(icon, item):
            webbrowser.open(f"{APP_URL}/extension-guide")

        def on_toggle_autostart(icon, item):
            set_autostart(not get_autostart_enabled())

        def on_quit(icon, item):
            server.should_exit = True
            icon.stop()

        menu = pystray.Menu(
            pystray.MenuItem("เปิดหน้าต่าง XT Downloader", on_open, default=True),
            pystray.MenuItem("เปิดโฟลเดอร์ดาวน์โหลด", on_open_dir),
            pystray.MenuItem("คู่มือติดตั้ง Extension", on_open_guide),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "เปิดอัตโนมัติพร้อม Windows",
                on_toggle_autostart,
                checked=lambda item: get_autostart_enabled(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("ออกจาก XT Downloader", on_quit),
        )

        tray = pystray.Icon("XTDownloader", icon_img, "XT Downloader — พร้อมรับงานจาก Extension", menu)
        tray.run()
    except Exception:
        # Fallback keep-alive if tray is unavailable
        try:
            while srv_thread.is_alive():
                time.sleep(0.5)
        except KeyboardInterrupt:
            server.should_exit = True


if __name__ == "__main__":
    main()
