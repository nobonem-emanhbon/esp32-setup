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

## 3. Current Firmware State (`AngyBirds-2.4`)
File: `firmware/AngyBirds_Deck/AngyBirds_Deck.ino` (pre-compiled binaries in `firmware/build/`).
- **Default Theme:** Theme `#2` (**Midnight Neon / Dark Purple** `#12101b` bg, `#211c32` cards, `#4c1d95` borders, `#a855f7` bars) across Home Monitor, 6-App Deck, and 6-Shortcut Grid.
- **3 Screens:**
  1. **Home System Monitor (`SCREEN_HOME`, auto-idle after 30s):** Live CPU, GPU (NVIDIA), RAM, Drive C:, Network (Up/Dn), Time/Date, and Custom Icon slot (`82×66px` stored at SPIFFS `/icon.jpg`).
  2. **6-App Deck (`SCREEN_APPS`):** 6 customizable app tiles with real `44×44px` SPIFFS JPEG logos (`/app0.jpg` .. `/app5.jpg`) rendered inside a dark-purple rounded pill badge (falls back to text badge if no logo). Tapping an app sends `{"t":"open","app":i}` over Serial. Shows a quick **`WAKE`** button on top bar when PC is offline and Wi-Fi + MAC are configured.
  3. **6-Shortcut Grid (`SCREEN_ACTIONS`):** 6 customizable buttons per app (toggleable LED dot supported). Tapping sends `{"t":"act","app":i,"btn":b}`.
- **ACK-Verified SPIFFS Transfer Protocol:**
  - Home Icon: `icstart` → `icc` (180B raw chunks, base64, per-chunk ACK) → `icend` (`show: 0|1`, returns byte count `sz`). Clear via `icclr`.
  - App Logos: `alstart` (`i: 0..5`) → `alc` (180B chunks, per-chunk ACK) → `alend` (`show: 0|1`, returns `sz`). Clear via `alclr`.
- **Auto-Sleep Backlight (`2.3+`):**
  - Controlled by `home` JSON fields `"as"` (`autoSleepEnabled`, default `true`) and `"ss"` (`sleepSec`, default `60`, stored in NVS keys `"asleep"` / `"ssec"`).
  - Turns off `TFT_BL` (`GPIO 21`) after `sleepSec` without PC telemetry or touch. First touch or incoming PC telemetry wakes backlight immediately without accidentally triggering buttons.
