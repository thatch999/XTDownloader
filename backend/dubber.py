import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import winreg
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore

import requests

try:
    import soundfile as sf
except ImportError:
    sf = None  # type: ignore

from backend.converter import get_media_duration
from backend.downloader import BASE_DIR, TEMP_DIR, ensure_ffmpeg, sanitize_filename
from backend.live_log import emit_log
from backend.paths import APP_DIR
from backend.project_store import get_project, make_project_id, save_project
from backend.stem_separator import detect_compute_device

FONTS_DIR = APP_DIR / "fonts"
CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")

ALLOWED_DUB_EXTS = {
    ".mp4",
    ".mkv",
    ".mov",
    ".avi",
    ".webm",
    ".flv",
    ".wmv",
    ".m4v",
}

THAI_VOICES = [
    {"id": "th-TH-NiwatNeural", "label": "นิวัฒน์ — เสียงผู้ชาย (Niwat Neural)"},
    {"id": "th-TH-PremwadeeNeural", "label": "เปรมวดี — เสียงผู้หญิง (Premwadee Neural)"},
]

PREFERRED_THAI_FONTS = [
    "Prompt",
    "Leelawadee UI",
    "Tahoma",
    "Cordia New",
    "Angsana New",
    "Browallia New",
    "Noto Sans Thai",
    "Sarabun",
    "Kanit",
    "TH Sarabun New",
    "TH SarabunPSK",
    "Segoe UI",
    "Arial",
]


def has_cjk(text: str) -> bool:
    return bool(CJK_RE.search(text or ""))


