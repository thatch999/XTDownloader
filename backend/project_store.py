import hashlib
import json
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.downloader import BASE_DIR

SAVED_DIR = BASE_DIR / "saved_projects"
SAVED_DIR.mkdir(parents=True, exist_ok=True)
SETTINGS_FILE = SAVED_DIR / "settings.json"
COOKIES_FILE = SAVED_DIR / "cookies.txt"


def default_download_dir() -> str:
    dl = Path.home() / "Downloads" / "XT Downloader"
    return str(dl)


DEFAULT_SETTINGS: Dict[str, Any] = {
    "download_dir": default_download_dir(),
    "media_threads": 8,
    "active_provider": "google",
    "prompt_preset": "natural",
    "custom_prompt": (
        "แปลเป็นภาษาไทยพูดที่เป็นธรรมชาติ เหมือนบทพากย์หนังและซับไทยมืออาชีพ\n"
        "- เลือกใช้สรรพนาม (ฉัน/นาย/เธอ/หนู/ผม/แก) และน้ำเสียงให้เหมาะกับความสัมพันธ์และอารมณ์ของตัวละครในฉาก\n"
        "- ใช้คำสั้น กระชับ อ่านง่าย พูดทันจังหวะปาก ไม่แปลตรงตัวแบบภาษาหนังสือ\n"
        "- ชื่อตัวละครและสถานที่ให้ทับศัพท์เป็นภาษาไทยให้สม่ำเสมอทั้งเรื่อง"
    ),
    "providers": {
        "gemini": {
            "api_key": "",
            "model": "gemini-2.5-flash",
            "base_url": "",
        },
        "openrouter": {
            "api_key": "",
            "model": "google/gemma-4-26b-a4b-it",
            "base_url": "https://openrouter.ai/api/v1",
        },
        "lmstudio": {
            "api_key": "lm-studio",
            "model": "",
            "base_url": "http://localhost:1234/v1",
        },
        "openai": {
            "api_key": "",
            "model": "gpt-4o-mini",
            "base_url": "https://api.openai.com/v1",
        },
        "custom": {
            "api_key": "",
            "model": "",
            "base_url": "http://localhost:11434/v1",
        },
    },
}

_store_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Permanent API Settings (saved_projects/settings.json)
# ---------------------------------------------------------------------------


def load_settings() -> Dict[str, Any]:
    with _store_lock:
        data = json.loads(json.dumps(DEFAULT_SETTINGS))
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    if raw.get("download_dir"):
                        data["download_dir"] = str(raw["download_dir"])
                    if "media_threads" in raw:
                        try:
                            data["media_threads"] = 36 if int(raw["media_threads"]) >= 36 else 8
                        except Exception:
                            data["media_threads"] = 8
                    if raw.get("active_provider"):
                        data["active_provider"] = str(raw["active_provider"])
                    if "prompt_preset" in raw:
                        data["prompt_preset"] = str(raw["prompt_preset"] or "natural")
                    if "custom_prompt" in raw:
                        data["custom_prompt"] = str(raw["custom_prompt"] or "")
                    if isinstance(raw.get("providers"), dict):
                        for k, v in raw["providers"].items():
                            if k in data["providers"] and isinstance(v, dict):
                                data["providers"][k].update(v)
            except Exception:
                pass
        return data


