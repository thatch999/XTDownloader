import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.converter import get_media_duration
from backend.downloader import TEMP_DIR, ensure_ffmpeg, sanitize_filename

ALLOWED_EDITOR_EXTS = {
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


class AudioEditorManager:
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
        task_dir = TEMP_DIR / f"edit_{task_id}"
        if task_dir.exists():
            shutil.rmtree(task_dir, ignore_errors=True)
        with self._lock:
            self._tasks.pop(task_id, None)

    def create_task_dir(self) -> tuple[str, Path]:
        self.cleanup_stale()
        task_id = uuid.uuid4().hex[:12]
        task_dir = TEMP_DIR / f"edit_{task_id}"
        task_dir.mkdir(parents=True, exist_ok=True)
        return task_id, task_dir

    def start_process(
        self,
        task_id: str,
        task_dir: Path,
        main_path: Path,
        extra_paths: List[Path],
        original_name: str,
        options: Dict[str, Any],
    ) -> str:
        out_fmt = "wav" if str(options.get("format", "mp3")).lower() == "wav" else "mp3"
        custom_name = str(options.get("output_name") or "").strip()
        base_stem = custom_name or f"{Path(original_name).stem or 'audio'}_edited"
        friendly_name = sanitize_filename(base_stem, out_fmt)

        with self._lock:
            self._tasks[task_id] = {
                "task_id": task_id,
                "status": "queued",
                "progress": 0.0,
                "message": "กำลังเตรียมการตัดต่อเสียง...",
                "filepath": None,
                "filename": friendly_name,
                "format": out_fmt,
                "error": None,
                "created_at": time.time(),
            }

        thread = threading.Thread(
            target=self._run_process,
            args=(task_id, task_dir, main_path, extra_paths, options, out_fmt, friendly_name),
            daemon=True,
        )
        thread.start()
        return task_id

    def _run_process(
        self,
        task_id: str,
        task_dir: Path,
        main_path: Path,
        extra_paths: List[Path],
        options: Dict[str, Any],
        out_fmt: str,
        friendly_name: str,
    ) -> None:
        try:
            self._update_task(
                task_id,
                status="processing",
                progress=5.0,
                message="กำลังตรวจสอบไฟล์เสียง...",
            )
            ensure_ffmpeg()
            ffmpeg_bin = shutil.which("ffmpeg")
            if not ffmpeg_bin:
                raise RuntimeError("ไม่พบเครื่องมือ FFmpeg ในระบบ")

            duration = get_media_duration(main_path)
            if duration <= 0:
                raise RuntimeError("ไม่สามารถอ่านความยาวหรือแทร็กเสียงจากไฟล์หลักได้")

            mode = str(options.get("mode", "trim")).lower()
            if mode not in ("trim", "cut"):
                mode = "trim"

            start = max(0.0, min(float(options.get("start", 0.0)), duration))
            raw_end = float(options.get("end", duration))
            end = duration if raw_end <= 0 else max(0.0, min(raw_end, duration))
            if end <= start:
                end = duration
                if end <= start:
                    raise ValueError("ช่วงเวลาที่เลือกไม่ถูกต้อง (จุดจบต้องมากกว่าจุดเริ่ม)")

            fade_in = max(0.0, min(float(options.get("fade_in", 0.0)), 15.0))
            fade_out = max(0.0, min(float(options.get("fade_out", 0.0)), 15.0))
            volume = max(0.1, min(float(options.get("volume", 1.0)), 2.0))
            normalize = bool(options.get("normalize", False))
            speed = max(0.5, min(float(options.get("speed", 1.0)), 2.0))
            crossfade = max(0.0, min(float(options.get("crossfade", 0.0)), 5.0))
            bitrate = str(options.get("bitrate", "320"))
            if bitrate not in ("128", "192", "256", "320"):
                bitrate = "320"

            filter_parts: List[str] = []

            # Step A: Trim or Cut-out on input 0
            if mode == "trim":
                filter_parts.append(
                    f"[0:a]atrim=start={start:.4f}:end={end:.4f},asetpts=PTS-STARTPTS[edited]"
                )
                edited_dur = max(0.05, end - start)
            else:
                # Cut out [start, end]
                if start <= 0.05 and end >= duration - 0.05:
                    raise ValueError("ไม่สามารถลบช่วงเสียงทั้งหมดของไฟล์ได้ กรุณาเลือกเฉพาะช่วงที่ต้องการลบ")
                if start <= 0.05:
                    filter_parts.append(
                        f"[0:a]atrim=start={end:.4f},asetpts=PTS-STARTPTS[edited]"
                    )
                    edited_dur = max(0.05, duration - end)
                elif end >= duration - 0.05:
                    filter_parts.append(
                        f"[0:a]atrim=start=0:end={start:.4f},asetpts=PTS-STARTPTS[edited]"
                    )
                    edited_dur = max(0.05, start)
                else:
                    left_dur = start
                    right_dur = duration - end
                    filter_parts.append("[0:a]asplit=2[p1][p2]")
                    filter_parts.append(
                        f"[p1]atrim=start=0:end={start:.4f},asetpts=PTS-STARTPTS[a1]"
                    )
                    filter_parts.append(
                        f"[p2]atrim=start={end:.4f},asetpts=PTS-STARTPTS[a2]"
                    )
                    if crossfade > 0 and left_dur > crossfade + 0.1 and right_dur > crossfade + 0.1:
                        filter_parts.append(
                            f"[a1][a2]acrossfade=d={crossfade:.3f}:c1=tri:c2=tri[edited]"
                        )
                        edited_dur = left_dur + right_dur - crossfade
                    else:
                        filter_parts.append("[a1][a2]concat=n=2:v=0:a=1[edited]")
                        edited_dur = left_dur + right_dur

            # Step B: Effects on [edited] -> [fx]
            fx_chain: List[str] = ["aresample=44100", "aformat=channel_layouts=stereo"]

            if abs(speed - 1.0) > 0.005:
                fx_chain.append(f"atempo={speed:.3f}")
                edited_dur = edited_dur / speed

            if abs(volume - 1.0) > 0.005:
                fx_chain.append(f"volume={volume:.3f}")

            if normalize:
                fx_chain.append("loudnorm=I=-16:TP=-1.5:LRA=11")

            if fade_in > 0:
                fi = min(fade_in, max(0.05, edited_dur * 0.45))
                fx_chain.append(f"afade=t=in:st=0:d={fi:.3f}")

            if fade_out > 0:
                fo = min(fade_out, max(0.05, edited_dur * 0.45))
                st = max(0.0, edited_dur - fo)
                fx_chain.append(f"afade=t=out:st={st:.3f}:d={fo:.3f}")

            filter_parts.append(f"[edited]{','.join(fx_chain)}[fx]")

            # Step C: Merge optional extra files
            total_expected_dur = edited_dur
            final_label = "[fx]"

            if extra_paths:
                extra_durs = [get_media_duration(p) for p in extra_paths]
                for idx in range(len(extra_paths)):
                    inp_idx = idx + 1
                    filter_parts.append(
                        f"[{inp_idx}:a]aresample=44100,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS[ex{idx}]"
                    )

                if crossfade > 0:
                    prev_label = "[fx]"
                    prev_dur = edited_dur
                    for idx, edur in enumerate(extra_durs):
                        out_lbl = "[out]" if idx == len(extra_durs) - 1 else f"[m{idx}]"
                        cf = min(crossfade, max(0.0, prev_dur - 0.1), max(0.0, edur - 0.1))
                        if cf >= 0.05:
                            filter_parts.append(
                                f"{prev_label}[ex{idx}]acrossfade=d={cf:.3f}:c1=tri:c2=tri{out_lbl}"
                            )
                            prev_dur = prev_dur + edur - cf
                        else:
                            filter_parts.append(f"{prev_label}[ex{idx}]concat=n=2:v=0:a=1{out_lbl}")
                            prev_dur = prev_dur + edur
                        prev_label = out_lbl
                    total_expected_dur = prev_dur
                    final_label = "[out]"
                else:
                    inputs_str = "[fx]" + "".join(f"[ex{i}]" for i in range(len(extra_paths)))
                    total_n = 1 + len(extra_paths)
                    filter_parts.append(f"{inputs_str}concat=n={total_n}:v=0:a=1[out]")
                    total_expected_dur = edited_dur + sum(extra_durs)
                    final_label = "[out]"

            filter_complex = ";".join(filter_parts)
            output_path = task_dir / f"edited.{out_fmt}"

            cmd: List[str] = [ffmpeg_bin, "-y", "-i", str(main_path)]
            for ep in extra_paths:
                cmd.extend(["-i", str(ep)])

            cmd.extend(["-filter_complex", filter_complex, "-map", final_label, "-vn"])
            if out_fmt == "mp3":
                cmd.extend(["-acodec", "libmp3lame", "-b:a", f"{bitrate}k"])
            else:
                cmd.extend(["-acodec", "pcm_s16le"])

            cmd.extend(["-progress", "pipe:1", "-nostats", str(output_path)])

            self._update_task(
                task_id,
                status="processing",
                progress=12.0,
                message="กำลังประมวลผลตัดต่อเสียงด้วย FFmpeg...",
            )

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
                        if m and total_expected_dur > 0:
                            secs = int(m.group(1)) / 1_000_000.0
                            pct = min(99.0, max(12.0, (secs / total_expected_dur) * 100.0))
                            self._update_task(
                                task_id,
                                progress=round(pct, 1),
                                message="กำลังประมวลผลตัดต่อเสียงด้วย FFmpeg...",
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
                detail = err_lines[-1] if err_lines else "FFmpeg ประมวลผลตัดต่อเสียงไม่สำเร็จ"
                raise RuntimeError(detail)

            # Remove uploaded input files immediately
            for p in [main_path, *extra_paths]:
                if p.exists():
                    try:
                        p.unlink()
                    except OSError:
                        pass

            self._update_task(
                task_id,
                status="completed",
                progress=100.0,
                message="ตัดต่อเสียงเสร็จสมบูรณ์!",
                filepath=str(output_path),
                filename=friendly_name,
            )
        except Exception as exc:
            self._update_task(
                task_id,
                status="error",
                message="ตัดต่อเสียงไม่สำเร็จ",
                error=str(exc),
            )
            shutil.rmtree(task_dir, ignore_errors=True)


audio_editor_manager = AudioEditorManager()
