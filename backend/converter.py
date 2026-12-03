import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.downloader import TEMP_DIR, ensure_ffmpeg, sanitize_filename
from backend.live_log import emit_log

ALLOWED_VIDEO_EXTS = {
    ".mp4",
    ".mkv",
    ".mov",
    ".avi",
    ".webm",
    ".flv",
    ".wmv",
    ".m4v",
    ".ts",
    ".3gp",
}


def get_media_duration(filepath: Path) -> float:
    """Return media duration in seconds using ffprobe, or 0.0 if unknown."""
    ensure_ffmpeg()
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return 0.0
    try:
        res = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(filepath),
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        val = res.stdout.strip()
        return float(val) if val else 0.0
    except Exception:
        return 0.0


class VideoConverterManager:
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
        task_dir = TEMP_DIR / f"conv_{task_id}"
        if task_dir.exists():
            shutil.rmtree(task_dir, ignore_errors=True)
        with self._lock:
            self._tasks.pop(task_id, None)

    def create_task_dir(self) -> tuple[str, Path]:
        self.cleanup_stale()
        task_id = uuid.uuid4().hex[:12]
        task_dir = TEMP_DIR / f"conv_{task_id}"
        task_dir.mkdir(parents=True, exist_ok=True)
        return task_id, task_dir

    def start_convert(
        self, task_id: str, task_dir: Path, input_path: Path, original_name: str, bitrate: str
    ) -> str:
        bitrate = bitrate if bitrate in ("128", "192", "256", "320") else "192"
        stem = Path(original_name).stem or "converted_audio"
        friendly_name = sanitize_filename(stem, "mp3")

        with self._lock:
            self._tasks[task_id] = {
                "task_id": task_id,
                "status": "queued",
                "progress": 0.0,
                "message": "กำลังเตรียมแปลงไฟล์วิดีโอเป็น MP3...",
                "filepath": None,
                "filename": friendly_name,
                "bitrate": bitrate,
                "error": None,
                "created_at": time.time(),
            }

        thread = threading.Thread(
            target=self._run_convert,
            args=(task_id, task_dir, input_path, bitrate, friendly_name),
            daemon=True,
        )
        thread.start()
        return task_id

    def _run_convert(
        self,
        task_id: str,
        task_dir: Path,
        input_path: Path,
        bitrate: str,
        friendly_name: str,
    ) -> None:
        try:
            self._update_task(
                task_id,
                status="processing",
                progress=5.0,
                message="กำลังตรวจสอบไฟล์วิดีโอ...",
            )
            ensure_ffmpeg()
            ffmpeg_bin = shutil.which("ffmpeg")
            if not ffmpeg_bin:
                raise RuntimeError("ไม่พบเครื่องมือ FFmpeg ในระบบ")

            duration = get_media_duration(input_path)
            output_path = task_dir / "output.mp3"

            cmd = [
                ffmpeg_bin,
                "-y",
                "-i",
                str(input_path),
                "-vn",
                "-acodec",
                "libmp3lame",
                "-b:a",
                f"{bitrate}k",
                "-progress",
                "pipe:1",
                "-nostats",
                str(output_path),
            ]

            self._update_task(
                task_id,
                status="processing",
                progress=10.0,
                message=f"กำลังแปลงเป็น MP3 ({bitrate} kbps)...",
            )
            emit_log("CONVERT", f"เริ่มแปลงไฟล์เป็น MP3 ({bitrate} kbps) -> {friendly_name}")

            err_log_path = task_dir / "ffmpeg_err.log"
            with open(err_log_path, "w", encoding="utf-8", errors="replace") as err_f:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=err_f,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )

                time_re = re.compile(r"out_time_(?:us|ms)=(\d+)")
                if proc.stdout:
                    for line in proc.stdout:
                        line = line.strip()
                        m = time_re.match(line)
                        if m and duration > 0:
                            micros = int(m.group(1))
                            secs = micros / 1_000_000.0
                            pct = min(99.0, max(10.0, (secs / duration) * 100.0))
                            self._update_task(
                                task_id,
                                progress=round(pct, 1),
                                message=f"กำลังแปลงเป็น MP3 ({bitrate} kbps)...",
                            )

                proc.wait()

            stderr_text = ""
            if err_log_path.exists():
                try:
                    stderr_text = err_log_path.read_text(encoding="utf-8", errors="replace")
                    err_log_path.unlink(missing_ok=True)
                except OSError:
                    pass

            if proc.returncode != 0 or not output_path.exists():
                err_lines = [ln.strip() for ln in stderr_text.splitlines() if ln.strip()]
                detail = err_lines[-1] if err_lines else "FFmpeg แปลงไฟล์ไม่สำเร็จ (อาจไม่มีแทร็กเสียงในวิดีโอนี้)"
                raise RuntimeError(detail)

            # Remove uploaded video immediately to free disk space
            if input_path.exists():
                try:
                    input_path.unlink()
                except OSError:
                    pass

            self._update_task(
                task_id,
                status="completed",
                progress=100.0,
                message="แปลงไฟล์เป็น MP3 เสร็จสมบูรณ์!",
                filepath=str(output_path),
                filename=friendly_name,
            )
            emit_log("CONVERT", f"แปลงไฟล์เสร็จสมบูรณ์: {friendly_name}", level="ok")
        except Exception as exc:
            emit_log("CONVERT", f"แปลงไฟล์ไม่สำเร็จ: {exc}", level="error")
            self._update_task(
                task_id,
                status="error",
                message="แปลงไฟล์ไม่สำเร็จ",
                error=str(exc),
            )
            shutil.rmtree(task_dir, ignore_errors=True)


converter_manager = VideoConverterManager()