def save_settings(payload: Dict[str, Any]) -> Dict[str, Any]:
    current = load_settings()
    with _store_lock:
        if payload.get("download_dir"):
            current["download_dir"] = str(payload["download_dir"]).strip()
        if "media_threads" in payload and payload["media_threads"] is not None:
            try:
                current["media_threads"] = 36 if int(payload["media_threads"]) >= 36 else 8
            except Exception:
                current["media_threads"] = 8
        if payload.get("active_provider"):
            current["active_provider"] = str(payload["active_provider"])
        if "prompt_preset" in payload:
            current["prompt_preset"] = str(payload["prompt_preset"] or "natural")
        if "custom_prompt" in payload:
            current["custom_prompt"] = str(payload["custom_prompt"] or "")
        if isinstance(payload.get("providers"), dict):
            for k, v in payload["providers"].items():
                if k in current["providers"] and isinstance(v, dict):
                    current["providers"][k].update(v)
        SAVED_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(
            json.dumps(current, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return current


# ---------------------------------------------------------------------------
# Movie Dub & Sub Project Save / Load (saved_projects/<project_id>/)
# ---------------------------------------------------------------------------


def make_project_id(video_path: str, base_title: str) -> str:
    """Create a deterministic project ID from normalized local path or title."""
    key = (video_path or "").strip().lower()
    if not key or "temp_downloads" in key:
        key = f"upload::{base_title.strip().lower()}"
    return hashlib.sha1(key.encode("utf-8", errors="ignore")).hexdigest()[:12]


def _project_dir(project_id: str) -> Path:
    return SAVED_DIR / project_id


def _project_meta_file(project_id: str) -> Path:
    return _project_dir(project_id) / "project.json"


def _dir_size_mb(path: Path) -> float:
    total = 0
    if path.exists():
        for f in path.rglob("*"):
            if f.is_file():
                try:
                    total += f.stat().st_size
                except OSError:
                    pass
    return round(total / (1024 * 1024), 2)


def _find_existing_id_by_title(base_title: str) -> Optional[str]:
    """Return existing project_id matching base_title (preferring one with a valid local video_path)."""
    target = (base_title or "").strip().lower()
    if not target or not SAVED_DIR.exists():
        return None
    best_id = None
    for child in SAVED_DIR.iterdir():
        if not child.is_dir():
            continue
        mf = child / "project.json"
        if not mf.exists():
            continue
        try:
            d = json.loads(mf.read_text(encoding="utf-8"))
            if (d.get("base_title") or "").strip().lower() == target:
                vp = d.get("video_path") or ""
                if vp and Path(vp).exists():
                    return d.get("project_id") or child.name
                if best_id is None:
                    best_id = d.get("project_id") or child.name
        except Exception:
            continue
    return best_id


def save_project(
    project_id: Optional[str],
    base_title: str,
    video_path: str,
    is_local: bool,
    video_width: int,
    video_height: int,
    duration: float,
    detected_lang: str,
    segments: List[Dict[str, Any]],
    sub_style: Optional[Dict[str, Any]] = None,
    sub_offset: float = 0.0,
    dub_options: Optional[Dict[str, Any]] = None,
    thai_audio_src: Optional[str] = None,
    saved_output_path: Optional[str] = None,
) -> Dict[str, Any]:
    with _store_lock:
        pid = project_id or _find_existing_id_by_title(base_title) or make_project_id(
            video_path if is_local else "", base_title
        )
        pdir = _project_dir(pid)
        pdir.mkdir(parents=True, exist_ok=True)

        # Load existing metadata so we preserve previously saved style/audio/video_path if omitted
        existing: Dict[str, Any] = {}
        meta_file = _project_meta_file(pid)
        if meta_file.exists():
            try:
                existing = json.loads(meta_file.read_text(encoding="utf-8"))
            except Exception:
                existing = {}

        # Copy mixed Thai dubbing audio (.m4a) into project folder if provided
        saved_audio_path = pdir / "thai_mix.m4a"
        if thai_audio_src:
            src_p = Path(thai_audio_src)
            if src_p.exists() and src_p.resolve() != saved_audio_path.resolve():
                shutil.copy2(str(src_p), str(saved_audio_path))

        has_thai_audio = saved_audio_path.exists() and saved_audio_path.stat().st_size > 1000

        # Preserve any valid local video_path (never overwrite with empty or temp_downloads path!)
        if video_path and "temp_downloads" not in video_path.lower() and Path(video_path).exists():
            persisted_video = video_path
        else:
            persisted_video = existing.get("video_path", "")

        now = time.time()
        record: Dict[str, Any] = {
            "project_id": pid,
            "base_title": base_title or existing.get("base_title") or "movie",
            "video_path": persisted_video,
            "video_width": int(video_width or existing.get("video_width") or 1280),
            "video_height": int(video_height or existing.get("video_height") or 720),
            "duration": float(duration or existing.get("duration") or 0.0),
            "detected_lang": detected_lang or existing.get("detected_lang") or "auto",
            "segments": segments if segments is not None else existing.get("segments", []),
            "sub_style": sub_style if sub_style is not None else existing.get("sub_style", {}),
            "sub_offset": float(sub_offset if sub_offset is not None else existing.get("sub_offset", 0.0)),
            "dub_options": dub_options if dub_options is not None else existing.get("dub_options", {}),
            "has_thai_audio": has_thai_audio,
            "thai_audio_path": str(saved_audio_path) if has_thai_audio else None,
            "saved_output_path": saved_output_path or existing.get("saved_output_path"),
            "updated_at": now,
            "updated_str": time.strftime("%Y-%m-%d %H:%M", time.localtime(now)),
        }

        meta_file.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        record["size_mb"] = _dir_size_mb(pdir)
        record["segment_count"] = len(record["segments"])
        return record


def get_project(project_id: str) -> Optional[Dict[str, Any]]:
    with _store_lock:
        meta_file = _project_meta_file(project_id)
        if not meta_file.exists():
            return None
        try:
            data = json.loads(meta_file.read_text(encoding="utf-8"))
        except Exception:
            return None
        pdir = _project_dir(project_id)
        audio_p = pdir / "thai_mix.m4a"
        data["has_thai_audio"] = audio_p.exists() and audio_p.stat().st_size > 1000
        data["thai_audio_path"] = str(audio_p) if data["has_thai_audio"] else None
        vp = data.get("video_path") or ""
        data["video_exists"] = bool(vp and Path(vp).exists())
        data["size_mb"] = _dir_size_mb(pdir)
        data["segment_count"] = len(data.get("segments") or [])
        return data


def list_projects() -> List[Dict[str, Any]]:
    with _store_lock:
        items: List[Dict[str, Any]] = []
        if not SAVED_DIR.exists():
            return items
        for child in SAVED_DIR.iterdir():
            if not child.is_dir():
                continue
            mf = child / "project.json"
            if not mf.exists():
                continue
            try:
                data = json.loads(mf.read_text(encoding="utf-8"))
                audio_p = child / "thai_mix.m4a"
                vp = data.get("video_path") or ""
                items.append(
                    {
                        "project_id": data.get("project_id") or child.name,
                        "base_title": data.get("base_title") or child.name,
                        "video_path": vp,
                        "video_exists": bool(vp and Path(vp).exists()),
                        "detected_lang": data.get("detected_lang") or "auto",
                        "segment_count": len(data.get("segments") or []),
                        "has_thai_audio": audio_p.exists() and audio_p.stat().st_size > 1000,
                        "duration": data.get("duration") or 0.0,
                        "size_mb": _dir_size_mb(child),
                        "updated_at": data.get("updated_at") or 0.0,
                        "updated_str": data.get("updated_str") or "",
                    }
                )
            except Exception:
                continue
        items.sort(key=lambda x: x.get("updated_at", 0.0), reverse=True)
        return items


def find_project_by_path(file_path: str) -> Optional[Dict[str, Any]]:
    norm = str(Path(file_path).resolve()).lower() if file_path else ""
    target_name = Path(file_path).stem.lower() if file_path else ""
    for p in list_projects():
        vp = p.get("video_path") or ""
        if vp:
            try:
                if str(Path(vp).resolve()).lower() == norm:
                    return p
            except Exception:
                pass
        if target_name and (p.get("base_title") or "").lower() == target_name:
            return p
    return None


def relink_project_video(project_id: str, new_video_path: str) -> Optional[Dict[str, Any]]:
    proj = get_project(project_id)
    if not proj:
        return None
    p = Path(new_video_path)
    if not p.exists() or not p.is_file():
        raise ValueError("ไม่พบไฟล์หนังตามพาธที่เลือก")
    return save_project(
        project_id=project_id,
        base_title=proj.get("base_title") or p.stem,
        video_path=str(p),
        is_local=True,
        video_width=proj.get("video_width") or 1280,
        video_height=proj.get("video_height") or 720,
        duration=proj.get("duration") or 0.0,
        detected_lang=proj.get("detected_lang") or "auto",
        segments=proj.get("segments") or [],
        sub_style=proj.get("sub_style"),
        sub_offset=proj.get("sub_offset") or 0.0,
        dub_options=proj.get("dub_options"),
    )


def delete_project(project_id: str) -> bool:
    with _store_lock:
        pdir = _project_dir(project_id)
        if pdir.exists():
            shutil.rmtree(pdir, ignore_errors=True)
            return True
        return False
