import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from backend.downloader import format_bytes, format_duration
from backend.live_log import emit_log
from backend.paths import ADDONS_DIR, APP_DIR, DATA_DIR, activate_installed_addons, is_frozen

DEFAULT_GITHUB_REPO = "thatch999/XTDownloader"


def _load_version_config() -> Dict[str, Any]:
    vp = APP_DIR / "version.json"
    if vp.exists():
        try:
            return json.loads(vp.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "version": "4.3.0",
        "github_repo": DEFAULT_GITHUB_REPO,
        "manifest_url": f"https://github.com/{DEFAULT_GITHUB_REPO}/releases/latest/download/release_manifest.json",
        "releases_url": f"https://github.com/{DEFAULT_GITHUB_REPO}/releases",
    }


def detect_nvidia_gpu() -> Optional[str]:
    """Detect NVIDIA GPU name via nvidia-smi (works even when PyTorch is NOT installed yet)."""
    try:
        res = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=3,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip().splitlines()[0].strip()
    except Exception:
        pass
    return None


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for f in path.rglob("*"):
        if f.is_file():
            try:
                total += f.stat().st_size
            except OSError:
                pass
    return total


def _has_module(mod_name: str) -> bool:
    try:
        return importlib.util.find_spec(mod_name) is not None
    except Exception:
        return False


def _has_cuda_torch() -> bool:
    try:
        import torch  # type: ignore

        return bool(torch.cuda.is_available())
    except Exception:
        return False


def _has_ffmpeg_bin() -> bool:
    if shutil.which("ffmpeg"):
        return True
    for cand in (ADDONS_DIR / "ffmpeg" / "bin", ADDONS_DIR / "ffmpeg"):
        if cand.exists() and any(cand.glob("ffmpeg*.exe")):
            return True
    try:
        import static_ffmpeg  # type: ignore

        return True
    except Exception:
        return False


ADDON_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "ffmpeg",
        "name": "FFmpeg Media Engine",
        "desc": "จำเป็นสำหรับแปลง VDO เป็น MP3, ตัดต่อเสียง, รวมไฟล์ 4K/HLS และสร้างไฟล์หนังพากย์ไทย",
        "approx_size": "~75 MB",
        "source_label": "GitHub Releases",
        "features": ["VDO เป็น MP3", "ตัดต่อเสียง", "รวมสตรีม HLS/4K"],
    },
    {
        "id": "dubber",
        "name": "AI พากย์ไทย & ซับอัตโนมัติ",
        "desc": "ชุดเครื่องมือถอดเสียงพูดและพากย์ไทย (faster-whisper + edge-tts + soundfile)",
        "approx_size": "~95 MB",
        "source_label": "GitHub Releases",
        "features": ["พากย์ไทย AI", "สร้างซับ SRT/ASS"],
    },
    {
        "id": "stems_cpu",
        "name": "AI ถอดเสียงเพลง (Demucs — CPU)",
        "desc": "แยกเสียงร้องและดนตรี 6 แทร็ก ใช้ได้กับคอมพิวเตอร์ทั่วไปทุกเครื่องที่ไม่ต้องมีการ์ดจอแยก",
        "approx_size": "~240 MB",
        "source_label": "GitHub Releases",
        "features": ["ถอดเสียง AI (CPU)"],
    },
    {
        "id": "stems_gpu",
        "name": "AI ถอดเสียงเพลง (Demucs — NVIDIA GPU CUDA)",
        "desc": "เร่งความเร็วถอดเสียงเพลงด้วยการ์ดจอ NVIDIA (เร็วกว่า CPU 10–15 เท่า!)",
        "approx_size": "~2.5 GB",
        "source_label": "GitHub Releases (Split) / PyTorch CDN",
        "features": ["ถอดเสียง AI (GPU CUDA ความเร็วสูง)"],
        "requires_nvidia": True,
    },
]


