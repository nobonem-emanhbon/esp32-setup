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
import re
import secrets
import shlex
import socket
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
import winreg
from collections import deque

import psutil
import serial
import serial.tools.list_ports
from flask import Flask, Response, jsonify, request, send_file, send_from_directory

try:
    from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageOps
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
APP_LOGOS_DIR = os.path.join(BASE_DIR, "app_logos")
DEFAULT_LOGOS_DIR = os.path.join(RESOURCE_DIR, "default_logos")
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
        "theme": 2,          # 0=Warm Cream, 1=Cyber Dark, 2=Midnight Neon (Default), 3=Matcha Mint
        "idleSec": 30,       # Auto return to Home Monitor after 30s idle
        "autoSleep": True,   # Auto turn off ESP32 backlight when PC is off
        "sleepSec": 60,      # Seconds without PC telemetry before turning off backlight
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
            "autoOpen": True,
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
            "autoOpen": True,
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
            "autoOpen": True,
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
            "enabled": False, "name": "Slot 4", "icon": "+", "color": "#334155", "targetProcess": "", "launchCmd": "", "autoOpen": True,
            "btns": [{"enabled": False, "label": f"Key {i+1}", "sub": "", "color": "#1E293B", "toggleable": False, "actionType": "hotkey", "value": ""} for i in range(6)]
        },
        {
            "enabled": False, "name": "Slot 5", "icon": "+", "color": "#334155", "targetProcess": "", "launchCmd": "", "autoOpen": True,
            "btns": [{"enabled": False, "label": f"Key {i+1}", "sub": "", "color": "#1E293B", "toggleable": False, "actionType": "hotkey", "value": ""} for i in range(6)]
        },
        {
            "enabled": False, "name": "Slot 6", "icon": "+", "color": "#334155", "targetProcess": "", "launchCmd": "", "autoOpen": True,
            "btns": [{"enabled": False, "label": f"Key {i+1}", "sub": "", "color": "#1E293B", "toggleable": False, "actionType": "hotkey", "value": ""} for i in range(6)]
        }
    ],
    "wol": {
        "wifiEnabled": False,
        "ssid": "",
        "password": "",
        "mac": "",
        "host": "angybirds",
        "lanWebEnabled": True,
        "ntfyEnabled": True,
        "ntfyTopic": "",
        "ntfyPin": "",
        "ntfyStatusTopic": ""
    }
}

def _ensure_wol_defaults(cfg: dict):
    if "wol" not in cfg or not isinstance(cfg["wol"], dict):
        cfg["wol"] = json.loads(json.dumps(DEFAULT_CONFIG["wol"]))
    else:
        for k, v in DEFAULT_CONFIG["wol"].items():
            cfg["wol"].setdefault(k, v)
    return cfg

def load_config():
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return _ensure_wol_defaults(json.load(f))
        except Exception:
            pass
    save_config(DEFAULT_CONFIG)
    return json.loads(json.dumps(DEFAULT_CONFIG))

def detect_pc_lan_mac():
    """Auto-detect physical Ethernet MAC & IPv4 of this Windows PC (skips VPN/virtual adapters)."""
    skip_words = ("loopback", "radmin", "virtual", "vethernet", "vmware", "virtualbox", "tailscale", "wireguard", "hamachi", "bluetooth", "zerotier", "wsl", "hyper-v")
    stats = psutil.net_if_stats()
    addrs = psutil.net_if_addrs()
    candidates = []
    for name, addr_list in addrs.items():
        low = name.lower()
        if any(w in low for w in skip_words):
            continue
        st = stats.get(name)
        is_up = bool(st and st.isup)
        mac = ""
        ipv4 = ""
        for a in addr_list:
            fam = getattr(a.family, "name", str(a.family))
            if fam in ("AF_LINK", "AF_PACKET") or a.family == getattr(psutil, "AF_LINK", -1):
                if a.address and len(a.address.replace("-", "").replace(":", "")) == 12:
                    mac = a.address.replace("-", ":").upper()
            elif a.family == socket.AF_INET and a.address and not a.address.startswith("127."):
                ipv4 = a.address
        if mac:
            prio = 0
            if "ethernet" in low or "lan" in low:
                prio -= 20
            if is_up:
                prio -= 10
            if ipv4:
                prio -= 5
            candidates.append((prio, name, mac, ipv4, is_up))
    candidates.sort(key=lambda x: x[0])
    if candidates:
        _, name, mac, ipv4, is_up = candidates[0]
        return {"ok": True, "iface": name, "mac": mac, "ip": ipv4, "up": is_up}
    return {"ok": False, "iface": "", "mac": "", "ip": "", "up": False}

def generate_wol_secrets():
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    rand1 = "".join(secrets.choice(alphabet) for _ in range(12))
    rand2 = "".join(secrets.choice(alphabet) for _ in range(12))
    pin = "".join(secrets.choice("0123456789") for _ in range(4))
    return {
        "ntfyTopic": f"angy-wake-{rand1}",
        "ntfyPin": pin,
        "ntfyStatusTopic": f"angy-stat-{rand2}"
    }

def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)

config = load_config()
config_lock = threading.Lock()
event_logs = deque(maxlen=60)
app_logo_versions = [int(time.time())] * 6

def get_app_logo_path(idx: int):
    return os.path.join(APP_LOGOS_DIR, f"app_{idx}.png")

def has_app_logo(idx: int):
    return 0 <= idx < 6 and os.path.isfile(get_app_logo_path(idx))

def ensure_default_app_logos():
    os.makedirs(APP_LOGOS_DIR, exist_ok=True)
    for i in range(3):
        dst = get_app_logo_path(i)
        if os.path.isfile(dst):
            continue
        with config_lock:
            a = config["apps"][i] if i < len(config.get("apps", [])) else {}
            cleared = bool(a.get("logoCleared", False))
        if cleared:
            continue
        src = os.path.join(DEFAULT_LOGOS_DIR, f"app_{i}.png")
        if os.path.isfile(src):
            try:
                shutil.copyfile(src, dst)
                app_logo_versions[i] = int(time.time())
            except Exception:
                pass

ensure_default_app_logos()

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

# ---------------- Smart Windows App Discovery & Auto-Launcher ----------------
installed_apps_lock = threading.Lock()
installed_apps_cache = []
installed_apps_ts = 0.0

APP_NAME_ALIASES = {
    "vs code": "visual studio code",
    "vscode": "visual studio code",
    "code": "visual studio code",
    "chrome": "google chrome",
    "edge": "microsoft edge",
    "calc": "calculator",
    "cmd": "command prompt",
    "terminal": "windows terminal",
    "ps": "windows powershell",
    "obs": "obs studio",
    "dc": "discord",
}

