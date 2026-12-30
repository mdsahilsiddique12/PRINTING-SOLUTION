"""
TrayBeam Remote PC Control & Telemetry Module
- Live screen capture (fast resized JPEG bytes with cursor indicator option)
- Precision relative trackpad & absolute screen-tap mouse control
- Keyboard typing & hotkeys (Ctrl+C/V/Z/A/S, Alt+Tab, Win+D, arrows, media keys)
- Exact Windows master volume control via Core Audio API (with key fallback)
- Power actions (Lock, Sleep, Display Off, Restart, Shutdown)
- Safe quick app launchers
- Real-time clipboard read/write & system telemetry (CPU, RAM, Disk, Battery)
"""

from __future__ import annotations

import ctypes
import hashlib
import io
import os
import platform
import subprocess
import threading
import time
from typing import Any

import psutil
from PIL import Image, ImageDraw, ImageGrab

try:
    import pyautogui
    pyautogui.FAILSAFE = False
    pyautogui.PAUSE = 0.0
    HAS_PYAUTOGUI = True
except Exception:
    HAS_PYAUTOGUI = False

try:
    import pyperclip
    HAS_PYPERCLIP = True
except Exception:
    HAS_PYPERCLIP = False

try:
    import win32api
    import win32con
    import win32gui
    import win32ui
    HAS_WIN32 = True
except Exception:
    HAS_WIN32 = False


# Virtual key codes for ultra-fast, reliable Windows media & shortcut actions
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_STOP = 0xB2
VK_MEDIA_PLAY_PAUSE = 0xB3

KEY_MAP: dict[str, str] = {
    "enter": "enter",
    "backspace": "backspace",
    "tab": "tab",
    "escape": "esc",
    "esc": "esc",
    "space": "space",
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
    "home": "home",
    "end": "end",
    "pageup": "pageup",
    "pagedown": "pagedown",
    "delete": "delete",
    "insert": "insert",
    "f1": "f1",
    "f2": "f2",
    "f3": "f3",
    "f4": "f4",
    "f5": "f5",
    "f6": "f6",
    "f7": "f7",
    "f8": "f8",
    "f9": "f9",
    "f10": "f10",
    "f11": "f11",
    "f12": "f12",
    "printscreen": "printscreen",
    "arrowup": "up",
    "arrowdown": "down",
    "arrowleft": "left",
    "arrowright": "right",
    " ": "space",
}

HOTKEY_MAP: dict[str, list[str]] = {
    "copy": ["ctrl", "c"],
    "paste": ["ctrl", "v"],
    "cut": ["ctrl", "x"],
    "undo": ["ctrl", "z"],
    "redo": ["ctrl", "y"],
    "select_all": ["ctrl", "a"],
    "save": ["ctrl", "s"],
    "find": ["ctrl", "f"],
    "new_tab": ["ctrl", "t"],
    "close_tab": ["ctrl", "w"],
    "alt_tab": ["alt", "tab"],
    "alt_f4": ["alt", "f4"],
    "desktop": ["win", "d"],
    "task_manager": ["ctrl", "shift", "esc"],
    "screenshot": ["win", "shift", "s"],
    "emoji": ["win", "."],
    "zoom_in": ["ctrl", "+"],
    "zoom_out": ["ctrl", "-"],
    "zoom_reset": ["ctrl", "0"],
}

APP_LAUNCHERS: dict[str, list[str]] = {
    "explorer": ["explorer.exe"],
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "taskmgr": ["taskmgr.exe"],
    "terminal": ["cmd.exe"],
    "settings": ["cmd.exe", "/c", "start", "ms-settings:"],
    "browser": ["cmd.exe", "/c", "start", "https://"],
}

_clip_lock = threading.Lock()
_boot_time = psutil.boot_time()
_net_prev = None
_net_prev_ts = 0.0
_perf_history: list[dict[str, Any]] = []
_perf_lock = threading.Lock()


def _get_installed_ram_gb(fallback_bytes: int) -> float:
    """Return physical installed RAM in GB on Windows (matches Task Manager 'Installed RAM')."""
    if os.name == "nt":
        try:
            kb = ctypes.c_ulonglong(0)
            if ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(kb)) and kb.value > 0:
                return round(kb.value / (1024 ** 2), 1)
        except Exception:
            pass
    return round(fallback_bytes / (1024 ** 3), 1)


_cpu_primed = False


