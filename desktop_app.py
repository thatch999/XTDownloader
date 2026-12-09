import ctypes
import os
import subprocess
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

from backend.paths import APP_DIR, DATA_DIR, activate_installed_addons

activate_installed_addons()

HOST = "127.0.0.1"
PORT = 8000
APP_URL = f"http://localhost:{PORT}"
DESKTOP_URL = f"http://{HOST}:{PORT}/?desktop=1"
SPLASH_URL = f"http://{HOST}:{PORT}/splash"
REG_RUN_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
REG_VALUE_NAME = "XTDownloader"
APP_USER_MODEL_ID = "XTDownloader.DesktopApp"

MAIN_WIDTH = 1240
MAIN_HEIGHT = 820
SPLASH_WIDTH = 400
SPLASH_HEIGHT = 250


def register_windows_app_identity() -> None:
    """
    Set explicit Windows AppUserModelID + HKCU display name/icon so Windows Toast
    Notifications & Taskbar show 'XT Downloader' instead of 'Python' even in local dev mode.
    """
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass
    try:
        reg_path = rf"Software\Classes\AppUserModelId\{APP_USER_MODEL_ID}"
        ico_path = APP_DIR / "frontend" / "logo.ico"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, reg_path) as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "XT Downloader")
            if ico_path.exists():
                winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, str(ico_path))
                winreg.SetValueEx(key, "IconBackgroundColor", 0, winreg.REG_SZ, "FF000000")
    except OSError:
        pass


def is_server_running() -> bool:
    try:
        with urllib.request.urlopen(f"http://{HOST}:{PORT}/api/health", timeout=1.2) as r:
            return r.status == 200
    except Exception:
        return False


def request_existing_window_show() -> bool:
    try:
        req = urllib.request.Request(f"http://{HOST}:{PORT}/api/desktop/show", method="POST", data=b"")
        with urllib.request.urlopen(req, timeout=2.0) as r:
            return r.status == 200
    except Exception:
        return False


def get_screen_center(width: int, height: int) -> tuple[int, int]:
    try:
        user32 = ctypes.windll.user32
        sw = int(user32.GetSystemMetrics(0))
        sh = int(user32.GetSystemMetrics(1))
        return max(0, (sw - width) // 2), max(0, (sh - height) // 2)
    except Exception:
        return 120, 80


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


def apply_windows_chrome_and_icon(window_title: str) -> None:
    """Apply Windows 11 native rounded corners, dark frame, and glossy XT .ico on Taskbar."""
    if sys.platform != "win32":
        return
    try:
        user32 = ctypes.windll.user32
        dwmapi = ctypes.windll.dwmapi
        ico_path = APP_DIR / "frontend" / "logo.ico"

        hwnd = 0
        for _ in range(30):
            hwnd = user32.FindWindowW(None, window_title)
            if hwnd:
                break
            time.sleep(0.1)
        if not hwnd:
            return

        # 1. Windows 10/11 Immersive Dark Mode
        dark = ctypes.c_int(1)
        dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
        dwmapi.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(dark), ctypes.sizeof(dark))

        # 2. Windows 11 Native Rounded Corners on Frameless Window
        round_pref = ctypes.c_int(2)
        dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(round_pref), ctypes.sizeof(round_pref))

        # 3. Apply glossy XT .ico to Windows Taskbar & Alt-Tab switcher
        if ico_path.exists():
            IMAGE_ICON = 1
            LR_LOADFROMFILE = 0x0010
            LR_DEFAULTSIZE = 0x0040
            WM_SETICON = 0x0080
            ICON_SMALL = 0
            ICON_BIG = 1
            hicon_big = user32.LoadImageW(0, str(ico_path), IMAGE_ICON, 48, 48, LR_LOADFROMFILE)
            hicon_small = user32.LoadImageW(0, str(ico_path), IMAGE_ICON, 16, 16, LR_LOADFROMFILE | LR_DEFAULTSIZE)
            if hicon_big:
                user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hicon_big)
            if hicon_small:
                user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon_small)
    except Exception:
        pass


