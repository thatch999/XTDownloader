# XT Downloader v4.9.1

![Latest Release](https://img.shields.io/github/v/release/thatch999/XTDownloader?style=flat-square&color=2563eb&label=Latest%20Release)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0078D6?style=flat-square)

โปรแกรม Windows Desktop สำหรับดาวน์โหลดสื่อความเร็วสูงและสตูดิโอจัดการเสียง / วิดีโอครบวงจร (ทำงานบนเครื่องของคุณ 100%)

## ฟีเจอร์หลัก
- **หน้าต่างโปรแกรม Windows 11 แท้ๆ (`XTDownloader.exe`):** Frameless Custom Title Bar ลากย้ายหน้าต่างได้, มุมโค้ง Windows 11, แถบเมนูซ้ายแนวตั้งแบบ WinUI 3, พื้นที่ทำงานเต็มกรอบ 100%, Status Bar + Terminal Log Drawer ด้านล่าง, และย่อลง **System Tray** พร้อมแจ้งเตือน Windows Toast เมื่อกด `✕`
- **หน้าต่าง Splash ตรวจเวอร์ชัน & อัปเดตอัตโนมัติ:** เช็กเวอร์ชันจาก GitHub Releases ตอนเปิดโปรแกรมครั้งแรก พร้อมปุ่มอัปเดตแพตช์ (~1 MB, ตรวจ SHA-256) และปุ่มอัปเดต `yt-dlp` ใน 1 คลิก
- **ดาวน์โหลดสื่อหลายแพลตฟอร์ม:** YouTube / Shorts, X (Twitter), Facebook & Reels, Instagram Reels, TikTok (ไร้ลายน้ำ) รองรับ MP4 ทุกความละเอียดและ MP3 สูงสุด 320 kbps
- **ดาวน์โหลดไฟล์ทุกชนิดสูงสุด 36 เธรด (`⚡ ดาวน์โหลดไฟล์`):** รองรับไฟล์ทุกประเภท (PDF, ZIP, RAR, EXE, ISO, APK, เอกสาร ฯลฯ) พร้อมระบบดักจับไฟล์จากเบราว์เซอร์อัตโนมัติ เด้งหน้าต่างเลือกที่เซฟไฟล์ก่อนโหลด, หยุดชั่วคราว/โหลดต่อ (Pause & Resume), จัดหมวดหมู่ไฟล์, และหลอดแสดงผล 36 เธรดแบบเรียลไทม์
- **ดาวน์โหลดบิท (`🧲 ดาวน์โหลดบิท` — `libtorrent 2.1.3`):** BitTorrent Client ครบวงจรในตัว (เครื่องยนต์เดียวกับ qBittorrent) รองรับไฟล์ `.torrent`, Magnet Link, **สร้างไฟล์ `.torrent` เพื่อปล่อยต่อ (Torrent Creator + Auto-Seed)**, เลือกติ๊กโหลดเฉพาะไฟล์ย่อย, โหลดเรียงชิ้นส่วน (Sequential), จำกัดความเร็ว, หยุดปล่อยอัตโนมัติเมื่อครบ 100%, และดักจับไฟล์ `.torrent` จากเบราว์เซอร์อัตโนมัติ
- **XT Downloader Extension v1.5.0 (Chrome / Edge / Brave / Firefox):** ดักจับไฟล์ดาวน์โหลดทุกชนิด 36 เธรด, ดักจับไฟล์ `.torrent` / เมนูคลิกขวาโหลด Magnet, จับวิดีโอ/สตรีมเว็บหนัง (MP4, HLS/M3U8, `<iframe>` player) 36 เธรด, เลือกความละเอียด YouTube/โซเชียล (4K / 2K / 1080p / 720p), และล้างหัวไฟล์ภาพปลอม (WEBP/PNG-wrapped TS) อัตโนมัติ
- **ถอดเสียงเพลง AI (Demucs v4):** แยกเสียงร้อง กลอง เบส กีตาร์ เปียโน 6 แทร็ก (รองรับ NVIDIA GPU CUDA & CPU)
- **แปลง VDO เป็น MP3** และ **ตัดต่อเสียง (Audio Editor):** Waveform แบบโต้ตอบ ตัดช่วง Fade In/Out ปรับความดัง/ความเร็ว และรวมไฟล์
- **พากย์ไทย & ซับไทย AI:** ถอดเสียงด้วย `faster-whisper`, แปลด้วย Gemini / OpenRouter / LM Studio / OpenAI / Google Translate พร้อม Custom Prompt, พากย์เสียงไทย `edge-tts` และส่งออกไฟล์ Dual-Audio `.MKV` / `.MP4`
- **ตัวติดตั้ง `.exe` เบาพิเศษ (~38 MB) + ศูนย์จัดการส่วนเสริม (Add-on Manager):** ดาวน์โหลดส่วนเสริมขนาดใหญ่ (FFmpeg, AI พากย์ไทย, Demucs CPU/GPU) เฉพาะฟีเจอร์ที่ต้องการใช้งาน
- **สลับธีม 1 คลิก:** ธีมมืด (ดำ-ขาว-น้ำเงิน) และธีมปิกาจู (ดำ-เหลือง-ฟ้า พร้อมสติกเกอร์ PNG)

## วิธีใช้งาน (Windows Portable `.exe`)
1. ดาวน์โหลด **`XT_Downloader_Portable_4.9.1.zip`** จากหน้า [Releases](https://github.com/thatch999/XTDownloader/releases)
2. แตกไฟล์แล้วดับเบิลคลิก **`XTDownloader.exe`** (เปิดหน้า Splash ตรวจเวอร์ชันแล้วเข้าสู่หน้าต่างโปรแกรม Windows ทันที)
3. กดปุ่ม **`🧩 ส่วนเสริม & อัปเดต`** ที่แถบด้านซ้าย เพื่อดาวน์โหลดส่วนเสริมที่ต้องการ (FFmpeg / AI พากย์ไทย / Demucs) และเช็กอัปเดตเวอร์ชันใหม่ได้ทันที

## วิธีรันจากซอร์สโค้ด (สำหรับนักพัฒนา / ตัวเต็มในเครื่อง)
```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\start_desktop.bat
```
*(หรือรัน `.\start.bat` หากต้องการเปิดผ่านเว็บเบราว์เซอร์พร้อมหน้าต่าง CMD Log)*

---

## ประวัติเวอร์ชัน (Changelog)
- **v4.9.1:** เพิ่มปุ่ม **`⏸ หยุด`**, **`▶ โหลดต่อ (True Resume)`**, **`🔄 โหลดใหม่ (เริ่มจาก 0%)`**, และ **`📂 เปิดโฟลเดอร์`** ในหน้า **`⬇ ดาวน์โหลดสื่อ`** (เก็บไฟล์ค้างกันเน็ตหลุดไม่ให้ต้องเริ่มใหม่ตั้งแต่ต้น) + เพิ่มปุ่ม **`🔄 โหลดใหม่`** ในหน้า **`⚡ ดาวน์โหลดไฟล์`**, เพิ่มตัวเลือกเธรด **`8 / 36 เธรด`** สำหรับดาวน์โหลดสื่อ, แก้ชื่อไฟล์วิดีโอ HLS ให้ใช้ชื่อหน้าเว็บจริงแทน `index-f3-v1-a1.mp4`, และแก้ระบบบันทึก `.XPI` ไม่ให้ติดไฟล์ล็อกบน Firefox
- **v4.9.0:** เพิ่มระบบ **สร้างไฟล์ `.torrent` (Torrent Creator)** ในเมนู **`🧲 ดาวน์โหลดบิท`** รองรับสร้างจากไฟล์เดี่ยวและทั้งโฟลเดอร์, เลือกรูปแบบ `v1 / Hybrid / v2`, Piece Size, Private Tracker, Tracker URLs, แสดงความคืบหน้าการ Hash แบบเรียลไทม์, คัดลอก Magnet Link และเริ่มปล่อยไฟล์ (Seed 100%) ทันทีหลังสร้างเสร็จ
- **v4.8.0:** เพิ่มเมนูใหม่ **`🧲 ดาวน์โหลดบิท`** (ต่อจาก `ดาวน์โหลดไฟล์`) ขับเคลื่อนด้วย **`libtorrent 2.1.3`** รองรับไฟล์ `.torrent`, Magnet Link, เลือกโหลดเฉพาะไฟล์ย่อย, Sequential Download, หยุดปล่อยอัตโนมัติเมื่อครบ 100%, อัปเกรด **`⬇ ดาวน์โหลดสื่อ`** เป็น **36 เธรด**, และอัปเกรด **XT Downloader Extension v1.5.0** ดักจับไฟล์ `.torrent` + เมนูคลิกขวาโหลด Magnet
- **v4.7.0:** เพิ่มเมนูใหม่ **`⚡ ดาวน์โหลดไฟล์`** (ระหว่าง `ดาวน์โหลดสื่อ` และ `ถอดเสียง AI`) รองรับดาวน์โหลดไฟล์ทุกชนิดทุกเว็บสูงสุด **36 เธรด**, ระบบ **Pause / Resume** แท้ๆ, ตัวกรองหมวดหมู่ไฟล์, และอัปเกรด **XT Downloader Extension v1.4.0** ให้ดักจับไฟล์ดาวน์โหลดจากเบราว์เซอร์อัตโนมัติ (เช่น `.pdf`, `.zip`, `.exe`, `.iso`) แล้วเด้งหน้าต่าง XT Downloader ขึ้นมาให้เลือกที่เซฟไฟล์ทันที พร้อมเมนูคลิกขวาโหลด 36 เธรด
- **v4.6.1:** อัปเกรด **XT Downloader Extension v1.3.3** ให้เลือกความละเอียดภาพจริง (4K / 2K / 1080p / 720p / 480p พร้อมขนาดไฟล์) ได้จากปุ่มลอยบน YouTube / โซเชียลมีเดีย, ปุ่ม `เปิดใน XT Downloader` เด้งเข้าหน้าต่างโปรแกรม Windows โดยตรง, แก้คิวดาวน์โหลดให้อัปเดตแบบเรียลไทม์ผ่าน SSE, แก้บั๊กโหลด YouTube (`INNERTUBE_CONTEXT`), และแก้ระบบบันทึกไฟล์ Extension `.ZIP`/`.XPI` ในโหมด Desktop WebView2
- **v4.6.0:** เพิ่มหน้าต่าง Splash ตรวจเวอร์ชันและอัปเดตตอนเปิดโปรแกรม, เพิ่ม Windows Toast Notification เมื่อกด `✕` ย่อลง System Tray (แสดงหัวข้อ `XT Downloader`), และเพิ่ม `start_desktop.bat`
- **v4.5.0:** เปลี่ยนโฉมเป็น Windows 11 Native Desktop Shell (Frameless Title Bar + ปุ่ม `— ☐ ✕` + Sidebar ซ้ายแบบ WinUI 3 + Status Bar + Terminal Drawer + ปิดคลิกขวาแบบเว็บ)
- **v4.4.0:** เปิดเป็นหน้าต่างโปรแกรม Windows แท้ๆ ด้วย `pywebview` (WebView2) + Dark Title Bar + เช็กสถานะ Extension ข้ามเบราว์เซอร์
- **v4.3.0:** เปิดตัวโปรแกรม `XTDownloader.exe` แบบเบาพิเศษ + ศูนย์จัดการส่วนเสริม (Add-on Manager) + ระบบ Auto-Updater ผ่าน GitHub Releases
