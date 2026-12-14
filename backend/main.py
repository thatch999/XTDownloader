import gc
import io
import json
import os
import shutil
import stat
import subprocess
import time
import zipfile
from pathlib import Path
from typing import List
from urllib.parse import quote

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.addon_manager import addon_manager
from backend.audio_editor import ALLOWED_EDITOR_EXTS, audio_editor_manager
from backend.converter import ALLOWED_VIDEO_EXTS, converter_manager
from backend.downloader import COOKIES_FILE, TEMP_DIR, download_manager, extract_media_info, format_bytes, sanitize_filename
from backend.dubber import (
    ALLOWED_DUB_EXTS,
    FONTS_DIR,
    THAI_VOICES,
    build_ass_content,
    build_srt_content,
    dubber_manager,
    fetch_lmstudio_models,
    list_thai_fonts,
    strip_cjk_for_tts,
    test_translator_connection,
)
from backend.file_downloader import file_download_manager, probe_remote_file
from backend.idm_downloader import get_download_dir, get_media_threads, idm_manager, probe_hls_manifest
from backend.torrent_manager import inspect_torrent_bytes, torrent_manager
from backend.live_log import emit_log, live_log
from backend.paths import APP_DIR, DATA_DIR
from backend.project_store import (
    delete_project,
    find_project_by_path,
    list_projects,
    load_settings,
    relink_project_video,
    save_project,
    save_settings,
)
from backend.stem_separator import ALLOWED_STEM_EXTS, detect_compute_device, stem_manager
from backend.updater import app_updater

BASE_DIR = APP_DIR
FRONTEND_DIR = APP_DIR / "frontend"
EXTENSION_DIR = APP_DIR / "extension"


def cleanup_all_temp_downloads() -> dict:
    """Delete leftover temp files/folders cleanly, returning actual freed & remaining bytes."""
    if not TEMP_DIR.exists():
        return {"freed_bytes": 0, "remaining_bytes": 0, "locked_files": []}

    gc.collect()
    before = get_temp_downloads_size()
    locked_files: list[str] = []

    # Delete files individually (bottom-up) so one locked file never blocks deleting others
    all_entries = sorted(TEMP_DIR.rglob("*"), key=lambda p: len(p.parts), reverse=True)
    for entry in all_entries:
        try:
            if entry.is_file() or entry.is_symlink():
                try:
                    entry.chmod(stat.S_IWRITE | stat.S_IREAD)
                except OSError:
                    pass
                entry.unlink(missing_ok=True)
            elif entry.is_dir():
                try:
                    entry.rmdir()
                except OSError:
                    pass
        except OSError:
            if entry.is_file():
                locked_files.append(str(entry.relative_to(TEMP_DIR)))

    after = get_temp_downloads_size()
    freed = max(0, before - after)
    return {
        "freed_bytes": freed,
        "remaining_bytes": after,
        "locked_files": locked_files,
    }


def get_temp_downloads_size() -> int:
    if not TEMP_DIR.exists():
        return 0
    total = 0
    for f in TEMP_DIR.rglob("*"):
        if f.is_file():
            try:
                total += f.stat().st_size
            except OSError:
                pass
    return total


app = FastAPI(title="XT Downloader", version="4.12.0")


@app.middleware("http")
async def add_static_no_cache_header(request, call_next):
    response = await call_next(request)
    if request.url.path in ("/", "/splash", "/extension-guide", "/download-popup") or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return response


_startup_cleanup = cleanup_all_temp_downloads()
if _startup_cleanup["freed_bytes"] > 0:
    emit_log(
        "CLEANUP",
        f"ล้างไฟล์ชั่วคราวเก่าจากรอบก่อนอัตโนมัติ: {_startup_cleanup['freed_bytes'] / (1024**2):.1f} MB",
        level="ok",
    )
emit_log("SERVER", "XT Downloader v4.12.0 พร้อมใช้งานที่ http://localhost:8000", level="ok")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def build_download_headers(filename: str) -> dict:
    ascii_fallback = "".join(c if ord(c) < 128 else "_" for c in filename)
    encoded_name = quote(filename)
    return {
        "Content-Disposition": (
            f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded_name}'
        )
    }


# ---------------------------------------------------------------------------
# 1. YouTube / X Downloader Endpoints
# ---------------------------------------------------------------------------


class InfoRequest(BaseModel):
    url: str
    allow_generic: bool = False


class DownloadRequest(BaseModel):
    url: str
    mode: str = "mp4"
    quality: str = "best"
    allow_generic: bool = False


class ExtDownloadRequest(BaseModel):
    url: str
    title: str = ""
    mode: str = "mp4"
    quality: str = "best"
    kind: str = ""  # "direct" | "hls" | "page" | ""
    referer: str = ""
    origin: str = ""
    user_agent: str = ""
    cookie_header: str = ""
    cookies: list = []
    threads: int = 36
    duration_str: str = ""


class ExtProbeHlsRequest(BaseModel):
    url: str
    referer: str = ""
    origin: str = ""
    user_agent: str = ""
    cookie_header: str = ""


@app.post("/api/info")
def api_get_info(payload: InfoRequest):
    try:
        return extract_media_info(payload.url, allow_generic=payload.allow_generic)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"เกิดข้อผิดพลาดภายในระบบ: {exc}")


@app.post("/api/download")
def api_start_download(payload: DownloadRequest):
    try:
        task_id = download_manager.start_download(
            url=payload.url,
            mode=payload.mode,
            quality=payload.quality,
            allow_generic=payload.allow_generic,
        )
        return {"task_id": task_id}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเริ่มการดาวน์โหลดได้: {exc}")


# ---------------------------------------------------------------------------
# Cookies Management (Optional for login-gated Instagram / Facebook videos)
# ---------------------------------------------------------------------------


@app.get("/api/cookies/status")
def api_cookies_status():
    exists = COOKIES_FILE.exists() and COOKIES_FILE.stat().st_size > 20
    return {"has_cookies": exists, "size": COOKIES_FILE.stat().st_size if exists else 0}


@app.post("/api/cookies/upload")
async def api_cookies_upload(file: UploadFile = File(...)):
    try:
        content = await file.read()
        if not content or len(content) < 20:
            raise HTTPException(status_code=400, detail="ไฟล์ cookies.txt ว่างเปล่าหรือไม่ถูกต้อง")
        COOKIES_FILE.parent.mkdir(parents=True, exist_ok=True)
        COOKIES_FILE.write_bytes(content)
        emit_log("COOKIES", f"บันทึกไฟล์ cookies.txt แล้ว ({len(content)} bytes)", level="ok")
        return {"ok": True, "size": len(content)}
    finally:
        await file.close()


@app.delete("/api/cookies")
def api_cookies_delete():
    if COOKIES_FILE.exists():
        COOKIES_FILE.unlink(missing_ok=True)
    emit_log("COOKIES", "ลบไฟล์ cookies.txt ออกแล้ว", level="info")
    return {"ok": True}


# ---------------------------------------------------------------------------
# XT Downloader Extension & High-Speed Queue Endpoints
# ---------------------------------------------------------------------------


class ExtHeartbeatRequest(BaseModel):
    version: str = "1.1.0"
    browser: str = ""
    user_agent: str = ""


_EXT_HEARTBEAT: dict = {"last_seen": 0.0, "version": "", "browser": "", "user_agent": ""}


def _touch_ext_heartbeat(version: str = "", browser: str = "", user_agent: str = "") -> None:
    _EXT_HEARTBEAT["last_seen"] = time.time()
    if version:
        _EXT_HEARTBEAT["version"] = version
    elif not _EXT_HEARTBEAT["version"]:
        _EXT_HEARTBEAT["version"] = "1.3.2"
    if browser:
        _EXT_HEARTBEAT["browser"] = browser.lower()
    elif user_agent:
        if "Firefox/" in user_agent:
            _EXT_HEARTBEAT["browser"] = "firefox"
        elif "Edg/" in user_agent:
            _EXT_HEARTBEAT["browser"] = "edge"
        elif "Chrome/" in user_agent:
            _EXT_HEARTBEAT["browser"] = "chrome"
    if user_agent:
        _EXT_HEARTBEAT["user_agent"] = user_agent


@app.post("/api/ext/heartbeat")
def api_ext_heartbeat(payload: ExtHeartbeatRequest):
    _touch_ext_heartbeat(
        version=payload.version or "1.3.2",
        browser=payload.browser or "",
        user_agent=payload.user_agent or "",
    )
    return {"ok": True}


@app.get("/api/ext/status")
def api_ext_status():
    last_seen = float(_EXT_HEARTBEAT.get("last_seen") or 0.0)
    age = (time.time() - last_seen) if last_seen > 0 else 999999.0
    has_active_tasks = any(
        t.get("status") in ("queued", "downloading", "processing")
        for t in idm_manager.list_tasks()
    )
    # 180s TTL covers 3 full chrome.alarms (1-min) cycles even when MV3 Event Page sleeps
    connected = (age <= 180.0) or has_active_tasks
    return {
        "connected": connected,
        "version": _EXT_HEARTBEAT.get("version") or ("1.3.2" if connected else ""),
        "browser": _EXT_HEARTBEAT.get("browser") or "",
        "age_sec": round(age, 1) if last_seen > 0 and connected else None,
    }