def get_system_telemetry() -> dict[str, Any]:
    """Return accurate live host PC stats + network throughput + health score + history."""
    global _net_prev, _net_prev_ts, _cpu_primed
    now = time.time()
    mem = psutil.virtual_memory()
    if not _cpu_primed:
        psutil.cpu_percent(interval=None)
        _cpu_primed = True
        cpu_pct = round(psutil.cpu_percent(interval=0.15), 1)
    else:
        cpu_pct = round(psutil.cpu_percent(interval=None), 1)

    try:
        freq = psutil.cpu_freq()
        cpu_mhz = round(freq.current) if freq else None
    except Exception:
        cpu_mhz = None

    try:
        disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:\\") + "\\")
        disk_pct = round(disk.percent, 1)
        disk_free_gb = round(disk.free / (1024 ** 3), 1)
        disk_total_gb = round(disk.total / (1024 ** 3), 1)
    except Exception:
        disk_pct, disk_free_gb, disk_total_gb = 0.0, 0.0, 0.0

    # Live network speed (KB/s)
    net_up_kbps, net_down_kbps = 0.0, 0.0
    try:
        counters = psutil.net_io_counters()
        if _net_prev is not None and now - _net_prev_ts >= 0.4:
            dt = now - _net_prev_ts
            net_up_kbps = round(max(0.0, (counters.bytes_sent - _net_prev.bytes_sent) / dt / 1024.0), 1)
            net_down_kbps = round(max(0.0, (counters.bytes_recv - _net_prev.bytes_recv) / dt / 1024.0), 1)
        _net_prev = counters
        _net_prev_ts = now
    except Exception:
        pass

    battery_info = None
    try:
        bat = psutil.sensors_battery()
        if bat is not None:
            battery_info = {
                "percent": round(bat.percent),
                "plugged": bool(bat.power_plugged),
                "secs_left": bat.secsleft if bat.secsleft and bat.secsleft > 0 else None,
            }
    except Exception:
        pass

    # Weighted PC Health Score (0..100) from CPU, RAM, Disk & Battery
    score = 100.0
    if cpu_pct > 75:
        score -= (cpu_pct - 75) * 0.8
    if mem.percent > 80:
        score -= (mem.percent - 80) * 1.1
    if disk_pct > 85:
        score -= (disk_pct - 85) * 1.5
    if battery_info and not battery_info["plugged"] and battery_info["percent"] < 20:
        score -= (20 - battery_info["percent"]) * 0.8
    health_score = max(10, min(100, int(round(score))))

    alerts: list[str] = []
    if cpu_pct >= 90:
        alerts.append("High CPU usage (>90%)")
    if mem.percent >= 90:
        alerts.append("RAM nearly full (>90%)")
    if disk_pct >= 92:
        alerts.append("Low disk space (<8% free)")
    if battery_info and not battery_info["plugged"] and battery_info["percent"] < 20:
        alerts.append(f"Low battery ({battery_info['percent']}%)")

    sw, sh = get_screen_size()
    sample = {"ts": now, "cpu": cpu_pct, "ram": round(mem.percent, 1), "down_kbps": net_down_kbps, "up_kbps": net_up_kbps}
    with _perf_lock:
        _perf_history.append(sample)
        if len(_perf_history) > 30:
            del _perf_history[:-30]
        hist_copy = list(_perf_history)

    return {
        "hostname": platform.node() or os.environ.get("COMPUTERNAME", ""),
        "cpu_percent": cpu_pct,
        "cpu_cores": psutil.cpu_count(logical=True) or 0,
        "cpu_cores_logical": psutil.cpu_count(logical=True) or 0,
        "cpu_cores_physical": psutil.cpu_count(logical=False) or psutil.cpu_count(logical=True) or 0,
        "cpu_mhz": cpu_mhz,
        "ram_percent": round(mem.percent, 1),
        "ram_used_gb": round(mem.used / (1024 ** 3), 1),
        "ram_available_gb": round(mem.available / (1024 ** 3), 1),
        "ram_total_gb": round(mem.total / (1024 ** 3), 1),
        "ram_installed_gb": _get_installed_ram_gb(mem.total),
        "disk_percent": disk_pct,
        "disk_free_gb": disk_free_gb,
        "disk_total_gb": disk_total_gb,
        "net_up_kbps": net_up_kbps,
        "net_down_kbps": net_down_kbps,
        "battery": battery_info,
        "health_score": health_score,
        "alerts": alerts,
        "history": hist_copy,
        "uptime_seconds": int(now - _boot_time),
        "screen_width": sw,
        "screen_height": sh,
    }