- **Wi-Fi & Remote Wake-on-LAN (`new in 2.4`):**
  - Stored separately in NVS namespace `"angynet"` (`NetConfig`): Wi-Fi 2.4 GHz SSID/pass, target PC Ethernet MAC, mDNS hostname (`angybirds.local`), LAN Web toggle, `ntfy.sh` 4G remote topic, security PIN, and optional status push topic.
  - **Local LAN Web (`http://angybirds.local` / `http://<ESP32_IP>`):** Dark Purple mobile web UI showing live PC Online/Off status, PIN-protected **WAKE PC** Magic Packet trigger (subnet directed + global UDP broadcast on ports 9 & 7), and remote screen backlight toggle.
  - **4G Remote Wake (`ntfy.sh`):** Dedicated Core 0 FreeRTOS HTTPS NDJSON stream listener (`ntfyWorkerTask`) with PIN validation, duplicate message ID guard, and optional reverse push notification when PC finishes booting back online.
  - **Serial Commands:** `{"t":"net",...}`, `{"t":"netget"}`, `{"t":"wol"}`, and status reports `{"t":"netst",...}`.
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
- **Wi-Fi & Wake-on-LAN Studio Tab (`new in 2.4`):**
  - Dedicated bilingual **🌐 Wi-Fi & Wake PC** tab in `webapp/index.html` + `/api/wol/*` endpoints in `webapp/server.py` (`detect-mac`, `generate`, `save`, `test`, `refresh`).
  - Auto-detects physical Ethernet MAC via `psutil` (skipping VPN/virtual adapters like Radmin/Hyper-V/Loopback).
  - Generates cryptographically random `ntfy.sh` wake topic, 4-digit security PIN, and optional PC Online status push topic; includes 1-click Copy buttons and dynamic iOS Shortcuts setup guide.
  - Both the top **💾 Save & Sync ESP32** button (`sync_full_config`) and the tab's **💾 Save & Sync Wi-Fi / WoL** button sync Wi-Fi/WoL settings to ESP32 NVS Flash.
  - **Privacy Rule:** Local `config.json` (which holds the user's Wi-Fi SSID/password, private `ntfyTopic`, and PIN) is listed in `.gitignore` — **NEVER commit `config.json` or personal Wi-Fi/ntfy secrets to GitHub!**
- **Other UI Features (must preserve!):**
  - Default Dark Purple (`Midnight Neon`) UI palette.
  - Wallpaper Engine live `Monitor0` background sync with explicit **`(only for strong computers)`** warning tag.
  - Bilingual 4-point startup disclaimer & `.ino`/Web guide modal.
  - Live Windows Mic status & peak monitor (`pycaw`).
  - Auto-Sleep Screen toggle switch + delay input (`sleepSec`).

## 5. Build Commands (Windows)
- **Compile Firmware (`arduino-cli`):**
  ```powershell
  arduino-cli compile --fqbn "esp32:esp32:esp32" --output-dir "<repo>\firmware\build" "<repo>\firmware\AngyBirds_Deck"
  ```
  *(Requires `esp32:esp32@2.0.17` + `TFT_eSPI@2.5.43` with `User_Setup.h` copied from `firmware/TFT_eSPI_User_Setup.h`, `XPT2046_Touchscreen@1.4`, `ArduinoJson@7.4.3`, `TJpg_Decoder@1.1.0`. Current `AngyBirds-2.4` build: `1,072,489 bytes` = `81%` of default 1.3MB Flash partition, `271 KB` free DRAM.)*
- **Rebuild Standalone `.exe` (PyInstaller):**
  ```powershell
  python -m PyInstaller --noconfirm --onefile --noconsole --name "AngyBirds_Studio" --icon "<repo>\webapp\logo.ico" --distpath "<repo>" --add-data "<repo>\webapp\index.html;." --add-data "<repo>\webapp\logo.png;." --add-data "<repo>\webapp\logo.ico;." --add-data "<repo>\webapp\default_logos;default_logos" --hidden-import "comtypes.stream" --hidden-import "pycaw.pycaw" --hidden-import "serial.tools.list_ports" "<repo>\webapp\server.py"
  ```
- **Important Windows Agent Note:** Always stop any `AngyBirds_Studio.exe` launched from an agent terminal after smoke-testing, so the user launches it directly from Desktop in their interactive desktop session (`WinSta0\Default` where `EnumWindows`/`SendInput` work).

## 6. Completed Desktop PC WoL Milestone & Latest Status (2026-12-07)
See [`SESSION_LOG.md`](SESSION_LOG.md) for the full step-by-step log of the Desktop PC session.
- **Desktop PC Hardware Verified:** ASRock B550M Pro4 (BIOS `P3.90`), Realtek PCIe GbE Family Controller (`Ethernet`, 1 Gbps), CH340 USB-Serial connected to **rear motherboard USB port** (`COM4`, stays powered in S5; front case USB cut power in S5!).
- **BIOS + Windows WoL Verified End-to-End:**
  - BIOS (`Advanced → ACPI Configuration`): `PCIE Devices Power On = Enabled`, `Deep Sleep = Disabled` (keeps both Ethernet NIC and rear USB powered in S5).
  - Windows: `Fast Startup = OFF` (`HiberbootEnabled = 0`), `Wake on Magic Packet = Enabled`, `Shutdown Wake-On-Lan = Enabled`, `Wake on pattern match = Disabled`, `wake_armed = Realtek PCIe GbE Family Controller`.
  - Windows Lock Screen / Local Account password removed (`Accounts → Sign-in options → Password`) so remote WoL boots straight into Desktop for seamless **Moonlight** remote access from iPhone 17 (iOS 27).
- **End-to-End Tested & Working:** ESP32 `AngyBirds-2.4` stays powered when PC shuts down (backlight auto-sleeps after 60s), listens on both **4G `ntfy.sh` (Core 0 FreeRTOS HTTPS stream + iOS Shortcuts 1-tap / Siri)** and **Local LAN Web (`http://angybirds.local`)**, wakes the Desktop PC cleanly from complete Shutdown (S5), and boots straight into Desktop + `AngyBirds Studio`!