WELL_KNOWN_APP_PATHS = {
    "discord": [
        r"%LOCALAPPDATA%\Discord\Update.exe --processStart Discord.exe",
        r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Discord.lnk",
        r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Discord Inc\Discord.lnk",
    ],
    "discord.exe": [
        r"%LOCALAPPDATA%\Discord\Update.exe --processStart Discord.exe",
    ],
    "brave": [
        r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
        r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe",
    ],
    "brave.exe": [
        r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
        r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe",
    ],
    "visual studio code": [
        r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe",
        r"C:\Program Files\Microsoft VS Code\Code.exe",
    ],
    "code.exe": [
        r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe",
        r"C:\Program Files\Microsoft VS Code\Code.exe",
    ],
    "spotify": [
        r"%APPDATA%\Spotify\Spotify.exe",
    ],
    "spotify.exe": [
        r"%APPDATA%\Spotify\Spotify.exe",
    ],
    "zalo": [
        r"%LOCALAPPDATA%\Programs\Zalo\Zalo.exe",
    ],
    "zalo.exe": [
        r"%LOCALAPPDATA%\Programs\Zalo\Zalo.exe",
    ],
}

def _find_window_by_pid_strict(proc_name: str):
    """Find a visible top-level window HWND strictly belonging to proc_name (never matches browser tab titles)."""
    target = (proc_name or "").strip().lower()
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
    if not matching_pids:
        return None

    found = []
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)

    def callback(hwnd, lparam):
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0:
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in matching_pids:
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(EnumWindowsProc(callback), 0)
    return found[0] if found else None

def _scan_lnk_fallback():
    """Fast pure-Python Start Menu & Desktop .lnk scanner if PowerShell is unavailable."""
    dirs = [
        os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
        os.path.expandvars(r"%PROGRAMDATA%\Microsoft\Windows\Start Menu\Programs"),
        os.path.expandvars(r"%USERPROFILE%\Desktop"),
        os.path.expandvars(r"%PUBLIC%\Desktop"),
    ]
    skip_re = re.compile(r"uninstall|readme|manual|license|help|release notes|support center", re.I)
    seen = {}
    for d in dirs:
        if not os.path.isdir(d):
            continue
        for root, _, files in os.walk(d):
            for fn in files:
                if not fn.lower().endswith(".lnk"):
                    continue
                name = os.path.splitext(fn)[0].strip()
                if not name or skip_re.search(name):
                    continue
                k = name.lower()
                if k not in seen:
                    seen[k] = {
                        "name": name,
                        "launchCmd": os.path.join(root, fn),
                        "exe": "",
                        "source": "shortcut",
                    }
    return sorted(seen.values(), key=lambda x: x["name"].lower())

def scan_installed_apps(force: bool = False):
    """Discover installed Windows desktop shortcuts (.lnk) + Start/Store apps (Get-StartApps)."""
    global installed_apps_cache, installed_apps_ts
    with installed_apps_lock:
        if not force and installed_apps_cache and (time.time() - installed_apps_ts) < 300:
            return list(installed_apps_cache)

    ps_script = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'SilentlyContinue'