def list_top_processes(limit: int = 18) -> list[dict[str, Any]]:
    """Return top running processes sorted by memory & CPU usage (Remote Task Manager)."""
    procs: list[dict[str, Any]] = []
    for p in psutil.process_iter(["pid", "name", "memory_percent", "cpu_percent", "status"]):
        try:
            info = p.info
            name = info.get("name") or ""
            if not name or name.lower() in {"system idle process", "system"}:
                continue
            procs.append({
                "pid": int(info["pid"]),
                "name": name,
                "ram_percent": round(float(info.get("memory_percent") or 0.0), 1),
                "cpu_percent": round(float(info.get("cpu_percent") or 0.0), 1),
                "status": str(info.get("status") or ""),
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    procs.sort(key=lambda x: (x["ram_percent"], x["cpu_percent"]), reverse=True)
    return procs[:limit]


def terminate_process(pid: int) -> tuple[bool, str]:
    """Safely terminate a non-system process by PID (Owner only)."""
    pid = int(pid)
    if pid <= 4 or pid == os.getpid():
        return False, "Cannot terminate critical system or TrayBeam process."
    try:
        proc = psutil.Process(pid)
        name = proc.name()
        proc.terminate()
        return True, f"Terminated {name} (PID {pid})."
    except psutil.NoSuchProcess:
        return False, f"Process {pid} already exited."
    except psutil.AccessDenied:
        return False, f"Access denied for PID {pid}."
    except Exception as e:
        return False, str(e)


def _tap_vk(vk: int) -> None:
    if HAS_WIN32:
        win32api.keybd_event(vk, 0, 0, 0)
        win32api.keybd_event(vk, 0, win32con.KEYEVENTF_KEYUP, 0)
    elif HAS_PYAUTOGUI:
        vk_names = {
            VK_VOLUME_MUTE: "volumemute",
            VK_VOLUME_DOWN: "volumedown",
            VK_VOLUME_UP: "volumeup",
            VK_MEDIA_NEXT_TRACK: "nexttrack",
            VK_MEDIA_PREV_TRACK: "prevtrack",
            VK_MEDIA_STOP: "stop",
            VK_MEDIA_PLAY_PAUSE: "playpause",
        }
        if vk in vk_names:
            pyautogui.press(vk_names[vk])


def get_screen_size() -> tuple[int, int]:
    if HAS_WIN32:
        try:
            w = ctypes.windll.user32.GetSystemMetrics(0)
            h = ctypes.windll.user32.GetSystemMetrics(1)
            if w > 0 and h > 0:
                return w, h
        except Exception:
            pass
    if HAS_PYAUTOGUI:
        size = pyautogui.size()
        return int(size.width), int(size.height)
    return 1920, 1080


def _grab_desktop_rgb() -> Image.Image:
    """Fast Win32 GDI BitBlt screen capture (~3-5x faster than PIL.ImageGrab); falls back cleanly."""
    if HAS_WIN32 and os.name == "nt":
        hdc_screen = None
        hdc_mem = None
        bmp = None
        try:
            hwnd = win32gui.GetDesktopWindow()
            w = int(win32api.GetSystemMetrics(0))
            h = int(win32api.GetSystemMetrics(1))
            if w > 0 and h > 0:
                hdc_screen = win32gui.GetWindowDC(hwnd)
                src_dc = win32ui.CreateDCFromHandle(hdc_screen)
                hdc_mem = src_dc.CreateCompatibleDC()
                bmp = win32ui.CreateBitmap()
                bmp.CreateCompatibleBitmap(src_dc, w, h)
                hdc_mem.SelectObject(bmp)
                hdc_mem.BitBlt((0, 0), (w, h), src_dc, (0, 0), win32con.SRCCOPY)
                bmp_bits = bmp.GetBitmapBits(True)
                img = Image.frombuffer("RGB", (w, h), bmp_bits, "raw", "BGRX", 0, 1)
                return img
        except Exception:
            pass
        finally:
            try:
                if bmp is not None:
                    win32gui.DeleteObject(bmp.GetHandle())
            except Exception:
                pass
            try:
                if hdc_mem is not None:
                    hdc_mem.DeleteDC()
            except Exception:
                pass
            try:
                if hdc_screen is not None:
                    win32gui.ReleaseDC(win32gui.GetDesktopWindow(), hdc_screen)
            except Exception:
                pass
    return ImageGrab.grab(all_screens=False).convert("RGB")


def capture_screen_jpeg_with_sig(max_width: int = 1120, quality: int = 54, show_cursor: bool = True, prev_sig: bytes | None = None) -> tuple[bytes | None, bytes]:
    """Capture desktop via fast Win32 BitBlt; returns (None, sig) when frame is unchanged from prev_sig."""
    img = _grab_desktop_rgb()
    orig_w, orig_h = img.size
    cx, cy = -1, -1
    if show_cursor and HAS_WIN32:
        try:
            cx, cy = win32gui.GetCursorPos()
        except Exception:
            cx, cy = -1, -1

    raw_bytes = img.tobytes()
    step = max(64, len(raw_bytes) // 8192)
    h = hashlib.blake2b(digest_size=8)
    h.update(raw_bytes[::step])
    h.update(f"{orig_w}x{orig_h}:{cx},{cy}".encode("ascii"))
    sig = h.digest()
    if prev_sig is not None and sig == prev_sig:
        return None, sig

    if show_cursor and 0 <= cx < orig_w and 0 <= cy < orig_h:
        try:
            draw = ImageDraw.Draw(img)
            r = max(7, orig_w // 180)
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline="#ff4d1c", width=3)
            draw.ellipse([cx - 3, cy - 3, cx + 3, cy + 3], fill="#ffffff")
        except Exception:
            pass

    if orig_w > max_width:
        ratio = max_width / orig_w
        img = img.resize((max_width, max(1, int(orig_h * ratio))), Image.Resampling.NEAREST if max_width <= 960 else Image.Resampling.BILINEAR)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=max(25, min(90, int(quality))), optimize=False, subsampling=2)
    return buf.getvalue(), sig


def capture_screen_jpeg(max_width: int = 1280, quality: int = 62, show_cursor: bool = True) -> bytes:
    """Capture desktop screenshot, optionally draw cursor, and encode JPEG."""
    data, _ = capture_screen_jpeg_with_sig(max_width=max_width, quality=quality, show_cursor=show_cursor, prev_sig=None)
    return data or b""


def mouse_move_relative(dx: float, dy: float) -> None:
    if HAS_WIN32:
        cx, cy = win32gui.GetCursorPos()
        sw, sh = get_screen_size()
        nx = max(0, min(sw - 1, int(round(cx + dx))))
        ny = max(0, min(sh - 1, int(round(cy + dy))))
        win32api.SetCursorPos((nx, ny))
    elif HAS_PYAUTOGUI:
        pyautogui.moveRel(dx, dy)


def mouse_move_normalized(nx: float, ny: float) -> tuple[int, int]:
    """Move mouse using normalized [0..1] screen coordinates."""
    sw, sh = get_screen_size()
    x = max(0, min(sw - 1, int(round(float(nx) * sw))))
    y = max(0, min(sh - 1, int(round(float(ny) * sh))))
    if HAS_WIN32:
        win32api.SetCursorPos((x, y))
    elif HAS_PYAUTOGUI:
        pyautogui.moveTo(x, y)
    return x, y


def mouse_click(button: str = "left", double: bool = False, nx: float | None = None, ny: float | None = None) -> None:
    if nx is not None and ny is not None:
        mouse_move_normalized(nx, ny)
    btn = button if button in {"left", "right", "middle"} else "left"
    if HAS_PYAUTOGUI:
        clicks = 2 if double else 1
        pyautogui.click(button=btn, clicks=clicks, interval=0.06)
    elif HAS_WIN32:
        down, up = {
            "left": (win32con.MOUSEEVENTF_LEFTDOWN, win32con.MOUSEEVENTF_LEFTUP),
            "right": (win32con.MOUSEEVENTF_RIGHTDOWN, win32con.MOUSEEVENTF_RIGHTUP),
            "middle": (win32con.MOUSEEVENTF_MIDDLEDOWN, win32con.MOUSEEVENTF_MIDDLEUP),
        }[btn]
        for _ in range(2 if double else 1):
            win32api.mouse_event(down, 0, 0, 0, 0)
            win32api.mouse_event(up, 0, 0, 0, 0)


def mouse_button_state(button: str, down: bool) -> None:
    if not HAS_PYAUTOGUI:
        return
    btn = button if button in {"left", "right", "middle"} else "left"
    if down:
        pyautogui.mouseDown(button=btn)
    else:
        pyautogui.mouseUp(button=btn)


def mouse_scroll(dy: float, dx: float = 0.0) -> None:
    if HAS_WIN32:
        if dy:
            win32api.mouse_event(win32con.MOUSEEVENTF_WHEEL, 0, 0, int(dy * 120), 0)
        if dx:
            win32api.mouse_event(0x01000, 0, 0, int(dx * 120), 0)  # MOUSEEVENTF_HWHEEL
    elif HAS_PYAUTOGUI:
        if dy:
            pyautogui.scroll(int(dy * 120))


def keyboard_type(text: str, press_enter: bool = False) -> None:
    if not text:
        if press_enter and HAS_PYAUTOGUI:
            pyautogui.press("enter")
        return
    # Fast path for unicode text: paste via clipboard so emojis & all languages work cleanly
    if any(ord(ch) > 127 for ch in text) and HAS_PYPERCLIP and HAS_PYAUTOGUI:
        old = read_clipboard()
        write_clipboard(text)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.05)
        if old is not None:
            write_clipboard(old)
    elif HAS_PYAUTOGUI:
        pyautogui.write(text, interval=0.005)
    if press_enter and HAS_PYAUTOGUI:
        pyautogui.press("enter")


def keyboard_press(key: str) -> bool:
    if not HAS_PYAUTOGUI:
        return False
    low = key.lower().strip()
    if low in KEY_MAP:
        pyautogui.press(KEY_MAP[low])
        return True
    if len(low) == 1 and low.isalnum():
        pyautogui.press(low)
        return True
    return False


def keyboard_hotkey(name: str) -> bool:
    if not HAS_PYAUTOGUI:
        return False
    combo = HOTKEY_MAP.get(name.lower().strip())
    if not combo:
        return False
    pyautogui.hotkey(*combo)
    return True


def keyboard_send_raw_key(
    key: str,
    ctrl: bool = False,
    shift: bool = False,
    alt: bool = False,
    meta: bool = False,
) -> bool:
    """Forward a physical keystroke + modifiers from a controlling laptop browser."""
    if not HAS_PYAUTOGUI or not key:
        return False

    raw = str(key)
    low = raw.lower()
    mapped = KEY_MAP.get(low)
    mods: list[str] = []
    if ctrl:
        mods.append("ctrl")
    if alt:
        mods.append("alt")
    if shift and (mapped is not None or ctrl or alt or meta):
        mods.append("shift")
    if meta:
        mods.append("win")

    # Plain printable single character without Ctrl/Alt/Win
    if len(raw) == 1 and not ctrl and not alt and not meta:
        if ord(raw) > 127:
            keyboard_type(raw, press_enter=False)
        else:
            pyautogui.write(raw)
        return True

    target = mapped if mapped else (low if len(low) == 1 else "")
    if not target:
        return False

    if mods:
        pyautogui.hotkey(*mods, target)
    else:
        pyautogui.press(target)
    return True


def media_action(action: str) -> tuple[bool, str]:
    act = action.lower().strip()
    mapping = {
        "play_pause": (VK_MEDIA_PLAY_PAUSE, "Toggled Play/Pause"),
        "next": (VK_MEDIA_NEXT_TRACK, "Next track"),
        "prev": (VK_MEDIA_PREV_TRACK, "Previous track"),
        "stop": (VK_MEDIA_STOP, "Stopped media"),
        "mute": (VK_VOLUME_MUTE, "Toggled Mute"),
        "vol_up": (VK_VOLUME_UP, "Volume up"),
        "vol_down": (VK_VOLUME_DOWN, "Volume down"),
    }
    if act not in mapping:
        return False, f"Unknown media action: {action}"
    vk, msg = mapping[act]
    steps = 3 if act in {"vol_up", "vol_down"} else 1
    for _ in range(steps):
        _tap_vk(vk)
    return True, msg


def set_system_volume_percent(percent: int) -> tuple[bool, str]:
    """Set Windows master volume 0..100 via Core Audio COM (zero extra packages)."""
    pct = max(0, min(100, int(percent)))
    try:
        import comtypes
        from ctypes import POINTER, cast
        from comtypes import CLSCTX_ALL, GUID, COMMETHOD, HRESULT

        comtypes.CoInitialize()
        try:
            # Minimal pure-comtypes bindings for IAudioEndpointVolume + IMMDeviceEnumerator
            class IAudioEndpointVolume(comtypes.IUnknown):
                _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
                _methods_ = [
                    COMMETHOD([], HRESULT, "RegisterControlChangeNotify", (["in"], ctypes.c_void_p, "pNotify")),
                    COMMETHOD([], HRESULT, "UnregisterControlChangeNotify", (["in"], ctypes.c_void_p, "pNotify")),
                    COMMETHOD([], HRESULT, "GetChannelCount", (["out"], POINTER(ctypes.c_uint), "pnChannelCount")),
                    COMMETHOD([], HRESULT, "SetMasterVolumeLevel", (["in"], ctypes.c_float, "fLevelDB"), (["in"], POINTER(GUID), "pguid")),
                    COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar", (["in"], ctypes.c_float, "fLevel"), (["in"], POINTER(GUID), "pguid")),
                ]

            class IMMDevice(comtypes.IUnknown):
                _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
                _methods_ = [
                    COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID), "iid"), (["in"], ctypes.c_uint, "dwClsCtx"), (["in"], ctypes.c_void_p, "pActivationParams"), (["out"], POINTER(ctypes.c_void_p), "ppInterface")),
                ]

            class IMMDeviceEnumerator(comtypes.IUnknown):
                _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
                _methods_ = [
                    COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], ctypes.c_int, "dataFlow"), (["in"], ctypes.c_uint, "dwStateMask"), (["out"], POINTER(ctypes.c_void_p), "ppDevices")),
                    COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], ctypes.c_int, "dataFlow"), (["in"], ctypes.c_int, "role"), (["out"], POINTER(POINTER(IMMDevice)), "ppEndpoint")),
                ]

            clsid = GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
            enumerator = comtypes.CoCreateInstance(clsid, IMMDeviceEnumerator, CLSCTX_ALL)
            device = enumerator.GetDefaultAudioEndpoint(0, 1)  # eRender, eMultimedia
            iface = device.Activate(ctypes.byref(IAudioEndpointVolume._iid_), CLSCTX_ALL, None)
            volume = cast(iface, POINTER(IAudioEndpointVolume))
            volume.SetMasterVolumeLevelScalar(pct / 100.0, None)
            return True, f"Volume set to {pct}%"
        finally:
            comtypes.CoUninitialize()
    except Exception:
        return False, "Direct slider unavailable on this audio device; use Vol - / Vol + buttons."


