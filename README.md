# Ảngy Birds — ESP32 2.8" Smart Stream Deck & PC System Monitor

> *"Pro-level shortcuts, student-level budget."*

Bộ phần mềm & firmware mã nguồn mở biến mạch **ESP32-2432S028R (CYD 2.8" 320×240 cảm ứng)** thành **Stream Deck cảm ứng 6×6 + Màn hình theo dõi phần cứng PC (CPU, GPU, RAM, ổ C:, Mạng, Đồng hồ + Mascot Mèo)** có kèm **Web App Studio** tùy chỉnh trực quan trên Windows!

---

## ⬇️ Tải bản chạy ngay 1 click cho Windows (Không cần cài Python!)

👉 **[Tải trực tiếp `AngyBirds_Studio.exe` (17.5 MB)](https://github.com/nobonem-emanhbon/esp32-setup/raw/main/AngyBirds_Studio.exe)**

- Chỉ cần cắm ESP32 vào bất kỳ máy Windows nào (có driver CH340) → **nhấp đúp `AngyBirds_Studio.exe`**.
- Tự động dò cổng COM (CH340 / CP2102 / ESP32), tự mở Web App Studio tại `http://127.0.0.1:5050`, tự truyền thông số CPU/GPU/RAM và chạy phím tắt ngay lập tức!

---

## Tính năng nổi bật

- **6 Ứng dụng × 6 Phím tắt (tùy chỉnh hoàn toàn trên Web App):**
  - Mặc định có sẵn **Discord** (`Mic`, `Cam`, `Deafen`, `Share 1`, `Share 2`, `Krisp`), **Brave** (`New Tab`, `Close`, `Reopen`, `Private`, `Mute`, `Reload`), **VS Code** (`Terminal`, `Cmd Palette`, `Save All`, `Format`, `Run/Debug`, `Comment`) và **3 ô trống** để người dùng tự thêm bất kỳ app nào.
  - Khóa chỉ gửi phím tắt đúng vào ứng dụng đích (`Discord.exe`, `brave.exe`, `Code.exe`) bằng Win32 `SendInput` kèm mã quét phần cứng.
- **Màn hình chính System Monitor (tự chuyển về sau 30 giây không chạm):**
  - Hiển thị trực tiếp **CPU** (%, nhiệt độ, công suất), **GPU** (%, nhiệt độ, công suất qua `nvidia-smi`), **RAM** (Total/Used GB), **Drive C:**, **Network** (Upload/Download kB/s), **Thời gian** và **Mascot Mèo tam thể chớp mắt**.
  - Tùy chỉnh 4 giao diện màu, bật/tắt từng thông số và thời gian tự về màn hình chính trên Web App.
- **🖼️ Đồng bộ hình nền Main Display:**
  - Công tắc 1 chạm trên Web App tự đọc hình nền **màn hình chính (Main Display)** trên Windows, nén JPEG 320×240 và đẩy trực tiếp vào bộ nhớ **SPIFFS** của ESP32 làm nền cho toàn bộ giao diện.
- **🎯 Cân chỉnh cảm ứng 2 điểm & 🎤 Kiểm tra Mic PC trực tiếp** ngay trong Web App.

---

## Cấu trúc thư mục

```text
AngyBirds-Deck/
├── firmware/
│   ├── AngyBirds_Deck/
│   │   └── AngyBirds_Deck.ino      # Source code Arduino cho ESP32 CYD 2.8"
│   ├── TFT_eSPI_User_Setup.h       # File cấu hình chân màn hình CYD 2-USB (ST7789)
│   └── build/                      # File .bin đã biên dịch sẵn
├── webapp/
│   ├── server.py                   # Backend Python (Flask + Serial Bridge + Telemetry + Wallpaper Sync)
│   ├── index.html                  # Giao diện Web App Studio (xem trước 320x240 + chỉnh nút)
│   └── config.json                 # Cấu hình 6 app x 6 nút & Home Monitor
├── requirements.txt                # Thư viện Python cần thiết
└── Start_AngyBirds_WebApp.bat      # File chạy nhanh 1 click trên Windows
```

---

## Hướng dẫn cài đặt nhanh (Windows)

### 1. Cài đặt & chạy Web App
1. Cài **Python 3.10+** (tích chọn *Add Python to PATH*).
2. Cài thư viện Python:
   ```bash
   pip install -r requirements.txt
   ```
3. Nhấp đúp chạy **`Start_AngyBirds_WebApp.bat`** → trình duyệt tự mở **`http://127.0.0.1:5050`**.

### 2. Nạp Firmware lên ESP32-2432S028R (CYD 2.8" bản 2 cổng USB)
1. Cài driver **CH340** và **Arduino IDE 2.x**.
2. Cài gói Board **`esp32` phiên bản `2.0.17`** trong Boards Manager.
3. Cài các thư viện trong Library Manager:
   - `TFT_eSPI` (copy file `firmware/TFT_eSPI_User_Setup.h` ghi đè vào `Documents/Arduino/libraries/TFT_eSPI/User_Setup.h`)
   - `XPT2046_Touchscreen`
   - `ArduinoJson`
   - `TJpg_Decoder`
4. Mở `firmware/AngyBirds_Deck/AngyBirds_Deck.ino`, chọn **Board: `ESP32 Dev Module`** và cổng **COM** của mạch.
5. Nhấn giữ nút **`BOOT`** trên mặt sau mạch → bấm **Upload** → nạp xong 100% bấm nhả **`RESET`** 1 cái.
6. Quay lại Web App → bấm **`🎯 Cân cảm ứng`** (chạm 2 dấu `+` ở 2 góc màn hình) để lưu hiệu chuẩn cảm ứng vĩnh viễn vào Flash!