class DesktopBridgeApi:
    """JS-to-Windows native window controls exposed via window.pywebview.api."""

    def __init__(self, win_ref: dict, tray_ref: dict, quit_fn) -> None:
        self._win_ref = win_ref
        self._tray_ref = tray_ref
        self._quit_fn = quit_fn
        self._maximized = False

    def minimize(self) -> bool:
        w = self._win_ref.get("window")
        if w is not None:
            try:
                w.minimize()
                return True
            except Exception:
                pass
        return False

    def toggle_maximize(self) -> bool:
        w = self._win_ref.get("window")
        if w is not None:
            try:
                if self._maximized:
                    w.restore()
                    self._maximized = False
                else:
                    w.maximize()
                    self._maximized = True
                return self._maximized
            except Exception:
                pass
        return False

    def _notify_tray_minimized(self) -> None:
        title = "XT Downloader"
        msg = "ยังทำงานอยู่ที่ไอคอนถาด — ดับเบิลคลิกเพื่อเปิดหน้าต่างหลัก"
        # Use native Windows 10/11 WinRT Toast bound to our registered AppUserModelId
        # so the header ALWAYS says "XT Downloader" (never "Python"!)
        if sys.platform == "win32":
            try:
                ps_script = (
                    "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null; "
                    "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null; "
                    f"$xml = New-Object Windows.Data.Xml.Dom.XmlDocument; "
                    f"$xml.LoadXml('<toast><visual><binding template=\"ToastGeneric\"><text>{title}</text><text>{msg}</text></binding></visual></toast>'); "
                    f"$toast = [Windows.UI.Notifications.ToastNotification]::new($xml); "
                    f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{APP_USER_MODEL_ID}').Show($toast);"
                )
                res = subprocess.run(
                    ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                if res.returncode == 0:
                    return
            except Exception:
                pass
        tr = self._tray_ref.get("icon")
        if tr is not None:
            try:
                tr.notify(msg, title)
            except Exception:
                pass

    def close_to_tray(self) -> bool:
        w = self._win_ref.get("window")
        if w is not None:
            try:
                w.hide()
                threading.Thread(target=self._notify_tray_minimized, daemon=True).start()
                return True
            except Exception:
                pass
        return False

    def resize_splash(self, width: int, height: int) -> bool:
        w = self._win_ref.get("window")
        if w is not None:
            try:
                ww, hh = max(360, int(width)), max(220, int(height))
                x, y = get_screen_center(ww, hh)
                w.resize(ww, hh)
                w.move(x, y)
                return True
            except Exception:
                pass
        return False

    def enter_main_app(self) -> bool:
        w = self._win_ref.get("window")
        if w is not None:
            try:
                def _do_enter() -> None:
                    time.sleep(0.05)
                    try:
                        x, y = get_screen_center(MAIN_WIDTH, MAIN_HEIGHT)
                        w.resize(MAIN_WIDTH, MAIN_HEIGHT)
                        w.move(x, y)
                        w.load_url(DESKTOP_URL)
                    except Exception:
                        pass

                threading.Thread(target=_do_enter, daemon=True).start()
                return True
            except Exception:
                pass
        return False

    def open_external(self, url: str) -> bool:
        if url and url.startswith(("http://", "https://")):
            webbrowser.open(url)
            return True
        if url and url.startswith("/"):
            webbrowser.open(f"{APP_URL}{url}")
            return True
        return False

    def restart_app(self) -> bool:
        """Spawn a detached relauncher after 1.5s and cleanly exit the current instance."""
        try:
            if getattr(sys, "frozen", False):
                relaunch_cmd = f'"{sys.executable}"'
            else:
                pyw = Path(sys.executable).with_name("pythonw.exe")
                exe = str(pyw) if pyw.exists() else sys.executable
                relaunch_cmd = f'"{exe}" "{Path(__file__).resolve()}"'

            helper = DATA_DIR / "temp_downloads" / "xt_relaunch.bat"
            helper.parent.mkdir(parents=True, exist_ok=True)
            helper.write_text(
                f"@echo off\r\ntimeout /t 2 /nobreak >nul\r\nstart \"\" {relaunch_cmd}\r\ndel \"%~f0\" >nul 2>&1\r\n",
                encoding="utf-8",
            )
            subprocess.Popen(
                ["cmd", "/c", str(helper)],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0),
            )
        except Exception:
            pass
        threading.Thread(target=lambda: (time.sleep(0.2), self._quit_fn()), daemon=True).start()
        return True

    def quit_app(self) -> bool:
        self._quit_fn()
        return True