def system_power_action(action: str) -> tuple[bool, str]:
    act = action.lower().strip()
    try:
        if act == "lock":
            ctypes.windll.user32.LockWorkStation()
            return True, "PC locked."
        if act == "display_off":
            # Turn off monitor without sleeping background server
            ctypes.windll.user32.SendMessageW(0xFFFF, 0x0112, 0xF170, 2)
            return True, "Display turned off."
        if act == "sleep":
            def _do_sleep() -> None:
                time.sleep(0.5)
                ctypes.windll.powrprof.SetSuspendState(0, 1, 0)
            threading.Thread(target=_do_sleep, daemon=True).start()
            return True, "PC going to sleep..."
        if act == "restart":
            subprocess.Popen(["shutdown", "/r", "/t", "5"])
            return True, "PC restarting in 5 seconds (run 'shutdown /a' to cancel)."
        if act == "shutdown":
            subprocess.Popen(["shutdown", "/s", "/t", "5"])
            return True, "PC shutting down in 5 seconds (run 'shutdown /a' to cancel)."
        if act == "cancel_shutdown":
            subprocess.Popen(["shutdown", "/a"])
            return True, "Cancelled scheduled shutdown/restart."
        return False, f"Unknown power action: {action}"
    except Exception as e:
        return False, f"Power action failed: {e}"


def launch_app(app_key: str) -> tuple[bool, str]:
    cmd = APP_LAUNCHERS.get(app_key.lower().strip())
    if not cmd:
        return False, f"App '{app_key}' is not in the safe launcher list."
    try:
        subprocess.Popen(cmd, creationflags=0x00000008 if os.name == "nt" else 0)
        return True, f"Launched {app_key}."
    except Exception as e:
        return False, f"Failed to launch {app_key}: {e}"


def read_clipboard() -> str:
    if not HAS_PYPERCLIP:
        return ""
    with _clip_lock:
        try:
            val = pyperclip.paste()
            return val if isinstance(val, str) else ""
        except Exception:
            return ""


def write_clipboard(text: str) -> bool:
    if not HAS_PYPERCLIP:
        return False
    with _clip_lock:
        try:
            pyperclip.copy(str(text))
            return True
        except Exception:
            return False


def _obsolete_unused_telemetry() -> dict[str, Any]:
    """Kept placeholder to prevent duplicate symbol."""
    return {}
