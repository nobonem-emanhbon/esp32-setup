"""
Angy Birds Deck — Local Web App Configurator & ESP32 USB Serial Bridge
Runs on http://127.0.0.1:5050
- Streams live PC telemetry (CPU, GPU, RAM, Drive C:, Network, Time) to ESP32
- Executes real Windows shortcuts / app launches when ESP32 buttons are tapped
- Syncs full 6-app x 6-button + Home Screen settings to ESP32 NVS Flash
"""

import base64
import ctypes
import ctypes.wintypes
import datetime
import hashlib
import io
import json
import logging
import mimetypes
import os
import subprocess
import sys
import threading
import time
import webbrowser
import winreg
from collections import deque

import psutil
import serial
import serial.tools.list_ports
from flask import Flask, Response, jsonify, request, send_file, send_from_directory

try:
    from PIL import Image, ImageChops, ImageEnhance, ImageOps
    HAS_PIL = True
except Exception:
    HAS_PIL = False

try:
    import comtypes
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume, IAudioMeterInformation
    HAS_PYCAW = True
except Exception:
    HAS_PYCAW = False

if getattr(sys, "frozen", False):
    RESOURCE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    BASE_DIR = os.path.dirname(sys.executable)
else:
    RESOURCE_DIR = os.path.dirname(os.path.abspath(__file__))
    BASE_DIR = RESOURCE_DIR

CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
BG_CACHE_PATH = os.path.join(BASE_DIR, "bg_cache.jpg")
ICON_CACHE_PATH = os.path.join(BASE_DIR, "custom_icon.jpg")
GITHUB_URL = "https://github.com/nobonem-emanhbon/esp32-setup"
STARTUP_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_REG_NAME = "AngyBirdsStudio"

app = Flask(__name__, static_folder=RESOURCE_DIR)
logging.getLogger("werkzeug").setLevel(logging.ERROR)

last_ui_poll_ts = 0.0

def get_startup_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --background'
    pyw = sys.executable.replace("python.exe", "pythonw.exe")
    if not os.path.isfile(pyw):
        pyw = sys.executable
    return f'"{pyw}" "{os.path.abspath(__file__)}" --background'

def get_startup_enabled():
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_REG_KEY, 0, winreg.KEY_READ)
        val, _ = winreg.QueryValueEx(k, STARTUP_REG_NAME)
        winreg.CloseKey(k)
        return bool(val)
    except Exception:
        return False

def set_startup_enabled(enable: bool):
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_REG_KEY, 0, winreg.KEY_SET_VALUE)
        if enable:
            winreg.SetValueEx(k, STARTUP_REG_NAME, 0, winreg.REG_SZ, get_startup_command())
        else:
            try:
                winreg.DeleteValue(k, STARTUP_REG_NAME)
            except FileNotFoundError:
                pass
        winreg.CloseKey(k)
        return True
    except Exception:
        return False

# ---------------- Default Configuration ----------------
DEFAULT_CONFIG = {
    "port": "COM4",
    "baud": 115200,
    "home": {
        "title": "ANGY BIRDS",
        "theme": 0,          # 0=Warm Cream, 1=Cyber Dark, 2=Midnight Neon, 3=Matcha Mint
        "idleSec": 30,       # Auto return to Home Monitor after 30s idle
        "rotation": 1,       # 1 or 3
        "touchFlip": 0,      # 0=Normal, 1=FlipX, 2=FlipY, 3=FlipXY
        "syncBg": False,     # Sync background with PC Main Display wallpaper
        "widgets": {
            "cpu": True,
            "gpu": True,
            "ram": True,
            "drive": True,
            "net": True,
            "time": True,
            "cat": True
        }
    },
    "apps": [
        {
            "enabled": True,
            "name": "Discord",
            "icon": "DC",
            "color": "#5865F2",
            "targetProcess": "Discord.exe",
            "launchCmd": "",
            "btns": [
                {"enabled": True, "label": "Mic",      "sub": "Shift+M",    "color": "#ED4245", "toggleable": True,  "actionType": "hotkey", "value": "ctrl+shift+m"},
                {"enabled": True, "label": "Cam",      "sub": "Ctrl+Alt+C", "color": "#5865F2", "toggleable": True,  "actionType": "hotkey", "value": "ctrl+alt+c"},
                {"enabled": True, "label": "Deafen",   "sub": "Shift+D",    "color": "#F59E0B", "toggleable": True,  "actionType": "hotkey", "value": "ctrl+shift+d"},
                {"enabled": True, "label": "Read Ch",  "sub": "Esc",        "color": "#10B981", "toggleable": False, "actionType": "hotkey", "value": "esc"},
                {"enabled": True, "label": "Read All", "sub": "Shift+Esc",  "color": "#0EA5E9", "toggleable": False, "actionType": "hotkey", "value": "shift+esc"},
                {"enabled": True, "label": "Unread",   "sub": "Alt+Sh+Dn",  "color": "#8B5CF6", "toggleable": False, "actionType": "hotkey", "value": "alt+shift+down"}
            ]
        },
        {
            "enabled": True,
            "name": "Brave",
            "icon": "BR",
            "color": "#FB542B",
            "targetProcess": "brave.exe",
            "launchCmd": "",
            "btns": [
                {"enabled": True, "label": "New Tab", "sub": "Ctrl+T",   "color": "#FB542B", "toggleable": False, "actionType": "hotkey", "value": "ctrl+t"},
                {"enabled": True, "label": "Close",   "sub": "Ctrl+W",   "color": "#EF4444", "toggleable": False, "actionType": "hotkey", "value": "ctrl+w"},
                {"enabled": True, "label": "Reopen",  "sub": "Shift+T",  "color": "#F59E0B", "toggleable": False, "actionType": "hotkey", "value": "ctrl+shift+t"},
                {"enabled": True, "label": "Private", "sub": "Shift+N",  "color": "#7C3AED", "toggleable": False, "actionType": "hotkey", "value": "ctrl+shift+n"},
                {"enabled": True, "label": "Mute",    "sub": "Tab Aud",  "color": "#0EA5E9", "toggleable": True,  "actionType": "hotkey", "value": "ctrl+m"},
                {"enabled": True, "label": "Reload",  "sub": "Hard F5",  "color": "#10B981", "toggleable": False, "actionType": "hotkey", "value": "ctrl+shift+r"}
            ]
        },
        {
            "enabled": True,
            "name": "VS Code",
            "icon": "VS",
            "color": "#007ACC",
            "targetProcess": "Code.exe",
            "launchCmd": "",
            "btns": [
                {"enabled": True, "label": "Terminal", "sub": "Ctrl+`",   "color": "#007ACC", "toggleable": False, "actionType": "hotkey", "value": "ctrl+`"},
                {"enabled": True, "label": "Cmd Pal",  "sub": "Shift+P",  "color": "#6366F1", "toggleable": False, "actionType": "hotkey", "value": "ctrl+shift+p"},
                {"enabled": True, "label": "Save All", "sub": "Ctrl+S",   "color": "#10B981", "toggleable": False, "actionType": "hotkey", "value": "ctrl+s"},
                {"enabled": True, "label": "Format",   "sub": "Alt+Sh+F", "color": "#F59E0B", "toggleable": False, "actionType": "hotkey", "value": "shift+alt+f"},
                {"enabled": True, "label": "Run/Dbg",  "sub": "F5",       "color": "#22C55E", "toggleable": False, "actionType": "hotkey", "value": "f5"},
                {"enabled": True, "label": "Comment",  "sub": "Ctrl+/",   "color": "#EC4899", "toggleable": False, "actionType": "hotkey", "value": "ctrl+/"}
            ]
        },
        {
            "enabled": False, "name": "Slot 4", "icon": "+", "color": "#334155", "launchCmd": "",
            "btns": [{"enabled": False, "label": f"Key {i+1}", "sub": "", "color": "#1E293B", "toggleable": False, "actionType": "hotkey", "value": ""} for i in range(6)]
        },
        {
            "enabled": False, "name": "Slot 5", "icon": "+", "color": "#334155", "launchCmd": "",
            "btns": [{"enabled": False, "label": f"Key {i+1}", "sub": "", "color": "#1E293B", "toggleable": False, "actionType": "hotkey", "value": ""} for i in range(6)]
        },
        {
            "enabled": False, "name": "Slot 6", "icon": "+", "color": "#334155", "launchCmd": "",
            "btns": [{"enabled": False, "label": f"Key {i+1}", "sub": "", "color": "#1E293B", "toggleable": False, "actionType": "hotkey", "value": ""} for i in range(6)]
        }
    ]
}