def main() -> None:
    register_windows_app_identity()
    minimized = "--minimized" in sys.argv
    browser_only = "--browser" in sys.argv

    # Single-instance guard: restore existing native desktop window instead of spawning duplicate
    if is_server_running():
        if not minimized:
            if not request_existing_window_show():
                webbrowser.open(APP_URL)
        return

    import uvicorn
    import backend.main as main_mod

    quitting = threading.Event()
    win_ref = {"window": None}
    tray_ref = {"icon": None}

    config = uvicorn.Config(
        main_mod.app,
        host=HOST,
        port=PORT,
        log_config=None,
        access_log=False,
    )
    server = uvicorn.Server(config)

    def run_server_with_retry() -> None:
        for _ in range(5):
            if quitting.is_set():
                return
            try:
                server.run()
                return
            except OSError:
                time.sleep(0.5)
            except Exception as exc:
                try:
                    import traceback
                    (DATA_DIR / "desktop_error.log").write_text(
                        traceback.format_exc(), encoding="utf-8"
                    )
                except Exception:
                    pass
                return

    srv_thread = threading.Thread(target=run_server_with_retry, daemon=True)
    srv_thread.start()

    for _ in range(50):
        if is_server_running():
            break
        time.sleep(0.12)

    def _bring_window_to_front(title: str = "XT Downloader") -> None:
        if sys.platform != "win32":
            return
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.FindWindowW(None, title)
            if hwnd:
                # SW_RESTORE = 9; briefly toggle TOPMOST so Windows brings it above Chrome
                user32.ShowWindow(hwnd, 9)
                user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)
                user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x0001 | 0x0002)
                user32.SetForegroundWindow(hwnd)
        except Exception:
            pass

    def show_desktop_window(url: str = "", tab: str = "", pending_id: str = "") -> None:
        w = win_ref.get("window")
        if w is not None:
            try:
                w.show()
                w.restore()
                threading.Thread(target=_bring_window_to_front, daemon=True).start()
                import json as _json

                if pending_id:
                    safe_pid = _json.dumps(pending_id)
                    if tab == "torrent":
                        js = (
                            "(() => {"
                            "const tabBtn = document.querySelector('[data-tab=\"torrent\"]'); if (tabBtn) tabBtn.click();"
                            f"if (typeof window.xtOpenTorrentDialog === 'function') window.xtOpenTorrentDialog({safe_pid});"
                            "})();"
                        )
                    else:
                        js = (
                            "(() => {"
                            "const tabBtn = document.querySelector('[data-tab=\"filedm\"]'); if (tabBtn) tabBtn.click();"
                            f"if (typeof window.xtOpenFileDmDialog === 'function') window.xtOpenFileDmDialog({safe_pid});"
                            "})();"
                        )
                    threading.Thread(
                        target=lambda: (time.sleep(0.12), w.evaluate_js(js)),
                        daemon=True,
                    ).start()
                elif tab:
                    safe_tab = _json.dumps(tab)
                    js = f"(() => {{ const b = document.querySelector('[data-tab=' + {safe_tab} + ']'); if (b) b.click(); }})();"
                    threading.Thread(
                        target=lambda: (time.sleep(0.12), w.evaluate_js(js)),
                        daemon=True,
                    ).start()
                elif url:
                    safe_url = _json.dumps(url)
                    js = (
                        "(() => {"
                        "const tabBtn = document.querySelector('[data-tab=\"downloader\"]'); if (tabBtn) tabBtn.click();"
                        f"const inp = document.getElementById('url-input'); if (inp) {{ inp.value = {safe_url}; inp.dispatchEvent(new Event('input', {{ bubbles: true }})); }}"
                        "const btn = document.getElementById('analyze-btn'); if (btn) btn.click();"
                        "})();"
                    )
                    threading.Thread(
                        target=lambda: (time.sleep(0.15), w.evaluate_js(js)),
                        daemon=True,
                    ).start()
            except Exception:
                pass
        else:
            target = f"{APP_URL}/?url={url}" if url else APP_URL
            webbrowser.open(target)

    main_mod.DESKTOP_SHOW_CALLBACK = show_desktop_window

    def quit_all() -> None:
        quitting.set()
        server.should_exit = True
        w = win_ref.get("window")
        if w is not None:
            try:
                w.destroy()
            except Exception:
                pass
        tr = tray_ref.get("icon")
        if tr is not None:
            try:
                tr.stop()
            except Exception:
                pass

    def start_tray() -> None:
        try:
            import pystray
            from PIL import Image

            logo_path = APP_DIR / "frontend" / "logo.png"
            icon_img = (
                Image.open(logo_path).convert("RGBA")
                if logo_path.exists()
                else Image.new("RGBA", (64, 64), (37, 99, 235, 255))
            )

            menu = pystray.Menu(
                pystray.MenuItem("เปิดหน้าต่าง XT Downloader", lambda i, it: show_desktop_window(), default=True),
                pystray.MenuItem("เปิดในเว็บเบราว์เซอร์", lambda i, it: webbrowser.open(APP_URL)),
                pystray.MenuItem("เปิดโฟลเดอร์ดาวน์โหลด", lambda i, it: open_download_folder()),
                pystray.MenuItem("คู่มือติดตั้ง Extension", lambda i, it: webbrowser.open(f"{APP_URL}/extension-guide")),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(
                    "เปิดอัตโนมัติพร้อม Windows",
                    lambda i, it: set_autostart(not get_autostart_enabled()),
                    checked=lambda it: get_autostart_enabled(),
                ),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("ออกจาก XT Downloader", lambda i, it: quit_all()),
            )
            tray = pystray.Icon("XTDownloader", icon_img, "XT Downloader — พร้อมรับงานจาก Extension", menu)
            tray_ref["icon"] = tray
            tray.run()
        except Exception:
            pass

    tray_thread = threading.Thread(target=start_tray, daemon=True)
    tray_thread.start()

    # Launch True Frameless Windows 11 Desktop App (starts with Splash Version Check unless --minimized!)
    if not browser_only:
        try:
            import webview

            webview.settings["ALLOW_DOWNLOADS"] = True
            webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True

            win_title = "XT Downloader"
            storage_dir = DATA_DIR / "webview_profile"
            storage_dir.mkdir(parents=True, exist_ok=True)
            js_api = DesktopBridgeApi(win_ref, tray_ref, quit_all)

            init_w = MAIN_WIDTH if minimized else SPLASH_WIDTH
            init_h = MAIN_HEIGHT if minimized else SPLASH_HEIGHT
            init_x, init_y = get_screen_center(init_w, init_h)
            init_url = DESKTOP_URL if minimized else SPLASH_URL

            window = webview.create_window(
                title=win_title,
                url=init_url,
                x=init_x,
                y=init_y,
                width=init_w,
                height=init_h,
                min_size=(380, 230),
                background_color="#141419",
                frameless=True,
                easy_drag=False,
                resizable=True,
                hidden=minimized,
                js_api=js_api,
            )
            win_ref["window"] = window

            def on_closing():
                if quitting.is_set():
                    return True
                try:
                    window.hide()
                    threading.Thread(target=js_api._notify_tray_minimized, daemon=True).start()
                except Exception:
                    pass
                return False

            window.events.closing += on_closing

            def on_shown():
                threading.Thread(target=apply_windows_chrome_and_icon, args=(win_title,), daemon=True).start()

            window.events.shown += on_shown
            if not minimized:
                threading.Thread(
                    target=lambda: (time.sleep(0.35), apply_windows_chrome_and_icon(win_title)),
                    daemon=True,
                ).start()

            webview.start(
                gui="edgechromium",
                private_mode=False,
                storage_path=str(storage_dir),
            )
            server.should_exit = True
            tr = tray_ref.get("icon")
            if tr is not None:
                try:
                    tr.stop()
                except Exception:
                    pass
            os._exit(0)
        except Exception:
            if not minimized:
                webbrowser.open(APP_URL)

    if browser_only and not minimized:
        webbrowser.open(APP_URL)
    try:
        while srv_thread.is_alive() and not quitting.is_set():
            time.sleep(0.5)
    except KeyboardInterrupt:
        quit_all()


if __name__ == "__main__":
    main()