@app.get("/api/ext/info")
def api_ext_info():
    manifest_path = EXTENSION_DIR / "manifest.json"
    version = "1.0.0"
    name = "XT Downloader Extension"
    if manifest_path.exists():
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            version = str(data.get("version") or version)
            name = str(data.get("name") or name)
        except Exception:
            pass
    return {
        "extension_dir": str(EXTENSION_DIR),
        "exists": EXTENSION_DIR.exists() and manifest_path.exists(),
        "version": version,
        "name": name,
        "zip_filename": "XT_Downloader_Extension.zip",
    }


@app.post("/api/ext/open-ext-dir")
def api_ext_open_ext_dir():
    if not EXTENSION_DIR.exists():
        raise HTTPException(status_code=404, detail="ไม่พบโฟลเดอร์ extension ในโปรเจกต์")
    try:
        import os

        os.startfile(str(EXTENSION_DIR))
        return {"ok": True, "extension_dir": str(EXTENSION_DIR)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเปิดโฟลเดอร์ส่วนขยายได้: {exc}")


def _build_ext_package_bytes(fmt: str = "zip") -> tuple[bytes, str]:
    if not EXTENSION_DIR.exists():
        raise HTTPException(status_code=404, detail="ไม่พบโฟลเดอร์ extension สำหรับสร้างแพ็กเกจ")
    is_xpi = fmt.lower() == "xpi"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(EXTENSION_DIR.rglob("*")):
            if f.is_file() and not f.name.startswith("."):
                # Firefox .xpi requires manifest.json at archive root
                arcname = f.relative_to(EXTENSION_DIR) if is_xpi else (Path("XT_Downloader_Extension") / f.relative_to(EXTENSION_DIR))
                zf.write(f, arcname=arcname.as_posix())
    filename = "XT_Downloader_Extension.xpi" if is_xpi else "XT_Downloader_Extension.zip"
    return buf.getvalue(), filename


@app.get("/api/ext/download-zip")
def api_ext_download_zip():
    data, filename = _build_ext_package_bytes("zip")
    emit_log("XT-EXT", f"สร้างและส่งไฟล์ {filename} ({len(data) / 1024:.1f} KB)", level="ok")
    hdrs = build_download_headers(filename)
    hdrs["Content-Length"] = str(len(data))
    return Response(
        content=data,
        media_type="application/zip",
        headers=hdrs,
    )


@app.get("/api/ext/download-xpi")
def api_ext_download_xpi():
    data, filename = _build_ext_package_bytes("xpi")
    emit_log("XT-EXT", f"สร้างและส่งไฟล์ {filename} สำหรับ Firefox ({len(data) / 1024:.1f} KB)", level="ok")
    hdrs = build_download_headers(filename)
    hdrs["Content-Length"] = str(len(data))
    return Response(
        content=data,
        media_type="application/x-xpinstall",
        headers=hdrs,
    )


@app.post("/api/ext/save-package")
def api_ext_save_package(fmt: str = Query("zip"), open_folder: int = Query(1)):
    """Save Extension .zip or .xpi directly into the download folder (reliable in Desktop WebView2)."""
    data, base_filename = _build_ext_package_bytes(fmt)
    ver = ""
    try:
        m = json.loads((EXTENSION_DIR / "manifest.json").read_text(encoding="utf-8"))
        ver = str(m.get("version") or "").strip()
    except Exception:
        pass
    ext = Path(base_filename).suffix
    stem = Path(base_filename).stem
    versioned_name = f"{stem}_v{ver}{ext}" if ver else base_filename

    dest_dir = get_download_dir()
    dest_dir.mkdir(parents=True, exist_ok=True)
    out_path = dest_dir / versioned_name
    try:
        out_path.write_bytes(data)
    except PermissionError:
        # Firefox holds a file lock on currently-loaded .xpi files -> write to a fresh unique filename
        idx = 1
        while True:
            cand = dest_dir / f"{stem}_v{ver} ({idx}){ext}" if ver else dest_dir / f"{stem} ({idx}){ext}"
            if not cand.exists():
                out_path = cand
                out_path.write_bytes(data)
                break
            idx += 1

    emit_log("XT-EXT", f"บันทึกไฟล์ {out_path.name} ({len(data) / 1024:.1f} KB) ลงที่ {out_path}", level="ok")
    if open_folder:
        try:
            subprocess.Popen(["explorer", "/select,", str(out_path)])
        except Exception:
            pass
    return {
        "ok": True,
        "filename": out_path.name,
        "path": str(out_path),
        "size_kb": round(len(data) / 1024, 1),
    }


@app.post("/api/ext/probe-hls")
def api_ext_probe_hls(payload: ExtProbeHlsRequest):
    _touch_ext_heartbeat(user_agent=payload.user_agent or "")
    try:
        return probe_hls_manifest(
            url=payload.url,
            referer=payload.referer,
            origin=payload.origin,
            user_agent=payload.user_agent,
            cookie_header=payload.cookie_header,
        )
    except Exception as exc:
        return {"is_hls": False, "duration": 0.0, "duration_str": "", "variants": [], "error": str(exc)}


@app.post("/api/ext/download")
def api_ext_download(payload: ExtDownloadRequest):
    _touch_ext_heartbeat(user_agent=payload.user_agent or "")
    try:
        task_id = idm_manager.enqueue(
            url=payload.url,
            title=payload.title,
            mode=payload.mode,
            quality=payload.quality,
            kind=payload.kind,
            referer=payload.referer,
            origin=payload.origin,
            user_agent=payload.user_agent,
            cookie_header=payload.cookie_header,
            cookies=payload.cookies,
            threads=payload.threads,
            duration_str=payload.duration_str,
        )
        return {"task_id": task_id, "download_dir": str(get_download_dir())}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเริ่มงานดาวน์โหลดได้: {exc}")


class ExtSettingsRequest(BaseModel):
    media_threads: int = 8


@app.post("/api/ext/settings")
def api_ext_settings(payload: ExtSettingsRequest):
    threads = 36 if int(payload.media_threads or 8) >= 36 else 8
    save_settings({"media_threads": threads})
    emit_log("XT-EXT", f"ปรับจำนวนเธรดดาวน์โหลดสื่อเป็น {threads} เธรด", level="ok")
    return {"ok": True, "media_threads": threads}


@app.get("/api/ext/queue")
def api_ext_queue():
    return {
        "download_dir": str(get_download_dir()),
        "media_threads": get_media_threads(),
        "tasks": idm_manager.list_tasks(),
    }


@app.post("/api/ext/pause/{task_id}")
def api_ext_pause(task_id: str):
    return {"ok": idm_manager.pause_task(task_id)}


@app.post("/api/ext/resume/{task_id}")
def api_ext_resume(task_id: str):
    return {"ok": idm_manager.resume_task(task_id)}


@app.post("/api/ext/restart/{task_id}")
def api_ext_restart(task_id: str):
    return {"ok": idm_manager.restart_task(task_id)}


@app.post("/api/ext/cancel/{task_id}")
def api_ext_cancel(task_id: str):
    ok = idm_manager.cancel_task(task_id)
    return {"ok": ok}


@app.post("/api/ext/open-file/{task_id}")
def api_ext_open_file(task_id: str):
    task = idm_manager.get_task(task_id)
    if not task or not task.get("output_path"):
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์ที่ดาวน์โหลดเสร็จแล้ว")
    fp = Path(task["output_path"])
    if not fp.exists():
        raise HTTPException(status_code=404, detail="ไฟล์ถูกย้ายหรือลบไปแล้ว")
    try:
        subprocess.Popen(["explorer", "/select,", str(fp)])
        return {"ok": True}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเปิดโฟลเดอร์ได้: {exc}")


@app.post("/api/ext/clear")
def api_ext_clear():
    removed = idm_manager.clear_finished()
    return {"removed": removed}


@app.post("/api/ext/pick-dir")
def api_ext_pick_dir():
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selected = filedialog.askdirectory(
            title="เลือกโฟลเดอร์ปลายทางสำหรับบันทึกไฟล์จาก XT Downloader Extension",
            initialdir=str(get_download_dir()),
        )
        root.destroy()
        if not selected:
            return {"cancelled": True, "download_dir": str(get_download_dir())}
        save_settings({"download_dir": selected})
        emit_log("XT-EXT", f"เปลี่ยนโฟลเดอร์บันทึกไฟล์เป็น: {selected}", level="ok")
        return {"cancelled": False, "download_dir": selected}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเปิดหน้าต่างเลือกโฟลเดอร์ได้: {exc}")


@app.post("/api/ext/open-dir")
def api_ext_open_dir():
    d = get_download_dir()
    try:
        import os

        os.startfile(str(d))
        return {"ok": True, "download_dir": str(d)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเปิดโฟลเดอร์ได้: {exc}")


@app.get("/api/progress/{task_id}")
def api_get_progress(task_id: str):
    task = download_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="ไม่พบงานดาวน์โหลดนี้")
    return {
        "task_id": task["task_id"],
        "status": task["status"],
        "progress": task["progress"],
        "speed": task["speed"],
        "eta": task["eta"],
        "message": task["message"],
        "filename": task["filename"],
        "error": task["error"],
    }


@app.get("/api/file/{task_id}")
def api_download_file(task_id: str, background_tasks: BackgroundTasks):
    task = download_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์หรือไฟล์ถูกลบไปแล้ว")
    if task["status"] != "completed" or not task.get("filepath"):
        raise HTTPException(status_code=400, detail="ไฟล์ยังไม่พร้อมสำหรับดาวน์โหลด")

    file_path = Path(task["filepath"])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์บนเครื่องเซิร์ฟเวอร์")

    filename = task.get("filename") or file_path.name
    media_type = "audio/mpeg" if file_path.suffix.lower() == ".mp3" else "video/mp4"

    background_tasks.add_task(download_manager.cleanup_task, task_id)
    return FileResponse(
        path=str(file_path),
        media_type=media_type,
        headers=build_download_headers(filename),
    )


# ---------------------------------------------------------------------------
# 2. AI Stem Separation Endpoints (Demucs v4)
# ---------------------------------------------------------------------------


@app.get("/api/stems/device")
def api_stems_device():
    device, label = detect_compute_device()
    return {"device": device, "label": label}


@app.post("/api/stems/separate")
async def api_stems_separate(
    file: UploadFile = File(...),
    model_mode: str = Form("htdemucs_6s"),
    output_format: str = Form("wav"),
):
    original_name = file.filename or "audio.mp3"
    ext = Path(original_name).suffix.lower()
    if ext not in ALLOWED_STEM_EXTS:
        raise HTTPException(
            status_code=400,
            detail="ไม่รองรับไฟล์นามสกุลนี้ (รองรับ mp3, wav, flac, m4a, ogg, aac, mp4)",
        )

    task_id, task_dir = stem_manager.create_task_dir()
    upload_path = task_dir / f"upload{ext}"
    try:
        with open(upload_path, "wb") as out_f:
            shutil.copyfileobj(file.file, out_f)
    except Exception as exc:
        shutil.rmtree(task_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"อัปโหลดไฟล์ไม่สำเร็จ: {exc}")
    finally:
        await file.close()

    stem_manager.start_separation(
        task_id=task_id,
        task_dir=task_dir,
        input_path=upload_path,
        original_name=original_name,
        model_mode=model_mode,
        output_format=output_format,
    )
    return {"task_id": task_id}


@app.get("/api/stems/progress/{task_id}")
def api_stems_progress(task_id: str):
    task = stem_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="ไม่พบงานถอดเสียงนี้")
    return {
        "task_id": task["task_id"],
        "status": task["status"],
        "progress": task["progress"],
        "device": task["device"],
        "message": task["message"],
        "stems": task["stems"],
        "error": task["error"],
    }


