/*
 * ============================================================================
 *  ANGY BIRDS — ESP32 CYD 2.8" Smart Stream Deck & PC System Monitor
 *  Hardware : ESP32-2432S028R (CYD 2.8" 320x240, 2-USB / Micro-USB + Type-C)
 *  Features :
 *    1. 6-App Home Deck (Discord, Brave, VS Code + 3 customizable empty slots)
 *    2. 6-Shortcut Grid per App (fully customizable from the Desktop Web App)
 *    3. Auto-Return to PC System Monitor after 30s idle (configurable via Web App)
 *       displaying CPU, GPU, RAM, Drive C:, Network, Time + Cute Cat Mascot
 *    4. Persistent NVS Flash storage (Preferences) + live USB Serial sync
 * ============================================================================
 */

#include <SPI.h>
#include <FS.h>
#include <SPIFFS.h>
#include <TFT_eSPI.h>
#include <TJpg_Decoder.h>
#include <XPT2046_Touchscreen.h>
#include <ArduinoJson.h>
#include <Preferences.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <WebServer.h>
#include <ESPmDNS.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>

// ---------------- CYD 2.8" Touch SPI Pins ----------------
#define XPT2046_IRQ   36
#define XPT2046_MOSI  32
#define XPT2046_MISO  39
#define XPT2046_CLK   25
#define XPT2046_CS    33

SPIClass touchSPI = SPIClass(VSPI);
XPT2046_Touchscreen ts(XPT2046_CS, XPT2046_IRQ);
TFT_eSPI tft = TFT_eSPI();
Preferences prefs;

// ---------------- Data Structures ----------------
#define NUM_APPS 6
#define NUM_BTNS 6

struct ShortcutBtn {
  bool enabled;
  bool toggleable;
  bool toggled;
  char label[14];
  char sub[14];
  uint16_t color;
};

struct AppSlot {
  bool enabled;
  char name[14];
  char icon[4];
  uint16_t color;
  ShortcutBtn btns[NUM_BTNS];
};

struct HomeConfig {
  uint8_t theme;       // 0=Cream, 1=CyberDark, 2=Neon, 3=Matcha
  uint16_t idleSec;    // Default 30 seconds
  uint8_t mask;        // Bitmask: 0=CPU 1=GPU 2=RAM 3=DRV 4=NET 5=TIME 6=CAT
  uint8_t rotation;    // 1 or 3 (landscape)
  uint8_t touchFlip;   // 0=normal, 1=flipX, 2=flipY, 3=flipXY
  char title[16];      // Top bar title
};

struct SysStats {
  int cpuPct;
  float cpuTemp;
  float cpuPower;
  int gpuPct;
  float gpuTemp;
  float gpuPower;
  float ramUsed;
  float ramTotal;
  int drvPct;
  float netUp;
  float netDown;
  char timeStr[12];
  char dateStr[14];
  bool valid;
};

struct TouchCal {
  int16_t x0;
  int16_t x1;
  int16_t y0;
  int16_t y1;
};

struct NetConfig {
  bool wifiEnabled;
  bool lanWebEnabled;
  bool ntfyEnabled;
  char ssid[36];
  char pass[68];
  char mac[20];
  char host[24];
  char ntfyTopic[48];
  char ntfyPin[16];
  char ntfyStatusTopic[48];
};

AppSlot apps[NUM_APPS];
HomeConfig homeCfg;
SysStats stats;
TouchCal touchCal = { 300, 3800, 820, 3780 };
NetConfig netCfg;
uint8_t calStep = 0; // 0=normal, 1=tap top-left (20,20), 2=tap bottom-right (300,220)
int16_t calRx1 = 0, calRy1 = 0;

enum ScreenMode { SCREEN_HOME = 0, SCREEN_APPS = 1, SCREEN_ACTIONS = 2 };
ScreenMode curScreen = SCREEN_APPS;
int activeApp = 0;

unsigned long lastActivityMs = 0;
unsigned long lastTouchMs = 0;
unsigned long lastSysRxMs = 0;
bool autoSleepEnabled = true;
uint16_t sleepSec = 60;       // Turn off backlight after 60s without PC/touch activity
bool screenAsleep = false;
bool homeStaticDrawn = false;
bool spiffsReady = false;
bool bgEnabled = false;
bool bgReceiving = false;
File bgFile;
bool iconEnabled = false;
bool icReceiving = false;
size_t icBytes = 0;
File icFile;
bool alReceiving = false;
int alIdx = -1;
size_t alBytes = 0;
File alFile;

// ---------------- Wi-Fi / WoL / Local Web / ntfy.sh State ----------------
WebServer lanServer(80);
WiFiUDP wolUdp;
bool lanServerStarted = false;
bool mdnsStarted = false;
bool wifiEverConnected = false;
unsigned long lastWifiAttemptMs = 0;
unsigned long lastNetStatusPushMs = 0;
unsigned long lastWakeSentMs = 0;
bool prevPcOnline = true;
volatile bool pendingRemoteWake = false;
volatile bool pendingOnlineNotify = false;
volatile bool pendingWakeAckNotify = false;
volatile bool ntfyConnected = false;
volatile uint32_t netCfgRevision = 1;
TaskHandle_t ntfyTaskHandle = NULL;
char lastNtfyId[24] = "";

String serialBuf = "";

// ---------------- JPEG & Base64 Helpers for PC Wallpaper Sync ----------------
bool tft_output(int16_t x, int16_t y, uint16_t w, uint16_t h, uint16_t* bitmap) {
  if (y >= tft.height()) return 0;
  tft.pushImage(x, y, w, h, bitmap);
  return 1;
}

bool hasWallpaper() {
  return bgEnabled && spiffsReady && SPIFFS.exists("/bg.jpg");
}

void drawBgOrColor(uint16_t fallbackColor) {
  if (hasWallpaper()) {
    TJpgDec.drawFsJpg(0, 0, "/bg.jpg");
  } else {
    tft.fillScreen(fallbackColor);
  }
}

int b64Val(char c) {
  if (c >= 'A' && c <= 'Z') return c - 'A';
  if (c >= 'a' && c <= 'z') return c - 'a' + 26;
  if (c >= '0' && c <= '9') return c - '0' + 52;
  if (c == '+') return 62;
  if (c == '/') return 63;
  return -1;
}

size_t b64Decode(const char* in, uint8_t* out, size_t maxOut) {
  size_t outLen = 0;
  int val = 0, valb = -8;
  for (const char* p = in; *p; p++) {
    int d = b64Val(*p);
    if (d == -1) continue;
    val = (val << 6) + d;
    valb += 6;
    if (valb >= 0) {
      if (outLen < maxOut) out[outLen++] = (uint8_t)((val >> valb) & 0xFF);
      valb -= 8;
    }
  }
  return outLen;
}

// ---------------- Color Helpers ----------------
uint16_t hexTo565(const char* hex) {
  if (!hex) return TFT_BLUE;
  if (hex[0] == '#') hex++;
  uint32_t rgb = strtoul(hex, NULL, 16);
  uint8_t r = (rgb >> 16) & 0xFF;
  uint8_t g = (rgb >> 8) & 0xFF;
  uint8_t b = rgb & 0xFF;
  return tft.color565(r, g, b);
}

struct ThemePalette {
  uint16_t bg;
  uint16_t card;
  uint16_t border;
  uint16_t text;
  uint16_t muted;
  uint16_t accent;
  uint16_t barBg;
  uint16_t barFill;
};

struct ThemePalette getPalette(uint8_t idx) {
  ThemePalette p;
  switch (idx) {
    case 1: // Cyber Dark
      p.bg      = tft.color565(15, 23, 42);
      p.card    = tft.color565(30, 41, 59);
      p.border  = tft.color565(51, 65, 85);
      p.text    = tft.color565(248, 250, 252);
      p.muted   = tft.color565(148, 163, 184);
      p.accent  = tft.color565(56, 189, 248);
      p.barBg   = tft.color565(15, 23, 42);
      p.barFill = tft.color565(14, 165, 233);
      break;
    case 2: // Midnight Neon
      p.bg      = tft.color565(18, 16, 27);
      p.card    = tft.color565(33, 28, 50);
      p.border  = tft.color565(76, 29, 149);
      p.text    = tft.color565(250, 245, 255);
      p.muted   = tft.color565(196, 181, 253);
      p.accent  = tft.color565(244, 63, 94);
      p.barBg   = tft.color565(18, 16, 27);
      p.barFill = tft.color565(168, 85, 247);
      break;
    case 3: // Matcha Mint
      p.bg      = tft.color565(236, 253, 245);
      p.card    = tft.color565(209, 250, 229);
      p.border  = tft.color565(110, 231, 183);
      p.text    = tft.color565(6, 78, 59);
      p.muted   = tft.color565(4, 120, 87);
      p.accent  = tft.color565(5, 150, 105);
      p.barBg   = tft.color565(236, 253, 245);
      p.barFill = tft.color565(16, 185, 129);
      break;
    default: // 0 = Warm Cream (Cat Dashboard Style)
      p.bg      = tft.color565(245, 240, 230);
      p.card    = tft.color565(236, 227, 212);
      p.border  = tft.color565(212, 196, 174);
      p.text    = tft.color565(94, 58, 36);
      p.muted   = tft.color565(140, 108, 84);
      p.accent  = tft.color565(160, 72, 38);
      p.barBg   = tft.color565(250, 247, 242);
      p.barFill = tft.color565(145, 86, 52);
      break;
  }
  return p;
}

// ---------------- Default Config & NVS Storage ----------------
void setBtn(int a, int b, bool en, const char* lbl, const char* sub, const char* hex, bool tog) {
  apps[a].btns[b].enabled = en;
  apps[a].btns[b].toggleable = tog;
  apps[a].btns[b].toggled = false;
  strncpy(apps[a].btns[b].label, lbl, 13); apps[a].btns[b].label[13] = '\0';
  strncpy(apps[a].btns[b].sub,   sub, 13); apps[a].btns[b].sub[13] = '\0';
  apps[a].btns[b].color = hexTo565(hex);
}

