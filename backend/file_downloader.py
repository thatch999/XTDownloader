import json
import os
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote, urlparse

import requests
from requests.adapters import HTTPAdapter

from backend.downloader import format_bytes, format_duration
from backend.idm_downloader import DEFAULT_UA, get_download_dir, unique_target_path
from backend.live_log import emit_log
from backend.paths import DATA_DIR
from backend.speed_limiter import (
    SpeedLimiterRegistry,
    execute_completion_actions,
    normalize_completion_options,
)

STATE_FILE = DATA_DIR / "saved_projects" / "filedm_state.json"
MIN_CHUNK_PER_THREAD = 128 * 1024  # 128 KB minimum per thread so tiny files don't waste 36 sockets
MAX_THREADS = 36

CATEGORY_EXTS: Dict[str, set] = {
    "documents": {
        ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
        ".txt", ".csv", ".rtf", ".odt", ".ods", ".epub", ".md",
    },
    "compressed": {
        ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".zst", ".tgz", ".cab",
    },
    "programs": {
        ".exe", ".msi", ".iso", ".img", ".apk", ".dmg", ".pkg", ".deb", ".rpm",
        ".bat", ".cmd", ".ps1", ".msix", ".appx", ".bin",
    },
    "ai_models": {
        ".safetensors", ".ckpt", ".gguf", ".onnx", ".pt", ".pth", ".lora", ".sft",
    },
    "media": {
        ".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v",
        ".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac", ".opus",
        ".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".bmp", ".psd",
    },
}


def classify_category(filename: str) -> str:
    ext = Path(filename or "").suffix.lower()
    for cat, exts in CATEGORY_EXTS.items():
        if ext in exts:
            return cat
    return "other"