def load_config():
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    save_config(DEFAULT_CONFIG)
    return json.loads(json.dumps(DEFAULT_CONFIG))

def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)

config = load_config()
config_lock = threading.Lock()
event_logs = deque(maxlen=60)

def add_log(msg, level="info"):
    ts = datetime.datetime.now().strftime("%H:%M:%S")
    event_logs.appendleft({"time": ts, "level": level, "msg": msg})

# ---------------- Win32 Keyboard / Shortcut Executor ----------------
VK_MAP = {
    "ctrl": 0x11, "control": 0x11,
    "shift": 0x10,
    "alt": 0x12,
    "win": 0x5B, "meta": 0x5B,
    "enter": 0x0D, "return": 0x0D,
    "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
    "space": 0x20, "backspace": 0x08, "delete": 0x2E, "del": 0x2E,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "home": 0x24, "end": 0x23, "pgup": 0x21, "pgdn": 0x22,
    "`": 0xC0, "~": 0xC0, "grave": 0xC0,
    "/": 0xBF, "?": 0xBF, "slash": 0xBF,
    "\\": 0xDC, "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD,
    ";": 0xBA, "'": 0xDE, ",": 0xBC, ".": 0xBE,
    "vol_mute": 0xAD, "vol_down": 0xAE, "vol_up": 0xAF,
    "next_track": 0xB0, "prev_track": 0xB1, "stop_media": 0xB2, "play_pause": 0xB3,
}
for _i in range(1, 25):
    VK_MAP[f"f{_i}"] = 0x6F + _i
for _c in "abcdefghijklmnopqrstuvwxyz":
    VK_MAP[_c] = ord(_c.upper())
for _d in "0123456789":
    VK_MAP[_d] = ord(_d)

user32 = ctypes.windll.user32
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002

EXTENDED_VKS = {
    0x5B, 0x26, 0x28, 0x25, 0x27, 0x24, 0x23, 0x21, 0x22, 0x2E,
    0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB3
}

class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", ctypes.c_ulong),
        ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))
    ]

class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
        ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))
    ]

class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", ctypes.c_ulong), ("wParamL", ctypes.c_ushort), ("wParamH", ctypes.c_ushort)]

class INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

class INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("ii", INPUT_UNION)]

def _send_vk(vk: int, up: bool = False):
    scan = user32.MapVirtualKeyW(vk, 0)
    flags = (KEYEVENTF_KEYUP if up else 0) | (KEYEVENTF_EXTENDEDKEY if vk in EXTENDED_VKS else 0)
    inp = INPUT(type=INPUT_KEYBOARD, ii=INPUT_UNION(ki=KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=None)))
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

def send_hotkey(combo: str):
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    vks = [VK_MAP[p] for p in parts if p in VK_MAP]
    if not vks:
        return False
    for vk in vks:
        _send_vk(vk, up=False)
        time.sleep(0.025)
    time.sleep(0.06)
    for vk in reversed(vks):
        _send_vk(vk, up=True)
        time.sleep(0.02)
    return True

def find_window_by_process(proc_name: str, app_name: str = ""):
    """Find a visible top-level window HWND belonging to proc_name (or title matching app_name)."""
    target = proc_name.strip().lower()
    if not target:
        return None
    if not target.endswith(".exe"):
        target += ".exe"

    matching_pids = set()
    for p in psutil.process_iter(["pid", "name"]):
        try:
            if (p.info["name"] or "").lower() == target:
                matching_pids.add(p.info["pid"])
        except Exception:
            pass

    found_pid = []
    found_title = []
    title_hint = app_name.strip().lower()
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)

    def callback(hwnd, lparam):
        if user32.IsWindowVisible(hwnd):
            ln = user32.GetWindowTextLengthW(hwnd)
            if ln > 0:
                pid = ctypes.c_ulong()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value in matching_pids:
                    found_pid.append(hwnd)
                    return False
                if title_hint:
                    buf = ctypes.create_unicode_buffer(ln + 1)
                    user32.GetWindowTextW(hwnd, buf, ln + 1)
                    if title_hint in buf.value.lower():
                        found_title.append(hwnd)
        return True

    user32.EnumWindows(EnumWindowsProc(callback), 0)
    if found_pid:
        return found_pid[0]
    if found_title:
        return found_title[0]
    return None

