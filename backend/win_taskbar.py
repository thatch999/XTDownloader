"""
Pure-ctypes Windows Taskbar Progress (ITaskbarList3) & Win32 Window Title/Toast helpers.
Zero external dependencies — runs COM on a dedicated STA thread to avoid apartment errors.
"""

from __future__ import annotations

import ctypes
import queue
import subprocess
import sys
import threading
from ctypes import wintypes
from typing import Optional

TBPF_NOPROGRESS = 0x0
TBPF_INDETERMINATE = 0x1
TBPF_NORMAL = 0x2
TBPF_ERROR = 0x4
TBPF_PAUSED = 0x8

APP_USER_MODEL_ID = "XTDownloader.DesktopApp"


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_str(cls, guid_str: str) -> "_GUID":
        cleaned = guid_str.strip("{}").replace("-", "")
        d1 = int(cleaned[0:8], 16)
        d2 = int(cleaned[8:12], 16)
        d3 = int(cleaned[12:16], 16)
        d4 = (ctypes.c_ubyte * 8)(*[int(cleaned[16 + i * 2 : 18 + i * 2], 16) for i in range(8)])
        return cls(d1, d2, d3, d4)


class _TaskbarWorker:
    """Dedicated STA COM thread owning a single ITaskbarList3 instance."""

    def __init__(self) -> None:
        self._q: "queue.Queue[tuple]" = queue.Queue()
        self._started = False
        self._lock = threading.Lock()

    def _ensure_started(self) -> None:
        if sys.platform != "win32":
            return
        with self._lock:
            if self._started:
                return
            self._started = True
            t = threading.Thread(target=self._run, name="WinTaskbarSTA", daemon=True)
            t.start()

    def _run(self) -> None:
        ole32 = ctypes.windll.ole32
        COINIT_APARTMENTTHREADED = 0x2
        CLSCTX_INPROC_SERVER = 0x1

        try:
            ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
        except Exception:
            return

        clsid = _GUID.from_str("{56FDF344-FD6D-11D0-958A-006097C9A090}")
        iid = _GUID.from_str("{EA1AFB91-9E28-4B86-90E9-9E9F8A5EEFAF}")
        ptr = ctypes.c_void_p()

        ole32.CoCreateInstance.argtypes = [
            ctypes.POINTER(_GUID),
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.POINTER(_GUID),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        ole32.CoCreateInstance.restype = ctypes.c_long

        hr = ole32.CoCreateInstance(
            ctypes.byref(clsid),
            None,
            CLSCTX_INPROC_SERVER,
            ctypes.byref(iid),
            ctypes.byref(ptr),
        )
        if hr < 0 or not ptr.value:
            return

        # Read COM vtable
        vtable_ptr = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents

        hr_init_fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtable_ptr[3])
        set_value_fn = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            wintypes.HWND,
            ctypes.c_uint64,
            ctypes.c_uint64,
        )(vtable_ptr[9])
        set_state_fn = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            wintypes.HWND,
            ctypes.c_int,
        )(vtable_ptr[10])

        try:
            hr_init_fn(ptr)
        except Exception:
            return

        while True:
            try:
                cmd = self._q.get()
                if not cmd:
                    continue
                op = cmd[0]
                hwnd = int(cmd[1] or 0)
                if not hwnd:
                    continue
                if op == "progress":
                    completed = max(0, int(cmd[2]))
                    total = max(1, int(cmd[3]))
                    state = int(cmd[4])
                    set_state_fn(ptr, hwnd, state)
                    if state in (TBPF_NORMAL, TBPF_PAUSED, TBPF_ERROR):
                        set_value_fn(ptr, hwnd, completed, total)
                elif op == "state":
                    set_state_fn(ptr, hwnd, int(cmd[2]))
                elif op == "clear":
                    set_state_fn(ptr, hwnd, TBPF_NOPROGRESS)
            except Exception:
                pass

    def set_progress(self, hwnd: int, completed: int, total: int = 1000, state: int = TBPF_NORMAL) -> None:
        if sys.platform != "win32" or not hwnd:
            return
        self._ensure_started()
        self._q.put(("progress", hwnd, completed, total, state))

    def set_state(self, hwnd: int, state: int) -> None:
        if sys.platform != "win32" or not hwnd:
            return
        self._ensure_started()
        self._q.put(("state", hwnd, state))

    def clear(self, hwnd: int) -> None:
        if sys.platform != "win32" or not hwnd:
            return
        self._ensure_started()
        self._q.put(("clear", hwnd))


_taskbar = _TaskbarWorker()


def set_taskbar_progress(hwnd: int, pct: float, state: int = TBPF_NORMAL) -> None:
    """Update Windows Taskbar progress overlay for a given HWND (pct in 0..100)."""
    if not hwnd:
        return
    clamped = max(0.0, min(100.0, float(pct)))
    _taskbar.set_progress(hwnd, int(round(clamped * 10)), 1000, state)


def set_taskbar_state(hwnd: int, state: int) -> None:
    if not hwnd:
        return
    _taskbar.set_state(hwnd, state)


def clear_taskbar_progress(hwnd: int) -> None:
    if not hwnd:
        return
    _taskbar.clear(hwnd)


def set_window_title(hwnd: int, title: str) -> None:
    """Update native Win32 window title (immediately reflected on Windows Taskbar button)."""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        ctypes.windll.user32.SetWindowTextW(wintypes.HWND(hwnd), str(title))
    except Exception:
        pass


def send_windows_toast(title: str, message: str, app_id: str = APP_USER_MODEL_ID) -> None:
    """Display a non-blocking Windows 10/11 WinRT Toast notification."""
    if sys.platform != "win32":
        return

    def _xml_escape(s: str) -> str:
        return (
            (s or "")
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
            .replace("'", "&apos;")
        )

    safe_title = _xml_escape(title)
    safe_msg = _xml_escape(message)

    def _run() -> None:
        try:
            ps_script = (
                "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null; "
                "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null; "
                "$xml = New-Object Windows.Data.Xml.Dom.XmlDocument; "
                f"$xml.LoadXml('<toast><visual><binding template=\"ToastGeneric\"><text>{safe_title}</text><text>{safe_msg}</text></binding></visual></toast>'); "
                "$toast = [Windows.UI.Notifications.ToastNotification]::new($xml); "
                f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{app_id}').Show($toast);"
            )
            subprocess.run(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=6,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()


def get_hwnd_from_pywebview_window(window, fallback_title: Optional[str] = None) -> int:
    """Reliably extract the native Win32 HWND from a pywebview window on Windows."""
    if sys.platform != "win32" or window is None:
        return 0
    try:
        native = getattr(window, "native", None)
        if native is not None:
            handle = getattr(native, "Handle", None)
            if handle is not None:
                if hasattr(handle, "ToInt64"):
                    val = int(handle.ToInt64())
                    if val:
                        return val
                val = int(handle)
                if val:
                    return val
    except Exception:
        pass
    if fallback_title:
        try:
            hwnd = int(ctypes.windll.user32.FindWindowW(None, fallback_title) or 0)
            if hwnd:
                return hwnd
        except Exception:
            pass
    return 0
