import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.downloader import TEMP_DIR, ensure_ffmpeg, sanitize_filename

ALLOWED_STEM_EXTS = {
    ".mp3",
    ".wav",
    ".flac",
    ".m4a",
    ".ogg",
    ".aac",
    ".wma",
    ".mp4",
    ".mkv",
    ".mov",
    ".webm",
}

STEM_LABELS = {
    "vocals": "เสียงร้อง (Vocals)",
    "drums": "กลอง (Drums)",
    "bass": "เบส (Bass)",
    "guitar": "กีตาร์ (Guitar)",
    "piano": "เปียโน / คีย์บอร์ด (Piano)",
    "other": "เครื่องดนตรีอื่นๆ (Other)",
    "no_vocals": "ดนตรีล้วน / คาราโอเกะ (No Vocals)",
}

STEM_ORDER = ["vocals", "drums", "bass", "guitar", "piano", "other", "no_vocals"]


def detect_compute_device() -> tuple[str, str]:
    """Return ('cuda', 'GPU (NVIDIA ...)') if CUDA is available, else ('cpu', 'CPU')."""
    try:
        import torch

        if torch.cuda.is_available():
            name = torch.cuda.get_device_name(0)
            return "cuda", f"GPU ({name})"
    except Exception:
        pass
    return "cpu", "CPU"