def get_mic_status():
    """Read real Windows Microphone status: available, muted, volume %, and live audio peak %."""
    if not HAS_PYCAW:
        return {"available": False, "muted": False, "volume": 0, "peak": 0, "error": "pycaw missing"}
    try:
        comtypes.CoInitialize()
        dev = AudioUtilities.GetMicrophone()
        if not dev:
            return {"available": False, "muted": True, "volume": 0, "peak": 0, "error": "No mic found"}
        vol_iface = dev.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None)
        vol = ctypes.cast(vol_iface, ctypes.POINTER(IAudioEndpointVolume))
        muted = bool(vol.GetMute())
        level = int(round(vol.GetMasterVolumeLevelScalar() * 100))
        peak = 0
        try:
            meter_iface = dev.Activate(IAudioMeterInformation._iid_, comtypes.CLSCTX_ALL, None)
            meter = ctypes.cast(meter_iface, ctypes.POINTER(IAudioMeterInformation))
            peak = int(round(meter.GetPeakValue() * 100))
        except Exception:
            pass
        return {"available": True, "muted": muted, "volume": level, "peak": peak}
    except Exception as e:
        return {"available": False, "muted": False, "volume": 0, "peak": 0, "error": str(e)}
    finally:
        try:
            comtypes.CoUninitialize()
        except Exception:
            pass

def set_system_mic_mute(mute: bool):
    if not HAS_PYCAW:
        return False
    try:
        comtypes.CoInitialize()
        dev = AudioUtilities.GetMicrophone()
        if not dev:
            return False
        vol_iface = dev.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None)
        vol = ctypes.cast(vol_iface, ctypes.POINTER(IAudioEndpointVolume))
        vol.SetMute(1 if mute else 0, None)
        return True
    except Exception:
        return False
    finally:
        try:
            comtypes.CoUninitialize()
        except Exception:
            pass

# ---------------- Wallpaper Engine Sync (Ultra-Light Static Cache for Web App) ----------------
bg_state_lock = threading.Lock()
last_we_cfg_mtime = 0.0
last_we_key = ""
bg_version = int(time.time())
icon_version = int(time.time())
we_cache = {"path": "", "kind": "image", "title": "", "bytes": b""}

def get_main_display_wallpaper_path():
    """Fallback: detect Windows Main Display wallpaper."""
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop")
        for val_name in ("TranscodedImageCache_000", "TranscodedImageCache"):
            try:
                raw, _ = winreg.QueryValueEx(key, val_name)
                if isinstance(raw, bytes) and len(raw) > 24:
                    path = raw[24:].decode("utf-16-le", errors="ignore").split("\x00")[0].strip()
                    if path and os.path.isfile(path):
                        winreg.CloseKey(key)
                        return path
            except FileNotFoundError:
                pass
        winreg.CloseKey(key)
    except Exception:
        pass
    try:
        buf = ctypes.create_unicode_buffer(512)
        if user32.SystemParametersInfoW(0x0073, 512, buf, 0):
            if buf.value and os.path.isfile(buf.value):
                return buf.value
    except Exception:
        pass
    tw = os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Themes\TranscodedWallpaper")
    return tw if os.path.isfile(tw) else None

def find_wallpaper_engine_config():
    candidates = []
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\WallpaperEngine")
        inst, _ = winreg.QueryValueEx(k, "installPath")
        winreg.CloseKey(k)
        if inst:
            candidates.append(os.path.join(os.path.dirname(inst), "config.json"))
    except Exception:
        pass
    for drv in ("C:", "D:", "E:", "F:"):
        candidates.append(os.path.join(drv + "\\", "Program Files (x86)", "Steam", "steamapps", "common", "wallpaper_engine", "config.json"))
        candidates.append(os.path.join(drv + "\\", "SteamLibrary", "steamapps", "common", "wallpaper_engine", "config.json"))
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None

def detect_wallpaper_engine_main():
    """Read Wallpaper Engine active Monitor0 (Main Display) wallpaper for Web App background."""
    cfg_path = find_wallpaper_engine_config()
    if cfg_path:
        try:
            with open(cfg_path, "r", encoding="utf-8", errors="ignore") as f:
                data = json.load(f)
            users = [k for k in data.keys() if k != "?installdirectory" and isinstance(data[k], dict)]
            for u in users:
                sw = data[u].get("general", {}).get("wallpaperconfig", {}).get("selectedwallpapers", {})
                if not sw:
                    continue
                mon = sw.get("Monitor0") or next(iter(sw.values()), {})
                wp_file = (mon.get("file") or "").replace("/", os.sep)
                if not wp_file:
                    continue
                wp_dir = os.path.dirname(wp_file)
                title = os.path.basename(wp_dir) or "Wallpaper Engine"
                preview_name = ""
                proj_path = os.path.join(wp_dir, "project.json")
                if os.path.isfile(proj_path):
                    try:
                        with open(proj_path, "r", encoding="utf-8", errors="ignore") as pf:
                            proj = json.load(pf)
                        title = proj.get("title") or title
                        preview_name = proj.get("preview") or ""
                    except Exception:
                        pass

                ext = os.path.splitext(wp_file)[1].lower()
                if ext in (".mp4", ".webm") and os.path.isfile(wp_file):
                    return wp_file, "video", title
                if ext in (".jpg", ".jpeg", ".png", ".gif", ".webp") and os.path.isfile(wp_file):
                    return wp_file, "image", title

                # Scene wallpaper -> use animated preview.gif or preview.jpg/png
                for cand in (preview_name, "preview.gif", "preview.jpg", "preview.png", "preview.webp"):
                    if cand:
                        full = os.path.join(wp_dir, cand)
                        if os.path.isfile(full):
                            return full, "image", title
        except Exception:
            pass

    # Fallback to Windows Main Display wallpaper
    fb = get_main_display_wallpaper_path()
    if fb:
        return fb, "image", "Windows Main Display"
    return None, "image", ""

