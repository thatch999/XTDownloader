import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import yt_dlp

from backend.paths import DATA_DIR

BASE_DIR = DATA_DIR
TEMP_DIR = BASE_DIR / "temp_downloads"
TEMP_DIR.mkdir(parents=True, exist_ok=True)
COOKIES_FILE = BASE_DIR / "saved_projects" / "cookies.txt"

ALLOWED_DOMAINS = {
    # YouTube
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    # X / Twitter
    "x.com",
    "www.x.com",
    "mobile.x.com",
    "twitter.com",
    "www.twitter.com",
    "mobile.twitter.com",
    # Facebook & Reels
    "facebook.com",
    "www.facebook.com",
    "m.facebook.com",
    "web.facebook.com",
    "fb.watch",
    "www.fb.watch",
    "fb.com",
    "www.fb.com",
    # Instagram & Reels
    "instagram.com",
    "www.instagram.com",
    "m.instagram.com",
    "instagr.am",
    # TikTok
    "tiktok.com",
    "www.tiktok.com",
    "m.tiktok.com",
    "vm.tiktok.com",
    "vt.tiktok.com",
}

PLATFORM_LABELS = {
    "youtube": "YouTube",
    "x": "X / Twitter",
    "facebook": "Facebook",
    "facebook_reel": "Facebook Reel",
    "instagram": "Instagram",
    "instagram_reel": "Instagram Reel",
    "tiktok": "TikTok",
    "web": "Web Video",
}

AUDIO_QUALITIES = [
    {"id": "320", "label": "320 kbps (สูงสุด)"},
    {"id": "256", "label": "256 kbps (สูง)"},
    {"id": "192", "label": "192 kbps (มาตรฐาน)"},
    {"id": "128", "label": "128 kbps (ไฟล์เล็ก)"},
]

_ffmpeg_lock = threading.Lock()
_ffmpeg_ready = False


def ensure_ffmpeg() -> Optional[str]:
    """Ensure ffmpeg is available on PATH (uses static-ffmpeg if not installed globally)."""
    global _ffmpeg_ready
    existing = shutil.which("ffmpeg")
    if existing:
        _ffmpeg_ready = True
        return str(Path(existing).parent)

    with _ffmpeg_lock:
        existing = shutil.which("ffmpeg")
        if existing:
            _ffmpeg_ready = True
            return str(Path(existing).parent)
        try:
            import static_ffmpeg

            static_ffmpeg.add_paths()
            found = shutil.which("ffmpeg")
            if found:
                _ffmpeg_ready = True
                return str(Path(found).parent)
        except Exception:
            pass
    return None


def detect_platform(url: str, allow_generic: bool = False) -> str:
    """Validate URL and return platform key. Raises ValueError if unsupported (unless allow_generic=True)."""
    url = url.strip()
    if not url:
        raise ValueError("กรุณาวางลิงก์ YouTube, X, Facebook, Instagram หรือ TikTok")
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    path = (parsed.path or "").lower()

    if host not in ALLOWED_DOMAINS:
        # Also allow subdomains of supported social sites (e.g. l.facebook.com, business.facebook.com)
        if any(host.endswith(suf) for suf in (".youtube.com", ".facebook.com", ".instagram.com", ".tiktok.com", ".x.com", ".twitter.com")):
            pass
        elif allow_generic and host:
            return "web"
        else:
            raise ValueError("รองรับลิงก์จาก YouTube, X, Facebook (Reels), Instagram และ TikTok")

    if "youtu" in host:
        return "youtube"
    if "x.com" in host or "twitter.com" in host:
        return "x"
    if "facebook.com" in host or host in ("fb.watch", "www.fb.watch", "fb.com", "www.fb.com"):
        if "/reel" in path or "/share/r/" in path:
            return "facebook_reel"
        return "facebook"
    if "instagram.com" in host or host == "instagr.am":
        if "/reel" in path:
            return "instagram_reel"
        return "instagram"
    if "tiktok.com" in host:
        return "tiktok"
    return "web"


