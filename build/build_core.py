"""
Build lightweight Windows Core EXE (XTDownloader.exe) via PyInstaller --onedir.
Excludes multi-GB AI packages (torch, demucs, faster-whisper, static-ffmpeg)
because users download only the Add-ons they want directly from GitHub Releases inside the app!
"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST_DIR = ROOT / "dist" / "XTDownloader"
BUILD_WORK = ROOT / "build" / "_pyinstaller_work"

EXCLUDES = [
    "torch",
    "torchaudio",
    "torchvision",
    "demucs",
    "faster_whisper",
    "ctranslate2",
    "onnxruntime",
    "scipy",
    "matplotlib",
    "pandas",
    "numpy",
    "soundfile",
    "av",
    "static_ffmpeg",
    "edge_tts",
    "sympy",
    "triton",
    "IPython",
    "jupyter",
    "pytest",
]


def main() -> None:
    icon_ico = ROOT / "frontend" / "logo.ico"
    if not icon_ico.exists():
        raise SystemExit("ไม่พบ frontend/logo.ico กรุณาสร้างไฟล์ไอคอนก่อน")

    # Stop any running XTDownloader.exe in System Tray so dist\XTDownloader is unlocked
    subprocess.run(
        ["taskkill", "/F", "/IM", "XTDownloader.exe"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    if DIST_DIR.exists():
        shutil.rmtree(DIST_DIR, ignore_errors=True)
    if BUILD_WORK.exists():
        shutil.rmtree(BUILD_WORK, ignore_errors=True)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--noconsole",
        "--name",
        "XTDownloader",
        "--icon",
        str(icon_ico),
        "--workpath",
        str(BUILD_WORK),
        "--distpath",
        str(ROOT / "dist"),
        "--specpath",
        str(ROOT / "build"),
        # Hidden imports & assets needed by FastAPI / Uvicorn / pystray / pywebview (WebView2)
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.protocols.websockets.auto",
        "--hidden-import",
        "uvicorn.lifespan.on",
        "--hidden-import",
        "pystray._win32",
        "--hidden-import",
        "multipart",
        "--hidden-import",
        "webview.platforms.edgechromium",
        "--hidden-import",
        "webview.platforms.winforms",
        "--hidden-import",
        "clr",
        "--collect-all",
        "webview",
        "--collect-all",
        "pythonnet",
        "--collect-all",
        "clr_loader",
    ]

    for ex in EXCLUDES:
        cmd += ["--exclude-module", ex]

    cmd.append(str(ROOT / "desktop_app.py"))

    print("Running PyInstaller Core Build...")
    subprocess.run(cmd, cwd=str(ROOT), check=True)

    # Copy editable/patchable app assets right next to XTDownloader.exe so 2 MB Patch Updates work cleanly!
    for folder in ("frontend", "extension", "fonts", "backend"):
        src = ROOT / folder
        dst = DIST_DIR / folder
        if dst.exists():
            shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    shutil.copy2(ROOT / "version.json", DIST_DIR / "version.json")

    total_mb = sum(f.stat().st_size for f in DIST_DIR.rglob("*") if f.is_file()) / (1024**2)
    print(f"\nBUILD COMPLETE: {DIST_DIR / 'XTDownloader.exe'}")
    print(f"Total unpacked Core folder size: {total_mb:.1f} MB")


if __name__ == "__main__":
    main()
