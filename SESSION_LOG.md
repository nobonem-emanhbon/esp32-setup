# Ảngy Birds — Development Session Log (`AngyBirds-2.4` Desktop PC Handoff)

**Date:** 2026-12-07  
**Target Environment:** Desktop PC (`ASRock B550M Pro4`, BIOS `P3.90`, `Realtek PCIe GbE Family Controller`, Windows 11) + ESP32-2432S028R (CYD 2.8" 2-USB, CH340) + iPhone 17 (iOS 27, Shortcuts + Moonlight).

---

## 1. Summary of Completed Work

### A. Firmware Upgraded: `AngyBirds-2.3` → `AngyBirds-2.4` (`firmware/AngyBirds_Deck/AngyBirds_Deck.ino`)
- **Zero extra Arduino libraries required:** Uses built-in `WiFi.h`, `WiFiUdp.h`, `WebServer.h`, `ESPmDNS.h`, `WiFiClientSecure.h`, `HTTPClient.h` from `esp32:esp32@2.0.17`.
- **Separate NVS Namespace (`"angynet"`):** Stores `NetConfig` (`wifiEnabled`, `lanWebEnabled`, `ntfyEnabled`, `ssid`, `pass`, `mac`, `host`, `ntfyTopic`, `ntfyPin`, `ntfyStatusTopic`) without disturbing existing `"angydeck"` Home/Apps/Calibration data.
- **Wake-on-LAN Magic Packet (`sendWakeOnLan()`):** Builds 102-byte Magic Packet (`6×0xFF + 16×MAC`) and broadcasts 3× to both subnet directed broadcast (ports 9 & 7) and global broadcast `255.255.255.255` (port 9).
- **Local LAN Web Server (`http://angybirds.local` & `http://<ESP32_IP>`):**
  - Compact Dark Purple mobile UI stored in `PROGMEM` (zero RAM overhead).
  - Routes: `GET /`, `GET /api/status` (live PC Online/Off based on USB telemetry freshness `<12s`, MAC, IP, RSSI, backlight state, fw version), `POST /api/wake` (PIN-checked), `POST /api/bl` (PIN-checked remote LCD backlight toggle).
- **4G Remote Wake (`ntfy.sh`) on Dedicated Core 0 FreeRTOS Task (`ntfyWorkerTask`, 10 KB stack):**
  - Connects via `WiFiClientSecure` over `HTTP/1.0` NDJSON stream (`GET /<topic>/json`), never blocking Core 1 Serial/Touch/TFT loop.
  - Validates PIN from either JSON (`{"pin":"..."}` — ideal for Apple iOS Shortcuts) or plain text (`<pin>`, `wake:<pin>`), deduplicates by message `id`, and triggers `pendingRemoteWake` safely on Core 1.
  - Pauses network activity during SPIFFS image transfers (`bgReceiving || icReceiving || alReceiving`).
  - Supports optional reverse push notification on `ntfyStatusTopic` when wake packet is sent and when PC transitions from Offline → Online after waking.
- **On-Screen CYD `WAKE` Button:** Appears on the `SCREEN_APPS` top bar (`x=160..232, y=4..34`) only when PC is offline and Wi-Fi + MAC are ready.
- **New Serial JSON Commands:**
  - `{"t":"net",...}` → save & apply Wi-Fi/WoL settings (`ack: "net"` + `netst`)
  - `{"t":"netget"}` → reply with `{"t":"netst","en":...,"con":...,"ip":...,"rssi":...,"host":...,"lan":...,"ntfy":...,"ncon":...,"mac":...}`
  - `{"t":"wol"}` → test-send WoL Magic Packet (`ack: "wol"`)
- **Compiled & Flashed Successfully:**
  - Binary size: `1,072,489 bytes` (`81%` of default 1.3 MB app partition), `55,932 bytes` global RAM (`17%`, leaving `271,748 bytes` free).
  - Pre-compiled build artifacts updated in `firmware/build/`.
  - Flashed cleanly onto ESP32-D0WD-V3 (rev v3.1) and verified `{"t":"pong","fw":"AngyBirds-2.4"}` + live LAN `/api/status` + live `ntfy.sh` connection.

### B. Web App & Standalone Binary Updated (`webapp/server.py`, `webapp/index.html`, `AngyBirds_Studio.exe`)
- **Backend (`webapp/server.py`):**
  - Added `"wol"` config schema + backward-compatible `_ensure_wol_defaults()`.
  - Added pure-Python `detect_pc_lan_mac()` using `psutil` (auto-skips virtual/VPN/loopback adapters like Radmin VPN).
  - Added `generate_wol_secrets()` using `secrets` module (random 12-char wake topic, 4-digit PIN, status topic).
  - Added `SerialBridge.sync_wol_config()`, `SerialBridge.trigger_wol_test()`, `netst`/`wol` incoming message handlers, and updated firmware version checks to include `"2.4"`.
  - Added routes: `GET /api/wol/detect-mac`, `POST /api/wol/generate`, `POST /api/wol/save`, `POST /api/wol/test`, `POST /api/wol/refresh`, and exposed `netStatus` in `/api/status`.
  - **UX Fix Applied:** Unified top **`💾 Save & Sync ESP32`** (`sync_full_config`) to also push `wol` config on firmware `2.4+`, so clicking either Save button syncs everything.
- **Frontend (`webapp/index.html`):**
  - Added bilingual (VI/EN) **🌐 Wi-Fi & Wake PC** tab with live ESP32 Wi-Fi IP / `angybirds.local` / `ntfy.sh` status bar, SSID/Password inputs (with eye toggle), Auto-Detect MAC button, Secret Topic & PIN generator, 1-click Copy buttons, Test Wake-on-LAN button, and dynamic iPhone Shortcuts setup guide.
- **Rebuilt Standalone Executable:** Rebuilt `AngyBirds_Studio.exe` via PyInstaller (`Python 3.12.10`, `PyInstaller 6.22.3`).
- **Security / `.gitignore` Hardening:** Added `config.json`, `app_logos/`, `webapp/app_logos/`, `bg_cache.jpg`, `custom_icon.jpg` to `.gitignore` so personal Wi-Fi credentials and private `ntfy` topics/PINs are never pushed to GitHub.

### C. Desktop PC Hardware, BIOS, Windows & iPhone 17 Verification
- **Windows WoL Config:** Confirmed `Fast Startup = OFF` (`HiberbootEnabled = 0`), `Wake on Magic Packet = Enabled`, `Shutdown Wake-On-Lan = Enabled`, `Wake on pattern match = Disabled`, `wake_armed = Realtek PCIe GbE Family Controller`.
- **BIOS (`ASRock B550M Pro4`, `Advanced → ACPI Configuration`):** `PCIE Devices Power On = Enabled`, `Deep Sleep = Disabled`.
- **Important Hardware Discovery:** Front-panel PC case USB port cut 5V power when shut down; moving ESP32 to a **rear motherboard USB port** kept ESP32 powered in S5 (Windows assigned `COM4`, auto-detected by `AngyBirds Studio`).
- **iPhone 17 (iOS 27) + Moonlight Flow Verified:**
  - Created 1-tap iOS Shortcut (`POST` JSON `{"pin":"<PIN>"}` to `https://ntfy.sh/<topic>`) pinned to Home Screen + Siri support.
  - Verified remote Wake-on-LAN boots the Desktop PC from complete Shutdown (S5).
  - Removed Windows Local Account password (`Settings → Accounts → Sign-in options → Password`) so PC bypasses Lock Screen straight into Desktop for immediate **Moonlight** remote sessions.

---

## 2. Notes & Ideas for Next Development Session (Laptop)
- Remember to keep `esp32:esp32@2.0.17` pinned (do NOT upgrade to 3.x/4.x) and preserve `firmware/TFT_eSPI_User_Setup.h`.
- On any new machine after `git pull`, `config.json` is intentionally git-ignored (auto-created on first run of `AngyBirds_Studio.exe`).
- Potential next features to explore:
  1. Remote **Sleep / Shutdown / Restart PC** actions from `angybirds.local` / `ntfy.sh` (forwarded by ESP32 over USB Serial to `AngyBirds Studio` on Windows when PC is online).
  2. Live PC telemetry mini-dashboard (CPU/GPU/RAM/Temp) shown directly on `http://angybirds.local`.
  3. Update `index.html` (GitHub Pages landing page) to highlight `AngyBirds-2.4` Wi-Fi & 4G Remote Wake-on-LAN features.