def strip_cjk_for_tts(text: str) -> str:
    """Remove any leftover Japanese/Chinese characters so Thai Edge-TTS never speaks Mandarin."""
    cleaned = CJK_RE.sub("", text or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def clamp_segment_durations(segments: List[Dict[str, Any]]) -> int:
    """Fix Whisper segments whose end timestamp stretches across long silences (e.g. 55s for 4 words)."""
    fixed_count = 0
    for idx, seg in enumerate(segments):
        st = max(0.0, float(seg.get("start", 0.0)))
        en = max(st + 0.5, float(seg.get("end", st + 2.0)))
        dur = en - st
        txt = str(seg.get("th") or seg.get("orig") or "").strip()
        # Reasonable speaking duration based on character count (min 2.4s, max 7.5s)
        est_max = max(2.4, min(7.5, len(txt) * 0.14 + 1.6))
        if dur > est_max:
            new_end = round(st + est_max, 2)
            # Never overlap next segment
            if idx + 1 < len(segments):
                next_st = float(segments[idx + 1].get("start", new_end))
                if next_st > st + 0.5:
                    new_end = min(new_end, round(next_st - 0.05, 2))
            seg["end"] = max(round(st + 0.5, 2), new_end)
            fixed_count += 1
    return fixed_count


def _gtx_translate_once(sess: requests.Session, text_in: str, sl: str = "auto") -> Optional[str]:
    for attempt in range(3):
        try:
            resp = sess.get(
                "https://translate.googleapis.com/translate_a/single",
                params={"client": "gtx", "sl": sl, "tl": "th", "dt": "t", "q": text_in},
                timeout=15,
            )
            if resp.status_code == 200:
                data = resp.json()
                if data and isinstance(data[0], list):
                    out = "".join(str(part[0]) for part in data[0] if part and part[0])
                    if out.strip():
                        return out.strip()
        except Exception:
            pass
        time.sleep(0.5 * (attempt + 1))
    return None


def _parse_json_string_list(raw: str, expected_len: int) -> Optional[List[str]]:
    txt = (raw or "").strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```[a-zA-Z]*\s*", "", txt)
        txt = re.sub(r"\s*```$", "", txt).strip()
    try:
        parsed = json.loads(txt)
        if isinstance(parsed, list) and len(parsed) == expected_len:
            return [str(x).strip() for x in parsed]
    except Exception:
        # Try extracting first JSON array from text
        m = re.search(r"\[[\s\S]*\]", txt)
        if m:
            try:
                parsed = json.loads(m.group(0))
                if isinstance(parsed, list) and len(parsed) == expected_len:
                    return [str(x).strip() for x in parsed]
            except Exception:
                pass
    return None


def _llm_translate_batch(
    sess: requests.Session,
    lines: List[str],
    engine: str,
    api_key: str,
    model: str,
    base_url: str,
    src_lang: str,
    custom_prompt: str = "",
    prev_context: Optional[List[Dict[str, str]]] = None,
) -> Optional[List[str]]:
    style_instructions = (custom_prompt or "").strip() or (
        "แปลเป็นภาษาไทยพูดที่เป็นธรรมชาติ เหมาะสำหรับพากย์เสียงและซับไตเติลภาพยนตร์\n"
        "- เลือกสรรพนามและน้ำเสียงให้สมจริงตามอารมณ์ฉาก\n"
        "- กระชับ อ่านง่าย พูดทันจังหวะ"
    )

    context_block = ""
    if prev_context:
        ctx_lines = [f"- {c['orig']} => {c['th']}" for c in prev_context[-4:]]
        context_block = (
            "\nบริบทประโยคก่อนหน้า (เพื่อรักษาความต่อเนื่องของเนื้อเรื่อง สรรพนาม และชื่อตัวละคร ห้ามนำมารวมในผลลัพธ์):\n"
            + "\n".join(ctx_lines)
            + "\n"
        )

    prompt = (
        f"คุณคือนักแปลบทพากย์และซับไตเติลภาพยนตร์มืออาชีพ (ภาษาต้นฉบับ: {src_lang})\n"
        f"คำสั่งและแนวทางการแปลจากผู้ใช้:\n{style_instructions}\n"
        f"{context_block}\n"
        "กฎบังคับทางเทคนิค (ต้องทำตามเคร่งครัด):\n"
        "- ห้ามมีตัวอักษรญี่ปุ่น (ฮิรางานะ/คาตาคานะ/คันจิ) หรือตัวอักษรจีนหลงเหลืออยู่แม้แต่ตัวเดียว (ชื่อคน/สถานที่ให้ทับศัพท์เป็นภาษาไทย)\n"
        f"- ต้องคืนผลลัพธ์เป็น JSON array ของสตริงภาษาไทยที่มีความยาวเท่ากับ {len(lines)} ตัวเป๊ะๆ ตามลำดับเดิมเท่านั้น ห้ามอธิบายหรือใส่ข้อความอื่นนอก JSON\n\n"
        f"Input JSON ({len(lines)} lines):\n{json.dumps(lines, ensure_ascii=False)}"
    )

    for attempt in range(3):
        try:
            if engine == "gemini":
                mdl = (model or "gemini-2.5-flash").strip()
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent"
                resp = sess.post(
                    url,
                    params={"key": api_key.strip()},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "temperature": 0.35,
                            "responseMimeType": "application/json",
                        },
                    },
                    timeout=60,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    cand = (data.get("candidates") or [{}])[0]
                    parts = (cand.get("content") or {}).get("parts") or []
                    text_out = "".join(p.get("text", "") for p in parts)
                    parsed = _parse_json_string_list(text_out, len(lines))
                    if parsed is not None:
                        return parsed
                else:
                    emit_log("TRANSLATE", f"Gemini HTTP {resp.status_code}: {resp.text[:140]}", level="warn")
            elif engine == "openai":
                burl = (base_url or "https://api.openai.com/v1").rstrip("/")
                mdl = (model or "gpt-4o-mini").strip()
                headers = {"Content-Type": "application/json"}
                if api_key and api_key.strip():
                    headers["Authorization"] = f"Bearer {api_key.strip()}"
                resp = sess.post(
                    f"{burl}/chat/completions",
                    headers=headers,
                    json={
                        "model": mdl,
                        "temperature": 0.35,
                        "messages": [
                            {"role": "system", "content": "You are a professional Thai movie dubbing & subtitle translator. Output ONLY a valid JSON array of Thai strings."},
                            {"role": "user", "content": prompt},
                        ],
                    },
                    timeout=60,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    text_out = data["choices"][0]["message"]["content"]
                    parsed = _parse_json_string_list(text_out, len(lines))
                    if parsed is not None:
                        return parsed
                else:
                    emit_log("TRANSLATE", f"OpenAI-API HTTP {resp.status_code}: {resp.text[:140]}", level="warn")
        except Exception as exc:
            emit_log("TRANSLATE", f"LLM retry {attempt + 1}: {exc}", level="warn")
        time.sleep(1.0 * (attempt + 1))
    return None


def resolve_translator_endpoint(cfg: Dict[str, Any]) -> tuple[str, str, str, str]:
    """Return normalized (engine_type, base_url, model, api_key) for any provider preset."""
    provider = str(cfg.get("engine") or "google").lower().strip()
    api_key = str(cfg.get("api_key") or "").strip()
    model = str(cfg.get("model") or "").strip()
    base_url = str(cfg.get("base_url") or "").strip()

    if provider == "gemini":
        return "gemini", "", model or "gemini-2.5-flash", api_key
    if provider == "openrouter":
        return "openai", "https://openrouter.ai/api/v1", model or "google/gemma-4-26b-a4b-it", api_key
    if provider == "lmstudio":
        return "openai", (base_url or "http://localhost:1234/v1").rstrip("/"), model, api_key or "lm-studio"
    if provider == "openai":
        return "openai", "https://api.openai.com/v1", model or "gpt-4o-mini", api_key
    if provider == "custom":
        return "openai", base_url.rstrip("/"), model, api_key
    return "google", "", "", ""


def fetch_lmstudio_models(base_url: str = "http://localhost:1234/v1") -> List[str]:
    burl = (base_url or "http://localhost:1234/v1").strip().rstrip("/")
    if not burl.startswith(("http://", "https://")):
        raise ValueError("Base URL ต้องขึ้นต้นด้วย http:// หรือ https:// (เช่น http://localhost:1234/v1)")
    resp = requests.get(f"{burl}/models", timeout=8)
    if resp.status_code != 200:
        raise RuntimeError(f"เชื่อมต่อ LM Studio ไม่ได้ (HTTP {resp.status_code}) กรุณาเปิด Local Server ใน LM Studio ก่อน")
    data = resp.json()
    models = [str(m.get("id")) for m in (data.get("data") or []) if m.get("id")]
    return models


def test_translator_connection(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Test API Key, Base URL, and Model ID with a 1-line Japanese -> Thai test translation."""
    provider = str(cfg.get("engine") or "google").lower().strip()
    eng_type, base_url, model, api_key = resolve_translator_endpoint(cfg)
    sess = requests.Session()
    sample_in = "おはようございます、今日はいい天気ですね。"

    if eng_type == "google":
        out = _gtx_translate_once(sess, sample_in, "ja")
        if not out:
            raise RuntimeError("เชื่อมต่อ Google Translate ไม่สำเร็จ")
        return {"ok": True, "provider": "google", "sample": out}

    if eng_type == "gemini":
        if not api_key:
            raise ValueError("กรุณากรอก Gemini API Key ก่อนทดสอบ")
    else:
        if not base_url.startswith(("http://", "https://")):
            raise ValueError("Base URL ไม่ถูกต้อง ต้องขึ้นต้นด้วย http:// หรือ https://")
        if not model:
            raise ValueError("กรุณาเลือกหรือกรอกชื่อโมเดลก่อนทดสอบ")
        if provider in ("openrouter", "openai") and not api_key:
            raise ValueError(f"กรุณากรอก API Key ของ {provider} ก่อนทดสอบ")

    custom_prompt = str(cfg.get("custom_prompt") or "").strip()
    res = _llm_translate_batch(sess, [sample_in], eng_type, api_key, model, base_url, "ja", custom_prompt=custom_prompt)
    if not res or not res[0]:
        raise RuntimeError("เชื่อมต่อ API ไม่ผ่าน กรุณาตรวจสอบ API Key / ชื่อโมเดล / เปิด Local Server ใน LM Studio")
    return {"ok": True, "provider": provider, "model": model, "sample": res[0]}


def translate_segments_to_thai(
    segments: List[Dict[str, Any]],
    detected_lang: str,
    translator_cfg: Optional[Dict[str, Any]] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> List[Dict[str, Any]]:
    """Translate segments to natural Thai using Gemini / OpenRouter / LM Studio / OpenAI / Google + CJK Guard."""
    cfg = translator_cfg or {}
    provider = str(cfg.get("engine") or "google").lower().strip()
    custom_prompt = str(cfg.get("custom_prompt") or "").strip()
    engine, base_url, model, api_key = resolve_translator_endpoint(cfg)

    if engine == "gemini" and not api_key:
        emit_log("TRANSLATE", "ยังไม่ได้ใส่ Gemini API Key — สลับไปใช้ Google Translate แทน", level="warn")
        engine = "google"
    elif engine == "openai":
        if not base_url.startswith(("http://", "https://")) or not model:
            emit_log("TRANSLATE", f"ตั้งค่า {provider} ไม่ครบ (URL หรือ Model) — สลับไปใช้ Google Translate แทน", level="warn")
            engine = "google"

    sess = requests.Session()
    sl = detected_lang if detected_lang and detected_lang != "auto" else "auto"
    total = len(segments)
    if total == 0:
        return segments

    emit_log("TRANSLATE", f"เริ่มแปล {total} ประโยคเป็นภาษาไทยด้วย: {provider.upper()} ({model or 'free'})")
    if custom_prompt and engine in ("gemini", "openai"):
        emit_log("TRANSLATE", f"ใช้ Custom Prompt: {custom_prompt.splitlines()[0][:70]}...")

    if engine in ("gemini", "openai"):
        batch_size = 25
        prev_context: List[Dict[str, str]] = []
        for start_i in range(0, total, batch_size):
            batch = segments[start_i : start_i + batch_size]
            orig_lines = [str(item.get("orig") or "").replace("\n", " ").strip() for item in batch]
            translated = _llm_translate_batch(
                sess,
                orig_lines,
                engine,
                api_key,
                model,
                base_url,
                sl,
                custom_prompt=custom_prompt,
                prev_context=prev_context,
            )
            if translated:
                for item, th_txt in zip(batch, translated):
                    item["th"] = th_txt
                prev_context = [
                    {"orig": str(item.get("orig") or ""), "th": str(item.get("th") or "")}
                    for item in batch[-4:]
                ]
            else:
                emit_log("TRANSLATE", f"ชุดที่ {start_i + 1}-{min(total, start_i + batch_size)} ใช้ fallback Google Translate", level="warn")
                for item in batch:
                    res = _gtx_translate_once(sess, str(item.get("orig") or ""), sl)
                    item["th"] = res if res else str(item.get("orig") or "")
                    time.sleep(0.12)
                prev_context = [
                    {"orig": str(item.get("orig") or ""), "th": str(item.get("th") or "")}
                    for item in batch[-4:]
                ]

            if progress_cb:
                progress_cb(min(total, start_i + batch_size), total)
            time.sleep(0.25)
    else:
        # Upgraded Google Translate batching with polite pacing
        batch_size = 12
        for start_i in range(0, total, batch_size):
            batch = segments[start_i : start_i + batch_size]
            joined = "\n".join(str(item.get("orig") or "").replace("\n", " ").strip() for item in batch)
            res_txt = _gtx_translate_once(sess, joined, sl)
            translated_lines: Optional[List[str]] = None
            if res_txt:
                parts = [p.strip() for p in res_txt.splitlines() if p.strip()]
                if len(parts) == len(batch):
                    translated_lines = parts

            if translated_lines:
                for item, th_txt in zip(batch, translated_lines):
                    item["th"] = th_txt
            else:
                for item in batch:
                    res = _gtx_translate_once(sess, str(item.get("orig") or ""), sl)
                    item["th"] = res if res else str(item.get("orig") or "")
                    time.sleep(0.15)

            if progress_cb:
                progress_cb(min(total, start_i + batch_size), total)
            time.sleep(0.25)

    # CJK Guard: detect any leftover Japanese/Chinese characters & force re-translation
    cjk_indices = [i for i, seg in enumerate(segments) if has_cjk(str(seg.get("th") or ""))]
    if cjk_indices:
        emit_log("CJK-GUARD", f"พบ {len(cjk_indices)} ประโยคที่ยังมีอักษรญี่ปุ่น/จีนหลงเหลือ — กำลังบังคับแปลซ้ำ...", level="warn")
        fixed = 0
        for idx in cjk_indices:
            seg = segments[idx]
            retry_src = str(seg.get("th") or seg.get("orig") or "")
            res = _gtx_translate_once(sess, retry_src, "auto")
            if res and not has_cjk(res):
                seg["th"] = res
                fixed += 1
            else:
                # Try translating original with explicit 'ja' / 'zh-CN' if auto failed
                res2 = _gtx_translate_once(sess, str(seg.get("orig") or ""), sl if sl != "auto" else "ja")
                if res2 and not has_cjk(res2):
                    seg["th"] = res2
                    fixed += 1
                elif res:
                    seg["th"] = res
            time.sleep(0.18)
        remaining_cjk = sum(1 for s in segments if has_cjk(str(s.get("th") or "")))
        emit_log(
            "CJK-GUARD",
            f"แก้ไขสำเร็จ {fixed}/{len(cjk_indices)} ประโยค (คงเหลือที่มีอักษร CJK: {remaining_cjk})",
            level="ok" if remaining_cjk == 0 else "warn",
        )

    return segments


def list_thai_fonts() -> List[str]:
    """Return a clean list of Thai-capable fonts installed on Windows."""
    installed = set()
    reg_paths = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"),
    ]
    for root, path in reg_paths:
        try:
            with winreg.OpenKey(root, path) as key:
                count = winreg.QueryInfoKey(key)[1]
                for i in range(count):
                    name, _, _ = winreg.EnumValue(key, i)
                    # Strip "(TrueType)" / "Bold" / "Italic"
                    clean = re.sub(r"\s*\([^)]*\)\s*$", "", name).strip()
                    clean = re.sub(
                        r"\s+(Regular|Bold|Italic|Light|Medium|SemiBold|Semilight|Black|Thin)$",
                        "",
                        clean,
                        flags=re.IGNORECASE,
                    ).strip()
                    if clean:
                        installed.add(clean)
        except OSError:
            pass

    result: List[str] = []
    # Always include bundled Prompt font first if present in fonts/
    if FONTS_DIR.exists() and any(FONTS_DIR.glob("Prompt-*.ttf")):
        result.append("Prompt")

    # Put preferred Thai fonts that exist on system next
    for f in PREFERRED_THAI_FONTS:
        if any(f.lower() == x.lower() for x in installed):
            if not any(f.lower() == r.lower() for r in result):
                result.append(f)

    # Also include any installed font containing Thai-related keywords
    thai_keywords = ("thai", "sarabun", "kanit", "prompt", "mitr", "mali", "chakra", "bai jamjuree", "ibm plex sans thai", "angsana", "cordia", "browallia", "leelawadee", "upc", "angsana")
    for x in sorted(installed):
        if any(k in x.lower() for k in thai_keywords):
            if not any(x.lower() == r.lower() for r in result):
                result.append(x)

    if not result:
        result = ["Leelawadee UI", "Tahoma", "Segoe UI", "Arial"]
    return result


def get_video_info(filepath: Path) -> Dict[str, Any]:
    """Return width, height, duration using ffprobe."""
    ensure_ffmpeg()
    ffprobe = shutil.which("ffprobe")
    width, height = 1280, 720
    dur = get_media_duration(filepath)
    if ffprobe:
        try:
            res = subprocess.run(
                [
                    ffprobe,
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=width,height",
                    "-of",
                    "csv=s=x:p=0",
                    str(filepath),
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )
            val = res.stdout.strip()
            if "x" in val:
                w_s, h_s = val.split("x", 1)
                width, height = int(w_s), int(h_s)
        except Exception:
            pass
    return {"width": width, "height": height, "duration": dur}


def _fmt_srt_time(sec: float) -> str:
    sec = max(0.0, sec)
    ms = int(round((sec - int(sec)) * 1000))
    total = int(sec)
    if ms >= 1000:
        total += 1
        ms = 0
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _fmt_ass_time(sec: float) -> str:
    sec = max(0.0, sec)
    cs = int(round((sec - int(sec)) * 100))
    total = int(sec)
    if cs >= 100:
        total += 1
        cs = 0
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _hex_to_ass_color(hex_color: str, alpha_hex: str = "00") -> str:
    c = (hex_color or "#FFFFFF").strip().lstrip("#")
    if len(c) != 6:
        c = "FFFFFF"
    r, g, b = c[0:2], c[2:4], c[4:6]
    return f"&H{alpha_hex}{b}{g}{r}".upper()


def build_srt_content(segments: List[Dict[str, Any]]) -> str:
    lines: List[str] = []
    idx = 1
    for seg in segments:
        text = str(seg.get("th") or seg.get("orig") or "").strip()
        if not text:
            continue
        st = _fmt_srt_time(float(seg.get("start", 0.0)))
        en = _fmt_srt_time(float(seg.get("end", 0.0)))
        lines.append(f"{idx}\n{st} --> {en}\n{text}\n")
        idx += 1
    return "\ufeff" + "\n".join(lines)


def build_ass_content(
    segments: List[Dict[str, Any]],
    style: Dict[str, Any],
    width: int = 1280,
    height: int = 720,
) -> str:
    font_name = str(style.get("font_name") or "Prompt")
    # Scale font_size (defined relative to 720p preview) to actual video height
    scale = height / 720.0
    base_size = float(style.get("font_size") or 34)
    scaled_size = max(14, int(round(base_size * scale)))

    primary_col = _hex_to_ass_color(str(style.get("text_color") or "#FFFFFF"), "00")

    # Background / Black Bar mode: "none" | "box" | "rounded" | "bar"
    bg_mode = str(style.get("bg_mode") or "").lower().strip()
    if bg_mode not in ("none", "box", "rounded", "bar"):
        bg_mode = "box" if bool(style.get("bg_box", False)) else "none"

    bg_opacity = max(10, min(int(style.get("bg_opacity", 75)), 100))
    ass_alpha_int = max(0, min(255, int(round((100 - bg_opacity) / 100.0 * 255))))
    ass_alpha_hex = f"{ass_alpha_int:02X}"
    bg_color_hex = str(style.get("bg_color") or "#000000")
    bg_ass_col = _hex_to_ass_color(bg_color_hex, ass_alpha_hex)
    bg_bgr_only = _hex_to_ass_color(bg_color_hex, "00")[4:]  # BBGGRR
    bg_padding = max(4.0, min(float(style.get("bg_padding", 10.0)), 28.0)) * scale

    outline_w = max(0.0, min(float(style.get("outline", 2.5)), 8.0)) * scale

    if bg_mode in ("box", "rounded"):
        # In ASS BorderStyle=3 (Opaque Box), OutlineColour controls the box fill and Outline controls padding
        border_style = 3
        style_outline_col = bg_ass_col
        style_back_col = bg_ass_col
        style_outline_w = bg_padding
        style_shadow_w = 0.0
    else:
        border_style = 1
        style_outline_col = "&H00000000"
        style_back_col = "&H64000000"
        style_outline_w = outline_w
        style_shadow_w = max(0.5, 1.5 * scale) if outline_w > 0 else 0.0

    pos_x_pct = max(5.0, min(float(style.get("pos_x", 50.0)), 95.0))
    pos_y_pct = max(5.0, min(float(style.get("pos_y", 88.0)), 95.0))
    pos_x = int(round((pos_x_pct / 100.0) * width))
    pos_y = int(round((pos_y_pct / 100.0) * height))

    header = f"""[Script Info]
Title: XT Downloader Thai Subtitles
ScriptType: v4.00+
WrapStyle: 0
ScaledBorderAndShadow: yes
PlayResX: {width}
PlayResY: {height}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: ThaiSub,{font_name},{scaled_size},{primary_col},&H000000FF,{style_outline_col},{style_back_col},0,0,0,0,100,100,0,0,{border_style},{style_outline_w:.1f},{style_shadow_w:.1f},5,20,20,20,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    event_lines: List[str] = []
    for seg in segments:
        raw_text = str(seg.get("th") or seg.get("orig") or "").strip()
        if not raw_text:
            continue
        safe_text = raw_text.replace("\r", "").replace("\n", "\\N")
        st = _fmt_ass_time(float(seg.get("start", 0.0)))
        en = _fmt_ass_time(float(seg.get("end", 0.0)))

        # Full-width Cinema Black Bar drawn on Layer 0 behind the text (Layer 1)
        if bg_mode == "bar":
            line_count = max(1, safe_text.count("\\N") + 1)
            bar_h = int(round(line_count * scaled_size * 1.35 + bg_padding * 2))
            bar_top = max(0, min(height - bar_h, int(round(pos_y - bar_h / 2))))
            event_lines.append(
                f"Dialogue: 0,{st},{en},ThaiSub,,0,0,0,,"
                f"{{\\an7\\pos(0,{bar_top})\\bord0\\shad0\\1c&H{bg_bgr_only}&\\1a&H{ass_alpha_hex}&\\p1}}"
                f"m 0 0 l {width} 0 {width} {bar_h} 0 {bar_h}{{\\p0}}"
            )

        event_lines.append(
            f"Dialogue: 1,{st},{en},ThaiSub,,0,0,0,,{{\\an5\\pos({pos_x},{pos_y})}}{safe_text}"
        )

    return "\ufeff" + header + "\n".join(event_lines) + "\n"


def _has_nvenc(ffmpeg_bin: str) -> bool:
    try:
        res = subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return "h264_nvenc" in (res.stdout or "")
    except Exception:
        return False


class DubberManager:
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

    def cleanup_stale(self, max_age_seconds: int = 3600) -> None:
        now = time.time()
        to_remove: List[str] = []
        with self._lock:
            for tid, task in self._tasks.items():
                if now - task.get("created_at", now) > max_age_seconds:
                    to_remove.append(tid)
        for tid in to_remove:
            self.cleanup_task(tid)

    def cleanup_task(self, task_id: str) -> None:
        task_dir = TEMP_DIR / f"dub_{task_id}"
        if task_dir.exists():
            shutil.rmtree(task_dir, ignore_errors=True)
        with self._lock:
            self._tasks.pop(task_id, None)

    def create_task_dir(self) -> tuple[str, Path]:
        self.cleanup_stale()
        task_id = uuid.uuid4().hex[:12]
        task_dir = TEMP_DIR / f"dub_{task_id}"
        task_dir.mkdir(parents=True, exist_ok=True)
        return task_id, task_dir

    # -----------------------------------------------------------------------
    # Stage 1: Transcribe + Translate
    # -----------------------------------------------------------------------
    def start_transcribe(
        self,
        task_id: str,
        task_dir: Path,
        video_path: Path,
        original_name: str,
        source_lang: str = "auto",
        whisper_model: str = "medium",
        use_vad: bool = True,
        isolate_vocals: bool = False,
        is_local: bool = False,
        translator_cfg: Optional[Dict[str, Any]] = None,
    ) -> str:
        if whisper_model not in ("base", "small", "medium", "large-v3-turbo"):
            whisper_model = "medium"

        device, device_label = detect_compute_device()
        base_title = Path(original_name).stem or "movie"
        project_id = make_project_id(str(video_path) if is_local else "", base_title)

        with self._lock:
            self._tasks[task_id] = {
                "task_id": task_id,
                "project_id": project_id,
                "phase": "transcribe",
                "status": "queued",
                "progress": 0.0,
                "device": device_label,
                "message": "กำลังเตรียมไฟล์หนังเพื่อถอดเสียง...",
                "video_path": str(video_path),
                "is_local": is_local,
                "base_title": base_title,
                "video_width": 1280,
                "video_height": 720,
                "duration": 0.0,
                "detected_lang": source_lang,
                "segments": [],
                "sub_style": {},
                "sub_offset": 0.0,
                "output_path": None,
                "output_filename": None,
                "saved_local_path": None,
                "thai_audio_path": None,
                "error": None,
                "created_at": time.time(),
            }

        thread = threading.Thread(
            target=self._run_transcribe,
            args=(
                task_id,
                task_dir,
                video_path,
                source_lang,
                whisper_model,
                device,
                device_label,
                use_vad,
                isolate_vocals,
                translator_cfg or {},
            ),
            daemon=True,
        )
        thread.start()
        return task_id

    def _run_transcribe(
        self,
        task_id: str,
        task_dir: Path,
        video_path: Path,
        source_lang: str,
        whisper_model: str,
        device: str,
        device_label: str,
        use_vad: bool = True,
        isolate_vocals: bool = False,
        translator_cfg: Optional[Dict[str, Any]] = None,
    ) -> None:
        try:
            ensure_ffmpeg()
            ffmpeg_bin = shutil.which("ffmpeg")
            if not ffmpeg_bin:
                raise RuntimeError("ไม่พบเครื่องมือ FFmpeg ในระบบ")

            self._update_task(
                task_id,
                status="processing",
                progress=5.0,
                message="กำลังตรวจสอบขนาดวิดีโอและดึงแทร็กเสียง...",
            )
            emit_log("DUB", f"เริ่มงานถอดเสียง [{task_id}] ไฟล์: {video_path.name}")
            vinfo = get_video_info(video_path)
            dur = vinfo["duration"]
            emit_log("FFMPEG", f"ขนาดวิดีโอ {vinfo['width']}x{vinfo['height']} | ความยาว {dur:.1f} วินาที — กำลังดึงเสียง...")
            self._update_task(
                task_id,
                video_width=vinfo["width"],
                video_height=vinfo["height"],
                duration=dur,
            )

            speech_wav = task_dir / "speech_16k.wav"

            if isolate_vocals:
                # Extract 44.1k stereo first -> isolate vocals via Demucs -> downsample to 16k mono
                raw_44k = task_dir / "pre_44k.wav"
                subprocess.run(
                    [
                        ffmpeg_bin, "-y", "-i", str(video_path),
                        "-vn", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(raw_44k),
                    ],
                    check=True,
                    capture_output=True,
                )
                self._update_task(
                    task_id,
                    progress=8.0,
                    message=f"กำลังแยกเสียงพูดออกจากดนตรี/เอฟเฟกต์ (Demucs บน {device_label}) ก่อนถอดเสียง...",
                )
                emit_log("DEMUCS", f"กำลังแยกเสียงพูดก่อนส่งเข้า Whisper บน {device_label}...")
                demucs_pre = task_dir / "demucs_pre"
                env = os.environ.copy()
                env["PYTHONUTF8"] = "1"
                env["PATH"] = str(Path(ffmpeg_bin).parent) + os.pathsep + env.get("PATH", "")
                with self._gpu_lock:
                    d_res = subprocess.run(
                        [
                            sys.executable, "-m", "demucs.separate",
                            "-d", device, "-n", "htdemucs", "--two-stems", "vocals",
                            "-o", str(demucs_pre), str(raw_44k),
                        ],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        env=env,
                    )
                vocals_p = demucs_pre / "htdemucs" / "pre_44k" / "vocals.wav"
                src_for_16k = vocals_p if (d_res.returncode == 0 and vocals_p.exists()) else raw_44k
                ext_res = subprocess.run(
                    [
                        ffmpeg_bin, "-y", "-i", str(src_for_16k),
                        "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(speech_wav),
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                raw_44k.unlink(missing_ok=True)
                shutil.rmtree(demucs_pre, ignore_errors=True)
            else:
                ext_res = subprocess.run(
                    [
                        ffmpeg_bin,
                        "-y",
                        "-i",
                        str(video_path),
                        "-vn",
                        "-ac",
                        "1",
                        "-ar",
                        "16000",
                        "-c:a",
                        "pcm_s16le",
                        str(speech_wav),
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )

            if ext_res.returncode != 0 or not speech_wav.exists():
                raise RuntimeError("ไม่สามารถดึงแทร็กเสียงจากไฟล์วิดีโอนี้ได้")

            # Load faster-whisper (try CUDA first, gracefully fallback to CPU if cuDNN missing)
            from faster_whisper import WhisperModel

            self._update_task(
                task_id,
                progress=12.0,
                message=f"กำลังโหลดโมเดล Whisper ({whisper_model}) บน {device_label}...",
            )
            emit_log("WHISPER", f"กำลังโหลดโมเดล {whisper_model} บน {device_label}...")

            with self._gpu_lock:
                model = None
                actual_device = device_label
                if device == "cuda":
                    try:
                        model = WhisperModel(whisper_model, device="cuda", compute_type="float16")
                    except Exception as cuda_exc:
                        emit_log("WHISPER", f"CUDA fallback -> CPU ({cuda_exc})", level="warn")
                        model = None
                if model is None:
                    actual_device = "CPU (int8)"
                    model = WhisperModel(whisper_model, device="cpu", compute_type="int8")

                vad_desc = "เปิด VAD อ่อนโยนสำหรับหนัง" if use_vad else "ปิด VAD (ถอดทุกเสียง)"
                emit_log("WHISPER", f"พร้อมถอดเสียงบน {actual_device} | ภาษา: {source_lang} | {vad_desc}")
                self._update_task(
                    task_id,
                    device=actual_device,
                    progress=18.0,
                    message=f"กำลังถอดเสียงพูดด้วย Whisper ({whisper_model}) บน {actual_device}...",
                )

                lang_arg = None if (not source_lang or source_lang == "auto") else source_lang
                audio_np, _ = sf.read(str(speech_wav), dtype="float32")
                if audio_np.ndim > 1:
                    audio_np = audio_np.mean(axis=1)

                transcribe_kwargs: Dict[str, Any] = {
                    "language": lang_arg,
                    "beam_size": 5,
                    "word_timestamps": True,
                    "condition_on_previous_text": False,
                    "no_speech_threshold": 0.45,
                    "vad_filter": use_vad,
                }
                if use_vad:
                    transcribe_kwargs["vad_parameters"] = {
                        "threshold": 0.25,
                        "min_speech_duration_ms": 120,
                        "min_silence_duration_ms": 400,
                        "speech_pad_ms": 200,
                    }

                raw_segments, info = model.transcribe(audio_np, **transcribe_kwargs)

                detected_lang = getattr(info, "language", source_lang) or source_lang
                collected: List[Dict[str, Any]] = []
                for idx, seg in enumerate(raw_segments):
                    txt = (seg.text or "").strip()
                    if not txt:
                        continue
                    # Use tight word-level start/end timestamps when available so subs never linger over silence!
                    words = getattr(seg, "words", None) or []
                    if words:
                        w_start = float(getattr(words[0], "start", seg.start))
                        w_end = float(getattr(words[-1], "end", seg.end))
                    else:
                        w_start = float(seg.start)
                        w_end = float(seg.end)
                    collected.append(
                        {
                            "id": idx + 1,
                            "start": round(w_start, 2),
                            "end": round(max(w_start + 0.4, w_end), 2),
                            "orig": txt,
                            "th": txt,
                        }
                    )
                    if dur > 0:
                        pct = 18.0 + min(1.0, float(seg.end) / dur) * 48.0
                        self._update_task(
                            task_id,
                            progress=round(pct, 1),
                            message=f"กำลังถอดเสียง... ({len(collected)} ประโยค)",
                        )
                    if len(collected) <= 3 or len(collected) % 10 == 0:
                        preview_txt = txt[:60] + ("..." if len(txt) > 60 else "")
                        emit_log("WHISPER", f"[{seg.start:.1f}s - {seg.end:.1f}s] #{len(collected)}: {preview_txt}")

            speech_wav.unlink(missing_ok=True)

            if not collected:
                raise RuntimeError("ไม่พบเสียงพูดในไฟล์วิดีโอนี้")

            # Translate to Thai (Gemini / OpenAI-compatible / Google Translate + CJK Guard)
            self._update_task(
                task_id,
                detected_lang=detected_lang,
                progress=68.0,
                message=f"กำลังแปลบทพูด {len(collected)} ประโยคเป็นภาษาไทย...",
            )

            if detected_lang != "th":
                def _on_tr_prog(done_n: int, tot_n: int) -> None:
                    pct = 68.0 + (done_n / max(1, tot_n)) * 30.0
                    self._update_task(
                        task_id,
                        progress=round(pct, 1),
                        message=f"กำลังแปลเป็นภาษาไทย... ({done_n}/{tot_n})",
                    )

                translate_segments_to_thai(
                    collected,
                    detected_lang=detected_lang,
                    translator_cfg=translator_cfg,
                    progress_cb=_on_tr_prog,
                )

            clamped = clamp_segment_durations(collected)
            if clamped > 0:
                emit_log("DUB", f"ปรับตัดหางเวลาซับที่ค้างยาวเกินจริงอัตโนมัติ {clamped} ประโยค", level="ok")

            # Auto-save project right after transcription & translation!
            cur_task = self.get_task(task_id) or {}
            saved_rec = save_project(
                project_id=cur_task.get("project_id"),
                base_title=cur_task.get("base_title") or "movie",
                video_path=str(video_path),
                is_local=bool(cur_task.get("is_local", False)),
                video_width=int(cur_task.get("video_width") or 1280),
                video_height=int(cur_task.get("video_height") or 720),
                duration=float(cur_task.get("duration") or dur),
                detected_lang=detected_lang,
                segments=collected,
            )

            self._update_task(
                task_id,
                project_id=saved_rec["project_id"],
                status="transcribed",
                progress=100.0,
                segments=collected,
                message=f"ถอดเสียงและแปลไทยเสร็จสมบูรณ์ + บันทึกเซฟอัตโนมัติแล้ว ({len(collected)} ประโยค)",
            )
            emit_log("SAVE", f"บันทึกเซฟโปรเจกต์อัตโนมัติ: {saved_rec['base_title']} ({len(collected)} ประโยค)", level="ok")
            emit_log("DUB", f"ถอดเสียงและแปลไทยเสร็จสมบูรณ์! รวม {len(collected)} ประโยค (ภาษา: {detected_lang})", level="ok")
        except Exception as exc:
            emit_log("DUB", f"ข้อผิดพลาด: {exc}", level="error")
            self._update_task(
                task_id,
                status="error",
                message="ถอดเสียง/แปลภาษาไม่สำเร็จ",
                error=str(exc),
            )

    def start_retranslate(
        self,
        task_id: str,
        segments: List[Dict[str, Any]],
        translator_cfg: Dict[str, Any],
    ) -> None:
        task = self.get_task(task_id)
        if not task:
            raise ValueError("ไม่พบงานนี้")
        detected_lang = str(task.get("detected_lang") or "auto")
        self._update_task(
            task_id,
            phase="retranslate",
            status="processing",
            progress=5.0,
            error=None,
            message="กำลังแปลบทพูดใหม่เป็นภาษาไทย...",
        )

        def _worker() -> None:
            try:
                segs_copy = [dict(s) for s in segments]

                def _cb(done_n: int, tot_n: int) -> None:
                    pct = 5.0 + (done_n / max(1, tot_n)) * 93.0
                    self._update_task(
                        task_id,
                        progress=round(pct, 1),
                        message=f"กำลังแปลบทพูดใหม่... ({done_n}/{tot_n})",
                    )

                translate_segments_to_thai(segs_copy, detected_lang, translator_cfg, _cb)
                cur_t = self.get_task(task_id) or {}
                save_project(
                    project_id=cur_t.get("project_id"),
                    base_title=cur_t.get("base_title") or "movie",
                    video_path=str(cur_t.get("video_path") or ""),
                    is_local=bool(cur_t.get("is_local", False)),
                    video_width=int(cur_t.get("video_width") or 1280),
                    video_height=int(cur_t.get("video_height") or 720),
                    duration=float(cur_t.get("duration") or 0.0),
                    detected_lang=detected_lang,
                    segments=segs_copy,
                )
                self._update_task(
                    task_id,
                    status="transcribed",
                    progress=100.0,
                    segments=segs_copy,
                    message=f"แปลบทพูดใหม่และบันทึกเซฟอัตโนมัติแล้ว ({len(segs_copy)} ประโยค)",
                )
                emit_log("TRANSLATE", f"แปลบทพูดใหม่และเซฟเสร็จสมบูรณ์ {len(segs_copy)} ประโยค!", level="ok")
            except Exception as exc:
                emit_log("TRANSLATE", f"แปลบทพูดใหม่ไม่สำเร็จ: {exc}", level="error")
                self._update_task(
                    task_id,
                    status="error",
                    message="แปลบทพูดใหม่ไม่สำเร็จ",
                    error=str(exc),
                )

        threading.Thread(target=_worker, daemon=True).start()

    def load_saved_project(self, project_id: str) -> Dict[str, Any]:
        proj = get_project(project_id)
        if not proj:
            raise ValueError("ไม่พบโปรเจกต์ที่บันทึกไว้")
        task_id, _ = self.create_task_dir()
        vp = proj.get("video_path") or ""
        video_exists = bool(vp and Path(vp).exists())
        audio_p = proj.get("thai_audio_path")
        has_audio = bool(audio_p and Path(audio_p).exists())

        # Automatically trim abnormally long lingering subtitle durations in older saves too!
        loaded_segs = proj.get("segments") or []
        clamped = clamp_segment_durations(loaded_segs)
        if clamped > 0:
            proj["segments"] = loaded_segs
            emit_log("SAVE", f"ปรับแก้ซับค้างยาวเกินจริงอัตโนมัติ {clamped} ประโยคให้ขึ้นตรงจังหวะพูด!", level="ok")

        with self._lock:
            self._tasks[task_id] = {
                "task_id": task_id,
                "project_id": proj["project_id"],
                "phase": "loaded",
                "status": "transcribed",
                "progress": 100.0,
                "device": "Saved Project",
                "message": f"โหลดเซฟสำเร็จ: {proj['base_title']}",
                "video_path": vp,
                "is_local": video_exists,
                "base_title": proj.get("base_title") or "movie",
                "video_width": int(proj.get("video_width") or 1280),
                "video_height": int(proj.get("video_height") or 720),
                "duration": float(proj.get("duration") or 0.0),
                "detected_lang": proj.get("detected_lang") or "auto",
                "segments": proj.get("segments") or [],
                "sub_style": proj.get("sub_style") or {},
                "sub_offset": float(proj.get("sub_offset") or 0.0),
                "dub_options": proj.get("dub_options") or {},
                "output_path": None,
                "output_filename": None,
                "saved_local_path": proj.get("saved_output_path"),
                "thai_audio_path": audio_p if has_audio else None,
                "error": None,
                "created_at": time.time(),
            }
        emit_log("SAVE", f"โหลดโปรเจกต์จากเซฟ: {proj['base_title']} ({len(proj.get('segments') or [])} ประโยค)", level="ok")
        return {
            "task_id": task_id,
            "project": proj,
            "video_exists": video_exists,
            "has_thai_audio": has_audio,
        }

    # -----------------------------------------------------------------------
    # Stage 2: Render Dubbed & Subtitled Movie
    # -----------------------------------------------------------------------
    def start_render(
        self,
        task_id: str,
        segments: List[Dict[str, Any]],
        sub_style: Dict[str, Any],
        render_opts: Dict[str, Any],
    ) -> None:
        task = self.get_task(task_id)
        if not task:
            raise ValueError("ไม่พบงานนี้")
        task_dir = TEMP_DIR / f"dub_{task_id}"
        video_path = Path(task["video_path"])
        if not video_path.exists():
            raise ValueError("ไม่พบไฟล์วิดีโอต้นฉบับ")

        self._update_task(
            task_id,
            phase="render",
            status="processing",
            progress=2.0,
            segments=segments,
            error=None,
            output_path=None,
            message="กำลังเริ่มกระบวนการสร้างไฟล์หนังพากย์ไทย + ซับไทย...",
        )

        thread = threading.Thread(
            target=self._run_render,
            args=(task_id, task_dir, video_path, task, segments, sub_style, render_opts),
            daemon=True,
        )
        thread.start()

    def _run_render(
        self,
        task_id: str,
        task_dir: Path,
        video_path: Path,
        task_meta: Dict[str, Any],
        segments: List[Dict[str, Any]],
        sub_style: Dict[str, Any],
        render_opts: Dict[str, Any],
    ) -> None:
        try:
            ensure_ffmpeg()
            ffmpeg_bin = shutil.which("ffmpeg")
            if not ffmpeg_bin:
                raise RuntimeError("ไม่พบเครื่องมือ FFmpeg ในระบบ")

            enable_dub = bool(render_opts.get("enable_dub", True))
            enable_sub = bool(render_opts.get("enable_sub", True))
            reuse_saved_audio = bool(render_opts.get("reuse_saved_audio", False))
            voice = str(render_opts.get("voice") or "th-TH-NiwatNeural")
            keep_bgm = bool(render_opts.get("keep_bgm", True))
            bgm_volume = max(0.0, min(float(render_opts.get("bgm_volume", 0.75)), 1.0))
            save_next_to_source = bool(render_opts.get("save_next_to_source", False))
            output_mode = str(render_opts.get("output_mode") or "mkv_soft")
            if output_mode not in ("mkv_soft", "mp4_soft", "mp4_hard", "audio_only"):
                output_mode = "mkv_soft"

            width = int(task_meta.get("video_width") or 1280)
            height = int(task_meta.get("video_height") or 720)
            duration = float(task_meta.get("duration") or get_media_duration(video_path))
            base_title = str(task_meta.get("base_title") or "movie")
            is_local = bool(task_meta.get("is_local", False))

            # 1. Write Subtitle files (.ass and .srt)
            ass_path = task_dir / "subtitles.ass"
            srt_path = task_dir / "subtitles.srt"
            ass_path.write_text(build_ass_content(segments, sub_style, width, height), encoding="utf-8")
            srt_path.write_text(build_srt_content(segments), encoding="utf-8")

            thai_mix_path: Optional[Path] = None
            existing_audio = task_meta.get("thai_audio_path")

            if enable_dub and reuse_saved_audio and existing_audio and Path(existing_audio).exists():
                thai_mix_path = Path(existing_audio)
                emit_log("DUB", "ใช้แทร็กเสียงพากย์ไทยที่เซฟไว้แล้ว (ข้ามขั้น Demucs/TTS เร็วทันใจ!)", level="ok")
                self._update_task(
                    task_id,
                    progress=85.0,
                    message="กำลังใช้เสียงพากย์ไทยที่เซฟไว้แล้วเพื่อรวมไฟล์...",
                )
            elif enable_dub:
                # 2. Prepare BGM / SFX background track
                bgm_wav = task_dir / "bgm_44k.wav"
                orig_wav = task_dir / "orig_44k.wav"

                self._update_task(
                    task_id,
                    progress=8.0,
                    message="กำลังดึงแทร็กเสียงต้นฉบับของหนัง...",
                )
                subprocess.run(
                    [
                        ffmpeg_bin,
                        "-y",
                        "-i",
                        str(video_path),
                        "-vn",
                        "-ac",
                        "2",
                        "-ar",
                        "44100",
                        "-c:a",
                        "pcm_s16le",
                        str(orig_wav),
                    ],
                    check=True,
                    capture_output=True,
                )

                if keep_bgm:
                    device, device_label = detect_compute_device()
                    demucs_out = task_dir / "demucs_bgm"
                    emit_log("DEMUCS", f"กำลังแยกเสียงพูด/เสียงประกอบหนังบน {device_label}...")
                    self._update_task(
                        task_id,
                        progress=14.0,
                        message=f"กำลังแยกเสียงพูดออกจากเสียงประกอบหนัง (Demucs บน {device_label})...",
                    )
                    env = os.environ.copy()
                    env["PYTHONUTF8"] = "1"
                    env["PATH"] = str(Path(ffmpeg_bin).parent) + os.pathsep + env.get("PATH", "")

                    with self._gpu_lock:
                        d_res = subprocess.run(
                            [
                                sys.executable,
                                "-m",
                                "demucs.separate",
                                "-d",
                                device,
                                "-n",
                                "htdemucs",
                                "--two-stems",
                                "vocals",
                                "-o",
                                str(demucs_out),
                                str(orig_wav),
                            ],
                            capture_output=True,
                            text=True,
                            encoding="utf-8",
                            errors="replace",
                            env=env,
                        )
                    no_vocals = demucs_out / "htdemucs" / "orig_44k" / "no_vocals.wav"
                    if d_res.returncode == 0 and no_vocals.exists():
                        shutil.move(str(no_vocals), str(bgm_wav))
                    else:
                        # Fallback to ducked original audio if Demucs fails
                        shutil.copy2(str(orig_wav), str(bgm_wav))
                        bgm_volume = min(bgm_volume, 0.25)
                    shutil.rmtree(demucs_out, ignore_errors=True)
                else:
                    shutil.copy2(str(orig_wav), str(bgm_wav))
                    bgm_volume = min(bgm_volume, 0.25)

                orig_wav.unlink(missing_ok=True)

                # 3. Synthesize Thai TTS clips concurrently via edge-tts
                tts_dir = task_dir / "tts_clips"
                tts_dir.mkdir(parents=True, exist_ok=True)

                valid_segs = [
                    s for s in segments if str(s.get("th") or "").strip()
                ]
                emit_log("TTS", f"กำลังสร้างเสียงพากย์ไทย ({voice}) จำนวน {len(valid_segs)} ประโยค...")
                self._update_task(
                    task_id,
                    progress=38.0,
                    message=f"กำลังสังเคราะห์เสียงพากย์ไทย ({len(valid_segs)} ประโยค)...",
                )

                async def gen_all_tts() -> Dict[int, Path]:
                    import edge_tts

                    sem = asyncio.Semaphore(5)
                    done_count = 0
                    results: Dict[int, Path] = {}

                    async def gen_one(idx: int, text: str) -> None:
                        nonlocal done_count
                        safe_tts_text = strip_cjk_for_tts(text)
                        out_mp3 = tts_dir / f"seg_{idx:05d}.mp3"
                        if safe_tts_text:
                            async with sem:
                                for attempt in range(3):
                                    try:
                                        comm = edge_tts.Communicate(safe_tts_text, voice)
                                        await comm.save(str(out_mp3))
                                        if out_mp3.exists() and out_mp3.stat().st_size > 100:
                                            results[idx] = out_mp3
                                            break
                                    except Exception:
                                        await asyncio.sleep(0.5 * (attempt + 1))
                        done_count += 1
                        if len(valid_segs) > 0:
                            pct = 38.0 + (done_count / len(valid_segs)) * 32.0
                            self._update_task(
                                task_id,
                                progress=round(pct, 1),
                                message=f"กำลังสังเคราะห์เสียงพากย์ไทย... ({done_count}/{len(valid_segs)})",
                            )

                    await asyncio.gather(
                        *(gen_one(i, str(s.get("th", "")).strip()) for i, s in enumerate(valid_segs))
                    )
                    return results

                tts_files = asyncio.run(gen_all_tts())
                ok_tts = len(tts_files)
                if ok_tts == 0 and len(valid_segs) > 0:
                    emit_log("TTS", "Edge-TTS สร้างเสียงไม่ได้เลย! กรุณาตรวจสอบอินเทอร์เน็ต", level="error")
                    raise RuntimeError("ไม่สามารถสร้างเสียงพากย์ไทยจาก Edge-TTS ได้ กรุณาตรวจสอบการเชื่อมต่ออินเทอร์เน็ต")
                elif ok_tts < len(valid_segs):
                    emit_log("TTS", f"สร้างเสียงพากย์ได้ {ok_tts}/{len(valid_segs)} ประโยค", level="warn")
                else:
                    emit_log("TTS", f"สร้างเสียงพากย์ไทยสำเร็จครบ {ok_tts}/{len(valid_segs)} ประโยค!", level="ok")

                # 4. Time-sync all TTS clips onto a 44.1kHz stereo numpy timeline
                self._update_task(
                    task_id,
                    progress=72.0,
                    message="กำลังซิงก์จังหวะเสียงพากย์ไทยให้ตรงเวลา...",
                )
                sr = 44100
                total_samples = max(sr, int(round((duration + 1.0) * sr)))
                dub_timeline = np.zeros((total_samples, 2), dtype=np.float32)

                for i, seg in enumerate(valid_segs):
                    mp3_p = tts_files.get(i)
                    if not mp3_p or not mp3_p.exists():
                        continue

                    seg_start = max(0.0, float(seg.get("start", 0.0)))
                    seg_end = max(seg_start + 0.3, float(seg.get("end", seg_start + 2.0)))
                    next_start = (
                        float(valid_segs[i + 1].get("start", duration))
                        if i + 1 < len(valid_segs)
                        else duration
                    )
                    # Allow slight breathing room up to next sentence start
                    allowed_dur = max(seg_end - seg_start, min(next_start - seg_start - 0.05, (seg_end - seg_start) * 1.25))
                    allowed_dur = max(0.3, allowed_dur)

                    clip_dur = get_media_duration(mp3_p)
                    wav_p = tts_dir / f"seg_{i:05d}.wav"

                    ff_cmd = [ffmpeg_bin, "-y", "-i", str(mp3_p)]
                    if clip_dur > allowed_dur and allowed_dur > 0:
                        speed_ratio = min(1.35, clip_dur / allowed_dur)
                        if speed_ratio > 1.03:
                            ff_cmd.extend(["-af", f"atempo={speed_ratio:.3f}"])
                    ff_cmd.extend(["-ac", "2", "-ar", str(sr), "-c:a", "pcm_s16le", str(wav_p)])

                    c_res = subprocess.run(ff_cmd, capture_output=True)
                    if c_res.returncode != 0 or not wav_p.exists():
                        continue

                    clip_data, _ = sf.read(str(wav_p), dtype="float32")
                    if clip_data.ndim == 1:
                        clip_data = np.column_stack([clip_data, clip_data])

                    start_idx = int(round(seg_start * sr))
                    end_idx = min(total_samples, start_idx + len(clip_data))
                    if end_idx > start_idx:
                        dub_timeline[start_idx:end_idx] += clip_data[: end_idx - start_idx]

                # Soft clip to prevent distortion
                np.clip(dub_timeline, -0.98, 0.98, out=dub_timeline)
                dub_wav = task_dir / "dub_timeline.wav"
                sf.write(str(dub_wav), dub_timeline, sr, subtype="PCM_16")
                del dub_timeline
                shutil.rmtree(tts_dir, ignore_errors=True)

                # 5. Mix Thai Dub + BGM/SFX into thai_mix.m4a
                self._update_task(
                    task_id,
                    progress=82.0,
                    message="กำลังมิกซ์เสียงพากย์ไทยเข้ากับเสียงประกอบหนัง...",
                )
                thai_mix_path = task_dir / "thai_mix.m4a"
                mix_filter = (
                    f"[0:a]volume={bgm_volume:.2f}[bgm];"
                    f"[1:a]volume=1.15[dub];"
                    f"[bgm][dub]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
                    f"alimiter=limit=0.95[out]"
                )
                mix_res = subprocess.run(
                    [
                        ffmpeg_bin,
                        "-y",
                        "-i",
                        str(bgm_wav),
                        "-i",
                        str(dub_wav),
                        "-filter_complex",
                        mix_filter,
                        "-map",
                        "[out]",
                        "-c:a",
                        "aac",
                        "-b:a",
                        "192k",
                        str(thai_mix_path),
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                bgm_wav.unlink(missing_ok=True)
                dub_wav.unlink(missing_ok=True)
                if mix_res.returncode != 0 or not thai_mix_path.exists():
                    raise RuntimeError("มิกซ์เสียงพากย์ไทยกับเสียงประกอบไม่สำเร็จ")
                self._update_task(task_id, thai_audio_path=str(thai_mix_path))
                emit_log("TTS", "มิกซ์เสียงพากย์ไทย + เสียงประกอบสำเร็จ! พร้อมเปิดฟังพรีวิวบนหน้าเว็บ", level="ok")

            # Auto-save project with latest style, segments, and Thai dub audio!
            saved_rec = save_project(
                project_id=task_meta.get("project_id"),
                base_title=base_title,
                video_path=str(video_path),
                is_local=is_local,
                video_width=width,
                video_height=height,
                duration=duration,
                detected_lang=str(task_meta.get("detected_lang") or "auto"),
                segments=segments,
                sub_style=sub_style,
                dub_options=render_opts,
                thai_audio_src=str(thai_mix_path) if (thai_mix_path and thai_mix_path.exists()) else None,
            )
            if saved_rec.get("thai_audio_path"):
                self._update_task(task_id, project_id=saved_rec["project_id"], thai_audio_path=saved_rec["thai_audio_path"])
            emit_log("SAVE", f"อัปเดตเซฟโปรเจกต์ + เสียงพากย์ไทยแล้ว: {saved_rec['base_title']}", level="ok")

            # Audio-only mode: no 6GB movie duplication!
            if output_mode == "audio_only":
                if not thai_mix_path or not thai_mix_path.exists():
                    raise RuntimeError("โหมดสร้างเฉพาะเสียงพากย์ต้องเปิดสวิตช์เสียงพากย์ไทยด้วย")
                friendly_audio = sanitize_filename(f"{base_title}_TH_Dub", "m4a")
                saved_local = None
                if save_next_to_source and is_local:
                    dst_local = video_path.parent / friendly_audio
                    shutil.copy2(str(thai_mix_path), str(dst_local))
                    saved_local = str(dst_local)
                    emit_log("DUB", f"บันทึกเสียงพากย์ลงโฟลเดอร์หนังแล้ว: {dst_local}", level="ok")
                self._update_task(
                    task_id,
                    status="completed",
                    progress=100.0,
                    output_path=str(thai_mix_path),
                    output_filename=friendly_audio,
                    saved_local_path=saved_local,
                    message="สร้างไฟล์เสียงพากย์ไทย (.M4A) เสร็จสมบูรณ์! (ไม่ก๊อปปี้ไฟล์หนัง 6GB เพิ่ม)",
                )
                return

            # 6. Final Muxing (Dual Audio + Soft/Hard Subtitles)
            emit_log("FFMPEG", f"กำลังรวมไฟล์หนังขั้นสุดท้าย (โหมด: {output_mode})...")
            self._update_task(
                task_id,
                progress=90.0,
                message="กำลังรวมวิดีโอ + เสียงพากย์ไทย/ต้นฉบับ + ซับไทย...",
            )

            out_ext = "mkv" if output_mode == "mkv_soft" else "mp4"
            friendly_name = sanitize_filename(f"{base_title}_TH_DubSub", out_ext)
            saved_local_path: Optional[str] = None
            if save_next_to_source and is_local:
                output_path = video_path.parent / friendly_name
                saved_local_path = str(output_path)
            else:
                output_path = task_dir / f"final_movie.{out_ext}"

            mux_cmd: List[str] = [ffmpeg_bin, "-y", "-i", str(video_path)]
            dub_input_idx: Optional[int] = None
            sub_input_idx: Optional[int] = None
            next_idx = 1

            if thai_mix_path and thai_mix_path.exists():
                mux_cmd.extend(["-i", str(thai_mix_path)])
                dub_input_idx = next_idx
                next_idx += 1

            if enable_sub and output_mode in ("mkv_soft", "mp4_soft"):
                sub_file = ass_path if output_mode == "mkv_soft" else srt_path
                mux_cmd.extend(["-i", str(sub_file)])
                sub_input_idx = next_idx
                next_idx += 1

            # Video mapping & codec
            mux_cmd.extend(["-map", "0:v:0"])
            if enable_sub and output_mode == "mp4_hard":
                # Escape Windows paths for FFmpeg ass filter + fontsdir for Prompt font
                ass_escaped = str(ass_path).replace("\\", "/").replace(":", "\\:")
                fonts_arg = ""
                if FONTS_DIR.exists():
                    fdir_esc = str(FONTS_DIR).replace("\\", "/").replace(":", "\\:")
                    fonts_arg = f":fontsdir='{fdir_esc}'"
                vcodec = "h264_nvenc" if _has_nvenc(ffmpeg_bin) else "libx264"
                mux_cmd.extend(["-vf", f"ass='{ass_escaped}'{fonts_arg}", "-c:v", vcodec])
                if vcodec == "h264_nvenc":
                    mux_cmd.extend(["-preset", "p4", "-cq", "22"])
                else:
                    mux_cmd.extend(["-preset", "fast", "-crf", "20"])
            else:
                mux_cmd.extend(["-c:v", "copy"])

            # Audio mapping (Dual Audio: Thai default + Original toggleable!)
            if dub_input_idx is not None:
                mux_cmd.extend(["-map", f"{dub_input_idx}:a:0", "-map", "0:a:0?"])
                mux_cmd.extend(["-c:a", "aac", "-b:a", "192k"])
                mux_cmd.extend(
                    [
                        "-metadata:s:a:0",
                        "language=tha",
                        "-metadata:s:a:0",
                        "title=Thai Dub (พากย์ไทย)",
                        "-disposition:a:0",
                        "default",
                        "-metadata:s:a:1",
                        "language=und",
                        "-metadata:s:a:1",
                        "title=Original Audio (เสียงต้นฉบับ)",
                        "-disposition:a:1",
                        "0",
                    ]
                )
            else:
                mux_cmd.extend(["-map", "0:a:0?", "-c:a", "copy"])

            # Subtitle mapping (Soft Sub toggleable!)
            if sub_input_idx is not None:
                mux_cmd.extend(["-map", f"{sub_input_idx}:s:0"])
                if output_mode == "mkv_soft":
                    mux_cmd.extend(["-c:s", "ass"])
                else:
                    mux_cmd.extend(["-c:s", "mov_text"])
                mux_cmd.extend(
                    [
                        "-metadata:s:s:0",
                        "language=tha",
                        "-metadata:s:s:0",
                        "title=Thai Subtitles (ซับไทย)",
                        "-disposition:s:0",
                        "default",
                    ]
                )

            # Attach bundled Prompt font files directly inside MKV so players render Prompt identically!
            if output_mode == "mkv_soft" and enable_sub and FONTS_DIR.exists():
                chosen_font = str(sub_style.get("font_name") or "").lower()
                if chosen_font == "prompt":
                    prompt_ttfs = sorted(FONTS_DIR.glob("Prompt-*.ttf"))
                    for t_idx, ttf_path in enumerate(prompt_ttfs):
                        mux_cmd.extend(
                            [
                                "-attach",
                                str(ttf_path),
                                f"-metadata:s:t:{t_idx}",
                                "mimetype=application/x-truetype-font",
                                f"-metadata:s:t:{t_idx}",
                                f"filename={ttf_path.name}",
                            ]
                        )

            mux_cmd.append(str(output_path))

            err_log = task_dir / "mux_err.log"
            with open(err_log, "w", encoding="utf-8", errors="replace") as ef:
                m_proc = subprocess.run(mux_cmd, stdout=subprocess.DEVNULL, stderr=ef)

            if m_proc.returncode != 0 or not output_path.exists():
                err_txt = err_log.read_text(encoding="utf-8", errors="replace") if err_log.exists() else ""
                err_lines = [ln.strip() for ln in err_txt.splitlines() if ln.strip()]
                detail = err_lines[-1] if err_lines else "รวมไฟล์วิดีโอพากย์ไทยไม่สำเร็จ"
                raise RuntimeError(detail)

            err_log.unlink(missing_ok=True)
            # Keep thai_mix_path alive so web preview can toggle Thai Dub vs Original Audio!

            done_msg = (
                f"บันทึกไฟล์หนังลงโฟลเดอร์เดิมแล้ว: {saved_local_path}"
                if saved_local_path
                else "สร้างไฟล์หนังพากย์ไทย + ซับไทย เสร็จสมบูรณ์!"
            )
            self._update_task(
                task_id,
                status="completed",
                progress=100.0,
                output_path=str(output_path),
                output_filename=friendly_name,
                saved_local_path=saved_local_path,
                message=done_msg,
            )
            emit_log("DUB", f"สร้างไฟล์หนังสำเร็จ: {saved_local_path or friendly_name}", level="ok")
        except Exception as exc:
            emit_log("DUB", f"สร้างไฟล์หนังไม่สำเร็จ: {exc}", level="error")
            self._update_task(
                task_id,
                status="error",
                message="สร้างไฟล์หนังไม่สำเร็จ",
                error=str(exc),
            )


dubber_manager = DubberManager()