def focus_window(hwnd):
    if not hwnd:
        return False
    SW_RESTORE = 9
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    # Tap Alt briefly to bypass Windows foreground lock cleanly
    _send_vk(0x12, up=False)
    _send_vk(0x12, up=True)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.08)
    return True

def execute_button_action(app_idx: int, btn_idx: int):
    with config_lock:
        if not (0 <= app_idx < len(config["apps"])):
            return
        app_obj = config["apps"][app_idx]
        if not (0 <= btn_idx < len(app_obj["btns"])):
            return
        btn = app_obj["btns"][btn_idx]
        atype = btn.get("actionType", "hotkey")
        val = (btn.get("value") or "").strip()
        label = btn.get("label", "")
        aname = app_obj.get("name", "")
        target_proc = (app_obj.get("targetProcess") or "").strip()

    if not val:
        add_log(f"[{aname} -> {label}] Chưa gán phím tắt/lệnh!", "warn")
        return

    try:
        if atype == "hotkey":
            prev_hwnd = user32.GetForegroundWindow()
            switched = False
            if target_proc:
                target_hwnd = find_window_by_process(target_proc, aname)
                if not target_hwnd:
                    add_log(f"[{aname} -> {label}] Bỏ qua: Không thấy cửa sổ {target_proc} đang mở!", "warn")
                    return
                if prev_hwnd != target_hwnd:
                    focus_window(target_hwnd)
                    switched = True

            ok = send_hotkey(val)
            if switched and prev_hwnd:
                time.sleep(0.10)
                user32.SetForegroundWindow(prev_hwnd)
            add_log(
                f"[{aname} -> {label}] Gửi '{val}' riêng vào {target_proc or 'PC'}" if ok else f"Phím tắt không hợp lệ: {val}",
                "ok" if ok else "err"
            )
        elif atype == "launch":
            os.startfile(val)
            add_log(f"[{aname} -> {label}] Mở: {val}", "ok")
        elif atype == "media":
            ok = send_hotkey(val)
            add_log(f"[{aname} -> {label}] Media: {val}", "ok" if ok else "err")
    except Exception as e:
        add_log(f"Lỗi thực thi [{label}]: {e}", "err")

# ---------------- Hardware Telemetry Collector ----------------
latest_stats = {
    "cp": 0, "ct": 0.0, "cw": 0.0,
    "gp": 0, "gt": 0.0, "gw": 0.0,
    "ru": 0.0, "rt": round(psutil.virtual_memory().total / (1024 ** 3), 1),
    "dc": 0, "nu": 0.0, "nd": 0.0,
    "tm": "--:--:--", "dt": "---- -- --"
}
stats_lock = threading.Lock()

def read_nvidia_gpu():
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu,power.draw", "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL,
            creationflags=0x08000000,
            timeout=1.5
        ).decode("utf-8", errors="ignore").strip()
        line = out.splitlines()[0]
        parts = [p.strip() for p in line.split(",")]
        return int(float(parts[0])), float(parts[1]), float(parts[2])
    except Exception:
        return 0, 0.0, 0.0

def telemetry_loop():
    prev_net = psutil.net_io_counters()
    prev_t = time.time()
    psutil.cpu_percent(interval=None)
    gpu_pct, gpu_temp, gpu_power = 0, 0.0, 0.0
    drv_pct = 0
    tick = 0

    while True:
        ui_active = (time.time() - last_ui_poll_ts) < 5.0
        # Ultra-low-CPU idle mode when ESP32 is disconnected and browser UI is closed
        if not bridge.connected and not ui_active:
            time.sleep(2.5)
            prev_t = time.time()
            prev_net = psutil.net_io_counters()
            continue

        time.sleep(1.0)
        tick += 1
        now = time.time()
        dt_sec = max(0.2, now - prev_t)
        prev_t = now

        cpu_pct = int(round(psutil.cpu_percent(interval=None)))
        cpu_temp = round(40.0 + cpu_pct * 0.42, 1)
        cpu_power = round(12.0 + cpu_pct * 0.55, 1)

        # Query NVIDIA GPU every 2s and Disk C: every 10s to keep background CPU < 0.3%
        if tick % 2 == 1:
            gpu_pct, gpu_temp, gpu_power = read_nvidia_gpu()

        vm = psutil.virtual_memory()
        ram_total = round(vm.total / (1024 ** 3), 1)
        ram_used = round(vm.used / (1024 ** 3), 1)

        if tick == 1 or tick % 10 == 0:
            try:
                drv_pct = int(round(psutil.disk_usage("C:\\").percent))
            except Exception:
                drv_pct = 0

        cur_net = psutil.net_io_counters()
        net_up = round(max(0.0, (cur_net.bytes_sent - prev_net.bytes_sent) / 1024.0 / dt_sec), 1)
        net_dn = round(max(0.0, (cur_net.bytes_recv - prev_net.bytes_recv) / 1024.0 / dt_sec), 1)
        prev_net = cur_net

        dt_now = datetime.datetime.now()
        packet = {
            "t": "sys",
            "cp": cpu_pct, "ct": cpu_temp, "cw": cpu_power,
            "gp": gpu_pct, "gt": gpu_temp, "gw": gpu_power,
            "ru": ram_used, "rt": ram_total,
            "dc": drv_pct,
            "nu": net_up, "nd": net_dn,
            "tm": dt_now.strftime("%H:%M:%S"),
            "dt": dt_now.strftime("%Y-%m-%d")
        }

        with stats_lock:
            latest_stats.update(packet)

        if bridge.connected and not bridge.bg_busy:
            bridge.send_json(packet)

