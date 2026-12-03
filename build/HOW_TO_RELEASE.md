# คู่มือการ Build ไฟล์ `.exe` และปล่อยอัปเดตบน GitHub (`thatch999/XTDownloader`)

## 1. สร้างโปรแกรม Windows `.exe` แบบเบาพิเศษ (`XTDownloader.exe`)
รันคำสั่งนี้ใน PowerShell ที่โฟลเดอร์โปรเจกต์:
```powershell
.\.venv\Scripts\python.exe build\build_core.py
```
- ผลลัพธ์จะอยู่ที่ `dist\XTDownloader\XTDownloader.exe` (ดับเบิลคลิกเปิดได้เลย มีไอคอน XT ที่ System Tray มุมขวาล่าง ไม่เห็นจอดำ CMD!)
- หากต้องการทำเป็นไฟล์ตัวติดตั้งเดียว **`XT_Downloader_Setup_4.3.0.exe`**:
  1. ติดตั้ง [Inno Setup 6](https://jrsoftware.org/isdl.php) (ฟรี)
  2. คลิกขวาที่ `build\installer.iss` → **Compile** → จะได้ `release_output\XT_Downloader_Setup_4.3.0.exe`

---

## 2. สร้างไฟล์ Patch อัปเดต (~2 MB) + ส่วนเสริม + `release_manifest.json`
```powershell
.\.venv\Scripts\python.exe build\pack_release.py --with-ffmpeg
```
ไฟล์ทั้งหมดจะถูกสร้างไว้ในโฟลเดอร์ **`release_output\`**:
- `release_manifest.json` *(สำคัญมาก! โปรแกรมใช้ไฟล์นี้เช็กอัปเดตและตรวจ SHA-256)*
- `xt_patch_4.3.0.zip` *(แพตช์อัปเดตโค้ด ~2 MB)*
- `addon_ffmpeg.zip` *(ส่วนเสริม FFmpeg ~75 MB)*
- `XT_Downloader_Setup_4.3.0.exe` *(ถ้าคอมไพล์ Inno Setup แล้ว)*

---

## 3. อัปโหลดขึ้น GitHub Releases (ฟรี 100%)
1. เปิดหน้า **`https://github.com/thatch999/XTDownloader/releases/new`**
2. ตั้งชื่อ Tag ให้ตรงกับ `version.json` เช่น **`v4.3.0`** (หรือตอนออกรุ่นใหม่ให้แก้เลขเวอร์ชันใน `version.json` เป็น `4.3.1` แล้วตั้ง Tag เป็น `v4.3.1`)
3. ลากไฟล์ทั้งหมดในโฟลเดอร์ **`release_output\`** มาวางในช่อง **Attach binaries**
4. กด **Publish release** → ผู้ใช้ทุกคนที่กดปุ่ม **`🧩 ส่วนเสริม & อัปเดต` → `🔍 เช็กอัปเดตตอนนี้`** จะเห็นเวอร์ชันใหม่และกดอัปเดตอัตโนมัติได้ทันที!
