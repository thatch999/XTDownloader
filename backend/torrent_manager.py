import json
import os
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, unquote, urlparse

import requests

from backend.downloader import format_bytes, format_duration
from backend.idm_downloader import DEFAULT_UA, get_download_dir
from backend.live_log import emit_log
from backend.paths import DATA_DIR

try:
    import libtorrent as lt  # type: ignore

    HAS_LIBTORRENT = True
    LIBTORRENT_VERSION = getattr(lt, "__version__", "2.x")
except Exception:
    lt = None
    HAS_LIBTORRENT = False
    LIBTORRENT_VERSION = ""

TORRENTS_DIR = DATA_DIR / "saved_projects" / "torrents"
STATE_FILE = TORRENTS_DIR / "state.json"

STATE_LABELS_TH = {
    0: "กำลังรอในคิว...",
    1: "กำลังตรวจเช็กไฟล์...",
    2: "กำลังดึงข้อมูล Metadata...",
    3: "กำลังดาวน์โหลด",
    4: "ดาวน์โหลดเสร็จสิ้น",
    5: "กำลังปล่อยไฟล์ (Seeding)",
    6: "กำลังเตรียมพื้นที่...",
    7: "กำลังตรวจเช็ก Resume...",
}


def _info_hash_hex(h: Any) -> str:
    try:
        ih = h.info_hashes()
        if ih.has_v1():
            return str(ih.v1)
        if ih.has_v2():
            return str(ih.v2)
    except Exception:
        pass
    try:
        return str(h.info_hash())
    except Exception:
        return uuid.uuid4().hex[:16]


def inspect_torrent_bytes(raw_bytes: bytes) -> Dict[str, Any]:
    if not HAS_LIBTORRENT:
        raise RuntimeError("ยังไม่ได้ติดตั้ง libtorrent ในสภาพแวดล้อม Python")
    if not raw_bytes:
        raise ValueError("ไฟล์ .torrent ว่างเปล่า")
    try:
        ti = lt.torrent_info(lt.bdecode(raw_bytes))
    except Exception as exc:
        raise ValueError(f"ไฟล์ .torrent ไม่ถูกต้องหรือเสียหาย: {exc}")

    fs = ti.files()
    files: List[Dict[str, Any]] = []
    for i in range(fs.num_files()):
        try:
            if fs.file_flags(i) & lt.file_storage.flag_pad_file:
                continue
        except Exception:
            pass
        p = fs.file_path(i)
        if "\\.pad\\" in p or "/.pad/" in p:
            continue
        sz = int(fs.file_size(i))
        files.append(
            {
                "index": i,
                "path": p,
                "size": sz,
                "size_str": format_bytes(sz) or "0 B",
            }
        )

    total = int(ti.total_size())
    try:
        ih = str(ti.info_hashes().v1) if ti.info_hashes().has_v1() else str(ti.info_hashes().v2)
    except Exception:
        ih = str(ti.info_hash())

    return {
        "info_hash": ih,
        "name": ti.name() or "Torrent",
        "total_bytes": total,
        "total_str": format_bytes(total) or "0 B",
        "num_files": len(files),
        "files": files,
    }


def parse_magnet_preview(magnet_uri: str) -> Dict[str, Any]:
    uri = (magnet_uri or "").strip()
    if not uri.lower().startswith("magnet:?"):
        raise ValueError("ลิงก์ Magnet ไม่ถูกต้อง (ต้องขึ้นต้นด้วย magnet:?)")
    qs = parse_qs(urlparse(uri).query)
    name = unquote((qs.get("dn") or ["Magnet Torrent"])[0])
    xt = (qs.get("xt") or [""])[0]
    ih = xt.split(":")[-1] if ":" in xt else ""
    return {
        "info_hash": ih,
        "name": name or "Magnet Torrent",
        "total_bytes": 0,
        "total_str": "รอรับ Metadata จาก Peer",
        "num_files": 0,
        "files": [],
    }