void initDefaults() {
  homeCfg.theme     = 2;     // Midnight Neon (Dark Purple default)
  homeCfg.idleSec   = 30;    // 30s auto-return to Home Monitor
  homeCfg.mask      = 0x7F;  // All 7 widgets visible
  homeCfg.rotation  = 1;     // Landscape
  homeCfg.touchFlip = 0;
  strcpy(homeCfg.title, "ANGY BIRDS");

  // Clear all 6 slots
  for (int i = 0; i < NUM_APPS; i++) {
    apps[i].enabled = false;
    snprintf(apps[i].name, 14, "Slot %d", i + 1);
    strcpy(apps[i].icon, "+");
    apps[i].color = hexTo565("#334155");
    for (int b = 0; b < NUM_BTNS; b++) {
      setBtn(i, b, false, "Empty", "", "#1E293B", false);
    }
  }

  // Slot 0: Discord
  apps[0].enabled = true;
  strcpy(apps[0].name, "Discord");
  strcpy(apps[0].icon, "DC");
  apps[0].color = hexTo565("#5865F2");
  setBtn(0, 0, true, "Mic",      "Shift+M",    "#ED4245", true);
  setBtn(0, 1, true, "Cam",      "Ctrl+Alt+C", "#5865F2", true);
  setBtn(0, 2, true, "Deafen",   "Shift+D",    "#F59E0B", true);
  setBtn(0, 3, true, "Read Ch",  "Esc",        "#10B981", false);
  setBtn(0, 4, true, "Read All", "Shift+Esc",  "#0EA5E9", false);
  setBtn(0, 5, true, "Unread",   "Alt+Sh+Dn",  "#8B5CF6", false);

  // Slot 1: Brave
  apps[1].enabled = true;
  strcpy(apps[1].name, "Brave");
  strcpy(apps[1].icon, "BR");
  apps[1].color = hexTo565("#FB542B");
  setBtn(1, 0, true, "New Tab", "Ctrl+T",   "#FB542B", false);
  setBtn(1, 1, true, "Close",   "Ctrl+W",   "#EF4444", false);
  setBtn(1, 2, true, "Reopen",  "Shift+T",  "#F59E0B", false);
  setBtn(1, 3, true, "Private", "Shift+N",  "#7C3AED", false);
  setBtn(1, 4, true, "Mute",    "Tab Aud",  "#0EA5E9", true);
  setBtn(1, 5, true, "Reload",  "Hard F5",  "#10B981", false);

  // Slot 2: VS Code
  apps[2].enabled = true;
  strcpy(apps[2].name, "VS Code");
  strcpy(apps[2].icon, "VS");
  apps[2].color = hexTo565("#007ACC");
  setBtn(2, 0, true, "Terminal", "Ctrl+`",   "#007ACC", false);
  setBtn(2, 1, true, "Cmd Pal",  "Shift+P",  "#6366F1", false);
  setBtn(2, 2, true, "Save All", "Ctrl+S",   "#10B981", false);
  setBtn(2, 3, true, "Format",   "Alt+Sh+F", "#F59E0B", false);
  setBtn(2, 4, true, "Run/Dbg",  "F5",       "#22C55E", false);
  setBtn(2, 5, true, "Comment",  "Ctrl+/",   "#EC4899", false);

  // Initial placeholder telemetry
  stats.cpuPct = 0; stats.cpuTemp = 0; stats.cpuPower = 0;
  stats.gpuPct = 0; stats.gpuTemp = 0; stats.gpuPower = 0;
  stats.ramUsed = 0; stats.ramTotal = 0; stats.drvPct = 0;
  stats.netUp = 0; stats.netDown = 0;
  strcpy(stats.timeStr, "--:--:--");
  strcpy(stats.dateStr, "Waiting PC");
  stats.valid = false;
}

void saveConfigToFlash() {
  prefs.begin("angydeck", false);
  prefs.putBytes("home", &homeCfg, sizeof(HomeConfig));
  prefs.putBytes("apps", apps, sizeof(apps));
  prefs.putUChar("ver", 1);
  prefs.end();
}

void saveCalToFlash() {
  prefs.begin("angydeck", false);
  prefs.putBytes("cal", &touchCal, sizeof(TouchCal));
  prefs.end();
}

void loadConfigFromFlash() {
  prefs.begin("angydeck", true);
  if (prefs.getUChar("ver", 0) == 1) {
    if (prefs.getBytesLength("home") == sizeof(HomeConfig)) {
      prefs.getBytes("home", &homeCfg, sizeof(HomeConfig));
    }
    if (prefs.getBytesLength("apps") == sizeof(apps)) {
      prefs.getBytes("apps", apps, sizeof(apps));
    }
  }
  if (prefs.getBytesLength("cal") == sizeof(TouchCal)) {
    prefs.getBytes("cal", &touchCal, sizeof(TouchCal));
  }
  bgEnabled = prefs.getBool("bgon", false);
  iconEnabled = prefs.getBool("iconon", false);
  autoSleepEnabled = prefs.getBool("asleep", true);
  sleepSec = prefs.getUShort("ssec", 60);
  if (sleepSec < 10) sleepSec = 10;
  prefs.end();
}

void saveBgFlag(bool on) {
  bgEnabled = on;
  prefs.begin("angydeck", false);
  prefs.putBool("bgon", on);
  prefs.end();
}

void saveIconFlag(bool on) {
  iconEnabled = on;
  prefs.begin("angydeck", false);
  prefs.putBool("iconon", on);
  prefs.end();
}

void saveAutoSleepToFlash() {
  prefs.begin("angydeck", false);
  prefs.putBool("asleep", autoSleepEnabled);
  prefs.putUShort("ssec", sleepSec);
  prefs.end();
}

void initNetDefaults() {
  memset(&netCfg, 0, sizeof(NetConfig));
  netCfg.wifiEnabled = false;
  netCfg.lanWebEnabled = true;
  netCfg.ntfyEnabled = true;
  strcpy(netCfg.host, "angybirds");
}

void saveNetConfigToFlash() {
  prefs.begin("angynet", false);
  prefs.putBytes("cfg", &netCfg, sizeof(NetConfig));
  prefs.putUChar("ver", 1);
  prefs.end();
}

void loadNetConfigFromFlash() {
  initNetDefaults();
  prefs.begin("angynet", true);
  if (prefs.getUChar("ver", 0) == 1 && prefs.getBytesLength("cfg") == sizeof(NetConfig)) {
    prefs.getBytes("cfg", &netCfg, sizeof(NetConfig));
  }
  prefs.end();
  if (strlen(netCfg.host) == 0) strcpy(netCfg.host, "angybirds");
}

bool isPcOnline() {
  return stats.valid && (millis() - lastSysRxMs < 12000UL);
}

bool parseMacBytes(const char* macStr, uint8_t out[6]) {
  if (!macStr) return false;
  int idx = 0;
  int hi = -1;
  for (const char* p = macStr; *p && idx < 6; p++) {
    int v = -1;
    if (*p >= '0' && *p <= '9') v = *p - '0';
    else if (*p >= 'a' && *p <= 'f') v = *p - 'a' + 10;
    else if (*p >= 'A' && *p <= 'F') v = *p - 'A' + 10;
    if (v < 0) continue;
    if (hi < 0) hi = v;
    else {
      out[idx++] = (uint8_t)((hi << 4) | v);
      hi = -1;
    }
  }
  return idx == 6;
}

bool sendWakeOnLan() {
  if (WiFi.status() != WL_CONNECTED) return false;
  uint8_t mac[6];
  if (!parseMacBytes(netCfg.mac, mac)) return false;

  uint8_t pkt[102];
  for (int i = 0; i < 6; i++) pkt[i] = 0xFF;
  for (int i = 0; i < 16; i++) memcpy(pkt + 6 + i * 6, mac, 6);

  IPAddress ip = WiFi.localIP();
  IPAddress mask = WiFi.subnetMask();
  IPAddress bcast(
    (ip[0] & mask[0]) | (~mask[0]),
    (ip[1] & mask[1]) | (~mask[1]),
    (ip[2] & mask[2]) | (~mask[2]),
    (ip[3] & mask[3]) | (~mask[3])
  );
  IPAddress globalBcast(255, 255, 255, 255);

  for (int rep = 0; rep < 3; rep++) {
    wolUdp.beginPacket(bcast, 9);
    wolUdp.write(pkt, sizeof(pkt));
    wolUdp.endPacket();

    wolUdp.beginPacket(bcast, 7);
    wolUdp.write(pkt, sizeof(pkt));
    wolUdp.endPacket();

    wolUdp.beginPacket(globalBcast, 9);
    wolUdp.write(pkt, sizeof(pkt));
    wolUdp.endPacket();
    delay(35);
  }
  lastWakeSentMs = millis();
  return true;
}

bool checkWakePin(const String &provided) {
  if (strlen(netCfg.ntfyPin) == 0) return true;
  String expected(netCfg.ntfyPin);
  expected.trim();
  String p = provided;
  p.trim();
  if (p == expected) return true;
  if (p == ("wake:" + expected) || p == ("wake " + expected)) return true;
  if (p.startsWith("{")) {
    JsonDocument d;
    if (!deserializeJson(d, p)) {
      const char* jp = d["pin"] | "";
      if (strlen(jp) > 0 && expected == String(jp)) return true;
    }
  }
  return false;
}