# ---------------- USB Serial Bridge ----------------
class SerialBridge:
    def __init__(self):
        self.ser = None
        self.lock = threading.Lock()
        self.connected = False
        self.port_name = ""
        self.esp_screen = 1
        self.esp_app = 0
        self.bg_busy = False
        self.user_disconnected = False
        self.running = True
        self.reader_thread = threading.Thread(target=self._read_loop, daemon=True)
        self.reader_thread.start()

    def connect(self, port_name: str, baud: int = 115200):
        self.disconnect(manual=False)
        self.user_disconnected = False
        try:
            s = serial.Serial()
            s.port = port_name
            s.baudrate = baud
            s.timeout = 0.2
            s.dtr = False
            s.rts = False
            s.open()
            with self.lock:
                self.ser = s
                self.connected = True
                self.port_name = port_name
            add_log(f"Đã kết nối ESP32 trên cổng {port_name}", "ok")
            time.sleep(0.3)
            self.send_json({"t": "ping"})
            return True, f"Connected to {port_name}"
        except Exception as e:
            add_log(f"Không thể mở cổng {port_name}: {e}", "err")
            return False, str(e)

    def disconnect(self, manual: bool = True):
        if manual:
            self.user_disconnected = True
        with self.lock:
            if self.ser:
                try:
                    self.ser.close()
                except Exception:
                    pass
                self.ser = None
            was = self.connected
            self.connected = False
            self._icon_pushed = False
        if was and manual:
            add_log("Đã ngắt kết nối cổng COM (sẵn sàng để nạp code trên Arduino IDE)", "warn")

    def send_json(self, obj: dict):
        with self.lock:
            if not self.ser or not self.connected:
                return False
            try:
                line = (json.dumps(obj, separators=(",", ":")) + "\n").encode("utf-8")
                self.ser.write(line)
                return True
            except Exception as e:
                self.connected = False
                try:
                    self.ser.close()
                except Exception:
                    pass
                self.ser = None
                add_log(f"Mất kết nối Serial: {e}", "err")
                return False

    def sync_home_only(self, cfg: dict):
        if not self.connected:
            return False
        h = cfg["home"]
        w = h["widgets"]
        mask = (
            (1 if w.get("cpu") else 0) << 0 |
            (1 if w.get("gpu") else 0) << 1 |
            (1 if w.get("ram") else 0) << 2 |
            (1 if w.get("drive") else 0) << 3 |
            (1 if w.get("net") else 0) << 4 |
            (1 if w.get("time") else 0) << 5 |
            (1 if w.get("cat") else 0) << 6
        )
        ok = self.send_json({
            "t": "home",
            "th": int(h.get("theme", 0)),
            "to": int(h.get("idleSec", 30)),
            "ti": str(h.get("title", "ANGY BIRDS"))[:15],
            "rot": int(h.get("rotation", 1)),
            "tf": int(h.get("touchFlip", 0)),
            "m": mask
        })
        if ok:
            add_log(f"🎨 Đã đồng bộ ngay Màn hình chính (Theme #{h.get('theme', 0)}, Idle {h.get('idleSec', 30)}s)", "ok")
        return ok

    def sync_full_config(self, cfg: dict):
        if not self.connected:
            return False
        self.bg_busy = True
        try:
            self.sync_home_only(cfg)
            time.sleep(0.12)
            for i, a in enumerate(cfg["apps"][:6]):
                self.send_json({
                    "t": "app",
                    "i": i,
                    "e": 1 if a.get("enabled") else 0,
                    "n": str(a.get("name", ""))[:13],
                    "ic": str(a.get("icon", "+"))[:3],
                    "c": a.get("color", "#334155")
                })
                time.sleep(0.03)
                for b_idx, b in enumerate(a.get("btns", [])[:6]):
                    self.send_json({
                        "t": "btn",
                        "a": i,
                        "b": b_idx,
                        "e": 1 if b.get("enabled") else 0,
                        "tg": 1 if b.get("toggleable") else 0,
                        "n": str(b.get("label", ""))[:13],
                        "s": str(b.get("sub", ""))[:13],
                        "c": b.get("color", "#1E293B")
                    })
                    time.sleep(0.02)
            time.sleep(0.05)
            self.send_json({"t": "save"})
            add_log("Đã đồng bộ toàn bộ cấu hình (Home + 6 Apps + 36 nút) xuống ESP32 Flash!", "ok")
        finally:
            self.bg_busy = False
        if os.path.isfile(ICON_CACHE_PATH) and cfg.get("home", {}).get("widgets", {}).get("cat", False):
            try:
                with open(ICON_CACHE_PATH, "rb") as fp:
                    self.push_custom_icon(fp.read())
            except Exception:
                pass
        return True

    def push_wallpaper(self, jpeg_bytes: bytes):
        if not self.connected or not jpeg_bytes:
            return False
        self.bg_busy = True
        try:
            self.send_json({"t": "bgstart", "sz": len(jpeg_bytes)})
            time.sleep(0.12)
            chunk_size = 240
            for i in range(0, len(jpeg_bytes), chunk_size):
                chunk = jpeg_bytes[i:i + chunk_size]
                b64 = base64.b64encode(chunk).decode("ascii")
                if not self.send_json({"t": "bgc", "d": b64}):
                    return False
                time.sleep(0.022)
            time.sleep(0.08)
            self.send_json({"t": "bgend", "on": 1})
            add_log(f"🖼️ Đã đồng bộ hình nền Main Display ({round(len(jpeg_bytes)/1024, 1)} KB) xuống ESP32!", "ok")
            return True
        finally:
            self.bg_busy = False

    def disable_wallpaper(self):
        if self.connected:
            self.send_json({"t": "bgoff"})
            add_log("🎨 Đã tắt đồng bộ hình nền PC — quay về Theme màu mặc định.", "info")
        return True

    def push_custom_icon(self, jpeg_bytes: bytes):
        if not self.connected or not jpeg_bytes:
            return False
        self.bg_busy = True
        try:
            self.send_json({"t": "icstart", "sz": len(jpeg_bytes)})
            time.sleep(0.10)
            chunk_size = 240
            for i in range(0, len(jpeg_bytes), chunk_size):
                chunk = jpeg_bytes[i:i + chunk_size]
                b64 = base64.b64encode(chunk).decode("ascii")
                if not self.send_json({"t": "icc", "d": b64}):
                    return False
                time.sleep(0.022)
            time.sleep(0.08)
            self.send_json({"t": "icend"})
            add_log(f"🖼️ Đã lưu & hiển thị Icon tùy chỉnh ({round(len(jpeg_bytes)/1024, 1)} KB) lên ESP32!", "ok")
            return True
        finally:
            self.bg_busy = False

    def clear_custom_icon(self):
        if self.connected:
            self.send_json({"t": "icclr"})
            add_log("🗑️ Đã xóa Icon tùy chỉnh trên ESP32.", "info")
        return True

    def _read_loop(self):
        while self.running:
            line = None
            with self.lock:
                if self.ser and self.connected:
                    try:
                        if self.ser.in_waiting:
                            line = self.ser.readline().decode("utf-8", errors="ignore").strip()
                    except Exception:
                        self.connected = False
            if line:
                self._handle_line(line)
            else:
                time.sleep(0.03)

    def _handle_line(self, line: str):
        if not line.startswith("{"):
            return
        try:
            msg = json.loads(line)
        except Exception:
            return
        t = msg.get("t")
        if t == "act":
            execute_button_action(int(msg.get("app", 0)), int(msg.get("btn", 0)))
        elif t == "open":
            idx = int(msg.get("app", 0))
            self.esp_screen = 2
            self.esp_app = idx
            with config_lock:
                aname = config["apps"][idx]["name"] if 0 <= idx < len(config["apps"]) else ""
                lcmd = config["apps"][idx].get("launchCmd", "").strip() if 0 <= idx < len(config["apps"]) else ""
            add_log(f"ESP32 mở thư mục ứng dụng: {aname}", "info")
            if lcmd:
                try:
                    os.startfile(lcmd)
                except Exception as e:
                    add_log(f"Không mở được {lcmd}: {e}", "warn")
        elif t == "state":
            self.esp_screen = int(msg.get("sc", 1))
            self.esp_app = int(msg.get("app", 0))
        elif t in ("ready", "pong"):
            fw = msg.get("fw", "OK")
            add_log(f"ESP32 phản hồi: {fw}", "ok")
            if "2.0" in str(fw) and os.path.isfile(ICON_CACHE_PATH) and not getattr(self, "_icon_pushed", False):
                with config_lock:
                    show_ic = bool(config.get("home", {}).get("widgets", {}).get("cat", False))
                if show_ic:
                    self._icon_pushed = True
                    def _push_ic():
                        time.sleep(0.4)
                        try:
                            with open(ICON_CACHE_PATH, "rb") as fp:
                                self.push_custom_icon(fp.read())
                        except Exception:
                            pass
                    threading.Thread(target=_push_ic, daemon=True).start()
        elif t == "calok":
            add_log(f"🎯 Đã lưu cân chỉnh cảm ứng: X({msg.get('x0')}..{msg.get('x1')}), Y({msg.get('y0')}..{msg.get('y1')})", "ok")
        elif t == "tch":
            add_log(f"Touch raw({msg.get('rx')},{msg.get('ry')}) -> px({msg.get('tx')},{msg.get('ty')})", "info")

