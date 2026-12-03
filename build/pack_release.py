"""
Package GitHub Release artifacts for https://github.com/thatch999/XTDownloader/releases
Generates:
  - release_output/xt_patch_<ver>.zip           (~2 MB app code patch)
  - release_output/addon_ffmpeg.zip             (FFmpeg + FFprobe Win64 add-on)
  - release_output/addon_dubber.zip             (optional: --with-dubber)
  - release_output/addon_stems_gpu.zip.001/.002 (optional: --with-gpu, auto-split <= 1.4 GB for GitHub's 2 GB limit!)
  - release_output/release_manifest.json        (SHA-256 + GitHub Releases download URLs)

Usage:
  .\.venv\Scripts\python.exe build\pack_release.py
  .\.venv\Scripts\python.exe build\pack_release.py --with-ffmpeg --with-dubber
"""
import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "release_output"
SPLIT_LIMIT_BYTES = 1400 * 1024 * 1024  # 1.4 GB max per GitHub Release asset (safely below 2 GB limit)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def format_mb(n_bytes: int) -> str:
    mb = n_bytes / (1024 * 1024)
    if mb >= 1024:
        return f"{mb / 1024:.2f} GB"
    return f"{mb:.1f} MB"


def build_patch_zip(version: str) -> Path:
    out_zip = OUT_DIR / f"xt_patch_{version}.zip"
    include_dirs = ["backend", "frontend", "extension", "fonts"]
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for dname in include_dirs:
            dpath = ROOT / dname
            if not dpath.exists():
                continue
            for f in sorted(dpath.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts and not f.name.endswith(".pyc"):
                    zf.write(f, arcname=f.relative_to(ROOT).as_posix())
        zf.write(ROOT / "version.json", arcname="version.json")
    return out_zip


def build_ffmpeg_addon_zip() -> Path:
    """Package ffmpeg.exe + ffprobe.exe from static_ffmpeg or system PATH into addon_ffmpeg.zip."""
    out_zip = OUT_DIR / "addon_ffmpeg.zip"
    ff_bins: List[Path] = []

    try:
        import static_ffmpeg  # type: ignore

        static_ffmpeg.add_paths()
    except Exception:
        pass

    for exe_name in ("ffmpeg", "ffprobe"):
        found = shutil.which(exe_name)
        if found:
            ff_bins.append(Path(found))

    if not ff_bins:
        raise RuntimeError("ไม่พบ ffmpeg.exe ในเครื่องสำหรับแพ็ก addon_ffmpeg.zip")

    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for b in ff_bins:
            zf.write(b, arcname=f"bin/{b.name}")
    return out_zip


def split_if_needed(zip_path: Path) -> List[Path]:
    """If zip exceeds 1.4 GB, split into .001, .002, ... for GitHub's 2 GB per-file limit."""
    if zip_path.stat().st_size <= SPLIT_LIMIT_BYTES:
        return [zip_path]
    parts: List[Path] = []
    idx = 1
    with open(zip_path, "rb") as src:
        while True:
            part_path = zip_path.with_name(f"{zip_path.name}.{idx:03d}")
            written = 0
            with open(part_path, "wb") as dst:
                while written < SPLIT_LIMIT_BYTES:
                    chunk = src.read(min(8 * 1024 * 1024, SPLIT_LIMIT_BYTES - written))
                    if not chunk:
                        break
                    dst.write(chunk)
                    written += len(chunk)
            if written == 0:
                part_path.unlink(missing_ok=True)
                break
            parts.append(part_path)
            idx += 1
    zip_path.unlink(missing_ok=True)
    return parts


def main() -> None:
    parser = argparse.ArgumentParser(description="Package XT Downloader GitHub Release files")
    parser.add_argument("--with-ffmpeg", action="store_true", help="Build addon_ffmpeg.zip")
    parser.add_argument("--changelog", nargs="*", default=[], help="Changelog bullet items")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ver_info = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))
    version = ver_info["version"]
    repo = ver_info.get("github_repo", "thatch999/XTDownloader")
    base_dl = f"https://github.com/{repo}/releases/download/v{version}"

    # 1. Build lightweight App Patch (~2 MB)
    patch_zip = build_patch_zip(version)
    patch_sha = sha256_file(patch_zip)
    print(f"[OK] Patch ZIP: {patch_zip.name} ({format_mb(patch_zip.stat().st_size)})")

    addons_manifest: Dict[str, Any] = {}

    # 2. Optional FFmpeg Add-on (~75 MB)
    if args.with_ffmpeg:
        ff_zip = build_ffmpeg_addon_zip()
        ff_parts = split_if_needed(ff_zip)
        total_sz = sum(p.stat().st_size for p in ff_parts)
        addons_manifest["ffmpeg"] = {
            "version": version,
            "size_bytes": total_sz,
            "size_str": format_mb(total_sz),
            "parts": [{"url": f"{base_dl}/{p.name}", "sha256": sha256_file(p)} for p in ff_parts],
        }
        print(f"[OK] Add-on FFmpeg: {ff_zip.name} ({format_mb(total_sz)})")

    # 3. Check if Core Setup EXE exists in dist/
    installer_name = f"XT_Downloader_Setup_{version}.exe"
    installer_path = OUT_DIR / installer_name
    installer_url = f"{base_dl}/{installer_name}" if installer_path.exists() else ""
    installer_sha = sha256_file(installer_path) if installer_path.exists() else ""

    manifest = {
        "app_name": "XT Downloader",
        "version": version,
        "core_version": ver_info.get("core_version", version),
        "github_repo": repo,
        "changelog": args.changelog
        or [
            "เพิ่มระบบตัวติดตั้ง Windows .exe แบบเบาพิเศษ + System Tray",
            "เพิ่มศูนย์จัดการส่วนเสริม (Add-on Manager) โหลดจาก GitHub Releases",
            "เพิ่มระบบเช็กอัปเดตอัตโนมัติ (SHA-256) และปุ่มอัปเดต yt-dlp ใน 1 คลิก",
        ],
        "patch_url": f"{base_dl}/{patch_zip.name}",
        "patch_sha256": patch_sha,
        "patch_size_str": format_mb(patch_zip.stat().st_size),
        "installer_url": installer_url,
        "installer_sha256": installer_sha,
        "addons": addons_manifest,
    }

    manifest_path = OUT_DIR / "release_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] Manifest: {manifest_path}")
    print(f"\nพร้อมอัปโหลดไฟล์ใน {OUT_DIR} ขึ้น GitHub Release tag 'v{version}' ที่:")
    print(f"https://github.com/{repo}/releases/new?tag=v{version}")


if __name__ == "__main__":
    main()