void sendNetStatusSerial() {
  bool con = (WiFi.status() == WL_CONNECTED);
  String ipStr = con ? WiFi.localIP().toString() : "";
  int rssi = con ? WiFi.RSSI() : 0;
  Serial.printf(
    "{\"t\":\"netst\",\"en\":%d,\"con\":%d,\"ip\":\"%s\",\"rssi\":%d,\"host\":\"%s.local\",\"lan\":%d,\"ntfy\":%d,\"ncon\":%d,\"mac\":\"%s\"}\n",
    netCfg.wifiEnabled ? 1 : 0,
    con ? 1 : 0,
    ipStr.c_str(),
    rssi,
    netCfg.host,
    netCfg.lanWebEnabled ? 1 : 0,
    netCfg.ntfyEnabled ? 1 : 0,
    ntfyConnected ? 1 : 0,
    netCfg.mac
  );
}

static const char LAN_HTML[] PROGMEM = R"ABHTML(<!DOCTYPE html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="theme-color" content="#0e0b18">
<title>Angy Birds Remote</title>
<style>
*{box-sizing:border-box;font-family:-apple-system,Segoe UI,sans-serif}
body{margin:0;min-height:100vh;background:#0e0b18;color:#faf5ff;display:flex;align-items:center;justify-content:center;padding:18px}
.box{width:100%;max-width:380px;background:#171226;border:1px solid #4c1d95;border-radius:20px;padding:22px;box-shadow:0 18px 48px rgba(0,0,0,.55)}
.top{display:flex;align-items:center;justify-content:space-between;margin-bottom:16px}
.ttl{font-size:18px;font-weight:800;letter-spacing:.3px}
.pill{font-size:12px;font-weight:700;padding:5px 11px;border-radius:99px;background:#221a38;border:1px solid #3d2c63}
.pill.on{color:#4ade80;border-color:#22c55e}
.pill.off{color:#fbbf24;border-color:#f59e0b}
.meta{background:#221a38;border:1px solid #3d2c63;border-radius:12px;padding:11px 13px;font-size:12.5px;color:#c4b5fd;line-height:1.6;margin-bottom:14px}
input{width:100%;padding:12px 14px;border-radius:12px;border:1px solid #4c1d95;background:#12101b;color:#fff;font-size:15px;margin-bottom:12px;outline:none}
.btn{width:100%;padding:15px;border:0;border-radius:14px;font-size:16px;font-weight:800;color:#fff;cursor:pointer;margin-bottom:10px}
.wake{background:linear-gradient(135deg,#9333ea,#ec4899)}
.sub{background:#221a38;border:1px solid #4c1d95;font-size:13.5px;padding:11px}
.msg{min-height:22px;text-align:center;font-size:13px;color:#e9d5ff;margin-top:4px}
</style></head><body><div class="box">
<div class="top"><div class="ttl">Angy Birds Remote</div><div id="st" class="pill off">...</div></div>
<div id="meta" class="meta">Loading...</div>
<input id="pin" type="password" inputmode="numeric" placeholder="PIN (neu co / if set)" autocomplete="off">
<button class="btn wake" onclick="doWake()">WAKE PC</button>
<button class="btn sub" onclick="toggleBl()">Screen On / Off</button>
<div id="msg" class="msg"></div>
</div><script>
const p=document.getElementById('pin');p.value=localStorage.getItem('ab_pin')||'';
let blOn=true;
async function poll(){try{const r=await fetch('/api/status').then(x=>x.json());
const st=document.getElementById('st');st.textContent=r.pcOnline?'PC ONLINE':'PC OFF';
st.className='pill '+(r.pcOnline?'on':'off');blOn=!r.asleep;
document.getElementById('meta').innerHTML='<b>MAC:</b> '+(r.mac||'-')+'<br><b>ESP32:</b> '+r.ip+' ('+r.rssi+' dBm)<br><b>Host:</b> http://'+r.host;
}catch(e){}}
async function doWake(){localStorage.setItem('ab_pin',p.value);const m=document.getElementById('msg');m.textContent='Sending...';
try{const r=await fetch('/api/wake',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pin:p.value})}).then(x=>x.json());
m.textContent=r.ok?'Magic Packet sent!':'Error: '+(r.msg||'Denied');}catch(e){m.textContent='Network error';}}
async function toggleBl(){localStorage.setItem('ab_pin',p.value);
try{const r=await fetch('/api/bl',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pin:p.value,on:blOn?0:1})}).then(x=>x.json());
if(r.ok){blOn=!blOn;document.getElementById('msg').textContent=blOn?'Screen ON':'Screen OFF';}
else document.getElementById('msg').textContent='Error: '+(r.msg||'Denied');}catch(e){}}
poll();setInterval(poll,3000);
</script></body></html>)ABHTML";

void handleLanRoot() {
  lanServer.send_P(200, "text/html; charset=utf-8", LAN_HTML);
}

void handleLanStatus() {
  char buf[260];
  snprintf(buf, sizeof(buf),
    "{\"pcOnline\":%s,\"mac\":\"%s\",\"ip\":\"%s\",\"host\":\"%s.local\",\"rssi\":%d,\"asleep\":%s,\"fw\":\"AngyBirds-2.4\"}",
    isPcOnline() ? "true" : "false",
    netCfg.mac,
    WiFi.localIP().toString().c_str(),
    netCfg.host,
    WiFi.RSSI(),
    screenAsleep ? "true" : "false"
  );
  lanServer.send(200, "application/json", buf);
}

void handleLanWake() {
  String body = lanServer.arg("plain");
  String pinArg = lanServer.hasArg("pin") ? lanServer.arg("pin") : body;
  if (!checkWakePin(pinArg)) {
    lanServer.send(403, "application/json", "{\"ok\":false,\"msg\":\"Invalid PIN\"}");
    return;
  }
  bool ok = sendWakeOnLan();
  if (ok) {
    Serial.println("{\"t\":\"wol\",\"src\":\"lan\"}");
    lanServer.send(200, "application/json", "{\"ok\":true,\"msg\":\"Magic Packet sent\"}");
  } else {
    lanServer.send(500, "application/json", "{\"ok\":false,\"msg\":\"Invalid MAC or WiFi\"}");
  }
}

void handleLanBacklight() {
  String body = lanServer.arg("plain");
  String pinArg = lanServer.hasArg("pin") ? lanServer.arg("pin") : body;
  if (!checkWakePin(pinArg)) {
    lanServer.send(403, "application/json", "{\"ok\":false,\"msg\":\"Invalid PIN\"}");
    return;
  }
  bool on = screenAsleep;
  if (body.startsWith("{")) {
    JsonDocument d;
    if (!deserializeJson(d, body) && !d["on"].isNull()) {
      on = (d["on"] | 1) != 0;
    }
  }
  if (on) lastActivityMs = millis();
  setBacklight(on);
  lanServer.send(200, "application/json", on ? "{\"ok\":true,\"on\":1}" : "{\"ok\":true,\"on\":0}");
}

void startLanServices() {
  if (WiFi.status() != WL_CONNECTED) return;
  if (!lanServerStarted && netCfg.lanWebEnabled) {
    lanServer.on("/", HTTP_GET, handleLanRoot);
    lanServer.on("/api/status", HTTP_GET, handleLanStatus);
    lanServer.on("/api/wake", HTTP_POST, handleLanWake);
    lanServer.on("/api/bl", HTTP_POST, handleLanBacklight);
    lanServer.begin();
    lanServerStarted = true;
  }
  if (!mdnsStarted && netCfg.lanWebEnabled && strlen(netCfg.host) > 0) {
    if (MDNS.begin(netCfg.host)) {
      MDNS.addService("http", "tcp", 80);
      mdnsStarted = true;
    }
  }
}

void stopLanServices() {
  if (lanServerStarted) {
    lanServer.stop();
    lanServerStarted = false;
  }
  if (mdnsStarted) {
    MDNS.end();
    mdnsStarted = false;
  }
}

void applyWifiConfig() {
  netCfgRevision++;
  ntfyConnected = false;
  stopLanServices();
  if (!netCfg.wifiEnabled || strlen(netCfg.ssid) == 0) {
    WiFi.disconnect(true, false);
    WiFi.mode(WIFI_OFF);
    wifiEverConnected = false;
    return;
  }
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.persistent(false);
  WiFi.setHostname(netCfg.host);
  WiFi.begin(netCfg.ssid, netCfg.pass);
  lastWifiAttemptMs = millis();
}

void postNtfyStatus(const char* topic, const char* title, const char* body) {
  if (!topic || strlen(topic) < 3 || WiFi.status() != WL_CONNECTED) return;
  WiFiClientSecure client;
  client.setInsecure();
  client.setTimeout(6);
  HTTPClient http;
  String url = String("https://ntfy.sh/") + topic;
  if (http.begin(client, url)) {
    http.addHeader("Title", title);
    http.POST(body);
    http.end();
  }
}

void ntfyWorkerTask(void* param) {
  (void)param;
  for (;;) {
    // Handle one-shot outgoing status notifications first
    if (pendingWakeAckNotify) {
      pendingWakeAckNotify = false;
      if (strlen(netCfg.ntfyStatusTopic) >= 3) {
        postNtfyStatus(netCfg.ntfyStatusTopic, "Angy Birds Wake-on-LAN", "Da gui lenh bat PC (Magic Packet)!");
      }
    }
    if (pendingOnlineNotify) {
      pendingOnlineNotify = false;
      if (strlen(netCfg.ntfyStatusTopic) >= 3) {
        postNtfyStatus(netCfg.ntfyStatusTopic, "Angy Birds PC Online", "PC da khoi dong xong va san sang!");
      }
    }

    if (!netCfg.wifiEnabled || !netCfg.ntfyEnabled || strlen(netCfg.ntfyTopic) < 4 || WiFi.status() != WL_CONNECTED) {
      ntfyConnected = false;
      vTaskDelay(pdMS_TO_TICKS(1500));
      continue;
    }
    if (bgReceiving || icReceiving || alReceiving) {
      vTaskDelay(pdMS_TO_TICKS(500));
      continue;
    }

    uint32_t myRev = netCfgRevision;
    String topic(netCfg.ntfyTopic);
    WiFiClientSecure client;
    client.setInsecure();
    client.setTimeout(10);

    if (!client.connect("ntfy.sh", 443)) {
      ntfyConnected = false;
      vTaskDelay(pdMS_TO_TICKS(4000));
      continue;
    }

    String path = "/" + topic + "/json";
    if (strlen(lastNtfyId) > 0) {
      path += "?since=" + String(lastNtfyId);
    }

    client.print(String("GET ") + path + " HTTP/1.0\r\n" +
                 "Host: ntfy.sh\r\n" +
                 "User-Agent: AngyBirds-ESP32/2.4\r\n\r\n");

    // Skip HTTP response headers
    bool headersOk = false;
    unsigned long hdrStart = millis();
    while (client.connected() && (millis() - hdrStart < 8000)) {
      if (client.available()) {
        String h = client.readStringUntil('\n');
        h.trim();
        if (h.length() == 0) {
          headersOk = true;
          break;
        }
      } else {
        vTaskDelay(pdMS_TO_TICKS(20));
      }
    }

    if (!headersOk) {
      client.stop();
      ntfyConnected = false;
      vTaskDelay(pdMS_TO_TICKS(3000));
      continue;
    }

    ntfyConnected = true;
    unsigned long lastRx = millis();
    String line = "";

    while (client.connected() && myRev == netCfgRevision && WiFi.status() == WL_CONNECTED) {
      if (pendingWakeAckNotify || pendingOnlineNotify) {
        // Yield out briefly only if status topic needs to be posted on a separate TLS socket
        break;
      }
      if (bgReceiving || icReceiving || alReceiving) {
        vTaskDelay(pdMS_TO_TICKS(100));
        continue;
      }
      while (client.available()) {
        char c = (char)client.read();
        lastRx = millis();
        if (c == '\n') {
          line.trim();
          if (line.startsWith("{")) {
            JsonDocument doc;
            if (!deserializeJson(doc, line)) {
              const char* ev = doc["event"] | "";
              if (strcmp(ev, "message") == 0) {
                const char* mid = doc["id"] | "";
                const char* msg = doc["message"] | "";
                if (strlen(mid) > 0 && strcmp(mid, lastNtfyId) != 0) {
                  strncpy(lastNtfyId, mid, sizeof(lastNtfyId) - 1);
                  lastNtfyId[sizeof(lastNtfyId) - 1] = '\0';
                  if (checkWakePin(String(msg))) {
                    pendingRemoteWake = true;
                  }
                }
              }
            }
          }
          line = "";
        } else if (c != '\r' && line.length() < 512) {
          line += c;
        }
      }
      // ntfy sends keepalive every ~45s; reconnect if silent > 75s
      if (millis() - lastRx > 75000UL) break;
      vTaskDelay(pdMS_TO_TICKS(40));
    }

    client.stop();
    ntfyConnected = false;
    vTaskDelay(pdMS_TO_TICKS(1000));
  }
}

void setBacklight(bool on) {
  digitalWrite(TFT_BL, on ? HIGH : LOW);
  screenAsleep = !on;
}

void wakeScreenIfAsleep() {
  if (screenAsleep) {
    setBacklight(true);
  }
}

void drawCalCrosshair(int cx, int cy, const char* msg) {
  tft.fillScreen(tft.color565(15, 23, 42));
  tft.drawFastHLine(cx - 14, cy, 29, TFT_YELLOW);
  tft.drawFastVLine(cx, cy - 14, 29, TFT_YELLOW);
  tft.drawCircle(cx, cy, 10, TFT_YELLOW);
  tft.fillCircle(cx, cy, 3, TFT_RED);
  tft.setTextDatum(MC_DATUM);
  tft.setTextColor(TFT_WHITE, tft.color565(15, 23, 42));
  tft.drawString("TOUCH CALIBRATION", 160, 95, 2);
  tft.setTextColor(TFT_YELLOW, tft.color565(15, 23, 42));
  tft.drawString(msg, 160, 128, 2);
}

// ---------------- Custom User Icon Slot (88x72) ----------------
void drawCustomIconSlot(int x, int y, int w, int h, struct ThemePalette &p) {
  if (iconEnabled && spiffsReady && SPIFFS.exists("/icon.jpg")) {
    TJpgDec.drawFsJpg(x + 3, y + 3, "/icon.jpg");
  } else {
    tft.setTextDatum(MC_DATUM);
    if (hasWallpaper()) tft.setTextColor(tft.color565(203, 213, 225));
    else tft.setTextColor(p.muted, p.card);
    tft.drawString("+", x + w / 2, y + h / 2 - 10, 4);
    tft.drawString("ICON", x + w / 2, y + h / 2 + 16, 1);
  }
}

// ---------------- Progress Bar Helper ----------------
void drawBar(int x, int y, int w, int h, int pct, struct ThemePalette &p) {
  if (pct < 0) pct = 0;
  if (pct > 100) pct = 100;
  tft.fillRoundRect(x, y, w, h, 3, p.barBg);
  tft.drawRoundRect(x, y, w, h, 3, p.border);
  int fw = ((w - 4) * pct) / 100;
  if (fw > 2) {
    tft.fillRoundRect(x + 2, y + 2, fw, h - 4, 2, p.barFill);
  }
}

// ---------------- Screen A: Home System Monitor ----------------
void drawHomeStatic() {
  bool wp = hasWallpaper();
  ThemePalette p = getPalette(wp ? 1 : homeCfg.theme);
  drawBgOrColor(p.bg);
  uint16_t bd = wp ? tft.color565(125, 211, 252) : p.border;

  // Row 1: CPU (6,6,151,78) & GPU (163,6,151,78)
  if (homeCfg.mask & (1 << 0)) {
    if (!wp) tft.fillRoundRect(6, 6, 151, 78, 8, p.card);
    tft.drawRoundRect(6, 6, 151, 78, 8, bd);
    tft.setTextDatum(TL_DATUM);
    if (wp) tft.setTextColor(TFT_WHITE); else tft.setTextColor(p.text, p.card);
    tft.drawString("CPU", 14, 12, 2);
    if (wp) tft.setTextColor(tft.color565(203, 213, 225)); else tft.setTextColor(p.muted, p.card);
    tft.drawString("TEMP", 14, 45, 1);
    tft.drawString("POWER", 84, 45, 1);
  }
  if (homeCfg.mask & (1 << 1)) {
    if (!wp) tft.fillRoundRect(163, 6, 151, 78, 8, p.card);
    tft.drawRoundRect(163, 6, 151, 78, 8, bd);
    tft.setTextDatum(TL_DATUM);
    if (wp) tft.setTextColor(TFT_WHITE); else tft.setTextColor(p.text, p.card);
    tft.drawString("GPU", 171, 12, 2);
    if (wp) tft.setTextColor(tft.color565(203, 213, 225)); else tft.setTextColor(p.muted, p.card);
    tft.drawString("TEMP", 171, 45, 1);
    tft.drawString("POWER", 241, 45, 1);
  }

  // Row 2: RAM & Cat Mascot
  bool showCat = (homeCfg.mask & (1 << 6)) != 0;
  int ramW = showCat ? 214 : 308;
  if (homeCfg.mask & (1 << 2)) {
    if (!wp) tft.fillRoundRect(6, 90, ramW, 72, 8, p.card);
    tft.drawRoundRect(6, 90, ramW, 72, 8, bd);
    tft.setTextDatum(TL_DATUM);
    if (wp) tft.setTextColor(TFT_WHITE); else tft.setTextColor(p.text, p.card);
    tft.drawString("RAM", 14, 96, 2);
    if (wp) tft.setTextColor(tft.color565(203, 213, 225)); else tft.setTextColor(p.muted, p.card);
    tft.drawString("Total", 14, 126, 1);
    tft.drawString("Used",  112, 126, 1);
  }
  if (showCat) {
    if (!wp) tft.fillRoundRect(226, 90, 88, 72, 8, p.card);
    drawCustomIconSlot(226, 90, 88, 72, p);
    tft.drawRoundRect(226, 90, 88, 72, 8, bd);
  }

  // Row 3: DRIVE C: (6,168,94,66), NETWORK (106,168,104,66), TIME (216,168,98,66)
  if (homeCfg.mask & (1 << 3)) {
    if (!wp) tft.fillRoundRect(6, 168, 94, 66, 8, p.card);
    tft.drawRoundRect(6, 168, 94, 66, 8, bd);
    tft.setTextDatum(TL_DATUM);
    if (wp) tft.setTextColor(TFT_WHITE); else tft.setTextColor(p.text, p.card);
    tft.drawString("DRIVE C:", 12, 174, 2);
  }
  if (homeCfg.mask & (1 << 4)) {
    if (!wp) tft.fillRoundRect(106, 168, 104, 66, 8, p.card);
    tft.drawRoundRect(106, 168, 104, 66, 8, bd);
    tft.setTextDatum(TL_DATUM);
    if (wp) tft.setTextColor(TFT_WHITE); else tft.setTextColor(p.text, p.card);
    tft.drawString("NETWORK", 112, 174, 2);
    if (wp) tft.setTextColor(tft.color565(203, 213, 225)); else tft.setTextColor(p.muted, p.card);
    tft.drawString("UP", 112, 196, 1);
    tft.drawString("DN", 112, 214, 1);
  }
  if (homeCfg.mask & (1 << 5)) {
    if (!wp) tft.fillRoundRect(216, 168, 98, 66, 8, p.card);
    tft.drawRoundRect(216, 168, 98, 66, 8, bd);
    tft.setTextDatum(TL_DATUM);
    if (wp) tft.setTextColor(tft.color565(203, 213, 225)); else tft.setTextColor(p.muted, p.card);
    tft.drawString("TIME", 224, 174, 1);
  }

  homeStaticDrawn = true;
}

void drawHomeDynamic() {
  if (!homeStaticDrawn) drawHomeStatic();
  bool wp = hasWallpaper();
  ThemePalette p = getPalette(wp ? 1 : homeCfg.theme);
  if (wp) {
    p.card = tft.color565(8, 16, 36);
    p.text = TFT_WHITE;
    p.accent = tft.color565(56, 189, 248);
  }
  char buf[24];

  // CPU
  if (homeCfg.mask & (1 << 0)) {
    tft.setTextDatum(TR_DATUM);
    tft.setTextColor(p.accent, p.card);
    tft.setTextPadding(45);
    snprintf(buf, sizeof(buf), "%d%%", stats.cpuPct);
    tft.drawString(buf, 150, 12, 2);
    drawBar(14, 30, 136, 10, stats.cpuPct, p);

    tft.setTextDatum(TL_DATUM);
    tft.setTextColor(p.text, p.card);
    tft.setTextPadding(64);
    if (stats.cpuTemp > 0.1f) snprintf(buf, sizeof(buf), "%.0f C", stats.cpuTemp);
    else strcpy(buf, "-- C");
    tft.drawString(buf, 14, 57, 2);

    tft.setTextPadding(64);
    if (stats.cpuPower > 0.1f) snprintf(buf, sizeof(buf), "%.1fW", stats.cpuPower);
    else strcpy(buf, "-- W");
    tft.drawString(buf, 84, 57, 2);
  }

  // GPU
  if (homeCfg.mask & (1 << 1)) {
    tft.setTextDatum(TR_DATUM);
    tft.setTextColor(p.accent, p.card);
    tft.setTextPadding(45);
    snprintf(buf, sizeof(buf), "%d%%", stats.gpuPct);
    tft.drawString(buf, 307, 12, 2);
    drawBar(171, 30, 136, 10, stats.gpuPct, p);

    tft.setTextDatum(TL_DATUM);
    tft.setTextColor(p.text, p.card);
    tft.setTextPadding(64);
    if (stats.gpuTemp > 0.1f) snprintf(buf, sizeof(buf), "%.0f C", stats.gpuTemp);
    else strcpy(buf, "-- C");
    tft.drawString(buf, 171, 57, 2);

    tft.setTextPadding(64);
    if (stats.gpuPower > 0.1f) snprintf(buf, sizeof(buf), "%.1fW", stats.gpuPower);
    else strcpy(buf, "-- W");
    tft.drawString(buf, 241, 57, 2);
  }

  // RAM
  if (homeCfg.mask & (1 << 2)) {
    bool showCat = (homeCfg.mask & (1 << 6)) != 0;
    int ramW = showCat ? 214 : 308;
    int ramPct = (stats.ramTotal > 0.1f) ? (int)((stats.ramUsed * 100.0f) / stats.ramTotal) : 0;

    tft.setTextDatum(TR_DATUM);
    tft.setTextColor(p.accent, p.card);
    tft.setTextPadding(45);
    snprintf(buf, sizeof(buf), "%d%%", ramPct);
    tft.drawString(buf, 6 + ramW - 8, 96, 2);
    drawBar(14, 113, ramW - 16, 9, ramPct, p);

    tft.setTextDatum(TL_DATUM);
    tft.setTextColor(p.text, p.card);
    tft.setTextPadding(92);
    snprintf(buf, sizeof(buf), "%.1f GB", stats.ramTotal);
    tft.drawString(buf, 14, 138, 2);

    tft.setTextColor(p.accent, p.card);
    tft.setTextPadding(92);
    snprintf(buf, sizeof(buf), "%.1f GB", stats.ramUsed);
    tft.drawString(buf, 112, 138, 2);
  }

  // DRIVE C:
  if (homeCfg.mask & (1 << 3)) {
    tft.setTextDatum(TL_DATUM);
    tft.setTextColor(p.accent, p.card);
    tft.setTextPadding(76);
    snprintf(buf, sizeof(buf), "%d%% used", stats.drvPct);
    tft.drawString(buf, 12, 195, 2);
    drawBar(12, 216, 80, 10, stats.drvPct, p);
  }

  // NETWORK
  if (homeCfg.mask & (1 << 4)) {
    tft.setTextDatum(TR_DATUM);
    tft.setTextColor(p.text, p.card);
    tft.setTextPadding(74);
    if (stats.netUp >= 1000.0f) snprintf(buf, sizeof(buf), "%.1f MB/s", stats.netUp / 1024.0f);
    else snprintf(buf, sizeof(buf), "%.1f kB/s", stats.netUp);
    tft.drawString(buf, 204, 194, 1);

    tft.setTextColor(p.accent, p.card);
    tft.setTextPadding(74);
    if (stats.netDown >= 1000.0f) snprintf(buf, sizeof(buf), "%.1f MB/s", stats.netDown / 1024.0f);
    else snprintf(buf, sizeof(buf), "%.1f kB/s", stats.netDown);
    tft.drawString(buf, 204, 212, 1);
  }

  // TIME
  if (homeCfg.mask & (1 << 5)) {
    tft.setTextDatum(MC_DATUM);
    tft.setTextColor(p.accent, p.card);
    tft.setTextPadding(88);
    tft.drawString(stats.timeStr, 265, 198, 2);

    tft.setTextColor(p.muted, p.card);
    tft.setTextPadding(88);
    tft.drawString(stats.dateStr, 265, 220, 1);
  }

  tft.setTextPadding(0);
}

// ---------------- Grid Geometry (3 cols x 2 rows) ----------------
void getGridRect(int idx, int &x, int &y, int &w, int &h) {
  int col = idx % 3;
  int row = idx / 3;
  w = 96;
  h = 88;
  x = 8 + col * 104;
  y = 44 + row * 96;
}

// ---------------- Screen B: 6-App Deck ----------------
void drawAppTile(int idx, bool pressed) {
  int x, y, w, h;
  getGridRect(idx, x, y, w, h);
  AppSlot &a = apps[idx];

  if (!a.enabled) {
    bool isPurple = (homeCfg.theme == 2);
    uint16_t emptyBg = isPurple ? tft.color565(29, 24, 46) : tft.color565(22, 30, 46);
    uint16_t emptyBd = hasWallpaper() ? tft.color565(192, 132, 252) : (isPurple ? tft.color565(76, 29, 149) : tft.color565(51, 65, 85));
    if (!hasWallpaper()) tft.fillRoundRect(x, y, w, h, 10, emptyBg);
    tft.drawRoundRect(x, y, w, h, 10, emptyBd);
    tft.setTextDatum(MC_DATUM);
    if (hasWallpaper()) tft.setTextColor(TFT_WHITE); else tft.setTextColor(isPurple ? tft.color565(167, 139, 250) : tft.color565(100, 116, 139), emptyBg);
    tft.drawString("+", x + w / 2, y + h / 2 - 10, 4);
    tft.drawString("Empty", x + w / 2, y + h / 2 + 20, 2);
    return;
  }

  uint16_t fill = pressed ? TFT_WHITE : a.color;
  uint16_t fg   = pressed ? a.color : TFT_WHITE;
  tft.fillRoundRect(x, y, w, h, 10, fill);
  tft.drawRoundRect(x, y, w, h, 10, TFT_WHITE);

  // Draw real App Logo JPEG (44x44) from SPIFFS if available, else fallback to circle badge
  char logoPath[16];
  snprintf(logoPath, sizeof(logoPath), "/app%d.jpg", idx);
  if (!pressed && spiffsReady && SPIFFS.exists(logoPath)) {
    TJpgDec.drawFsJpg(x + (w - 44) / 2, y + 10, logoPath);
  } else {
    uint16_t badgeBg = pressed ? a.color : tft.color565(20, 16, 36);
    tft.fillCircle(x + w / 2, y + 32, 20, badgeBg);
    tft.setTextDatum(MC_DATUM);
    tft.setTextColor(TFT_WHITE, badgeBg);
    tft.drawString(a.icon, x + w / 2, y + 33, 2);
  }

  // App Name
  tft.setTextDatum(MC_DATUM);
  tft.setTextColor(fg, fill);
  tft.drawString(a.name, x + w / 2, y + 72, 2);
}

void drawAppsScreen() {
  homeStaticDrawn = false;
  bool isPurple = (homeCfg.theme == 2);
  uint16_t bg    = isPurple ? tft.color565(18, 16, 27) : tft.color565(15, 23, 42);
  uint16_t topBg = isPurple ? tft.color565(33, 28, 50) : tft.color565(30, 41, 59);
  drawBgOrColor(bg);
  tft.fillRect(0, 0, 320, 38, topBg);

  // Connection dot
  bool online = isPcOnline();
  tft.fillCircle(14, 19, 5, online ? TFT_GREEN : (WiFi.status() == WL_CONNECTED ? TFT_CYAN : TFT_ORANGE));

  // Title
  tft.setTextDatum(ML_DATUM);
  tft.setTextColor(TFT_WHITE, topBg);
  tft.drawString(homeCfg.title, 26, 19, 2);

  // WAKE PC button shown on top bar whenever PC is offline & Wi-Fi + MAC are ready
  if (!online && netCfg.wifiEnabled && WiFi.status() == WL_CONNECTED && strlen(netCfg.mac) >= 11) {
    uint16_t wakeBtn = tft.color565(234, 88, 12);
    tft.fillRoundRect(160, 4, 72, 30, 7, wakeBtn);
    tft.setTextDatum(MC_DATUM);
    tft.setTextColor(TFT_WHITE, wakeBtn);
    tft.drawString("WAKE", 196, 19, 2);
  }

  // HOME button (taller & easier to tap)
  uint16_t homeBtn = isPurple ? tft.color565(147, 51, 234) : tft.color565(14, 165, 233);
  tft.fillRoundRect(238, 4, 78, 30, 7, homeBtn);
  tft.setTextDatum(MC_DATUM);
  tft.setTextColor(TFT_WHITE, homeBtn);
  tft.drawString("HOME", 277, 19, 2);

  for (int i = 0; i < NUM_APPS; i++) {
    drawAppTile(i, false);
  }
}

// ---------------- Screen C: 6-Action Grid for Selected App ----------------
void drawActionTile(int appIdx, int btnIdx, bool pressed) {
  int x, y, w, h;
  getGridRect(btnIdx, x, y, w, h);
  ShortcutBtn &b = apps[appIdx].btns[btnIdx];

  if (!b.enabled) {
    uint16_t emptyBg = tft.color565(22, 30, 46);
    uint16_t emptyBd = tft.color565(51, 65, 85);
    tft.fillRoundRect(x, y, w, h, 10, emptyBg);
    tft.drawRoundRect(x, y, w, h, 10, emptyBd);
    tft.setTextDatum(MC_DATUM);
    tft.setTextColor(tft.color565(100, 116, 139), emptyBg);
    tft.drawString("-", x + w / 2, y + h / 2, 2);
    return;
  }

  uint16_t fill = pressed ? TFT_WHITE : b.color;
  uint16_t fg   = pressed ? b.color : TFT_WHITE;
  tft.fillRoundRect(x, y, w, h, 10, fill);
  tft.drawRoundRect(x, y, w, h, 10, b.toggled ? TFT_YELLOW : TFT_WHITE);

  if (b.toggleable) {
    tft.fillCircle(x + w - 12, y + 12, 5, b.toggled ? TFT_YELLOW : tft.color565(15, 23, 42));
    tft.drawCircle(x + w - 12, y + 12, 5, TFT_WHITE);
  }

  tft.setTextDatum(MC_DATUM);
  tft.setTextColor(fg, fill);
  tft.drawString(b.label, x + w / 2, y + 38, 2);
  if (strlen(b.sub) > 0) {
    tft.drawString(b.sub, x + w / 2, y + 64, 1);
  }
}

void drawActionsScreen() {
  homeStaticDrawn = false;
  bool isPurple = (homeCfg.theme == 2);
  uint16_t bg = isPurple ? tft.color565(18, 16, 27) : tft.color565(15, 23, 42);
  uint16_t hdr = apps[activeApp].color;
  drawBgOrColor(bg);
  tft.fillRect(0, 0, 320, 38, hdr);

  // BACK button (taller & easier to tap)
  uint16_t backBg = isPurple ? tft.color565(20, 16, 36) : tft.color565(15, 23, 42);
  tft.fillRoundRect(4, 4, 78, 30, 7, backBg);
  tft.setTextDatum(MC_DATUM);
  tft.setTextColor(TFT_WHITE, backBg);
  tft.drawString("< BACK", 43, 19, 2);

  // Active App Title
  tft.setTextColor(TFT_WHITE, hdr);
  tft.drawString(apps[activeApp].name, 160, 19, 2);

  // HOME button (taller & easier to tap)
  tft.fillRoundRect(238, 4, 78, 30, 7, backBg);
  tft.setTextColor(TFT_WHITE, backBg);
  tft.drawString("HOME", 277, 19, 2);

  for (int b = 0; b < NUM_BTNS; b++) {
    drawActionTile(activeApp, b, false);
  }
}

void switchScreen(ScreenMode next) {
  curScreen = next;
  if (curScreen == SCREEN_HOME) {
    homeStaticDrawn = false;
    drawHomeStatic();
    drawHomeDynamic();
  } else if (curScreen == SCREEN_APPS) {
    drawAppsScreen();
  } else {
    drawActionsScreen();
  }
  Serial.printf("{\"t\":\"state\",\"sc\":%d,\"app\":%d}\n", (int)curScreen, activeApp);
}

// ---------------- Serial JSON Handler ----------------
void processSerialLine(const String &line) {
  if (line.length() < 2 || line[0] != '{') return;

  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, line);
  if (err) return;

  const char* type = doc["t"] | "";

  if (strcmp(type, "ping") == 0) {
    lastSysRxMs = millis();
    wakeScreenIfAsleep();
    Serial.println("{\"t\":\"pong\",\"fw\":\"AngyBirds-2.4\"}");
    sendNetStatusSerial();
    return;
  }

  if (strcmp(type, "netget") == 0) {
    sendNetStatusSerial();
    return;
  }

  if (strcmp(type, "net") == 0) {
    if (!doc["en"].isNull())   netCfg.wifiEnabled = (doc["en"] | 0) != 0;
    if (!doc["lan"].isNull())  netCfg.lanWebEnabled = (doc["lan"] | 1) != 0;
    if (!doc["ntfy"].isNull()) netCfg.ntfyEnabled = (doc["ntfy"] | 1) != 0;
    if (!doc["ss"].isNull()) {
      strncpy(netCfg.ssid, doc["ss"] | "", sizeof(netCfg.ssid) - 1);
      netCfg.ssid[sizeof(netCfg.ssid) - 1] = '\0';
    }
    if (!doc["pw"].isNull()) {
      const char* pw = doc["pw"] | "";
      if (strcmp(pw, "__KEEP__") != 0) {
        strncpy(netCfg.pass, pw, sizeof(netCfg.pass) - 1);
        netCfg.pass[sizeof(netCfg.pass) - 1] = '\0';
      }
    }
    if (!doc["mac"].isNull()) {
      strncpy(netCfg.mac, doc["mac"] | "", sizeof(netCfg.mac) - 1);
      netCfg.mac[sizeof(netCfg.mac) - 1] = '\0';
    }
    if (!doc["ho"].isNull()) {
      const char* ho = doc["ho"] | "angybirds";
      strncpy(netCfg.host, strlen(ho) > 0 ? ho : "angybirds", sizeof(netCfg.host) - 1);
      netCfg.host[sizeof(netCfg.host) - 1] = '\0';
    }
    if (!doc["tp"].isNull()) {
      strncpy(netCfg.ntfyTopic, doc["tp"] | "", sizeof(netCfg.ntfyTopic) - 1);
      netCfg.ntfyTopic[sizeof(netCfg.ntfyTopic) - 1] = '\0';
      lastNtfyId[0] = '\0';
    }
    if (!doc["pin"].isNull()) {
      strncpy(netCfg.ntfyPin, doc["pin"] | "", sizeof(netCfg.ntfyPin) - 1);
      netCfg.ntfyPin[sizeof(netCfg.ntfyPin) - 1] = '\0';
    }
    if (!doc["stp"].isNull()) {
      strncpy(netCfg.ntfyStatusTopic, doc["stp"] | "", sizeof(netCfg.ntfyStatusTopic) - 1);
      netCfg.ntfyStatusTopic[sizeof(netCfg.ntfyStatusTopic) - 1] = '\0';
    }
    saveNetConfigToFlash();
    applyWifiConfig();
    Serial.println("{\"t\":\"ack\",\"what\":\"net\"}");
    sendNetStatusSerial();
    return;
  }

  if (strcmp(type, "wol") == 0) {
    bool ok = sendWakeOnLan();
    Serial.printf("{\"t\":\"ack\",\"what\":\"wol\",\"ok\":%d}\n", ok ? 1 : 0);
    return;
  }

  if (strcmp(type, "bl") == 0) {
    bool on = (doc["on"] | 1) != 0;
    if (on) lastActivityMs = millis();
    setBacklight(on);
    Serial.printf("{\"t\":\"ack\",\"what\":\"bl\",\"on\":%d}\n", on ? 1 : 0);
    return;
  }

  if (strcmp(type, "sys") == 0) {
    if (bgReceiving || icReceiving || alReceiving) return;
    stats.cpuPct   = doc["cp"] | stats.cpuPct;
    stats.cpuTemp  = doc["ct"] | stats.cpuTemp;
    stats.cpuPower = doc["cw"] | stats.cpuPower;
    stats.gpuPct   = doc["gp"] | stats.gpuPct;
    stats.gpuTemp  = doc["gt"] | stats.gpuTemp;
    stats.gpuPower = doc["gw"] | stats.gpuPower;
    stats.ramUsed  = doc["ru"] | stats.ramUsed;
    stats.ramTotal = doc["rt"] | stats.ramTotal;
    stats.drvPct   = doc["dc"] | stats.drvPct;
    stats.netUp    = doc["nu"] | stats.netUp;
    stats.netDown  = doc["nd"] | stats.netDown;
    const char* tm = doc["tm"] | "";
    const char* dt = doc["dt"] | "";
    if (strlen(tm) > 0) { strncpy(stats.timeStr, tm, 11); stats.timeStr[11] = '\0'; }
    if (strlen(dt) > 0) { strncpy(stats.dateStr, dt, 13); stats.dateStr[13] = '\0'; }
    stats.valid = true;
    lastSysRxMs = millis();
    wakeScreenIfAsleep();

    if (curScreen == SCREEN_HOME) {
      drawHomeDynamic();
    } else if (curScreen == SCREEN_APPS) {
      tft.fillCircle(14, 19, 5, TFT_GREEN);
    }
    return;
  }

  if (strcmp(type, "home") == 0) {
    if (!doc["th"].isNull())  homeCfg.theme     = doc["th"];
    if (!doc["to"].isNull())  homeCfg.idleSec   = doc["to"];
    if (!doc["m"].isNull())   homeCfg.mask      = doc["m"];
    if (!doc["tf"].isNull())  homeCfg.touchFlip = doc["tf"];
    if (!doc["rot"].isNull()) {
      uint8_t r = doc["rot"];
      if (r == 1 || r == 3) {
        homeCfg.rotation = r;
        tft.setRotation(r);
        ts.setRotation(r);
      }
    }
    if (!doc["ti"].isNull()) {
      strncpy(homeCfg.title, doc["ti"] | "ANGY BIRDS", 15);
      homeCfg.title[15] = '\0';
    }
    if (!doc["as"].isNull()) {
      autoSleepEnabled = (doc["as"] | 1) != 0;
      if (!autoSleepEnabled) wakeScreenIfAsleep();
    }
    if (!doc["ss"].isNull()) {
      uint16_t s = doc["ss"] | 60;
      sleepSec = (s < 10) ? 10 : s;
    }
    lastSysRxMs = millis();
    wakeScreenIfAsleep();
    saveAutoSleepToFlash();
    saveConfigToFlash();
    homeStaticDrawn = false;
    switchScreen(curScreen);
    Serial.println("{\"t\":\"ack\",\"what\":\"home\"}");
    return;
  }

  if (strcmp(type, "app") == 0) {
    int i = doc["i"] | -1;
    if (i >= 0 && i < NUM_APPS) {
      apps[i].enabled = (doc["e"] | 0) != 0;
      strncpy(apps[i].name, doc["n"] | "", 13); apps[i].name[13] = '\0';
      strncpy(apps[i].icon, doc["ic"] | "+", 3); apps[i].icon[3] = '\0';
      apps[i].color = hexTo565(doc["c"] | "#334155");
      if (curScreen == SCREEN_APPS) drawAppTile(i, false);
      Serial.printf("{\"t\":\"ack\",\"what\":\"app\",\"i\":%d}\n", i);
    }
    return;
  }

  if (strcmp(type, "btn") == 0) {
    int a = doc["a"] | -1;
    int b = doc["b"] | -1;
    if (a >= 0 && a < NUM_APPS && b >= 0 && b < NUM_BTNS) {
      apps[a].btns[b].enabled    = (doc["e"] | 0) != 0;
      apps[a].btns[b].toggleable = (doc["tg"] | 0) != 0;
      strncpy(apps[a].btns[b].label, doc["n"] | "", 13); apps[a].btns[b].label[13] = '\0';
      strncpy(apps[a].btns[b].sub,   doc["s"] | "", 13); apps[a].btns[b].sub[13] = '\0';
      apps[a].btns[b].color = hexTo565(doc["c"] | "#1E293B");
      if (curScreen == SCREEN_ACTIONS && activeApp == a) drawActionTile(a, b, false);
      Serial.printf("{\"t\":\"ack\",\"what\":\"btn\",\"a\":%d,\"b\":%d}\n", a, b);
    }
    return;
  }

  if (strcmp(type, "save") == 0) {
    saveConfigToFlash();
    homeStaticDrawn = false;
    switchScreen(curScreen);
    Serial.println("{\"t\":\"ack\",\"what\":\"save\"}");
    return;
  }

  if (strcmp(type, "nav") == 0) {
    int sc = doc["sc"] | 0;
    if (!doc["a"].isNull()) {
      int a = doc["a"];
      if (a >= 0 && a < NUM_APPS) activeApp = a;
    }
    lastActivityMs = millis();
    calStep = 0;
    if (sc == 0) switchScreen(SCREEN_HOME);
    else if (sc == 1) switchScreen(SCREEN_APPS);
    else if (sc == 2) switchScreen(SCREEN_ACTIONS);
    return;
  }

  if (strcmp(type, "calstart") == 0) {
    calStep = 1;
    homeStaticDrawn = false;
    drawCalCrosshair(20, 20, "1/2: Tap TOP-LEFT +");
    Serial.println("{\"t\":\"ack\",\"what\":\"calstart\"}");
    return;
  }

  if (strcmp(type, "bgstart") == 0) {
    if (spiffsReady) {
      if (bgFile) bgFile.close();
      bgFile = SPIFFS.open("/bg.jpg", FILE_WRITE);
      bgReceiving = (bool)bgFile;
    }
    Serial.println("{\"t\":\"ack\",\"what\":\"bgstart\"}");
    return;
  }

  if (strcmp(type, "bgc") == 0) {
    if (bgReceiving && bgFile) {
      const char* d = doc["d"] | "";
      uint8_t raw[360];
      size_t n = b64Decode(d, raw, sizeof(raw));
      if (n > 0) bgFile.write(raw, n);
    }
    return;
  }

  if (strcmp(type, "bgend") == 0) {
    if (bgFile) bgFile.close();
    bgReceiving = false;
    bool on = (doc["on"] | 1) != 0;
    saveBgFlag(on);
    homeStaticDrawn = false;
    if (calStep == 0) switchScreen(curScreen);
    Serial.println("{\"t\":\"ack\",\"what\":\"bgend\"}");
    return;
  }

  if (strcmp(type, "bgoff") == 0) {
    if (bgFile) bgFile.close();
    bgReceiving = false;
    saveBgFlag(false);
    homeStaticDrawn = false;
    if (calStep == 0) switchScreen(curScreen);
    Serial.println("{\"t\":\"ack\",\"what\":\"bgoff\"}");
    return;
  }

  if (strcmp(type, "icstart") == 0) {
    icBytes = 0;
    if (spiffsReady) {
      if (icFile) icFile.close();
      if (SPIFFS.exists("/icon.jpg")) SPIFFS.remove("/icon.jpg");
      icFile = SPIFFS.open("/icon.jpg", FILE_WRITE);
      icReceiving = (bool)icFile;
    }
    Serial.printf("{\"t\":\"ack\",\"what\":\"icstart\",\"ok\":%d}\n", icReceiving ? 1 : 0);
    return;
  }

  if (strcmp(type, "icc") == 0) {
    size_t n = 0;
    if (icReceiving && icFile) {
      const char* d = doc["d"] | "";
      uint8_t raw[360];
      n = b64Decode(d, raw, sizeof(raw));
      if (n > 0) icBytes += icFile.write(raw, n);
    }
    Serial.printf("{\"t\":\"ack\",\"what\":\"icc\",\"n\":%u}\n", (unsigned)n);
    return;
  }

  if (strcmp(type, "icend") == 0) {
    if (icFile) { icFile.flush(); icFile.close(); }
    icReceiving = false;
    bool ok = spiffsReady && SPIFFS.exists("/icon.jpg") && icBytes > 0;
    if (ok) {
      saveIconFlag(true);
      homeCfg.mask |= (1 << 6);
      saveConfigToFlash();
    }
    homeStaticDrawn = false;
    bool showNow = (doc["show"] | 0) != 0;
    if (calStep == 0) {
      if (showNow) {
        lastActivityMs = millis();
        switchScreen(SCREEN_HOME);
      } else {
        switchScreen(curScreen);
      }
    }
    Serial.printf("{\"t\":\"ack\",\"what\":\"icend\",\"ok\":%d,\"sz\":%u}\n", ok ? 1 : 0, (unsigned)icBytes);
    return;
  }

  if (strcmp(type, "icclr") == 0) {
    if (icFile) icFile.close();
    icReceiving = false;
    icBytes = 0;
    if (spiffsReady && SPIFFS.exists("/icon.jpg")) SPIFFS.remove("/icon.jpg");
    saveIconFlag(false);
    homeStaticDrawn = false;
    if (calStep == 0) switchScreen(curScreen);
    Serial.println("{\"t\":\"ack\",\"what\":\"icclr\"}");
    return;
  }

  // ---- Per-App Logo JPEG Upload (/app0.jpg .. /app5.jpg, 44x44) ----
  if (strcmp(type, "alstart") == 0) {
    int i = doc["i"] | -1;
    alBytes = 0;
    alReceiving = false;
    alIdx = -1;
    if (spiffsReady && i >= 0 && i < NUM_APPS) {
      if (alFile) alFile.close();
      char path[16];
      snprintf(path, sizeof(path), "/app%d.jpg", i);
      if (SPIFFS.exists(path)) SPIFFS.remove(path);
      alFile = SPIFFS.open(path, FILE_WRITE);
      alReceiving = (bool)alFile;
      if (alReceiving) alIdx = i;
    }
    Serial.printf("{\"t\":\"ack\",\"what\":\"alstart\",\"ok\":%d,\"i\":%d}\n", alReceiving ? 1 : 0, i);
    return;
  }

  if (strcmp(type, "alc") == 0) {
    size_t n = 0;
    if (alReceiving && alFile) {
      const char* d = doc["d"] | "";
      uint8_t raw[360];
      n = b64Decode(d, raw, sizeof(raw));
      if (n > 0) alBytes += alFile.write(raw, n);
    }
    Serial.printf("{\"t\":\"ack\",\"what\":\"alc\",\"n\":%u}\n", (unsigned)n);
    return;
  }

  if (strcmp(type, "alend") == 0) {
    if (alFile) { alFile.flush(); alFile.close(); }
    alReceiving = false;
    int doneIdx = alIdx;
    alIdx = -1;
    bool ok = (doneIdx >= 0 && doneIdx < NUM_APPS && alBytes > 0);
    bool showNow = (doc["show"] | 0) != 0;
    if (calStep == 0 && ok) {
      if (showNow && curScreen != SCREEN_APPS) {
        lastActivityMs = millis();
        switchScreen(SCREEN_APPS);
      } else if (curScreen == SCREEN_APPS) {
        drawAppTile(doneIdx, false);
      }
    }
    Serial.printf("{\"t\":\"ack\",\"what\":\"alend\",\"ok\":%d,\"i\":%d,\"sz\":%u}\n", ok ? 1 : 0, doneIdx, (unsigned)alBytes);
    return;
  }

  if (strcmp(type, "alclr") == 0) {
    int i = doc["i"] | -1;
    if (i >= 0 && i < NUM_APPS) {
      if (alFile && alIdx == i) { alFile.close(); alReceiving = false; alIdx = -1; alBytes = 0; }
      char path[16];
      snprintf(path, sizeof(path), "/app%d.jpg", i);
      if (spiffsReady && SPIFFS.exists(path)) SPIFFS.remove(path);
      if (calStep == 0 && curScreen == SCREEN_APPS) drawAppTile(i, false);
    }
    Serial.printf("{\"t\":\"ack\",\"what\":\"alclr\",\"i\":%d}\n", i);
    return;
  }
}

// ---------------- Touch Handling ----------------
void handleTouch(int tx, int ty) {
  lastActivityMs = millis();

  // First tap while screen backlight is asleep only wakes the screen cleanly
  if (screenAsleep) {
    setBacklight(true);
    return;
  }

  // Wake from Home Monitor -> Apps Grid
  if (curScreen == SCREEN_HOME) {
    switchScreen(SCREEN_APPS);
    return;
  }

  // Top Bar touches (generous y < 44 hit zone)
  if (ty < 44) {
    if (tx >= 225) {
      switchScreen(SCREEN_HOME);
      return;
    }
    if (curScreen == SCREEN_APPS && !isPcOnline() && netCfg.wifiEnabled && WiFi.status() == WL_CONNECTED && strlen(netCfg.mac) >= 11 && tx >= 155 && tx < 235) {
      bool ok = sendWakeOnLan();
      uint16_t fbCol = ok ? TFT_GREEN : TFT_RED;
      tft.fillRoundRect(160, 4, 72, 30, 7, fbCol);
      tft.setTextDatum(MC_DATUM);
      tft.setTextColor(TFT_BLACK, fbCol);
      tft.drawString(ok ? "SENT!" : "ERR", 196, 19, 2);
      Serial.printf("{\"t\":\"wol\",\"src\":\"touch\",\"ok\":%d}\n", ok ? 1 : 0);
      delay(400);
      drawAppsScreen();
      return;
    }
    if (curScreen == SCREEN_ACTIONS && tx <= 95) {
      switchScreen(SCREEN_APPS);
      return;
    }
    return;
  }

  // 3x2 Grid Hit Test
  for (int i = 0; i < 6; i++) {
    int x, y, w, h;
    getGridRect(i, x, y, w, h);
    if (tx >= x && tx <= x + w && ty >= y && ty <= y + h) {
      if (curScreen == SCREEN_APPS) {
        if (!apps[i].enabled) return;
        drawAppTile(i, true);
        delay(90);
        activeApp = i;
        Serial.printf("{\"t\":\"open\",\"app\":%d}\n", activeApp);
        switchScreen(SCREEN_ACTIONS);
      } else if (curScreen == SCREEN_ACTIONS) {
        ShortcutBtn &btn = apps[activeApp].btns[i];
        if (!btn.enabled) return;
        if (btn.toggleable) btn.toggled = !btn.toggled;
        drawActionTile(activeApp, i, true);
        Serial.printf("{\"t\":\"act\",\"app\":%d,\"btn\":%d}\n", activeApp, i);
        delay(110);
        drawActionTile(activeApp, i, false);
      }
      return;
    }
  }
}

// ---------------- Setup & Loop ----------------
void setup() {
  Serial.setRxBufferSize(4096);
  Serial.begin(115200);
  delay(200);

  initDefaults();
  loadConfigFromFlash();
  loadNetConfigFromFlash();

  // Backlight ON
  pinMode(TFT_BL, OUTPUT);
  digitalWrite(TFT_BL, HIGH);

  // Init SPIFFS + JPEG Decoder for synced PC wallpaper
  spiffsReady = SPIFFS.begin(true);
  TJpgDec.setJpgScale(1);
  TJpgDec.setSwapBytes(true);
  TJpgDec.setCallback(tft_output);

  // Init Display
  tft.init();
  tft.setRotation(homeCfg.rotation);
  tft.fillScreen(TFT_BLACK);

  // Init Touch on dedicated CYD SPI bus
  touchSPI.begin(XPT2046_CLK, XPT2046_MISO, XPT2046_MOSI, XPT2046_CS);
  ts.begin(touchSPI);
  ts.setRotation(homeCfg.rotation);

  // Init Wi-Fi + background ntfy.sh listener on Core 0
  applyWifiConfig();
  xTaskCreatePinnedToCore(ntfyWorkerTask, "ntfyTask", 10240, NULL, 1, &ntfyTaskHandle, 0);

  lastActivityMs = millis();
  lastSysRxMs = millis();
  switchScreen(SCREEN_APPS);
  Serial.println("{\"t\":\"ready\",\"fw\":\"AngyBirds-2.4\"}");
  sendNetStatusSerial();
}

void loop() {
  // 1. Read Serial JSON lines from PC Web App Bridge
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\n') {
      serialBuf.trim();
      processSerialLine(serialBuf);
      serialBuf = "";
    } else if (c != '\r' && serialBuf.length() < 760) {
      serialBuf += c;
    }
  }

  // 2. Read Touchscreen (3-sample average, calibrated, debounced 220ms)
  if (ts.tirqTouched() && ts.touched()) {
    unsigned long now = millis();
    if (now - lastTouchMs > 250) {
      long sx = 0, sy = 0;
      for (int k = 0; k < 3; k++) {
        TS_Point pt = ts.getPoint();
        sx += pt.x;
        sy += pt.y;
        delay(2);
      }
      int rx = (int)(sx / 3);
      int ry = (int)(sy / 3);
      lastTouchMs = now;

      if (calStep == 1) {
        calRx1 = rx;
        calRy1 = ry;
        calStep = 2;
        drawCalCrosshair(300, 220, "2/2: Tap BOTTOM-RIGHT +");
        delay(350);
      } else if (calStep == 2) {
        long dx = rx - calRx1;
        long dy = ry - calRy1;
        if (abs(dx) > 500 && abs(dy) > 500) {
          touchCal.x0 = (int16_t)(calRx1 - (dx * 20L) / 280L);
          touchCal.x1 = (int16_t)(rx     + (dx * 20L) / 280L);
          touchCal.y0 = (int16_t)(calRy1 - (dy * 20L) / 200L);
          touchCal.y1 = (int16_t)(ry     + (dy * 20L) / 200L);
          homeCfg.touchFlip = 0;
          saveCalToFlash();
          saveConfigToFlash();
        }
        calStep = 0;
        Serial.printf("{\"t\":\"calok\",\"x0\":%d,\"x1\":%d,\"y0\":%d,\"y1\":%d}\n",
                      touchCal.x0, touchCal.x1, touchCal.y0, touchCal.y1);
        lastActivityMs = millis();
        switchScreen(SCREEN_APPS);
        delay(300);
      } else {
        int tx = map(rx, touchCal.x0, touchCal.x1, 0, 320);
        int ty = map(ry, touchCal.y0, touchCal.y1, 0, 240);
        tx = constrain(tx, 0, 319);
        ty = constrain(ty, 0, 239);
        if (homeCfg.touchFlip & 1) tx = 319 - tx;
        if (homeCfg.touchFlip & 2) ty = 239 - ty;
        Serial.printf("{\"t\":\"tch\",\"rx\":%d,\"ry\":%d,\"tx\":%d,\"ty\":%d}\n", rx, ry, tx, ty);
        handleTouch(tx, ty);
      }
    }
  }

  // 3. Auto-Return to Home System Monitor after idleSec (default 30s)
  if (calStep == 0 && curScreen != SCREEN_HOME && homeCfg.idleSec > 0) {
    if (millis() - lastActivityMs >= (unsigned long)homeCfg.idleSec * 1000UL) {
      switchScreen(SCREEN_HOME);
    }
  }

  // 4. Auto-Sleep Backlight when PC is off / no telemetry & no touch for sleepSec (default 60s)
  if (autoSleepEnabled && !screenAsleep && calStep == 0 && sleepSec > 0) {
    unsigned long latest = (lastSysRxMs > lastActivityMs) ? lastSysRxMs : lastActivityMs;
    if (millis() - latest >= (unsigned long)sleepSec * 1000UL) {
      setBacklight(false);
    }
  }

  // 5. Wi-Fi, Local LAN Web Server (angybirds.local), and Remote ntfy.sh Wake Dispatch
  if (netCfg.wifiEnabled && strlen(netCfg.ssid) > 0) {
    if (WiFi.status() == WL_CONNECTED) {
      if (!wifiEverConnected) {
        wifiEverConnected = true;
        sendNetStatusSerial();
        if (curScreen == SCREEN_APPS && !isPcOnline()) drawAppsScreen();
      }
      if (netCfg.lanWebEnabled && !lanServerStarted) {
        startLanServices();
      }
      if (lanServerStarted) {
        lanServer.handleClient();
      }
    } else {
      if (wifiEverConnected) {
        wifiEverConnected = false;
        stopLanServices();
        sendNetStatusSerial();
      }
      if (millis() - lastWifiAttemptMs > 15000UL) {
        lastWifiAttemptMs = millis();
        WiFi.reconnect();
      }
    }

    if (millis() - lastNetStatusPushMs > 10000UL) {
      lastNetStatusPushMs = millis();
      sendNetStatusSerial();
    }
  }

  if (pendingRemoteWake) {
    pendingRemoteWake = false;
    bool ok = sendWakeOnLan();
    Serial.printf("{\"t\":\"wol\",\"src\":\"ntfy\",\"ok\":%d}\n", ok ? 1 : 0);
    if (ok) pendingWakeAckNotify = true;
  }

  // Detect PC coming back online after a Wake-on-LAN trigger -> notify phone if configured
  bool nowOnline = isPcOnline();
  if (nowOnline && !prevPcOnline) {
    if (lastWakeSentMs > 0 && (millis() - lastWakeSentMs < 180000UL)) {
      pendingOnlineNotify = true;
      lastWakeSentMs = 0;
    }
    if (curScreen == SCREEN_APPS) drawAppsScreen();
  } else if (!nowOnline && prevPcOnline) {
    if (curScreen == SCREEN_APPS) drawAppsScreen();
  }
  prevPcOnline = nowOnline;
}