@app.get("/api/stems/audio/{task_id}/{stem_name}")
def api_stems_audio(
    task_id: str,
    stem_name: str,
    download: int = Query(0),
):
    task = stem_manager.get_task(task_id)
    if not task or task["status"] != "completed":
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์แทร็กเสียงหรือยังไม่พร้อมใช้งาน")

    meta = task.get("stem_files", {}).get(stem_name)
    if not meta:
        raise HTTPException(status_code=404, detail="ไม่พบแทร็กเสียงที่ระบุ")

    file_path = Path(meta["filepath"])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์บนเครื่องเซิร์ฟเวอร์")

    media_type = "audio/mpeg" if file_path.suffix.lower() == ".mp3" else "audio/wav"
    headers = build_download_headers(meta["filename"]) if download else None
    return FileResponse(path=str(file_path), media_type=media_type, headers=headers)


@app.get("/api/stems/zip/{task_id}")
def api_stems_zip(task_id: str):
    task = stem_manager.get_task(task_id)
    if not task or task["status"] != "completed" or not task.get("zip_path"):
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์ ZIP หรือยังไม่พร้อมใช้งาน")

    zip_path = Path(task["zip_path"])
    if not zip_path.exists():
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์ ZIP บนเครื่องเซิร์ฟเวอร์")

    zip_name = sanitize_filename(f"{task.get('base_title', 'stems')}_stems", "zip")
    return FileResponse(
        path=str(zip_path),
        media_type="application/zip",
        headers=build_download_headers(zip_name),
    )


# ---------------------------------------------------------------------------
# 3. Video to MP3 Converter Endpoints
# ---------------------------------------------------------------------------


@app.post("/api/convert/mp3")
async def api_convert_mp3(
    file: UploadFile = File(...),
    bitrate: str = Form("192"),
):
    original_name = file.filename or "video.mp4"
    ext = Path(original_name).suffix.lower()
    if ext not in ALLOWED_VIDEO_EXTS:
        raise HTTPException(
            status_code=400,
            detail="ไม่รองรับไฟล์วิดีโอนามสกุลนี้ (รองรับ mp4, mkv, mov, avi, webm, flv, wmv, m4v)",
        )

    task_id, task_dir = converter_manager.create_task_dir()
    upload_path = task_dir / f"upload{ext}"
    try:
        with open(upload_path, "wb") as out_f:
            shutil.copyfileobj(file.file, out_f)
    except Exception as exc:
        shutil.rmtree(task_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"อัปโหลดไฟล์ไม่สำเร็จ: {exc}")
    finally:
        await file.close()

    converter_manager.start_convert(
        task_id=task_id,
        task_dir=task_dir,
        input_path=upload_path,
        original_name=original_name,
        bitrate=bitrate,
    )
    return {"task_id": task_id}


@app.get("/api/convert/progress/{task_id}")
def api_convert_progress(task_id: str):
    task = converter_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="ไม่พบงานแปลงไฟล์นี้")
    return {
        "task_id": task["task_id"],
        "status": task["status"],
        "progress": task["progress"],
        "message": task["message"],
        "filename": task["filename"],
        "error": task["error"],
    }


@app.get("/api/convert/file/{task_id}")
def api_convert_file(
    task_id: str,
    background_tasks: BackgroundTasks,
    preview: int = Query(0),
):
    task = converter_manager.get_task(task_id)
    if not task or task["status"] != "completed" or not task.get("filepath"):
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์ MP3 หรือยังไม่พร้อมใช้งาน")

    file_path = Path(task["filepath"])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์บนเครื่องเซิร์ฟเวอร์")

    if preview:
        return FileResponse(path=str(file_path), media_type="audio/mpeg")

    filename = task.get("filename") or "converted.mp3"
    return FileResponse(
        path=str(file_path),
        media_type="audio/mpeg",
        headers=build_download_headers(filename),
    )


# ---------------------------------------------------------------------------
# 4. Audio Editor Endpoints
# ---------------------------------------------------------------------------


@app.post("/api/editor/process")
async def api_editor_process(
    file: UploadFile = File(...),
    extra_files: List[UploadFile] = File(default=[]),
    options: str = Form("{}"),
):
    original_name = file.filename or "audio.mp3"
    ext = Path(original_name).suffix.lower()
    if ext not in ALLOWED_EDITOR_EXTS:
        raise HTTPException(
            status_code=400,
            detail="ไม่รองรับไฟล์นามสกุลนี้ (รองรับ mp3, wav, flac, m4a, ogg, aac, mp4)",
        )

    try:
        opts = json.loads(options) if options else {}
        if not isinstance(opts, dict):
            opts = {}
    except Exception:
        raise HTTPException(status_code=400, detail="รูปแบบพารามิเตอร์ options ไม่ถูกต้อง")

    task_id, task_dir = audio_editor_manager.create_task_dir()
    main_path = task_dir / f"main{ext}"
    extra_paths: List[Path] = []

    try:
        with open(main_path, "wb") as out_f:
            shutil.copyfileobj(file.file, out_f)
        await file.close()

        for idx, ef in enumerate(extra_files):
            if not ef or not ef.filename:
                continue
            e_ext = Path(ef.filename).suffix.lower()
            if e_ext not in ALLOWED_EDITOR_EXTS:
                raise HTTPException(
                    status_code=400,
                    detail=f"ไฟล์ต่อท้าย {ef.filename} เป็นนามสกุลที่ไม่รองรับ",
                )
            ep = task_dir / f"extra_{idx}{e_ext}"
            with open(ep, "wb") as out_ef:
                shutil.copyfileobj(ef.file, out_ef)
            await ef.close()
            extra_paths.append(ep)
    except HTTPException:
        shutil.rmtree(task_dir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(task_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"อัปโหลดไฟล์ไม่สำเร็จ: {exc}")

    audio_editor_manager.start_process(
        task_id=task_id,
        task_dir=task_dir,
        main_path=main_path,
        extra_paths=extra_paths,
        original_name=original_name,
        options=opts,
    )
    return {"task_id": task_id}


@app.get("/api/editor/progress/{task_id}")
def api_editor_progress(task_id: str):
    task = audio_editor_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="ไม่พบงานตัดต่อเสียงนี้")
    return {
        "task_id": task["task_id"],
        "status": task["status"],
        "progress": task["progress"],
        "message": task["message"],
        "filename": task["filename"],
        "format": task["format"],
        "error": task["error"],
    }


