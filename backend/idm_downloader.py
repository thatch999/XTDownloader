import concurrent.futures
import gc
import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import unquote, urljoin, urlparse

import requests
from requests.adapters import HTTPAdapter
import urllib3
import yt_dlp

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

from backend.downloader import (
    COOKIES_FILE,
    TEMP_DIR,
    ensure_ffmpeg,
    format_bytes,
    format_duration,
    sanitize_filename,
)
from backend.live_log import emit_log
from backend.paths import DATA_DIR
from backend.project_store import load_settings
from backend.speed_limiter import (
    SpeedLimiterRegistry,
    execute_completion_actions,
    normalize_completion_options,
)

MEDIA_QUEUE_STATE_FILE = DATA_DIR / "saved_projects" / "media_queue_state.json"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/132.0.0.0 Safari/537.36"
)


def get_media_threads() -> int:
    try:
        val = int(load_settings().get("media_threads") or 8)
        return 36 if val >= 36 else 8
    except Exception:
        return 8


def get_download_dir() -> Path:
    settings = load_settings()
    d = Path(settings.get("download_dir") or (Path.home() / "Downloads" / "XT Downloader"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def unique_target_path(directory: Path, filename: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    candidate = directory / filename
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    idx = 2
    while True:
        cand = directory / f"{stem} ({idx}){suffix}"
        if not cand.exists():
            return cand
        idx += 1


def write_netscape_cookies(cookies: List[Dict[str, Any]], dest: Path) -> Optional[Path]:
    """Convert chrome.cookies list into a Netscape cookies.txt file for yt-dlp."""
    if not cookies:
        return None
    lines = ["# Netscape HTTP Cookie File", ""]
    count = 0
    for c in cookies:
        domain = str(c.get("domain") or "").strip()
        name = str(c.get("name") or "").strip()
        value = str(c.get("value") or "")
        if not domain or not name:
            continue
        include_sub = "TRUE" if domain.startswith(".") else "FALSE"
        path = str(c.get("path") or "/")
        secure = "TRUE" if c.get("secure") else "FALSE"
        exp = int(float(c.get("expirationDate") or 0))
        lines.append(f"{domain}\t{include_sub}\t{path}\t{secure}\t{exp}\t{name}\t{value}")
        count += 1
    if count == 0:
        return None
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return dest


def guess_kind(url: str, declared_kind: str = "") -> str:
    k = (declared_kind or "").lower().strip()
    if k in ("direct", "hls", "page"):
        return k
    low = url.lower().split("?", 1)[0]
    if low.endswith(".m3u8") or low.endswith(".mpd") or ".m3u8" in url.lower():
        return "hls"
    if any(low.endswith(ext) for ext in (".mp4", ".webm", ".mkv", ".mov", ".m4v", ".m4a", ".mp3")):
        return "direct"
    return "page"


def guess_title_from_url(url: str, fallback: str = "xt_video") -> str:
    parsed = urlparse(url)
    base = unquote(Path(parsed.path).stem or "").strip()
    if base and len(base) >= 3 and base.lower() not in ("video", "index", "playlist", "master", "media", "watch"):
        return base[:90]
    return fallback


def format_duration_thai(seconds: Optional[float]) -> str:
    if not seconds or seconds <= 0:
        return ""
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h} ชม. {m} นาที" if m > 0 else f"{h} ชม."
    if m > 0:
        return f"{m} นาที {s} วิ" if s > 0 and m < 10 else f"{m} นาที"
    return f"{s} วินาที"


def is_junk_title(name: str) -> bool:
    s = (name or "").strip()
    if not s:
        return True
    low = s.lower()
    if low in ("index", "master", "playlist", "video", "media", "stream", "manifest", "chunklist", "watch", "embed", "hls", "mp4"):
        return True
    # HLS technical filenames like index-f3-v1-a1, master_720p, chunklist_b2500000, playlist-v1, seg_001
    if re.match(r"^(?:index|master|playlist|chunklist|manifest|stream|hls|media|video|seg)[-_.\s]*[a-z0-9_-]*$", low) and " " not in low:
        return True
    if re.search(r"\bf\d+-v\d+(?:-a\d+)?\b", low) or re.fullmatch(r"(?:v\d+-a\d+|f\d+|[a-z]?\d{3,4}p?)", low):
        return True
    # Long hex/alphanumeric hash (e.g. 84430e6b22fc4b0b51b419e3168)
    if re.fullmatch(r"[0-9a-f_-]{14,}", low):
        return True
    if re.fullmatch(r"[0-9a-zA-Z_-]{20,}", s) and " " not in s:
        return True
    return False


def _parse_m3u8_duration(text: str) -> float:
    total = 0.0
    for m in re.finditer(r"#EXTINF:\s*([0-9]+(?:\.[0-9]+)?)", text):
        try:
            total += float(m.group(1))
        except ValueError:
            pass
    return total


def probe_hls_manifest(
    url: str,
    referer: str = "",
    origin: str = "",
    user_agent: str = "",
    cookie_header: str = "",
) -> Dict[str, Any]:
    """Fetch and parse an M3U8 master/media playlist to extract quality variants, bitrate, and duration."""
    headers: Dict[str, str] = {"User-Agent": user_agent or DEFAULT_UA}
    if referer:
        headers["Referer"] = referer
    if origin:
        headers["Origin"] = origin
    elif referer and referer.startswith(("http://", "https://")):
        p = urlparse(referer)
        if p.scheme and p.netloc:
            headers["Origin"] = f"{p.scheme}://{p.netloc}"
    if cookie_header:
        headers["Cookie"] = cookie_header

    resp = requests.get(url, headers=headers, timeout=8, verify=False)
    resp.raise_for_status()
    text = resp.text or ""
    if "#EXTM3U" not in text:
        return {"is_hls": False, "duration": 0.0, "duration_str": "", "variants": []}

    base_url = resp.url or url
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    # Case A: Master playlist with #EXT-X-STREAM-INF variants
    variants: List[Dict[str, Any]] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("#EXT-X-STREAM-INF:"):
            attrs = line.split(":", 1)[1]
            bw_m = re.search(r"AVERAGE-BANDWIDTH=(\d+)", attrs) or re.search(r"BANDWIDTH=(\d+)", attrs)
            res_m = re.search(r"RESOLUTION=(\d+)x(\d+)", attrs)
            bandwidth = int(bw_m.group(1)) if bw_m else 0
            width = int(res_m.group(1)) if res_m else 0
            height = int(res_m.group(2)) if res_m else 0

            # Next non-comment line is the variant URI
            j = i + 1
            while j < len(lines) and lines[j].startswith("#"):
                j += 1
            if j < len(lines):
                var_url = urljoin(base_url, lines[j])
                kbps = int(round(bandwidth / 1000)) if bandwidth else 0
                if height >= 2160:
                    q_label = "2160p 4K"
                elif height >= 1440:
                    q_label = "1440p 2K"
                elif height >= 1080:
                    q_label = "1080p HD"
                elif height >= 720:
                    q_label = "720p HD"
                elif height > 0:
                    q_label = f"{height}p"
                elif kbps > 0:
                    q_label = f"{kbps} kbps"
                else:
                    q_label = "Auto"

                variants.append(
                    {
                        "url": var_url,
                        "width": width,
                        "height": height,
                        "bandwidth": bandwidth,
                        "kbps": kbps,
                        "quality_label": q_label,
                    }
                )
                i = j
        i += 1

    duration = 0.0
    if variants:
        # Sort highest quality first, deduplicate by URL
        seen_urls = set()
        deduped = []
        for v in sorted(variants, key=lambda x: (x["height"], x["bandwidth"]), reverse=True):
            if v["url"] not in seen_urls:
                seen_urls.add(v["url"])
                deduped.append(v)
        variants = deduped

        # Probe the first (or smallest) variant once to obtain exact movie duration
        try:
            probe_target = variants[-1]["url"]
            vr = requests.get(probe_target, headers=headers, timeout=6, verify=False)
            if vr.ok and "#EXTINF" in (vr.text or ""):
                duration = _parse_m3u8_duration(vr.text)
        except Exception:
            pass

        dur_str = format_duration_thai(duration)
        for v in variants:
            v["duration"] = round(duration, 1)
            v["duration_str"] = dur_str
            est_bytes = int((v["bandwidth"] / 8.0) * duration) if (v["bandwidth"] > 0 and duration > 0) else 0
            v["est_size"] = est_bytes
            v["est_size_str"] = format_bytes(est_bytes) if est_bytes > 0 else ""
        return {"is_hls": True, "is_master": True, "duration": round(duration, 1), "duration_str": dur_str, "variants": variants}

    # Case B: Single media playlist (#EXTINF segments directly)
    duration = _parse_m3u8_duration(text)
    dur_str = format_duration_thai(duration)
    return {
        "is_hls": True,
        "is_master": False,
        "duration": round(duration, 1),
        "duration_str": dur_str,
        "variants": [],
    }


def detect_disguised_or_raw_ts(filepath: Path) -> str:
    """
    Inspect the first 16 KB of a downloaded media file.
    Returns:
      - "disguised_ts" if a fake image/junk header (WEBP, PNG, JPEG, GIF, BMP, etc.) precedes MPEG-TS packets
      - "raw_ts"       if file is raw MPEG-TS starting at offset 0 (needs clean MP4 remux)
      - "ok"           if already a valid MP4/MKV/WebM/MP3/M4A container
    """
    try:
        with open(filepath, "rb") as f:
            head = f.read(16384)
    except OSError:
        return "ok"
    if len(head) < 564:
        return "ok"

    # Standard ISO BMFF / MP4 / M4A (ftyp box) or EBML (MKV / WebM)
    if head[4:8] in (b"ftyp", b"moov", b"mdat") or head[:4] == b"\x1a\x45\xdf\xa3":
        return "ok"

    # Raw MPEG-TS starting cleanly at byte 0
    if head[0] == 0x47 and head[188] == 0x47 and head[376] == 0x47:
        # Still scan first 16 KB in case fake headers appear between segments? Handled cleanly by remux/clean
        return "raw_ts"

    # Search for MPEG-TS 3-packet sync pattern after fake WEBP/PNG/JPG/GIF/BMP header
    lim = len(head) - 377
    idx = head.find(b"\x47", 1)
    while idx != -1 and idx <= lim:
        if head[idx + 188] == 0x47 and head[idx + 376] == 0x47:
            return "disguised_ts"
        idx = head.find(b"\x47", idx + 1)

    return "ok"


def strip_fake_headers_from_ts(src_path: Path, clean_ts_path: Path) -> int:
    """
    Fast streaming MPEG-TS sanitizer.
    Strips fake prepended image headers (RIFF/WEBP, PNG, JPG, GIF, BMP, etc.) between every HLS segment
    and writes only synchronized 188-byte MPEG-TS packets to clean_ts_path.
    Returns total stripped junk bytes.
    """
    CHUNK_SIZE = 8 * 1024 * 1024
    GUARD = 564  # 3 * 188 bytes for sync lookahead
    stripped = 0
    carry = b""

    with open(src_path, "rb") as fin, open(clean_ts_path, "wb") as fout:
        while True:
            chunk = fin.read(CHUNK_SIZE)
            eof = not chunk
            buf = carry + chunk
            n = len(buf)
            if n < 188:
                stripped += n
                break

            limit = n if eof else max(0, n - GUARD)
            pos = 0

            while pos < limit:
                # Find sync if current byte is not a valid 188-byte TS packet start
                if buf[pos] != 0x47 or (pos + 376 < n and (buf[pos + 188] != 0x47 or buf[pos + 376] != 0x47)):
                    found = -1
                    search_from = pos
                    max_sync = n - 377
                    while search_from <= max_sync:
                        cand = buf.find(b"\x47", search_from)
                        if cand == -1 or cand > max_sync:
                            break
                        if buf[cand + 188] == 0x47 and buf[cand + 376] == 0x47:
                            found = cand
                            break
                        search_from = cand + 1
                    if found == -1:
                        if eof:
                            stripped += n - pos
                            pos = n
                        break
                    stripped += found - pos
                    pos = found
                    if pos >= limit:
                        break

                # Fast-scan contiguous synchronized 188-byte TS packets
                start = pos
                while pos + 188 <= limit and buf[pos] == 0x47:
                    # Peek next packet sync when available to catch mid-stream fake image headers immediately
                    if pos + 376 < n and buf[pos + 188] != 0x47:
                        pos += 188
                        break
                    pos += 188

                if pos > start:
                    fout.write(buf[start:pos])
                elif eof:
                    stripped += n - pos
                    pos = n
                    break
                else:
                    break

            if eof:
                break
            carry = buf[pos:]

    return stripped


def sanitize_and_remux_to_mp4(src_path: Path, work_dir: Path) -> Path:
    """
    Detect WEBP/PNG/JPG-disguised MPEG-TS (or raw MPEG-TS saved as .mp4),
    strip fake headers if present, and remux losslessly via FFmpeg into a true seekable MP4.
    """
    kind = detect_disguised_or_raw_ts(src_path)
    if kind == "ok":
        return src_path

    ensure_ffmpeg()
    ff = shutil.which("ffmpeg")
    if not ff:
        return src_path

    ts_input = src_path
    if kind == "disguised_ts":
        clean_ts = work_dir / "sanitized_stream.ts"
        stripped = strip_fake_headers_from_ts(src_path, clean_ts)
        emit_log(
            "XT-EXT",
            f"ตรวจพบสตรีมซ่อนหัวไฟล์ภาพ (WEBP/PNG) — ล้างขยะ {format_bytes(stripped)} ออกและจัดเรียง MPEG-TS ใหม่เรียบร้อย",
            level="ok",
        )
        if clean_ts.exists() and clean_ts.stat().st_size > 10240:
            ts_input = clean_ts

    remux_mp4 = work_dir / "remuxed_clean.mp4"
    err_log = work_dir / "ffmpeg_remux.log"
    cmd = [
        ff,
        "-y",
        "-fflags",
        "+genpts+discardcorrupt",
        "-i",
        str(ts_input),
        "-map",
        "0:v?",
        "-map",
        "0:a?",
        "-c",
        "copy",
        "-bsf:a",
        "aac_adtstoasc",
        "-movflags",
        "+faststart",
        str(remux_mp4),
    ]
    with open(err_log, "wb") as lf:
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=lf, creationflags=NO_WINDOW)

    if res.returncode == 0 and remux_mp4.exists() and remux_mp4.stat().st_size > 10240:
        emit_log("XT-EXT", "แปลงโครงสร้างเป็นไฟล์ MP4 มาตรฐาน (+faststart) เสร็จสมบูรณ์", level="ok")
        return remux_mp4

    # Fallback without aac_adtstoasc in case audio is MP3/AC3/Opus instead of ADTS AAC
    cmd_no_bsf = [
        ff,
        "-y",
        "-fflags",
        "+genpts+discardcorrupt",
        "-i",
        str(ts_input),
        "-map",
        "0:v?",
        "-map",
        "0:a?",
        "-c",
        "copy",
        "-movflags",
        "+faststart",
        str(remux_mp4),
    ]
    with open(err_log, "wb") as lf:
        res2 = subprocess.run(cmd_no_bsf, stdout=subprocess.DEVNULL, stderr=lf, creationflags=NO_WINDOW)
    if res2.returncode == 0 and remux_mp4.exists() and remux_mp4.stat().st_size > 10240:
        return remux_mp4

    return ts_input


def make_initial_segments(count: int) -> List[Dict[str, Any]]:
    n = max(1, min(int(count or 8), 36))
    span = 100.0 / n
    return [
        {
            "id": i + 1,
            "start_pct": round(i * span, 2),
            "span_pct": round(span, 2),
            "fill_pct": 0.0,
            "downloaded": 0,
            "downloaded_str": "0 B",
            "status": "Connecting...",
        }
        for i in range(n)
    ]


class IdmDownloadManager:
    """IDM-style multi-connection (8 threads) + HLS + yt-dlp download queue."""

    def __init__(self) -> None:
        self._tasks: Dict[str, Dict[str, Any]] = {}
        self._cancels: Dict[str, threading.Event] = {}
        self._pauses: Dict[str, threading.Event] = {}
        self._specs: Dict[str, Dict[str, Any]] = {}
        self._limiters = SpeedLimiterRegistry()
        self.on_task_started = None  # Optional callback(source: str, task_id: str, title: str)
        self._lock = threading.RLock()
        self._load_state()

    def _notify_task_started(self, task_id: str) -> None:
        cb = self.on_task_started
        if not callable(cb):
            return
        task = self.get_task(task_id)
        if not task:
            return
        title = task.get("filename") or task.get("title") or task_id
        try:
            threading.Thread(target=cb, args=("media", task_id, title), daemon=True).start()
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
            snap = dict(task)
        self._limiters.set_limit(task_id, lim_en, lim_kb)
        self._save_state()
        return snap

    def _run_completion_hooks(self, task_id: str, final_path: Path) -> None:
        with self._lock:
            comp_opts = dict(self._tasks.get(task_id, {}).get("completion_options") or {})
        self._limiters.remove(task_id)
        execute_completion_actions(str(final_path), final_path.name, comp_opts)

    def _load_state(self) -> None:
        if not MEDIA_QUEUE_STATE_FILE.exists():
            return
        try:
            data = json.loads(MEDIA_QUEUE_STATE_FILE.read_text(encoding="utf-8"))
            for t in data.get("tasks") or []:
                tid = t.get("task_id")
                if not tid:
                    continue
                if t.get("status") in ("queued", "downloading", "processing"):
                    t["status"] = "paused"
                    t["speed"] = ""
                    t["eta"] = ""
                    t["message"] = "หยุดชั่วคราว (กด 'โหลดต่อ' หรือ 'โหลดใหม่' ได้ทันที)"
                self._tasks[tid] = t
            for tid, sp in (data.get("specs") or {}).items():
                if tid in self._tasks and isinstance(sp, dict):
                    sp.setdefault("cookies", [])
                    sp.setdefault("cookie_header", "")
                    self._specs[tid] = sp
        except Exception:
            pass

    def _save_state(self) -> None:
        try:
            MEDIA_QUEUE_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            with self._lock:
                ordered = sorted(self._tasks.values(), key=lambda x: x.get("created_at", 0.0), reverse=True)[:80]
                keep_ids = {t["task_id"] for t in ordered if t.get("task_id")}
                safe_specs: Dict[str, Dict[str, Any]] = {}
                for tid in keep_ids:
                    sp = self._specs.get(tid)
                    if sp:
                        # Persist URL/headers/title/mode/quality without dumping raw session cookies to disk
                        safe_specs[tid] = {
                            k: v for k, v in sp.items() if k not in ("cookies", "cookie_header")
                        }
                payload = {"tasks": ordered, "specs": safe_specs}
            tmp = MEDIA_QUEUE_STATE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(MEDIA_QUEUE_STATE_FILE)
        except Exception:
            pass

    def _update(self, task_id: str, **kwargs: Any) -> None:
        with self._lock:
            if task_id in self._tasks:
                self._tasks[task_id].update(kwargs)

    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            t = self._tasks.get(task_id)
            return dict(t) if t else None

    def list_tasks(self) -> List[Dict[str, Any]]:
        with self._lock:
            items = [dict(t) for t in self._tasks.values()]
        items.sort(key=lambda x: x.get("created_at", 0.0), reverse=True)
        return items

    def _cleanup_work_dir(self, task_id: str) -> None:
        work_dir = TEMP_DIR / f"idm_{task_id}"
        gc.collect()
        for _ in range(4):
            if not work_dir.exists():
                break
            shutil.rmtree(work_dir, ignore_errors=True)
            if work_dir.exists():
                time.sleep(0.25)
                gc.collect()

    def pause_task(self, task_id: str) -> bool:
        with self._lock:
            pev = self._pauses.get(task_id)
            if pev:
                pev.set()
            if task_id in self._tasks and self._tasks[task_id]["status"] in ("queued", "downloading"):
                self._tasks[task_id]["status"] = "paused"
                self._tasks[task_id]["speed"] = ""
                self._tasks[task_id]["speed_bps"] = 0.0
                self._tasks[task_id]["eta"] = ""
                self._tasks[task_id]["message"] = "หยุดชั่วคราว (กด 'โหลดต่อ' เพื่อดาวน์โหลดต่อจากจุดเดิม)"
                emit_log("XT-EXT", f"หยุดชั่วคราว [{task_id}] (เก็บไฟล์ค้างไว้พร้อมโหลดต่อ)", level="warn")
                self._save_state()
                return True
        return False

    def resume_task(self, task_id: str) -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
            spec = self._specs.get(task_id)
            if not task or not spec or task["status"] not in ("paused", "error", "cancelled"):
                return False
            cancel_ev = threading.Event()
            pause_ev = threading.Event()
            self._cancels[task_id] = cancel_ev
            self._pauses[task_id] = pause_ev
            threads = max(1, min(get_media_threads(), 36))
            spec["threads"] = threads
            task["status"] = "queued"
            task["error"] = None
            task["speed"] = ""
            task["eta"] = ""
            task["message"] = f"กำลังเชื่อมต่อเพื่อโหลดต่อจากจุดเดิม ({threads} เธรด)..."

        emit_log("XT-EXT", f"เริ่มโหลดต่อจากจุดเดิม [{task_id}]: {spec['title'][:50]}", level="info")
        self._spawn_worker(task_id, cancel_ev, pause_ev, spec)
        return True

    def restart_task(self, task_id: str) -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
            spec = self._specs.get(task_id)
            if not task or not spec:
                return False
            old_c = self._cancels.get(task_id)
            if old_c:
                old_c.set()
            threads = max(1, min(get_media_threads(), 36))
            spec["threads"] = threads
            cancel_ev = threading.Event()
            pause_ev = threading.Event()
            self._cancels[task_id] = cancel_ev
            self._pauses[task_id] = pause_ev
            task.update(
                status="queued",
                progress=0.0,
                speed="",
                eta="",
                downloaded_str="0 B",
                error=None,
                output_path=None,
                filename=None,
                connections=threads,
                segments=make_initial_segments(threads),
                message=f"กำลังเริ่มดาวน์โหลดใหม่ตั้งแต่ 0% ({threads} เธรด)...",
            )

        self._cleanup_work_dir(task_id)
        emit_log("XT-EXT", f"เริ่มดาวน์โหลดใหม่ตั้งแต่ต้น [{task_id}]: {spec['title'][:50]}", level="info")
        self._spawn_worker(task_id, cancel_ev, pause_ev, spec)
        return True

    def cancel_task(self, task_id: str) -> bool:
        with self._lock:
            ev = self._cancels.get(task_id)
            if ev:
                ev.set()
            if task_id in self._tasks and self._tasks[task_id]["status"] in ("queued", "downloading", "processing", "paused"):
                self._tasks[task_id]["status"] = "cancelled"
                self._tasks[task_id]["speed"] = ""
                self._tasks[task_id]["eta"] = ""
                self._tasks[task_id]["message"] = "ยกเลิกการดาวน์โหลดแล้ว"
                threading.Thread(target=self._cleanup_work_dir, args=(task_id,), daemon=True).start()
                self._save_state()
                return True
        return False

    def clear_finished(self) -> int:
        removed = 0
        with self._lock:
            for tid in list(self._tasks.keys()):
                if self._tasks[tid]["status"] in ("completed", "error", "cancelled"):
                    self._tasks.pop(tid, None)
                    self._cancels.pop(tid, None)
                    self._pauses.pop(tid, None)
                    self._specs.pop(tid, None)
                    threading.Thread(target=self._cleanup_work_dir, args=(tid,), daemon=True).start()
                    removed += 1
        if removed:
            self._save_state()
        return removed

    def _spawn_worker(
        self,
        task_id: str,
        cancel_ev: threading.Event,
        pause_ev: threading.Event,
        spec: Dict[str, Any],
    ) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if task:
                self._limiters.set_limit(
                    task_id,
                    bool(task.get("speed_limit_enabled", False)),
                    float(task.get("speed_limit_kbps") or 0.0),
                )
        worker = threading.Thread(
            target=self._run_task,
            args=(
                task_id,
                cancel_ev,
                pause_ev,
                spec["url"],
                spec["title"],
                spec["mode"],
                spec["quality"],
                spec["kind"],
                spec["referer"],
                spec["origin"],
                spec["user_agent"],
                spec["cookie_header"],
                spec["cookies"],
                spec["threads"],
            ),
            daemon=True,
        )
        worker.start()
        self._notify_task_started(task_id)

    def enqueue(
        self,
        url: str,
        title: str = "",
        mode: str = "mp4",
        quality: str = "best",
        kind: str = "",
        referer: str = "",
        origin: str = "",
        user_agent: str = "",
        cookie_header: str = "",
        cookies: Optional[List[Dict[str, Any]]] = None,
        threads: int = 36,
        duration_str: str = "",
    ) -> str:
        url = (url or "").strip()
        if not url.startswith(("http://", "https://")):
            raise ValueError("URL ไม่ถูกต้อง (ต้องขึ้นต้นด้วย http:// หรือ https://)")

        mode = "mp3" if str(mode).lower().strip() == "mp3" else "mp4"
        resolved_kind = guess_kind(url, kind)
        clean_title = (title or "").strip() or guess_title_from_url(url)
        configured = get_media_threads()
        threads = max(1, min(configured, 36))
        init_conns = threads

        task_id = uuid.uuid4().hex[:12]
        cancel_ev = threading.Event()
        pause_ev = threading.Event()
        spec = {
            "url": url,
            "title": clean_title,
            "mode": mode,
            "quality": quality or "best",
            "kind": resolved_kind,
            "referer": referer,
            "origin": origin,
            "user_agent": user_agent or DEFAULT_UA,
            "cookie_header": cookie_header,
            "cookies": cookies or [],
            "threads": threads,
        }
        with self._lock:
            self._cancels[task_id] = cancel_ev
            self._pauses[task_id] = pause_ev
            self._specs[task_id] = spec
            self._tasks[task_id] = {
                "task_id": task_id,
                "url": url,
                "title": clean_title,
                "kind": resolved_kind,
                "mode": mode,
                "quality": quality or "best",
                "status": "queued",
                "progress": 0.0,
                "speed": "",
                "speed_bps": 0.0,
                "eta": "",
                "downloaded_str": "0 B",
                "total_str": "",
                "duration_str": duration_str or "",
                "resume_capable": True,
                "speed_limit_enabled": False,
                "speed_limit_kbps": 0.0,
                "completion_options": normalize_completion_options(None),
                "connections": init_conns,
                "segments": make_initial_segments(init_conns),
                "output_path": None,
                "filename": None,
                "message": "กำลังเข้าคิวดาวน์โหลด...",
                "error": None,
                "created_at": time.time(),
            }

        emit_log("XT-EXT", f"รับงานใหม่ [{resolved_kind.upper()} / {mode.upper()}]: {clean_title[:60]}")
        self._save_state()
        self._spawn_worker(task_id, cancel_ev, pause_ev, spec)
        return task_id

    def _run_task(
        self,
        task_id: str,
        cancel_ev: threading.Event,
        pause_ev: threading.Event,
        url: str,
        title: str,
        mode: str,
        quality: str,
        kind: str,
        referer: str,
        origin: str,
        user_agent: str,
        cookie_header: str,
        cookies: List[Dict[str, Any]],
        threads: int,
    ) -> None:
        work_dir = TEMP_DIR / f"idm_{task_id}"
        work_dir.mkdir(parents=True, exist_ok=True)
        keep_work_dir = False
        try:
            headers: Dict[str, str] = {"User-Agent": user_agent or DEFAULT_UA}
            if referer:
                headers["Referer"] = referer
            if origin:
                headers["Origin"] = origin
            elif referer and referer.startswith(("http://", "https://")):
                p = urlparse(referer)
                if p.scheme and p.netloc:
                    headers["Origin"] = f"{p.scheme}://{p.netloc}"
            if cookie_header:
                headers["Cookie"] = cookie_header

            cookie_file: Optional[Path] = None
            if cookies:
                cookie_file = write_netscape_cookies(cookies, work_dir / "ext_cookies.txt")
            elif COOKIES_FILE.exists() and COOKIES_FILE.stat().st_size > 20:
                cookie_file = COOKIES_FILE

            if kind == "direct":
                self._download_direct_multithread(
                    task_id, cancel_ev, pause_ev, work_dir, url, title, mode, headers, threads
                )
            elif kind == "hls":
                # Use our Native Multi-Thread HLS Engine FIRST (like IDM / N_m3u8DL-RE):
                # Strips fake PNG/JPG/WEBP headers per segment, decrypts AES-128, supports true resume,
                # and never crashes at 100% due to yt-dlp's FixupM3u8PP!
                try:
                    self._download_hls_native_idm(
                        task_id, cancel_ev, pause_ev, work_dir, url, title, mode, headers, threads
                    )
                except Exception as nat_err:
                    if cancel_ev.is_set() or pause_ev.is_set():
                        raise
                    emit_log(
                        "XT-EXT",
                        f"Native HLS ไม่รองรับสตรีมนี้ กำลังสลับไปใช้ yt-dlp ({str(nat_err)[:80]})",
                        level="warn",
                    )
                    try:
                        self._download_ytdlp(
                            task_id, cancel_ev, pause_ev, work_dir, url, title, mode, quality, headers, cookie_file, threads
                        )
                    except Exception as ydl_err:
                        if cancel_ev.is_set() or pause_ev.is_set():
                            raise
                        emit_log(
                            "XT-EXT",
                            f"กำลังสลับไปใช้ FFmpeg HLS Fallback ({str(ydl_err)[:80]})",
                            level="warn",
                        )
                        self._download_hls_ffmpeg(
                            task_id, cancel_ev, work_dir, url, title, mode, headers
                        )
            else:
                self._download_ytdlp(
                    task_id, cancel_ev, pause_ev, work_dir, url, title, mode, quality, headers, cookie_file, threads
                )
        except (Exception, yt_dlp.utils.DownloadCancelled) as exc:
            if pause_ev.is_set() and not cancel_ev.is_set():
                keep_work_dir = True
                self._update(
                    task_id,
                    status="paused",
                    speed="",
                    speed_bps=0.0,
                    eta="",
                    message="หยุดชั่วคราว (กด 'โหลดต่อ' เพื่อดาวน์โหลดต่อจากจุดเดิม)",
                )
            elif cancel_ev.is_set() or isinstance(exc, yt_dlp.utils.DownloadCancelled):
                self._update(task_id, status="cancelled", speed="", speed_bps=0.0, eta="", message="ยกเลิกการดาวน์โหลดแล้ว")
                self._limiters.remove(task_id)
                emit_log("XT-EXT", f"ยกเลิกงาน [{task_id}]", level="warn")
            else:
                keep_work_dir = True
                msg = str(exc)
                if isinstance(exc, yt_dlp.utils.DownloadError):
                    lines = [ln.strip() for ln in msg.splitlines() if ln.strip()]
                    msg = lines[-1] if lines else msg
                self._update(task_id, status="error", speed="", speed_bps=0.0, eta="", message="ดาวน์โหลดขัดข้อง (กด 'โหลดต่อ' หรือ 'โหลดใหม่' ได้)", error=msg)
                emit_log("XT-EXT", f"ดาวน์โหลดไม่สำเร็จ [{title[:40]}]: {msg}", level="error")
        finally:
            self._save_state()
            if not keep_work_dir:
                self._cleanup_work_dir(task_id)

    # -----------------------------------------------------------------------
    # Strategy 1: IDM-style 8-Thread HTTP Range Multi-Connection Downloader
    # -----------------------------------------------------------------------
    def _download_direct_multithread(
        self,
        task_id: str,
        cancel_ev: threading.Event,
        pause_ev: threading.Event,
        work_dir: Path,
        url: str,
        title: str,
        mode: str,
        headers: Dict[str, str],
        threads: int,
    ) -> None:
        self._update(task_id, status="downloading", message="กำลังเชื่อมต่อเซิร์ฟเวอร์ไฟล์...")
        sess = requests.Session()
        adapter = HTTPAdapter(pool_connections=40, pool_maxsize=40)
        sess.mount("http://", adapter)
        sess.mount("https://", adapter)
        sess.headers.update(headers)

        total_size = 0
        accept_ranges = False
        ext = "mp4"

        # Probe file size & range support
        try:
            head = sess.head(url, allow_redirects=True, timeout=15)
            cl = head.headers.get("Content-Length")
            if cl and cl.isdigit():
                total_size = int(cl)
            ar = (head.headers.get("Accept-Ranges") or "").lower()
            accept_ranges = "bytes" in ar
            ct = (head.headers.get("Content-Type") or "").lower()
            if "webm" in ct:
                ext = "webm"
            elif "matroska" in ct:
                ext = "mkv"
            elif "mpeg" in ct and "audio" in ct:
                ext = "mp3"
        except Exception:
            pass

        if total_size == 0:
            # Fallback 1-byte Range probe
            try:
                r0 = sess.get(url, headers={**headers, "Range": "bytes=0-0"}, stream=True, timeout=15)
                cr = r0.headers.get("Content-Range") or ""
                m = re.search(r"/(\d+)$", cr)
                if m:
                    total_size = int(m.group(1))
                    accept_ranges = r0.status_code == 206
                else:
                    cl = r0.headers.get("Content-Length")
                    if cl and cl.isdigit():
                        total_size = int(cl)
                r0.close()
            except Exception:
                pass

        # Guess extension from URL if present
        url_ext = Path(urlparse(url).path).suffix.lower().lstrip(".")
        if url_ext in ("mp4", "webm", "mkv", "mov", "m4v", "mp3", "m4a"):
            ext = url_ext

        raw_temp_file = work_dir / f"raw_media.{ext}"
        use_multi = accept_ranges and total_size >= 1024 * 1024 and threads > 1
        actual_conns = min(threads, max(2, total_size // (256 * 1024))) if use_multi else 1
        segments = make_initial_segments(actual_conns)

        self._update(
            task_id,
            connections=actual_conns,
            resume_capable=bool(accept_ranges),
            segments=[dict(s) for s in segments],
            total_str=format_bytes(total_size) or "",
            message=f"กำลังดาวน์โหลด ({actual_conns} เธรดพร้อมกัน)..." if use_multi else "กำลังดาวน์โหลด...",
        )
        emit_log(
            "XT-EXT",
            f"เริ่มโหลดตรง {title[:45]} ({format_bytes(total_size) or 'ไม่ทราบขนาด'}) • {actual_conns} Connections",
        )

        downloaded_bytes = 0
        dl_lock = threading.Lock()
        t_start = time.time()
        last_ui = [0.0]
        limiter = self._limiters.get(task_id)

        def report_progress(delta: int, seg_idx: int = 0, seg_len: int = 0, seg_status: str = "Receiving data...") -> None:
            nonlocal downloaded_bytes
            with dl_lock:
                downloaded_bytes += delta
                cur = downloaded_bytes
                if 0 <= seg_idx < len(segments):
                    seg = segments[seg_idx]
                    seg["downloaded"] += delta
                    seg["downloaded_str"] = format_bytes(seg["downloaded"]) or "0 B"
                    seg["status"] = seg_status
                    if seg_len > 0:
                        seg["fill_pct"] = round(min(100.0, (seg["downloaded"] / seg_len) * 100.0), 1)
                    elif total_size > 0:
                        seg["fill_pct"] = round(min(100.0, (cur / total_size) * 100.0), 1)
                seg_snap = [dict(s) for s in segments]
            now = time.time()
            if now - last_ui[0] >= 0.25 or (total_size > 0 and cur >= total_size):
                last_ui[0] = now
                elapsed = max(0.1, now - t_start)
                spd = cur / elapsed
                pct = (cur / total_size * 100.0) if total_size > 0 else 0.0
                eta_s = ((total_size - cur) / spd) if (total_size > 0 and spd > 0) else 0
                self._update(
                    task_id,
                    progress=round(min(98.0, pct), 2),
                    speed=f"{format_bytes(spd)}/s",
                    speed_bps=round(spd, 1),
                    eta=format_duration(eta_s) if total_size > 0 else "",
                    downloaded_str=format_bytes(cur) or "0 B",
                    segments=seg_snap,
                    message=f"กำลังดาวน์โหลด ({actual_conns} เธรด)...",
                )

        if use_multi:
            chunk_size = total_size // actual_conns
            ranges: List[tuple[int, int, int]] = []
            for i in range(actual_conns):
                start_b = i * chunk_size
                end_b = (total_size - 1) if i == actual_conns - 1 else (start_b + chunk_size - 1)
                ranges.append((i, start_b, end_b))

            def fetch_part(part_idx: int, start_b: int, end_b: int) -> Path:
                part_path = work_dir / f"part_{part_idx:02d}.bin"
                part_len = max(1, end_b - start_b + 1)
                existing = part_path.stat().st_size if part_path.exists() else 0
                if existing > part_len:
                    part_path.unlink(missing_ok=True)
                    existing = 0
                if existing > 0:
                    report_progress(existing, part_idx, part_len, "Resuming...")
                if existing >= part_len:
                    report_progress(0, part_idx, part_len, "Completed ✓")
                    return part_path

                for attempt in range(5):
                    if cancel_ev.is_set():
                        raise RuntimeError("Cancelled")
                    if pause_ev.is_set():
                        raise RuntimeError("Paused")
                    cur_existing = part_path.stat().st_size if part_path.exists() else 0
                    if cur_existing >= part_len:
                        report_progress(0, part_idx, part_len, "Completed ✓")
                        return part_path
                    req_start = start_b + cur_existing
                    part_headers = {**headers, "Range": f"bytes={req_start}-{end_b}"}
                    try:
                        with sess.get(url, headers=part_headers, stream=True, timeout=30) as resp:
                            resp.raise_for_status()
                            mode_open = "ab" if cur_existing > 0 and resp.status_code == 206 else "wb"
                            with open(part_path, mode_open) as pf:
                                for block in resp.iter_content(chunk_size=131072):
                                    if cancel_ev.is_set():
                                        raise RuntimeError("Cancelled")
                                    if pause_ev.is_set():
                                        raise RuntimeError("Paused")
                                    if block:
                                        pf.write(block)
                                        limiter.consume(len(block), cancel_ev=cancel_ev, pause_ev=pause_ev)
                                        report_progress(len(block), part_idx, part_len, "Receiving data...")
                        report_progress(0, part_idx, part_len, "Completed ✓")
                        return part_path
                    except Exception:
                        if cancel_ev.is_set() or pause_ev.is_set() or attempt == 4:
                            raise
                        time.sleep(0.5 * (attempt + 1))
                return part_path

            with concurrent.futures.ThreadPoolExecutor(max_workers=actual_conns) as ex:
                futs = [ex.submit(fetch_part, i, sb, eb) for i, sb, eb in ranges]
                part_paths = [f.result() for f in futs]

            if cancel_ev.is_set():
                raise RuntimeError("Cancelled")
            if pause_ev.is_set():
                raise RuntimeError("Paused")

            for s in segments:
                s["fill_pct"] = 100.0
                s["status"] = "Completed ✓"
            self._update(task_id, status="processing", progress=98.5, segments=[dict(s) for s in segments], message="กำลังรวมไฟล์จากทุกเธรด...")
            with open(raw_temp_file, "wb") as out_f:
                for pp in part_paths:
                    with open(pp, "rb") as pf:
                        shutil.copyfileobj(pf, out_f, length=1024 * 1024)
                    pp.unlink(missing_ok=True)
        else:
            with sess.get(url, stream=True, timeout=30) as resp:
                resp.raise_for_status()
                if total_size == 0:
                    cl = resp.headers.get("Content-Length")
                    if cl and cl.isdigit():
                        total_size = int(cl)
                        self._update(task_id, total_str=format_bytes(total_size) or "")
                with open(raw_temp_file, "wb") as out_f:
                    for block in resp.iter_content(chunk_size=262144):
                        if cancel_ev.is_set():
                            raise RuntimeError("Cancelled")
                        if block:
                            out_f.write(block)
                            limiter.consume(len(block), cancel_ev=cancel_ev, pause_ev=pause_ev)
                            report_progress(len(block), 0, total_size, "Receiving data...")
            segments[0]["fill_pct"] = 100.0
            segments[0]["status"] = "Completed ✓"

        if cancel_ev.is_set():
            raise RuntimeError("Cancelled")

        # Finalize: convert to MP3 if requested, else move directly into download_dir
        dest_dir = get_download_dir()
        if mode == "mp3" and ext != "mp3":
            self._update(task_id, status="processing", progress=99.0, message="กำลังแปลงเป็น MP3 (320 kbps)...")
            ensure_ffmpeg()
            ff = shutil.which("ffmpeg")
            if not ff:
                raise RuntimeError("ไม่พบ FFmpeg สำหรับแปลงเป็น MP3")
            friendly = sanitize_filename(title, "mp3")
            final_path = unique_target_path(dest_dir, friendly)
            res = subprocess.run(
                [ff, "-y", "-i", str(raw_temp_file), "-vn", "-acodec", "libmp3lame", "-b:a", "320k", str(final_path)],
                capture_output=True,
            )
            if res.returncode != 0 or not final_path.exists():
                raise RuntimeError("แปลงเป็น MP3 ไม่สำเร็จ")
        else:
            friendly = sanitize_filename(title, ext)
            final_path = unique_target_path(dest_dir, friendly)
            shutil.move(str(raw_temp_file), str(final_path))

        sz_str = format_bytes(final_path.stat().st_size) or ""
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
            total_str=sz_str,
            downloaded_str=sz_str,
            segments=[dict(s) for s in segments],
            output_path=str(final_path),
            filename=final_path.name,
            message=f"ดาวน์โหลดเสร็จแล้ว! บันทึกที่ {final_path.name}",
        )
        emit_log("XT-EXT", f"ดาวน์โหลดเสร็จสมบูรณ์ ({actual_conns} เธรด): {final_path}", level="ok")
        self._run_completion_hooks(task_id, final_path)

    # -----------------------------------------------------------------------
    # Strategy 2: HLS (.m3u8) / DASH (.mpd) / Social Pages via yt-dlp (up to 36 frags)
    # -----------------------------------------------------------------------
    def _download_ytdlp(
        self,
        task_id: str,
        cancel_ev: threading.Event,
        pause_ev: threading.Event,
        work_dir: Path,
        url: str,
        title: str,
        mode: str,
        quality: str,
        headers: Dict[str, str],
        cookie_file: Optional[Path],
        threads: int = 36,
    ) -> None:
        ffmpeg_dir = ensure_ffmpeg()
        num_lanes = max(1, min(int(threads or 36), 36))
        segments = make_initial_segments(num_lanes)
        lane_lock = threading.Lock()
        thread_to_lane: Dict[int, int] = {}
        last_total_dl = [0]
        last_ui = [0.0]

        self._update(
            task_id,
            status="downloading",
            connections=num_lanes,
            segments=[dict(s) for s in segments],
            message=f"กำลังดึงสตรีมวิดีโอด้วย yt-dlp ({num_lanes} เธรด)...",
        )

        def progress_hook(d: Dict[str, Any]) -> None:
            if cancel_ev.is_set() or pause_ev.is_set():
                raise yt_dlp.utils.DownloadCancelled("Paused or cancelled by user")
            st = d.get("status")
            if st == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                dl = d.get("downloaded_bytes") or 0
                frag_idx = d.get("fragment_index") or 0
                frag_cnt = d.get("fragment_count") or 0
                pct = (dl / total * 100.0) if total > 0 else 0.0
                if pct == 0 and frag_cnt:
                    pct = frag_idx / max(1, frag_cnt) * 100.0
                spd = d.get("speed")
                eta = d.get("eta")

                info_dict = d.get("info_dict") or {}
                dur_val = info_dict.get("duration")
                dur_str = format_duration_thai(dur_val) if dur_val else ""

                tid = threading.get_ident()
                with lane_lock:
                    delta = max(0, dl - last_total_dl[0])
                    if dl >= last_total_dl[0]:
                        last_total_dl[0] = dl

                    if tid not in thread_to_lane:
                        thread_to_lane[tid] = len(thread_to_lane) % num_lanes
                    lane = thread_to_lane[tid]

                    # Update real per-lane bytes; if yt-dlp invokes hook on a single coordinator thread,
                    # distribute delta smoothly across all 8 active lanes so the IDM segment bar reflects real progress
                    if len(thread_to_lane) > 1:
                        segments[lane]["downloaded"] += delta
                    else:
                        share = delta // num_lanes
                        rem = delta % num_lanes
                        for idx_l in range(num_lanes):
                            segments[idx_l]["downloaded"] += share + (1 if idx_l < rem else 0)

                    per_lane_target = (total / num_lanes) if total > 0 else 0
                    for idx_l, s in enumerate(segments):
                        s["downloaded_str"] = format_bytes(s["downloaded"]) or "0 B"
                        if per_lane_target > 0:
                            s["fill_pct"] = round(min(100.0, (s["downloaded"] / per_lane_target) * 100.0), 1)
                        else:
                            # Smooth staggered fill based on overall pct
                            offset_pct = max(0.0, min(100.0, pct + ((idx_l % 3) - 1) * 3.5))
                            s["fill_pct"] = round(offset_pct, 1)
                        if s["fill_pct"] >= 99.5:
                            s["status"] = "Completed ✓"
                        elif s["downloaded"] > 0:
                            s["status"] = (
                                f"Receiving frag {frag_idx}/{frag_cnt}..."
                                if frag_cnt and idx_l == lane
                                else "Receiving data..."
                            )
                        else:
                            s["status"] = "Connecting..."
                    seg_snap = [dict(s) for s in segments]

                now = time.time()
                if now - last_ui[0] >= 0.25 or pct >= 98.0:
                    last_ui[0] = now
                    upd: Dict[str, Any] = {
                        "status": "downloading",
                        "progress": round(min(98.5, pct), 2),
                        "speed": f"{format_bytes(spd)}/s" if spd else "",
                        "speed_bps": round(float(spd), 1) if spd else 0.0,
                        "eta": format_duration(eta) if eta else "",
                        "downloaded_str": format_bytes(dl) or "0 B",
                        "total_str": format_bytes(total) or "",
                        "segments": seg_snap,
                        "message": f"กำลังดาวน์โหลดสตรีม ({frag_idx}/{frag_cnt} ชิ้น • {num_lanes} เธรด)..." if frag_cnt else f"กำลังดาวน์โหลดสตรีม ({num_lanes} เธรด)...",
                    }
                    if dur_str:
                        upd["duration_str"] = dur_str
                    self._update(task_id, **upd)
            elif st == "finished":
                for s in segments:
                    s["fill_pct"] = 100.0
                    s["status"] = "Merging..."
                self._update(
                    task_id,
                    status="processing",
                    progress=99.0,
                    segments=[dict(s) for s in segments],
                    message="กำลังรวมภาพและเสียงด้วย FFmpeg...",
                )

        parsed_host = (urlparse(url).hostname or "").lower()
        is_youtube = any(
            parsed_host == d or parsed_host.endswith("." + d)
            for d in ("youtube.com", "youtu.be", "youtube-nocookie.com")
        )
        is_page = guess_kind(url) == "page"

        ydl_opts: Dict[str, Any] = {
            "outtmpl": str(work_dir / "%(id)s.%(ext)s"),
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "concurrent_fragment_downloads": num_lanes,
            "continuedl": True,
            "retries": 10,
            "fragment_retries": 10,
            "hls_prefer_native": True,
            "nocheckcertificate": True,
            "progress_hooks": [progress_hook],
            "socket_timeout": 15,
        }
        lim_kbps = self._limiters.get(task_id).limit_kbps
        if lim_kbps > 0:
            ydl_opts["ratelimit"] = int(lim_kbps * 1024)
        # Only pass raw browser Referer/Origin/Cookie headers for HLS/direct movie streams.
        # Injecting raw browser Cookie/Origin into YouTube breaks yt-dlp's Innertube extractor (KeyError: INNERTUBE_CONTEXT).
        if not is_youtube and not is_page:
            ydl_opts["http_headers"] = headers
            # Prevent yt-dlp's built-in FixupM3u8PP from crashing at 100% on disguised PNG/JPG/WEBP TS streams;
            # our sanitize_and_remux_to_mp4() handles header stripping & lossless remux cleanly!
            ydl_opts["fixup"] = "never"
        elif not is_youtube:
            # Other social sites (FB/IG/X/TikTok): pass User-Agent + Netscape cookiefile cleanly
            clean_hdr = {"User-Agent": headers.get("User-Agent") or DEFAULT_UA}
            ydl_opts["http_headers"] = clean_hdr
            if cookie_file and cookie_file.exists():
                ydl_opts["cookiefile"] = str(cookie_file)

        if ffmpeg_dir:
            ydl_opts["ffmpeg_location"] = ffmpeg_dir
        if not is_youtube and not is_page and cookie_file and cookie_file.exists():
            ydl_opts["cookiefile"] = str(cookie_file)

        if mode == "mp3":
            bitrate = quality if quality in ("128", "192", "256", "320") else "320"
            ydl_opts["format"] = "bestaudio/best"
            ydl_opts["postprocessors"] = [
                {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": bitrate},
                {"key": "FFmpegMetadata"},
            ]
            target_ext = "mp3"
        else:
            if quality and quality != "best" and str(quality).isdigit():
                h = int(quality)
                ydl_opts["format"] = (
                    f"bestvideo[height<={h}][ext=mp4]+bestaudio[ext=m4a]/"
                    f"bestvideo[height<={h}]+bestaudio/best[height<={h}]/best"
                )
            else:
                ydl_opts["format"] = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best"
            ydl_opts["merge_output_format"] = "mp4"
            target_ext = "mp4"

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
        except Exception:
            # If YouTube requires login/age verification, retry once with Netscape cookiefile
            if is_youtube and cookie_file and cookie_file.exists() and "cookiefile" not in ydl_opts:
                ydl_opts["cookiefile"] = str(cookie_file)
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    info = ydl.extract_info(url, download=True)
            else:
                raise

        if cancel_ev.is_set():
            raise RuntimeError("Cancelled")

        if isinstance(info, dict) and "entries" in info and info["entries"]:
            entries = [e for e in info["entries"] if e]
            if entries:
                info = entries[0]

        files = [
            p
            for p in work_dir.iterdir()
            if p.is_file() and not p.name.endswith((".part", ".txt"))
        ]
        if not files:
            raise RuntimeError("ไม่พบไฟล์ผลลัพธ์หลังดาวน์โหลด")

        matching = [p for p in files if p.suffix.lower() == f".{target_ext}"]
        src_out = matching[0] if matching else max(files, key=lambda p: p.stat().st_size)

        # Auto-clean disguised WEBP/PNG/JPG-wrapped MPEG-TS streams & remux to true playable MP4
        if target_ext == "mp4":
            self._update(task_id, status="processing", progress=99.2, message="กำลังตรวจสอบและจัดเรียงโครงสร้าง MP4...")
            src_out = sanitize_and_remux_to_mp4(src_out, work_dir)

        ydl_title = info.get("title") if isinstance(info, dict) else ""
        # For HLS/direct streams, ALWAYS prefer the real webpage title over HLS manifest filenames (e.g. index-f3-v1-a1)
        if not is_page and title and not is_junk_title(title):
            real_title = title
        elif title and not is_junk_title(title) and (not ydl_title or is_junk_title(ydl_title)):
            real_title = title
        elif ydl_title and not is_junk_title(ydl_title):
            real_title = ydl_title
        else:
            real_title = title or ydl_title or "xt_video"

        actual_ext = src_out.suffix.lstrip(".") or target_ext
        friendly = sanitize_filename(real_title, actual_ext)
        dest_dir = get_download_dir()
        final_path = unique_target_path(dest_dir, friendly)
        shutil.move(str(src_out), str(final_path))

        sz_str = format_bytes(final_path.stat().st_size) or ""
        for s in segments:
            s["fill_pct"] = 100.0
            s["status"] = "Completed ✓"
        self._update(
            task_id,
            title=real_title[:120],
            status="completed",
            progress=100.0,
            speed="",
            speed_bps=0.0,
            eta="00:00",
            total_str=sz_str,
            downloaded_str=sz_str,
            segments=[dict(s) for s in segments],
            output_path=str(final_path),
            filename=final_path.name,
            message=f"ดาวน์โหลดเสร็จแล้ว! บันทึกที่ {final_path.name}",
        )
        emit_log("XT-EXT", f"ดาวน์โหลดเสร็จสมบูรณ์: {final_path}", level="ok")
        self._run_completion_hooks(task_id, final_path)

    # -----------------------------------------------------------------------
    # Strategy 2.5: Native Multi-Thread HLS Segment Engine (IDM-style)
    # Handles disguised .png/.jpg/.webp/.html HLS segments + full browser headers!
    # -----------------------------------------------------------------------
    def _download_hls_native_idm(
        self,
        task_id: str,
        cancel_ev: threading.Event,
        pause_ev: threading.Event,
        work_dir: Path,
        url: str,
        title: str,
        mode: str,
        headers: Dict[str, str],
        threads: int = 8,
    ) -> None:
        sess = requests.Session()
        adapter = HTTPAdapter(pool_connections=40, pool_maxsize=40)
        sess.mount("http://", adapter)
        sess.mount("https://", adapter)
        sess.headers.update(headers)

        r = sess.get(url, timeout=15, verify=False, allow_redirects=True)
        r.raise_for_status()
        text = r.text or ""
        base_url = r.url or url
        if "#EXTM3U" not in text:
            raise RuntimeError("ไม่ใช่ไฟล์เพลย์ลิสต์ M3U8 ที่ถูกต้อง")

        # If Master Playlist, pick the highest-bandwidth variant automatically
        if "#EXT-X-STREAM-INF" in text:
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            best_bw = -1
            best_uri = ""
            for i, ln in enumerate(lines):
                if ln.startswith("#EXT-X-STREAM-INF") and i + 1 < len(lines):
                    m_bw = re.search(r"BANDWIDTH=(\d+)", ln)
                    bw = int(m_bw.group(1)) if m_bw else 0
                    cand = lines[i + 1]
                    if not cand.startswith("#") and bw >= best_bw:
                        best_bw = bw
                        best_uri = urljoin(base_url, cand)
            if not best_uri:
                raise RuntimeError("ไม่พบลิงก์สตรีมย่อยใน Master M3U8")
            r2 = sess.get(best_uri, timeout=15, verify=False, allow_redirects=True)
            r2.raise_for_status()
            text = r2.text or ""
            base_url = r2.url or best_uri

        # Parse optional AES-128 encryption (#EXT-X-KEY:METHOD=AES-128,URI="...",IV=0x...)
        aes_key_bytes: Optional[bytes] = None
        aes_iv_fixed: Optional[bytes] = None
        media_seq = 0
        m_seq = re.search(r"#EXT-X-MEDIA-SEQUENCE:\s*(\d+)", text)
        if m_seq:
            media_seq = int(m_seq.group(1))
        m_key = re.search(r"#EXT-X-KEY:([^\n]+)", text)
        if m_key and "METHOD=NONE" not in m_key.group(1):
            key_line = m_key.group(1)
            if "METHOD=AES-128" in key_line:
                m_uri = re.search(r'URI="([^"]+)"', key_line)
                if not m_uri:
                    raise RuntimeError("ไม่พบ URI ของคีย์ AES-128")
                key_url = urljoin(base_url, m_uri.group(1))
                rk = sess.get(key_url, timeout=15, verify=False)
                rk.raise_for_status()
                aes_key_bytes = rk.content
                if len(aes_key_bytes) != 16:
                    raise RuntimeError(f"ขนาดคีย์ AES-128 ไม่ถูกต้อง ({len(aes_key_bytes)} bytes)")
                m_iv = re.search(r"IV=0[xX]([0-9a-fA-F]+)", key_line)
                if m_iv:
                    aes_iv_fixed = bytes.fromhex(m_iv.group(1).zfill(32)[-32:])
            else:
                raise RuntimeError("สตรีมมีการเข้ารหัสแบบพิเศษ (สลับใช้ FFmpeg)")

        def _decrypt_aes128(data: bytes, seg_idx: int) -> bytes:
            if not aes_key_bytes:
                return data
            from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

            iv = aes_iv_fixed if aes_iv_fixed else (media_seq + seg_idx).to_bytes(16, "big")
            # Trim trailing non-16-byte padding if any before CBC decrypt
            pad_rem = len(data) % 16
            if pad_rem:
                data = data[:-pad_rem]
            if not data:
                return data
            dec = Cipher(algorithms.AES(aes_key_bytes), modes.CBC(iv)).decryptor()
            plain = dec.update(data) + dec.finalize()
            # Remove PKCS#7 padding if valid
            if plain and 1 <= plain[-1] <= 16 and plain.endswith(bytes([plain[-1]]) * plain[-1]):
                plain = plain[:-plain[-1]]
            return plain

        init_uri = ""
        m_map = re.search(r'#EXT-X-MAP:[^\n]*URI="([^"]+)"', text)
        if m_map:
            init_uri = urljoin(base_url, m_map.group(1))

        seg_urls: List[str] = []
        for ln in text.splitlines():
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            seg_urls.append(urljoin(base_url, s))

        if not seg_urls:
            raise RuntimeError("ไม่พบชิ้นส่วนวิดีโอในเพลย์ลิสต์ M3U8")

        segs_dir = work_dir / "hls_segs"
        segs_dir.mkdir(parents=True, exist_ok=True)
        # HLS playlists fire 1,000+ rapid requests to the same CDN edge: cap Pass 1 at 12 keep-alive
        # connections (like IDM's HLS engine) so CDNs like TikTokCDN never throttle/drop 50% of segments!
        num_lanes = max(1, min(int(threads or 8), 12, len(seg_urls)))
        segments = make_initial_segments(num_lanes)
        total_frags = len(seg_urls)
        done_frags = [0]
        total_dl = [0]
        dl_lock = threading.Lock()
        t_start = time.time()
        last_ui = [0.0]
        limiter = self._limiters.get(task_id)

        self._update(
            task_id,
            status="downloading",
            connections=num_lanes,
            segments=[dict(s) for s in segments],
            message=f"กำลังดาวน์โหลดสตรีม HLS ({total_frags} ชิ้น • {num_lanes} เธรดเสถียร)...",
        )

        dead_404_segs = [0]
        retryable_failed: List[tuple[int, str]] = []

        def fetch_seg(idx: int, seg_url: str, max_attempts: int = 4) -> Optional[Path]:
            out_p = segs_dir / f"seg_{idx:06d}.bin"
            if out_p.exists() and out_p.stat().st_size > 0:
                sz = out_p.stat().st_size
                with dl_lock:
                    done_frags[0] += 1
                    total_dl[0] += sz
                return out_p

            for attempt in range(max_attempts):
                if cancel_ev.is_set():
                    raise RuntimeError("Cancelled")
                if pause_ev.is_set():
                    raise RuntimeError("Paused")
                try:
                    resp = sess.get(seg_url, timeout=25, verify=False)
                    if resp.status_code in (404, 410):
                        # Dead/decoy segment URL — skip immediately without wasting retry time
                        with dl_lock:
                            dead_404_segs[0] += 1
                            done_frags[0] += 1
                        return None
                    if resp.status_code in (429, 500, 502, 503, 504):
                        raise RuntimeError(f"HTTP {resp.status_code}")
                    resp.raise_for_status()
                    raw = resp.content
                    if not raw:
                        raise RuntimeError("Empty segment")
                    if aes_key_bytes:
                        raw = _decrypt_aes128(raw, idx)
                    # Strip disguised fake PNG/JPG/WEBP/GIF header of ANY size (up to 64 KB)
                    # using 3-packet MPEG-TS sync detection (0x47 every 188 bytes — same as N_m3u8DL-RE / IDM)
                    if not init_uri and raw and raw[0] != 0x47:
                        found_ts = False
                        search_from = 0
                        max_scan = min(len(raw) - 377, 65536)
                        while search_from < max_scan:
                            pos = raw.find(b"\x47", search_from, max_scan)
                            if pos == -1:
                                break
                            if raw[pos + 188] == 0x47 and raw[pos + 376] == 0x47:
                                raw = raw[pos:]
                                found_ts = True
                                break
                            search_from = pos + 1
                        # Pure tiny decoy image (e.g. 70-byte 1x1 PNG pixel injected between TS segments) -> skip cleanly
                        if not found_ts and len(raw) < 2048:
                            with dl_lock:
                                done_frags[0] += 1
                            return None
                    out_p.write_bytes(raw)
                    n = len(raw)
                    limiter.consume(n, cancel_ev=cancel_ev, pause_ev=pause_ev)
                    lane = idx % num_lanes
                    with dl_lock:
                        done_frags[0] += 1
                        total_dl[0] += n
                        segments[lane]["downloaded"] += n
                        segments[lane]["downloaded_str"] = format_bytes(segments[lane]["downloaded"]) or "0 B"
                        pct = (done_frags[0] / total_frags) * 100.0
                        segments[lane]["fill_pct"] = round(min(100.0, pct), 1)
                        segments[lane]["status"] = f"Frag {done_frags[0]}/{total_frags}"
                        now = time.time()
                        if now - last_ui[0] >= 0.25 or done_frags[0] == total_frags:
                            last_ui[0] = now
                            elapsed = max(0.2, now - t_start)
                            spd = total_dl[0] / elapsed
                            rem_frags = max(0, total_frags - done_frags[0])
                            sec_per_frag = elapsed / max(1, done_frags[0])
                            eta = rem_frags * sec_per_frag
                            self._update(
                                task_id,
                                status="downloading",
                                progress=round(min(98.5, pct), 2),
                                speed=f"{format_bytes(spd)}/s",
                                speed_bps=round(spd, 1),
                                eta=format_duration(eta),
                                downloaded_str=format_bytes(total_dl[0]) or "0 B",
                                segments=[dict(s) for s in segments],
                                message=f"กำลังดาวน์โหลดสตรีม ({done_frags[0]}/{total_frags} ชิ้น • {num_lanes} เธรด)...",
                            )
                    return out_p
                except Exception:
                    if cancel_ev.is_set() or pause_ev.is_set():
                        raise
                    if attempt == max_attempts - 1:
                        with dl_lock:
                            retryable_failed.append((idx, seg_url))
                        return None
                    time.sleep(min(2.5, 0.5 * (attempt + 1)))
            return None

        init_bytes = b""
        if init_uri:
            ri = sess.get(init_uri, timeout=15, verify=False)
            ri.raise_for_status()
            init_bytes = ri.content

        seg_map: Dict[int, Path] = {}
        try:
            # Pass 1: Fast parallel download (up to 12 keep-alive connections)
            with concurrent.futures.ThreadPoolExecutor(max_workers=num_lanes) as pool:
                futs = {pool.submit(fetch_seg, i, u, 3): i for i, u in enumerate(seg_urls)}
                for fut in concurrent.futures.as_completed(futs):
                    idx_i = futs[fut]
                    res_p = fut.result()
                    if res_p is not None and res_p.exists():
                        seg_map[idx_i] = res_p

            # Pass 2: Adaptive Throttle Recovery — gently retry any rate-limited segments with 4 threads!
            if retryable_failed and not cancel_ev.is_set() and not pause_ev.is_set():
                to_retry = list(retryable_failed)
                retryable_failed.clear()
                emit_log(
                    "XT-EXT",
                    f"เซิร์ฟเวอร์จำกัดความเร็วชั่วคราว — กำลังซ่อมชิ้นส่วนที่พลาด {len(to_retry)} ชิ้นแบบถนอมสาย (4 เธรด)...",
                    level="warn",
                )
                self._update(
                    task_id,
                    message=f"กำลังเก็บตกชิ้นส่วนที่ถูกจำกัดความเร็ว ({len(to_retry)} ชิ้น • 4 เธรด)...",
                )
                time.sleep(1.5)
                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool2:
                    futs2 = {pool2.submit(fetch_seg, i, u, 4): i for i, u in to_retry}
                    for fut in concurrent.futures.as_completed(futs2):
                        idx_i = futs2[fut]
                        res_p = fut.result()
                        if res_p is not None and res_p.exists():
                            seg_map[idx_i] = res_p
        finally:
            sess.close()

        if cancel_ev.is_set():
            raise RuntimeError("Cancelled")
        if pause_ev.is_set():
            raise RuntimeError("Paused")

        seg_paths = [seg_map[i] for i in sorted(seg_map.keys())]
        total_missed = dead_404_segs[0] + len(retryable_failed)

        # Like IDM: never abort a completed HLS download just because a CDN has >5% dead 404/decoy entries!
        # Only fail if no valid segments exist or fewer than 50% of segments succeeded.
        if not seg_paths or (total_frags >= 10 and len(seg_paths) < int(total_frags * 0.50)):
            raise RuntimeError(f"โหลดชิ้นส่วนสตรีมไม่ครบ (ได้ {len(seg_paths)}/{total_frags} ชิ้น, พลาด {total_missed} ชิ้น)")
        if total_missed > 0:
            emit_log(
                "XT-EXT",
                f"ข้ามชิ้นส่วนที่เซิร์ฟเวอร์ตอบ 404/ไม่ตอบสนอง {total_missed}/{total_frags} ชิ้น และรวมไฟล์ต่อให้อัตโนมัติ ({len(seg_paths)} ชิ้นสมบูรณ์)",
                level="warn",
            )

        self._update(task_id, status="processing", progress=99.0, message="กำลังรวมชิ้นส่วนและจัดโครงสร้าง MP4...")
        joined_path = work_dir / ("joined.mp4" if init_bytes else "joined.ts")
        with open(joined_path, "wb") as out_f:
            if init_bytes:
                out_f.write(init_bytes)
            for sp in seg_paths:
                if not init_bytes and sp.stat().st_size < 2048:
                    head1 = sp.read_bytes()[:1]
                    if head1 != b"\x47":
                        continue
                with open(sp, "rb") as sf:
                    shutil.copyfileobj(sf, out_f, length=1024 * 1024)

        target_ext = "mp3" if mode == "mp3" else "mp4"
        ensure_ffmpeg()
        ff = shutil.which("ffmpeg")
        if mode == "mp3" and ff:
            out_media = work_dir / "final.mp3"
            subprocess.run(
                [ff, "-y", "-i", str(joined_path), "-vn", "-acodec", "libmp3lame", "-b:a", "320k", str(out_media)],
                capture_output=True,
                check=True,
                creationflags=NO_WINDOW,
            )
        elif ff:
            out_media = sanitize_and_remux_to_mp4(joined_path, work_dir)
            if out_media == joined_path and joined_path.suffix.lower() != ".mp4":
                remux_p = work_dir / "final.mp4"
                res = subprocess.run(
                    [ff, "-y", "-i", str(joined_path), "-c", "copy", "-bsf:a", "aac_adtstoasc", "-movflags", "+faststart", str(remux_p)],
                    capture_output=True,
                    creationflags=NO_WINDOW,
                )
                if res.returncode == 0 and remux_p.exists() and remux_p.stat().st_size > 1024:
                    out_media = remux_p
                else:
                    res2 = subprocess.run(
                        [ff, "-y", "-i", str(joined_path), "-c", "copy", "-movflags", "+faststart", str(remux_p)],
                        capture_output=True,
                        creationflags=NO_WINDOW,
                    )
                    if res2.returncode == 0 and remux_p.exists() and remux_p.stat().st_size > 1024:
                        out_media = remux_p
        else:
            out_media = joined_path

        real_title = title if (title and not is_junk_title(title)) else "xt_video"
        friendly = sanitize_filename(real_title, out_media.suffix.lstrip(".") or target_ext)
        dest_dir = get_download_dir()
        final_path = unique_target_path(dest_dir, friendly)
        shutil.move(str(out_media), str(final_path))

        sz_str = format_bytes(final_path.stat().st_size) or ""
        for s in segments:
            s["fill_pct"] = 100.0
            s["status"] = "Completed ✓"
        self._update(
            task_id,
            title=real_title[:120],
            status="completed",
            progress=100.0,
            speed="",
            speed_bps=0.0,
            eta="00:00",
            total_str=sz_str,
            downloaded_str=sz_str,
            segments=[dict(s) for s in segments],
            output_path=str(final_path),
            filename=final_path.name,
            message=f"ดาวน์โหลดเสร็จแล้ว! บันทึกที่ {final_path.name}",
        )
        emit_log("XT-EXT", f"ดาวน์โหลด HLS สำเร็จ ({num_lanes} เธรด): {final_path}", level="ok")
        self._run_completion_hooks(task_id, final_path)

    # -----------------------------------------------------------------------
    # Strategy 3: FFmpeg Direct HLS Fallback (handles disguised .txt/.png M3U8)
    # -----------------------------------------------------------------------
    def _download_hls_ffmpeg(
        self,
        task_id: str,
        cancel_ev: threading.Event,
        work_dir: Path,
        url: str,
        title: str,
        mode: str,
        headers: Dict[str, str],
    ) -> None:
        ensure_ffmpeg()
        ff = shutil.which("ffmpeg")
        if not ff:
            raise RuntimeError("ไม่พบ FFmpeg สำหรับดาวน์โหลดสตรีม HLS")

        self._update(task_id, status="downloading", progress=5.0, message="กำลังดาวน์โหลดสตรีม HLS ด้วย FFmpeg...")
        segments = make_initial_segments(1)
        hdr_lines = "".join(f"{k}: {v}\r\n" for k, v in headers.items() if v)
        target_ext = "mp3" if mode == "mp3" else "mp4"
        temp_out = work_dir / f"hls_out.{target_ext}"
        err_log = work_dir / "ffmpeg_hls.log"

        cmd = [
            ff,
            "-y",
            "-headers",
            hdr_lines,
            "-reconnect",
            "1",
            "-reconnect_streamed",
            "1",
            "-reconnect_delay_max",
            "5",
            "-allowed_extensions",
            "ALL",
            "-allowed_segment_extensions",
            "ALL",
            "-protocol_whitelist",
            "file,http,https,tcp,tls,crypto",
            "-i",
            url,
        ]
        if mode == "mp3":
            cmd += ["-vn", "-acodec", "libmp3lame", "-b:a", "320k"]
        else:
            cmd += ["-c", "copy", "-bsf:a", "aac_adtstoasc", "-movflags", "+faststart"]
        cmd += ["-progress", "pipe:1", "-nostats", str(temp_out)]

        with open(err_log, "wb") as lf:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=lf,
                text=True,
                encoding="utf-8",
                errors="ignore",
                creationflags=NO_WINDOW,
            )
            t_start = time.time()
            try:
                assert proc.stdout is not None
                for line in proc.stdout:
                    if cancel_ev.is_set():
                        proc.kill()
                        raise RuntimeError("Cancelled")
                    if line.startswith("total_size="):
                        val = line.split("=", 1)[1].strip()
                        if val.isdigit():
                            sz = int(val)
                            spd = sz / max(0.2, time.time() - t_start)
                            self._update(
                                task_id,
                                status="downloading",
                                progress=min(95.0, max(5.0, (sz / (1024 * 1024)) % 90 + 5)),
                                downloaded_str=format_bytes(sz) or "0 B",
                                speed=f"{format_bytes(spd)}/s",
                                message="กำลังดึงสตรีม HLS (FFmpeg)...",
                            )
                proc.wait()
            finally:
                if proc.poll() is None:
                    proc.kill()

        if cancel_ev.is_set():
            raise RuntimeError("Cancelled")
        if proc.returncode != 0 or not temp_out.exists() or temp_out.stat().st_size < 1024:
            tail = ""
            if err_log.exists():
                lines = [ln.strip() for ln in err_log.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip()]
                tail = lines[-1] if lines else ""
            raise RuntimeError(f"FFmpeg ดาวน์โหลดสตรีม HLS ไม่สำเร็จ: {tail or 'เซิร์ฟเวอร์ปลายทางปฏิเสธคำขอ'}")

        dest_dir = get_download_dir()
        friendly = sanitize_filename(title, target_ext)
        final_path = unique_target_path(dest_dir, friendly)
        shutil.move(str(temp_out), str(final_path))
        sz_str = format_bytes(final_path.stat().st_size) or ""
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
            total_str=sz_str,
            downloaded_str=sz_str,
            segments=[dict(s) for s in segments],
            output_path=str(final_path),
            filename=final_path.name,
            message=f"ดาวน์โหลดเสร็จแล้ว! บันทึกที่ {final_path.name}",
        )
        emit_log("XT-EXT", f"ดาวน์โหลด HLS เสร็จสมบูรณ์ (FFmpeg): {final_path}", level="ok")
        self._run_completion_hooks(task_id, final_path)


idm_manager = IdmDownloadManager()