def _apply_common_ydl_opts(ydl_opts: Dict[str, Any], headers: Optional[Dict[str, str]] = None) -> None:
    """Apply saved cookies.txt (if exists) and optional HTTP headers to yt-dlp options."""
    if COOKIES_FILE.exists() and COOKIES_FILE.stat().st_size > 20:
        ydl_opts["cookiefile"] = str(COOKIES_FILE)
    if headers:
        ydl_opts["http_headers"] = dict(headers)


def format_duration(seconds: Optional[float]) -> str:
    if not seconds or seconds <= 0:
        return "--:--"
    total = int(seconds)
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_bytes(size: Optional[float]) -> Optional[str]:
    if not size or size <= 0:
        return None
    units = ["B", "KB", "MB", "GB"]
    val = float(size)
    idx = 0
    while val >= 1024 and idx < len(units) - 1:
        val /= 1024
        idx += 1
    return f"{val:.1f} {units[idx]}"


def quality_label(height: int) -> str:
    if height >= 2160:
        return f"{height}p (4K)"
    if height >= 1440:
        return f"{height}p (2K)"
    if height >= 1080:
        return f"{height}p (Full HD)"
    if height >= 720:
        return f"{height}p (HD)"
    return f"{height}p"


def sanitize_filename(name: str, ext: str) -> str:
    # Remove invalid Windows filename characters
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    if not cleaned:
        cleaned = "xt_download"
    if len(cleaned) > 120:
        cleaned = cleaned[:120].rstrip(" .")
    return f"{cleaned}.{ext.lstrip('.')}"


def extract_media_info(url: str, allow_generic: bool = False, headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    platform = detect_platform(url, allow_generic=allow_generic)
    if not url.startswith(("http://", "https://")):
        url = "https://" + url.strip()

    ydl_opts: Dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": True,
        "socket_timeout": 25,
    }
    _apply_common_ydl_opts(ydl_opts, headers=headers)

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as exc:
        msg = str(exc)
        low = msg.lower()
        if any(k in low for k in ("private", "sign in", "login", "logged-in", "cookies", "rate-limit")):
            raise ValueError(
                "คลิปนี้ต้องใช้สิทธิ์ล็อกอิน (เช่น IG / Facebook กลุ่มปิด) กรุณาอัปโหลดไฟล์ cookies.txt หรือกดโหลดผ่านส่วนขยายเบราว์เซอร์"
            )
        raise ValueError(f"ไม่สามารถดึงข้อมูลจากลิงก์นี้ได้: {msg.splitlines()[-1]}")
    except Exception as exc:
        raise ValueError(f"เกิดข้อผิดพลาดในการตรวจสอบลิงก์: {exc}")

    if not info:
        raise ValueError("ไม่พบข้อมูลสื่อจากลิงก์นี้")

    # Handle entries if yt-dlp returns a playlist-like wrapper (e.g., X post with multiple videos)
    if "entries" in info and info["entries"]:
        entries = [e for e in info["entries"] if e]
        if entries:
            info = entries[0]

    formats = info.get("formats") or []
    best_audio_size = 0
    for f in formats:
        if f.get("vcodec") == "none" and f.get("acodec") != "none":
            sz = f.get("filesize") or f.get("filesize_approx") or 0
            if sz > best_audio_size:
                best_audio_size = sz

    height_map: Dict[int, Dict[str, Any]] = {}
    for f in formats:
        vcodec = f.get("vcodec")
        height = f.get("height")
        if vcodec and vcodec != "none" and isinstance(height, int) and height >= 144:
            sz = f.get("filesize") or f.get("filesize_approx") or 0
            has_audio = f.get("acodec") not in (None, "none")
            est_size = sz if (has_audio or sz == 0) else (sz + best_audio_size)
            prev = height_map.get(height)
            if prev is None or est_size > (prev.get("raw_size") or 0):
                height_map[height] = {
                    "id": str(height),
                    "height": height,
                    "label": quality_label(height),
                    "filesize": format_bytes(est_size) if est_size > 0 else None,
                    "raw_size": est_size,
                }

    sorted_heights = sorted(height_map.values(), key=lambda x: x["height"], reverse=True)
    video_qualities: List[Dict[str, Any]] = [
        {"id": "best", "label": "ดีที่สุดอัตโนมัติ (Best)", "filesize": None}
    ]
    for item in sorted_heights:
        video_qualities.append(
            {
                "id": item["id"],
                "label": item["label"],
                "filesize": item["filesize"],
            }
        )

    title = info.get("title") or info.get("description") or "Untitled Media"
    if len(title) > 200:
        title = title[:197] + "..."

    return {
        "platform": platform,
        "platform_label": PLATFORM_LABELS.get(platform, "Web Video"),
        "title": title,
        "uploader": info.get("uploader") or info.get("channel") or info.get("uploader_id") or "Unknown",
        "duration": info.get("duration"),
        "duration_str": format_duration(info.get("duration")),
        "thumbnail": info.get("thumbnail"),
        "webpage_url": info.get("webpage_url") or url,
        "video_qualities": video_qualities,
        "audio_qualities": AUDIO_QUALITIES,
    }