@app.get("/api/editor/file/{task_id}")
def api_editor_file(
    task_id: str,
    background_tasks: BackgroundTasks,
    preview: int = Query(0),
):
    task = audio_editor_manager.get_task(task_id)
    if not task or task["status"] != "completed" or not task.get("filepath"):
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์ผลลัพธ์หรือยังไม่พร้อมใช้งาน")

    file_path = Path(task["filepath"])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์บนเครื่องเซิร์ฟเวอร์")

    media_type = "audio/wav" if file_path.suffix.lower() == ".wav" else "audio/mpeg"
    if preview:
        return FileResponse(path=str(file_path), media_type=media_type)

    filename = task.get("filename") or file_path.name
    return FileResponse(
        path=str(file_path),
        media_type=media_type,
        headers=build_download_headers(filename),
    )


# ---------------------------------------------------------------------------
# 5. AI Movie Thai Dubbing & Subtitle Studio Endpoints
# ---------------------------------------------------------------------------


class SubtitleExportRequest(BaseModel):
    format: str = "srt"  # "srt" or "ass"
    segments: list
    style: dict = {}


class DubRenderRequest(BaseModel):
    segments: list
    style: dict = {}
    options: dict = {}


class LocalTranscribeRequest(BaseModel):
    file_path: str
    source_lang: str = "auto"
    whisper_model: str = "medium"
    use_vad: bool = True
    isolate_vocals: bool = False
    translator: dict = {}


class RetranslateRequest(BaseModel):
    segments: list
    translator: dict = {}


class PreviewLineRequest(BaseModel):
    text: str
    voice: str = "th-TH-NiwatNeural"


class SettingsSaveRequest(BaseModel):
    active_provider: str = "google"
    prompt_preset: str = "natural"
    custom_prompt: str = ""
    providers: dict = {}


class LmStudioModelsRequest(BaseModel):
    base_url: str = "http://localhost:1234/v1"


class TestTranslatorRequest(BaseModel):
    translator: dict = {}


class ProjectSaveRequest(BaseModel):
    segments: list = []
    style: dict = {}
    sub_offset: float = 0.0
    dub_options: dict = {}


class ProjectMatchRequest(BaseModel):
    file_path: str


@app.get("/api/settings")
def api_get_settings():
    return load_settings()


@app.post("/api/settings")
def api_save_settings(payload: SettingsSaveRequest):
    saved = save_settings(payload.model_dump())
    emit_log("SETTINGS", f"บันทึกการตั้งค่า API ถาวรแล้ว (ค่ายที่เลือก: {saved.get('active_provider')})", level="ok")
    return saved


@app.post("/api/dub/lmstudio-models")
def api_dub_lmstudio_models(payload: LmStudioModelsRequest):
    try:
        models = fetch_lmstudio_models(payload.base_url)
        emit_log("LMSTUDIO", f"พบโมเดลใน LM Studio จำนวน {len(models)} รายการ", level="ok")
        return {"models": models}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/dub/test-translator")
def api_dub_test_translator(payload: TestTranslatorRequest):
    try:
        res = test_translator_connection(payload.translator)
        emit_log("TRANSLATE", f"ทดสอบ API ผ่าน! ตัวอย่างแปล: {res.get('sample')}", level="ok")
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        emit_log("TRANSLATE", f"ทดสอบ API ไม่ผ่าน: {exc}", level="error")
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/dub/projects")
def api_dub_list_projects():
    return {"projects": list_projects()}


@app.post("/api/dub/projects/match")
def api_dub_match_project(payload: ProjectMatchRequest):
    found = find_project_by_path(payload.file_path)
    return {"match": found}


@app.post("/api/dub/projects/{task_id}/save")
def api_dub_save_project(task_id: str, payload: ProjectSaveRequest):
    task = dubber_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="ไม่พบงานที่เปิดอยู่")
    rec = save_project(
        project_id=task.get("project_id"),
        base_title=task.get("base_title") or "movie",
        video_path=str(task.get("video_path") or ""),
        is_local=bool(task.get("is_local", False)),
        video_width=int(task.get("video_width") or 1280),
        video_height=int(task.get("video_height") or 720),
        duration=float(task.get("duration") or 0.0),
        detected_lang=str(task.get("detected_lang") or "auto"),
        segments=payload.segments,
        sub_style=payload.style,
        sub_offset=payload.sub_offset,
        dub_options=payload.dub_options,
        thai_audio_src=task.get("thai_audio_path"),
    )
    emit_log("SAVE", f"บันทึกเซฟโปรเจกต์แล้ว: {rec['base_title']} ({rec['segment_count']} ประโยค)", level="ok")
    return {"project": rec}


@app.post("/api/dub/projects/{project_id}/load")
def api_dub_load_project(project_id: str):
    try:
        return dubber_manager.load_saved_project(project_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"โหลดเซฟไม่สำเร็จ: {exc}")


@app.post("/api/dub/projects/{project_id}/relink")
def api_dub_relink_project(project_id: str):
    """Pick a new local movie file path and link it to an existing saved project."""
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selected = filedialog.askopenfilename(
            title="เลือกไฟล์หนังต้นฉบับเพื่อเชื่อมกับเซฟนี้",
            filetypes=[
                ("Video Files", "*.mp4 *.mkv *.mov *.avi *.webm *.flv *.wmv *.m4v"),
                ("All Files", "*.*"),
            ],
        )
        root.destroy()
        if not selected:
            return {"cancelled": True}
        rec = relink_project_video(project_id, selected)
        if not rec:
            raise HTTPException(status_code=404, detail="ไม่พบโปรเจกต์เซฟนี้")
        emit_log("SAVE", f"เชื่อมไฟล์หนังใหม่เข้ากับเซฟแล้ว: {Path(selected).name}", level="ok")
        return {"cancelled": False, "project": rec}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"เชื่อมไฟล์หนังไม่สำเร็จ: {exc}")


@app.delete("/api/dub/projects/{project_id}")
def api_dub_delete_project(project_id: str):
    ok = delete_project(project_id)
    if not ok:
        raise HTTPException(status_code=404, detail="ไม่พบโปรเจกต์ที่ต้องการลบ")
    emit_log("SAVE", f"ลบโปรเจกต์เซฟ [{project_id}] เรียบร้อย", level="info")
    return {"ok": True}


@app.get("/api/dub/meta")
def api_dub_meta():
    return {
        "fonts": list_thai_fonts(),
        "voices": THAI_VOICES,
    }


@app.post("/api/dub/pick-file")
def api_dub_pick_file():
    """Open native Windows file dialog so large 6GB+ movies can be selected in 0 seconds without HTTP upload."""
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selected = filedialog.askopenfilename(
            title="เลือกไฟล์หนังสำหรับพากย์ไทย & ซับไทย AI",
            filetypes=[
                ("Video Files", "*.mp4 *.mkv *.mov *.avi *.webm *.flv *.wmv *.m4v"),
                ("All Files", "*.*"),
            ],
        )
        root.destroy()
        if not selected:
            return {"cancelled": True}
        p = Path(selected)
        size_bytes = p.stat().st_size if p.exists() else 0
        emit_log("DUB", f"เลือกไฟล์จากเครื่องโดยตรง: {p.name} ({size_bytes / (1024**3):.2f} GB)", level="ok")
        return {
            "cancelled": False,
            "file_path": str(p),
            "name": p.name,
            "size": size_bytes,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเปิดหน้าต่างเลือกไฟล์ได้: {exc}")


@app.post("/api/dub/transcribe-local")
def api_dub_transcribe_local(payload: LocalTranscribeRequest):
    p = Path(payload.file_path.strip().strip('"'))
    if not p.exists() or not p.is_file():
        raise HTTPException(status_code=400, detail="ไม่พบไฟล์วิดีโอตามพาธที่ระบุ")
    ext = p.suffix.lower()
    if ext not in ALLOWED_DUB_EXTS:
        raise HTTPException(
            status_code=400,
            detail="ไม่รองรับไฟล์วิดีโอนามสกุลนี้ (รองรับ mp4, mkv, mov, avi, webm, m4v)",
        )
    task_id, task_dir = dubber_manager.create_task_dir()
    dubber_manager.start_transcribe(
        task_id=task_id,
        task_dir=task_dir,
        video_path=p,
        original_name=p.name,
        source_lang=payload.source_lang,
        whisper_model=payload.whisper_model,
        use_vad=payload.use_vad,
        isolate_vocals=payload.isolate_vocals,
        is_local=True,
        translator_cfg=payload.translator,
    )
    return {"task_id": task_id}


@app.post("/api/dub/retranslate/{task_id}")
def api_dub_retranslate(task_id: str, payload: RetranslateRequest):
    try:
        dubber_manager.start_retranslate(task_id, payload.segments, payload.translator)
        return {"task_id": task_id}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเริ่มแปลใหม่ได้: {exc}")


@app.post("/api/dub/preview-line")
async def api_dub_preview_line(payload: PreviewLineRequest):
    """Synthesize a single Thai sentence via edge-tts for instant audition in the browser."""
    txt = strip_cjk_for_tts(payload.text or "")
    if not txt:
        raise HTTPException(status_code=400, detail="ข้อความไม่มีคำภาษาไทย (ยังมีอักษรญี่ปุ่น/จีน กรุณาแปลก่อนฟัง)")
    try:
        import edge_tts

        comm = edge_tts.Communicate(txt[:300], payload.voice or "th-TH-NiwatNeural")
        chunks = []
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                chunks.append(chunk["data"])
        if not chunks:
            raise RuntimeError("ไม่ได้รับข้อมูลเสียงจาก Edge-TTS")
        return Response(content=b"".join(chunks), media_type="audio/mpeg")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"สร้างเสียงพรีวิวไม่สำเร็จ: {exc}")