bridge = SerialBridge()

# ---------------- HTTP API Routes ----------------
@app.route("/")
def index():
    return send_from_directory(RESOURCE_DIR, "index.html")

@app.route("/api/ports")
def api_ports():
    ports = [{"device": p.device, "desc": p.description} for p in serial.tools.list_ports.comports()]
    return jsonify({"ports": ports, "connected": bridge.connected, "current": bridge.port_name})

@app.route("/api/connect", methods=["POST"])
def api_connect():
    data = request.json or {}
    port = data.get("port", config.get("port", "COM4"))
    with config_lock:
        config["port"] = port
        save_config(config)
    ok, msg = bridge.connect(port)
    return jsonify({"ok": ok, "message": msg, "connected": bridge.connected})

@app.route("/api/disconnect", methods=["POST"])
def api_disconnect():
    bridge.disconnect()
    return jsonify({"ok": True, "connected": False})

@app.route("/api/config", methods=["GET", "POST"])
def api_config():
    global config
    if request.method == "GET":
        with config_lock:
            return jsonify(config)
    data = request.json
    with config_lock:
        config = data
        save_config(config)
    synced = False
    if bridge.connected:
        synced = bridge.sync_full_config(config)
    return jsonify({"ok": True, "synced": synced})

@app.route("/api/home", methods=["POST"])
def api_home():
    data = request.json or {}
    with config_lock:
        config["home"].update(data)
        save_config(config)
        cfg_copy = json.loads(json.dumps(config))
    synced = False
    if bridge.connected:
        if not cfg_copy["home"].get("syncBg", False):
            bridge.send_json({"t": "bgoff"})
            time.sleep(0.04)
        synced = bridge.sync_home_only(cfg_copy)
    return jsonify({"ok": True, "synced": synced})

@app.route("/api/sync", methods=["POST"])
def api_sync():
    with config_lock:
        cfg_copy = json.loads(json.dumps(config))
    if not bridge.connected:
        return jsonify({"ok": False, "message": "Chưa kết nối cổng COM ESP32!"})
    ok = bridge.sync_full_config(cfg_copy)
    return jsonify({"ok": ok})

@app.route("/api/nav", methods=["POST"])
def api_nav():
    data = request.json or {}
    sc = int(data.get("sc", 0))
    a = int(data.get("a", 0))
    ok = bridge.send_json({"t": "nav", "sc": sc, "a": a})
    return jsonify({"ok": ok})

@app.route("/api/calibrate", methods=["POST"])
def api_calibrate():
    if not bridge.connected:
        return jsonify({"ok": False, "message": "Hãy kết nối ESP32 trước!"})
    ok = bridge.send_json({"t": "calstart"})
    add_log("🎯 Đã mở màn hình cân chỉnh 2 điểm trên ESP32 (chạm dấu + trên-trái, rồi dưới-phải)", "warn")
    return jsonify({"ok": ok})

@app.route("/api/test", methods=["POST"])
def api_test():
    data = request.json or {}
    execute_button_action(int(data.get("app", 0)), int(data.get("btn", 0)))
    return jsonify({"ok": True})

@app.route("/api/mic/unmute", methods=["POST"])
def api_mic_unmute():
    ok = set_system_mic_mute(False)
    add_log("🎤 Đã bật lại Mic hệ thống Windows!" if ok else "Không thể điều khiển Mic hệ thống", "ok" if ok else "err")
    return jsonify({"ok": ok, "mic": get_mic_status()})