class DownloadManager:
    def __init__(self) -> None:
        self._tasks: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()

    def _update_task(self, task_id: str, **kwargs: Any) -> None:
        with self._lock:
            if task_id in self._tasks:
                self._tasks[task_id].update(kwargs)

    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            task = self._tasks.get(task_id)
            return dict(task) if task else None

    def cleanup_stale(self, max_age_seconds: int = 1800) -> None:
        now = time.time()
        to_remove: List[str] = []
        with self._lock:
            for tid, task in self._tasks.items():
                if now - task.get("created_at", now) > max_age_seconds:
                    to_remove.append(tid)
        for tid in to_remove:
            self.cleanup_task(tid)

    def cleanup_task(self, task_id: str) -> None:
        task_dir = TEMP_DIR / task_id
        if task_dir.exists():
            shutil.rmtree(task_dir, ignore_errors=True)
        with self._lock:
            self._tasks.pop(task_id, None)

    def start_download(
        self, url: str, mode: str, quality: str, allow_generic: bool = False
    ) -> str:
        detect_platform(url, allow_generic=allow_generic)
        if not url.startswith(("http://", "https://")):
            url = "https://" + url.strip()

        mode = mode.lower().strip()
        if mode not in ("mp4", "mp3"):
            raise ValueError("รูปแบบไฟล์ไม่ถูกต้อง (รองรับเฉพาะ mp4 และ mp3)")

        self.cleanup_stale()

        task_id = uuid.uuid4().hex[:12]
        task_dir = TEMP_DIR / task_id
        task_dir.mkdir(parents=True, exist_ok=True)

        with self._lock:
            self._tasks[task_id] = {
                "task_id": task_id,
                "status": "queued",
                "progress": 0.0,
                "speed": "",
                "eta": "",
                "message": "กำลังเตรียมการดาวน์โหลด...",
                "filepath": None,
                "filename": None,
                "error": None,
                "mode": mode,
                "quality": quality,
                "created_at": time.time(),
            }

        thread = threading.Thread(
            target=self._run_download,
            args=(task_id, url, mode, quality, task_dir),
            daemon=True,
        )
        thread.start()
        return task_id

    def _run_download(
        self, task_id: str, url: str, mode: str, quality: str, task_dir: Path
    ) -> None:
        try:
            self._update_task(
                task_id,
                status="downloading",
                message="กำลังเตรียมเครื่องมือ FFmpeg และเริ่มดาวน์โหลด...",
            )
            ffmpeg_dir = ensure_ffmpeg()

            def progress_hook(d: Dict[str, Any]) -> None:
                st = d.get("status")
                if st == "downloading":
                    total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                    downloaded = d.get("downloaded_bytes") or 0
                    pct = (downloaded / total * 100.0) if total > 0 else 0.0
                    speed_val = d.get("speed")
                    speed_str = f"{format_bytes(speed_val)}/s" if speed_val else ""
                    eta_val = d.get("eta")
                    eta_str = format_duration(eta_val) if eta_val else ""
                    self._update_task(
                        task_id,
                        status="downloading",
                        progress=round(min(pct, 99.0), 1),
                        speed=speed_str,
                        eta=eta_str,
                        message="กำลังดาวน์โหลดไฟล์...",
                    )
                elif st == "finished":
                    self._update_task(
                        task_id,
                        status="processing",
                        progress=99.0,
                        speed="",
                        eta="",
                        message="กำลังประมวลผลและรวมไฟล์...",
                    )

            def postprocessor_hook(d: Dict[str, Any]) -> None:
                if d.get("status") == "started":
                    self._update_task(
                        task_id,
                        status="processing",
                        progress=99.0,
                        message="กำลังแปลง/รวมไฟล์ด้วย FFmpeg...",
                    )

            from backend.idm_downloader import get_media_threads

            outtmpl = str(task_dir / "%(id)s.%(ext)s")
            ydl_opts: Dict[str, Any] = {
                "outtmpl": outtmpl,
                "noplaylist": True,
                "quiet": True,
                "no_warnings": True,
                "concurrent_fragment_downloads": get_media_threads(),
                "progress_hooks": [progress_hook],
                "postprocessor_hooks": [postprocessor_hook],
                "socket_timeout": 30,
            }
            _apply_common_ydl_opts(ydl_opts)
            if ffmpeg_dir:
                ydl_opts["ffmpeg_location"] = ffmpeg_dir

            if mode == "mp4":
                if quality and quality != "best" and quality.isdigit():
                    h = int(quality)
                    ydl_opts["format"] = (
                        f"bestvideo[height<={h}][ext=mp4]+bestaudio[ext=m4a]/"
                        f"bestvideo[height<={h}]+bestaudio/"
                        f"best[height<={h}][ext=mp4]/"
                        f"best[height<={h}]/best"
                    )
                else:
                    ydl_opts["format"] = (
                        "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
                        "bestvideo+bestaudio/best[ext=mp4]/best"
                    )
                ydl_opts["merge_output_format"] = "mp4"
                target_ext = "mp4"
            else:
                bitrate = quality if quality in ("128", "192", "256", "320") else "192"
                ydl_opts["format"] = "bestaudio/best"
                ydl_opts["postprocessors"] = [
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                        "preferredquality": bitrate,
                    },
                    {"key": "FFmpegMetadata"},
                ]
                target_ext = "mp3"

            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)

            if "entries" in info and info["entries"]:
                entries = [e for e in info["entries"] if e]
                if entries:
                    info = entries[0]

            # Find the produced output file in task_dir
            files = [p for p in task_dir.iterdir() if p.is_file() and not p.name.endswith(".part")]
            if not files:
                raise RuntimeError("ไม่พบไฟล์ที่ดาวน์โหลดเสร็จสมบูรณ์")

            # Prefer file matching target_ext
            matching = [p for p in files if p.suffix.lower() == f".{target_ext}"]
            output_file = matching[0] if matching else max(files, key=lambda p: p.stat().st_size)

            title = info.get("title") or "xt_download"
            actual_ext = output_file.suffix.lstrip(".") or target_ext
            friendly_name = sanitize_filename(title, actual_ext)

            self._update_task(
                task_id,
                status="completed",
                progress=100.0,
                speed="",
                eta="",
                message="พร้อมบันทึกลงเครื่องแล้ว!",
                filepath=str(output_file),
                filename=friendly_name,
            )
        except Exception as exc:
            msg = str(exc)
            if isinstance(exc, yt_dlp.utils.DownloadError):
                lines = [ln.strip() for ln in msg.splitlines() if ln.strip()]
                msg = lines[-1] if lines else msg
            self._update_task(
                task_id,
                status="error",
                message="ดาวน์โหลดไม่สำเร็จ",
                error=msg,
            )
            shutil.rmtree(task_dir, ignore_errors=True)


download_manager = DownloadManager()
