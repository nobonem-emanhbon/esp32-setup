# Ảngy Birds — Project Technical Handoff & Context

Use this file to resume development of **Ảngy Birds** seamlessly on another PC in Antigravity.

## 1. Project Overview
- **Name:** Ảngy Birds — ESP32-2432S028R (CYD 2.8" 320×240 resistive touchscreen, 2-USB variant: Micro-USB + Type-C) Smart Stream Deck + Live PC System Monitor.
- **GitHub Repo:** https://github.com/nobonem-emanhbon/esp32-setup
- **GitHub Pages:** https://nobonem-emanhbon.github.io/esp32-setup/
- **Local Web App URL:** `http://127.0.0.1:5050`
- **Standalone Windows Binary:** `AngyBirds_Studio.exe` (`--onefile --noconsole` via PyInstaller, no Python needed on end-user PC).
- **UI & Docs Language:** 100% Bilingual **Vietnamese + English** (`🇻🇳 VI` / `🇬🇧 EN` toggle in Web App, `README.md`, and `index.html`).

## 2. Exact Hardware & Arduino Environment Constraints (CRITICAL!)
- **Chip:** ESP32-D0WD-V3 (rev v3.1), Dual Core 240MHz, Wi-Fi 2.4 GHz + Bluetooth Classic / BLE 4.2.
- **USB-Serial Chip:** CH340 (`USB\VID_1A86&PID_7523`).
- **Board Package:** **`esp32:esp32@2.0.17`** — **DO NOT upgrade to 3.x/4.x** (breaks `TFT_eSPI` / library compatibility).
- **Arduino Libraries:** `TFT_eSPI@2.5.43`, `XPT2046_Touchscreen@1.4`, `ArduinoJson@7.4.3`, `TJpg_Decoder@1.1.0`.
- **TFT_eSPI Pinout (`firmware/TFT_eSPI_User_Setup.h`):**
  - Must overwrite `Documents/Arduino/libraries/TFT_eSPI/User_Setup.h` before compiling.
  - `ST7789_DRIVER`, `TFT_RGB_ORDER TFT_BGR`, **`TFT_INVERSION_OFF`** (do NOT enable `TFT_INVERSION_ON`!), `USE_HSPI_PORT`, `MOSI 13`, `MISO 12`, `SCLK 14`, `CS 15`, `DC 2`, `RST -1`, `BL 21`.
- **Touch SPI (VSPI):** `IRQ 36`, `MOSI 32`, `MISO 39`, `CLK 25`, `CS 33`.
- **Flashing Gotcha:** CYD 2-USB requires **holding the `BOOT` button** on the back during `esptool` `Connecting...` until `Writing...` begins, then tapping **`RESET`** once after 100%. Always click **Disconnect** in Web App first to free the COM port.

## 3. Current Firmware State (`AngyBirds-2.3`)
File: `firmware/AngyBirds_Deck/AngyBirds_Deck.ino` (pre-compiled binaries in `firmware/build/`).
- **Default Theme:** Theme `#2` (**Midnight Neon / Dark Purple** `#12101b` bg, `#211c32` cards, `#4c1d95` borders, `#a855f7` bars) across Home Monitor, 6-App Deck, and 6-Shortcut Grid.
- **3 Screens:**
  1. **Home System Monitor (`SCREEN_HOME`, auto-idle after 30s):** Live CPU, GPU (NVIDIA), RAM, Drive C:, Network (Up/Dn), Time/Date, and Custom Icon slot (`82×66px` stored at SPIFFS `/icon.jpg`).
  2. **6-App Deck (`SCREEN_APPS`):** 6 customizable app tiles with real `44×44px` SPIFFS JPEG logos (`/app0.jpg` .. `/app5.jpg`) rendered inside a dark-purple rounded pill badge (falls back to text badge if no logo). Tapping an app sends `{"t":"open","app":i}` over Serial.
  3. **6-Shortcut Grid (`SCREEN_ACTIONS`):** 6 customizable buttons per app (toggleable LED dot supported). Tapping sends `{"t":"act","app":i,"btn":b}`.
- **ACK-Verified SPIFFS Transfer Protocol:**
  - Home Icon: `icstart` → `icc` (180B raw chunks, base64, per-chunk ACK) → `icend` (`show: 0|1`, returns byte count `sz`). Clear via `icclr`.
  - App Logos: `alstart` (`i: 0..5`) → `alc` (180B chunks, per-chunk ACK) → `alend` (`show: 0|1`, returns `sz`). Clear via `alclr`.
- **Auto-Sleep Backlight (new in `2.3`):**
  - Controlled by `home` JSON fields `"as"` (`autoSleepEnabled`, default `true`) and `"ss"` (`sleepSec`, default `60`, stored in NVS keys `"asleep"` / `"ssec"`).
  - Turns off `TFT_BL` (`GPIO 21`) after `sleepSec` without PC telemetry or touch. First touch or incoming PC telemetry wakes backlight immediately without accidentally triggering buttons.
- **Touch Calibration:** 2-point on-screen calibration (`calstart`) saved permanently to NVS Flash.
- **RX Buffer:** `Serial.setRxBufferSize(4096)`.
- **Note on Arduino auto-prototypes:** Always write `struct ThemePalette` explicitly in function signatures.

## 4. Current Web App & Companion Server (`webapp/server.py`, `webapp/index.html`)
- **Single-Instance Silent Windows App:** Windows Mutex `Local\AngyBirdsStudioSingleInstance`, auto CH340 COM detection & auto-reconnect, Windows Startup registry toggle (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run\AngyBirdsStudio`), low-CPU background telemetry (`<0.3%` idle).
- **Real Windows Shortcut Execution:** 64-bit Win32 `SendInput` (`sizeof(INPUT) == 40`) with hardware scan codes (`MapVirtualKeyW`) + `KEYEVENTF_EXTENDEDKEY`, strictly locked to `targetProcess` window focus.
- **Smart Auto-Open App on ESP32 Tap:**
  - On `{"t":"open","app":i}`, checks strict PID window (`_find_window_by_pid_strict`) → focuses if visible; otherwise launches via `launchCmd` or auto-discovers from Windows Start Menu `.lnk`, `Get-StartApps` (`shell:AppsFolder\...`), Registry `App Paths`, and `PATH`.
  - Web App includes **`📦 Pick Installed App`**, **`📂 Browse...`** (native Windows STA OpenFileDialog), and **`▶ Test Open`**.
- **Real App Logos & Auto-Extraction:**
  - Bundled default 128×128 official logos for Discord (`app_0.png`), Brave (`app_1.png`), VS Code (`app_2.png`) in `webapp/default_logos/`.
  - **`✨ Auto Logo`** extracts 128×128 RGBA icons from `.lnk` / `.exe` (`PrivateExtractIcons`), UWP Store (`Get-AppxPackage`), or website favicons, and renders baseline 4:2:0 JPEGs (`optimize=False`) for `TJpg_Decoder`.
  - SerialBridge uses `transfer_lock` + ACK handshake (`send_and_wait_ack`) to guarantee 100% byte-for-byte SPIFFS transfers.
- **Other UI Features (must preserve!):**
  - Default Dark Purple (`Midnight Neon`) UI palette.
  - Wallpaper Engine live `Monitor0` background sync with explicit **`(only for strong computers)`** warning tag.
  - Bilingual 4-point startup disclaimer & `.ino`/Web guide modal.
  - Live Windows Mic status & peak monitor (`pycaw`).
  - Auto-Sleep Screen toggle switch + delay input (`sleepSec`).

## 5. Build Commands (Windows)
- **Compile Firmware (`arduino-cli`):**
  ```powershell
  & "C:\Program Files\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe" compile --config-file "C:\Users\Admin\.arduinoIDE\arduino-cli.yaml" --fqbn "esp32:esp32:esp32" --output-dir "<repo>\firmware\build" "<repo>\firmware\AngyBirds_Deck"
  ```
- **Rebuild Standalone `.exe` (PyInstaller):**
  ```powershell
  python -m PyInstaller --noconfirm --onefile --noconsole --name "AngyBirds_Studio" --distpath "<repo>" --add-data "<repo>\webapp\index.html;." --add-data "<repo>\webapp\default_logos;default_logos" --hidden-import "comtypes.stream" --hidden-import "pycaw.pycaw" --hidden-import "serial.tools.list_ports" "<repo>\webapp\server.py"
  ```
- **Important Windows Agent Note:** Always stop any `AngyBirds_Studio.exe` launched from an agent terminal after smoke-testing, so the user launches it directly from Desktop in their interactive desktop session (`WinSta0\Default` where `EnumWindows`/`SendInput` work).

## 6. Planned Next Feature (Discussed with User)
- **Remote Wake-on-LAN (WoL) for Desktop PC:**
  - User will plug the ESP32 into their **Desktop PC** (which connects via Ethernet cable to a Mesh Wi-Fi satellite node, with BIOS `ErP Ready = Disabled`, `Wake on LAN = Enabled`, `USB Power in S5 = Enabled`, Windows `Wake on Magic Packet = Enabled`, `Shutdown Wake-On-Lan = Enabled`, `Fast Startup = Off`).
  - Goal: While Desktop PC is shut down, Always-On USB keeps ESP32 powered (with Auto-Sleep backlight turned off at night) and connected to home Wi-Fi so the user can wake the Desktop PC remotely from their phone (e.g., via Telegram Bot `/wake` or phone shortcut/MQTT) and configure Wi-Fi SSID/password, target Desktop PC MAC address, and Bot Token directly inside the Web App!