$wsh = New-Object -ComObject WScript.Shell
$out = @{}
$skip = '(?i)uninstall|readme|manual|license|help|release notes|support center|documentation'
$dirs = @(
  "$env:APPDATA\Microsoft\Windows\Start Menu\Programs",
  "$env:PROGRAMDATA\Microsoft\Windows\Start Menu\Programs",
  "$env:USERPROFILE\Desktop",
  "$env:PUBLIC\Desktop"
)
foreach ($d in $dirs) {
  if (Test-Path $d) {
    Get-ChildItem -Path $d -Recurse -Filter *.lnk | ForEach-Object {
      $n = $_.BaseName.Trim()
      if ($n -and $n -notmatch $skip) {
        $k = $n.ToLower()
        if (-not $out.ContainsKey($k)) {
          $sc = $wsh.CreateShortcut($_.FullName)
          $tp = $sc.TargetPath
          $exe = ''
          if ($tp -and $tp.ToLower().EndsWith('.exe')) {
            $exe = [System.IO.Path]::GetFileName($tp)
          }
          if ($exe -ieq 'Update.exe' -and $sc.Arguments -match '--processStart\s+([^\s"]+\.exe)') {
            $exe = $Matches[1]
          }
          $out[$k] = @{ name = $n; launchCmd = $_.FullName; exe = $exe; source = 'shortcut' }
        }
      }
    }
  }
}
Get-StartApps | ForEach-Object {
  $n = ($_.Name + '').Trim()
  $id = ($_.AppID + '').Trim()
  if ($n -and $id -and $n -notmatch $skip -and $id -notmatch '^https?://') {
    $k = $n.ToLower()
    if (-not $out.ContainsKey($k)) {
      $exe = ''
      if ($id.ToLower().EndsWith('.exe')) {
        $exe = [System.IO.Path]::GetFileName($id)
      }
      $out[$k] = @{ name = $n; launchCmd = ('shell:AppsFolder\' + $id); exe = $exe; source = 'startapp' }
    }
  }
}
$arr = @($out.Values | Sort-Object name)
$arr | ConvertTo-Json -Compress
"""
    items = []
    try:
        raw = subprocess.check_output(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            stderr=subprocess.DEVNULL,
            creationflags=0x08000000,
            timeout=10,
        ).decode("utf-8", errors="ignore").strip()
        if raw:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                parsed = [parsed]
            if isinstance(parsed, list):
                items = [
                    {
                        "name": str(x.get("name") or "").strip(),
                        "launchCmd": str(x.get("launchCmd") or "").strip(),
                        "exe": str(x.get("exe") or "").strip(),
                        "source": str(x.get("source") or "shortcut"),
                    }
                    for x in parsed
                    if x.get("name") and x.get("launchCmd")
                ]
    except Exception:
        items = _scan_lnk_fallback()

    if not items:
        items = _scan_lnk_fallback()

    with installed_apps_lock:
        installed_apps_cache = items
        installed_apps_ts = time.time()
    return list(items)

def _lookup_registry_app_path(exe_name: str):
    if not exe_name:
        return ""
    if not exe_name.lower().endswith(".exe"):
        exe_name += ".exe"
    subkey = rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            k = winreg.OpenKey(root, subkey, 0, winreg.KEY_READ)
            val, _ = winreg.QueryValueEx(k, "")
            winreg.CloseKey(k)
            val = (val or "").strip().strip('"')
            if val and os.path.isfile(val):
                return val
        except Exception:
            pass
    return ""

def resolve_app_launch_target(app_name: str, target_proc: str = ""):
    """Auto-resolve any Windows app's launch command from Start Menu, Get-StartApps, Registry, or PATH."""
    name_l = (app_name or "").strip().lower()
    alias_l = APP_NAME_ALIASES.get(name_l, name_l)
    proc_l = (target_proc or "").strip().lower()
    proc_exe = proc_l if (not proc_l or proc_l.endswith(".exe")) else (proc_l + ".exe")
    proc_stem = proc_exe[:-4] if proc_exe.endswith(".exe") else proc_exe

    apps = scan_installed_apps(force=False)

    # 1. Exact name or alias match in installed apps
    for cand in (name_l, alias_l):
        if not cand:
            continue
        for item in apps:
            if item["name"].lower() == cand:
                return item["launchCmd"], item.get("exe", "")

    # 2. Exact .exe match in installed apps (e.g. Code.exe -> Visual Studio Code)
    if proc_exe:
        for item in apps:
            if item.get("exe", "").lower() == proc_exe:
                return item["launchCmd"], item.get("exe", "")

    # 3. Prefix / word substring match in installed apps (prefer shortest clean name)
    queries = [q for q in (alias_l, name_l, proc_stem) if len(q) >= 2]
    matches = []
    for item in apps:
        inm = item["name"].lower()
        for q in queries:
            if inm.startswith(q) or f" {q}" in inm or (len(q) >= 4 and q in inm):
                matches.append((0 if inm.startswith(q) else 1, len(inm), item))
                break
    if matches:
        matches.sort(key=lambda t: (t[0], t[1]))
        best = matches[0][2]
        return best["launchCmd"], best.get("exe", "")

    # 4. Windows Registry App Paths & PATH
    for exe_cand in (proc_exe, f"{name_l}.exe" if name_l else ""):
        if not exe_cand:
            continue
        reg_p = _lookup_registry_app_path(exe_cand)
        if reg_p:
            return reg_p, exe_cand
        which_p = shutil.which(exe_cand)
        if which_p:
            return which_p, exe_cand

    # 5. Well-known fallback paths
    for key in (name_l, alias_l, proc_exe):
        for cand in WELL_KNOWN_APP_PATHS.get(key, []):
            exp = os.path.expandvars(cand)
            first = exp.split(" --", 1)[0].strip().strip('"')
            if os.path.exists(first):
                return exp, proc_exe

    return "", proc_exe

def _is_url_or_dir(cmd: str):
    c = (cmd or "").strip().strip('"')
    if not c:
        return False
    low = c.lower()
    if low.startswith(("http://", "https://", "mailto:")):
        return True
    exp = os.path.expandvars(c)
    return os.path.isdir(exp)

def execute_launch_cmd(cmd: str):
    """Launch any .exe, .lnk, folder, document, URL, shell:AppsFolder AppID, or command with arguments."""
    raw = (cmd or "").strip()
    if not raw:
        return False, "Empty launch command"
    exp = os.path.expandvars(raw).strip()

    # 1. shell:AppsFolder\... (UWP / Microsoft Store / Start Apps)
    if exp.lower().startswith("shell:"):
        subprocess.Popen(["explorer.exe", exp])
        return True, exp

    # 2. URL or URI scheme (https://, discord://, spotify:, steam://, ms-settings:, etc.)
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]{1,20}:", exp) and not re.match(r"^[a-zA-Z]:[\\/]", exp):
        os.startfile(exp)
        return True, exp

    # 3. Direct existing file, shortcut (.lnk), or folder
    unquoted = exp.strip('"')
    if os.path.exists(unquoted):
        os.startfile(unquoted)
        return True, unquoted

    # 4. Command with arguments (e.g. Update.exe --processStart Discord.exe)
    try:
        parts = shlex.split(exp, posix=False)
        cleaned = [p.strip('"') for p in parts if p]
        if cleaned:
            prog = cleaned[0]
            if os.path.exists(prog) or shutil.which(prog):
                subprocess.Popen(cleaned)
                return True, exp
    except Exception:
        pass

    # 5. Final Windows shell fallback
    os.startfile(exp)
    return True, exp

def launch_or_focus_app(app_obj: dict, force: bool = False):
    """Focus the app if its window is already visible; otherwise launch it automatically."""
    if not app_obj:
        return False, "No app config"
    if not force and not app_obj.get("autoOpen", True):
        return False, "Auto-open disabled"

    aname = (app_obj.get("name") or "").strip()
    target_proc = (app_obj.get("targetProcess") or "").strip()
    launch_cmd = (app_obj.get("launchCmd") or "").strip()

    # Infer target process from launchCmd (.exe) or installed app cache if not explicitly set
    inferred_proc = target_proc
    if not inferred_proc and launch_cmd:
        uq = os.path.expandvars(launch_cmd).strip().strip('"')
        if uq.lower().endswith(".exe"):
            inferred_proc = os.path.basename(uq)
        else:
            for item in scan_installed_apps(force=False):
                if item["launchCmd"].lower() == launch_cmd.lower() and item.get("exe"):
                    inferred_proc = item["exe"]
                    break

    # Step 1: If it's a real app (not a web URL or folder) and already has a visible window, focus it cleanly!
    if not _is_url_or_dir(launch_cmd) and inferred_proc:
        hwnd = _find_window_by_pid_strict(inferred_proc)
        if hwnd:
            focus_window(hwnd)
            add_log(f"🚀 Đã bật cửa sổ đang mở: {aname or inferred_proc}", "ok")
            return True, f"Focused {aname or inferred_proc}"

    # Step 2: Launch via explicit launchCmd or automatic Windows discovery
    cmd_to_run = launch_cmd
    if not cmd_to_run:
        resolved, _ = resolve_app_launch_target(aname, inferred_proc)
        cmd_to_run = resolved

    if not cmd_to_run:
        add_log(f"⚠️ Không tìm thấy ứng dụng '{aname}' trên PC — hãy chọn bằng nút 'Chọn App đã cài' hoặc 'Duyệt file'.", "warn")
        return False, f"App not found: {aname}"

    try:
        execute_launch_cmd(cmd_to_run)
        add_log(f"🚀 Đã tự động mở: {aname or cmd_to_run}", "ok")
        return True, f"Launched {aname or cmd_to_run}"
    except Exception as e:
        add_log(f"❌ Không mở được {aname}: {e}", "err")
        return False, str(e)

def browse_windows_file():
    """Open native Windows OpenFileDialog (STA PowerShell) and return selected path."""
    ps_script = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms
$f = New-Object System.Windows.Forms.Form
$f.TopMost = $true
$dlg = New-Object System.Windows.Forms.OpenFileDialog
$dlg.Title = 'Chon App / File de tu dong mo - Angy Birds Studio'
$dlg.Filter = 'Apps & Shortcuts (*.exe;*.lnk;*.bat;*.cmd;*.url)|*.exe;*.lnk;*.bat;*.cmd;*.url|All Files (*.*)|*.*'
$dlg.DereferenceLinks = $false
if ($dlg.ShowDialog($f) -eq [System.Windows.Forms.DialogResult]::OK) {
  Write-Output $dlg.FileName
}
$f.Dispose()
"""
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            stderr=subprocess.DEVNULL,
            creationflags=0x08000000,
            timeout=120,
        ).decode("utf-8", errors="ignore").strip()
        return out
    except Exception:
        return ""

# ---------------- App Logo Auto-Extractor & ESP32 44x44 Renderer ----------------
def hex_to_rgb(hex_str: str, fallback=(88, 101, 242)):
    try:
        s = (hex_str or "").strip().lstrip("#")
        if len(s) == 6:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except Exception:
        pass
    return fallback

def normalize_app_logo_png(raw_bytes: bytes) -> bytes:
    """EXIF orient -> trim transparent/solid edges -> fit cleanly onto 128x128 transparent PNG."""
    if not HAS_PIL or not raw_bytes:
        return b""
    with Image.open(io.BytesIO(raw_bytes)) as im:
        try:
            im.seek(0)
        except Exception:
            pass
        im = ImageOps.exif_transpose(im)
        rgba = im.convert("RGBA")
        alpha_bbox = rgba.getchannel("A").getbbox()
        if alpha_bbox:
            rgba = rgba.crop(alpha_bbox)
        w, h = rgba.size
        if w <= 0 or h <= 0:
            return b""
        scale = min(116.0 / w, 116.0 / h)
        nw = max(1, int(round(w * scale)))
        nh = max(1, int(round(h * scale)))
        rgba = rgba.resize((nw, nh), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
        canvas.paste(rgba, ((128 - nw) // 2, (128 - nh) // 2), rgba)
        out = io.BytesIO()
        canvas.save(out, format="PNG", optimize=True)
        return out.getvalue()

def render_app_logo_for_esp32(idx: int, tile_hex: str = "#5865F2", max_bytes: int = 2400) -> bytes:
    """Render 44x44 JPEG logo inside a dark-purple rounded badge blended seamlessly onto tile_hex."""
    lp = get_app_logo_path(idx)
    if not HAS_PIL or not os.path.isfile(lp):
        return b""
    tile_rgb = hex_to_rgb(tile_hex, (88, 101, 242))
    badge_rgb = (20, 16, 36)  # Sleek dark purple pill (#141024)
    # Render at 2x (88x88) then Lanczos downscale to 44x44 for silky anti-aliased rounded corners
    base = Image.new("RGBA", (88, 88), tile_rgb + (255,))
    draw = ImageDraw.Draw(base)
    draw.rounded_rectangle([2, 2, 85, 85], radius=20, fill=badge_rgb + (255,))
    with Image.open(lp) as im:
        rgba = im.convert("RGBA")
        bbox = rgba.getchannel("A").getbbox()
        if bbox:
            rgba = rgba.crop(bbox)
        w, h = rgba.size
        if w > 0 and h > 0:
            scale = min(64.0 / w, 64.0 / h)
            nw = max(1, int(round(w * scale)))
            nh = max(1, int(round(h * scale)))
            rgba = rgba.resize((nw, nh), Image.Resampling.LANCZOS)
            base.alpha_composite(rgba, ((88 - nw) // 2, (88 - nh) // 2))
    final_im = base.convert("RGB").resize((44, 44), Image.Resampling.LANCZOS)
    final_im = ImageEnhance.Sharpness(final_im).enhance(1.15)
    data = b""
    for q in (88, 80, 72, 62):
        out = io.BytesIO()
        final_im.save(out, format="JPEG", quality=q, subsampling=2, optimize=False, progressive=False)
        data = out.getvalue()
        if len(data) <= max_bytes:
            break
    return data

def _extract_icon_via_powershell(target_path: str, out_png: str) -> bool:
    """Extract 128x128 RGBA icon from any Windows .lnk, .exe, .ico, file, or shell:AppsFolder UWP app."""
    ps_script = r"""
param([string]$Target, [string]$OutPng)
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class AbIconUtil {
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern uint PrivateExtractIcons(
        string szFileName, int nIconIndex, int cxIcon, int cyIcon,
        IntPtr[] phicon, uint[] piconid, uint nIcons, uint flags);
    [DllImport("user32.dll")]
    public static extern bool DestroyIcon(IntPtr hIcon);
}
"@

function Save-FromFile($src, $idx, $dst) {
    if (-not $src -or -not (Test-Path $src)) { return $false }
    $hIcons = New-Object IntPtr[] 1
    $ids = New-Object uint32[] 1
    foreach ($sz in @(128, 64, 48, 32)) {
        $n = [AbIconUtil]::PrivateExtractIcons($src, $idx, $sz, $sz, $hIcons, $ids, 1, 0)
        if ($n -gt 0 -and $hIcons[0] -ne [IntPtr]::Zero) {
            $ic = [System.Drawing.Icon]::FromHandle($hIcons[0])
            $bmp = $ic.ToBitmap()
            $bmp.Save($dst, [System.Drawing.Imaging.ImageFormat]::Png)
            $bmp.Dispose()
            $ic.Dispose()
            [AbIconUtil]::DestroyIcon($hIcons[0]) | Out-Null
            return $true
        }
    }
    try {
        $ic = [System.Drawing.Icon]::ExtractAssociatedIcon($src)
        if ($ic) {
            $bmp = $ic.ToBitmap()
            $bmp.Save($dst, [System.Drawing.Imaging.ImageFormat]::Png)
            $bmp.Dispose()
            $ic.Dispose()
            return $true
        }
    } catch {}
    return $false
}

$t = [Environment]::ExpandEnvironmentVariables($Target).Trim('"')

# Case 1: UWP / Microsoft Store App (shell:AppsFolder\<PFN>!<Id>)
if ($t -match '^shell:AppsFolder\\(.+)$') {
    $appid = $Matches[1]
    if ($appid -match '^([^!]+)!') {
        $pfn = $Matches[1]
        $pkg = Get-AppxPackage | Where-Object { $_.PackageFamilyName -ieq $pfn } | Select-Object -First 1
        if ($pkg -and $pkg.InstallLocation -and (Test-Path $pkg.InstallLocation)) {
            $assetsDir = Join-Path $pkg.InstallLocation 'Assets'
            if (-not (Test-Path $assetsDir)) { $assetsDir = $pkg.InstallLocation }
            $pngs = Get-ChildItem -Path $assetsDir -Recurse -Filter *.png | Where-Object {
                $_.Name -match '(?i)(Square44x44|Square150x150|AppList|Logo|StoreLogo)' -and $_.Name -notmatch '(?i)(contrast|wide|splash)'
            } | Sort-Object Length -Descending
            if ($pngs -and $pngs.Count -gt 0) {
                Copy-Item -Path $pngs[0].FullName -Destination $OutPng -Force
                Write-Output 'OK'
                exit 0
            }
        }
    }
    if (Test-Path $appid) {
        if (Save-FromFile $appid 0 $OutPng) { Write-Output 'OK'; exit 0 }
    }
    exit 1
}

# Case 2: .lnk Shortcut
if ($t.ToLower().EndsWith('.lnk') -and (Test-Path $t)) {
    $wsh = New-Object -ComObject WScript.Shell
    $sc = $wsh.CreateShortcut($t)
    $iconLoc = $sc.IconLocation
    $idx = 0
    $src = ''
    if ($iconLoc -and $iconLoc -ne ',0') {
        $parts = $iconLoc.Split(',')
        $cand = [Environment]::ExpandEnvironmentVariables($parts[0].Trim()).Trim('"')
        if ($parts.Length -gt 1) { [int]::TryParse($parts[1].Trim(), [ref]$idx) | Out-Null }
        if ($cand -and (Test-Path $cand)) { $src = $cand }
    }
    if (-not $src -and $sc.TargetPath) {
        $tp = [Environment]::ExpandEnvironmentVariables($sc.TargetPath).Trim('"')
        if (Test-Path $tp) { $src = $tp; $idx = 0 }
    }
    if ($src -and (Save-FromFile $src $idx $OutPng)) {
        Write-Output 'OK'
        exit 0
    }
}

# Case 3: Direct .exe / .ico / file
if ($t -and (Test-Path $t)) {
    if (Save-FromFile $t 0 $OutPng) {
        Write-Output 'OK'
        exit 0
    }
}
exit 1
"""
    tmp_ps = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".ps1", delete=False, encoding="utf-8") as fp:
            fp.write(ps_script)
            tmp_ps = fp.name
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", tmp_ps, "-Target", target_path, "-OutPng", out_png],
            stderr=subprocess.DEVNULL,
            creationflags=0x08000000,
            timeout=12,
        ).decode("utf-8", errors="ignore").strip()
        return ("OK" in out) and os.path.isfile(out_png) and os.path.getsize(out_png) > 0
    except Exception:
        return False
    finally:
        if tmp_ps and os.path.isfile(tmp_ps):
            try:
                os.remove(tmp_ps)
            except Exception:
                pass

def extract_app_logo_png(app_obj: dict) -> bytes:
    """Auto-find and extract a crisp 128x128 RGBA PNG logo from Windows shortcut/.exe/Store app or website URL."""
    aname = (app_obj.get("name") or "").strip()
    tproc = (app_obj.get("targetProcess") or "").strip()
    lcmd = (app_obj.get("launchCmd") or "").strip()

    # If launchCmd is blank, auto-resolve the installed Windows shortcut/app first
    target = lcmd
    if not target:
        resolved, _ = resolve_app_launch_target(aname, tproc)
        target = resolved

    if not target:
        return b""

    exp = os.path.expandvars(target).strip()

    # Website URL -> fetch clean 128px favicon
    if exp.lower().startswith(("http://", "https://")):
        try:
            host = urllib.parse.urlparse(exp).netloc
            if host:
                fav_url = f"https://www.google.com/s2/favicons?domain={urllib.parse.quote(host)}&sz=128"
                req = urllib.request.Request(fav_url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=5) as r:
                    raw = r.read()
                return normalize_app_logo_png(raw)
        except Exception:
            return b""

    # If command has arguments (e.g. Update.exe --processStart Discord.exe), peel the executable path
    if not exp.lower().startswith("shell:") and not os.path.exists(exp.strip('"')):
        try:
            parts = shlex.split(exp, posix=False)
            if parts:
                cand = parts[0].strip('"')
                if os.path.exists(cand):
                    exp = cand
        except Exception:
            pass

    # If target is already an image/ico file, normalize directly with Pillow
    ext = os.path.splitext(exp.strip('"'))[1].lower()
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".ico") and os.path.isfile(exp.strip('"')):
        try:
            with open(exp.strip('"'), "rb") as f:
                return normalize_app_logo_png(f.read())
        except Exception:
            pass

    # Extract via Windows Shell / PrivateExtractIcons / AppxPackage
    tmp_png = None
    try:
        fd, tmp_png = tempfile.mkstemp(suffix=".png")
        os.close(fd)
        if _extract_icon_via_powershell(exp, tmp_png):
            with open(tmp_png, "rb") as f:
                raw = f.read()
            return normalize_app_logo_png(raw)
    except Exception:
        pass
    finally:
        if tmp_png and os.path.isfile(tmp_png):
            try:
                os.remove(tmp_png)
            except Exception:
                pass
    return b""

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
            execute_launch_cmd(val)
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
        self.fw_version = ""
        self.esp_screen = 1
        self.esp_app = 0
        self.net_status = {"en": 0, "con": 0, "ip": "", "rssi": 0, "host": "angybirds.local", "lan": 1, "ntfy": 1, "ncon": 0, "mac": ""}
        self.bg_busy = False
        self.user_disconnected = False
        self.running = True
        self.transfer_lock = threading.Lock()
        self._ack_lock = threading.Lock()
        self._ack_event = threading.Event()
        self._ack_expected = ""
        self._ack_payload = None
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
            self.fw_version = ""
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

    def send_and_wait_ack(self, obj: dict, what: str, timeout: float = 1.5):
        with self._ack_lock:
            self._ack_expected = what
            self._ack_payload = None
            self._ack_event.clear()
        if not self.send_json(obj):
            return None
        if self._ack_event.wait(timeout):
            with self._ack_lock:
                return self._ack_payload
        return None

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
            "th": int(h.get("theme", 2)),
            "to": int(h.get("idleSec", 30)),
            "as": 1 if h.get("autoSleep", True) else 0,
            "ss": max(10, int(h.get("sleepSec", 60))),
            "ti": str(h.get("title", "ANGY BIRDS"))[:15],
            "rot": int(h.get("rotation", 1)),
            "tf": int(h.get("touchFlip", 0)),
            "m": mask
        })
        if ok:
            as_txt = f"AutoSleep {int(h.get('sleepSec', 60))}s" if h.get("autoSleep", True) else "AutoSleep OFF"
            add_log(f"🎨 Đã đồng bộ Màn hình chính (Theme #{h.get('theme', 2)}, Idle {h.get('idleSec', 30)}s, {as_txt})", "ok")
        return ok

    def sync_full_config(self, cfg: dict):
        if not self.connected:
            return False
        with self.transfer_lock:
            self.bg_busy = True
            try:
                self.sync_home_only(cfg)
                time.sleep(0.15)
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
                time.sleep(0.06)
                self.send_and_wait_ack({"t": "save"}, "save", timeout=1.5)
                add_log("Đã đồng bộ toàn bộ cấu hình (Home + 6 Apps + 36 nút) xuống ESP32 Flash!", "ok")
            finally:
                self.bg_busy = False
        if os.path.isfile(ICON_CACHE_PATH) and cfg.get("home", {}).get("widgets", {}).get("cat", False):
            try:
                with open(ICON_CACHE_PATH, "rb") as fp:
                    self.push_custom_icon(fp.read(), show=False)
            except Exception:
                pass
        # Push per-app 44x44 JPEG logos to ESP32 SPIFFS
        for i, a in enumerate(cfg.get("apps", [])[:6]):
            if a.get("enabled") and has_app_logo(i):
                self.push_app_logo(i, a.get("color", "#5865F2"), show=False)
        # Also sync Wi-Fi / Wake-on-LAN config when present on firmware 2.4+
        if isinstance(cfg.get("wol"), dict) and ("2.4" in (self.fw_version or "")):
            self.sync_wol_config(cfg["wol"])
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

    def push_custom_icon(self, jpeg_bytes: bytes, show: bool = True):
        if not self.connected or not jpeg_bytes:
            return False
        with self.transfer_lock:
            self.bg_busy = True
            try:
                ack_s = self.send_and_wait_ack({"t": "icstart", "sz": len(jpeg_bytes)}, "icstart", timeout=2.0)
                if ack_s is None:
                    time.sleep(0.25)
                use_chunk_ack = any(v in (self.fw_version or "") for v in ("2.2", "2.3", "2.4"))
                chunk_size = 180
                for i in range(0, len(jpeg_bytes), chunk_size):
                    chunk = jpeg_bytes[i:i + chunk_size]
                    b64 = base64.b64encode(chunk).decode("ascii")
                    if use_chunk_ack:
                        ack_c = self.send_and_wait_ack({"t": "icc", "d": b64}, "icc", timeout=1.5)
                        if ack_c is None:
                            return False
                    else:
                        if not self.send_json({"t": "icc", "d": b64}):
                            return False
                        time.sleep(0.045)
                ack_e = self.send_and_wait_ack({"t": "icend", "show": 1 if show else 0}, "icend", timeout=2.5)
                sz_ack = ack_e.get("sz") if isinstance(ack_e, dict) else None
                if sz_ack is not None:
                    add_log(f"🖼️ ESP32 đã lưu & hiện Icon ({sz_ack}/{len(jpeg_bytes)} bytes)!", "ok" if sz_ack == len(jpeg_bytes) else "warn")
                else:
                    add_log(f"🖼️ Đã gửi Icon tùy chỉnh ({round(len(jpeg_bytes)/1024, 1)} KB) lên ESP32!", "ok")
                return True
            finally:
                self.bg_busy = False

    def clear_custom_icon(self):
        if self.connected:
            with self.transfer_lock:
                self.send_and_wait_ack({"t": "icclr"}, "icclr", timeout=1.5)
            add_log("🗑️ Đã xóa Icon tùy chỉnh trên ESP32.", "info")
        return True

    def push_app_logo(self, idx: int, tile_hex: str = "#5865F2", show: bool = False):
        if not self.connected or not (0 <= idx < 6):
            return False
        if self.fw_version and ("2.0" in self.fw_version):
            add_log("⚠️ ESP32 đang chạy firmware cũ 2.0 (chưa hỗ trợ Logo App) — hãy nạp bản 2.2!", "warn")
            return False
        jpeg_bytes = render_app_logo_for_esp32(idx, tile_hex)
        if not jpeg_bytes:
            return False
        with self.transfer_lock:
            self.bg_busy = True
            try:
                ack_s = self.send_and_wait_ack({"t": "alstart", "i": idx, "sz": len(jpeg_bytes)}, "alstart", timeout=2.0)
                if ack_s is None:
                    add_log(f"⚠️ ESP32 không phản hồi alstart cho App #{idx + 1} (kiểm tra đã nạp firmware 2.2 chưa)", "warn")
                    return False
                use_chunk_ack = any(v in (self.fw_version or "") for v in ("2.2", "2.3", "2.4"))
                chunk_size = 180
                for pos in range(0, len(jpeg_bytes), chunk_size):
                    chunk = jpeg_bytes[pos:pos + chunk_size]
                    b64 = base64.b64encode(chunk).decode("ascii")
                    if use_chunk_ack:
                        ack_c = self.send_and_wait_ack({"t": "alc", "d": b64}, "alc", timeout=1.5)
                        if ack_c is None:
                            return False
                    else:
                        if not self.send_json({"t": "alc", "d": b64}):
                            return False
                        time.sleep(0.045)
                ack_e = self.send_and_wait_ack({"t": "alend", "show": 1 if show else 0}, "alend", timeout=2.5)
                sz_ack = ack_e.get("sz") if isinstance(ack_e, dict) else None
                if sz_ack is not None:
                    add_log(f"🎨 ESP32 đã lưu Logo App #{idx + 1} ({sz_ack}/{len(jpeg_bytes)} bytes)!", "ok" if sz_ack == len(jpeg_bytes) else "warn")
                else:
                    add_log(f"🎨 Đã gửi Logo App #{idx + 1} ({round(len(jpeg_bytes)/1024, 1)} KB) lên ESP32!", "ok")
                return True
            finally:
                self.bg_busy = False

    def clear_app_logo(self, idx: int):
        if self.connected and (0 <= idx < 6):
            with self.transfer_lock:
                self.send_and_wait_ack({"t": "alclr", "i": idx}, "alclr", timeout=1.5)
            add_log(f"🗑️ Đã xóa Logo App #{idx + 1} trên ESP32.", "info")
        return True

    def sync_wol_config(self, wol: dict):
        if not self.connected:
            return False
        with self.transfer_lock:
            payload = {
                "t": "net",
                "en": 1 if wol.get("wifiEnabled") else 0,
                "lan": 1 if wol.get("lanWebEnabled", True) else 0,
                "ntfy": 1 if wol.get("ntfyEnabled", True) else 0,
                "ss": str(wol.get("ssid") or "")[:35],
                "pw": str(wol.get("password") or "")[:67],
                "mac": str(wol.get("mac") or "").replace("-", ":").upper()[:19],
                "ho": re.sub(r"[^a-zA-Z0-9-]", "", str(wol.get("host") or "angybirds"))[:23] or "angybirds",
                "tp": str(wol.get("ntfyTopic") or "").strip()[:47],
                "pin": str(wol.get("ntfyPin") or "").strip()[:15],
                "stp": str(wol.get("ntfyStatusTopic") or "").strip()[:47],
            }
            ack = self.send_and_wait_ack(payload, "net", timeout=2.0)
            if ack is not None:
                add_log("🌐 Đã lưu & đồng bộ cấu hình Wi-Fi / Wake-on-LAN xuống ESP32 Flash!", "ok")
                return True
            add_log("⚠️ ESP32 chưa phản hồi lệnh Wi-Fi/WoL (cần firmware AngyBirds-2.4)", "warn")
            return False

    def trigger_wol_test(self):
        if not self.connected:
            return False, "Chưa kết nối cổng COM ESP32!"
        with self.transfer_lock:
            ack = self.send_and_wait_ack({"t": "wol"}, "wol", timeout=2.0)
        if isinstance(ack, dict) and ack.get("ok"):
            add_log("⚡ ESP32 đã bắn thử gói Wake-on-LAN Magic Packet thành công!", "ok")
            return True, "Magic Packet sent!"
        add_log("⚠️ ESP32 không gửi được Magic Packet (kiểm tra ESP32 đã kết nối Wi-Fi và đúng MAC chưa)", "warn")
        return False, "ESP32 Wi-Fi not connected or invalid MAC"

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
                app_copy = dict(config["apps"][idx]) if 0 <= idx < len(config["apps"]) else None
            if app_copy:
                add_log(f"📱 ESP32 chọn ứng dụng: {app_copy.get('name', '')}", "info")
                if app_copy.get("autoOpen", True):
                    threading.Thread(target=launch_or_focus_app, args=(app_copy,), daemon=True).start()
        elif t == "state":
            self.esp_screen = int(msg.get("sc", 1))
            self.esp_app = int(msg.get("app", 0))
        elif t == "ack":
            what = str(msg.get("what") or "")
            with self._ack_lock:
                if self._ack_expected and what == self._ack_expected:
                    self._ack_payload = msg
                    self._ack_event.set()
        elif t == "netst":
            self.net_status = {
                "en": int(msg.get("en", 0)),
                "con": int(msg.get("con", 0)),
                "ip": str(msg.get("ip", "")),
                "rssi": int(msg.get("rssi", 0)),
                "host": str(msg.get("host", "angybirds.local")),
                "lan": int(msg.get("lan", 1)),
                "ntfy": int(msg.get("ntfy", 1)),
                "ncon": int(msg.get("ncon", 0)),
                "mac": str(msg.get("mac", "")),
            }
        elif t == "wol":
            src = msg.get("src", "remote")
            add_log(f"⚡ ESP32 đã bắn Wake-on-LAN Magic Packet (nguồn: {src})!", "ok")
        elif t in ("ready", "pong"):
            fw = str(msg.get("fw", "OK"))
            self.fw_version = fw
            add_log(f"ESP32 phản hồi: {fw}", "ok")
            if "2.4" in fw:
                self.send_json({"t": "netget"})
            if any(v in fw for v in ("2.0", "2.1", "2.2", "2.3", "2.4")) and not getattr(self, "_icon_pushed", False):
                self._icon_pushed = True
                def _push_assets():
                    time.sleep(0.4)
                    with config_lock:
                        show_ic = bool(config.get("home", {}).get("widgets", {}).get("cat", False))
                        apps_snap = [(i, a.get("enabled", False), a.get("color", "#5865F2")) for i, a in enumerate(config.get("apps", [])[:6])]
                    if show_ic and os.path.isfile(ICON_CACHE_PATH):
                        try:
                            with open(ICON_CACHE_PATH, "rb") as fp:
                                self.push_custom_icon(fp.read(), show=False)
                        except Exception:
                            pass
                    if any(v in fw for v in ("2.1", "2.2", "2.3", "2.4")):
                        for i, en, col in apps_snap:
                            if en and has_app_logo(i):
                                self.push_app_logo(i, col, show=False)
                threading.Thread(target=_push_assets, daemon=True).start()
        elif t == "calok":
            add_log(f"🎯 Đã lưu cân chỉnh cảm ứng: X({msg.get('x0')}..{msg.get('x1')}), Y({msg.get('y0')}..{msg.get('y1')})", "ok")
        elif t == "tch":
            add_log(f"Touch raw({msg.get('rx')},{msg.get('ry')}) -> px({msg.get('tx')},{msg.get('ty')})", "info")

bridge = SerialBridge()

# ---------------- HTTP API Routes ----------------
@app.route("/")
def index():
    return send_from_directory(RESOURCE_DIR, "index.html")

@app.route("/logo.png")
def brand_logo():
    return send_from_directory(RESOURCE_DIR, "logo.png")

@app.route("/favicon.ico")
def brand_favicon():
    ico_path = os.path.join(RESOURCE_DIR, "logo.ico")
    if os.path.isfile(ico_path):
        return send_from_directory(RESOURCE_DIR, "logo.ico", mimetype="image/x-icon")
    return send_from_directory(RESOURCE_DIR, "logo.png", mimetype="image/png")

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
            return jsonify(_ensure_wol_defaults(config))
    data = _ensure_wol_defaults(request.json or {})
    with config_lock:
        config = data
        save_config(config)
    synced = False
    if bridge.connected:
        synced = bridge.sync_full_config(config)
    return jsonify({"ok": True, "synced": synced})

@app.route("/api/wol/detect-mac")
def api_wol_detect_mac():
    return jsonify(detect_pc_lan_mac())

@app.route("/api/wol/generate", methods=["POST"])
def api_wol_generate():
    sec = generate_wol_secrets()
    return jsonify({"ok": True, **sec})

@app.route("/api/wol/save", methods=["POST"])
def api_wol_save():
    data = request.json or {}
    with config_lock:
        _ensure_wol_defaults(config)
        for k in DEFAULT_CONFIG["wol"].keys():
            if k in data:
                config["wol"][k] = data[k]
        save_config(config)
        wol_copy = dict(config["wol"])
    synced = False
    if bridge.connected:
        synced = bridge.sync_wol_config(wol_copy)
    return jsonify({"ok": True, "synced": synced, "wol": wol_copy, "netStatus": bridge.net_status})

@app.route("/api/wol/test", methods=["POST"])
def api_wol_test():
    ok, msg = bridge.trigger_wol_test()
    return jsonify({"ok": ok, "message": msg})

@app.route("/api/wol/refresh", methods=["POST"])
def api_wol_refresh():
    if bridge.connected:
        bridge.send_json({"t": "netget"})
        time.sleep(0.2)
    return jsonify({"ok": bridge.connected, "netStatus": bridge.net_status})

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

@app.route("/api/installed-apps")
def api_installed_apps():
    force = request.args.get("refresh") in ("1", "true", "yes")
    apps = scan_installed_apps(force=force)
    return jsonify({"ok": True, "apps": apps})

@app.route("/api/browse-file", methods=["POST"])
def api_browse_file():
    path = browse_windows_file()
    if not path:
        return jsonify({"ok": False, "cancelled": True})
    base = os.path.basename(path)
    stem, ext = os.path.splitext(base)
    exe = base if ext.lower() == ".exe" else ""
    if ext.lower() == ".lnk":
        for item in scan_installed_apps(force=False):
            if item["launchCmd"].lower() == path.lower() and item.get("exe"):
                exe = item["exe"]
                break
    return jsonify({"ok": True, "path": path, "name": stem[:12], "exe": exe})

@app.route("/api/open-app", methods=["POST"])
def api_open_app():
    data = request.json or {}
    app_obj = data.get("appObj")
    if not app_obj:
        idx = int(data.get("app", 0))
        with config_lock:
            app_obj = dict(config["apps"][idx]) if 0 <= idx < len(config["apps"]) else None
    if not app_obj:
        return jsonify({"ok": False, "message": "Invalid app slot"})
    ok, msg = launch_or_focus_app(app_obj, force=True)
    return jsonify({"ok": ok, "message": msg})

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
    try:
        im.seek(0)
    except Exception:
        pass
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

    # 4. Standard baseline 4:2:0 JPEG (100% compatible with ESP32 TJpg_Decoder)
    data = b""
    for q in (86, 78, 70, 60):
        out = io.BytesIO()
        im.save(out, format="JPEG", quality=q, subsampling=2, optimize=False, progressive=False)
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
        raw = f.read()
        if not raw:
            return jsonify({"ok": False, "message": "File ảnh trống!"})
        with config_lock:
            th = int(config.get("home", {}).get("theme", 2))
        bg_rgb = [(236, 227, 212), (30, 41, 59), (33, 28, 50), (209, 250, 229)][th % 4]
        with Image.open(io.BytesIO(raw)) as im:
            data, (ow, oh) = smart_autocrop_and_downscale(im, 82, 66, bg_rgb=bg_rgb, max_bytes=4500)
        with open(ICON_CACHE_PATH, "wb") as fp:
            fp.write(data)
        icon_version = int(time.time() * 1000)
        with config_lock:
            config["home"]["widgets"]["cat"] = True
            save_config(config)
        if bridge.connected:
            threading.Thread(target=bridge.push_custom_icon, args=(data, True), daemon=True).start()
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
    icon_version = int(time.time() * 1000)
    bridge.clear_custom_icon()
    return jsonify({"ok": True, "hasIcon": False, "iconVer": icon_version})

@app.route("/api/app-logo/<int:idx>.png")
def api_app_logo_png(idx: int):
    if 0 <= idx < 6:
        lp = get_app_logo_path(idx)
        if os.path.isfile(lp):
            with open(lp, "rb") as f:
                return Response(f.read(), mimetype="image/png", headers={"Cache-Control": "no-store"})
    return ("Not found", 404)

@app.route("/api/app-logo/<int:idx>/upload", methods=["POST"])
def api_app_logo_upload(idx: int):
    if not (0 <= idx < 6):
        return jsonify({"ok": False, "message": "Invalid slot"})
    if not HAS_PIL:
        return jsonify({"ok": False, "message": "Pillow missing"})
    if "file" not in request.files:
        return jsonify({"ok": False, "message": "No image file"})
    try:
        raw = request.files["file"].read()
        png_bytes = normalize_app_logo_png(raw)
        if not png_bytes:
            return jsonify({"ok": False, "message": "Invalid image"})
        os.makedirs(APP_LOGOS_DIR, exist_ok=True)
        with open(get_app_logo_path(idx), "wb") as fp:
            fp.write(png_bytes)
        app_logo_versions[idx] = int(time.time() * 1000)
        with config_lock:
            config["apps"][idx]["logoCleared"] = False
            tile_col = config["apps"][idx].get("color", "#5865F2")
            aname = config["apps"][idx].get("name", f"Slot {idx + 1}")
            save_config(config)
        if bridge.connected:
            threading.Thread(target=bridge.push_app_logo, args=(idx, tile_col, True), daemon=True).start()
        add_log(f"🖼️ Đã lưu Logo tùy chỉnh cho {aname}!", "ok")
        return jsonify({"ok": True, "hasLogo": True, "ver": app_logo_versions[idx]})
    except Exception as e:
        add_log(f"Lỗi tải Logo App #{idx + 1}: {e}", "err")
        return jsonify({"ok": False, "message": str(e)})

@app.route("/api/app-logo/<int:idx>/auto", methods=["POST"])
def api_app_logo_auto(idx: int):
    if not (0 <= idx < 6):
        return jsonify({"ok": False, "message": "Invalid slot"})
    data = request.json or {}
    with config_lock:
        base_obj = dict(config["apps"][idx]) if idx < len(config.get("apps", [])) else {}
    app_obj = dict(base_obj)
    for k in ("name", "targetProcess", "launchCmd", "color"):
        if k in data and data[k] is not None:
            app_obj[k] = data[k]
    png_bytes = extract_app_logo_png(app_obj)
    if not png_bytes:
        return jsonify({"ok": False, "message": f"Không tìm thấy logo tự động cho '{app_obj.get('name', '')}'"})
    os.makedirs(APP_LOGOS_DIR, exist_ok=True)
    with open(get_app_logo_path(idx), "wb") as fp:
        fp.write(png_bytes)
    app_logo_versions[idx] = int(time.time() * 1000)
    with config_lock:
        config["apps"][idx]["logoCleared"] = False
        tile_col = app_obj.get("color", "#5865F2")
        save_config(config)
    if bridge.connected:
        threading.Thread(target=bridge.push_app_logo, args=(idx, tile_col, True), daemon=True).start()
    add_log(f"✨ Đã tự động trích xuất Logo từ Windows shortcut cho {app_obj.get('name', f'Slot {idx + 1}')}!", "ok")
    return jsonify({"ok": True, "hasLogo": True, "ver": app_logo_versions[idx]})

@app.route("/api/app-logo/<int:idx>/clear", methods=["POST"])
def api_app_logo_clear(idx: int):
    if not (0 <= idx < 6):
        return jsonify({"ok": False, "message": "Invalid slot"})
    lp = get_app_logo_path(idx)
    if os.path.isfile(lp):
        try:
            os.remove(lp)
        except Exception:
            pass
    app_logo_versions[idx] = int(time.time() * 1000)
    with config_lock:
        config["apps"][idx]["logoCleared"] = True
        save_config(config)
    bridge.clear_app_logo(idx)
    return jsonify({"ok": True, "hasLogo": False, "ver": app_logo_versions[idx]})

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
        "fwVersion": bridge.fw_version,
        "espScreen": bridge.esp_screen,
        "espApp": bridge.esp_app,
        "netStatus": bridge.net_status,
        "stats": st,
        "mic": get_mic_status(),
        "syncBg": sync_bg,
        "bgVer": bg_version,
        "we": {"kind": we_cache.get("kind", "image"), "title": we_cache.get("title", "")},
        "hasIcon": os.path.isfile(ICON_CACHE_PATH),
        "iconVer": icon_version,
        "appLogos": [has_app_logo(i) for i in range(6)],
        "appLogoVers": list(app_logo_versions),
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
    threading.Thread(target=lambda: (time.sleep(2.5), scan_installed_apps(force=True)), daemon=True).start()
    add_log("Angy Birds Studio đã khởi động ở chế độ chạy ngầm tối ưu", "ok")

    if getattr(sys, "frozen", False) and not bg_mode:
        threading.Thread(target=lambda: (time.sleep(1.0), webbrowser.open("http://127.0.0.1:5050")), daemon=True).start()

    app.run(host="127.0.0.1", port=5050, debug=False, use_reloader=False, threaded=True)