@app.post("/api/dub/transcribe")
async def api_dub_transcribe(
    file: UploadFile = File(...),
    source_lang: str = Form("auto"),
    whisper_model: str = Form("medium"),
    use_vad: bool = Form(True),
    isolate_vocals: bool = Form(False),
    translator: str = Form("{}"),
):
    original_name = file.filename or "movie.mp4"
    ext = Path(original_name).suffix.lower()
    if ext not in ALLOWED_DUB_EXTS:
        raise HTTPException(
            status_code=400,
            detail="ไม่รองรับไฟล์วิดีโอนามสกุลนี้ (รองรับ mp4, mkv, mov, avi, webm, m4v)",
        )

    try:
        tr_cfg = json.loads(translator) if translator else {}
    except Exception:
        tr_cfg = {}

    task_id, task_dir = dubber_manager.create_task_dir()
    video_path = task_dir / f"source{ext}"
    try:
        with open(video_path, "wb") as out_f:
            shutil.copyfileobj(file.file, out_f)
    except Exception as exc:
        shutil.rmtree(task_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"อัปโหลดไฟล์หนังไม่สำเร็จ: {exc}")
    finally:
        await file.close()

    dubber_manager.start_transcribe(
        task_id=task_id,
        task_dir=task_dir,
        video_path=video_path,
        original_name=original_name,
        source_lang=source_lang,
        whisper_model=whisper_model,
        use_vad=use_vad,
        isolate_vocals=isolate_vocals,
        is_local=False,
        translator_cfg=tr_cfg,
    )
    return {"task_id": task_id}


@app.get("/api/dub/progress/{task_id}")
def api_dub_progress(task_id: str):
    task = dubber_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="ไม่พบงานพากย์ไทยนี้")
    return {
        "task_id": task["task_id"],
        "project_id": task.get("project_id"),
        "phase": task["phase"],
        "status": task["status"],
        "progress": task["progress"],
        "device": task["device"],
        "message": task["message"],
        "video_width": task["video_width"],
        "video_height": task["video_height"],
        "duration": task["duration"],
        "detected_lang": task["detected_lang"],
        "is_local": task.get("is_local", False),
        "has_thai_audio": bool(task.get("thai_audio_path") and Path(task["thai_audio_path"]).exists()),
        "segments": task["segments"] if task["status"] in ("transcribed", "completed") else [],
        "output_filename": task["output_filename"],
        "saved_local_path": task.get("saved_local_path"),
        "error": task["error"],
    }


@app.get("/api/dub/audio/{task_id}")
def api_dub_audio(task_id: str, download: int = Query(0)):
    """Stream or download the mixed Thai dubbing audio track (.m4a) for live browser toggle."""
    task = dubber_manager.get_task(task_id)
    if not task or not task.get("thai_audio_path"):
        raise HTTPException(status_code=404, detail="ยังไม่ได้สร้างแทร็กเสียงพากย์ไทย")
    ap = Path(task["thai_audio_path"])
    if not ap.exists():
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์เสียงพากย์ไทย")
    fname = sanitize_filename(f"{task.get('base_title', 'movie')}_TH_Dub", "m4a")
    headers = build_download_headers(fname) if download else None
    return FileResponse(path=str(ap), media_type="audio/mp4", headers=headers)


@app.get("/api/dub/video/{task_id}")
def api_dub_video(task_id: str):
    task = dubber_manager.get_task(task_id)
    if not task or not task.get("video_path"):
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์วิดีโอต้นฉบับ")
    vp = Path(task["video_path"])
    if not vp.exists():
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์วิดีโอบนเครื่องเซิร์ฟเวอร์")
    return FileResponse(path=str(vp))


@app.post("/api/dub/subtitles/{task_id}")
def api_dub_subtitles(task_id: str, payload: SubtitleExportRequest):
    task = dubber_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="ไม่พบงานนี้")
    fmt = "ass" if payload.format.lower() == "ass" else "srt"
    base_title = task.get("base_title") or "movie"
    filename = sanitize_filename(f"{base_title}_TH", fmt)

    if fmt == "ass":
        content = build_ass_content(
            payload.segments,
            payload.style,
            int(task.get("video_width") or 1280),
            int(task.get("video_height") or 720),
        )
    else:
        content = build_srt_content(payload.segments)

    return Response(
        content=content.encode("utf-8"),
        media_type="text/plain; charset=utf-8",
        headers=build_download_headers(filename),
    )


@app.post("/api/dub/render/{task_id}")
def api_dub_render(task_id: str, payload: DubRenderRequest):
    try:
        dubber_manager.start_render(
            task_id=task_id,
            segments=payload.segments,
            sub_style=payload.style,
            render_opts=payload.options,
        )
        return {"task_id": task_id}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเริ่มสร้างไฟล์หนังได้: {exc}")


@app.get("/api/dub/output/{task_id}")
def api_dub_output(task_id: str):
    task = dubber_manager.get_task(task_id)
    if not task or task["status"] != "completed" or not task.get("output_path"):
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์หนังผลลัพธ์หรือยังไม่พร้อมใช้งาน")
    fp = Path(task["output_path"])
    if not fp.exists():
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์ผลลัพธ์บนเครื่องเซิร์ฟเวอร์")
    filename = task.get("output_filename") or fp.name
    media_type = "video/x-matroska" if fp.suffix.lower() == ".mkv" else "video/mp4"
    return FileResponse(
        path=str(fp),
        media_type=media_type,
        headers=build_download_headers(filename),
    )


# ---------------------------------------------------------------------------
# Live CMD Log Stream Endpoints (SSE)
# ---------------------------------------------------------------------------


