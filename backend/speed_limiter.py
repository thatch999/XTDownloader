"""
Thread-safe per-task Token Bucket Speed Limiter & Completion Action runner
shared by both UniversalFileDownloadManager (filedm) and IdmDownloadManager (media).
"""

from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

from backend.win_taskbar import send_windows_toast


DEFAULT_COMPLETION_OPTIONS: Dict[str, Any] = {
    "auto_close": True,
    "open_folder": False,
    "open_file": False,
    "notify_toast": False,
}


def normalize_completion_options(opts: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    out = dict(DEFAULT_COMPLETION_OPTIONS)
    if isinstance(opts, dict):
        for k in DEFAULT_COMPLETION_OPTIONS:
            if k in opts and opts[k] is not None:
                out[k] = bool(opts[k])
    return out


class TokenBucketLimiter:
    """Thread-safe shared rate limiter across all worker threads of a single download task."""

    def __init__(self, limit_kbps: float = 0.0) -> None:
        self._lock = threading.Lock()
        self._limit_bps = max(0.0, float(limit_kbps or 0.0) * 1024.0)
        self._tokens = self._limit_bps * 0.25 if self._limit_bps > 0 else 0.0
        self._last_time = time.monotonic()

    @property
    def limit_kbps(self) -> float:
        with self._lock:
            return round(self._limit_bps / 1024.0, 1)

    def set_limit_kbps(self, kbps: float) -> None:
        with self._lock:
            self._limit_bps = max(0.0, float(kbps or 0.0) * 1024.0)
            self._last_time = time.monotonic()
            self._tokens = min(self._tokens, self._limit_bps * 0.25) if self._limit_bps > 0 else 0.0

    def consume(
        self,
        num_bytes: int,
        cancel_ev: Optional[threading.Event] = None,
        pause_ev: Optional[threading.Event] = None,
    ) -> None:
        """Throttle caller until `num_bytes` are allowed under the active rate limit."""
        if num_bytes <= 0:
            return
        while True:
            if (cancel_ev and cancel_ev.is_set()) or (pause_ev and pause_ev.is_set()):
                return
            with self._lock:
                rate = self._limit_bps
                if rate <= 0:
                    return
                now = time.monotonic()
                elapsed = max(0.0, now - self._last_time)
                self._last_time = now
                burst = max(rate * 0.35, 32768.0)
                self._tokens = min(burst, self._tokens + elapsed * rate)
                if self._tokens >= num_bytes:
                    self._tokens -= num_bytes
                    return
                deficit = num_bytes - self._tokens
                wait_sec = min(0.25, max(0.01, deficit / rate))
            time.sleep(wait_sec)


class SpeedLimiterRegistry:
    """Manages per-task TokenBucketLimiter instances."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._limiters: Dict[str, TokenBucketLimiter] = {}

    def get(self, task_id: str) -> TokenBucketLimiter:
        with self._lock:
            lim = self._limiters.get(task_id)
            if lim is None:
                lim = TokenBucketLimiter(0.0)
                self._limiters[task_id] = lim
            return lim

    def set_limit(self, task_id: str, enabled: bool, limit_kbps: float) -> float:
        effective = max(0.0, float(limit_kbps or 0.0)) if enabled else 0.0
        self.get(task_id).set_limit_kbps(effective)
        return effective

    def remove(self, task_id: str) -> None:
        with self._lock:
            self._limiters.pop(task_id, None)


def execute_completion_actions(
    output_path: Optional[str],
    display_name: str,
    completion_options: Optional[Dict[str, Any]],
) -> None:
    """Execute user-selected completion options (open folder, open file, Windows toast)."""
    opts = normalize_completion_options(completion_options)
    fp = Path(output_path) if output_path else None

    if opts.get("notify_toast"):
        send_windows_toast(
            "ดาวน์โหลดเสร็จสมบูรณ์ — XT Downloader",
            f"{display_name or (fp.name if fp else 'ไฟล์')} โหลดครบ 100% แล้ว",
        )

    if fp and fp.exists():
        if opts.get("open_file"):
            try:
                os.startfile(str(fp))
            except Exception:
                pass
        elif opts.get("open_folder"):
            try:
                subprocess.Popen(["explorer", "/select,", str(fp)])
            except Exception:
                pass
