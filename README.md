# Ảngy Birds — ESP32 2.8" Smart Stream Deck & PC System Monitor

> **"Pro-level shortcuts, student-level budget."**  
> *Phím tắt chuyên nghiệp, chi phí sinh viên — Mã nguồn mở (Open-Source Hardware & Software).*

🌐 **Product Website (GitHub Pages):** https://nobonem-emanhbon.github.io/esp32-setup/  
⬇️ **1-Click Windows App / Tải ngay bản chạy độc lập (No Python needed):**  
👉 **[Download `AngyBirds_Studio.exe`](https://github.com/nobonem-emanhbon/esp32-setup/raw/main/AngyBirds_Studio.exe)**

---

## 🇻🇳 Tiếng Việt — Giới thiệu & Hướng dẫn nhanh

**Ảngy Birds** biến bo mạch **ESP32-2432S028R (CYD 2.8" 320×240 cảm ứng)** thành một chiếc **Stream Deck cảm ứng 6×6** kết hợp **Màn hình theo dõi phần cứng PC (System Monitor)** có phần mềm **Web App Studio** chạy ngầm siêu nhẹ trên Windows.

### ✨ Tính năng chính
- **6 Ứng dụng × 6 Phím tắt tùy biến hoàn toàn trên Web App:**
  - Cài sẵn **Discord** (`Mic`, `Cam`, `Deafen`, `Read Ch`, `Read All`, `Next Unread`), **Brave** (`New Tab`, `Close`, `Reopen`, `Private`, `Mute`, `Hard Reload`), **VS Code** (`Terminal`, `Command Palette`, `Save`, `Format`, `Run/Debug`, `Comment`) và **3 ô trống** để người dùng tự thêm app bất kỳ.
  - Khóa gửi phím tắt đúng vào cửa sổ ứng dụng đích (`Discord.exe`, `brave.exe`, `Code.exe`) bằng Win32 `SendInput` kèm mã quét phần cứng.
- **Màn hình chính System Monitor (tự chuyển về sau 30 giây không chạm):**
  - Hiển thị trực tiếp **CPU** (%, nhiệt độ, công suất), **GPU** (%, nhiệt độ, công suất qua `nvidia-smi`), **RAM** (Total / Used GB), **Drive C:**, **Network** (Upload / Download kB/s), **Đồng hồ & Ngày tháng**, và **ô Icon tùy chỉnh (PNG/JPG/WebP)** lưu trong SPIFFS.
  - Đổi **4 Theme màu** (*Warm Cream, Cyber Dark, Midnight Neon, Matcha Mint*) và đồng bộ tức thì xuống ESP32.
- **🌌 Đồng bộ nền Wallpaper Engine trên Web App:** Tự động đọc hình nền động `Monitor0` (Main Display) từ Wallpaper Engine làm nền kính mờ cho Web App Studio.
- **🇻🇳 / 🇬🇧 Song ngữ trực tiếp trên thanh Navbar** + **🚀 Chạy ngầm ẩn terminal (`--noconsole`, <0.3% CPU)** + **tự động kết nối lại cổng COM** khi rút/cắm USB + **🎤 Kiểm tra Mic PC trực tiếp** + **🎯 Cân chỉnh cảm ứng 2 điểm**.

### 🚀 Cách sử dụng nhanh (Không cần cài Python)
1. Cài driver **CH340** (nếu máy chưa có) và cắm ESP32 vào cổng USB.
2. Tải **[`AngyBirds_Studio.exe`](https://github.com/nobonem-emanhbon/esp32-setup/raw/main/AngyBirds_Studio.exe)** và nhấp đúp chạy.
3. App tự chạy ngầm, tự dò cổng COM và mở trang cấu hình tại **`http://127.0.0.1:5050`**.

---

## 🇬🇧 English — Overview & Quick Start

**Ảngy Birds** turns an affordable **ESP32-2432S028R (2.8" 320×240 CYD Touchscreen)** into a customizable **6×6 Touch Stream Deck + Real-Time PC System Monitor**, paired with a lightweight, silent Windows companion **Web App Studio**.

### ✨ Key Features
- **Customizable 6 Apps × 6 Shortcuts Deck:**
  - Pre-configured for **Discord** (`Mic`, `Cam`, `Deafen`, `Read Ch`, `Read All`, `Next Unread`), **Brave** (`New Tab`, `Close`, `Reopen`, `Private`, `Mute`, `Hard Reload`), **VS Code** (`Terminal`, `Command Palette`, `Save`, `Format`, `Run/Debug`, `Comment`), plus **3 empty slots** ready for your own apps.
  - App-targeted Win32 `SendInput` shortcut execution (`Discord.exe`, `brave.exe`, `Code.exe`) with hardware scan codes so hotkeys never leak into unrelated windows.
- **Auto-Idle PC System Monitor (default 30s):**
  - Live **CPU**, **NVIDIA GPU** (`nvidia-smi`), **RAM**, **Drive C:**, **Network Up/Down**, **Clock/Date**, and a **Custom User Icon slot** (upload PNG/JPG/WebP straight to ESP32 SPIFFS).
  - 4 instant-sync color themes (*Warm Cream, Cyber Dark, Midnight Neon, Matcha Mint*).
- **🌌 Wallpaper Engine Web App Sync:** Reads active **Wallpaper Engine `Monitor0` (Main Display)** media (animated GIF / video / image) for a glassmorphic Web App background.
- **🇻🇳 / 🇬🇧 Bilingual UI Toggle**, **silent background daemon (`--noconsole`, <0.3% CPU)**, **auto-reconnect USB COM**, **Windows Startup toggle**, **live PC Microphone monitor**, and **2-point on-screen Touch Calibration**.

### 🚀 Quick Start (Windows — Zero Python Setup)
1. Install the **CH340** USB-Serial driver (if not already installed) and plug in your ESP32.
2. Download and double-click **[`AngyBirds_Studio.exe`](https://github.com/nobonem-emanhbon/esp32-setup/raw/main/AngyBirds_Studio.exe)**.
3. It runs silently in the background, auto-detects the COM port, and opens **`http://127.0.0.1:5050`**.

---

## 📂 Repository Structure / Cấu trúc mã nguồn

```text
esp32-setup/
├── AngyBirds_Studio.exe              # Standalone silent Windows app (no Python needed)
├── index.html                        # Bilingual GitHub Pages landing site
├── firmware/
│   ├── AngyBirds_Deck/
│   │   └── AngyBirds_Deck.ino        # ESP32 CYD 2.8" Arduino firmware
│   ├── TFT_eSPI_User_Setup.h         # Pre-configured CYD 2-USB ST7789 pinout
│   └── build/                        # Pre-compiled .bin firmware images
├── webapp/
│   ├── server.py                     # Python Flask + Serial Bridge + Telemetry + Wallpaper Engine sync
│   ├── index.html                    # Bilingual (VI/EN) Web App Studio UI
│   └── config.json                   # Default 6x6 deck & Home Monitor configuration
├── requirements.txt                  # Python dependencies (for running from source)
└── Start_AngyBirds_WebApp.bat        # Run from Python source on Windows
```

---

## 🔧 Flashing Firmware from Source / Nạp Firmware từ mã nguồn (Arduino IDE)

1. Install **Arduino IDE 2.x** and ESP32 Board Package **`esp32` version `2.0.17`**.
2. Install libraries: `TFT_eSPI`, `XPT2046_Touchscreen`, `ArduinoJson`, `TJpg_Decoder`.
3. Copy `firmware/TFT_eSPI_User_Setup.h` into `Documents/Arduino/libraries/TFT_eSPI/User_Setup.h`.
4. Open `firmware/AngyBirds_Deck/AngyBirds_Deck.ino`, select **Board: `ESP32 Dev Module`** and your **COM Port**.
5. Hold **`BOOT`** on the back of the CYD board → click **Upload** → release `BOOT` when `Writing...` starts → press **`RESET`** once upload reaches 100%.
6. Open `http://127.0.0.1:5050` → click **`🎯 Calibrate`** (tap top-left `+` and bottom-right `+`) to save touch calibration permanently to Flash.