@app.get("/api/logs/stream")
async def api_logs_stream(last_seq: int = Query(0)):
    return StreamingResponse(
        live_log.stream(last_seq),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/logs/clear")
def api_logs_clear():
    live_log.clear()
    emit_log("SERVER", "ล้างหน้าต่าง Log แล้ว", level="info")
    return {"ok": True}


@app.get("/api/temp/size")
def api_temp_size():
    sz = get_temp_downloads_size()
    return {"bytes": sz, "mb": round(sz / (1024 * 1024), 1)}


@app.post("/api/temp/cleanup")
def api_temp_cleanup():
    res = cleanup_all_temp_downloads()
    freed_mb = round(res["freed_bytes"] / (1024 * 1024), 1)
    rem_mb = round(res["remaining_bytes"] / (1024 * 1024), 1)
    if res["locked_files"]:
        emit_log(
            "CLEANUP",
            f"ล้างแคชคืนพื้นที่ {freed_mb} MB — แต่ยังมีไฟล์ที่ถูกงานดาวน์โหลดใช้งานอยู่ {rem_mb} MB ({', '.join(res['locked_files'][:3])}) หากเป็นงานเก่าที่ค้างให้ปิด/เปิด start.bat ใหม่ 1 ครั้ง",
            level="warn",
        )
    else:
        emit_log("CLEANUP", f"ล้างไฟล์ชั่วคราวทั้งหมดเรียบร้อย (คืนพื้นที่ {freed_mb} MB)", level="ok")
    return {
        "freed_bytes": res["freed_bytes"],
        "freed_mb": freed_mb,
        "remaining_bytes": res["remaining_bytes"],
        "remaining_mb": rem_mb,
        "locked_count": len(res["locked_files"]),
    }


# ---------------------------------------------------------------------------
# Modular Add-on Manager & Auto-Updater Endpoints (GitHub: thatch999/XTDownloader)
# ---------------------------------------------------------------------------


@app.get("/api/addons")
def api_addons_list():
    return addon_manager.list_addons()


@app.post("/api/addons/install/{addon_id}")
def api_addons_install(addon_id: str):
    try:
        return addon_manager.start_install(addon_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเริ่มติดตั้งส่วนเสริมได้: {exc}")


@app.get("/api/addons/progress/{addon_id}")
def api_addons_progress(addon_id: str):
    return addon_manager.get_progress(addon_id)


@app.post("/api/addons/cancel/{addon_id}")
def api_addons_cancel(addon_id: str):
    return {"ok": addon_manager.cancel_install(addon_id)}


@app.delete("/api/addons/{addon_id}")
def api_addons_uninstall(addon_id: str):
    return addon_manager.uninstall(addon_id)


@app.get("/api/update/status")
def api_update_status():
    return app_updater.get_status()


@app.post("/api/update/check")
def api_update_check():
    addon_manager.fetch_remote_manifest(force=True)
    return app_updater.check_for_updates()


@app.post("/api/update/apply")
def api_update_apply():
    try:
        return app_updater.start_patch_update()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเริ่มอัปเดตได้: {exc}")


@app.get("/api/update/progress")
def api_update_progress():
    return app_updater.get_status()["update_progress"]


@app.post("/api/update/ytdlp")
def api_update_ytdlp():
    try:
        return app_updater.update_ytdlp()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


DESKTOP_SHOW_CALLBACK = None
DESKTOP_OPEN_POPUP_CALLBACK = None


def _dispatch_open_popup(source: str, task_id: str, title: str = "", force: bool = False) -> bool:
    cb = DESKTOP_OPEN_POPUP_CALLBACK
    if callable(cb):
        try:
            cb(source, task_id, title, force)
            return True
        except TypeError:
            try:
                cb(source, task_id, title)
                return True
            except Exception:
                pass
        except Exception:
            pass
    return False


file_download_manager.on_task_started = lambda src, tid, ttl: _dispatch_open_popup(src, tid, ttl, False)
idm_manager.on_task_started = lambda src, tid, ttl: _dispatch_open_popup(src, tid, ttl, False)


# ---------------------------------------------------------------------------
# Universal File Download Manager Endpoints (Up to 36 Threads — IDM Class)
# ---------------------------------------------------------------------------


class FileDmSettingsRequest(BaseModel):
    intercept_enabled: bool | None = None
    default_threads: int | None = None
    save_dir: str | None = None


class FileDmProbeRequest(BaseModel):
    url: str
    suggested_filename: str = ""
    referer: str = ""
    user_agent: str = ""
    cookie_header: str = ""


class FileDmInterceptRequest(BaseModel):
    url: str
    suggested_filename: str = ""
    referer: str = ""
    user_agent: str = ""
    cookie_header: str = ""
    file_size_hint: int = 0
    force: bool = False


class FileDmStartRequest(BaseModel):
    url: str = ""
    filename: str = ""
    save_dir: str = ""
    threads: int = 36
    start_now: bool = True
    pending_id: str = ""
    total_bytes: int = 0
    resume_capable: bool = True
    referer: str = ""
    user_agent: str = ""
    cookie_header: str = ""


@app.get("/api/filedm/settings")
def api_filedm_get_settings():
    return file_download_manager.get_settings()


@app.post("/api/filedm/settings")
def api_filedm_update_settings(payload: FileDmSettingsRequest):
    return file_download_manager.update_settings(
        intercept_enabled=payload.intercept_enabled,
        default_threads=payload.default_threads,
        save_dir=payload.save_dir,
    )


@app.post("/api/filedm/probe")
def api_filedm_probe(payload: FileDmProbeRequest):
    try:
        return probe_remote_file(
            url=payload.url,
            referer=payload.referer,
            user_agent=payload.user_agent,
            cookie_header=payload.cookie_header,
            suggested_filename=payload.suggested_filename,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถตรวจสอบไฟล์ได้: {exc}")


@app.post("/api/filedm/intercept")
def api_filedm_intercept(payload: FileDmInterceptRequest):
    settings = file_download_manager.get_settings()
    if not payload.force and not settings.get("intercept_enabled", True):
        return {"intercepted": False, "reason": "disabled"}

    pending = file_download_manager.create_pending_intercept(
        url=payload.url,
        suggested_filename=payload.suggested_filename,
        referer=payload.referer,
        user_agent=payload.user_agent,
        cookie_header=payload.cookie_header,
        file_size_hint=payload.file_size_hint,
    )

    desktop_shown = False
    if callable(DESKTOP_SHOW_CALLBACK):
        try:
            DESKTOP_SHOW_CALLBACK("", "filedm", pending["pending_id"])
            desktop_shown = True
        except TypeError:
            try:
                DESKTOP_SHOW_CALLBACK()
                desktop_shown = True
            except Exception:
                pass
        except Exception:
            pass

    return {"intercepted": True, "pending": pending, "desktop_shown": desktop_shown}


@app.get("/api/filedm/pending")
def api_filedm_list_pending():
    return {"items": file_download_manager.list_pending()}


@app.get("/api/filedm/pending/{pending_id}")
def api_filedm_get_pending(pending_id: str):
    item = file_download_manager.get_pending(pending_id)
    if not item:
        raise HTTPException(status_code=404, detail="ไม่พบรายการรอการยืนยันนี้")
    return item


@app.delete("/api/filedm/pending/{pending_id}")
def api_filedm_discard_pending(pending_id: str):
    removed = file_download_manager.pop_pending_raw(pending_id) is not None
    return {"ok": removed}


@app.post("/api/filedm/start")
def api_filedm_start(payload: FileDmStartRequest):
    try:
        task_id = file_download_manager.enqueue(
            url=payload.url,
            filename=payload.filename,
            save_dir=payload.save_dir,
            threads=payload.threads,
            referer=payload.referer,
            user_agent=payload.user_agent,
            cookie_header=payload.cookie_header,
            start_now=payload.start_now,
            total_bytes=payload.total_bytes,
            resume_capable=payload.resume_capable,
            pending_id=payload.pending_id,
        )
        return {"ok": True, "task_id": task_id}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเริ่มดาวน์โหลดไฟล์ได้: {exc}")


@app.get("/api/filedm/queue")
def api_filedm_queue(category: str = Query("all")):
    return {
        "settings": file_download_manager.get_settings(),
        "tasks": file_download_manager.list_tasks(category=category),
        "pending": file_download_manager.list_pending(),
    }


@app.post("/api/filedm/pause/{task_id}")
def api_filedm_pause(task_id: str):
    return {"ok": file_download_manager.pause_task(task_id)}


@app.post("/api/filedm/resume/{task_id}")
def api_filedm_resume(task_id: str):
    return {"ok": file_download_manager.resume_task(task_id)}


@app.post("/api/filedm/restart/{task_id}")
def api_filedm_restart(task_id: str):
    return {"ok": file_download_manager.restart_task(task_id)}


@app.post("/api/filedm/cancel/{task_id}")
def api_filedm_cancel(task_id: str):
    return {"ok": file_download_manager.cancel_task(task_id)}


@app.delete("/api/filedm/task/{task_id}")
def api_filedm_delete(task_id: str):
    return {"ok": file_download_manager.delete_task(task_id)}


@app.post("/api/filedm/clear")
def api_filedm_clear():
    return {"removed": file_download_manager.clear_finished()}


@app.post("/api/filedm/pick-dir")
def api_filedm_pick_dir(initial_dir: str = Query(""), save_default: int = Query(0)):
    try:
        import tkinter as tk
        from tkinter import filedialog

        start_dir = initial_dir if (initial_dir and Path(initial_dir).exists()) else file_download_manager.get_settings()["save_dir"]
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selected = filedialog.askdirectory(
            title="เลือกโฟลเดอร์ปลายทางสำหรับบันทึกไฟล์ — XT Downloader",
            initialdir=start_dir,
        )
        root.destroy()
        if not selected:
            return {"cancelled": True, "save_dir": start_dir}
        if save_default:
            file_download_manager.update_settings(save_dir=selected)
        return {"cancelled": False, "save_dir": selected}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเปิดหน้าต่างเลือกโฟลเดอร์ได้: {exc}")


@app.post("/api/filedm/open-file/{task_id}")
def api_filedm_open_file(task_id: str, reveal: int = Query(1)):
    task = file_download_manager.get_task(task_id)
    if not task or not task.get("output_path"):
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์ที่ดาวน์โหลดเสร็จแล้ว")
    fp = Path(task["output_path"])
    if not fp.exists():
        raise HTTPException(status_code=404, detail="ไฟล์ถูกย้ายหรือลบไปแล้ว")
    try:
        if reveal:
            subprocess.Popen(["explorer", "/select,", str(fp)])
        else:
            os.startfile(str(fp))
        return {"ok": True}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเปิดไฟล์ได้: {exc}")


# ---------------------------------------------------------------------------
# BitTorrent Client Endpoints (libtorrent 2.x — ดาวน์โหลดบิท)
# ---------------------------------------------------------------------------


class TorrentSettingsRequest(BaseModel):
    save_dir: str | None = None
    download_limit_kbps: int | None = None
    upload_limit_kbps: int | None = None
    stop_on_complete: bool | None = None
    sequential_default: bool | None = None


class TorrentMagnetRequest(BaseModel):
    magnet_uri: str
    save_dir: str = ""
    sequential: bool = False
    stop_on_complete: bool = True


class TorrentConfirmRequest(BaseModel):
    pending_id: str
    save_dir: str = ""
    selected_indices: List[int] | None = None
    sequential: bool = False
    stop_on_complete: bool = True


class TorrentInterceptRequest(BaseModel):
    url: str
    referer: str = ""
    user_agent: str = ""
    cookie_header: str = ""


class TorrentFilePriorityRequest(BaseModel):
    priorities: dict


class TorrentSequentialRequest(BaseModel):
    enabled: bool = True


@app.get("/api/torrent/settings")
def api_torrent_get_settings():
    return torrent_manager.get_settings()


@app.post("/api/torrent/settings")
def api_torrent_update_settings(payload: TorrentSettingsRequest):
    return torrent_manager.update_settings(
        save_dir=payload.save_dir,
        download_limit_kbps=payload.download_limit_kbps,
        upload_limit_kbps=payload.upload_limit_kbps,
        stop_on_complete=payload.stop_on_complete,
        sequential_default=payload.sequential_default,
    )


@app.post("/api/torrent/inspect-file")
async def api_torrent_inspect_file(file: UploadFile = File(...)):
    try:
        raw = await file.read()
        preview = inspect_torrent_bytes(raw)
        settings = torrent_manager.get_settings()
        import uuid as _uuid

        pid = _uuid.uuid4().hex[:12]
        entry = {
            "pending_id": pid,
            "kind": "file",
            "magnet_uri": "",
            "torrent_bytes": raw,
            "save_dir": settings["save_dir"],
            "stop_on_complete": settings["stop_on_complete"],
            "sequential": settings["sequential_default"],
            "created_at": time.time(),
            **preview,
        }
        with torrent_manager._lock:
            torrent_manager._pending[pid] = entry
        return torrent_manager._public_pending(entry)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถอ่านไฟล์ .torrent ได้: {exc}")
    finally:
        await file.close()


@app.post("/api/torrent/add-magnet")
def api_torrent_add_magnet(payload: TorrentMagnetRequest):
    try:
        return torrent_manager.add_magnet(
            magnet_uri=payload.magnet_uri,
            save_dir=payload.save_dir,
            sequential=payload.sequential,
            stop_on_complete=payload.stop_on_complete,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเพิ่ม Magnet Link ได้: {exc}")


@app.post("/api/torrent/confirm")
def api_torrent_confirm(payload: TorrentConfirmRequest):
    try:
        return torrent_manager.confirm_pending(
            pending_id=payload.pending_id,
            save_dir=payload.save_dir,
            selected_indices=payload.selected_indices,
            sequential=payload.sequential,
            stop_on_complete=payload.stop_on_complete,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเริ่มดาวน์โหลดบิทได้: {exc}")


@app.post("/api/torrent/intercept")
def api_torrent_intercept(payload: TorrentInterceptRequest):
    try:
        pending = torrent_manager.create_pending_intercept(
            url=payload.url,
            referer=payload.referer,
            user_agent=payload.user_agent,
            cookie_header=payload.cookie_header,
        )
        desktop_shown = False
        if callable(DESKTOP_SHOW_CALLBACK):
            try:
                DESKTOP_SHOW_CALLBACK("", "torrent", pending["pending_id"])
                desktop_shown = True
            except Exception:
                pass
        return {"intercepted": True, "pending": pending, "desktop_shown": desktop_shown}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถรับไฟล์บิทได้: {exc}")


@app.get("/api/torrent/pending/{pending_id}")
def api_torrent_get_pending(pending_id: str):
    item = torrent_manager.get_pending(pending_id)
    if not item:
        raise HTTPException(status_code=404, detail="ไม่พบรายการบิทที่รอยืนยัน")
    return item


@app.delete("/api/torrent/pending/{pending_id}")
def api_torrent_discard_pending(pending_id: str):
    return {"ok": torrent_manager.pop_pending_raw(pending_id) is not None}


@app.get("/api/torrent/queue")
def api_torrent_queue(status: str = Query("all")):
    return {
        "settings": torrent_manager.get_settings(),
        "torrents": torrent_manager.list_torrents(status_filter=status),
        "pending": torrent_manager.list_pending(),
    }


@app.get("/api/torrent/files/{info_hash}")
def api_torrent_files(info_hash: str):
    return {"info_hash": info_hash, "files": torrent_manager.get_files(info_hash)}


@app.post("/api/torrent/file-priority/{info_hash}")
def api_torrent_file_priority(info_hash: str, payload: TorrentFilePriorityRequest):
    ok = torrent_manager.set_file_priorities(info_hash, payload.priorities)
    return {"ok": ok}


@app.post("/api/torrent/pause/{info_hash}")
def api_torrent_pause(info_hash: str):
    return {"ok": torrent_manager.pause(info_hash)}


@app.post("/api/torrent/resume/{info_hash}")
def api_torrent_resume(info_hash: str):
    return {"ok": torrent_manager.resume(info_hash)}


@app.post("/api/torrent/sequential/{info_hash}")
def api_torrent_sequential(info_hash: str, payload: TorrentSequentialRequest):
    return {"ok": torrent_manager.set_sequential(info_hash, payload.enabled)}


@app.delete("/api/torrent/{info_hash}")
def api_torrent_remove(info_hash: str, delete_files: int = Query(0)):
    return {"ok": torrent_manager.remove(info_hash, delete_files=bool(delete_files))}


@app.post("/api/torrent/pick-dir")
def api_torrent_pick_dir(initial_dir: str = Query(""), save_default: int = Query(0)):
    try:
        import tkinter as tk
        from tkinter import filedialog

        start_dir = initial_dir if (initial_dir and Path(initial_dir).exists()) else torrent_manager.get_settings()["save_dir"]
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selected = filedialog.askdirectory(
            title="เลือกโฟลเดอร์ปลายทางสำหรับไฟล์บิท — XT Downloader",
            initialdir=start_dir,
        )
        root.destroy()
        if not selected:
            return {"cancelled": True, "save_dir": start_dir}
        if save_default:
            torrent_manager.update_settings(save_dir=selected)
        return {"cancelled": False, "save_dir": selected}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเปิดหน้าต่างเลือกโฟลเดอร์ได้: {exc}")


@app.post("/api/torrent/open-dir/{info_hash}")
def api_torrent_open_dir(info_hash: str):
    target = torrent_manager.get_save_path(info_hash)
    if not target or not target.exists():
        raise HTTPException(status_code=404, detail="ไม่พบโฟลเดอร์หรือไฟล์ของงานบิทนี้")
    try:
        if target.is_file():
            subprocess.Popen(["explorer", "/select,", str(target)])
        else:
            os.startfile(str(target))
        return {"ok": True}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเปิดโฟลเดอร์ได้: {exc}")


class TorrentCreateRequest(BaseModel):
    source_path: str
    output_dir: str = ""
    trackers: List[str] = []
    comment: str = ""
    private: bool = False
    piece_size_kb: int = 0
    torrent_format: str = "v1"
    start_seeding: bool = True


class TorrentOpenPathRequest(BaseModel):
    path: str


@app.post("/api/torrent/pick-source")
def api_torrent_pick_source(mode: str = Query("file")):
    """Open native Windows File or Folder picker for Torrent Creator (supports huge 50GB+ files)."""
    try:
        import tkinter as tk
        from tkinter import filedialog
        from backend.downloader import format_bytes as _fmt_b

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        if mode == "folder":
            selected = filedialog.askdirectory(title="เลือกโฟลเดอร์ที่จะสร้างไฟล์ .torrent — XT Downloader")
        else:
            selected = filedialog.askopenfilename(title="เลือกไฟล์ที่จะสร้างไฟล์ .torrent — XT Downloader")
        root.destroy()
        if not selected:
            return {"cancelled": True}

        p = Path(selected)
        total_bytes = 0
        file_count = 0
        if p.is_file():
            total_bytes = p.stat().st_size
            file_count = 1
        elif p.is_dir():
            for f in p.rglob("*"):
                if f.is_file():
                    file_count += 1
                    try:
                        total_bytes += f.stat().st_size
                    except OSError:
                        pass

        return {
            "cancelled": False,
            "path": str(p),
            "name": p.name,
            "is_dir": p.is_dir(),
            "file_count": file_count,
            "total_bytes": total_bytes,
            "total_str": _fmt_b(total_bytes) or "0 B",
            "default_output_dir": str(p.parent),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเปิดหน้าต่างเลือกไฟล์ได้: {exc}")


@app.post("/api/torrent/create")
def api_torrent_create(payload: TorrentCreateRequest):
    try:
        job_id = torrent_manager.start_create_torrent(
            source_path=payload.source_path,
            output_dir=payload.output_dir,
            trackers=payload.trackers,
            comment=payload.comment,
            private=payload.private,
            piece_size_kb=payload.piece_size_kb,
            torrent_format=payload.torrent_format,
            start_seeding=payload.start_seeding,
        )
        return {"ok": True, "job_id": job_id}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถสร้างไฟล์ .torrent ได้: {exc}")


@app.get("/api/torrent/create/progress/{job_id}")
def api_torrent_create_progress(job_id: str):
    job = torrent_manager.get_create_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="ไม่พบงานสร้างไฟล์ .torrent นี้")
    return job


@app.post("/api/torrent/open-path")
def api_torrent_open_path(payload: TorrentOpenPathRequest):
    p = Path((payload.path or "").strip())
    if not p.exists():
        raise HTTPException(status_code=404, detail="ไม่พบไฟล์หรือโฟลเดอร์ที่ระบุ")
    try:
        if p.is_file():
            subprocess.Popen(["explorer", "/select,", str(p)])
        else:
            os.startfile(str(p))
        return {"ok": True}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถเปิด Explorer ได้: {exc}")


class DesktopShowRequest(BaseModel):
    url: str = ""
    tab: str = ""
    pending_id: str = ""


@app.post("/api/desktop/show")
def api_desktop_show(payload: DesktopShowRequest | None = None):
    url = (payload.url or "").strip() if payload else ""
    tab = (payload.tab or "").strip() if payload else ""
    pending_id = (payload.pending_id or "").strip() if payload else ""
    if callable(DESKTOP_SHOW_CALLBACK):
        try:
            DESKTOP_SHOW_CALLBACK(url, tab, pending_id)
            return {"ok": True, "shown": True}
        except TypeError:
            try:
                DESKTOP_SHOW_CALLBACK()
                return {"ok": True, "shown": True}
            except Exception:
                pass
        except Exception:
            pass
    return {"ok": False, "shown": False}


class PopupOptionsRequest(BaseModel):
    speed_limit_enabled: bool | None = None
    speed_limit_kbps: float | None = None
    completion_options: dict | None = None


def _get_popup_task_payload(source: str, task_id: str) -> dict | None:
    src = (source or "").lower().strip()
    if src == "filedm":
        t = file_download_manager.get_task(task_id)
        if not t:
            return None
        return {
            "source": "filedm",
            "task_id": t["task_id"],
            "url": t.get("url") or "",
            "filename": t.get("filename") or "download.bin",
            "title": t.get("filename") or "download.bin",
            "status": t.get("status") or "queued",
            "progress": float(t.get("progress") or 0.0),
            "downloaded_str": t.get("downloaded_str") or "0 B",
            "total_str": t.get("total_str") or "",
            "speed": t.get("speed") or "",
            "speed_bps": float(t.get("speed_bps") or 0.0),
            "eta": t.get("eta") or "",
            "resume_capable": t.get("resume_capable", True),
            "connections": int(t.get("connections") or 1),
            "segments": t.get("segments") or [],
            "message": t.get("message") or "",
            "error": t.get("error"),
            "save_dir": t.get("save_dir") or "",
            "output_path": t.get("output_path"),
            "speed_limit_enabled": bool(t.get("speed_limit_enabled", False)),
            "speed_limit_kbps": float(t.get("speed_limit_kbps") or 0.0),
            "completion_options": t.get("completion_options") or {
                "auto_close": True,
                "open_folder": False,
                "open_file": False,
                "notify_toast": False,
            },
            "mode": "file",
            "duration_str": "",
        }
    elif src == "media":
        t = idm_manager.get_task(task_id)
        if not t:
            return None
        display_name = t.get("filename") or t.get("title") or "media.mp4"
        return {
            "source": "media",
            "task_id": t["task_id"],
            "url": t.get("url") or "",
            "filename": display_name,
            "title": t.get("title") or display_name,
            "status": t.get("status") or "queued",
            "progress": float(t.get("progress") or 0.0),
            "downloaded_str": t.get("downloaded_str") or "0 B",
            "total_str": t.get("total_str") or "",
            "speed": t.get("speed") or "",
            "speed_bps": float(t.get("speed_bps") or 0.0),
            "eta": t.get("eta") or "",
            "resume_capable": t.get("resume_capable", True),
            "connections": int(t.get("connections") or 1),
            "segments": t.get("segments") or [],
            "message": t.get("message") or "",
            "error": t.get("error"),
            "save_dir": str(get_download_dir()),
            "output_path": t.get("output_path"),
            "speed_limit_enabled": bool(t.get("speed_limit_enabled", False)),
            "speed_limit_kbps": float(t.get("speed_limit_kbps") or 0.0),
            "completion_options": t.get("completion_options") or {
                "auto_close": True,
                "open_folder": False,
                "open_file": False,
                "notify_toast": False,
            },
            "mode": t.get("mode") or "mp4",
            "duration_str": t.get("duration_str") or "",
        }
    return None


@app.get("/api/downloads/popup-task/{source}/{task_id}")
def api_downloads_popup_task(source: str, task_id: str):
    data = _get_popup_task_payload(source, task_id)
    if not data:
        raise HTTPException(status_code=404, detail="ไม่พบงานดาวน์โหลดนี้")
    return data


@app.post("/api/downloads/popup-options/{source}/{task_id}")
def api_downloads_popup_options(source: str, task_id: str, payload: PopupOptionsRequest):
    src = (source or "").lower().strip()
    if src == "filedm":
        updated = file_download_manager.set_task_options(
            task_id,
            speed_limit_enabled=payload.speed_limit_enabled,
            speed_limit_kbps=payload.speed_limit_kbps,
            completion_options=payload.completion_options,
        )
    elif src == "media":
        updated = idm_manager.set_task_options(
            task_id,
            speed_limit_enabled=payload.speed_limit_enabled,
            speed_limit_kbps=payload.speed_limit_kbps,
            completion_options=payload.completion_options,
        )
    else:
        raise HTTPException(status_code=400, detail="ประเภทงานดาวน์โหลดไม่ถูกต้อง")
    if not updated:
        raise HTTPException(status_code=404, detail="ไม่พบงานดาวน์โหลดนี้")
    return _get_popup_task_payload(src, task_id)


@app.post("/api/downloads/popup-action/{source}/{task_id}/{action}")
def api_downloads_popup_action(source: str, task_id: str, action: str):
    src = (source or "").lower().strip()
    act = (action or "").lower().strip()
    mgr = file_download_manager if src == "filedm" else idm_manager if src == "media" else None
    if mgr is None:
        raise HTTPException(status_code=400, detail="ประเภทงานไม่ถูกต้อง")

    if act == "pause":
        return {"ok": mgr.pause_task(task_id)}
    if act == "resume":
        return {"ok": mgr.resume_task(task_id)}
    if act == "cancel":
        return {"ok": mgr.cancel_task(task_id)}
    if act == "restart":
        return {"ok": mgr.restart_task(task_id)}
    if act in ("open_folder", "open_file"):
        t = mgr.get_task(task_id)
        if not t or not t.get("output_path"):
            raise HTTPException(status_code=404, detail="ไม่พบไฟล์ที่ดาวน์โหลดเสร็จแล้ว")
        fp = Path(t["output_path"])
        if not fp.exists():
            raise HTTPException(status_code=404, detail="ไฟล์ถูกย้ายหรือลบไปแล้ว")
        if act == "open_file":
            os.startfile(str(fp))
        else:
            subprocess.Popen(["explorer", "/select,", str(fp)])
        return {"ok": True}
    raise HTTPException(status_code=400, detail="คำสั่งไม่ถูกต้อง")


@app.post("/api/downloads/open-popup/{source}/{task_id}")
def api_downloads_open_popup(source: str, task_id: str):
    data = _get_popup_task_payload(source, task_id)
    if not data:
        raise HTTPException(status_code=404, detail="ไม่พบงานดาวน์โหลดนี้")
    opened = _dispatch_open_popup(data["source"], data["task_id"], data["filename"], True)
    return {"ok": True, "opened": opened}


@app.get("/api/downloads/active-summary")
def api_downloads_active_summary():
    active_items = []
    for t in idm_manager.list_tasks():
        if t.get("status") in ("queued", "downloading", "processing"):
            active_items.append(
                {
                    "source": "media",
                    "task_id": t["task_id"],
                    "filename": t.get("filename") or t.get("title") or "media",
                    "status": t.get("status"),
                    "progress": float(t.get("progress") or 0.0),
                    "speed": t.get("speed") or "",
                    "speed_bps": float(t.get("speed_bps") or 0.0),
                    "eta": t.get("eta") or "",
                    "created_at": float(t.get("created_at") or 0.0),
                }
            )
    for t in file_download_manager.list_tasks():
        if t.get("status") in ("queued", "downloading"):
            active_items.append(
                {
                    "source": "filedm",
                    "task_id": t["task_id"],
                    "filename": t.get("filename") or "file",
                    "status": t.get("status"),
                    "progress": float(t.get("progress") or 0.0),
                    "speed": t.get("speed") or "",
                    "speed_bps": float(t.get("speed_bps") or 0.0),
                    "eta": t.get("eta") or "",
                    "created_at": float(t.get("created_at") or 0.0),
                }
            )

    active_items.sort(key=lambda x: x["created_at"], reverse=True)
    count = len(active_items)
    if count == 0:
        return {
            "active_count": 0,
            "overall_progress": 0.0,
            "total_speed_bps": 0.0,
            "total_speed_str": "",
            "primary_task": None,
            "tasks": [],
        }

    overall_pct = round(sum(x["progress"] for x in active_items) / count, 1)
    total_spd = sum(x["speed_bps"] for x in active_items)
    spd_str = f"{format_bytes(total_spd)}/s" if total_spd > 0 else (active_items[0].get("speed") or "")
    return {
        "active_count": count,
        "overall_progress": overall_pct,
        "total_speed_bps": round(total_spd, 1),
        "total_speed_str": spd_str,
        "primary_task": active_items[0],
        "tasks": active_items,
    }


@app.get("/api/health")
def api_health():
    return {"status": "ok", "app": "XT Downloader", "version": "4.12.0"}


# Serve static frontend assets and bundled fonts
app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
if FONTS_DIR.exists():
    app.mount("/fonts", StaticFiles(directory=str(FONTS_DIR)), name="fonts")


@app.get("/")
def serve_index():
    return FileResponse(str(FRONTEND_DIR / "index.html"))


@app.get("/splash")
def serve_splash():
    return FileResponse(str(FRONTEND_DIR / "splash.html"))


@app.get("/download-popup")
def serve_download_popup():
    return FileResponse(str(FRONTEND_DIR / "download-popup.html"))


@app.get("/favicon.ico")
def serve_favicon():
    return FileResponse(str(FRONTEND_DIR / "favicon.png"), media_type="image/png")


@app.get("/extension-guide")
def serve_extension_guide():
    return FileResponse(str(FRONTEND_DIR / "extension-guide.html"))
