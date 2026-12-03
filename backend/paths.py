import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def get_app_dir() -> Path:
    """Directory containing backend/, frontend/, extension/, fonts/, version.json."""
    if is_frozen():
        # In PyInstaller --onedir, executable lives next to _internal/ or app assets
        exe_dir = Path(sys.executable).resolve().parent
        if (exe_dir / "frontend").exists():
            return exe_dir
        internal = exe_dir / "_internal"
        if (internal / "frontend").exists():
            return internal
        return exe_dir
    return Path(__file__).resolve().parent.parent


def _is_writable_dir(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".xt_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def get_data_dir() -> Path:
    """
    Directory for persistent user data (saved_projects/, addons/, temp_downloads/, cookies.txt).
    - In dev/portable writable folders: uses APP_DIR directly (preserves existing saved_projects/).
    - When installed under Program Files (read-only) or frozen EXE: uses %LOCALAPPDATA%\\XT Downloader.
    """
    env_override = os.environ.get("XT_DATA_DIR", "").strip()
    if env_override:
        p = Path(env_override)
        p.mkdir(parents=True, exist_ok=True)
        return p

    app_dir = get_app_dir()
    low = str(app_dir).lower()
    in_program_files = "program files" in low

    if not is_frozen() and not in_program_files and _is_writable_dir(app_dir):
        return app_dir

    # Installed EXE mode: store user data safely in %LOCALAPPDATA%\XT Downloader
    local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    data_dir = Path(local_app) / "XT Downloader"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


APP_DIR: Path = get_app_dir()
DATA_DIR: Path = get_data_dir()
ADDONS_DIR: Path = DATA_DIR / "addons"
ADDONS_DIR.mkdir(parents=True, exist_ok=True)


def activate_installed_addons() -> None:
    """
    Inject any installed Add-on folders into sys.path and PATH dynamically
    so FFmpeg, Faster-Whisper, Demucs, and updated yt-dlp work immediately without restarting.
    """
    if not ADDONS_DIR.exists():
        return

    # 1. FFmpeg binaries
    for cand in (ADDONS_DIR / "ffmpeg" / "bin", ADDONS_DIR / "ffmpeg"):
        if cand.exists() and any(cand.glob("ffmpeg*.exe")):
            cur_path = os.environ.get("PATH", "")
            cand_str = str(cand)
            if cand_str.lower() not in cur_path.lower():
                os.environ["PATH"] = cand_str + os.pathsep + cur_path

    # 2. Python library add-ons (highest priority first: ytdlp_override -> stems_gpu -> stems_cpu -> dubber)
    priority_dirs = [
        ADDONS_DIR / "ytdlp_override",
        ADDONS_DIR / "stems_gpu" / "site-packages",
        ADDONS_DIR / "stems_gpu",
        ADDONS_DIR / "stems_cpu" / "site-packages",
        ADDONS_DIR / "stems_cpu",
        ADDONS_DIR / "dubber" / "site-packages",
        ADDONS_DIR / "dubber",
    ]
    for d in reversed(priority_dirs):
        if d.exists() and d.is_dir():
            s = str(d)
            if s not in sys.path:
                sys.path.insert(0, s)
            # Register DLL search directories for PyTorch/CUDA/ctranslate2 on Windows Python 3.8+
            if hasattr(os, "add_dll_directory"):
                for sub in (d, d / "torch" / "lib", d / "ctranslate2"):
                    if sub.exists():
                        try:
                            os.add_dll_directory(str(sub))
                        except OSError:
                            pass


# Automatically activate installed add-ons upon module import
activate_installed_addons()