@app.route("/api/icon.jpg")
def api_icon_jpg():
    if os.path.isfile(ICON_CACHE_PATH):
        with open(ICON_CACHE_PATH, "rb") as f:
            return Response(f.read(), mimetype="image/jpeg", headers={"Cache-Control": "no-store"})
    return ("Not found", 404)

def smart_autocrop_and_downscale(im, target_w: int, target_h: int, bg_rgb=(30, 41, 59), max_bytes: int = 4500):
    """EXIF orient -> auto-trim transparent/solid borders -> center-crop to aspect -> Lanczos downscale + auto-size JPEG."""
    im = ImageOps.exif_transpose(im)
    orig_w, orig_h = im.size

    # 1. Auto-trim transparent borders (for PNG/WebP icons & stickers)
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        alpha_bbox = rgba.getchannel("A").getbbox()
        if alpha_bbox:
            rgba = rgba.crop(alpha_bbox)
        canvas = Image.new("RGBA", rgba.size, bg_rgb + (255,))
        im = Image.alpha_composite(canvas, rgba).convert("RGB")
    else:
        im = im.convert("RGB")
        # Auto-trim uniform solid border (if >= 10% margin on edges)
        bg = Image.new("RGB", im.size, im.getpixel((0, 0)))
        diff = ImageChops.difference(im, bg)
        diff = ImageChops.add(diff, diff, 2.0, -18)
        bbox = diff.getbbox()
        if bbox and (bbox[2] - bbox[0]) > 16 and (bbox[3] - bbox[1]) > 16:
            im = im.crop(bbox)

    # 2. Smart center auto-crop to exact target aspect ratio + Lanczos downscale
    im = ImageOps.fit(im, (target_w, target_h), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))

    # 3. Mild sharpen after heavy downscaling so small icons stay crisp on 2.8" LCD
    if orig_w > target_w * 2 or orig_h > target_h * 2:
        im = ImageEnhance.Sharpness(im).enhance(1.15)

    # 4. Auto-downscale JPEG quality if needed to keep ESP32 transfer blazing fast
    data = b""
    for q in (88, 80, 72, 62):
        out = io.BytesIO()
        im.save(out, format="JPEG", quality=q, optimize=True, progressive=False)
        data = out.getvalue()
        if len(data) <= max_bytes:
            break
    return data, (orig_w, orig_h)

@app.route("/api/icon/upload", methods=["POST"])
def api_icon_upload():
    global icon_version
    if not HAS_PIL:
        return jsonify({"ok": False, "message": "Chưa cài thư viện Pillow!"})
    if "file" not in request.files:
        return jsonify({"ok": False, "message": "Chưa chọn file ảnh!"})
    f = request.files["file"]
    try:
        with config_lock:
            th = int(config.get("home", {}).get("theme", 0))
        bg_rgb = [(236, 227, 212), (30, 41, 59), (33, 28, 50), (209, 250, 229)][th % 4]
        with Image.open(f.stream) as im:
            data, (ow, oh) = smart_autocrop_and_downscale(im, 82, 66, bg_rgb=bg_rgb, max_bytes=4500)
        with open(ICON_CACHE_PATH, "wb") as fp:
            fp.write(data)
        icon_version = int(time.time())
        with config_lock:
            config["home"]["widgets"]["cat"] = True
            save_config(config)
        if bridge.connected:
            threading.Thread(target=bridge.push_custom_icon, args=(data,), daemon=True).start()
        kb = round(len(data) / 1024.0, 1)
        add_log(f"🖼️ Auto-crop & downscale Icon: {ow}×{oh} → 82×66 ({kb} KB)", "ok")
        return jsonify({"ok": True, "hasIcon": True, "iconVer": icon_version, "orig": f"{ow}×{oh}", "kb": kb})
    except Exception as e:
        add_log(f"Lỗi tải Icon: {e}", "err")
        return jsonify({"ok": False, "message": str(e)})

@app.route("/api/icon/clear", methods=["POST"])
def api_icon_clear():
    global icon_version
    if os.path.isfile(ICON_CACHE_PATH):
        try:
            os.remove(ICON_CACHE_PATH)
        except Exception:
            pass
    icon_version = int(time.time())
    bridge.clear_custom_icon()
    return jsonify({"ok": True, "hasIcon": False, "iconVer": icon_version})

def build_we_static_jpeg(path: str):
    """Extract 1 crisp frame (even from animated GIF) & downscale to 1280x720 JPEG in RAM -> 0% browser CPU/GPU."""
    if not path or not os.path.isfile(path) or not HAS_PIL:
        return b""
    try:
        with Image.open(path) as im:
            # For animated GIFs, seek to first frame and convert to static RGB
            try:
                im.seek(0)
            except Exception:
                pass
            im = ImageOps.exif_transpose(im).convert("RGB")
            im = ImageOps.fit(im, (1280, 720), method=Image.Resampling.LANCZOS)
            # Pre-darken slightly so UI cards need zero heavy CSS backdrop-filter blur!
            im = ImageEnhance.Brightness(im).enhance(0.55)
            out = io.BytesIO()
            im.save(out, format="JPEG", quality=78, optimize=True)
            return out.getvalue()
    except Exception:
        return b""

@app.route("/api/we/media")
def api_we_media():
    path, kind, title = detect_wallpaper_engine_main()
    if path and os.path.isfile(path):
        ext = os.path.splitext(path)[1].lower()
        # Stream animated GIFs & MP4/WebM videos natively; auto-downscale huge static images (>1920px)
        if kind == "image" and ext in (".jpg", ".jpeg", ".png", ".webp", ".bmp") and HAS_PIL:
            try:
                with Image.open(path) as im:
                    im = ImageOps.exif_transpose(im)
                    if im.width > 1920 or im.height > 1080:
                        im = ImageOps.fit(im.convert("RGB"), (1920, 1080), method=Image.Resampling.LANCZOS)
                        out = io.BytesIO()
                        im.save(out, format="JPEG", quality=82, optimize=True)
                        return Response(out.getvalue(), mimetype="image/jpeg", headers={"Cache-Control": "no-store"})
            except Exception:
                pass
        mime, _ = mimetypes.guess_type(path)
        if not mime:
            mime = "video/mp4" if kind == "video" else "image/jpeg"
        resp = send_file(path, mimetype=mime)
        resp.headers["Cache-Control"] = "no-store"
        return resp
    return ("Not found", 404)