class StemSeparatorManager:
    def __init__(self) -> None:
        self._tasks: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._gpu_lock = threading.Lock()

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
        task_dir = TEMP_DIR / f"stems_{task_id}"
        if task_dir.exists():
            shutil.rmtree(task_dir, ignore_errors=True)
        with self._lock:
            self._tasks.pop(task_id, None)

    def create_task_dir(self) -> tuple[str, Path]:
        self.cleanup_stale()
        task_id = uuid.uuid4().hex[:12]
        task_dir = TEMP_DIR / f"stems_{task_id}"
        task_dir.mkdir(parents=True, exist_ok=True)
        return task_id, task_dir

    def start_separation(
        self,
        task_id: str,
        task_dir: Path,
        input_path: Path,
        original_name: str,
        model_mode: str,
        output_format: str,
    ) -> str:
        if model_mode not in ("htdemucs_6s", "htdemucs_ft", "2stems"):
            model_mode = "htdemucs_6s"
        output_format = "mp3" if output_format == "mp3" else "wav"

        device, device_label = detect_compute_device()
        base_title = Path(original_name).stem or "track"

        with self._lock:
            self._tasks[task_id] = {
                "task_id": task_id,
                "status": "queued",
                "progress": 0.0,
                "device": device_label,
                "model_mode": model_mode,
                "output_format": output_format,
                "base_title": base_title,
                "message": "กำลังเข้าคิวถอดเสียงเพลง...",
                "stems": [],
                "stem_files": {},
                "zip_path": None,
                "error": None,
                "created_at": time.time(),
            }

        thread = threading.Thread(
            target=self._run_separation,
            args=(task_id, task_dir, input_path, base_title, model_mode, output_format, device, device_label),
            daemon=True,
        )
        thread.start()
        return task_id

    def _run_separation(
        self,
        task_id: str,
        task_dir: Path,
        input_path: Path,
        base_title: str,
        model_mode: str,
        output_format: str,
        device: str,
        device_label: str,
    ) -> None:
        try:
            ensure_ffmpeg()
            ffmpeg_bin = shutil.which("ffmpeg")
            if not ffmpeg_bin:
                raise RuntimeError("ไม่พบเครื่องมือ FFmpeg ในระบบ")

            # Step 1: Normalize uploaded audio/video into clean 44.1kHz stereo WAV
            self._update_task(
                task_id,
                status="processing",
                progress=5.0,
                message="กำลังเตรียมไฟล์เสียงสำหรับ AI...",
            )
            normalized_wav = task_dir / "input.wav"
            norm_res = subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-i",
                    str(input_path),
                    "-vn",
                    "-ac",
                    "2",
                    "-ar",
                    "44100",
                    "-c:a",
                    "pcm_s16le",
                    str(normalized_wav),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if norm_res.returncode != 0 or not normalized_wav.exists():
                raise RuntimeError("ไม่สามารถอ่านแทร็กเสียงจากไฟล์ที่อัปโหลดได้")

            # Free raw upload right away
            if input_path.exists():
                try:
                    input_path.unlink()
                except OSError:
                    pass

            # Step 2: Run Demucs v4 (serialize GPU runs so VRAM never overflows)
            demucs_model = "htdemucs" if model_mode == "2stems" else model_mode
            out_root = task_dir / "demucs_out"
            out_root.mkdir(parents=True, exist_ok=True)

            cmd = [
                sys.executable,
                "-m",
                "demucs.separate",
                "-d",
                device,
                "-n",
                demucs_model,
                "-o",
                str(out_root),
            ]
            if model_mode == "2stems":
                cmd.extend(["--two-stems", "vocals"])
            cmd.append(str(normalized_wav))

            env = os.environ.copy()
            env["PYTHONUTF8"] = "1"
            ffmpeg_dir = str(Path(ffmpeg_bin).parent)
            env["PATH"] = ffmpeg_dir + os.pathsep + env.get("PATH", "")

            with self._gpu_lock:
                self._update_task(
                    task_id,
                    status="processing",
                    progress=10.0,
                    message=f"กำลังถอดเสียงด้วย AI ({demucs_model}) บน {device_label}...",
                )

                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=env,
                )

                pct_re = re.compile(r"(\d{1,3})%\|")
                last_lines: List[str] = []
                if proc.stdout:
                    buf = ""
                    while True:
                        ch = proc.stdout.read(1)
                        if not ch:
                            break
                        if ch in ("\r", "\n"):
                            line = buf.strip()
                            buf = ""
                            if line:
                                last_lines.append(line)
                                if len(last_lines) > 20:
                                    last_lines.pop(0)
                                if "Downloading:" in line:
                                    self._update_task(
                                        task_id,
                                        message=f"กำลังดาวน์โหลดโมเดล AI ({demucs_model}) ครั้งแรก...",
                                    )
                                m = pct_re.search(line)
                                if m:
                                    raw_pct = int(m.group(1))
                                    # Map 0..100 of demucs to 12..88 overall
                                    mapped = 12.0 + (raw_pct * 0.76)
                                    self._update_task(
                                        task_id,
                                        progress=round(min(88.0, mapped), 1),
                                        message=f"กำลังถอดเสียงด้วย AI บน {device_label}... ({raw_pct}%)",
                                    )
                        else:
                            buf += ch

                proc.wait()
                if proc.returncode != 0:
                    err_hint = last_lines[-1] if last_lines else "Demucs ประมวลผลไม่สำเร็จ"
                    raise RuntimeError(f"AI ถอดเสียงไม่สำเร็จ: {err_hint}")

            # Remove normalized input.wav
            if normalized_wav.exists():
                try:
                    normalized_wav.unlink()
                except OSError:
                    pass

            # Step 3: Locate output WAV stems and optionally convert to MP3 320k
            stem_dir = out_root / demucs_model / "input"
            if not stem_dir.exists():
                raise RuntimeError("ไม่พบโฟลเดอร์ผลลัพธ์จาก Demucs")

            wav_files = {p.stem.lower(): p for p in stem_dir.glob("*.wav")}
            if not wav_files:
                raise RuntimeError("ไม่พบไฟล์แทร็กเสียงที่แยกออกมา")

            final_dir = task_dir / "stems"
            final_dir.mkdir(parents=True, exist_ok=True)

            ordered_names = [s for s in STEM_ORDER if s in wav_files] + [
                s for s in wav_files if s not in STEM_ORDER
            ]

            stem_list: List[Dict[str, Any]] = []
            stem_files: Dict[str, Dict[str, str]] = {}

            for idx, stem_name in enumerate(ordered_names):
                src_wav = wav_files[stem_name]
                friendly_filename = sanitize_filename(f"{base_title}_{stem_name}", output_format)

                if output_format == "mp3":
                    self._update_task(
                        task_id,
                        progress=round(88.0 + ((idx + 1) / len(ordered_names)) * 10.0, 1),
                        message=f"กำลังแปลงแทร็ก {stem_name} เป็น MP3 (320 kbps)...",
                    )
                    dst_path = final_dir / f"{stem_name}.mp3"
                    conv = subprocess.run(
                        [
                            ffmpeg_bin,
                            "-y",
                            "-i",
                            str(src_wav),
                            "-acodec",
                            "libmp3lame",
                            "-b:a",
                            "320k",
                            str(dst_path),
                        ],
                        capture_output=True,
                        text=True,
                    )
                    if conv.returncode != 0 or not dst_path.exists():
                        raise RuntimeError(f"แปลงแทร็ก {stem_name} เป็น MP3 ไม่สำเร็จ")
                else:
                    dst_path = final_dir / f"{stem_name}.wav"
                    shutil.move(str(src_wav), str(dst_path))

                size_mb = round(dst_path.stat().st_size / (1024 * 1024), 2)
                stem_list.append(
                    {
                        "name": stem_name,
                        "label": STEM_LABELS.get(stem_name, stem_name.title()),
                        "filename": friendly_filename,
                        "format": output_format,
                        "size_mb": size_mb,
                    }
                )
                stem_files[stem_name] = {
                    "filepath": str(dst_path),
                    "filename": friendly_filename,
                }

            # Clean demucs_out intermediate directory
            shutil.rmtree(out_root, ignore_errors=True)

            # Build ZIP archive containing all stems
            self._update_task(
                task_id,
                progress=98.0,
                message="กำลังเตรียมไฟล์ ZIP รวมทุกแทร็ก...",
            )
            zip_path = task_dir / "all_stems.zip"
            with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for stem_name, meta in stem_files.items():
                    zf.write(meta["filepath"], arcname=meta["filename"])

            self._update_task(
                task_id,
                status="completed",
                progress=100.0,
                message=f"ถอดเสียงเพลงสำเร็จ! ({len(stem_list)} แทร็ก • {device_label})",
                stems=stem_list,
                stem_files=stem_files,
                zip_path=str(zip_path),
            )
        except Exception as exc:
            self._update_task(
                task_id,
                status="error",
                message="ถอดเสียงเพลงไม่สำเร็จ",
                error=str(exc),
            )
            shutil.rmtree(task_dir, ignore_errors=True)


stem_manager = StemSeparatorManager()
