# XT Downloader v4.3

เครื่องมือดาวน์โหลดสื่อความเร็วสูงและสตูดิโอจัดการเสียง / วิดีโอครบวงจร (Local Windows App — ทำงานบนเครื่อง 100%)

## ฟีเจอร์หลัก
- **ดาวน์โหลดสื่อหลายแพลตฟอร์ม:** YouTube / Shorts, X (Twitter), Facebook & Reels, Instagram Reels, TikTok (ไร้ลายน้ำ) รองรับ MP4 ทุกความละเอียดและ MP3 สูงสุด 320 kbps
- **XT Downloader Extension (Chrome / Edge / Brave / Firefox):** จับวิดีโอและสตรีมเว็บหนังทั่วไป (MP4, HLS/M3U8, `<iframe>` player), ล้างหัวไฟล์ภาพปลอม (WEBP/PNG-wrapped TS) อัตโนมัติ, โหลดเร็ว 8 เธรดพร้อมหลอดแสดงผลแยกเธรดสไตล์ IDM
- **ถอดเสียงเพลง AI (Demucs v4):** แยกเสียงร้อง กลอง เบส กีตาร์ เปียโน 6 แทร็ก (รองรับ NVIDIA GPU CUDA & CPU)
- **แปลง VDO เป็น MP3** และ **ตัดต่อเสียง (Audio Editor):** Waveform แบบโต้ตอบ ตัดช่วง Fade In/Out ปรับความดัง/ความเร็ว และรวมไฟล์
- **พากย์ไทย & ซับไทย AI:** ถอดเสียงด้วย `faster-whisper`, แปลด้วย Gemini / OpenRouter / LM Studio / OpenAI / Google Translate พร้อม Custom Prompt, พากย์เสียงไทย `edge-tts` และส่งออกไฟล์ Dual-Audio `.MKV` / `.MP4`
- **ตัวติดตั้ง `.exe` เบาพิเศษ (~35 MB) + ศูนย์จัดการส่วนเสริม (Add-on Manager) + ระบบเช็กและอัปเดตอัตโนมัติ** ผ่าน GitHub Releases

## วิธีใช้งาน (Windows Portable `.exe`)
1. ดาวน์โหลด **`XT_Downloader_Portable_*.zip`** จากหน้า [Releases](https://github.com/thatch999/XTDownloader/releases)
2. แตกไฟล์แล้วดับเบิลคลิก **`XTDownloader.exe`** (รันเงียบๆ ที่ System Tray มุมขวาล่าง)
3. กดปุ่ม **`🧩 ส่วนเสริม & อัปเดต`** ด้านบนขวา เพื่อดาวน์โหลดส่วนเสริมที่ต้องการ (FFmpeg / AI พากย์ไทย / Demucs) และเช็กอัปเดตเวอร์ชันใหม่ได้ทันที

## วิธีรันจากซอร์สโค้ด (สำหรับนักพัฒนา)
```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\start.bat
```