@app.route("/api/bg/toggle", methods=["POST"])
def api_bg_toggle():
    global last_we_key, bg_version
    data = request.json or {}
    enabled = bool(data.get("enabled", False))
    with config_lock:
        config["home"]["syncBg"] = enabled
        save_config(config)

    if bridge.connected:
        bridge.send_json({"t": "bgoff"})

    if not enabled:
        add_log("🎨 Đã tắt đồng bộ hình nền Wallpaper Engine trên Web App.", "info")
        return jsonify({"ok": True, "syncBg": False, "bgVer": bg_version, "we": {"kind": "image", "title": ""}})

    path, kind, title = detect_wallpaper_engine_main()
    if not path:
        return jsonify({"ok": False, "syncBg": False, "message": "Không tìm thấy Wallpaper Engine / hình nền PC"})

    with bg_state_lock:
        we_cache.update({"path": path, "kind": kind, "title": title, "bytes": b""})
        last_we_key = f"{path}|{os.path.getmtime(path)}"
        bg_version = int(time.time())

    add_log(f"🌌 Đã đồng bộ nền động Wallpaper Engine (only for strong computers): {title}", "ok")
    return jsonify({"ok": True, "syncBg": True, "bgVer": bg_version, "we": {"kind": kind, "title": title}})

def wallpaper_watch_loop():
    global last_we_cfg_mtime, last_we_key, bg_version
    cfg_path = find_wallpaper_engine_config()
    while True:
        time.sleep(5.0)
        if (time.time() - last_ui_poll_ts) > 8.0:
            continue
        with config_lock:
            enabled = bool(config.get("home", {}).get("syncBg", False))
        if not enabled:
            continue
        if cfg_path and os.path.isfile(cfg_path):
            mt = os.path.getmtime(cfg_path)
            if mt == last_we_cfg_mtime and last_we_key:
                continue
            last_we_cfg_mtime = mt
        path, kind, title = detect_wallpaper_engine_main()
        if not path or not os.path.isfile(path):
            continue
        key = f"{path}|{os.path.getmtime(path)}"
        if key != last_we_key:
            with bg_state_lock:
                last_we_key = key
                we_cache.update({"path": path, "kind": kind, "title": title, "bytes": b""})
                bg_version = int(time.time())
            add_log(f"🌌 Wallpaper Engine đổi nền mới: {title}", "info")

@app.route("/api/startup", methods=["POST"])
def api_startup():
    data = request.json or {}
    enable = bool(data.get("enabled", False))
    ok = set_startup_enabled(enable)
    add_log("🚀 Đã bật tự chạy ngầm cùng Windows!" if enable else "Đã tắt tự chạy ngầm cùng Windows.", "ok" if ok else "err")
    return jsonify({"ok": ok, "startup": get_startup_enabled()})

@app.route("/api/quit", methods=["POST"])
def api_quit():
    bridge.disconnect(manual=True)
    def _exit():
        time.sleep(0.25)
        os._exit(0)
    threading.Thread(target=_exit, daemon=True).start()
    return jsonify({"ok": True})

@app.route("/api/status")
def api_status():
    global last_ui_poll_ts
    last_ui_poll_ts = time.time()
    with stats_lock:
        st = dict(latest_stats)
    with config_lock:
        sync_bg = bool(config.get("home", {}).get("syncBg", False))
    return jsonify({
        "connected": bridge.connected,
        "port": bridge.port_name,
        "espScreen": bridge.esp_screen,
        "espApp": bridge.esp_app,
        "stats": st,
        "mic": get_mic_status(),
        "syncBg": sync_bg,
        "bgVer": bg_version,
        "we": {"kind": we_cache.get("kind", "image"), "title": we_cache.get("title", "")},
        "hasIcon": os.path.isfile(ICON_CACHE_PATH),
        "iconVer": icon_version,
        "startup": get_startup_enabled(),
        "githubUrl": GITHUB_URL,
        "logs": list(event_logs)[:25]
    })

def find_esp_port():
    ports = list(serial.tools.list_ports.comports())
    avail_names = [p.device for p in ports]
    with config_lock:
        saved = config.get("port", "")
    if saved in avail_names:
        return saved
    for p in ports:
        desc = (p.description or "").upper()
        if any(k in desc for k in ("CH340", "CP210", "USB-SERIAL", "ESP32", "UART")):
            return p.device
    return ""

def auto_reconnect_loop():
    """Silently detect USB plug/unplug and reconnect ESP32 automatically."""
    time.sleep(0.8)
    while True:
        if not bridge.connected and not bridge.user_disconnected:
            chosen = find_esp_port()
            if chosen:
                with config_lock:
                    if config.get("port") != chosen:
                        config["port"] = chosen
                        save_config(config)
                bridge.connect(chosen)
        time.sleep(3.0)

def ensure_single_instance():
    """Prevent duplicate background processes; open browser UI if already running."""
    kernel32 = ctypes.windll.kernel32
    mutex = kernel32.CreateMutexW(None, False, "Local\\AngyBirdsStudioSingleInstance")
    ERROR_ALREADY_EXISTS = 183
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        if "--background" not in sys.argv:
            webbrowser.open("http://127.0.0.1:5050")
        sys.exit(0)
    return mutex

if __name__ == "__main__":
    _mutex_handle = ensure_single_instance()
    bg_mode = "--background" in sys.argv

    threading.Thread(target=telemetry_loop, daemon=True).start()
    threading.Thread(target=wallpaper_watch_loop, daemon=True).start()
    threading.Thread(target=auto_reconnect_loop, daemon=True).start()
    add_log("Angy Birds Studio đã khởi động ở chế độ chạy ngầm tối ưu", "ok")

    if getattr(sys, "frozen", False) and not bg_mode:
        threading.Thread(target=lambda: (time.sleep(1.0), webbrowser.open("http://127.0.0.1:5050")), daemon=True).start()

    app.run(host="127.0.0.1", port=5050, debug=False, use_reloader=False, threaded=True)
