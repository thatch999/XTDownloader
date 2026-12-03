import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
import yt_dlp

from backend.downloader import format_bytes
from backend.live_log import emit_log
from backend.paths import ADDONS_DIR, APP_DIR, DATA_DIR, activate_installed_addons, is_frozen

DEFAULT_GITHUB_REPO = "thatch999/XTDownloader"


def parse_semver(ver: str) -> Tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", str(ver or "0"))]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums[:4])


def get_local_version_info() -> Dict[str, Any]:
    vp = APP_DIR / "version.json"
    if vp.exists():
        try:
            data = json.loads(vp.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {
        "app_name": "XT Downloader",
        "version": "4.3.0",
        "core_version": "4.3.0",
        "github_repo": DEFAULT_GITHUB_REPO,
        "manifest_url": f"https://github.com/{DEFAULT_GITHUB_REPO}/releases/latest/download/release_manifest.json",
        "releases_url": f"https://github.com/{DEFAULT_GITHUB_REPO}/releases",
    }


def get_ytdlp_version() -> str:
    try:
        return str(getattr(yt_dlp.version, "__version__", "unknown"))
    except Exception:
        return "unknown"


class AppUpdater:
    """Checks GitHub Releases (thatch999/XTDownloader) and applies verified SHA-256 patches."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last_check: Dict[str, Any] = {}
        self._progress: Dict[str, Any] = {
            "status": "idle",
            "progress": 0.0,
            "message": "",
            "error": None,
            "restart_required": False,
        }

    def get_status(self) -> Dict[str, Any]:
        local = get_local_version_info()
        with self._lock:
            last = dict(self._last_check)
            prog = dict(self._progress)
        return {
            "current_version": local.get("version", "4.3.0"),
            "core_version": local.get("core_version", local.get("version", "4.3.0")),
            "github_repo": local.get("github_repo", DEFAULT_GITHUB_REPO),
            "releases_url": local.get("releases_url", f"https://github.com/{DEFAULT_GITHUB_REPO}/releases"),
            "ytdlp_version": get_ytdlp_version(),
            "is_exe": is_frozen(),
            "last_check": last,
            "update_progress": prog,
        }

    def check_for_updates(self) -> Dict[str, Any]:
        local = get_local_version_info()
        cur_ver = str(local.get("version", "4.3.0"))
        repo = str(local.get("github_repo", DEFAULT_GITHUB_REPO))
        manifest_url = str(
            local.get("manifest_url")
            or f"https://github.com/{repo}/releases/latest/download/release_manifest.json"
        )
        releases_url = str(local.get("releases_url") or f"https://github.com/{repo}/releases")

        result: Dict[str, Any] = {
            "checked_at": time.time(),
            "current_version": cur_ver,
            "latest_version": cur_ver,
            "has_update": False,
            "changelog": [],
            "patch_url": "",
            "patch_sha256": "",
            "patch_size_str": "",
            "installer_url": "",
            "releases_url": releases_url,
            "source": "github_releases",
            "message": "",
            "error": None,
        }

        try:
            # 1. Try direct release_manifest.json from GitHub Releases latest
            r = requests.get(manifest_url, timeout=10, headers={"User-Agent": "XT-Downloader-Updater"})
            if r.ok:
                data = r.json()
                latest = str(data.get("version") or cur_ver).lstrip("vV")
                result["latest_version"] = latest
                result["has_update"] = parse_semver(latest) > parse_semver(cur_ver)
                result["changelog"] = data.get("changelog") or []
                result["patch_url"] = data.get("patch_url") or ""
                result["patch_sha256"] = data.get("patch_sha256") or ""
                result["patch_size_str"] = data.get("patch_size_str") or ""
                result["installer_url"] = data.get("installer_url") or ""
                result["message"] = (
                    f"พบเวอร์ชันใหม่ v{latest} พร้อมให้อัปเดต!"
                    if result["has_update"]
                    else f"คุณใช้เวอร์ชันล่าสุดแล้ว (v{cur_ver})"
                )
            else:
                # 2. Fallback to GitHub Releases API (in case a release exists without release_manifest.json)
                api_url = f"https://api.github.com/repos/{repo}/releases/latest"
                r2 = requests.get(api_url, timeout=10, headers={"User-Agent": "XT-Downloader-Updater"})
                if r2.status_code == 404:
                    result["message"] = f"ยังไม่มี Release บน GitHub ({repo}) — คุณใช้เวอร์ชันปัจจุบัน v{cur_ver}"
                elif r2.ok:
                    rel = r2.json()
                    tag = str(rel.get("tag_name") or cur_ver).lstrip("vV")
                    result["latest_version"] = tag
                    result["has_update"] = parse_semver(tag) > parse_semver(cur_ver)
                    body = (rel.get("body") or "").strip()
                    result["changelog"] = [ln.strip("-• ") for ln in body.splitlines() if ln.strip()][:8]
                    for asset in rel.get("assets") or []:
                        aname = (asset.get("name") or "").lower()
                        aurl = asset.get("browser_download_url") or ""
                        if "patch" in aname and aname.endswith(".zip"):
                            result["patch_url"] = aurl
                            result["patch_size_str"] = format_bytes(asset.get("size") or 0) or ""
                        elif aname.endswith(".exe"):
                            result["installer_url"] = aurl
                    result["message"] = (
                        f"พบเวอร์ชันใหม่ v{tag} บน GitHub Releases!"
                        if result["has_update"]
                        else f"คุณใช้เวอร์ชันล่าสุดแล้ว (v{cur_ver})"
                    )
                else:
                    result["error"] = f"GitHub ตอบกลับสถานะ HTTP {r2.status_code}"
                    result["message"] = result["error"]
        except Exception as exc:
            result["error"] = f"ไม่สามารถเชื่อมต่อ GitHub ได้: {exc}"
            result["message"] = result["error"]

        with self._lock:
            self._last_check = dict(result)
        return result

    def _set_prog(self, **kwargs: Any) -> None:
        with self._lock:
            self._progress.update(kwargs)

    def start_patch_update(self) -> Dict[str, Any]:
        with self._lock:
            if self._progress.get("status") in ("downloading", "applying"):
                return dict(self._progress)
            last = dict(self._last_check)

        if not last or not last.get("patch_url"):
            last = self.check_for_updates()
        if not last.get("patch_url"):
            raise ValueError("ยังไม่มีไฟล์ Patch (.zip) ใน Release ล่าสุดบน GitHub")

        self._set_prog(
            status="downloading",
            progress=5.0,
            message=f"กำลังดาวน์โหลดแพตช์อัปเดต v{last.get('latest_version')}...",
            error=None,
            restart_required=False,
        )
        threading.Thread(target=self._run_patch_update, args=(last,), daemon=True).start()
        return self.get_status()["update_progress"]

    def _run_patch_update(self, check_info: Dict[str, Any]) -> None:
        patch_url = check_info["patch_url"]
        expected_sha = (check_info.get("patch_sha256") or "").strip().lower()
        target_ver = check_info.get("latest_version") or ""
        tmp_dir = DATA_DIR / "temp_downloads" / f"patch_{int(time.time())}"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        patch_zip = tmp_dir / "xt_patch.zip"

        try:
            emit_log("UPDATE", f"กำลังดาวน์โหลดอัปเดต v{target_ver} จาก GitHub Releases...")
            dl = 0
            with requests.get(patch_url, stream=True, timeout=30, headers={"User-Agent": "XT-Downloader-Updater"}) as r:
                r.raise_for_status()
                total = int(r.headers.get("Content-Length") or 0)
                with open(patch_zip, "wb") as f:
                    for chunk in r.iter_content(chunk_size=131072):
                        if chunk:
                            f.write(chunk)
                            dl += len(chunk)
                            pct = 5.0 + ((dl / total) * 60.0 if total > 0 else 25.0)
                            self._set_prog(
                                progress=round(min(68.0, pct), 1),
                                message=f"กำลังดาวน์โหลดแพตช์ ({format_bytes(dl)})...",
                            )

            # Verify SHA-256 if provided
            if expected_sha:
                self._set_prog(status="applying", progress=72.0, message="กำลังตรวจสอบ SHA-256 Checksum...")
                actual = hashlib.sha256(patch_zip.read_bytes()).hexdigest().lower()
                if actual != expected_sha:
                    raise RuntimeError("ตรวจสอบ SHA-256 ของไฟล์อัปเดตไม่ผ่าน ยกเลิกการติดตั้งเพื่อความปลอดภัย")

            # Backup existing backend/frontend/extension/version.json (NEVER touch saved_projects/addons)
            self._set_prog(status="applying", progress=80.0, message="กำลังสำรองเวอร์ชันเดิม...")
            backup_dir = DATA_DIR / "update_backup"
            if backup_dir.exists():
                shutil.rmtree(backup_dir, ignore_errors=True)
            backup_dir.mkdir(parents=True, exist_ok=True)
            for name in ("backend", "frontend", "extension", "version.json"):
                src = APP_DIR / name
                if src.is_dir():
                    shutil.copytree(src, backup_dir / name, dirs_exist_ok=True)
                elif src.is_file():
                    shutil.copy2(src, backup_dir / name)

            # Extract patch safely (prevent path traversal, never overwrite saved_projects/addons)
            self._set_prog(status="applying", progress=90.0, message="กำลังติดตั้งไฟล์อัปเดต...")
            protected_roots = {"saved_projects", "addons", "temp_downloads", ".venv"}
            with zipfile.ZipFile(patch_zip, "r") as zf:
                for member in zf.infolist():
                    rel = Path(member.filename)
                    if rel.is_absolute() or ".." in rel.parts:
                        continue
                    if rel.parts and rel.parts[0].lower() in protected_roots:
                        continue
                    dest = APP_DIR / rel
                    if member.is_dir():
                        dest.mkdir(parents=True, exist_ok=True)
                    else:
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        with zf.open(member) as src_f, open(dest, "wb") as out_f:
                            shutil.copyfileobj(src_f, out_f)

            self._set_prog(
                status="completed",
                progress=100.0,
                message=f"อัปเดตเป็น v{target_ver} สำเร็จ! กรุณารีสตาร์ทโปรแกรมเพื่อเริ่มใช้เวอร์ชันใหม่",
                restart_required=True,
            )
            emit_log("UPDATE", f"ติดตั้งแพตช์ v{target_ver} สำเร็จเรียบร้อย! (ข้อมูลและส่วนเสริมอยู่ครบ 100%)", level="ok")
        except Exception as exc:
            self._set_prog(status="error", message="อัปเดตไม่สำเร็จ", error=str(exc))
            emit_log("UPDATE", f"อัปเดตไม่สำเร็จ: {exc}", level="error")
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def update_ytdlp(self) -> Dict[str, Any]:
        """Update yt-dlp cleanly in 1 click (keeps YouTube/TikTok/IG/FB working without new EXE)."""
        before_ver = get_ytdlp_version()
        emit_log("UPDATE", f"กำลังอัปเดตตัวดึงคลิป yt-dlp (รุ่นเดิม {before_ver})...")

        if not is_frozen():
            cmd = [sys.executable, "-m", "pip", "install", "--upgrade", "yt-dlp"]
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=120,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if res.returncode != 0:
                tail = (res.stderr or res.stdout or "").strip().splitlines()[-1:] or ["pip error"]
                raise RuntimeError(f"อัปเดต yt-dlp ไม่สำเร็จ: {tail[0]}")
            # Query new version in subprocess since current process already imported yt_dlp
            v_res = subprocess.run(
                [sys.executable, "-c", "import yt_dlp; print(yt_dlp.version.__version__)"],
                capture_output=True,
                text=True,
                timeout=15,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            after_ver = v_res.stdout.strip() or before_ver
            changed = after_ver != before_ver
            msg = (
                f"อัปเดต yt-dlp สำเร็จ ({before_ver} → {after_ver}) รีสตาร์ทโปรแกรมเพื่อใช้รุ่นใหม่!"
                if changed
                else f"yt-dlp เป็นรุ่นล่าสุดอยู่แล้ว ({after_ver})"
            )
            emit_log("UPDATE", msg, level="ok")
            return {"ok": True, "before": before_ver, "after": after_ver, "updated": changed, "message": msg}

        # Frozen EXE mode: download latest yt-dlp universal wheel from PyPI directly into ADDONS_DIR/ytdlp_override
        pypi = requests.get("https://pypi.org/pypi/yt-dlp/json", timeout=15).json()
        latest_ver = str(pypi.get("info", {}).get("version") or before_ver)
        wheel_url = ""
        for u in pypi.get("urls") or []:
            if u.get("packagetype") == "bdist_wheel" and str(u.get("filename", "")).endswith(".whl"):
                wheel_url = u.get("url") or ""
                break
        if not wheel_url:
            raise RuntimeError("ไม่พบไฟล์แพ็กเกจ yt-dlp บน PyPI")

        tmp_whl = DATA_DIR / "temp_downloads" / f"ytdlp_{latest_ver}.whl"
        tmp_whl.parent.mkdir(parents=True, exist_ok=True)
        try:
            r = requests.get(wheel_url, timeout=60)
            r.raise_for_status()
            tmp_whl.write_bytes(r.content)

            override_dir = ADDONS_DIR / "ytdlp_override"
            stage_dir = DATA_DIR / "temp_downloads" / f"ytdlp_stage_{int(time.time())}"
            stage_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(tmp_whl, "r") as zf:
                zf.extractall(stage_dir)
            if override_dir.exists():
                shutil.rmtree(override_dir, ignore_errors=True)
            shutil.move(str(stage_dir), str(override_dir))
            activate_installed_addons()
        finally:
            tmp_whl.unlink(missing_ok=True)

        msg = f"อัปเดต yt-dlp สำเร็จ ({before_ver} → {latest_ver}) รีสตาร์ทโปรแกรมเพื่อเริ่มใช้รุ่นใหม่!"
        emit_log("UPDATE", msg, level="ok")
        return {"ok": True, "before": before_ver, "after": latest_ver, "updated": latest_ver != before_ver, "message": msg}


app_updater = AppUpdater()