class TorrentDownloadManager:
    """Native BitTorrent Client powered by libtorrent (same C++ core as qBittorrent)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._session: Any = None
        self._handles: Dict[str, Any] = {}
        self._meta: Dict[str, Dict[str, Any]] = {}
        self._pending: Dict[str, Dict[str, Any]] = {}
        self._create_jobs: Dict[str, Dict[str, Any]] = {}
        self._monitor_started = False
        self._settings: Dict[str, Any] = {
            "save_dir": str(get_download_dir()),
            "download_limit_kbps": 0,  # 0 = unlimited
            "upload_limit_kbps": 0,    # 0 = unlimited
            "stop_on_complete": True,
            "sequential_default": False,
        }
        self._load_state_meta()

    @property
    def available(self) -> bool:
        return HAS_LIBTORRENT

    # ------------------------------------------------------------------
    # Session & Persistence
    # ------------------------------------------------------------------
    def _ensure_session(self) -> Any:
        if not HAS_LIBTORRENT:
            raise RuntimeError("ยังไม่ได้ติดตั้ง libtorrent (กรุณารัน pip install libtorrent)")
        with self._lock:
            if self._session is not None:
                return self._session
            settings_pack = {
                "user_agent": "XTDownloader/4.8.0",
                "listen_interfaces": "0.0.0.0:6881,[::]:6881",
                "enable_dht": True,
                "enable_lsd": True,
                "enable_upnp": True,
                "enable_natpmp": True,
                "active_downloads": 8,
                "active_seeds": 4,
                "active_limit": 16,
                "download_rate_limit": int(self._settings.get("download_limit_kbps", 0) or 0) * 1024,
                "upload_rate_limit": int(self._settings.get("upload_limit_kbps", 0) or 0) * 1024,
                "dht_bootstrap_nodes": (
                    "router.bittorrent.com:6881,"
                    "router.utorrent.com:6881,"
                    "dht.transmissionbt.com:6881"
                ),
            }
            self._session = lt.session(settings_pack)
            if not self._monitor_started:
                self._monitor_started = True
                threading.Thread(target=self._monitor_loop, daemon=True).start()
            # Restore persisted torrents into the fresh session
            self._restore_handles_locked()
            return self._session

    def _load_state_meta(self) -> None:
        if not STATE_FILE.exists():
            return
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data.get("settings"), dict):
                self._settings.update(data["settings"])
            for item in data.get("torrents") or []:
                ih = item.get("info_hash")
                if ih:
                    self._meta[ih] = item
        except Exception:
            pass

    def _save_state(self) -> None:
        try:
            TORRENTS_DIR.mkdir(parents=True, exist_ok=True)
            with self._lock:
                payload = {
                    "settings": dict(self._settings),
                    "torrents": list(self._meta.values()),
                }
            tmp = STATE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(STATE_FILE)
        except Exception:
            pass

    def _restore_handles_locked(self) -> None:
        if not self._session or not self._meta:
            return
        for ih, m in list(self._meta.items()):
            if ih in self._handles:
                continue
            try:
                save_dir = m.get("save_dir") or self._settings["save_dir"]
                Path(save_dir).mkdir(parents=True, exist_ok=True)
                t_file = TORRENTS_DIR / f"{ih}.torrent"
                params: Any = None
                if t_file.exists():
                    params = lt.add_torrent_params()
                    params.ti = lt.torrent_info(str(t_file))
                    params.save_path = save_dir
                elif m.get("magnet_uri"):
                    params = lt.parse_magnet_uri(m["magnet_uri"])
                    params.save_path = save_dir
                else:
                    continue

                if m.get("sequential"):
                    params.flags |= lt.torrent_flags.sequential_download
                if m.get("paused") or m.get("completed_stopped"):
                    params.flags &= ~lt.torrent_flags.auto_managed
                    params.flags |= lt.torrent_flags.paused

                handle = self._session.add_torrent(params)
                self._handles[ih] = handle
            except Exception:
                pass

    def _monitor_loop(self) -> None:
        while True:
            time.sleep(1.0)
            try:
                changed = False
                with self._lock:
                    items = list(self._handles.items())
                for ih, h in items:
                    try:
                        if not h.is_valid():
                            continue
                        st = h.status()
                        m = self._meta.get(ih) or {}

                        # Save .torrent once magnet finishes fetching metadata
                        if st.has_metadata and not m.get("metadata_saved"):
                            try:
                                ti = h.torrent_file()
                                if ti is not None:
                                    TORRENTS_DIR.mkdir(parents=True, exist_ok=True)
                                    ct = lt.create_torrent(ti)
                                    (TORRENTS_DIR / f"{ih}.torrent").write_bytes(lt.bencode(ct.generate()))
                                    m["name"] = ti.name() or m.get("name") or "Torrent"
                                    m["metadata_saved"] = True
                                    changed = True
                            except Exception:
                                pass

                        # Auto-stop seeding when 100% completed if enabled
                        is_done = (st.progress >= 0.9999 and st.has_metadata) or st.is_seeding
                        is_paused = bool(st.flags & lt.torrent_flags.paused)
                        if is_done and not is_paused and m.get("stop_on_complete", True) and not m.get("completed_stopped"):
                            h.unset_flags(lt.torrent_flags.auto_managed)
                            h.pause()
                            m["completed_stopped"] = True
                            m["paused"] = True
                            changed = True
                            emit_log(
                                "TORRENT",
                                f"ดาวน์โหลดบิทเสร็จสมบูรณ์ (หยุดปล่อยอัตโนมัติ): {st.name or m.get('name', ih)}",
                                level="ok",
                            )
                    except Exception:
                        pass
                if changed:
                    self._save_state()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------
    def get_settings(self) -> Dict[str, Any]:
        with self._lock:
            s = dict(self._settings)
        if not s.get("save_dir") or not Path(s["save_dir"]).exists():
            s["save_dir"] = str(get_download_dir())
        s["available"] = HAS_LIBTORRENT
        s["libtorrent_version"] = LIBTORRENT_VERSION
        return s

    def update_settings(self, **kwargs: Any) -> Dict[str, Any]:
        with self._lock:
            if "save_dir" in kwargs and kwargs["save_dir"]:
                self._settings["save_dir"] = str(kwargs["save_dir"])
            if "download_limit_kbps" in kwargs and kwargs["download_limit_kbps"] is not None:
                self._settings["download_limit_kbps"] = max(0, int(kwargs["download_limit_kbps"]))
            if "upload_limit_kbps" in kwargs and kwargs["upload_limit_kbps"] is not None:
                self._settings["upload_limit_kbps"] = max(0, int(kwargs["upload_limit_kbps"]))
            if "stop_on_complete" in kwargs and kwargs["stop_on_complete"] is not None:
                self._settings["stop_on_complete"] = bool(kwargs["stop_on_complete"])
            if "sequential_default" in kwargs and kwargs["sequential_default"] is not None:
                self._settings["sequential_default"] = bool(kwargs["sequential_default"])

            if self._session is not None:
                try:
                    self._session.apply_settings(
                        {
                            "download_rate_limit": int(self._settings["download_limit_kbps"]) * 1024,
                            "upload_rate_limit": int(self._settings["upload_limit_kbps"]) * 1024,
                        }
                    )
                except Exception:
                    pass
        self._save_state()
        return self.get_settings()

    # ------------------------------------------------------------------
    # Pending Intercept (from Extension .torrent / magnet:? clicks)
    # ------------------------------------------------------------------
    def create_pending_intercept(
        self,
        url: str,
        referer: str = "",
        user_agent: str = "",
        cookie_header: str = "",
    ) -> Dict[str, Any]:
        url = (url or "").strip()
        pending_id = uuid.uuid4().hex[:12]
        settings = self.get_settings()

        if url.lower().startswith("magnet:?"):
            preview = parse_magnet_preview(url)
            entry = {
                "pending_id": pending_id,
                "kind": "magnet",
                "magnet_uri": url,
                "torrent_bytes": None,
                "save_dir": settings["save_dir"],
                "stop_on_complete": settings["stop_on_complete"],
                "sequential": settings["sequential_default"],
                "created_at": time.time(),
                **preview,
            }
        else:
            # Download the small .torrent file into memory using browser cookies
            hdrs = {"User-Agent": user_agent or DEFAULT_UA}
            if referer:
                hdrs["Referer"] = referer
            if cookie_header:
                hdrs["Cookie"] = cookie_header
            r = requests.get(url, headers=hdrs, timeout=15, allow_redirects=True)
            r.raise_for_status()
            raw = r.content
            preview = inspect_torrent_bytes(raw)
            entry = {
                "pending_id": pending_id,
                "kind": "file",
                "magnet_uri": "",
                "torrent_bytes": raw,
                "save_dir": settings["save_dir"],
                "stop_on_complete": settings["stop_on_complete"],
                "sequential": settings["sequential_default"],
                "created_at": time.time(),
                **preview,
            }

        with self._lock:
            cutoff = time.time() - 1800
            for k in list(self._pending.keys()):
                if self._pending[k].get("created_at", 0) < cutoff:
                    self._pending.pop(k, None)
            self._pending[pending_id] = entry

        emit_log("TORRENT", f"รับงานบิทใหม่รอการยืนยัน: {entry['name']} ({entry['total_str']})", level="info")
        return self._public_pending(entry)

    def _public_pending(self, item: Dict[str, Any]) -> Dict[str, Any]:
        return {k: v for k, v in item.items() if k != "torrent_bytes"}

    def get_pending(self, pending_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            it = self._pending.get(pending_id)
            return self._public_pending(it) if it else None

    def pop_pending_raw(self, pending_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            return self._pending.pop(pending_id, None)

    def list_pending(self) -> List[Dict[str, Any]]:
        with self._lock:
            items = sorted(self._pending.values(), key=lambda x: x.get("created_at", 0), reverse=True)
            return [self._public_pending(x) for x in items]

    # ------------------------------------------------------------------
    # Add / Control Torrents
    # ------------------------------------------------------------------
    def add_torrent_bytes(
        self,
        raw_bytes: bytes,
        save_dir: str = "",
        selected_indices: Optional[List[int]] = None,
        sequential: bool = False,
        stop_on_complete: bool = True,
    ) -> Dict[str, Any]:
        sess = self._ensure_session()
        ti = lt.torrent_info(lt.bdecode(raw_bytes))
        target_dir = Path(save_dir) if save_dir else Path(self.get_settings()["save_dir"])
        target_dir.mkdir(parents=True, exist_ok=True)

        params = lt.add_torrent_params()
        params.ti = ti
        params.save_path = str(target_dir)
        if sequential:
            params.flags |= lt.torrent_flags.sequential_download

        handle = sess.add_torrent(params)
        ih = _info_hash_hex(handle)

        # Apply selective file download if caller passed selected_indices
        num_files = ti.num_files()
        if selected_indices is not None and num_files > 0:
            sel_set = set(int(i) for i in selected_indices)
            prios = [4 if i in sel_set else 0 for i in range(num_files)]
            handle.prioritize_files(prios)

        TORRENTS_DIR.mkdir(parents=True, exist_ok=True)
        (TORRENTS_DIR / f"{ih}.torrent").write_bytes(raw_bytes)

        with self._lock:
            self._handles[ih] = handle
            self._meta[ih] = {
                "info_hash": ih,
                "name": ti.name() or "Torrent",
                "magnet_uri": "",
                "save_dir": str(target_dir),
                "sequential": bool(sequential),
                "stop_on_complete": bool(stop_on_complete),
                "paused": False,
                "completed_stopped": False,
                "metadata_saved": True,
                "added_at": time.time(),
            }
        self._save_state()
        emit_log("TORRENT", f"เริ่มดาวน์โหลดบิท: {ti.name()} ({format_bytes(ti.total_size()) or ''})", level="ok")
        return {"ok": True, "info_hash": ih, "name": ti.name()}

    def add_magnet(
        self,
        magnet_uri: str,
        save_dir: str = "",
        sequential: bool = False,
        stop_on_complete: bool = True,
    ) -> Dict[str, Any]:
        uri = (magnet_uri or "").strip()
        if not uri.lower().startswith("magnet:?"):
            raise ValueError("ลิงก์ Magnet ไม่ถูกต้อง (ต้องขึ้นต้นด้วย magnet:?)")
        sess = self._ensure_session()
        target_dir = Path(save_dir) if save_dir else Path(self.get_settings()["save_dir"])
        target_dir.mkdir(parents=True, exist_ok=True)

        params = lt.parse_magnet_uri(uri)
        params.save_path = str(target_dir)
        if sequential:
            params.flags |= lt.torrent_flags.sequential_download

        handle = sess.add_torrent(params)
        ih = _info_hash_hex(handle)
        preview = parse_magnet_preview(uri)

        with self._lock:
            self._handles[ih] = handle
            self._meta[ih] = {
                "info_hash": ih,
                "name": preview["name"],
                "magnet_uri": uri,
                "save_dir": str(target_dir),
                "sequential": bool(sequential),
                "stop_on_complete": bool(stop_on_complete),
                "paused": False,
                "completed_stopped": False,
                "metadata_saved": False,
                "added_at": time.time(),
            }
        self._save_state()
        emit_log("TORRENT", f"เพิ่ม Magnet Link แล้ว: {preview['name']}", level="ok")
        return {"ok": True, "info_hash": ih, "name": preview["name"]}

    def confirm_pending(
        self,
        pending_id: str,
        save_dir: str = "",
        selected_indices: Optional[List[int]] = None,
        sequential: bool = False,
        stop_on_complete: bool = True,
    ) -> Dict[str, Any]:
        pend = self.pop_pending_raw(pending_id)
        if not pend:
            raise ValueError("ไม่พบรายการบิทที่รอยืนยัน")
        if pend.get("torrent_bytes"):
            return self.add_torrent_bytes(
                raw_bytes=pend["torrent_bytes"],
                save_dir=save_dir or pend.get("save_dir") or "",
                selected_indices=selected_indices,
                sequential=sequential,
                stop_on_complete=stop_on_complete,
            )
        return self.add_magnet(
            magnet_uri=pend.get("magnet_uri") or "",
            save_dir=save_dir or pend.get("save_dir") or "",
            sequential=sequential,
            stop_on_complete=stop_on_complete,
        )

    def pause(self, info_hash: str) -> bool:
        with self._lock:
            h = self._handles.get(info_hash)
            m = self._meta.get(info_hash)
        if not h or not h.is_valid():
            return False
        h.unset_flags(lt.torrent_flags.auto_managed)
        h.pause()
        if m is not None:
            m["paused"] = True
        self._save_state()
        return True

    def resume(self, info_hash: str) -> bool:
        with self._lock:
            h = self._handles.get(info_hash)
            m = self._meta.get(info_hash)
        if not h or not h.is_valid():
            return False
        h.set_flags(lt.torrent_flags.auto_managed)
        h.resume()
        if m is not None:
            m["paused"] = False
            # If user manually resumes after auto-stop, allow seeding
            m["completed_stopped"] = False
        self._save_state()
        return True

    def set_sequential(self, info_hash: str, enabled: bool) -> bool:
        with self._lock:
            h = self._handles.get(info_hash)
            m = self._meta.get(info_hash)
        if not h or not h.is_valid():
            return False
        if enabled:
            h.set_flags(lt.torrent_flags.sequential_download)
        else:
            h.unset_flags(lt.torrent_flags.sequential_download)
        if m is not None:
            m["sequential"] = bool(enabled)
        self._save_state()
        return True

    def remove(self, info_hash: str, delete_files: bool = False) -> bool:
        with self._lock:
            h = self._handles.pop(info_hash, None)
            m = self._meta.pop(info_hash, None)
            sess = self._session
        if h and sess is not None:
            try:
                if delete_files:
                    sess.remove_torrent(h, lt.session.delete_files)
                else:
                    sess.remove_torrent(h)
            except Exception:
                pass
        try:
            (TORRENTS_DIR / f"{info_hash}.torrent").unlink(missing_ok=True)
        except OSError:
            pass
        self._save_state()
        emit_log("TORRENT", f"ลบงานบิท: {(m or {}).get('name', info_hash)}", level="warn")
        return h is not None or m is not None

    def get_files(self, info_hash: str) -> List[Dict[str, Any]]:
        with self._lock:
            h = self._handles.get(info_hash)
        if not h or not h.is_valid():
            return []
        st = h.status()
        if not st.has_metadata:
            return []
        ti = h.torrent_file()
        fs = ti.files()
        progress_arr = h.file_progress()
        prios = h.get_file_priorities()
        out: List[Dict[str, Any]] = []
        for i in range(fs.num_files()):
            try:
                if fs.file_flags(i) & lt.file_storage.flag_pad_file:
                    continue
            except Exception:
                pass
            p = fs.file_path(i)
            if "\\.pad\\" in p or "/.pad/" in p:
                continue
            sz = int(fs.file_size(i))
            done = int(progress_arr[i]) if i < len(progress_arr) else 0
            pct = round((done / sz) * 100.0, 1) if sz > 0 else 100.0
            prio = int(prios[i]) if i < len(prios) else 4
            out.append(
                {
                    "index": i,
                    "path": p,
                    "size": sz,
                    "size_str": format_bytes(sz) or "0 B",
                    "progress": pct,
                    "priority": prio,
                    "selected": prio > 0,
                }
            )
        return out

    def set_file_priorities(self, info_hash: str, priorities: Dict[int, int]) -> bool:
        with self._lock:
            h = self._handles.get(info_hash)
        if not h or not h.is_valid() or not h.status().has_metadata:
            return False
        cur = list(h.get_file_priorities())
        for idx, p in priorities.items():
            idx_i = int(idx)
            if 0 <= idx_i < len(cur):
                cur[idx_i] = max(0, min(7, int(p)))
        h.prioritize_files(cur)
        return True

    def get_save_path(self, info_hash: str) -> Optional[Path]:
        with self._lock:
            m = self._meta.get(info_hash)
            h = self._handles.get(info_hash)
        base = Path(m["save_dir"]) if (m and m.get("save_dir")) else None
        if h and h.is_valid() and h.status().has_metadata and base:
            candidate = base / (h.status().name or "")
            if candidate.exists():
                return candidate
        return base

    # ------------------------------------------------------------------
    # Live Queue Snapshot
    # ------------------------------------------------------------------
    def list_torrents(self, status_filter: str = "all") -> List[Dict[str, Any]]:
        if HAS_LIBTORRENT and self._meta and self._session is None:
            try:
                self._ensure_session()
            except Exception:
                pass

        with self._lock:
            handles = list(self._handles.items())
            meta_snap = dict(self._meta)

        result: List[Dict[str, Any]] = []
        for ih, h in handles:
            try:
                if not h.is_valid():
                    continue
                st = h.status()
                m = meta_snap.get(ih) or {}
                is_paused = bool(st.flags & lt.torrent_flags.paused)
                is_seq = bool(st.flags & lt.torrent_flags.sequential_download)
                pct = round(min(100.0, max(0.0, st.progress * 100.0)), 1)
                total_wanted = int(st.total_wanted or 0)
                total_done = int(st.total_wanted_done or 0)
                dl_rate = int(st.download_rate or 0)
                ul_rate = int(st.upload_rate or 0)
                rem = max(0, total_wanted - total_done)
                eta = format_duration(rem / dl_rate) if (dl_rate > 0 and rem > 0 and not is_paused) else ("00:00" if pct >= 100 else "")

                if pct >= 100.0 and st.has_metadata:
                    ui_status = "completed" if is_paused else "seeding"
                    status_text = "เสร็จสมบูรณ์ ✓" if is_paused else "กำลังปล่อยไฟล์ (Seeding)"
                elif is_paused:
                    ui_status = "paused"
                    status_text = "หยุดชั่วคราว"
                else:
                    ui_status = "downloading"
                    status_text = STATE_LABELS_TH.get(int(st.state), "กำลังดาวน์โหลด")

                if status_filter and status_filter != "all" and ui_status != status_filter:
                    continue

                ratio = round((st.all_time_upload / max(1, st.all_time_download)), 2) if st.all_time_download > 0 else 0.0
                result.append(
                    {
                        "info_hash": ih,
                        "name": st.name or m.get("name") or "Torrent",
                        "status": ui_status,
                        "status_text": status_text,
                        "progress": pct,
                        "downloaded_bytes": total_done,
                        "downloaded_str": format_bytes(total_done) or "0 B",
                        "total_bytes": total_wanted,
                        "total_str": format_bytes(total_wanted) if total_wanted > 0 else "รอรับ Metadata...",
                        "dl_speed": f"{format_bytes(dl_rate)}/s" if dl_rate > 0 else "0 B/s",
                        "ul_speed": f"{format_bytes(ul_rate)}/s" if ul_rate > 0 else "0 B/s",
                        "eta": eta,
                        "seeds": int(st.num_seeds or 0),
                        "peers": int(st.num_peers or 0),
                        "ratio": ratio,
                        "has_metadata": bool(st.has_metadata),
                        "paused": is_paused,
                        "sequential": is_seq,
                        "stop_on_complete": bool(m.get("stop_on_complete", True)),
                        "save_dir": m.get("save_dir") or st.save_path or "",
                        "added_at": m.get("added_at", 0),
                    }
                )
            except Exception:
                pass

        result.sort(key=lambda x: x.get("added_at", 0), reverse=True)
        return result

    # ------------------------------------------------------------------
    # Torrent Creator (Create .torrent from File or Folder + Auto-Seed)
    # ------------------------------------------------------------------
    def start_create_torrent(
        self,
        source_path: str,
        output_dir: str = "",
        trackers: Optional[List[str]] = None,
        comment: str = "",
        private: bool = False,
        piece_size_kb: int = 0,
        torrent_format: str = "v1",  # "v1" | "hybrid" | "v2"
        start_seeding: bool = True,
    ) -> str:
        if not HAS_LIBTORRENT:
            raise RuntimeError("ยังไม่ได้ติดตั้ง libtorrent ในสภาพแวดล้อม Python")
        src = Path((source_path or "").strip())
        if not src.exists():
            raise ValueError("ไม่พบไฟล์หรือโฟลเดอร์ต้นทางที่ระบุ")

        out_dir = Path(output_dir.strip()) if output_dir and output_dir.strip() else src.parent
        out_dir.mkdir(parents=True, exist_ok=True)
        out_torrent = out_dir / f"{src.name}.torrent"

        job_id = uuid.uuid4().hex[:12]
        job: Dict[str, Any] = {
            "job_id": job_id,
            "status": "running",
            "progress": 0.0,
            "message": "กำลังสแกนไฟล์ต้นทาง...",
            "source_path": str(src),
            "torrent_path": str(out_torrent),
            "info_hash": "",
            "magnet_uri": "",
            "seeding": False,
            "error": None,
        }
        with self._lock:
            self._create_jobs[job_id] = job

        def _worker() -> None:
            try:
                fs = lt.file_storage()
                lt.add_files(fs, str(src))
                if fs.num_files() == 0:
                    raise ValueError("โฟลเดอร์ที่เลือกไม่มีไฟล์ใดๆ อยู่ภายใน")

                flags = 0
                fmt = (torrent_format or "v1").lower().strip()
                if fmt == "v1":
                    flags = lt.create_torrent.v1_only
                elif fmt == "v2":
                    flags = lt.create_torrent.v2_only

                piece_bytes = int(piece_size_kb or 0) * 1024
                ct = lt.create_torrent(fs, piece_bytes, flags)
                ct.set_creator("XT Downloader v4.9.0")
                if comment and comment.strip():
                    ct.set_comment(comment.strip())
                if private:
                    ct.set_priv(True)

                tier = 0
                for tr in trackers or []:
                    u = (tr or "").strip()
                    if u and u.startswith(("http://", "https://", "udp://", "wss://")):
                        ct.add_tracker(u, tier)
                        tier += 1

                total_pieces = max(1, ct.num_pieces())
                with self._lock:
                    job["message"] = f"กำลังคำนวณ Hash ชิ้นส่วนไฟล์ (0 / {total_pieces})..."

                def _on_piece(piece_idx: int) -> None:
                    pct = round(min(99.0, ((piece_idx + 1) / total_pieces) * 100.0), 1)
                    with self._lock:
                        job["progress"] = pct
                        job["message"] = f"กำลังคำนวณ Hash ชิ้นส่วนไฟล์ ({piece_idx + 1} / {total_pieces})..."

                lt.set_piece_hashes(ct, str(src.parent), _on_piece)
                raw = lt.bencode(ct.generate())

                # Avoid clobbering an unrelated file if needed — overwrite if same name
                out_torrent.write_bytes(raw)
                ti = lt.torrent_info(lt.bdecode(raw))
                magnet_uri = lt.make_magnet_uri(ti)
                try:
                    ih = str(ti.info_hashes().v1) if ti.info_hashes().has_v1() else str(ti.info_hashes().v2)
                except Exception:
                    ih = str(ti.info_hash())

                did_seed = False
                if start_seeding:
                    self.add_torrent_bytes(
                        raw_bytes=raw,
                        save_dir=str(src.parent),
                        selected_indices=None,
                        sequential=False,
                        stop_on_complete=False,
                    )
                    did_seed = True

                with self._lock:
                    job.update(
                        status="completed",
                        progress=100.0,
                        message=f"สร้างไฟล์ {out_torrent.name} สำเร็จ!" + (" (เริ่มปล่อยไฟล์ Seeding แล้ว)" if did_seed else ""),
                        torrent_path=str(out_torrent),
                        info_hash=ih,
                        magnet_uri=magnet_uri,
                        seeding=did_seed,
                    )
                emit_log(
                    "TORRENT",
                    f"สร้างไฟล์ .torrent สำเร็จ: {out_torrent}" + (" [กำลังปล่อยไฟล์ Seeding]" if did_seed else ""),
                    level="ok",
                )
            except Exception as exc:
                err_msg = str(exc) or "สร้างไฟล์ .torrent ไม่สำเร็จ"
                with self._lock:
                    job.update(status="error", error=err_msg, message=f"ผิดพลาด: {err_msg}")
                emit_log("TORRENT", f"สร้างไฟล์ .torrent ไม่สำเร็จ: {err_msg}", level="err")

        threading.Thread(target=_worker, daemon=True).start()
        return job_id

    def get_create_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            j = self._create_jobs.get(job_id)
            return dict(j) if j else None


torrent_manager = TorrentDownloadManager()