def sanitize_file_name(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", (name or "").strip()).strip(" .")
    if not cleaned:
        cleaned = "download.bin"
    if len(cleaned) > 180:
        stem = Path(cleaned).stem[:160].rstrip(" .")
        suf = Path(cleaned).suffix[:16]
        cleaned = f"{stem}{suf}" if stem else "download.bin"
    return cleaned


def parse_content_disposition_filename(cd: str) -> str:
    if not cd:
        return ""
    # RFC 5987: filename*=UTF-8''encoded_name
    m_utf8 = re.search(r"filename\*\s*=\s*(?:UTF-8|utf-8)?''([^;]+)", cd)
    if m_utf8:
        try:
            val = unquote(m_utf8.group(1).strip().strip('"'))
            if val:
                return sanitize_file_name(val)
        except Exception:
            pass
    m_std = re.search(r'filename\s*=\s*"([^"]+)"|filename\s*=\s*([^;\s]+)', cd, re.IGNORECASE)
    if m_std:
        val = (m_std.group(1) or m_std.group(2) or "").strip().strip('"')
        if val:
            try:
                # Handle latin-1 encoded utf-8 headers occasionally sent by servers
                val_dec = val.encode("latin-1").decode("utf-8")
                return sanitize_file_name(val_dec)
            except Exception:
                return sanitize_file_name(val)
    return ""


def guess_filename_from_url(url: str) -> str:
    try:
        path = unquote(urlparse(url).path or "")
        base = Path(path).name
        if base and "." in base and len(base) <= 180:
            return sanitize_file_name(base)
        if base and len(base) <= 120:
            return sanitize_file_name(base)
    except Exception:
        pass
    return "download.bin"


def _parse_total_from_headers(headers: Dict[str, str], status_code: int) -> Tuple[int, bool]:
    # Content-Range: bytes 0-0/123456
    cr = headers.get("Content-Range") or headers.get("content-range") or ""
    m = re.search(r"/(\d+)\s*$", cr)
    if m:
        return int(m.group(1)), True
    cl = headers.get("Content-Length") or headers.get("content-length") or ""
    total = int(cl) if cl.strip().isdigit() else 0
    ar = (headers.get("Accept-Ranges") or headers.get("accept-ranges") or "").lower()
    resume_ok = (status_code == 206) or ("bytes" in ar)
    return total, resume_ok


def build_request_headers(
    referer: str = "",
    user_agent: str = "",
    cookie_header: str = "",
) -> Dict[str, str]:
    hdrs: Dict[str, str] = {
        "User-Agent": (user_agent or DEFAULT_UA).strip(),
        "Accept": "*/*",
        "Accept-Encoding": "identity",
    }
    if referer and referer.startswith(("http://", "https://")):
        hdrs["Referer"] = referer
    if cookie_header:
        hdrs["Cookie"] = cookie_header
    return hdrs


def probe_remote_file(
    url: str,
    referer: str = "",
    user_agent: str = "",
    cookie_header: str = "",
    suggested_filename: str = "",
    timeout: float = 10.0,
) -> Dict[str, Any]:
    """Probe remote URL using HEAD + fallback Range GET to discover size, real filename, and resume support."""
    url = (url or "").strip()
    if not url.startswith(("http://", "https://")):
        raise ValueError("URL ไม่ถูกต้อง (ต้องขึ้นต้นด้วย http:// หรือ https://)")

    hdrs = build_request_headers(referer=referer, user_agent=user_agent, cookie_header=cookie_header)
    final_url = url
    total_bytes = 0
    resume_capable = False
    cd_name = ""
    content_type = ""

    sess = requests.Session()
    try:
        # 1. Try HEAD first
        try:
            r = sess.head(url, headers=hdrs, allow_redirects=True, timeout=timeout)
            if r.status_code < 400:
                final_url = r.url or url
                total_bytes, resume_capable = _parse_total_from_headers(dict(r.headers), r.status_code)
                cd_name = parse_content_disposition_filename(r.headers.get("Content-Disposition") or "")
                content_type = (r.headers.get("Content-Type") or "").split(";")[0].strip()
        except Exception:
            pass

        # 2. Fallback to GET Range: bytes=0-0 if HEAD lacked size/resume or failed
        if total_bytes <= 0 or not resume_capable:
            try:
                range_hdrs = dict(hdrs)
                range_hdrs["Range"] = "bytes=0-0"
                with sess.get(final_url, headers=range_hdrs, allow_redirects=True, stream=True, timeout=timeout) as r2:
                    if r2.status_code in (200, 206):
                        final_url = r2.url or final_url
                        t2, res2 = _parse_total_from_headers(dict(r2.headers), r2.status_code)
                        if t2 > 0:
                            total_bytes = t2
                        if res2:
                            resume_capable = True
                        if not cd_name:
                            cd_name = parse_content_disposition_filename(r2.headers.get("Content-Disposition") or "")
                        if not content_type:
                            content_type = (r2.headers.get("Content-Type") or "").split(";")[0].strip()
            except Exception:
                pass
    finally:
        sess.close()

    # Determine best filename
    fname = cd_name or (sanitize_file_name(suggested_filename) if suggested_filename else "") or guess_filename_from_url(final_url)
    # If filename has no extension, try guessing from Content-Type
    if "." not in fname and content_type:
        ct_map = {
            "application/pdf": ".pdf",
            "application/zip": ".zip",
            "application/x-rar-compressed": ".rar",
            "application/x-7z-compressed": ".7z",
            "application/vnd.microsoft.portable-executable": ".exe",
            "application/x-msdownload": ".exe",
            "application/octet-stream": ".bin",
            "video/mp4": ".mp4",
            "audio/mpeg": ".mp3",
            "image/png": ".png",
            "image/jpeg": ".jpg",
        }
        ext = ct_map.get(content_type.lower(), "")
        if ext:
            fname = f"{fname}{ext}"

    return {
        "url": url,
        "final_url": final_url,
        "filename": fname,
        "total_bytes": total_bytes,
        "total_str": format_bytes(total_bytes) if total_bytes > 0 else "ไม่ทราบขนาด",
        "resume_capable": resume_capable,
        "content_type": content_type,
        "category": classify_category(fname),
    }


def _make_segments(total_bytes: int, num_threads: int) -> List[Dict[str, Any]]:
    if total_bytes <= 0 or num_threads <= 1:
        return [
            {
                "id": 1,
                "start": 0,
                "end": max(0, total_bytes - 1) if total_bytes > 0 else 0,
                "pos": 0,
                "downloaded": 0,
                "downloaded_str": "0 B",
                "span_pct": 100.0,
                "fill_pct": 0.0,
                "status": "Connecting...",
            }
        ]
    chunk = total_bytes // num_threads
    segs: List[Dict[str, Any]] = []
    for i in range(num_threads):
        s = i * chunk
        e = (total_bytes - 1) if i == num_threads - 1 else (s + chunk - 1)
        seg_len = max(1, e - s + 1)
        segs.append(
            {
                "id": i + 1,
                "start": s,
                "end": e,
                "pos": s,
                "downloaded": 0,
                "downloaded_str": "0 B",
                "span_pct": round((seg_len / total_bytes) * 100.0, 3),
                "fill_pct": 0.0,
                "status": "Connecting...",
            }
        )
    return segs


class UniversalFileDownloadManager:
    """IDM-class Universal File Download Manager supporting up to 36 parallel threads + Pause/Resume."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tasks: Dict[str, Dict[str, Any]] = {}
        self._controls: Dict[str, Dict[str, threading.Event]] = {}
        self._pending: Dict[str, Dict[str, Any]] = {}
        self._limiters = SpeedLimiterRegistry()
        self.on_task_started = None  # Optional callback(source: str, task_id: str, title: str)
        self._settings: Dict[str, Any] = {
            "intercept_enabled": True,
            "default_threads": MAX_THREADS,
            "save_dir": str(get_download_dir()),
        }
        self._load_state()

    def _notify_task_started(self, task_id: str) -> None:
        cb = self.on_task_started
        if not callable(cb):
            return
        task = self.get_task(task_id)
        if not task:
            return
        title = task.get("filename") or task_id
        try:
            threading.Thread(target=cb, args=("filedm", task_id, title), daemon=True).start()
        except Exception:
            pass

    def set_task_options(
        self,
        task_id: str,
        speed_limit_enabled: Optional[bool] = None,
        speed_limit_kbps: Optional[float] = None,
        completion_options: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return None
            if speed_limit_enabled is not None:
                task["speed_limit_enabled"] = bool(speed_limit_enabled)
            if speed_limit_kbps is not None:
                task["speed_limit_kbps"] = max(0.0, float(speed_limit_kbps or 0.0))
            if completion_options is not None:
                cur = normalize_completion_options(task.get("completion_options"))
                cur.update(normalize_completion_options({**cur, **completion_options}))
                task["completion_options"] = cur
            lim_en = bool(task.get("speed_limit_enabled", False))
            lim_kb = float(task.get("speed_limit_kbps") or 0.0)
            snap = {k: v for k, v in task.items() if k != "cookie_header"}
        self._limiters.set_limit(task_id, lim_en, lim_kb)
        self._save_state()
        return snap

    # ------------------------------------------------------------------
    # State Persistence (Pause/Resume survives app restarts!)
    # ------------------------------------------------------------------
    def _load_state(self) -> None:
        if not STATE_FILE.exists():
            return
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data.get("settings"), dict):
                self._settings.update(data["settings"])
            tasks = data.get("tasks") or []
            for t in tasks:
                tid = t.get("task_id")
                if not tid:
                    continue
                # Any task that was mid-download when app closed becomes paused so user can resume cleanly
                if t.get("status") in ("downloading", "queued"):
                    t["status"] = "paused"
                    t["speed"] = ""
                    t["eta"] = ""
                    t["message"] = "หยุดชั่วคราว (กด 'โหลดต่อ' เพื่อดาวน์โหลดต่อได้ทันที)"
                self._tasks[tid] = t
        except Exception:
            pass

    def _save_state(self) -> None:
        try:
            STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            with self._lock:
                # Keep last 80 tasks
                ordered = sorted(self._tasks.values(), key=lambda x: x.get("created_at", 0), reverse=True)[:80]
                payload = {
                    "settings": dict(self._settings),
                    "tasks": ordered,
                }
            tmp = STATE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(STATE_FILE)
        except Exception:
            pass

    def get_settings(self) -> Dict[str, Any]:
        with self._lock:
            s = dict(self._settings)
        if not s.get("save_dir") or not Path(s["save_dir"]).exists():
            s["save_dir"] = str(get_download_dir())
        return s

    def update_settings(self, **kwargs: Any) -> Dict[str, Any]:
        with self._lock:
            if "intercept_enabled" in kwargs and kwargs["intercept_enabled"] is not None:
                self._settings["intercept_enabled"] = bool(kwargs["intercept_enabled"])
            if "default_threads" in kwargs and kwargs["default_threads"] is not None:
                self._settings["default_threads"] = max(1, min(int(kwargs["default_threads"]), MAX_THREADS))
            if "save_dir" in kwargs and kwargs["save_dir"]:
                self._settings["save_dir"] = str(kwargs["save_dir"])
        self._save_state()
        return self.get_settings()

    # ------------------------------------------------------------------
    # Pending Intercepted Download (for IDM-style Save Dialog Popup)
    # ------------------------------------------------------------------
    def create_pending_intercept(
        self,
        url: str,
        suggested_filename: str = "",
        referer: str = "",
        user_agent: str = "",
        cookie_header: str = "",
        file_size_hint: int = 0,
    ) -> Dict[str, Any]:
        pending_id = uuid.uuid4().hex[:12]
        info = {
            "url": url,
            "final_url": url,
            "filename": sanitize_file_name(suggested_filename) if suggested_filename else guess_filename_from_url(url),
            "total_bytes": int(file_size_hint or 0),
            "total_str": format_bytes(file_size_hint) if file_size_hint and file_size_hint > 0 else "กำลังตรวจสอบ...",
            "resume_capable": True,
            "content_type": "",
            "category": classify_category(suggested_filename or guess_filename_from_url(url)),
        }
        try:
            probed = probe_remote_file(
                url=url,
                referer=referer,
                user_agent=user_agent,
                cookie_header=cookie_header,
                suggested_filename=suggested_filename,
                timeout=6.0,
            )
            info.update(probed)
            if info["total_bytes"] <= 0 and file_size_hint > 0:
                info["total_bytes"] = int(file_size_hint)
                info["total_str"] = format_bytes(file_size_hint) or ""
        except Exception:
            pass

        settings = self.get_settings()
        item = {
            "pending_id": pending_id,
            "url": info["url"],
            "final_url": info["final_url"],
            "filename": info["filename"],
            "total_bytes": info["total_bytes"],
            "total_str": info["total_str"],
            "resume_capable": info["resume_capable"],
            "content_type": info["content_type"],
            "category": info["category"],
            "save_dir": settings["save_dir"],
            "threads": settings["default_threads"],
            "referer": referer,
            "user_agent": user_agent or DEFAULT_UA,
            "cookie_header": cookie_header,
            "created_at": time.time(),
        }
        with self._lock:
            # Prune stale pending items older than 30 mins
            cutoff = time.time() - 1800
            for k in list(self._pending.keys()):
                if self._pending[k].get("created_at", 0) < cutoff:
                    self._pending.pop(k, None)
            self._pending[pending_id] = item
        emit_log("FILE-DM", f"ดักจับไฟล์ใหม่: {item['filename']} ({item['total_str']})", level="info")
        return self._public_pending(item)

    def _public_pending(self, item: Dict[str, Any]) -> Dict[str, Any]:
        # Strip raw cookie_header from UI JSON response (still kept server-side for download)
        return {k: v for k, v in item.items() if k != "cookie_header"}

    def get_pending(self, pending_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            item = self._pending.get(pending_id)
            return self._public_pending(item) if item else None

    def pop_pending_raw(self, pending_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            return self._pending.pop(pending_id, None)

    def list_pending(self) -> List[Dict[str, Any]]:
        with self._lock:
            items = sorted(self._pending.values(), key=lambda x: x.get("created_at", 0), reverse=True)
            return [self._public_pending(x) for x in items]

    # ------------------------------------------------------------------
    # Task Queue Management
    # ------------------------------------------------------------------
    def _update(self, task_id: str, **kwargs: Any) -> None:
        with self._lock:
            if task_id in self._tasks:
                self._tasks[task_id].update(kwargs)

    def list_tasks(self, category: str = "all") -> List[Dict[str, Any]]:
        with self._lock:
            tasks = list(self._tasks.values())
        if category and category != "all":
            tasks = [t for t in tasks if t.get("category") == category]
        tasks.sort(key=lambda t: t.get("created_at", 0), reverse=True)
        # Never expose raw cookie_header to frontend
        return [{k: v for k, v in t.items() if k != "cookie_header"} for t in tasks[:60]]

    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            t = self._tasks.get(task_id)
            return {k: v for k, v in t.items() if k != "cookie_header"} if t else None

    def enqueue(
        self,
        url: str,
        filename: str = "",
        save_dir: str = "",
        threads: int = MAX_THREADS,
        referer: str = "",
        user_agent: str = "",
        cookie_header: str = "",
        start_now: bool = True,
        total_bytes: int = 0,
        resume_capable: bool = True,
        pending_id: str = "",
    ) -> str:
        # Merge saved headers/cookies if confirming a pending intercepted download
        if pending_id:
            pend = self.pop_pending_raw(pending_id)
            if pend:
                url = url or pend.get("final_url") or pend.get("url") or ""
                filename = filename or pend.get("filename") or ""
                save_dir = save_dir or pend.get("save_dir") or ""
                referer = referer or pend.get("referer") or ""
                user_agent = user_agent or pend.get("user_agent") or DEFAULT_UA
                cookie_header = cookie_header or pend.get("cookie_header") or ""
                if total_bytes <= 0:
                    total_bytes = int(pend.get("total_bytes") or 0)
                    resume_capable = bool(pend.get("resume_capable", True))

        url = (url or "").strip()
        if not url.startswith(("http://", "https://")):
            raise ValueError("URL ไม่ถูกต้อง (ต้องขึ้นต้นด้วย http:// หรือ https://)")

        clean_name = sanitize_file_name(filename) if filename else guess_filename_from_url(url)
        target_dir = Path(save_dir) if save_dir else Path(self.get_settings()["save_dir"])
        target_dir.mkdir(parents=True, exist_ok=True)
        req_threads = max(1, min(int(threads or MAX_THREADS), MAX_THREADS))

        task_id = uuid.uuid4().hex[:12]
        part_path = target_dir / f".xt_{task_id}_{clean_name}.xtpart"

        task: Dict[str, Any] = {
            "task_id": task_id,
            "url": url,
            "filename": clean_name,
            "category": classify_category(clean_name),
            "save_dir": str(target_dir),
            "part_path": str(part_path),
            "output_path": None,
            "total_bytes": int(total_bytes or 0),
            "total_str": format_bytes(total_bytes) if total_bytes > 0 else "",
            "downloaded_bytes": 0,
            "downloaded_str": "0 B",
            "progress": 0.0,
            "speed": "",
            "speed_bps": 0.0,
            "eta": "",
            "resume_capable": bool(resume_capable),
            "speed_limit_enabled": False,
            "speed_limit_kbps": 0.0,
            "completion_options": normalize_completion_options(None),
            "requested_threads": req_threads,
            "connections": req_threads,
            "segments": _make_segments(total_bytes, req_threads) if total_bytes > 0 else [],
            "status": "queued" if start_now else "paused",
            "message": "กำลังเตรียมเชื่อมต่อ 36 เธรด..." if start_now else "เพิ่มเข้าคิวแล้ว (กด 'โหลดต่อ' เพื่อเริ่ม)",
            "error": None,
            "referer": referer,
            "user_agent": user_agent or DEFAULT_UA,
            "cookie_header": cookie_header,
            "created_at": time.time(),
        }

        with self._lock:
            self._tasks[task_id] = task
        self._save_state()

        emit_log("FILE-DM", f"เพิ่มงานใหม่ [{req_threads} เธรด]: {clean_name}", level="info")
        if start_now:
            self._launch_worker(task_id)
        return task_id

    def _launch_worker(self, task_id: str) -> None:
        pause_ev = threading.Event()
        cancel_ev = threading.Event()
        with self._lock:
            self._controls[task_id] = {"pause": pause_ev, "cancel": cancel_ev}
            task = self._tasks.get(task_id)
            if task:
                self._limiters.set_limit(
                    task_id,
                    bool(task.get("speed_limit_enabled", False)),
                    float(task.get("speed_limit_kbps") or 0.0),
                )
        t = threading.Thread(target=self._run_task, args=(task_id, pause_ev, cancel_ev), daemon=True)
        t.start()
        self._notify_task_started(task_id)

    def pause_task(self, task_id: str) -> bool:
        with self._lock:
            ctrl = self._controls.get(task_id)
            task = self._tasks.get(task_id)
            if not task:
                return False
            if ctrl:
                ctrl["pause"].set()
            if task["status"] in ("queued", "downloading"):
                task["status"] = "paused"
                task["speed"] = ""
                task["eta"] = ""
                task["message"] = "กำลังหยุดชั่วคราว..."
        self._save_state()
        return True

    def resume_task(self, task_id: str) -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task or task["status"] not in ("paused", "error"):
                return False
            task["status"] = "queued"
            task["error"] = None
            task["message"] = "กำลังเชื่อมต่อเพื่อดาวน์โหลดต่อ..."
        self._launch_worker(task_id)
        return True

    def restart_task(self, task_id: str) -> bool:
        with self._lock:
            ctrl = self._controls.get(task_id)
            if ctrl:
                ctrl["cancel"].set()
            task = self._tasks.get(task_id)
            if not task:
                return False
            part_path = task.get("part_path")
            req_threads = int(task.get("requested_threads") or MAX_THREADS)
            total_bytes = int(task.get("total_bytes") or 0)
            task.update(
                status="queued",
                progress=0.0,
                downloaded_bytes=0,
                downloaded_str="0 B",
                speed="",
                eta="",
                error=None,
                output_path=None,
                connections=req_threads,
                segments=_make_segments(total_bytes, req_threads) if total_bytes > 0 else [],
                message=f"กำลังเริ่มดาวน์โหลดใหม่ตั้งแต่ 0% ({req_threads} เธรด)...",
            )
        if part_path:
            try:
                Path(part_path).unlink(missing_ok=True)
            except OSError:
                pass
        self._save_state()
        emit_log("FILE-DM", f"เริ่มดาวน์โหลดใหม่ตั้งแต่ต้น: {task.get('filename', task_id)}", level="info")
        self._launch_worker(task_id)
        return True

    def cancel_task(self, task_id: str) -> bool:
        with self._lock:
            ctrl = self._controls.get(task_id)
            task = self._tasks.get(task_id)
            if not task:
                return False
            if ctrl:
                ctrl["cancel"].set()
            part_path = task.get("part_path")
            task["status"] = "cancelled"
            task["speed"] = ""
            task["eta"] = ""
            task["message"] = "ยกเลิกโดยผู้ใช้"
        if part_path:
            try:
                Path(part_path).unlink(missing_ok=True)
            except OSError:
                pass
        self._save_state()
        return True

    def delete_task(self, task_id: str) -> bool:
        self.cancel_task(task_id)
        with self._lock:
            removed = self._tasks.pop(task_id, None) is not None
            self._controls.pop(task_id, None)
        self._save_state()
        return removed

    def clear_finished(self) -> int:
        with self._lock:
            to_del = [
                tid
                for tid, t in self._tasks.items()
                if t.get("status") in ("completed", "error", "cancelled")
            ]
            for tid in to_del:
                self._tasks.pop(tid, None)
                self._controls.pop(tid, None)
        self._save_state()
        return len(to_del)

    # ------------------------------------------------------------------
    # Core 36-Thread Segmented Engine
    # ------------------------------------------------------------------
    def _run_task(self, task_id: str, pause_ev: threading.Event, cancel_ev: threading.Event) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return
            url = task["url"]
            filename = task["filename"]
            save_dir = Path(task["save_dir"])
            part_path = Path(task["part_path"])
            req_threads = int(task.get("requested_threads") or MAX_THREADS)
            referer = task.get("referer") or ""
            user_agent = task.get("user_agent") or DEFAULT_UA
            cookie_header = task.get("cookie_header") or ""
            total_bytes = int(task.get("total_bytes") or 0)
            resume_capable = bool(task.get("resume_capable", True))
            existing_segs = list(task.get("segments") or [])

        try:
            self._update(task_id, status="downloading", message="กำลังตรวจสอบข้อมูลไฟล์จากเซิร์ฟเวอร์...")

            # Probe if we don't know size yet
            if total_bytes <= 0:
                probed = probe_remote_file(
                    url=url,
                    referer=referer,
                    user_agent=user_agent,
                    cookie_header=cookie_header,
                    suggested_filename=filename,
                    timeout=12.0,
                )
                url = probed["final_url"] or url
                total_bytes = int(probed["total_bytes"] or 0)
                resume_capable = bool(probed["resume_capable"])
                if not filename or filename == "download.bin":
                    filename = probed["filename"]
                self._update(
                    task_id,
                    url=url,
                    filename=filename,
                    category=classify_category(filename),
                    total_bytes=total_bytes,
                    total_str=format_bytes(total_bytes) if total_bytes > 0 else "ไม่ทราบขนาด",
                    resume_capable=resume_capable,
                )

            if cancel_ev.is_set() or pause_ev.is_set():
                return

            # Decide adaptive thread count
            can_multi = resume_capable and total_bytes >= (MIN_CHUNK_PER_THREAD * 2)
            eff_threads = (
                min(req_threads, max(1, total_bytes // MIN_CHUNK_PER_THREAD), MAX_THREADS)
                if can_multi
                else 1
            )

            # Check if we can resume existing segments cleanly
            resuming = (
                can_multi
                and part_path.exists()
                and part_path.stat().st_size == total_bytes
                and len(existing_segs) > 0
                and all("start" in s and "end" in s and "pos" in s for s in existing_segs)
            )
            if resuming:
                segments = [dict(s) for s in existing_segs]
                eff_threads = len(segments)
            else:
                segments = _make_segments(total_bytes, eff_threads)
                save_dir.mkdir(parents=True, exist_ok=True)
                with open(part_path, "wb") as f:
                    if total_bytes > 0 and can_multi:
                        f.truncate(total_bytes)

            self._update(
                task_id,
                connections=eff_threads,
                segments=[dict(s) for s in segments],
                message=f"กำลังดาวน์โหลด ({eff_threads} เธรด)..." if eff_threads > 1 else "กำลังดาวน์โหลด (Single Stream)...",
            )

            hdrs = build_request_headers(referer=referer, user_agent=user_agent, cookie_header=cookie_header)
            sess = requests.Session()
            adapter = HTTPAdapter(pool_connections=MAX_THREADS + 4, pool_maxsize=MAX_THREADS + 4)
            sess.mount("http://", adapter)
            sess.mount("https://", adapter)

            try:
                if eff_threads > 1:
                    ok = self._download_multi_thread(
                        task_id, sess, url, hdrs, part_path, total_bytes, segments, pause_ev, cancel_ev
                    )
                    if not ok and not pause_ev.is_set() and not cancel_ev.is_set():
                        # Automatic graceful fallback to Single-Stream if host rejected parallel Range requests
                        emit_log(
                            "FILE-DM",
                            f"เซิร์ฟเวอร์จำกัดการเชื่อมต่อหลายเส้น สลับเป็น Single-Stream อัตโนมัติ: {filename}",
                            level="warn",
                        )
                        segments = _make_segments(total_bytes, 1)
                        self._update(
                            task_id,
                            connections=1,
                            resume_capable=False,
                            segments=[dict(s) for s in segments],
                            message="กำลังดาวน์โหลด (Single-Stream Fallback)...",
                        )
                        self._download_single_stream(
                            task_id, sess, url, hdrs, part_path, total_bytes, segments, pause_ev, cancel_ev
                        )
                else:
                    self._download_single_stream(
                        task_id, sess, url, hdrs, part_path, total_bytes, segments, pause_ev, cancel_ev
                    )
            finally:
                sess.close()

            if cancel_ev.is_set():
                try:
                    part_path.unlink(missing_ok=True)
                except OSError:
                    pass
                self._update(task_id, status="cancelled", speed="", speed_bps=0.0, eta="", message="ยกเลิกโดยผู้ใช้")
                self._limiters.remove(task_id)
                self._save_state()
                return

            if pause_ev.is_set():
                self._update(
                    task_id,
                    status="paused",
                    speed="",
                    speed_bps=0.0,
                    eta="",
                    segments=[dict(s) for s in segments],
                    message="หยุดชั่วคราว (กด 'โหลดต่อ' เพื่อดาวน์โหลดต่อได้ทันที)",
                )
                self._save_state()
                return

            # Finalize: move .xtpart -> unique final target path
            final_path = unique_target_path(save_dir, filename)
            part_path.replace(final_path)
            final_size = final_path.stat().st_size if final_path.exists() else total_bytes
            for s in segments:
                s["fill_pct"] = 100.0
                s["status"] = "Completed ✓"

            self._update(
                task_id,
                status="completed",
                progress=100.0,
                speed="",
                speed_bps=0.0,
                eta="00:00",
                downloaded_bytes=final_size,
                downloaded_str=format_bytes(final_size) or "0 B",
                total_bytes=final_size,
                total_str=format_bytes(final_size) or "0 B",
                output_path=str(final_path),
                filename=final_path.name,
                segments=[dict(s) for s in segments],
                message=f"ดาวน์โหลดเสร็จสมบูรณ์ → {final_path.name}",
            )
            self._limiters.remove(task_id)
            self._save_state()
            emit_log("FILE-DM", f"ดาวน์โหลดเสร็จสมบูรณ์ ({eff_threads} เธรด): {final_path}", level="ok")
            with self._lock:
                comp_opts = dict(self._tasks.get(task_id, {}).get("completion_options") or {})
            execute_completion_actions(str(final_path), final_path.name, comp_opts)

        except Exception as exc:
            if cancel_ev.is_set():
                return
            err_msg = str(exc) or "เกิดข้อผิดพลาดระหว่างดาวน์โหลด"
            self._update(task_id, status="error", speed="", speed_bps=0.0, eta="", error=err_msg, message=f"ผิดพลาด: {err_msg}")
            self._save_state()
            emit_log("FILE-DM", f"ดาวน์โหลดไม่สำเร็จ [{filename[:40]}]: {err_msg}", level="err")

    def _download_multi_thread(
        self,
        task_id: str,
        sess: requests.Session,
        url: str,
        hdrs: Dict[str, str],
        part_path: Path,
        total_bytes: int,
        segments: List[Dict[str, Any]],
        pause_ev: threading.Event,
        cancel_ev: threading.Event,
    ) -> bool:
        file_lock = threading.Lock()
        prog_lock = threading.Lock()
        already_dl = sum(max(0, s["pos"] - s["start"]) for s in segments)
        total_dl = [already_dl]
        session_start_dl = already_dl
        start_time = time.time()
        last_ui = [0.0]
        last_persist = [time.time()]
        fatal_errors: List[str] = []
        limiter = self._limiters.get(task_id)

        fh = open(part_path, "r+b")

        def update_ui(force: bool = False) -> None:
            now = time.time()
            if not force and (now - last_ui[0] < 0.25):
                return
            last_ui[0] = now
            with prog_lock:
                dl = total_dl[0]
                elapsed = max(0.2, now - start_time)
                spd = max(0.0, (dl - session_start_dl) / elapsed)
                rem = max(0, total_bytes - dl)
                eta = (rem / spd) if spd > 0 else 0
                pct = min(99.9, (dl / total_bytes) * 100.0) if total_bytes > 0 else 0.0
                seg_snap = [dict(s) for s in segments]
            self._update(
                task_id,
                status="downloading",
                progress=round(pct, 2),
                downloaded_bytes=dl,
                downloaded_str=format_bytes(dl) or "0 B",
                speed=f"{format_bytes(spd)}/s" if spd > 0 else "",
                speed_bps=round(spd, 1),
                eta=format_duration(eta) if eta > 0 else "",
                segments=seg_snap,
                message=f"กำลังดาวน์โหลด ({len(segments)} เธรด)...",
            )
            if now - last_persist[0] >= 3.0:
                last_persist[0] = now
                self._save_state()

        def worker_segment(idx: int) -> bool:
            seg = segments[idx]
            seg_len = max(1, seg["end"] - seg["start"] + 1)
            if seg["pos"] > seg["end"]:
                seg["fill_pct"] = 100.0
                seg["status"] = "Completed ✓"
                return True

            for attempt in range(5):
                if cancel_ev.is_set() or pause_ev.is_set():
                    return True
                cur_pos = seg["pos"]
                if cur_pos > seg["end"]:
                    seg["fill_pct"] = 100.0
                    seg["status"] = "Completed ✓"
                    return True
                req_hdrs = dict(hdrs)
                req_hdrs["Range"] = f"bytes={cur_pos}-{seg['end']}"
                try:
                    with sess.get(url, headers=req_hdrs, stream=True, timeout=20) as r:
                        if r.status_code == 200 and idx > 0:
                            # Server ignored Range header completely -> signal fallback
                            return False
                        if r.status_code in (429, 500, 502, 503, 504):
                            seg["status"] = f"Retry {attempt + 1}..."
                            time.sleep(0.5 * (attempt + 1))
                            continue
                        r.raise_for_status()
                        seg["status"] = "Receiving data..."
                        for chunk in r.iter_content(chunk_size=65536):
                            if cancel_ev.is_set() or pause_ev.is_set():
                                seg["status"] = "Paused"
                                return True
                            if not chunk:
                                continue
                            # Trim if server sends slightly beyond requested end
                            remaining = (seg["end"] - seg["pos"]) + 1
                            if remaining <= 0:
                                break
                            if len(chunk) > remaining:
                                chunk = chunk[:remaining]
                            write_at = seg["pos"]
                            with file_lock:
                                fh.seek(write_at)
                                fh.write(chunk)
                            n = len(chunk)
                            limiter.consume(n, cancel_ev=cancel_ev, pause_ev=pause_ev)
                            with prog_lock:
                                seg["pos"] += n
                                seg["downloaded"] = seg["pos"] - seg["start"]
                                seg["downloaded_str"] = format_bytes(seg["downloaded"]) or "0 B"
                                seg["fill_pct"] = round(min(100.0, (seg["downloaded"] / seg_len) * 100.0), 1)
                                total_dl[0] += n
                            update_ui(False)
                        if seg["pos"] > seg["end"]:
                            seg["fill_pct"] = 100.0
                            seg["status"] = "Completed ✓"
                            update_ui(False)
                            return True
                except Exception as exc:
                    if cancel_ev.is_set() or pause_ev.is_set():
                        return True
                    seg["status"] = f"Retrying ({attempt + 1}/5)..."
                    if attempt == 4:
                        fatal_errors.append(str(exc))
                        return False
                    time.sleep(0.5 * (attempt + 1))
            return False

        try:
            with ThreadPoolExecutor(max_workers=len(segments)) as pool:
                futs = [pool.submit(worker_segment, i) for i in range(len(segments))]
                results = [f.result() for f in as_completed(futs)]
        finally:
            try:
                fh.flush()
                fh.close()
            except Exception:
                pass

        if cancel_ev.is_set() or pause_ev.is_set():
            return True

        if all(results):
            update_ui(True)
            return True

        # If almost nothing downloaded, allow caller to cleanly fallback to single-stream
        if total_dl[0] < 128 * 1024:
            return False
        raise RuntimeError(fatal_errors[0] if fatal_errors else "บางเธรดขาดการเชื่อมต่อ กรุณากด 'โหลดต่อ'")

    def _download_single_stream(
        self,
        task_id: str,
        sess: requests.Session,
        url: str,
        hdrs: Dict[str, str],
        part_path: Path,
        total_bytes: int,
        segments: List[Dict[str, Any]],
        pause_ev: threading.Event,
        cancel_ev: threading.Event,
    ) -> None:
        seg = segments[0]
        start_time = time.time()
        last_ui = 0.0
        dl = 0
        limiter = self._limiters.get(task_id)

        with sess.get(url, headers=hdrs, stream=True, timeout=30) as r:
            r.raise_for_status()
            if total_bytes <= 0:
                cl = r.headers.get("Content-Length") or ""
                if cl.strip().isdigit():
                    total_bytes = int(cl)
                    self._update(task_id, total_bytes=total_bytes, total_str=format_bytes(total_bytes) or "")
            seg["status"] = "Receiving data..."
            with open(part_path, "wb") as fh:
                for chunk in r.iter_content(chunk_size=65536):
                    if cancel_ev.is_set() or pause_ev.is_set():
                        return
                    if not chunk:
                        continue
                    fh.write(chunk)
                    n = len(chunk)
                    dl += n
                    limiter.consume(n, cancel_ev=cancel_ev, pause_ev=pause_ev)
                    now = time.time()
                    if now - last_ui >= 0.25:
                        last_ui = now
                        elapsed = max(0.2, now - start_time)
                        spd = dl / elapsed
                        pct = min(99.9, (dl / total_bytes) * 100.0) if total_bytes > 0 else 0.0
                        eta = ((total_bytes - dl) / spd) if (total_bytes > 0 and spd > 0) else 0
                        seg["downloaded"] = dl
                        seg["downloaded_str"] = format_bytes(dl) or "0 B"
                        seg["fill_pct"] = round(pct, 1)
                        self._update(
                            task_id,
                            status="downloading",
                            progress=round(pct, 2),
                            downloaded_bytes=dl,
                            downloaded_str=format_bytes(dl) or "0 B",
                            speed=f"{format_bytes(spd)}/s" if spd > 0 else "",
                            speed_bps=round(spd, 1),
                            eta=format_duration(eta) if eta > 0 else "",
                            segments=[dict(seg)],
                            message="กำลังดาวน์โหลด (Single Stream)...",
                        )
        seg["downloaded"] = dl
        seg["downloaded_str"] = format_bytes(dl) or "0 B"
        seg["fill_pct"] = 100.0
        seg["status"] = "Completed ✓"


file_download_manager = UniversalFileDownloadManager()
