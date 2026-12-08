# <img src="logo.png" alt="Ảngy Birds Logo" width="38" align="absmiddle" /> Ảngy Birds — ESP32 2.8" Smart Stream Deck & PC System Monitor

> **"Pro-level shortcuts, student-level budget."**  
> *Phím tắt chuyên nghiệp, chi phí sinh viên — Mã nguồn mở (Open-Source Hardware & Software).*

🌐 **Product Website (GitHub Pages):** https://nobonem-emanhbon.github.io/esp32-setup/  
⬇️ **1-Click Windows App / Tải ngay bản chạy độc lập (No Python needed):**  
👉 **[Download `AngyBirds_Studio.exe`](https://github.com/nobonem-emanhbon/esp32-setup/raw/main/AngyBirds_Studio.exe)**

---

## ⚠️ Lưu ý quan trọng / Important Notices

### 🇻🇳 Tiếng Việt
1. **App vẫn chạy ngầm, trang Web chỉ là giao diện điều khiển:** `AngyBirds_Studio.exe` chạy ngầm hoàn toàn trên Windows để truyền thông số CPU/GPU/RAM và gửi phím tắt sang ESP32. Đóng tab trình duyệt **không** tắt ứng dụng; để tắt hẳn tiến trình chạy ngầm, hãy bấm nút **`⏻ Tắt ngầm`** ở góc trên phải Web App.
2. **Đang trong quá trình thử nghiệm (Beta / Experimental):** Ứng dụng đang tiếp tục được phát triển và hoàn thiện.
3. **Sync with Wallpaper Engine chưa tối ưu *(only for strong computers)*:** Tính năng đồng bộ hình nền động từ Wallpaper Engine trên Web App có thể tiêu tốn thêm GPU/CPU — **chỉ khuyến nghị bật trên máy tính cấu hình mạnh**.

### 🇬🇧 English
1. **Runs in the background — the Web page is only the UI:** `AngyBirds_Studio.exe` runs silently in the Windows background to stream CPU/GPU/RAM telemetry and execute shortcuts. Closing the browser tab does **not** stop the app; click **`⏻ Quit Tray`** in the top-right corner of the Web App to exit completely.
2. **Experimental / Beta Release:** This software is still under active testing and development.
3. **Sync with Wallpaper Engine is not fully optimized *(only for strong computers)*:** Live Wallpaper Engine background syncing in the Web App can increase GPU/CPU usage — **recommended for strong computers only**.

---

## 📖 Hướng dẫn sử dụng đầy đủ / Full User Guide

### Phần 1 / Part 1 — Setup ESP32 bằng file `.ino` (Arduino IDE)

#### 🇻🇳 Tiếng Việt
1. Cài driver USB-to-Serial **CH340** và phần mềm **Arduino IDE 2.x**.
2. Mở Arduino IDE → **File → Preferences** → dán URL gói ESP32 vào *Additional boards manager URLs*:
   ```text
   https://espressif.github.io/arduino-esp32/package_esp32_index.json
   ```
3. Mở **Boards Manager** → tìm `esp32` → cài gói **`esp32` by Espressif Systems phiên bản `2.0.17`** *(không nâng lên 3.x/4.x để tránh xung đột thư viện)*.
4. Mở **Library Manager** và cài 4 thư viện:
   - `TFT_eSPI` (Bodmer)
   - `XPT2046_Touchscreen` (Paul Stoffregen)
   - `ArduinoJson`
   - `TJpg_Decoder` (Bodmer)
5. Copy file [`firmware/TFT_eSPI_User_Setup.h`](firmware/TFT_eSPI_User_Setup.h) ghi đè vào `Documents/Arduino/libraries/TFT_eSPI/User_Setup.h`.
6. Mở [`firmware/AngyBirds_Deck/AngyBirds_Deck.ino`](firmware/AngyBirds_Deck/AngyBirds_Deck.ino) → chọn **Board: `ESP32 Dev Module`** và cổng **`COM`** tương ứng.
7. *(Nếu Web App đang chạy, nhớ bấm **`Ngắt kết nối`** trước để giải phóng cổng COM).*
8. **Nhấn giữ nút `BOOT`** ở mặt sau mạch ESP32 → bấm **Upload (`→`)** → thấy dòng `Writing at 0x00010000...` thì thả `BOOT` → nạp xong 100% bấm nhả nút **`RESET`** 1 cái.

#### 🇬🇧 English
1. Install the **CH340** USB-Serial driver and **Arduino IDE 2.x**.
2. In Arduino IDE → **File → Preferences**, add this URL to *Additional boards manager URLs*:
   ```text
   https://espressif.github.io/arduino-esp32/package_esp32_index.json
   ```
3. Open **Boards Manager** → install **`esp32` by Espressif Systems version `2.0.17`** *(avoid upgrading to 3.x/4.x)*.
4. Open **Library Manager** and install:
   - `TFT_eSPI` (Bodmer)
   - `XPT2046_Touchscreen` (Paul Stoffregen)
   - `ArduinoJson`
   - `TJpg_Decoder` (Bodmer)
5. Copy [`firmware/TFT_eSPI_User_Setup.h`](firmware/TFT_eSPI_User_Setup.h) over `Documents/Arduino/libraries/TFT_eSPI/User_Setup.h`.
6. Open [`firmware/AngyBirds_Deck/AngyBirds_Deck.ino`](firmware/AngyBirds_Deck/AngyBirds_Deck.ino) → select **Board: `ESP32 Dev Module`** and your **`COM`** port.
7. *(If the Web App is running, click **`Disconnect`** first to free the COM port).*
8. **Hold the `BOOT` button** on the back of the ESP32 → click **Upload (`→`)** → release `BOOT` when `Writing at 0x00010000...` appears → press **`RESET`** once upload finishes at 100%.

---

### Phần 2 / Part 2 — Cách sử dụng Web App Studio (`AngyBirds_Studio.exe`)

#### 🇻🇳 Tiếng Việt
1. Tải và nhấp đúp **[`AngyBirds_Studio.exe`](https://github.com/nobonem-emanhbon/esp32-setup/raw/main/AngyBirds_Studio.exe)** *(không cần cài Python)*. App tự chạy ngầm, tự dò cổng COM CH340 và mở **`http://127.0.0.1:5050`**.
2. **Chuyển ngôn ngữ (`🇻🇳 VI` / `🇬🇧 EN`):** Bấm nút trên thanh Navbar để đổi toàn bộ giao diện Việt ↔ Anh.
3. **Tab Ứng dụng & Phím tắt (6×6) — Tự mở App khi chạm:**
   - Chọn 1 trong 6 ô ứng dụng (**Discord**, **Brave**, **VS Code** và **3 ô trống**).
   - **Tự động mở App khi bấm trên ESP32:** Khi chạm vào ô **Discord / Brave / VS Code** (hoặc bất kỳ app nào bạn thêm) trên ESP32, Windows sẽ tự động bật cửa sổ đang mở hoặc khởi chạy app đó ngay lập tức!
   - **Thêm bất kỳ ứng dụng / trang web / file nào:** Bấm **`📦 Chọn App đã cài`** (quét toàn bộ ứng dụng Windows & Microsoft Store — Spotify, Steam, Chrome, Zalo, Calculator...), bấm **`📂 Duyệt file...`** để chọn file `.exe`/`.lnk`/`.bat` bất kỳ, hoặc dán link web `https://...` vào ô Đường dẫn mở App → bấm **`💾 Lưu & Đồng bộ ESP32`**.
   - **Logo ứng dụng thật (hiển thị cả trên ESP32 & Web App):** Có sẵn logo chính thức cho **Discord, Brave, VS Code**; hỗ trợ **`✨ Tự lấy Logo`** trực tiếp từ icon shortcut Windows / Store / web và **`🖼️ Thêm Logo`** tùy chỉnh bất kỳ.
   - **Theme mặc định Tím Đen (Midnight Neon):** Đồng bộ toàn bộ giao diện Web App và màn hình ESP32.
   - *Riêng nút **Cam** (`Ctrl+Alt+C`) trong Discord:* Vào **Discord → Settings → Keybinds → Toggle Camera** → bấm **Record Keybind** → chạm thẳng nút **Cam** trên ESP32.
4. **Tab Màn hình chính (Home 30s):**
   - Đổi **4 Theme màu** (*Warm Cream, Cyber Dark, Midnight Neon, Matcha Mint*) — đồng bộ tức thì xuống ESP32.
   - Chỉnh thời gian tự về màn hình chính (mặc định **30 giây**), bật/tắt **CPU, GPU, RAM, Drive C:, Network, Time**.
   - Bấm **`📁 Thêm Icon`** để tải ảnh PNG/JPG/WebP bất kỳ (tự động **Auto-Crop viền thừa & Auto-Downscale xuống `82×66px`** lưu vào SPIFFS của ESP32).
5. **Cân chỉnh cảm ứng & Mic PC:** Bấm **`🎯 Cân cảm ứng`** (chạm 2 dấu `+` trên màn hình ESP32 để lưu vĩnh viễn vào Flash); kiểm tra tình trạng Mic Windows trực tiếp ở thanh **🎤 Mic PC**.
6. **Công tắc tiện ích:**
   - **`🚀 Tự chạy ngầm cùng Windows`:** Bật để tự khởi động âm thầm mỗi khi mở máy.
   - **`🌙 Tự tắt đèn màn hình khi PC tắt`:** Tự tắt đèn nền màn hình ESP32 sau 60s (tùy chỉnh được) khi PC tắt nguồn/ngủ — chạm màn hình hoặc mở lại PC là tự sáng lại ngay!
   - **`🌐 Wi-Fi & Wake PC từ xa (Mới ở v2.4)`:** Cắm ESP32 vào cổng USB luôn cấp nguồn sau mainboard để bật PC từ xa bằng iPhone/Android qua **4G (`ntfy.sh` + iOS Shortcuts 1 chạm / Siri)** hoặc **Web nội bộ (`http://angybirds.local`)**, kèm nút **`WAKE`** trực tiếp trên màn hình cảm ứng CYD khi PC đang tắt.
   - **`🌌 Đồng bộ Wallpaper Engine (only for strong computers)`:** Lấy hình nền động `Monitor0` của Wallpaper Engine làm nền kính mờ cho Web App *(chỉ khuyên dùng cho máy mạnh)*.

#### 🇬🇧 English
1. Download and double-click **[`AngyBirds_Studio.exe`](https://github.com/nobonem-emanhbon/esp32-setup/raw/main/AngyBirds_Studio.exe)** *(no Python required)*. It runs silently in the background, auto-detects the CH340 COM port, and opens **`http://127.0.0.1:5050`**.
2. **Language Toggle (`🇻🇳 VI` / `🇬🇧 EN`):** Click the navbar button to switch the entire interface between Vietnamese and English.
3. **Apps & Shortcuts Tab (6×6) — Auto-Open Apps on Tap:**
   - Pick any of the 6 app slots (**Discord**, **Brave**, **VS Code**, plus **3 empty slots**).
   - **Auto-Open on ESP32 Tap:** Tapping **Discord / Brave / VS Code** (or any custom app you add) on the ESP32 automatically focuses its open window or launches the app on Windows!
   - **Add Any App, File, or Website:** Click **`📦 Pick Installed App`** (auto-scans all Windows desktop & Microsoft Store apps — Spotify, Steam, Chrome, Calculator, etc.), click **`📂 Browse...`** for any `.exe`/`.lnk`/file, or paste any `https://...` URL → click **`💾 Save & Sync ESP32`**.
   - **Real App Logos (on both ESP32 & Web App):** Official logos bundled for **Discord, Brave, VS Code**, plus **`✨ Auto Logo`** (extracts directly from Windows shortcut / `.exe` / Store / URL icons) and custom **`🖼️ Add Logo`** upload.
   - **Default Dark Purple Theme (Midnight Neon):** Unified dark-purple aesthetic across the Web App and ESP32 screens.
   - *For Discord **Cam** (`Ctrl+Alt+C`):* Go to **Discord → Settings → Keybinds → Toggle Camera** → click **Record Keybind** → tap **Cam** on the ESP32.
4. **Home Monitor Tab (30s Idle):**
   - Switch between **4 instant-sync color themes** (*Warm Cream, Cyber Dark, Midnight Neon, Matcha Mint*).
   - Adjust idle timeout (default **30s**) and toggle **CPU, GPU, RAM, Drive C:, Network, Time**.
   - Click **`📁 Add Icon`** to upload any PNG/JPG/WebP image (**Auto-Crop borders & Auto-Downscale to `82×66px`** stored in ESP32 SPIFFS).
5. **Touch Calibration & PC Mic Monitor:** Click **`🎯 Calibrate`** (tap the 2 crosshairs on the ESP32 screen to save permanently to Flash) and check live Windows mic status/level under **🎤 PC Mic**.
6. **Utility Switches:**
   - **`🚀 Auto-Start with Windows`:** Starts silently in the background on Windows boot.
   - **`🌙 Auto-Sleep Screen when PC is Off`:** Automatically turns off the ESP32 LCD backlight after 60s (configurable) when the PC shuts down or sleeps — tap the screen or boot the PC to wake instantly!
   - **`🌐 Wi-Fi & Remote Wake-on-LAN (New in v2.4)`:** Keep ESP32 plugged into a rear motherboard Always-On USB port to wake your Desktop PC remotely from iPhone/Android over **4G (`ntfy.sh` + 1-tap iOS Shortcuts / Siri)** or **Local LAN Web (`http://angybirds.local`)**, plus an on-screen CYD **`WAKE`** button when the PC is off.
   - **`🌌 Sync Wallpaper Engine (only for strong computers)`:** Mirrors active Wallpaper Engine `Monitor0` as a live glass Web App background *(not yet fully optimized — strong PCs only)*.

---

## 📂 Repository Structure / Cấu trúc mã nguồn

```text
esp32-setup/
├── AngyBirds_Studio.exe              # Standalone silent Windows app (no Python needed)
├── index.html                        # Bilingual GitHub Pages landing site
├── firmware/
│   ├── AngyBirds_Deck/
│   │   └── AngyBirds_Deck.ino        # ESP32 CYD 2.8" Arduino firmware (AngyBirds-2.4)
│   ├── TFT_eSPI_User_Setup.h         # Pre-configured CYD 2-USB ST7789 pinout
│   └── build/                        # Pre-compiled .bin firmware images
├── webapp/
│   ├── server.py                     # Python Flask + Serial Bridge + Telemetry + WoL API
│   ├── index.html                    # Bilingual (VI/EN) Web App Studio UI
│   └── config.json                   # Default 6x6 deck & Home Monitor configuration
├── PROJECT_CONTEXT.md                # Full technical handoff & architecture context
├── SESSION_LOG.md                    # Detailed Desktop PC development & verification log
├── requirements.txt                  # Python dependencies (for running from source)
└── Start_AngyBirds_WebApp.bat        # Run from Python source on Windows
```