class AddonManager:
    """Downloads, verifies (SHA-256), installs, and uninstalls modular add-on packs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tasks: Dict[str, Dict[str, Any]] = {}
        self._cancels: Dict[str, threading.Event] = {}
        self._cached_manifest: Optional[Dict[str, Any]] = None
        self._manifest_fetched_at: float = 0.0

    def _addon_dir(self, addon_id: str) -> Path:
        return ADDONS_DIR / addon_id

    def _check_installed(self, addon_id: str) -> Dict[str, Any]:
        """Returns {installed: bool, location: 'addon' | 'builtin' | '', size_bytes: int}."""
        activate_installed_addons()
        adir = self._addon_dir(addon_id)
        marker = adir / ".installed.json"
        if marker.exists():
            return {
                "installed": True,
                "location": "addon",
                "can_uninstall": True,
                "size_bytes": _dir_size_bytes(adir),
            }

        # Check built-in / dev venv availability
        if addon_id == "ffmpeg" and _has_ffmpeg_bin():
            return {"installed": True, "location": "builtin", "can_uninstall": False, "size_bytes": 0}
        if addon_id == "dubber" and _has_module("faster_whisper") and _has_module("edge_tts"):
            return {"installed": True, "location": "builtin", "can_uninstall": False, "size_bytes": 0}
        if addon_id == "stems_gpu" and _has_module("demucs") and _has_cuda_torch():
            return {"installed": True, "location": "builtin", "can_uninstall": False, "size_bytes": 0}
        if addon_id == "stems_cpu" and _has_module("demucs"):
            return {"installed": True, "location": "builtin", "can_uninstall": False, "size_bytes": 0}

        return {"installed": False, "location": "", "can_uninstall": False, "size_bytes": 0}

    def fetch_remote_manifest(self, force: bool = False) -> Optional[Dict[str, Any]]:
        now = time.time()
        if not force and self._cached_manifest and (now - self._manifest_fetched_at < 300):
            return self._cached_manifest
        cfg = _load_version_config()
        url = cfg.get("manifest_url") or f"https://github.com/{DEFAULT_GITHUB_REPO}/releases/latest/download/release_manifest.json"
        try:
            r = requests.get(url, timeout=10, headers={"User-Agent": "XT-Downloader-Updater"})
            if r.ok:
                data = r.json()
                self._cached_manifest = data
                self._manifest_fetched_at = now
                return data
        except Exception:
            pass
        return self._cached_manifest

    def list_addons(self) -> Dict[str, Any]:
        gpu_name = detect_nvidia_gpu()
        cfg = _load_version_config()
        remote = self._cached_manifest or {}
        remote_addons = remote.get("addons") if isinstance(remote, dict) else {}

        items: List[Dict[str, Any]] = []
        with self._lock:
            task_snap = {k: dict(v) for k, v in self._tasks.items()}

        for spec in ADDON_CATALOG:
            aid = spec["id"]
            st = self._check_installed(aid)
            task = task_snap.get(aid)
            r_meta = (remote_addons or {}).get(aid) if isinstance(remote_addons, dict) else None
            size_label = (r_meta or {}).get("size_str") or spec["approx_size"]
            recommended = bool(spec.get("requires_nvidia") and gpu_name)

            items.append(
                {
                    "id": aid,
                    "name": spec["name"],
                    "desc": spec["desc"],
                    "approx_size": size_label,
                    "source_label": spec["source_label"],
                    "features": spec["features"],
                    "requires_nvidia": bool(spec.get("requires_nvidia")),
                    "recommended": recommended,
                    "installed": st["installed"],
                    "location": st["location"],
                    "can_uninstall": st["can_uninstall"],
                    "installed_size_str": format_bytes(st["size_bytes"]) if st["size_bytes"] > 0 else "",
                    "task": task,
                }
            )

        return {
            "addons_dir": str(ADDONS_DIR),
            "gpu_name": gpu_name or "",
            "github_repo": cfg.get("github_repo") or DEFAULT_GITHUB_REPO,
            "releases_url": cfg.get("releases_url") or f"https://github.com/{DEFAULT_GITHUB_REPO}/releases",
            "addons": items,
        }

    def get_progress(self, addon_id: str) -> Dict[str, Any]:
        with self._lock:
            t = self._tasks.get(addon_id)
            if t:
                return dict(t)
        st = self._check_installed(addon_id)
        return {
            "addon_id": addon_id,
            "status": "completed" if st["installed"] else "idle",
            "progress": 100.0 if st["installed"] else 0.0,
            "message": "ติดตั้งเรียบร้อยแล้ว" if st["installed"] else "ยังไม่ได้ติดตั้ง",
            "speed": "",
            "eta": "",
            "error": None,
        }

    def _update_task(self, addon_id: str, **kwargs: Any) -> None:
        with self._lock:
            if addon_id in self._tasks:
                self._tasks[addon_id].update(kwargs)

    def start_install(self, addon_id: str) -> Dict[str, Any]:
        valid_ids = {a["id"] for a in ADDON_CATALOG}
        if addon_id not in valid_ids:
            raise ValueError(f"ไม่พบส่วนเสริมรหัส '{addon_id}'")

        with self._lock:
            cur = self._tasks.get(addon_id)
            if cur and cur.get("status") in ("downloading", "installing"):
                return dict(cur)
            cancel_ev = threading.Event()
            self._cancels[addon_id] = cancel_ev
            self._tasks[addon_id] = {
                "addon_id": addon_id,
                "status": "downloading",
                "progress": 0.0,
                "downloaded_str": "0 B",
                "total_str": "",
                "speed": "",
                "eta": "",
                "message": "กำลังตรวจสอบไฟล์ส่วนเสริมจาก GitHub Releases...",
                "error": None,
            }

        emit_log("ADDON", f"เริ่มติดตั้งส่วนเสริม: {addon_id}")
        worker = threading.Thread(
            target=self._run_install,
            args=(addon_id, cancel_ev),
            daemon=True,
        )
        worker.start()
        return self.get_progress(addon_id)

    def cancel_install(self, addon_id: str) -> bool:
        with self._lock:
            ev = self._cancels.get(addon_id)
            if ev:
                ev.set()
            if addon_id in self._tasks and self._tasks[addon_id]["status"] in ("downloading", "installing"):
                self._tasks[addon_id]["status"] = "cancelled"
                self._tasks[addon_id]["message"] = "ยกเลิกการติดตั้งแล้ว"
                return True
        return False

    def uninstall(self, addon_id: str) -> Dict[str, Any]:
        adir = self._addon_dir(addon_id)
        if not adir.exists():
            return {"ok": True, "freed_mb": 0.0}
        sz = _dir_size_bytes(adir)
        shutil.rmtree(adir, ignore_errors=True)
        with self._lock:
            self._tasks.pop(addon_id, None)
        freed_mb = round(sz / (1024 * 1024), 1)
        emit_log("ADDON", f"ถอนการติดตั้งส่วนเสริม {addon_id} เรียบร้อย (คืนพื้นที่ {freed_mb} MB)", level="ok")
        return {"ok": True, "freed_mb": freed_mb}

    def _download_file(
        self,
        addon_id: str,
        cancel_ev: threading.Event,
        url: str,
        dest: Path,
        part_label: str = "",
        base_pct: float = 0.0,
        span_pct: float = 85.0,
    ) -> None:
        t0 = time.time()
        last_ui = 0.0
        dl = 0
        with requests.get(url, stream=True, timeout=30, headers={"User-Agent": "XT-Downloader-AddonManager"}) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("Content-Length") or 0)
            with open(dest, "wb") as f:
                for chunk in resp.iter_content(chunk_size=262144):
                    if cancel_ev.is_set():
                        raise RuntimeError("Cancelled")
                    if chunk:
                        f.write(chunk)
                        dl += len(chunk)
                        now = time.time()
                        if now - last_ui >= 0.25 or (total > 0 and dl >= total):
                            last_ui = now
                            spd = dl / max(0.1, now - t0)
                            ratio = (dl / total) if total > 0 else 0.0
                            pct = base_pct + ratio * span_pct
                            eta_s = ((total - dl) / spd) if (total > 0 and spd > 0) else 0
                            self._update_task(
                                addon_id,
                                status="downloading",
                                progress=round(min(92.0, pct), 1),
                                downloaded_str=format_bytes(dl) or "0 B",
                                total_str=format_bytes(total) or "",
                                speed=f"{format_bytes(spd)}/s",
                                eta=format_duration(eta_s) if total > 0 else "",
                                message=f"กำลังดาวน์โหลด{part_label}...",
                            )

    def _run_install(self, addon_id: str, cancel_ev: threading.Event) -> None:
        tmp_dir = DATA_DIR / "temp_downloads" / f"addon_{addon_id}_{int(time.time())}"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        try:
            manifest = self.fetch_remote_manifest(force=True)
            addon_meta = ((manifest or {}).get("addons") or {}).get(addon_id)

            # Fallback: if GitHub Release manifest doesn't have this pack yet and we're in a Python venv,
            # support direct PyTorch/pip installation for stems_gpu / stems_cpu / dubber!
            if not addon_meta:
                if not is_frozen() and addon_id in ("stems_gpu", "stems_cpu", "dubber"):
                    self._install_via_pip_fallback(addon_id, cancel_ev)
                    return
                cfg = _load_version_config()
                repo = cfg.get("github_repo") or DEFAULT_GITHUB_REPO
                raise RuntimeError(
                    f"ยังไม่พบแพ็กเกจ '{addon_id}' บน GitHub Releases ({repo}) — กรุณาอัปโหลดไฟล์จากสคริปต์ build/pack_release.py ขึ้น Release ล่าสุดก่อนครับ"
                )

            parts: List[Dict[str, Any]] = addon_meta.get("parts") or []
            if not parts and addon_meta.get("url"):
                parts = [{"url": addon_meta["url"], "sha256": addon_meta.get("sha256", "")}]
            if not parts:
                raise RuntimeError("ไฟล์ manifest ของส่วนเสริมไม่มีลิงก์ดาวน์โหลด")

            assembled_zip = tmp_dir / f"{addon_id}.zip"
            span_each = 82.0 / len(parts)
            downloaded_parts: List[Path] = []

            for idx, p in enumerate(parts):
                p_url = p["url"]
                p_sha = (p.get("sha256") or "").strip().lower()
                p_file = tmp_dir / f"part_{idx + 1:03d}.bin"
                lbl = f" ชิ้นที่ {idx + 1}/{len(parts)}" if len(parts) > 1 else ""
                self._download_file(
                    addon_id,
                    cancel_ev,
                    p_url,
                    p_file,
                    part_label=lbl,
                    base_pct=idx * span_each,
                    span_pct=span_each,
                )
                if p_sha:
                    self._update_task(addon_id, status="installing", message=f"กำลังตรวจความปลอดภัย SHA-256{lbl}...")
                    actual = hashlib.sha256(p_file.read_bytes()).hexdigest().lower()
                    if actual != p_sha:
                        raise RuntimeError(f"ตรวจสอบ SHA-256 ไม่ผ่าน{lbl} (ไฟล์อาจดาวน์โหลดไม่สมบูรณ์ กรุณาลองใหม่)")
                downloaded_parts.append(p_file)

            if cancel_ev.is_set():
                raise RuntimeError("Cancelled")

            # Assemble split ZIP parts if > 1 part
            if len(downloaded_parts) == 1:
                assembled_zip = downloaded_parts[0]
            else:
                self._update_task(addon_id, status="installing", progress=84.0, message="กำลังรวมไฟล์แพ็กเกจทุกชิ้น...")
                with open(assembled_zip, "wb") as out_f:
                    for pf in downloaded_parts:
                        with open(pf, "rb") as inf:
                            shutil.copyfileobj(inf, out_f, length=4 * 1024 * 1024)
                        pf.unlink(missing_ok=True)

            # Verify combined ZIP SHA-256 if provided
            full_sha = (addon_meta.get("sha256") or "").strip().lower()
            if full_sha and len(downloaded_parts) > 1:
                self._update_task(addon_id, status="installing", progress=87.0, message="กำลังตรวจ SHA-256 แพ็กเกจรวม...")
                h = hashlib.sha256()
                with open(assembled_zip, "rb") as f:
                    for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
                        h.update(chunk)
                if h.hexdigest().lower() != full_sha:
                    raise RuntimeError("ตรวจสอบ SHA-256 ของไฟล์รวมไม่ผ่าน")

            # Extract atomically into ADDONS_DIR / addon_id
            self._update_task(addon_id, status="installing", progress=90.0, message="กำลังแตกไฟล์และติดตั้งส่วนเสริม...")
            stage_dir = tmp_dir / "extracted"
            stage_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(assembled_zip, "r") as zf:
                zf.extractall(stage_dir)

            target_dir = self._addon_dir(addon_id)
            if target_dir.exists():
                shutil.rmtree(target_dir, ignore_errors=True)
            shutil.move(str(stage_dir), str(target_dir))

            (target_dir / ".installed.json").write_text(
                json.dumps(
                    {
                        "id": addon_id,
                        "version": addon_meta.get("version") or (manifest or {}).get("version") or "1.0.0",
                        "installed_at": time.time(),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            activate_installed_addons()

            self._update_task(
                addon_id,
                status="completed",
                progress=100.0,
                speed="",
                eta="",
                message="ติดตั้งส่วนเสริมสำเร็จ พร้อมใช้งานทันที!",
            )
            emit_log("ADDON", f"ติดตั้งส่วนเสริม {addon_id} สำเร็จเรียบร้อย!", level="ok")
        except Exception as exc:
            if cancel_ev.is_set() or str(exc) == "Cancelled":
                self._update_task(addon_id, status="cancelled", message="ยกเลิกการติดตั้งแล้ว")
            else:
                self._update_task(addon_id, status="error", message="ติดตั้งไม่สำเร็จ", error=str(exc))
                emit_log("ADDON", f"ติดตั้งส่วนเสริม {addon_id} ไม่สำเร็จ: {exc}", level="error")
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def _install_via_pip_fallback(self, addon_id: str, cancel_ev: threading.Event) -> None:
        """Install directly from PyTorch / PyPI official CDN into ADDONS_DIR/<id>/site-packages."""
        target_dir = self._addon_dir(addon_id)
        site_dir = target_dir / "site-packages"
        site_dir.mkdir(parents=True, exist_ok=True)

        if addon_id == "stems_gpu":
            pkgs = [
                "torch",
                "torchaudio",
                "demucs",
                "--extra-index-url",
                "https://download.pytorch.org/whl/cu124",
            ]
            label = "PyTorch CUDA 12.4 + Demucs จาก PyTorch Official CDN"
        elif addon_id == "stems_cpu":
            pkgs = [
                "torch",
                "torchaudio",
                "demucs",
                "--extra-index-url",
                "https://download.pytorch.org/whl/cpu",
            ]
            label = "PyTorch CPU + Demucs จาก PyTorch Official CDN"
        else:
            pkgs = ["faster-whisper", "edge-tts", "soundfile"]
            label = "faster-whisper + edge-tts จาก PyPI"

        self._update_task(addon_id, status="downloading", progress=18.0, message=f"กำลังโหลด {label}...")
        cmd = [sys.executable, "-m", "pip", "install", "--upgrade", "--target", str(site_dir), *pkgs]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="ignore")
        try:
            assert proc.stdout is not None
            pct = 18.0
            for line in proc.stdout:
                if cancel_ev.is_set():
                    proc.kill()
                    raise RuntimeError("Cancelled")
                ln = line.strip()
                if ln:
                    if ln.startswith("Downloading"):
                        pct = min(75.0, pct + 4.0)
                        self._update_task(addon_id, progress=round(pct, 1), message=ln[:90])
                    elif ln.startswith("Installing collected"):
                        self._update_task(addon_id, status="installing", progress=88.0, message="กำลังติดตั้งแพ็กเกจลงเครื่อง...")
            proc.wait()
        finally:
            if proc.poll() is None:
                proc.kill()

        if proc.returncode != 0:
            raise RuntimeError(f"ติดตั้ง {label} ไม่สำเร็จ (exit code {proc.returncode})")

        (target_dir / ".installed.json").write_text(
            json.dumps({"id": addon_id, "source": "official_cdn", "installed_at": time.time()}, indent=2),
            encoding="utf-8",
        )
        activate_installed_addons()
        self._update_task(addon_id, status="completed", progress=100.0, message="ติดตั้งส่วนเสริมสำเร็จ พร้อมใช้งานทันที!")
        emit_log("ADDON", f"ติดตั้ง {addon_id} จาก Official CDN สำเร็จ!", level="ok")


addon_manager = AddonManager()
