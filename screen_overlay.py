# EaseView - screen colour overlay for Windows
# Ross Paxton

from __future__ import annotations

import ctypes
import os
import sys


def _enable_dpi_awareness() -> None:
    # Tk has to be told the process is DPI-aware before any Tk() is created,
    # otherwise Windows bitmap-stretches it on >100% scaling.
    if os.name != "nt":
        return
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


_enable_dpi_awareness()


def _win_dll(name: str) -> Any:
    # ctypes.get_last_error() only sees errors from DLLs loaded with
    # use_last_error=True; the shared ctypes.windll handles always read 0.
    return ctypes.WinDLL(name, use_last_error=True)


import atexit
import argparse
import json
import queue
import re
import shutil
import threading
import time
import traceback
from datetime import datetime, time as dt_time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import tkinter as tk
from tkinter import (
    colorchooser,
    filedialog,
    messagebox,
    simpledialog,
    ttk,
    Menu,
)

# Optional dependencies. Anything that fails to import just disables a
# feature rather than crashing the app.
try:
    import pystray
    from PIL import Image, ImageDraw
    PYSTRAY_AVAILABLE = True
except Exception:
    PYSTRAY_AVAILABLE = False
    pystray = None  # type: ignore[assignment]
    Image = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]

try:
    import win32api  # type: ignore
    import win32con  # type: ignore
    WIN32_AVAILABLE = True
except Exception:
    WIN32_AVAILABLE = False

try:
    import winreg
except ImportError:
    winreg = None

try:
    import keyboard as _keyboard  # type: ignore
    KEYBOARD_AVAILABLE = True
except Exception:
    KEYBOARD_AVAILABLE = False
    _keyboard = None  # type: ignore[assignment]

try:
    import requests  # type: ignore
    REQUESTS_AVAILABLE = True
except Exception:
    REQUESTS_AVAILABLE = False
    requests = None  # type: ignore[assignment]

try:
    from astral import LocationInfo  # type: ignore
    from astral.sun import sun  # type: ignore
    ASTRAL_AVAILABLE = True
except Exception:
    ASTRAL_AVAILABLE = False


# --- constants --------------------------------------------------------------
VERSION = "3.3.0"
GITHUB_OWNER = "Ropaxyz"
GITHUB_REPO = "EaseView"
GITHUB_API_LATEST = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
GITHUB_API_ALL = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases"

SETTINGS_VERSION = 6

LIGHT_COLOURS = {
    'accent':           '#1F2A44',
    'accent_hover':     '#33416A',
    'accent_text':      '#FFFFFF',
    'background':       '#F3F5FA',
    'surface':          '#FFFFFF',
    'surface_hover':    '#ECF1FB',
    'surface_active':   '#FFF4C7',
    'text_primary':     '#15203A',
    'text_secondary':   '#55607A',
    'border':           '#D9DEEA',
    'border_active':    '#1F2A44',
    'divider':          '#D9DEEA',
    'focus':            '#FFB300',
    'success':          '#008673',
    'warning':          '#A56B00',
    'inactive':         '#A0A0A0',
    'banner_bg':        '#FFF4CE',
    'banner_fg':        '#5C3D00',
}

DARK_COLOURS = {
    'accent':           '#4CC2FF',
    'accent_hover':     '#62CDFF',
    'accent_text':      '#000000',
    'background':       '#151E32',
    'surface':          '#1F2A44',
    'surface_hover':    '#383838',
    'surface_active':   '#1A3A5C',
    'text_primary':     '#FFFFFF',
    'text_secondary':   '#CCCCCC',
    'border':           '#404040',
    'border_active':    '#4CC2FF',
    'divider':          '#353535',
    'focus':            '#4CC2FF',
    'success':          '#6CCB5F',
    'warning':          '#FCE100',
    'inactive':         '#707070',
    'banner_bg':        '#4A3A00',
    'banner_fg':        '#FFE48A',
}

# Black / white / yellow, for users who need maximum contrast in the UI.
HIGH_CONTRAST_COLOURS = {
    'accent':           '#FFFF00',
    'accent_hover':     '#FFFF66',
    'accent_text':      '#000000',
    'background':       '#000000',
    'surface':          '#000000',
    'surface_hover':    '#262626',
    'surface_active':   '#333300',
    'text_primary':     '#FFFFFF',
    'text_secondary':   '#FFFFFF',
    'border':           '#FFFFFF',
    'border_active':    '#FFFF00',
    'divider':          '#FFFFFF',
    'focus':            '#00FFFF',
    'success':          '#00FF00',
    'warning':          '#FFFF00',
    'inactive':         '#C0C0C0',
    'banner_bg':        '#FFFF00',
    'banner_fg':        '#000000',
}

BASE_FONTS = {
    'title':    ('Segoe UI', 18, 'bold'),
    'subtitle': ('Segoe UI', 9,  'normal'),
    'section':  ('Segoe UI', 11, 'bold'),
    'body':     ('Segoe UI', 10, 'normal'),
    'button':   ('Segoe UI', 10, 'normal'),
    'footer':   ('Segoe UI', 8,  'normal'),
}

SPACING = {
    'window_padding':           20,
    'section_gap':              16,
    'row_gap':                  2,
    'button_padding_x':         14,
    'button_padding_y':         10,
    'colour_indicator_width':   36,
    'active_indicator_width':   4,
}

WINDOW = {
    'width':      510,
    'height':     760,
    'min_width':  380,
    'min_height': 540,
}


def _system_dpi_scale() -> float:
    # 1.0 at 100% Windows scaling, 1.5 at 150%, etc.
    if os.name != "nt":
        return 1.0
    try:
        return max(1.0, ctypes.windll.user32.GetDpiForSystem() / 96.0)
    except Exception:
        return 1.0


# Tk scales point-sized fonts itself, but padding and window sizes are raw
# pixels, so scale them up to match or the UI looks cramped at 125%+.
UI_SCALE = _system_dpi_scale()
SPACING = {k: int(round(v * UI_SCALE)) for k, v in SPACING.items()}
WINDOW = {k: int(round(v * UI_SCALE)) for k, v in WINDOW.items()}


def _exe_dir() -> str:
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _detect_portable_mode() -> bool:
    for name in ('portable.ini', 'portable.txt'):
        if os.path.exists(os.path.join(_exe_dir(), name)):
            return True
    return False


PORTABLE_MODE = _detect_portable_mode()
SETTINGS_DIR = _exe_dir() if PORTABLE_MODE else os.path.expanduser('~')
SETTINGS_FILE = os.path.join(SETTINGS_DIR, '.easeview_settings.json')
LOG_FILE = os.path.join(SETTINGS_DIR, '.easeview.log')
LOCK_FILE = os.path.join(SETTINGS_DIR, '.easeview.lock')
PROFILES_DIR = os.path.join(SETTINGS_DIR, '.easeview_profiles')

try:
    os.makedirs(PROFILES_DIR, exist_ok=True)
except Exception:
    pass


# --- logging ----------------------------------------------------------------
class AsyncLogger:
    """Background-thread file logger. Trims occasionally rather than every write."""

    def __init__(self, log_file: str = LOG_FILE, max_lines: int = 2000,
                 trim_every: int = 100) -> None:
        self.log_file = log_file
        self.max_lines = max_lines
        self.trim_every = max(1, trim_every)
        self.queue: queue.Queue[Optional[str]] = queue.Queue()
        self.running = True
        self._writes_since_trim = 0
        self.worker = threading.Thread(target=self._worker, daemon=True,
                                       name="EaseViewLogger")
        self.worker.start()
        atexit.register(self.stop)

    def _worker(self) -> None:
        while True:
            try:
                entry = self.queue.get(timeout=1.0)
            except queue.Empty:
                if not self.running:
                    return
                continue
            if entry is None:  # sentinel
                self.queue.task_done()
                return
            try:
                with open(self.log_file, 'a', encoding='utf-8') as fh:
                    fh.write(entry)
                self._writes_since_trim += 1
                if self._writes_since_trim >= self.trim_every:
                    self._trim()
                    self._writes_since_trim = 0
            except Exception:
                pass
            finally:
                self.queue.task_done()

    def _trim(self) -> None:
        try:
            if not os.path.exists(self.log_file):
                return
            with open(self.log_file, 'r', encoding='utf-8', errors='replace') as fh:
                lines = fh.readlines()
            if len(lines) > self.max_lines:
                with open(self.log_file, 'w', encoding='utf-8') as fh:
                    fh.writelines(lines[-self.max_lines:])
        except Exception:
            pass

    def log(self, level: str, message: str) -> None:
        if not self.running:
            return
        try:
            ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self.queue.put(f"[{ts}] [{level:<5}] {message}\n")
        except Exception:
            pass

    def info(self, msg: str) -> None:    self.log("INFO", msg)
    def warning(self, msg: str) -> None: self.log("WARN", msg)
    def error(self, msg: str) -> None:   self.log("ERROR", msg)
    def debug(self, msg: str) -> None:   self.log("DEBUG", msg)

    def stop(self) -> None:
        if not self.running:
            return
        self.running = False
        try:
            self.queue.put_nowait(None)
        except Exception:
            pass
        try:
            self.worker.join(timeout=2.0)
        except Exception:
            pass


logger = AsyncLogger()


def _install_excepthooks() -> None:
    def _hook(exc_type: type, exc: BaseException, tb) -> None:
        logger.error("Uncaught exception: " + "".join(
            traceback.format_exception(exc_type, exc, tb)))

    sys.excepthook = _hook
    if hasattr(threading, "excepthook"):
        def _t_hook(args: "threading.ExceptHookArgs") -> None:
            logger.error("Uncaught thread exception in {}: {}".format(
                args.thread.name if args.thread else "unknown",
                "".join(traceback.format_exception(args.exc_type, args.exc_value,
                                                   args.exc_traceback))))
        threading.excepthook = _t_hook  # type: ignore[assignment]


_install_excepthooks()


# --- single instance --------------------------------------------------------
class InstanceLocker:
    """Named mutex on Windows, PID lockfile fallback elsewhere."""

    _mutex_handle: Optional[int] = None
    _used_mutex = False

    @classmethod
    def acquire_lock(cls) -> bool:
        if os.name == "nt":
            try:
                ERROR_ALREADY_EXISTS = 183
                name = "Local\\EaseView_SingleInstance_Mutex"
                kernel32 = _win_dll("kernel32")
                kernel32.CreateMutexW.restype = ctypes.c_void_p
                kernel32.CreateMutexW.argtypes = [ctypes.c_void_p,
                                                  ctypes.c_bool,
                                                  ctypes.c_wchar_p]
                kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
                handle = kernel32.CreateMutexW(None, True, name)
                err = ctypes.get_last_error()
                if handle and err != ERROR_ALREADY_EXISTS:
                    cls._mutex_handle = handle
                    cls._used_mutex = True
                    return True
                if handle:
                    kernel32.CloseHandle(handle)
                return False
            except Exception as exc:
                logger.warning(f"Mutex unavailable, falling back to file lock: {exc}")

        try:
            if os.path.exists(LOCK_FILE):
                try:
                    with open(LOCK_FILE, 'r') as fh:
                        pid = int(fh.read().strip())
                    if cls._pid_alive(pid):
                        return False
                except Exception:
                    pass
                try:
                    os.remove(LOCK_FILE)
                except Exception:
                    pass
            with open(LOCK_FILE, 'w') as fh:
                fh.write(str(os.getpid()))
            return True
        except Exception as exc:
            logger.error(f"Failed to acquire lock: {exc}")
            return True

    @staticmethod
    def _pid_alive(pid: int) -> bool:
        if os.name == "nt":
            try:
                PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
                kernel32 = ctypes.windll.kernel32
                handle = kernel32.OpenProcess(
                    PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
                if handle:
                    kernel32.CloseHandle(handle)
                    return True
                return False
            except Exception:
                return False
        try:
            os.kill(pid, 0)
            return True
        except Exception:
            return False

    @classmethod
    def release_lock(cls) -> None:
        if cls._used_mutex and cls._mutex_handle:
            try:
                kernel32 = _win_dll("kernel32")
                kernel32.ReleaseMutex.argtypes = [ctypes.c_void_p]
                kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
                kernel32.ReleaseMutex(cls._mutex_handle)
                kernel32.CloseHandle(cls._mutex_handle)
            except Exception:
                pass
            cls._mutex_handle = None
            cls._used_mutex = False
            return
        try:
            if os.path.exists(LOCK_FILE):
                os.remove(LOCK_FILE)
        except Exception:
            pass


# --- monitors ---------------------------------------------------------------
class MonitorDetector:
    """Returns a list of monitors with their virtual-screen rectangles."""

    @staticmethod
    def get_monitors() -> List[Dict[str, int]]:
        monitors: List[Dict[str, int]] = []
        if WIN32_AVAILABLE:
            try:
                for mon in win32api.EnumDisplayMonitors():
                    handle = mon[0]
                    info = win32api.GetMonitorInfo(handle)
                    r = info['Monitor']
                    w = info['Work']
                    monitors.append({
                        'device': info.get('Device'),
                        'x': int(r[0]), 'y': int(r[1]),
                        'width': int(r[2] - r[0]),
                        'height': int(r[3] - r[1]),
                        'work_x': int(w[0]), 'work_y': int(w[1]),
                        'work_width': int(w[2] - w[0]),
                        'work_height': int(w[3] - w[1]),
                        'is_primary': bool(info.get('Flags', 0) & 1),
                    })
            except Exception as exc:
                logger.warning(f"win32 monitor enumeration failed: {exc}")

        if not monitors and os.name == "nt":
            monitors = MonitorDetector._enum_via_ctypes()

        if not monitors:
            try:
                root = tk.Tk()
                root.withdraw()
                w, h = root.winfo_screenwidth(), root.winfo_screenheight()
                root.destroy()
            except Exception:
                w, h = 1920, 1080
            monitors.append({
                'x': 0, 'y': 0, 'width': w, 'height': h,
                'work_x': 0, 'work_y': 0,
                'work_width': w, 'work_height': h,
                'is_primary': True,
            })
        return monitors

    @staticmethod
    def _enum_via_ctypes() -> List[Dict[str, int]]:
        # Used when pywin32 isn't installed.
        try:
            user32 = ctypes.windll.user32

            class RECT(ctypes.Structure):
                _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                            ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

            class MONITORINFO(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_ulong),
                            ("rcMonitor", RECT),
                            ("rcWork", RECT),
                            ("dwFlags", ctypes.c_ulong), ("device", ctypes.c_wchar * 32)]

            MonitorEnumProc = ctypes.WINFUNCTYPE(
                ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                ctypes.POINTER(RECT), ctypes.c_ssize_t)
            user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p,
                                               ctypes.POINTER(MONITORINFO)]
            user32.EnumDisplayMonitors.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                                   MonitorEnumProc, ctypes.c_ssize_t]
            collected: List[Dict[str, int]] = []

            def cb(hmon, _hdc, _rect_ptr, _data):
                info = MONITORINFO()
                info.cbSize = ctypes.sizeof(MONITORINFO)
                if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                    m = info.rcMonitor
                    w = info.rcWork
                    collected.append({
                        'device': info.device,
                        'x': m.left, 'y': m.top,
                        'width': m.right - m.left,
                        'height': m.bottom - m.top,
                        'work_x': w.left, 'work_y': w.top,
                        'work_width': w.right - w.left,
                        'work_height': w.bottom - w.top,
                        'is_primary': bool(info.dwFlags & 1),
                    })
                return 1

            user32.EnumDisplayMonitors(None, None, MonitorEnumProc(cb), 0)
            return collected
        except Exception as exc:
            logger.warning(f"ctypes monitor enumeration failed: {exc}")
            return []

    @staticmethod
    def primary(monitors: Optional[List[Dict[str, int]]] = None) -> Dict[str, int]:
        if monitors is None:
            monitors = MonitorDetector.get_monitors()
        for m in monitors:
            if m.get('is_primary'):
                return m
        return monitors[0]


# --- Windows integration ----------------------------------------------------
class WindowsIntegration:
    """Startup registry entry, dark-mode detection, palette."""

    APP_NAME = "EaseView"
    RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

    @staticmethod
    def _startup_command(start_minimized: bool) -> str:
        if getattr(sys, 'frozen', False):
            cmd = f'"{sys.executable}"'
        else:
            cmd = f'"{sys.executable}" "{os.path.abspath(__file__)}"'
        if start_minimized:
            cmd += " --minimized"
        return cmd

    @classmethod
    def set_startup(cls, enabled: bool, start_minimized: bool = False) -> bool:
        if not WIN32_AVAILABLE:
            return False
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, cls.RUN_KEY, 0,
                                 winreg.KEY_SET_VALUE)
            try:
                if enabled:
                    winreg.SetValueEx(key, cls.APP_NAME, 0, winreg.REG_SZ,
                                      cls._startup_command(start_minimized))
                    logger.info("Added to Windows startup")
                else:
                    try:
                        winreg.DeleteValue(key, cls.APP_NAME)
                        logger.info("Removed from Windows startup")
                    except FileNotFoundError:
                        pass
            finally:
                winreg.CloseKey(key)
            return True
        except Exception as exc:
            logger.error(f"Failed to modify startup: {exc}")
            return False

    @classmethod
    def is_startup_enabled(cls) -> bool:
        if not WIN32_AVAILABLE:
            return False
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, cls.RUN_KEY, 0,
                                 winreg.KEY_READ)
            try:
                winreg.QueryValueEx(key, cls.APP_NAME)
                return True
            except FileNotFoundError:
                return False
            finally:
                winreg.CloseKey(key)
        except Exception:
            return False

    @staticmethod
    def is_dark_mode() -> bool:
        if not WIN32_AVAILABLE:
            return False
        try:
            key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0,
                                 winreg.KEY_READ)
            try:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return value == 0
            finally:
                winreg.CloseKey(key)
        except Exception:
            return False

    @staticmethod
    def get_palette() -> Dict[str, str]:
        return DARK_COLOURS.copy() if WindowsIntegration.is_dark_mode() \
                                   else LIGHT_COLOURS.copy()


# --- update checker ---------------------------------------------------------
class UpdateChecker:
    """Compares local version to the latest GitHub release."""

    _SEMVER_RE = re.compile(r"^[vV]?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:[.\-_]?(.*))?$")

    @classmethod
    def parse_version(cls, raw: str) -> Optional[Tuple[Tuple[int, int, int], str]]:
        if not raw:
            return None
        m = cls._SEMVER_RE.match(raw.strip())
        if not m:
            return None
        major = int(m.group(1) or 0)
        minor = int(m.group(2) or 0)
        patch = int(m.group(3) or 0)
        suffix = (m.group(4) or "").strip()
        return ((major, minor, patch), suffix)

    @classmethod
    def is_newer(cls, candidate: str, current: str) -> bool:
        c = cls.parse_version(candidate)
        cur = cls.parse_version(current)
        if not c or not cur:
            return False
        if c[0] != cur[0]:
            return c[0] > cur[0]
        # Numeric tuple ties: a pre-release suffix counts as older.
        if c[1] == cur[1]:
            return False
        if not c[1]:
            return True
        if not cur[1]:
            return False
        return c[1] > cur[1]

    @staticmethod
    def fetch_latest(include_prereleases: bool = False,
                     timeout: float = 6.0) -> Optional[Dict[str, Any]]:
        if not REQUESTS_AVAILABLE:
            return None
        try:
            if include_prereleases:
                resp = requests.get(GITHUB_API_ALL, timeout=timeout,
                                    headers={"Accept": "application/vnd.github+json"})
                resp.raise_for_status()
                releases = [r for r in resp.json() if not r.get('draft', False)]
                if not releases:
                    return None
                rel = releases[0]
            else:
                resp = requests.get(GITHUB_API_LATEST, timeout=timeout,
                                    headers={"Accept": "application/vnd.github+json"})
                if resp.status_code == 404:
                    return None
                resp.raise_for_status()
                rel = resp.json()
            return {
                'tag_name': rel.get('tag_name', ''),
                'name': rel.get('name', ''),
                'html_url': rel.get('html_url', ''),
                'body': rel.get('body', ''),
                'prerelease': rel.get('prerelease', False),
                'published_at': rel.get('published_at', ''),
                'assets': rel.get('assets', []),
            }
        except Exception as exc:
            logger.warning(f"Update check failed: {exc}")
            return None

    @classmethod
    def check(cls, current_version: str = VERSION,
              include_prereleases: bool = False) -> Optional[Dict[str, Any]]:
        latest = cls.fetch_latest(include_prereleases=include_prereleases)
        if not latest:
            return None
        if cls.is_newer(latest['tag_name'], current_version):
            return {
                'available': True,
                'latest_version': latest['tag_name'].lstrip('vV'),
                'current_version': current_version,
                'url': latest.get('html_url', ''),
                'notes': latest.get('body', ''),
                'prerelease': latest.get('prerelease', False),
                'assets': latest.get('assets', []),
            }
        return {'available': False, 'current_version': current_version,
                'latest_version': latest['tag_name'].lstrip('vV')}


# --- global hotkeys ---------------------------------------------------------
class HotkeyManager:
    """Thin wrapper over the ``keyboard`` library.

    The library fires callbacks on its own thread, so every callback is
    pushed through ``dispatch`` to land on the Tk main thread.
    """

    _TK_TO_KB = {
        'control': 'ctrl', 'ctrl': 'ctrl',
        'shift': 'shift', 'alt': 'alt', 'win': 'windows',
        'super': 'windows', 'meta': 'windows',
        'up': 'up', 'down': 'down', 'left': 'left', 'right': 'right',
        'space': 'space', 'return': 'enter', 'enter': 'enter',
        'esc': 'esc', 'escape': 'esc',
    }

    def __init__(self, callbacks: Dict[str, Callable[[], None]],
                 dispatch: Optional[Callable[[Callable[[], None]], None]] = None) -> None:
        self.callbacks = callbacks
        # Inline dispatch is only safe for unit tests.
        self.dispatch: Callable[[Callable[[], None]], None] = (
            dispatch if dispatch is not None else (lambda fn: fn()))
        self.registered: Dict[str, str] = {}
        self.available = KEYBOARD_AVAILABLE
        if not self.available:
            logger.info("keyboard library unavailable - hotkeys disabled")

    @classmethod
    def tk_to_keyboard(cls, hotkey: str) -> str:
        parts = [p.strip().lower() for p in hotkey.replace('-', '+').split('+') if p.strip()]
        out = [cls._TK_TO_KB.get(p, p) for p in parts]
        return '+'.join(out)

    def _wrap_for_main_thread(self, name: str,
                              callback: Callable[[], None]) -> Callable[[], None]:
        def wrapper() -> None:
            try:
                self.dispatch(callback)
            except Exception as exc:
                logger.error(f"Hotkey '{name}' dispatch failed: {exc}")
        return wrapper

    def register(self, name: str, hotkey: str, callback: Callable[[], None]) -> bool:
        if not self.available:
            return False
        kb_str = self.tk_to_keyboard(hotkey)
        if not kb_str:
            logger.warning(f"Empty hotkey for '{name}', skipping")
            return False
        try:
            self.unregister(name)
            wrapped = self._wrap_for_main_thread(name, callback)
            _keyboard.add_hotkey(kb_str, wrapped, suppress=False)
            self.registered[name] = kb_str
            logger.info(f"Registered global hotkey {name}: {kb_str}")
            return True
        except Exception as exc:
            logger.error(f"Failed to register hotkey {name}={kb_str}: {exc}")
            return False

    def unregister(self, name: str) -> None:
        if name not in self.registered:
            return
        try:
            _keyboard.remove_hotkey(self.registered[name])
        except Exception as exc:
            logger.warning(f"Failed to unregister hotkey {name}: {exc}")
        finally:
            self.registered.pop(name, None)

    def register_all(self, hotkeys: Dict[str, str]) -> List[str]:
        """Register every known hotkey; returns the names that failed."""
        failed = []
        for name, hk in hotkeys.items():
            cb = self.callbacks.get(name)
            if cb is not None and not self.register(name, hk, cb):
                failed.append(name)
        return failed

    def stop(self) -> None:
        for name in list(self.registered):
            self.unregister(name)
        if self.available:
            try:
                _keyboard.unhook_all()
            except Exception:
                pass


# --- settings ---------------------------------------------------------------
def school_policy():
    values = {}
    if winreg:
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, r"SOFTWARE\Policies\EaseView") as key:
                    for name in ("DefaultColour", "DefaultOpacity", "DefaultEnabled",
                                 "DefaultDensity", "ManagedUpdates"):
                        try:
                            values[name] = winreg.QueryValueEx(key, name)[0]
                        except OSError:
                            pass
            except OSError:
                pass
    return values


def school_defaults(policy):
    defaults = {}
    colour = policy.get("DefaultColour")
    if isinstance(colour, str) and re.fullmatch("#[a-fA-F0-9]{6}", colour):
        defaults["custom_color"] = colour
    for name, key, low, high in (("DefaultOpacity", "opacity", 10, 60),
                                  ("DefaultDensity", "density", 50, 150)):
        value = policy.get(name)
        if type(value) is int and low <= value <= high:
            defaults[key] = value / 100
    if policy.get("DefaultEnabled") == 1:
        defaults["overlay_enabled"] = True
        defaults.setdefault("custom_color", "#FFF8E1")
    return defaults


def managed_updates(policy):
    if policy.get("ManagedUpdates") in (0, 1):
        return bool(policy["ManagedUpdates"])
    return os.path.isfile(os.path.join(_exe_dir(), "machine.install"))


class SettingsManager:
    """JSON settings on disk, with validation, versioning and atomic save."""

    DEFAULT_SETTINGS: Dict[str, Any] = {
        'version': SETTINGS_VERSION,
        'preset_name': None,
        'custom_color': None,
        'displays': {},
        'opacity': 0.3,
        'density': 1.0,
        'overlay_enabled': False,
        'recent_colors': [],
        'window_geometry': {
            'x': None, 'y': None,
            'width': WINDOW['width'],
            'height': WINDOW['height'],
        },
        'hotkeys': {
            'toggle':            'ctrl+shift+o',
            'increase_opacity':  'ctrl+shift+up',
            'decrease_opacity':  'ctrl+shift+down',
            'increase_density':  'ctrl+shift+right',
            'decrease_density':  'ctrl+shift+left',
        },
        'auto_startup': False,
        'start_minimized': False,
        'minimize_to_tray': True,
        'close_to_tray': True,
        'enable_notifications': True,
        'enable_fade': True,
        # System-wide hotkeys need admin and the 'keyboard' package;
        # in-window shortcuts always work, so this stays opt-in.
        'enable_global_hotkeys': False,
        'check_updates_on_startup': True,
        'include_prereleases': False,
        'skipped_version': '',
        'theme': 'system',  # 'system' | 'light' | 'dark'
        'schedule': {
            'enabled': False,
            'mode': 'fixed',          # 'fixed' | 'sunset'
            'start_time': '09:00',
            'end_time': '17:00',
            'location': {
                'latitude': 55.9533,
                'longitude': -3.1883,
                'timezone': 'Europe/London',
            },
        },
        'accessibility': {
            'high_contrast': False,
            'font_scale': 1.0,
        },
        'current_profile': None,
    }

    def __init__(self, settings_file: str = SETTINGS_FILE) -> None:
        self.settings_file = settings_file
        self.defaults = {**self.DEFAULT_SETTINGS, **school_defaults(school_policy())}
        self.settings: Dict[str, Any] = self._deep_copy(self.defaults)
        self._save_pending = False
        self._lock = threading.RLock()
        self.load()

    @staticmethod
    def _deep_copy(d: Dict[str, Any]) -> Dict[str, Any]:
        return json.loads(json.dumps(d))

    def load(self) -> None:
        try:
            if not os.path.exists(self.settings_file):
                logger.info("No settings file, using defaults")
                return
            with open(self.settings_file, 'r', encoding='utf-8') as fh:
                loaded = json.load(fh)
            if not isinstance(loaded, dict):
                raise json.JSONDecodeError("top level is not an object", "", 0)
            file_version = loaded.get('version', 1)
            if not isinstance(file_version, int):
                file_version = 1
            if file_version < SETTINGS_VERSION:
                loaded = self._migrate(loaded, file_version)
            self._validate_and_apply(loaded)
            logger.info(f"Settings loaded (file v{file_version})")
        except json.JSONDecodeError as exc:
            logger.error(f"Corrupt settings file: {exc}")
            self._backup_and_reset()
        except Exception as exc:
            logger.error(f"Failed to load settings: {exc}")

    def _migrate(self, settings: Dict[str, Any], from_version: int) -> Dict[str, Any]:
        out = self._deep_copy(self.defaults)
        for k, v in settings.items():
            out[k] = v
        sch = settings.get('schedule') or {}
        if sch.get('use_sunset'):
            out.setdefault('schedule', {}).update({'mode': 'sunset'})
        if 'last_color' in settings and not settings.get('custom_color'):
            out['custom_color'] = settings['last_color']
        hk = out.get('hotkeys') or {}
        out['hotkeys'] = {k: HotkeyManager.tk_to_keyboard(v) for k, v in hk.items()}
        out['version'] = SETTINGS_VERSION
        logger.info(f"Migrated settings v{from_version} -> v{SETTINGS_VERSION}")
        return out

    def _validate_and_apply(self, loaded: Dict[str, Any]) -> None:
        self.settings = self._deep_copy(self.defaults)

        def _f(key: str, lo: float, hi: float, default: float) -> float:
            v = loaded.get(key, default)
            try:
                return max(lo, min(hi, float(v)))
            except Exception:
                return default

        self.settings['opacity'] = _f('opacity', 0.1, 0.6, 0.3)
        self.settings['density'] = _f('density', 0.5, 1.5, 1.0)

        for key in ('preset_name', 'custom_color', 'current_profile', 'theme',
                    'skipped_version'):
            v = loaded.get(key)
            if v is None or isinstance(v, str):
                self.settings[key] = v
        if self.settings['theme'] not in ('system', 'light', 'dark'):
            self.settings['theme'] = 'system'

        cc = self.settings.get('custom_color')
        if isinstance(cc, str) and not re.match(r'^#[0-9A-Fa-f]{6}$', cc):
            self.settings['custom_color'] = None

        for bkey in ('overlay_enabled', 'auto_startup', 'start_minimized',
                     'minimize_to_tray', 'close_to_tray', 'enable_notifications',
                     'enable_fade', 'enable_global_hotkeys',
                     'check_updates_on_startup', 'include_prereleases'):
            self.settings[bkey] = bool(loaded.get(bkey, self.settings[bkey]))

        displays = loaded.get("displays")
        if isinstance(displays, dict):
            for device, choice in displays.items():
                if not isinstance(choice, dict) or not isinstance(device, str):
                    continue
                colour, strength = choice.get("colour"), choice.get("opacity")
                if (isinstance(colour, str) and re.fullmatch("#[a-fA-F0-9]{6}", colour)
                        and type(strength) in (float, int) and 0.1 <= strength <= 0.6):
                    self.settings["displays"][device] = dict(colour=colour, opacity=strength)

        rc = loaded.get('recent_colors', [])
        if isinstance(rc, list):
            self.settings['recent_colors'] = [
                c for c in rc[:10]
                if isinstance(c, str) and re.match(r'^#[0-9A-Fa-f]{6}$', c)
            ]

        geom = loaded.get('window_geometry') or {}
        if isinstance(geom, dict):
            try:
                self.settings['window_geometry'] = {
                    'x': geom.get('x') if isinstance(geom.get('x'), int) else None,
                    'y': geom.get('y') if isinstance(geom.get('y'), int) else None,
                    'width': max(WINDOW['min_width'], int(geom.get('width', WINDOW['width']))),
                    'height': max(WINDOW['min_height'], int(geom.get('height', WINDOW['height']))),
                }
            except Exception:
                pass

        hk = loaded.get('hotkeys') or {}
        if isinstance(hk, dict):
            cleaned = {}
            for k, v in hk.items():
                if isinstance(v, str) and v.strip():
                    cleaned[k] = HotkeyManager.tk_to_keyboard(v)
            if cleaned:
                self.settings['hotkeys'].update(cleaned)

        sch = loaded.get('schedule') or {}
        if isinstance(sch, dict):
            for k in ('enabled',):
                if k in sch:
                    self.settings['schedule'][k] = bool(sch[k])
            for k in ('mode', 'start_time', 'end_time'):
                v = sch.get(k)
                if isinstance(v, str):
                    self.settings['schedule'][k] = v
            loc = sch.get('location') or {}
            if isinstance(loc, dict):
                cur = self.settings['schedule']['location']
                try:
                    lat = float(loc.get('latitude', cur['latitude']))
                    lon = float(loc.get('longitude', cur['longitude']))
                    if -90 <= lat <= 90 and -180 <= lon <= 180:
                        cur['latitude'], cur['longitude'] = lat, lon
                except (TypeError, ValueError):
                    pass
                if isinstance(loc.get('timezone'), str):
                    cur['timezone'] = loc['timezone']
            if self.settings['schedule']['mode'] not in ('fixed', 'sunset'):
                self.settings['schedule']['mode'] = 'fixed'

        acc = loaded.get('accessibility') or {}
        if isinstance(acc, dict):
            try:
                font_scale = max(0.8, min(2.0, float(acc.get('font_scale', 1.0))))
            except (TypeError, ValueError):
                font_scale = 1.0
            self.settings['accessibility'] = {
                'high_contrast': bool(acc.get('high_contrast', False)),
                'font_scale': font_scale,
            }

    def _backup_and_reset(self) -> None:
        try:
            backup = self.settings_file + f'.corrupt.{int(time.time())}.bak'
            if os.path.exists(self.settings_file):
                shutil.move(self.settings_file, backup)
                logger.warning(f"Backed up corrupt settings to {backup}")
        except Exception as exc:
            logger.error(f"Failed to backup corrupt settings: {exc}")
        self.settings = self._deep_copy(self.defaults)

    def save(self) -> None:
        with self._lock:
            try:
                tmp = self.settings_file + '.tmp'
                with open(tmp, 'w', encoding='utf-8') as fh:
                    json.dump(self.settings, fh, indent=2)
                    fh.flush()
                    try:
                        os.fsync(fh.fileno())
                    except Exception:
                        pass
                os.replace(tmp, self.settings_file)
                self._save_pending = False
            except Exception as exc:
                logger.error(f"Failed to save settings: {exc}")

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self.settings.get(key, default)

    def set(self, key: str, value: Any, save_immediately: bool = True) -> None:
        with self._lock:
            self.settings[key] = value
            self._save_pending = True
        if save_immediately:
            self.save()

    def save_pending(self) -> None:
        if self._save_pending:
            self.save()

    def export_settings(self, filepath: str) -> bool:
        try:
            with open(filepath, 'w', encoding='utf-8') as fh:
                json.dump(self.settings, fh, indent=2)
            return True
        except Exception as exc:
            logger.error(f"Export settings failed: {exc}")
            return False

    def import_settings(self, filepath: str) -> bool:
        try:
            with open(filepath, 'r', encoding='utf-8') as fh:
                loaded = json.load(fh)
            self._validate_and_apply(loaded)
            self.save()
            return True
        except Exception as exc:
            logger.error(f"Import settings failed: {exc}")
            return False

    # A profile is a "look" (e.g. Reading, Evening). Startup, hotkeys,
    # schedule and window position are machine settings and stay put.
    PROFILE_KEYS = ('preset_name', 'custom_color', 'opacity', 'density')

    @staticmethod
    def valid_profile_name(name: str) -> bool:
        return bool(name) and bool(re.match(r'^[\w\- ]+$', name)) \
            and name.strip() == name and len(name) <= 64

    def save_profile(self, name: str, data: Optional[Dict[str, Any]] = None) -> bool:
        if not self.valid_profile_name(name):
            logger.error(f"Refusing invalid profile name: {name!r}")
            return False
        try:
            source = data if data is not None else self.settings
            payload = {k: source.get(k) for k in self.PROFILE_KEYS}
            payload['version'] = SETTINGS_VERSION
            path = os.path.join(PROFILES_DIR, f"{name}.json")
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(payload, fh, indent=2)
            return True
        except Exception as exc:
            logger.error(f"Save profile failed: {exc}")
            return False

    def load_profile(self, name: str) -> bool:
        if not self.valid_profile_name(name):
            return False
        try:
            path = os.path.join(PROFILES_DIR, f"{name}.json")
            if not os.path.exists(path):
                return False
            with open(path, 'r', encoding='utf-8') as fh:
                loaded = json.load(fh)
            if not isinstance(loaded, dict):
                return False
            # Validate through a scratch manager so only the look is copied
            # across; older full-settings profiles load the same way.
            scratch = SettingsManager.__new__(SettingsManager)
            scratch.defaults = self.DEFAULT_SETTINGS
            scratch._validate_and_apply(loaded)
            with self._lock:
                for k in self.PROFILE_KEYS:
                    self.settings[k] = scratch.settings[k]
                self.settings['current_profile'] = name
            self.save()
            return True
        except Exception as exc:
            logger.error(f"Load profile failed: {exc}")
            return False

    def list_profiles(self) -> List[str]:
        try:
            if not os.path.isdir(PROFILES_DIR):
                return []
            return sorted(
                f[:-5] for f in os.listdir(PROFILES_DIR) if f.endswith('.json')
            )
        except Exception as exc:
            logger.error(f"List profiles failed: {exc}")
            return []

    def delete_profile(self, name: str) -> bool:
        if not self.valid_profile_name(name):
            return False
        try:
            path = os.path.join(PROFILES_DIR, f"{name}.json")
            if os.path.exists(path):
                os.remove(path)
                return True
            return False
        except Exception as exc:
            logger.error(f"Delete profile failed: {exc}")
            return False


# --- overlay ----------------------------------------------------------------
class OverlayManager:
    """One click-through Toplevel per monitor, refreshed on hot-plug."""

    GWL_EXSTYLE = -20
    WS_EX_LAYERED = 0x00080000
    WS_EX_TRANSPARENT = 0x00000020
    WS_EX_TOOLWINDOW = 0x00000080
    WS_EX_NOACTIVATE = 0x08000000

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.displays = {}
        self.overlay_windows: List[tk.Toplevel] = []
        self.is_active = False
        self.current_color: Optional[str] = None
        self.current_opacity: float = 0.3
        self.current_density: float = 1.0
        self.enable_fade: bool = True
        self._monitor_thread: Optional[threading.Thread] = None
        self._monitor_running = False
        self._last_monitor_signature: Optional[Tuple] = None
        self._fade_after_id: Optional[str] = None
        self._lock = threading.RLock()
        # How the monitor-watch thread hands work to the Tk thread. The app
        # swaps in its own queue-based dispatcher.
        self.dispatch: Callable[[Callable[[], None]], None] = \
            lambda fn: self.root.after(0, fn)

    @staticmethod
    def device(m):
        return m.get("device") or f"{m['x']},{m['y']}"

    def _strength(self, window):
        return self.displays.get(window.display_key, {}).get("opacity", self.current_opacity)

    def _tint(self, window):
        colour = self.displays.get(window.display_key, {}).get("colour", self.current_color)
        return self._apply_density(colour, self.current_density)

    @staticmethod
    def _signature(monitors: List[Dict[str, int]]) -> Tuple:
        return tuple((OverlayManager.device(m), m['x'], m['y'], m['width'], m['height']) for m in monitors)

    @staticmethod
    def _apply_density(hex_color: str, density: float) -> str:
        try:
            hc = hex_color.lstrip('#')
            r, g, b = int(hc[0:2], 16), int(hc[2:4], 16), int(hc[4:6], 16)
            if density < 1.0:
                f = density
                r = int(r * f + 255 * (1 - f))
                g = int(g * f + 255 * (1 - f))
                b = int(b * f + 255 * (1 - f))
            else:
                f = (density - 1.0) * 2
                grey = (r + g + b) // 3
                r = int(r + (r - grey) * f)
                g = int(g + (g - grey) * f)
                b = int(b + (b - grey) * f)
            r = max(0, min(255, r))
            g = max(0, min(255, g))
            b = max(0, min(255, b))
            return f'#{r:02x}{g:02x}{b:02x}'
        except Exception:
            return hex_color

    def create(self, color: str, opacity: float, density: float = 1.0) -> bool:
        with self._lock:
            self.current_color = color
            self.current_opacity = opacity
            self.current_density = density
            # Sweep any tagged Toplevels that escaped our list, then drop
            # the ones we know about. Belt and braces.
            self._purge_orphan_overlays()
            self._destroy_internal()
            monitors = MonitorDetector.get_monitors()
            if not monitors:
                logger.error("No monitors detected")
                return False
            self._last_monitor_signature = self._signature(monitors)
            created = 0
            for m in monitors:
                try:
                    o = tk.Toplevel(self.root)
                    setattr(o, '_easeview_overlay', True)
                    # +1 px covers seams between monitors at mismatched DPI.
                    o.geometry(f"{m['width']+1}x{m['height']+1}+{m['x']}+{m['y']}")
                    o.overrideredirect(True)
                    o.attributes('-topmost', True)
                    o.display_key = self.device(m)
                    o.attributes('-alpha', self._strength(o))
                    o.configure(bg=self._tint(o))
                    o.update_idletasks()
                    if not self._make_click_through(o):
                        logger.warning(f"Click-through failed for monitor {m['x']},{m['y']}")
                    self.overlay_windows.append(o)
                    created += 1
                except Exception as exc:
                    logger.error(f"Overlay create failed for monitor {m}: {exc}")
            if created == 0:
                logger.error("No overlay windows created")
                return False
            self.is_active = True
            logger.info(f"Overlay created across {created} monitor(s), color={color}")
            self._start_monitor_thread()
            return True

    def _purge_orphan_overlays(self) -> None:
        try:
            known = set(id(w) for w in self.overlay_windows)
            for child in self.root.winfo_children():
                if getattr(child, '_easeview_overlay', False) and id(child) not in known:
                    try:
                        logger.warning("Purging orphan overlay window")
                        child.destroy()
                    except Exception:
                        pass
        except Exception as exc:
            logger.warning(f"Orphan sweep failed: {exc}")

    def _make_click_through(self, win: tk.Toplevel) -> bool:
        try:
            hwnd = win.winfo_id()
            user32 = _win_dll("user32")
            user32.GetParent.argtypes = [ctypes.c_void_p]
            user32.GetParent.restype = ctypes.c_void_p
            user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
            user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
            user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                                  ctypes.c_ssize_t]
            user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
            parent = user32.GetParent(hwnd)
            target = parent if parent else hwnd
            style = user32.GetWindowLongPtrW(target, self.GWL_EXSTYLE)
            new = style | self.WS_EX_LAYERED | self.WS_EX_TRANSPARENT \
                       | self.WS_EX_TOOLWINDOW | self.WS_EX_NOACTIVATE
            ctypes.set_last_error(0)
            prev = user32.SetWindowLongPtrW(target, self.GWL_EXSTYLE, new)
            # A zero return only means failure if an error code was set too.
            err = ctypes.get_last_error()
            if prev == 0 and err != 0:
                logger.error(f"SetWindowLongPtrW error {err}")
                return False
            return True
        except Exception as exc:
            logger.error(f"Click-through setup failed: {exc}")
            return False

    def recolour(self, color: str, opacity: float, density: float) -> bool:
        """Change colour in place (no flicker). False if there's nothing to change."""
        with self._lock:
            if not self.overlay_windows:
                return False
            self.current_color = color
            self.current_opacity = opacity
            self.current_density = density
            for w in self.overlay_windows:
                try:
                    w.configure(bg=self._tint(w))
                    if self.is_active:
                        w.attributes('-alpha', self._strength(w))
                except Exception:
                    return False
            return True

    def update_opacity(self, opacity: float) -> None:
        with self._lock:
            self.current_opacity = opacity
            for w in self.overlay_windows:
                try:
                    w.attributes('-alpha', self._strength(w))
                except Exception:
                    pass

    def update_density(self, density: float) -> None:
        with self._lock:
            self.current_density = density
            if not self.current_color:
                return
            for w in self.overlay_windows:
                try:
                    w.configure(bg=self._tint(w))
                except Exception:
                    pass

    def show(self, use_fade: Optional[bool] = None) -> None:
        if not self.overlay_windows:
            return
        if (self.current_color and self._signature(MonitorDetector.get_monitors())
                != self._last_monitor_signature):
            self.create(self.current_color, self.current_opacity, self.current_density)
            return
        if use_fade is None:
            use_fade = self.enable_fade
        if use_fade:
            self._animate_fade(hide_at_end=False)
        else:
            self._cancel_fade()
            for w in self.overlay_windows:
                try:
                    w.deiconify()
                    w.attributes('-alpha', self._strength(w))
                except Exception:
                    pass
            self.is_active = True

    def hide(self, use_fade: Optional[bool] = None) -> None:
        if not self.overlay_windows:
            return
        if use_fade is None:
            use_fade = self.enable_fade
        if use_fade and self.is_active:
            self._animate_fade(hide_at_end=True)
        else:
            self._cancel_fade()
            for w in self.overlay_windows:
                try:
                    w.withdraw()
                except Exception:
                    pass
            self.is_active = False

    def _cancel_fade(self) -> None:
        if self._fade_after_id:
            try:
                self.root.after_cancel(self._fade_after_id)
            except Exception:
                pass
            self._fade_after_id = None

    def _animate_fade(self, hide_at_end: bool,
                      duration: float = 0.25) -> None:
        self._cancel_fade()
        # Toggles and the tray need the requested state during the animation.
        self.is_active = not hide_at_end
        steps = max(1, int(duration * 30))
        starts = {}
        for w in self.overlay_windows:
            try:
                starts[w] = float(w.attributes('-alpha')) if w.winfo_viewable() else 0.0
            except (tk.TclError, TypeError, ValueError):
                starts[w] = 0.0

        def step(i: int = 0) -> None:
            for w, start in starts.items():
                try:
                    if i == 0 and not hide_at_end:
                        w.deiconify()
                    end = 0.0 if hide_at_end else self._strength(w)
                    w.attributes('-alpha', start + (end - start) * (i + 1) / steps)
                except tk.TclError:
                    pass
            if i + 1 >= steps:
                if hide_at_end:
                    for w in self.overlay_windows:
                        try:
                            w.withdraw()
                        except Exception:
                            pass
                    self.is_active = False
                else:
                    for w in self.overlay_windows:
                        try:
                            w.attributes('-alpha', self._strength(w))
                        except Exception:
                            pass
                    self.is_active = True
                self._fade_after_id = None
                return
            self._fade_after_id = self.root.after(33,
                                                  lambda: step(i + 1))

        step()

    def toggle(self) -> bool:
        if self.is_active:
            self.hide()
        elif self.overlay_windows:
            self.show()
        return self.is_active

    def _start_monitor_thread(self) -> None:
        if self._monitor_running:
            return
        self._monitor_running = True

        def loop() -> None:
            while self._monitor_running:
                try:
                    monitors = MonitorDetector.get_monitors()
                    sig = self._signature(monitors)
                    if sig != self._last_monitor_signature and self.is_active and self.current_color:
                        self._last_monitor_signature = sig
                        logger.info("Monitor layout changed, rebuilding overlays")
                        self.dispatch(self._rebuild_for_current)
                    if self.is_active and self.overlay_windows:
                        self.dispatch(self._reassert_topmost)
                except Exception as exc:
                    logger.warning(f"Monitor loop: {exc}")
                for _ in range(20):
                    if not self._monitor_running:
                        return
                    time.sleep(0.1)

        self._monitor_thread = threading.Thread(target=loop, daemon=True,
                                                 name="EaseViewMonitorWatch")
        self._monitor_thread.start()

    def _reassert_topmost(self) -> None:
        for w in self.overlay_windows:
            try:
                w.attributes('-topmost', True)
            except Exception:
                pass

    def _rebuild_for_current(self) -> None:
        if not (self.is_active and self.current_color):
            return
        self.create(self.current_color, self.current_opacity, self.current_density)

    def _stop_monitor_thread(self) -> None:
        self._monitor_running = False
        t = self._monitor_thread
        if t and t.is_alive():
            t.join(timeout=2.0)
        self._monitor_thread = None

    def _destroy_internal(self) -> None:
        self._cancel_fade()
        for w in self.overlay_windows:
            try:
                w.destroy()
            except Exception:
                pass
        self.overlay_windows = []

    def destroy(self) -> None:
        self._stop_monitor_thread()
        with self._lock:
            self._destroy_internal()
            self.is_active = False


# --- schedule ---------------------------------------------------------------
class ScheduleManager:
    """Enable/disable overlay on a fixed time range or sunset-to-sunrise."""

    def __init__(self, app: "EaseViewApp") -> None:
        self.app = app
        self._thread: Optional[threading.Thread] = None
        self._running = False

    @staticmethod
    def _in_range(now: dt_time, start: dt_time, end: dt_time) -> bool:
        if start == end:
            return False
        if start < end:
            return start <= now <= end
        return now >= start or now <= end  # overnight

    def _resolve_range(self) -> Optional[Tuple[dt_time, dt_time]]:
        sch = self.app.settings.get('schedule', {})
        mode = sch.get('mode', 'fixed')
        if mode == 'sunset' and ASTRAL_AVAILABLE:
            try:
                loc = sch['location']
                info = LocationInfo("EaseView", "EaseView",
                                    loc.get('timezone', 'UTC'),
                                    loc.get('latitude', 0.0),
                                    loc.get('longitude', 0.0))
                today = sun(info.observer, date=datetime.now().date())
                # astral returns UTC; convert to the PC's local clock (BST
                # in summer) so it matches datetime.now() below.
                return (today['sunset'].astimezone().time(),
                        today['sunrise'].astimezone().time())
            except Exception as exc:
                logger.warning(f"Astral sunset calc failed: {exc}")
                return None
        try:
            return (dt_time.fromisoformat(sch.get('start_time', '09:00')),
                    dt_time.fromisoformat(sch.get('end_time', '17:00')))
        except Exception:
            return None

    def start(self) -> None:
        self.stop()
        if not self.app.settings.get('schedule', {}).get('enabled', False):
            return
        self._running = True

        def loop() -> None:
            # Act only when we cross a boundary, so a manual toggle inside
            # the window isn't undone 30 seconds later.
            last_in_range: Optional[bool] = None
            while self._running:
                try:
                    rng = self._resolve_range()
                    if rng:
                        start, end = rng
                        in_range = self._in_range(datetime.now().time(), start, end)
                        if in_range != last_in_range:
                            last_in_range = in_range
                            self.app.call_in_main(
                                lambda on=in_range: self.app.apply_schedule_state(on))
                except Exception as exc:
                    logger.error(f"Schedule loop error: {exc}")
                # 30s tick, but check stop flag often
                for _ in range(60):
                    if not self._running:
                        return
                    time.sleep(0.5)

        self._thread = threading.Thread(target=loop, daemon=True,
                                         name="EaseViewSchedule")
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        t = self._thread
        if t and t.is_alive():
            t.join(timeout=2.0)
        self._thread = None


# --- system tray ------------------------------------------------------------
class TrayManager:
    """System tray icon. Icon and menu refresh as state changes."""

    def __init__(self, app: "EaseViewApp") -> None:
        self.app = app
        self.icon: Any = None
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self.available = PYSTRAY_AVAILABLE
        if not self.available:
            logger.info("pystray unavailable - tray icon disabled")

    def _resource_path(self, rel: str) -> str:
        base = getattr(sys, '_MEIPASS', _exe_dir())
        return os.path.join(base, rel)

    def _build_image(self, color: Optional[str],
                     overlay_active: bool = True) -> Optional[Any]:
        if not self.available:
            return None
        try:
            png = self._resource_path('tray_icon.png')
            if color is None and os.path.exists(png):
                return Image.open(png).convert('RGBA')
            base = color or LIGHT_COLOURS['accent']
            img = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
            draw = ImageDraw.Draw(img)
            draw.ellipse([4, 4, 60, 60], fill=base, outline='white', width=3)
            if not overlay_active:
                # White pip in the centre = overlay off
                draw.ellipse([24, 24, 40, 40], fill='white',
                             outline=(64, 64, 64, 255), width=1)
            return img
        except Exception as exc:
            logger.warning(f"Tray icon image build failed: {exc}")
            return None

    def _action(self, fn: Callable[[], None]) -> Callable[[Any, Any], None]:
        # pystray calls menu actions on its own thread; Tk must only be
        # touched from the main thread.
        return lambda _icon, _item: self.app.call_in_main(fn)

    def _build_menu(self) -> Any:
        items: List[Any] = []

        items.append(pystray.MenuItem(self._state_line(), None, enabled=False))
        items.append(pystray.Menu.SEPARATOR)

        items.append(pystray.MenuItem(
            "Resume overlay" if self.app._pause_after_id else "Show / Hide overlay",
            self._action(self.app.toggle_overlay),
            default=True))

        pause_items = [
            pystray.MenuItem(label, self._action(lambda s=secs: self.app.pause_overlay(s)))
            for label, secs in (("10 seconds", 10), ("30 seconds", 30),
                                ("1 minute", 60), ("5 minutes", 300))
        ]
        items.append(pystray.MenuItem(
            "Pause overlay", pystray.Menu(*pause_items),
            enabled=self.app.overlay.is_active))

        try:
            colour_items = []
            for name, data in self.app.PRESETS.items():
                colour_items.append(pystray.MenuItem(
                    name,
                    self._action(lambda n=name, c=data['color']:
                                 self.app.select_preset(n, c)),
                    checked=lambda _it, n=name: self.app.active_preset == n,
                    radio=True))
            items.append(pystray.MenuItem("Quick colour",
                                          pystray.Menu(*colour_items)))
        except Exception as exc:
            logger.warning(f"Building colour submenu failed: {exc}")

        try:
            profiles = self.app.settings.list_profiles()
            if profiles:
                pitems = [
                    pystray.MenuItem(
                        p, self._action(lambda name=p:
                                        self.app.load_profile_by_name(name, quiet=True)),
                        checked=lambda _it, name=p:
                            self.app.settings.get('current_profile') == name,
                        radio=True)
                    for p in profiles
                ]
                items.append(pystray.MenuItem("Profiles", pystray.Menu(*pitems)))
        except Exception:
            pass

        items.append(pystray.Menu.SEPARATOR)
        items.append(pystray.MenuItem("Open EaseView...",
                                       self._action(self.app.show_window)))
        items.append(pystray.MenuItem(
            "Check for updates...",
            self._action(lambda: self.app.check_updates_async(manual=True))))
        items.append(pystray.Menu.SEPARATOR)
        items.append(pystray.MenuItem("Exit EaseView",
                                       self._action(self.app.quit_app)))
        return pystray.Menu(*items)

    def _state_line(self) -> str:
        try:
            if self.app._pause_after_id:
                return "EaseView - Paused"
            active = self.app.overlay.is_active
            label = self.app.active_preset
            if not label and self.app.custom_color:
                label = self.app.custom_color
            if active and label:
                return f"EaseView - ON  ({label})"
            if active:
                return "EaseView - ON"
            return "EaseView - OFF"
        except Exception:
            return "EaseView"

    def create(self, color: Optional[str] = None) -> None:
        if not self.available:
            return
        with self._lock:
            if self.icon is not None:
                # Just refresh the icon image + menu
                self.update_color(color)
                return
            try:
                image = self._build_image(color)
                menu = self._build_menu()
                self.icon = pystray.Icon("easeview", image, "EaseView", menu)
                self._thread = threading.Thread(target=self._run_safe, daemon=True,
                                                 name="EaseViewTray")
                self._thread.start()
                logger.info("Tray icon created")
            except Exception as exc:
                logger.error(f"Failed to create tray icon: {exc}")
                self.icon = None

    def _run_safe(self) -> None:
        try:
            self.icon.run()
        except Exception as exc:
            logger.error(f"Tray icon run() error: {exc}")

    def update_color(self, color: Optional[str]) -> None:
        if not self.available or self.icon is None:
            return
        try:
            active = bool(getattr(self.app.overlay, 'is_active', False))
            self.icon.icon = self._build_image(color, overlay_active=active)
            label = self.app.active_preset or (color or '')
            self.icon.title = f"EaseView - {'ON' if active else 'OFF'}" + (
                f" - {label}" if label else "")
        except Exception as exc:
            logger.warning(f"Failed to update tray icon colour: {exc}")

    def notify(self, message: str) -> None:
        if self.icon is None or not getattr(self.icon, 'HAS_NOTIFICATION', False):
            return
        try:
            self.icon.notify(message, "EaseView")
        except Exception as exc:
            logger.warning(f"Tray notification failed: {exc}")

    def rebuild_menu(self) -> None:
        if not self.available or self.icon is None:
            return
        try:
            self.icon.menu = self._build_menu()
            self.icon.update_menu()
        except Exception as exc:
            logger.warning(f"Failed to rebuild tray menu: {exc}")

    def stop(self) -> None:
        if self.icon is None:
            return
        try:
            self.icon.visible = False
            self.icon.stop()
        except Exception as exc:
            logger.warning(f"Tray stop error: {exc}")
        self.icon = None


# --- widgets ----------------------------------------------------------------
class AccessibleButton(tk.Frame):
    """Full-width clickable row with an active state."""

    def __init__(self, parent: tk.Widget, colours: Dict[str, str], fonts: Dict[str, tuple],
                 text: str, colour_hex: str, command: Callable[[], None],
                 is_active: bool = False) -> None:
        super().__init__(parent, bg=colours['surface'], cursor="hand2")
        self.colours = colours
        self.command = command
        self._is_active = is_active

        self.configure(takefocus=True, highlightthickness=2,
                       highlightcolor=colours['focus'],
                       highlightbackground=colours['border'])

        self.active_indicator = tk.Frame(self,
            bg=colours['accent'] if is_active else colours['surface'],
            width=SPACING['active_indicator_width'])
        self.active_indicator.pack(side=tk.LEFT, fill=tk.Y)
        self.active_indicator.pack_propagate(False)

        self.indicator = tk.Frame(self, bg=colour_hex,
                                  width=SPACING['colour_indicator_width'])
        self.indicator.pack(side=tk.LEFT, fill=tk.Y)
        self.indicator.pack_propagate(False)

        self.label = tk.Label(self, text=text, font=fonts['button'],
                              bg=colours['surface'], fg=colours['text_primary'],
                              anchor='w',
                              padx=SPACING['button_padding_x'],
                              pady=SPACING['button_padding_y'])
        self.label.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        for w in (self, self.active_indicator, self.indicator, self.label):
            w.bind("<Button-1>", self._on_click)
            w.bind("<Enter>", self._on_enter)
            w.bind("<Leave>", self._on_leave)
        self.bind("<Return>", self._on_click)
        self.bind("<space>", self._on_click)
        self.bind("<FocusIn>",
                  lambda _e: self.configure(highlightbackground=colours['focus']))
        self.bind("<FocusOut>",
                  lambda _e: self.configure(highlightbackground=colours['border']))
        if is_active:
            self._apply_active()

    def set_active(self, active: bool) -> None:
        self._is_active = active
        if active: self._apply_active()
        else:      self._apply_inactive()

    def _apply_active(self) -> None:
        self.active_indicator.configure(bg=self.colours['accent'])
        self.configure(bg=self.colours['surface_active'])
        self.label.configure(bg=self.colours['surface_active'])

    def _apply_inactive(self) -> None:
        self.active_indicator.configure(bg=self.colours['surface'])
        self.configure(bg=self.colours['surface'])
        self.label.configure(bg=self.colours['surface'])

    def _on_click(self, _e=None):
        if self.command:
            try:
                self.command()
            except Exception as exc:
                logger.error(f"Button command error: {exc}")

    def _on_enter(self, _e=None):
        if not self._is_active:
            self.configure(bg=self.colours['surface_hover'])
            self.label.configure(bg=self.colours['surface_hover'])

    def _on_leave(self, _e=None):
        if self._is_active:
            self._apply_active()
        else:
            self.configure(bg=self.colours['surface'])
            self.label.configure(bg=self.colours['surface'])


class CustomColourButton(AccessibleButton):
    """Custom colour picker row."""

    def __init__(self, parent: tk.Widget, colours: Dict[str, str],
                 fonts: Dict[str, tuple], command: Callable[[], None],
                 is_active: bool = False, color: Optional[str] = None) -> None:
        super().__init__(parent, colours, fonts,
                         text="Choose custom colour",
                         colour_hex=(color or colours['background']),
                         command=command, is_active=is_active)
        self.plus = tk.Label(self.indicator, text="+",
                             font=('Segoe UI', 14, 'normal'),
                             bg=(color or colours['background']),
                             fg=colours['text_secondary'])
        self.plus.bind("<Button-1>", self._on_click)
        self.plus.place(relx=0.5, rely=0.5, anchor='center')
        if color:
            self.indicator.configure(bg=color)
            self.plus.configure(bg=color)

    def set_active(self, active: bool, color: Optional[str] = None) -> None:  # type: ignore[override]
        super().set_active(active)
        if color:
            self.indicator.configure(bg=color)
            self.plus.configure(bg=color)
        else:
            self.indicator.configure(bg=self.colours['background'])
            self.plus.configure(bg=self.colours['background'])


class ToggleButton(tk.Frame):
    """Big on/off bar at the top of the window."""

    def __init__(self, parent: tk.Widget, colours: Dict[str, str], fonts: Dict[str, tuple],
                 text_on: str, text_off: str, command: Callable[[], None],
                 is_on: bool = False) -> None:
        super().__init__(parent, bg=colours['surface'], cursor="hand2")
        self.colours = colours
        self.text_on = text_on
        self.text_off = text_off
        self.command = command
        self._is_on = is_on

        self.configure(takefocus=True, highlightthickness=2,
                       highlightcolor=colours['focus'],
                       highlightbackground=colours['border'])

        self.status = tk.Frame(self,
            bg=colours['success'] if is_on else colours['inactive'],
            width=8)
        self.status.pack(side=tk.LEFT, fill=tk.Y)
        self.status.pack_propagate(False)

        self.label = tk.Label(self, text=text_on if is_on else text_off,
                              font=fonts['button'],
                              bg=colours['surface'], fg=colours['text_primary'],
                              anchor='w',
                              padx=SPACING['button_padding_x'],
                              pady=SPACING['button_padding_y'])
        self.label.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        for w in (self, self.status, self.label):
            w.bind("<Button-1>", self._on_click)
            w.bind("<Enter>", lambda _e: (self.configure(bg=colours['surface_hover']),
                                          self.label.configure(bg=colours['surface_hover'])))
            w.bind("<Leave>", lambda _e: (self.configure(bg=colours['surface']),
                                          self.label.configure(bg=colours['surface'])))
        self.bind("<Return>", self._on_click)
        self.bind("<space>", self._on_click)

    def set_state(self, is_on: bool) -> None:
        self._is_on = is_on
        self.status.configure(
            bg=self.colours['success'] if is_on else self.colours['inactive'])
        self.label.configure(text=self.text_on if is_on else self.text_off)
        if hasattr(self, "on_change"):
            self.on_change()

    def _on_click(self, _e=None):
        if self.command:
            try:
                self.command()
            except Exception as exc:
                logger.error(f"Toggle command error: {exc}")


class Tooltip:
    """Hover tooltip on any widget."""

    def __init__(self, widget: tk.Widget, text: str,
                 delay_ms: int = 450) -> None:
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self._tip: Optional[tk.Toplevel] = None
        self._after_id: Optional[str] = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide,     add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _e=None) -> None:
        self._cancel()
        self._after_id = self.widget.after(self.delay_ms, self._show)

    def _cancel(self) -> None:
        if self._after_id:
            try:
                self.widget.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

    def _show(self) -> None:
        if self._tip or not self.text:
            return
        try:
            x = self.widget.winfo_rootx() + 20
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
            t = tk.Toplevel(self.widget)
            t.wm_overrideredirect(True)
            t.wm_geometry(f"+{x}+{y}")
            tk.Label(t, text=self.text, justify='left',
                     bg="#FFFFE0", fg="#15203A",
                     relief='solid', borderwidth=1,
                     font=('Segoe UI', 8, 'normal'),
                     padx=6, pady=3).pack()
            self._tip = t
        except Exception:
            self._tip = None

    def _hide(self, _e=None) -> None:
        self._cancel()
        if self._tip:
            try:
                self._tip.destroy()
            except Exception:
                pass
            self._tip = None


class UpdateBanner(tk.Frame):
    """Yellow banner that appears when a newer release is available."""

    def __init__(self, parent: tk.Widget, colours: Dict[str, str], fonts: Dict[str, tuple]):
        super().__init__(parent, bg=colours['banner_bg'])
        self.colours = colours
        self.fonts = fonts
        self._version: str = ''
        self._url: str = ''
        self.label = tk.Label(self, text='', anchor='w',
                              font=fonts['body'],
                              bg=colours['banner_bg'], fg=colours['banner_fg'])
        self.label.pack(side=tk.LEFT, padx=12, pady=8, fill=tk.X, expand=True)
        btn_open = tk.Button(self, text="Download", relief=tk.FLAT,
                             bg=colours['accent'], fg=colours['accent_text'],
                             activebackground=colours['accent_hover'],
                             activeforeground=colours['accent_text'],
                             cursor='hand2', command=self._open)
        btn_open.pack(side=tk.RIGHT, padx=(4, 8), pady=6)
        btn_skip = tk.Button(self, text="Skip", relief=tk.FLAT,
                             bg=colours['banner_bg'], fg=colours['banner_fg'],
                             cursor='hand2', command=self._skip)
        btn_skip.pack(side=tk.RIGHT, padx=4, pady=6)
        btn_close = tk.Button(self, text="Dismiss", relief=tk.FLAT,
                              bg=colours['banner_bg'], fg=colours['banner_fg'],
                              cursor='hand2', command=self.pack_forget)
        btn_close.pack(side=tk.RIGHT, padx=4, pady=6)
        self.on_skip: Optional[Callable[[str], None]] = None

    def _open(self):
        if not self._url:
            return
        try:
            import webbrowser
            webbrowser.open(self._url, new=2)
        except Exception as exc:
            logger.warning(f"Failed to open browser: {exc}")

    def _skip(self):
        if self.on_skip and self._version:
            self.on_skip(self._version)
        self.pack_forget()

    def show_for(self, version: str, url: str, current_version: str) -> None:
        self._version = version
        self._url = url
        self.label.configure(
            text=f"Update available: v{version} (you have v{current_version}).")


# --- main application -------------------------------------------------------
class EaseViewApp:

    PRESETS: Dict[str, Dict[str, str]] = {
        "Amber":   {"color": "#FFD54F", "description": "Warm yellow tint"},
        "Blue":    {"color": "#81D4FA", "description": "Cool blue tint"},
        "Green":   {"color": "#A5D6A7", "description": "Soft green tint"},
        "Pink":    {"color": "#F8BBD9", "description": "Light pink tint"},
        "Purple":  {"color": "#CE93D8", "description": "Gentle purple tint"},
        "Grey":    {"color": "#BDBDBD", "description": "Neutral grey tint"},
        "Cream":   {"color": "#FFF8E1", "description": "Soft cream"},
        "Mint":    {"color": "#C8E6C9", "description": "Light mint"},
    }

    def __init__(self, cli_args: Optional[argparse.Namespace] = None) -> None:
        if not InstanceLocker.acquire_lock():
            try:
                root = tk.Tk(); root.withdraw()
                messagebox.showwarning(
                    "EaseView",
                    "EaseView is already running.\nLook for the icon in the system tray.")
                root.destroy()
            except Exception:
                pass
            sys.exit(0)

        self.cli_args = cli_args or argparse.Namespace(minimized=False)

        self.settings = SettingsManager()
        self.managed_updates = managed_updates(school_policy())
        self.font_family = "Segoe UI"
        if sys.platform == "win32":
            for weight in ("Regular", "Bold"):
                path = self._resource_path(f"fonts/AtkinsonHyperlegible-{weight}.ttf")
                if ctypes.windll.gdi32.AddFontResourceExW(path, 0x10, 0):
                    self.font_family = "Atkinson Hyperlegible"
        self.colours = self._resolve_palette()
        self.fonts = self._resolve_fonts()

        self.root = tk.Tk()
        self.root.title("EaseView")
        try:
            # Tk scaling is pixels per point (96 DPI = 1.333). Font scale is
            # already applied in _resolve_fonts, so don't apply it twice.
            self.root.tk.call('tk', 'scaling', UI_SCALE * 96.0 / 72.0)
        except Exception:
            pass

        # Background threads (tray, schedule, hotkeys, updates, monitor
        # watch) queue work here; the Tk thread drains it.
        self._ui_queue: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self._pause_after_id: Optional[str] = None
        self._pause_until = 0.0
        self._tray_hint_shown = False
        self._pending_update: Optional[Tuple[str, str]] = None
        self.root.after(50, self._drain_ui_queue)

        self.overlay = OverlayManager(self.root)
        self.overlay.dispatch = self.call_in_main
        self.overlay.displays = self.settings.get("displays", {})
        self.overlay.enable_fade = self.settings.get('enable_fade', True)
        self.tray = TrayManager(self)
        self.schedule_manager = ScheduleManager(self)
        self.hotkey_manager = HotkeyManager(
            callbacks={
                'toggle': self.toggle_overlay,
                'increase_opacity': lambda: self.adjust_opacity(5),
                'decrease_opacity': lambda: self.adjust_opacity(-5),
                'increase_density': lambda: self.adjust_density(10),
                'decrease_density': lambda: self.adjust_density(-10),
            },
            dispatch=self.call_in_main,
        )

        self.colour_buttons: Dict[str, AccessibleButton] = {}
        self.custom_button: Optional[CustomColourButton] = None
        self.toggle_button: Optional[ToggleButton] = None
        self.update_banner: Optional[UpdateBanner] = None
        self.active_preset: Optional[str] = self.settings.get('preset_name')
        self.custom_color: Optional[str] = self.settings.get('custom_color')

        self._set_window_icon()
        self._apply_dialog_theme()
        self._build_window()
        self._build_menu()
        self._bind_shortcuts()
        self._update_selection_ui()

        # Always create the tray icon so the user can always find the app.
        self.tray.create(self._current_color_hex())

        self.root.protocol("WM_DELETE_WINDOW", self._on_window_close)
        self.root.bind("<Map>", self._on_window_map)
        self.root.bind("<Unmap>", self._on_window_unmap)

        self._restore_window_geometry()
        self._setup_hotkeys_from_settings()

        if self.settings.get('auto_startup', False):
            WindowsIntegration.set_startup(True,
                start_minimized=self.settings.get('start_minimized', False))

        self._restore_overlay_state()

        if self.settings.get('schedule', {}).get('enabled', False):
            self.schedule_manager.start()

        if not self.managed_updates and self.settings.get('check_updates_on_startup', True):
            self.root.after(1500, lambda: self.check_updates_async(manual=False))

        start_min = (self.cli_args.minimized
                     or self.settings.get('start_minimized', False))
        if start_min:
            # No tray icon means no way back from withdraw(), so minimise.
            self.root.after(50, self.root.withdraw if self.tray.icon is not None
                            else self.root.iconify)

        logger.info(f"EaseView v{VERSION} started "
                    f"(portable={PORTABLE_MODE}, dark={WindowsIntegration.is_dark_mode()})")

    def _resolve_palette(self) -> Dict[str, str]:
        if self.settings.get('accessibility', {}).get('high_contrast', False):
            return HIGH_CONTRAST_COLOURS.copy()
        theme = self.settings.get('theme', 'system')
        if theme == 'dark':
            return DARK_COLOURS.copy()
        if theme == 'light':
            return LIGHT_COLOURS.copy()
        return WindowsIntegration.get_palette()

    def _resolve_fonts(self) -> Dict[str, tuple]:
        scale = float(self.settings.get('accessibility', {}).get('font_scale', 1.0))
        scale = max(0.8, min(2.0, scale))
        scaled = {}
        for k, (_, size, style) in BASE_FONTS.items():
            scaled[k] = (self.font_family, max(7, int(size * scale)), style)
        return scaled

    @staticmethod
    def _resource_path(rel: str) -> str:
        base = getattr(sys, '_MEIPASS', _exe_dir())
        return os.path.join(base, rel)

    def _set_window_icon(self) -> None:
        try:
            ico = self._resource_path('app_icon.ico')
            if os.path.exists(ico):
                # default= also covers dialogs, which otherwise get the Tk feather.
                self.root.iconbitmap(default=ico)
        except Exception as exc:
            logger.warning(f"Could not set window icon: {exc}")

    def call_in_main(self, fn: Callable[[], None]) -> None:
        """Thread-safe: run fn on the Tk thread."""
        self._ui_queue.put(fn)

    def _drain_ui_queue(self) -> None:
        while True:
            try:
                fn = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception as exc:
                logger.error(f"UI task failed: {exc}\n{traceback.format_exc()}")
        try:
            self.root.after(50, self._drain_ui_queue)
        except Exception:
            pass

    def _apply_dialog_theme(self) -> None:
        # Dialogs are created with class_='EaseDialog' so these option-database
        # entries theme them without touching every widget by hand.
        c = self.colours
        for opt, val in (
            ('Background', c['background']),
            ('Foreground', c['text_primary']),
            ('activeBackground', c['surface_hover']),
            ('activeForeground', c['text_primary']),
            ('disabledForeground', c['inactive']),
            ('highlightBackground', c['background']),
            ('highlightColor', c['focus']),
            ('selectColor', c['surface']),
            ('selectBackground', c['accent']),
            ('selectForeground', c['accent_text']),
            ('insertBackground', c['text_primary']),
            ('troughColor', c['surface']),
            ('Entry.Background', c['surface']),
            ('Listbox.Background', c['surface']),
            ('Button.Background', c['surface']),
        ):
            self.root.option_add(f'*EaseDialog*{opt}', val)
        # Fonts in dialogs follow the font-scale setting too.
        self.root.option_add('*EaseDialog*Font', self.fonts['body'])

    def _make_dialog(self, title: str) -> tk.Toplevel:
        dlg = tk.Toplevel(self.root, class_='EaseDialog')
        dlg.withdraw()
        dlg.title(title)
        dlg.configure(bg=self.colours['background'])
        dlg.transient(self.root)
        dlg.bind('<Escape>', lambda _e: dlg.destroy())
        return dlg

    def _show_dialog(self, dlg: tk.Toplevel, min_width: int = 0,
                     min_height: int = 0) -> None:
        # Size to content (so larger fonts never clip), centred on the app.
        try:
            dlg.update_idletasks()
            w = max(dlg.winfo_reqwidth(), int(min_width * UI_SCALE))
            h = max(dlg.winfo_reqheight(), int(min_height * UI_SCALE))
            if self.root.winfo_viewable():
                cx = self.root.winfo_rootx() + self.root.winfo_width() // 2
                cy = self.root.winfo_rooty() + self.root.winfo_height() // 2
            else:
                m = MonitorDetector.primary()
                cx = m['work_x'] + m['work_width'] // 2
                cy = m['work_y'] + m['work_height'] // 2
            dlg.geometry(f"{w}x{h}+{max(0, cx - w // 2)}+{max(0, cy - h // 2)}")
            dlg.minsize(w, h)
            dlg.deiconify()
            dlg.lift()
            dlg.focus_set()
            dlg.grab_set()
        except tk.TclError as exc:
            logger.warning(f"Dialog show: {exc}")

    def _rebuild_ui(self) -> None:
        """Rebuild the main window so theme / font changes apply instantly."""
        self.colours = self._resolve_palette()
        self.fonts = self._resolve_fonts()
        self._apply_dialog_theme()
        for child in list(self.root.winfo_children()):
            # Toplevels are the overlay windows and any open dialog.
            if not isinstance(child, tk.Toplevel):
                child.destroy()
        self.colour_buttons = {}
        self._build_window()
        self._build_menu()
        self._update_selection_ui()
        if self._pending_update and self.update_banner is not None:
            self.update_banner.show_for(*self._pending_update, VERSION)
            self.update_banner.pack(fill=tk.X)

    def current_color(self) -> Optional[str]:
        if self.active_preset:
            return self.PRESETS.get(self.active_preset, {}).get('color')
        return self.custom_color

    def _current_color_hex(self) -> Optional[str]:
        return self.current_color()

    def _build_menu(self) -> None:
        menubar = Menu(self.root)
        self.root.config(menu=menubar)

        file_menu = Menu(menubar, tearoff=0)
        menubar.add_cascade(label="File", menu=file_menu)
        file_menu.add_command(label="Toggle overlay", command=self.toggle_overlay,
                              accelerator="Ctrl+Shift+O")
        file_menu.add_separator()
        prof = Menu(file_menu, tearoff=0)
        file_menu.add_cascade(label="Profiles", menu=prof)
        prof.add_command(label="Save current as profile...",
                         command=self._save_profile_dialog)
        prof.add_command(label="Load profile...",
                         command=self._load_profile_dialog)
        prof.add_separator()
        prof.add_command(label="Manage profiles...",
                         command=self._manage_profiles_dialog)
        file_menu.add_separator()
        file_menu.add_command(label="Export settings...", command=self._export_settings)
        file_menu.add_command(label="Import settings...", command=self._import_settings)
        file_menu.add_separator()
        file_menu.add_command(label="Reset all settings to defaults...",
                              command=self._reset_to_defaults)
        file_menu.add_separator()
        file_menu.add_command(label="Hide to tray", command=self._hide_to_tray)
        file_menu.add_command(label="Exit", command=self.quit_app)

        settings_menu = Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Settings", menu=settings_menu)
        settings_menu.add_command(label="Startup options...", command=self._startup_options)
        settings_menu.add_command(label="Hotkey settings...", command=self._hotkey_settings)
        settings_menu.add_command(label="Schedule overlay...", command=self._schedule_settings)
        settings_menu.add_command(label="Accessibility...", command=self._accessibility_settings)
        settings_menu.add_separator()
        theme_menu = Menu(settings_menu, tearoff=0)
        settings_menu.add_cascade(label="Theme", menu=theme_menu)
        self._theme_var = tk.StringVar(value=self.settings.get('theme', 'system'))
        for label, value in (("Follow system", "system"),
                             ("Light", "light"),
                             ("Dark", "dark")):
            theme_menu.add_radiobutton(label=label, value=value,
                                       variable=self._theme_var,
                                       command=self._on_theme_change)

        help_menu = Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Help", menu=help_menu)
        help_menu.add_command(label="Keyboard shortcuts", command=self.show_shortcuts)
        help_menu.add_command(label="How to use", command=self.show_help)
        help_menu.add_separator()
        help_menu.add_command(label="Check for updates...",
                              command=lambda: self.check_updates_async(manual=True))
        help_menu.add_command(label="View log file",
                              command=lambda: self._open_path(LOG_FILE))
        help_menu.add_command(label="Open settings folder",
                              command=lambda: self._open_path(SETTINGS_DIR))
        help_menu.add_separator()
        help_menu.add_command(label="About EaseView", command=self.show_about)

    def _on_theme_change(self) -> None:
        self.settings.set('theme', self._theme_var.get())
        self._rebuild_ui()

    def _build_window(self) -> None:
        c = self.colours
        f = self.fonts

        self.root.configure(bg=c['background'])
        self.root.minsize(WINDOW['min_width'], WINDOW['min_height'])

        contrast = c == HIGH_CONTRAST_COLOURS
        navy = c['background'] if contrast else '#1F2A44'
        yellow = c['accent'] if contrast else '#FFD54F'
        header = tk.Frame(self.root, bg=navy)
        header.pack(fill=tk.X)
        hi = tk.Frame(header, bg=navy)
        hi.pack(fill=tk.X, padx=18, pady=12)
        mark = tk.Canvas(hi, width=42, height=38, bg=navy, highlightthickness=0)
        mark.pack(side=tk.LEFT, padx=(0, 10))
        mark.create_polygon(1, 5, 20, 10, 20, 35, 1, 29, fill="#0bbd9e")
        mark.create_polygon(21, 10, 41, 5, 41, 29, 21, 35, fill="#009780")
        mark.create_line(6, 16, 20, 21, 36, 16, width=4, fill=yellow)
        tk.Label(hi, text="EaseView", font=f['title'], bg=navy, fg="white").pack(side=tk.LEFT)
        tk.Button(hi, text="Screens", command=self._display_dialog, font=f['button'],
                  bg=yellow, fg=navy, relief="flat", padx=12, pady=4).pack(side=tk.RIGHT)

        # Reserved row for the update banner. We pack it now (empty) so the
        # banner appears in the right place when we later pack it in.
        self._banner_slot = tk.Frame(self.root, bg=c['background'])
        self._banner_slot.pack(fill=tk.X, side=tk.TOP)
        self.update_banner = UpdateBanner(self._banner_slot, c, f)
        self.update_banner.on_skip = self._on_update_skipped

        # Scrollable content so the whole UI is reachable when shrunk.
        outer = tk.Frame(self.root, bg=c['background'])
        outer.pack(fill=tk.BOTH, expand=True)
        canvas = tk.Canvas(outer, bg=c['background'], highlightthickness=0, bd=0)
        scrollbar = ttk.Scrollbar(outer, orient='vertical', command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        content = tk.Frame(canvas, bg=c['background'])
        content_id = canvas.create_window((0, 0), window=content, anchor='nw')

        def _on_content_configure(_e=None):
            canvas.configure(scrollregion=canvas.bbox('all'))

        def _on_canvas_configure(e):
            canvas.itemconfigure(content_id, width=e.width)

        content.bind('<Configure>', _on_content_configure)
        canvas.bind('<Configure>', _on_canvas_configure)

        def _on_mousewheel(e):
            # bind_all sees wheel events from every window; only scroll when
            # the pointer is over the main window, not a dialog.
            try:
                if e.widget.winfo_toplevel() is not self.root:
                    return
                if canvas.yview() == (0.0, 1.0):
                    return  # everything fits, nothing to scroll
                canvas.yview_scroll(int(-1 * (e.delta / 120)), 'units')
            except Exception:
                pass
        canvas.bind_all('<MouseWheel>', _on_mousewheel)

        inner = tk.Frame(content, bg=c['background'])
        inner.pack(fill=tk.BOTH, expand=True,
                   padx=SPACING['window_padding'], pady=SPACING['window_padding'])

        row = tk.Frame(inner, bg=c["background"])
        row.pack(fill=tk.X, pady=(0, 12))
        self.toggle_button = ToggleButton(
            row, c, f,
            text_on="Overlay on   ·   Turn off",
            text_off="Overlay off   ·   Turn on",
            command=self.toggle_overlay,
            is_on=self.overlay.is_active)
        self.toggle_button.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.pause_button = tk.Menubutton(row, text="Pause ▾", bg=c["surface"],
                                         fg=c["text_primary"], font=f["button"],
                                         takefocus=True, padx=10, pady=4, relief="flat")
        menu = Menu(self.pause_button, tearoff=0)
        for label, seconds in (("10 seconds", 10), ("30 seconds", 30),
                               ("1 minute", 60), ("5 minutes", 300)):
            menu.add_command(label=label, command=lambda t=seconds: self.pause_overlay(t))
        self.pause_button.configure(menu=menu)
        self.pause_button.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0))
        self.toggle_button.on_change = self._update_pause_ui
        self._update_pause_ui()

        tk.Label(inner, text="Overlay colour", font=f['section'],
                 bg=c['background'], fg=c['text_secondary'],
                 anchor='w').pack(anchor='w', pady=(0, 6))

        colours_box = tk.Frame(inner, bg=c['background'])
        colours_box.pack(fill=tk.X)
        columns = 1 if f["button"][1] > 13 else 2
        for column in range(columns):
            colours_box.columnconfigure(column, weight=1, uniform="swatch")
        for index, (name, data) in enumerate(self.PRESETS.items()):
            is_active = (self.active_preset == name)
            btn = AccessibleButton(colours_box, c, f, name, data['color'],
                                   lambda n=name, col=data['color']:
                                       self.select_preset(n, col),
                                   is_active=is_active)
            btn.grid(row=index // columns, column=index % columns, sticky="ew", padx=2, pady=2)
            self.colour_buttons[name] = btn
            Tooltip(btn, f"{name}  {data['color'].upper()}\n{data.get('description', '')}")

        custom_active = (self.active_preset is None and self.custom_color is not None)
        self.custom_button = CustomColourButton(
            colours_box, c, f, command=self.choose_custom_color,
            is_active=custom_active, color=self.custom_color)
        self.custom_button.grid(row=len(self.PRESETS), column=0, columnspan=columns,
                                sticky="ew", padx=2, pady=2)
        self._custom_tip = Tooltip(self.custom_button, "")
        self._update_custom_tooltip()

        self._recent_frame = tk.Frame(inner, bg=c['background'])
        self._recent_frame.pack(fill=tk.X)
        self._refresh_recent_row()

        self._build_slider_section(
            inner, "Overlay strength", "opacity_var", "opacity_value_label",
            initial=self.settings.get('opacity', 0.3) * 100,
            lo=10, hi=60, on_change=self.on_opacity_change,
            quick_presets=(20, 30, 40, 50))

        self._build_slider_section(
            inner, "Colour density", "density_var", "density_value_label",
            initial=self.settings.get('density', 1.0) * 100,
            lo=50, hi=150, on_change=self.on_density_change,
            quick_presets=(75, 100, 125))

        tk.Label(inner,
                 text="Tip: Ctrl+Shift+O toggles, Esc hides immediately.",
                 font=f['footer'],
                 bg=c['background'], fg=c['text_secondary'],
                 anchor='w').pack(anchor='w', pady=(SPACING['section_gap'], 0))

        footer = tk.Frame(self.root, bg=c['surface'])
        footer.pack(fill=tk.X, side=tk.BOTTOM)
        tk.Frame(footer, bg=c['divider'], height=1).pack(fill=tk.X)
        fi = tk.Frame(footer, bg=c['surface'])
        fi.pack(fill=tk.X, padx=SPACING['window_padding'], pady=8)

        monitors_count = len(MonitorDetector.get_monitors())
        status = f"v{VERSION}   |   {monitors_count} monitor{'s' if monitors_count != 1 else ''}"
        if self.managed_updates:
            status += "   |   Managed by IT"
        if PORTABLE_MODE:
            status += "   |   portable"
        tk.Label(fi, text=status, font=f['footer'],
                 bg=c['surface'], fg=c['text_secondary'],
                 anchor='w').pack(side=tk.LEFT)

    def _display_dialog(self):
        dlg = self._make_dialog("Screen settings")
        displays = dict(self.settings.get("displays", {}))
        monitors = MonitorDetector.get_monitors()
        if not monitors:
            dlg.destroy()
            return
        panel = ttk.Frame(dlg, padding=16)
        panel.pack(fill="both", expand=True)
        labels = [f"Screen {i}   ·   {m['width']} × {m['height']}" +
                  ("   ·   Main" if m["is_primary"] else "") for i, m in enumerate(monitors, 1)]
        selector = ttk.Combobox(panel, values=labels, state="readonly", width=34)
        selector.pack(fill="x")
        selector.current(0)
        linked = tk.BooleanVar()
        strength = tk.IntVar()

        def device():
            return OverlayManager.device(monitors[selector.current()])

        def choose():
            colour = colorchooser.askcolor(parent=dlg, color=swatch["bg"])[1]
            if colour:
                swatch.configure(bg=colour)
                save_choice()

        def save_choice(*_):
            if linked.get():
                displays.pop(device(), None)
            else:
                displays[device()] = dict(colour=swatch["bg"], opacity=strength.get() / 100)

        def load(*_):
            choice = displays.get(device(), {})
            linked.set(not choice)
            swatch.configure(bg=choice.get("colour", self.current_color() or "#FFF8E1"))
            strength.set(round(choice.get("opacity", self.settings.get("opacity")) * 100))
            state = "disabled" if linked.get() else "normal"
            button.configure(state=state)
            slider.configure(state=state)

        def switch():
            save_choice()
            load()

        def apply():
            save_choice()
            self.settings.set("displays", displays)
            self.overlay.displays = displays
            if self.overlay.current_color:
                self.overlay.recolour(self.overlay.current_color, self.overlay.current_opacity,
                                      self.overlay.current_density)
            elif displays and not self.current_color():
                self.active_preset = "Cream"
                self.settings.set("preset_name", "Cream")
                self._update_selection_ui()
            dlg.destroy()

        selector.bind("<<ComboboxSelected>>", load)
        ttk.Checkbutton(panel, text="Use main colour and strength", variable=linked,
                        command=switch).pack(anchor="w", pady=12)
        swatch = tk.Frame(panel, height=24)
        swatch.pack(fill="x")
        button = ttk.Button(panel, text="Choose colour", command=choose)
        button.pack(fill="x", pady=6)
        ttk.Label(panel, text="Strength (%)").pack(anchor="w")
        slider = tk.Scale(panel, from_=10, to=60, variable=strength, orient="horizontal",
                          command=save_choice)
        slider.pack(fill="x")
        ttk.Button(panel, text="Apply", command=apply).pack(side="right", pady=(12, 0))
        ttk.Button(panel, text="Cancel", command=dlg.destroy).pack(side="left", pady=(12, 0))
        load()
        self._show_dialog(dlg, 340, 0)

    def _update_custom_tooltip(self) -> None:
        tip = getattr(self, '_custom_tip', None)
        if tip is not None:
            tip.text = "Pick any colour" + (
                f"   (current: {self.custom_color.upper()})" if self.custom_color else "")

    def _refresh_recent_row(self) -> None:
        frame = getattr(self, '_recent_frame', None)
        if frame is None:
            return
        c, f = self.colours, self.fonts
        for w in frame.winfo_children():
            w.destroy()
        recents = self.settings.get('recent_colors', []) or []
        if not recents:
            frame.configure(height=1)
            return
        row = tk.Frame(frame, bg=c['background'])
        row.pack(fill=tk.X, pady=(8, 0))
        tk.Label(row, text="Recent:", font=f['footer'],
                 bg=c['background'], fg=c['text_secondary']).pack(side=tk.LEFT)
        for hexc in recents[:8]:
            sw = tk.Label(row, text='   ', bg=hexc, bd=1, relief='solid',
                          cursor='hand2', takefocus=True,
                          highlightthickness=2, highlightcolor=c['focus'],
                          highlightbackground=c['background'])
            sw.pack(side=tk.LEFT, padx=3)
            sw.bind('<Button-1>', lambda _e, col=hexc: self._apply_recent_color(col))
            sw.bind('<Return>', lambda _e, col=hexc: self._apply_recent_color(col))
            sw.bind('<space>', lambda _e, col=hexc: self._apply_recent_color(col))
            Tooltip(sw, hexc.upper())

    def _refresh_from_settings(self) -> None:
        """Sync the window with settings after a profile load / import."""
        self.active_preset = self.settings.get('preset_name')
        self.custom_color = self.settings.get('custom_color')
        self._update_selection_ui()
        self._refresh_recent_row()
        opacity = self.settings.get('opacity', 0.3) * 100
        density = self.settings.get('density', 1.0) * 100
        if hasattr(self, 'opacity_var'):
            self.opacity_var.set(opacity)
            self.opacity_value_label.configure(text=f"{int(round(opacity))}%")
        if hasattr(self, 'density_var'):
            self.density_var.set(density)
            self.density_value_label.configure(text=f"{int(round(density))}%")
        self.overlay.update_opacity(self.settings.get('opacity', 0.3))
        self.overlay.update_density(self.settings.get('density', 1.0))

    def _reapply_runtime_settings(self) -> None:
        """Re-arm hotkeys, schedule and fade after settings change wholesale."""
        self.overlay.displays = self.settings.get("displays", {})
        self.overlay.enable_fade = self.settings.get('enable_fade', True)
        self.hotkey_manager.stop()
        self._setup_hotkeys_from_settings()
        self.schedule_manager.stop()
        if self.settings.get('schedule', {}).get('enabled', False):
            self.schedule_manager.start()

    def _build_slider_section(self, parent: tk.Widget, title: str,
                              var_attr: str, label_attr: str, initial: float,
                              lo: float, hi: float,
                              on_change: Callable[[Any], None],
                              quick_presets: Iterable[int]) -> None:
        c = self.colours
        f = self.fonts
        section = tk.Frame(parent, bg=c['background'])
        section.pack(fill=tk.X, pady=(SPACING['section_gap'], 0))
        header = tk.Frame(section, bg=c['background'])
        header.pack(fill=tk.X)
        tk.Label(header, text=title, font=f['section'],
                 bg=c['background'], fg=c['text_secondary'],
                 anchor='w').pack(side=tk.LEFT)
        value_label = tk.Label(header, text=f"{int(initial)}%", font=f['section'],
                               bg=c['background'], fg=c['text_primary'])
        value_label.pack(side=tk.RIGHT)
        setattr(self, label_attr, value_label)

        var = tk.DoubleVar(value=initial)
        setattr(self, var_attr, var)
        slider = tk.Scale(section, from_=lo, to=hi, orient=tk.HORIZONTAL,
                          variable=var, command=on_change,
                          showvalue=False, bg=c['accent'],
                          fg=c['text_primary'], troughcolor=c['border'],
                          activebackground=c['accent'], highlightthickness=0,
                          relief=tk.FLAT, bd=0, sliderlength=20)
        slider.pack(fill=tk.X, pady=(10, 0))

        quick_frame = tk.Frame(section, bg=c['background'])
        quick_frame.pack(fill=tk.X, pady=(6, 0))
        tk.Label(quick_frame, text="Quick:", font=f['footer'],
                 bg=c['background'], fg=c['text_secondary']).pack(side=tk.LEFT,
                                                                   padx=(0, 4))
        for v in quick_presets:
            btn = tk.Button(quick_frame, text=f"{v}%",
                            command=lambda val=v: (var.set(val), on_change(val)),
                            font=f['subtitle'], width=5,
                            bg=c['surface'], fg=c['text_primary'],
                            relief=tk.FLAT, bd=1, cursor='hand2',
                            activebackground=c['surface_hover'])
            btn.pack(side=tk.LEFT, padx=2)

    def _restore_window_geometry(self) -> None:
        try:
            self.root.update_idletasks()
            req_w = max(WINDOW['min_width'],  self.root.winfo_reqwidth())
            req_h = max(WINDOW['min_height'], self.root.winfo_reqheight())

            monitors = MonitorDetector.get_monitors()
            primary = MonitorDetector.primary(monitors)
            work_x, work_y = primary['work_x'], primary['work_y']
            work_w, work_h = primary['work_width'], primary['work_height']

            saved = self.settings.get('window_geometry', {}) or {}
            width = saved.get('width') or req_w
            height = saved.get('height') or req_h
            width = max(WINDOW['min_width'],  min(width,  work_w - 40))
            height = max(WINDOW['min_height'], min(height, work_h - 60))

            x = saved.get('x')
            y = saved.get('y')

            # Saved position must be at least partly on some monitor.
            valid = False
            if x is not None and y is not None:
                for m in monitors:
                    if (x < m['x'] + m['width'] and x + width > m['x']
                            and y < m['y'] + m['height'] and y + height > m['y']):
                        valid = True
                        break
            if not valid:
                x = work_x + (work_w - width) // 2
                y = work_y + (work_h - height) // 2

            self.root.geometry(f"{int(width)}x{int(height)}+{int(x)}+{int(y)}")
            self.root.bind('<Configure>', self._on_window_configure)
        except Exception as exc:
            logger.warning(f"Geometry restore failed: {exc}")
            try:
                self.root.geometry(f"{WINDOW['width']}x{WINDOW['height']}")
            except Exception:
                pass

    def _on_window_configure(self, event: Optional[tk.Event] = None) -> None:
        if not event or event.widget is not self.root:
            return
        try:
            if self.root.state() != 'normal':
                return  # don't remember maximised / minimised (-32000) positions
            geom = self.root.geometry()
            m = re.match(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", geom)
            if not m:
                return
            w, h, x, y = (int(g) for g in m.groups())
            self.settings.set('window_geometry',
                              {'x': x, 'y': y, 'width': w, 'height': h},
                              save_immediately=False)
            if hasattr(self, '_geom_timer'):
                try:
                    self.root.after_cancel(self._geom_timer)
                except Exception:
                    pass
            self._geom_timer = self.root.after(1500, self.settings.save_pending)
        except Exception:
            pass

    # In-window shortcut -> (hotkey name, same combo in 'keyboard' format)
    _WINDOW_SHORTCUTS = (
        ("<Control-Shift-o>",     'toggle',           'ctrl+shift+o'),
        ("<Control-Shift-O>",     'toggle',           'ctrl+shift+o'),
        ("<Control-Shift-Up>",    'increase_opacity', 'ctrl+shift+up'),
        ("<Control-Shift-Down>",  'decrease_opacity', 'ctrl+shift+down'),
        ("<Control-Shift-Right>", 'increase_density', 'ctrl+shift+right'),
        ("<Control-Shift-Left>",  'decrease_density', 'ctrl+shift+left'),
    )

    def _bind_shortcuts(self) -> None:
        # Bound on the root (not bind_all) so they only fire in the main
        # window; in dialogs Esc closes the dialog instead of the overlay.
        for seq, name, combo in self._WINDOW_SHORTCUTS:
            self.root.bind(seq, lambda _e, n=name, k=combo: self._on_window_shortcut(n, k))
        self.root.bind("<Escape>", lambda _e: self.hide_overlay())

    def _on_window_shortcut(self, name: str, combo: str) -> None:
        # If the same combo is registered globally, the keyboard hook has
        # already fired it - running it again would undo a toggle.
        if self.hotkey_manager.registered.get(name) == combo:
            return
        cb = self.hotkey_manager.callbacks.get(name)
        if cb is not None:
            cb()

    def _setup_hotkeys_from_settings(self) -> List[str]:
        """Register global hotkeys if enabled; returns names that failed."""
        # In-window shortcuts are always live via _bind_shortcuts(). Global
        # system-wide hotkeys are opt-in.
        if not self.settings.get('enable_global_hotkeys', False):
            logger.info("Global hotkeys disabled (opt in via Settings -> Hotkeys)")
            return []
        if not KEYBOARD_AVAILABLE:
            logger.info("Global hotkeys requested but 'keyboard' is unavailable")
            return []
        hk = self.settings.get('hotkeys', {}) or {}
        if not hk:
            return []
        return self.hotkey_manager.register_all(hk)

    def on_opacity_change(self, value: Any) -> None:
        opacity = max(0.1, min(0.6, float(value) / 100))
        self.settings.set('opacity', opacity, save_immediately=False)
        if hasattr(self, 'opacity_value_label'):
            self.opacity_value_label.configure(text=f"{int(round(float(value)))}%")
        self.overlay.update_opacity(opacity)
        if hasattr(self, '_op_timer'):
            try: self.root.after_cancel(self._op_timer)
            except Exception: pass
        self._op_timer = self.root.after(500, self.settings.save_pending)

    def on_density_change(self, value: Any) -> None:
        density = max(0.5, min(1.5, float(value) / 100))
        self.settings.set('density', density, save_immediately=False)
        if hasattr(self, 'density_value_label'):
            self.density_value_label.configure(text=f"{int(round(float(value)))}%")
        self.overlay.update_density(density)
        if hasattr(self, '_de_timer'):
            try: self.root.after_cancel(self._de_timer)
            except Exception: pass
        self._de_timer = self.root.after(500, self.settings.save_pending)

    def adjust_opacity(self, delta_pct: float) -> None:
        cur = self.settings.get('opacity', 0.3) * 100
        v = max(10, min(60, cur + delta_pct))
        if hasattr(self, 'opacity_var'):
            self.opacity_var.set(v)
        self.on_opacity_change(v)

    def adjust_density(self, delta_pct: float) -> None:
        cur = self.settings.get('density', 1.0) * 100
        v = max(50, min(150, cur + delta_pct))
        if hasattr(self, 'density_var'):
            self.density_var.set(v)
        self.on_density_change(v)

    def _update_selection_ui(self) -> None:
        for name, btn in self.colour_buttons.items():
            btn.set_active(name == self.active_preset)
        if self.custom_button is not None:
            is_custom = (self.active_preset is None and self.custom_color is not None)
            self.custom_button.set_active(is_custom,
                                          self.custom_color if is_custom else None)

    def select_preset(self, name: str, color: str) -> None:
        if name not in self.PRESETS:
            logger.warning(f"Unknown preset: {name}")
            return
        self.active_preset = name
        self.custom_color = None
        self.settings.set('preset_name', name, save_immediately=False)
        self.settings.set('custom_color', None, save_immediately=False)
        self.settings.save_pending()
        self._update_selection_ui()
        self.apply_overlay(color)

    def choose_custom_color(self) -> None:
        initial = self.custom_color or '#FFD54F'
        try:
            res = colorchooser.askcolor(title="Choose overlay colour",
                                        initialcolor=initial,
                                        parent=self.root)
        except Exception as exc:
            logger.error(f"Colour picker failed: {exc}")
            messagebox.showerror("EaseView", f"Unable to open colour picker:\n{exc}")
            return
        if not res or not res[1]:
            return
        hexc = res[1]
        if not re.match(r'^#[0-9A-Fa-f]{6}$', hexc):
            messagebox.showerror("EaseView", "Invalid colour returned.")
            return
        self._apply_recent_color(hexc, record=True, become_custom=True)

    def _apply_recent_color(self, hexc: str, record: bool = True,
                            become_custom: bool = True) -> None:
        if become_custom:
            self.active_preset = None
            self.custom_color = hexc
            self.settings.set('preset_name', None, save_immediately=False)
            self.settings.set('custom_color', hexc, save_immediately=False)
        if record:
            recents = [c for c in self.settings.get('recent_colors', []) if c != hexc]
            recents.insert(0, hexc)
            self.settings.set('recent_colors', recents[:10],
                              save_immediately=False)
        self.settings.save_pending()
        self._update_selection_ui()
        self._update_custom_tooltip()
        if record:
            self._refresh_recent_row()
        self.apply_overlay(hexc)

    def apply_overlay(self, color: str) -> None:
        if not color:
            return
        self._cancel_pause()
        opacity = float(self.settings.get('opacity', 0.3))
        density = float(self.settings.get('density', 1.0))
        self.overlay.displays = self.settings.get("displays", {})
        self.overlay.enable_fade = self.settings.get('enable_fade', True)
        # Recolour existing windows in place where possible - rebuilding
        # them makes the whole screen flash on every colour click.
        if self.overlay.recolour(color, opacity, density):
            if not self.overlay.is_active:
                self.overlay.show()
            ok = True
        else:
            ok = self.overlay.create(color, opacity, density)
        if not ok:
            messagebox.showerror(
                "EaseView",
                "Could not create the overlay.\n"
                "Try disabling other overlay tools or graphics utilities "
                "and try again.\nDetails in the log file.")
            return
        self.settings.set('overlay_enabled', True, save_immediately=False)
        self.settings.save_pending()
        if self.toggle_button:
            self.toggle_button.set_state(True)
        self.tray.update_color(color)
        self.tray.rebuild_menu()

    def toggle_overlay(self) -> None:
        if self.overlay.is_active:
            self.hide_overlay()
            return
        self._cancel_pause()
        color = self.current_color()
        if not color:
            self.select_preset("Cream", self.PRESETS["Cream"]["color"])
            return
        # Existing windows already match the current selection: just show.
        if (self.overlay.overlay_windows
                and self.overlay.current_color == color):
            self.overlay.show()
            self.settings.set('overlay_enabled', True)
            if self.toggle_button:
                self.toggle_button.set_state(True)
            self.tray.update_color(color)
            self.tray.rebuild_menu()
            return
        # Otherwise rebuild so the right colour is guaranteed.
        self.apply_overlay(color)

    def hide_overlay(self) -> None:
        self._cancel_pause()
        self.overlay.hide()
        self.settings.set('overlay_enabled', False, save_immediately=False)
        self.settings.save_pending()
        if self.toggle_button:
            self.toggle_button.set_state(False)
        self.tray.update_color(self._current_color_hex())
        self.tray.rebuild_menu()

    def pause_overlay(self, seconds: int) -> None:
        """Hide briefly, then auto-restore. Handy for screenshots / video calls."""
        if not self.overlay.is_active:
            messagebox.showinfo("EaseView",
                                "The overlay is not active, nothing to pause.")
            return
        self._cancel_pause()
        self.overlay.hide(use_fade=False)
        if self.toggle_button:
            self.toggle_button.set_state(False)
        self.tray.update_color(self._current_color_hex())
        self._pause_until = time.monotonic() + seconds
        self._pause_tick()
        self.tray.rebuild_menu()

    def _update_pause_ui(self):
        if not getattr(self, "toggle_button", None):
            return
        self.pause_button.configure(state="normal" if self.overlay.is_active else "disabled")
        if self._pause_after_id:
            left = max(0, int(self._pause_until - time.monotonic() + 0.999))
            self.toggle_button.label.configure(text=f"Paused   {left // 60}:{left % 60:02}   ·   Resume now")

    def _pause_tick(self):
        left = self._pause_until - time.monotonic()
        if left <= 0:
            self._resume_after_pause()
            return
        self._pause_after_id = self.root.after(max(1, min(1000, round(left * 1000))), self._pause_tick)
        self._update_pause_ui()

    def _cancel_pause(self) -> None:
        if self._pause_after_id:
            try:
                self.root.after_cancel(self._pause_after_id)
            except Exception:
                pass
            self._pause_after_id = None

    def _resume_after_pause(self) -> None:
        # Any manual toggle during the pause cancels this timer, so reaching
        # here means the user still wants the overlay back.
        self._pause_after_id = None
        if self.overlay.is_active or not self.settings.get('overlay_enabled', False):
            return
        self.overlay.show()
        if self.toggle_button:
            self.toggle_button.set_state(True)
        self.tray.update_color(self._current_color_hex())
        self.tray.rebuild_menu()

    def apply_schedule_state(self, on: bool) -> None:
        """Called by the scheduler when the time window starts or ends."""
        if on and self._pause_after_id is not None:
            return
        if on and not self.overlay.is_active and self.current_color():
            logger.info("Schedule: turning overlay on")
            self.toggle_overlay()
        elif not on and (self.overlay.is_active or self._pause_after_id is not None):
            logger.info("Schedule: turning overlay off")
            self.hide_overlay()

    def _restore_overlay_state(self) -> None:
        try:
            if not self.settings.get('overlay_enabled', False):
                return
            color = self.current_color()
            if not color:
                return
            opacity = float(self.settings.get('opacity', 0.3))
            density = float(self.settings.get('density', 1.0))
            if self.overlay.create(color, opacity, density):
                if self.toggle_button:
                    self.toggle_button.set_state(True)
                self.tray.update_color(color)
        except Exception as exc:
            logger.error(f"Failed to restore overlay state: {exc}")

    def show_window(self) -> None:
        try:
            self.root.deiconify()
            self.root.state('normal')
            self.root.lift()
            self.root.focus_force()
            # Briefly topmost, then drop it so it doesn't stick.
            self.root.attributes('-topmost', True)
            self.root.after(120, lambda: self.root.attributes('-topmost', False))
        except Exception as exc:
            logger.warning(f"Failed to show window: {exc}")

    def _on_window_close(self) -> None:
        if self.settings.get('close_to_tray', True):
            self._hide_to_tray()
        else:
            self.quit_app()

    def _hide_to_tray(self) -> None:
        try:
            self.tray.create(self._current_color_hex())
            if self.tray.icon is None:
                # No tray (pystray missing or failed): withdrawing would leave
                # the app unreachable, so fall back to the taskbar.
                self.root.iconify()
                return
            self.root.withdraw()
            logger.info("Hidden to tray")
            if (self.settings.get('enable_notifications', True)
                    and not self._tray_hint_shown):
                self._tray_hint_shown = True
                self.tray.notify("EaseView is still running. "
                                 "Click the tray icon to open it again.")
        except Exception as exc:
            logger.warning(f"Hide to tray failed: {exc}")

    def _on_window_unmap(self, event: Optional[tk.Event] = None) -> None:
        if event is None or event.widget is not self.root:
            return
        try:
            if (self.root.state() == 'iconic'
                    and self.settings.get('minimize_to_tray', True)
                    and self.tray.icon is not None):
                self.root.after(0, self._hide_to_tray)
        except Exception:
            pass

    def _on_window_map(self, _event: Optional[tk.Event] = None) -> None:
        # Refresh tray on restore from minimised state.
        try:
            if self.root.state() == 'normal':
                self.tray.update_color(self._current_color_hex())
        except Exception:
            pass

    def quit_app(self) -> None:
        logger.info("EaseView shutting down")
        try:
            self.hotkey_manager.stop()
        except Exception:
            pass
        try:
            self.schedule_manager.stop()
        except Exception:
            pass
        try:
            self.tray.stop()
        except Exception:
            pass
        try:
            self.overlay.destroy()
        except Exception:
            pass
        try:
            self.settings.save_pending()
            self.settings.save()
        except Exception:
            pass
        InstanceLocker.release_lock()
        try:
            self.root.quit()
            self.root.destroy()
        except Exception:
            pass
        try:
            logger.stop()
        except Exception:
            pass
        # os._exit skips daemon-thread shutdown which sometimes blocks on Windows.
        os._exit(0)

    def load_profile_by_name(self, name: str, quiet: bool = False) -> None:
        if self.settings.load_profile(name):
            self._refresh_from_settings()
            color = self.current_color()
            if color and (self.overlay.is_active
                          or self.settings.get('overlay_enabled')):
                self.apply_overlay(color)
            else:
                self.tray.update_color(color)
            self.tray.rebuild_menu()
            if quiet:
                self.tray.notify(f"Profile '{name}' loaded.")
            else:
                messagebox.showinfo("EaseView", f"Profile '{name}' loaded.",
                                    parent=self.root)
        else:
            messagebox.showerror("EaseView", f"Failed to load profile '{name}'.")

    def _save_profile_dialog(self) -> None:
        name = simpledialog.askstring(
            "Save profile",
            "Profile name (saves colour, strength and density):",
            parent=self.root)
        if name is None:
            return
        name = name.strip()
        if not name:
            return
        if (name in self.settings.list_profiles()
                and not messagebox.askyesno(
                    "EaseView", f"Profile '{name}' already exists. Replace it?",
                    parent=self.root)):
            return
        if self.settings.save_profile(name):
            self.settings.set('current_profile', name)
            messagebox.showinfo("EaseView", f"Profile '{name}' saved.")
            self.tray.rebuild_menu()
        else:
            messagebox.showerror("EaseView",
                                 "Could not save profile.\n"
                                 "Use letters, numbers, dashes or spaces only "
                                 "(up to 64 characters).")

    def _load_profile_dialog(self) -> None:
        profiles = self.settings.list_profiles()
        if not profiles:
            messagebox.showinfo("EaseView", "No saved profiles found.")
            return
        dlg = self._make_dialog("Load profile")
        tk.Label(dlg, text="Select a profile:", font=self.fonts['section']
                 ).pack(pady=10)
        lb = tk.Listbox(dlg, height=12, activestyle='dotbox')
        lb.pack(fill=tk.BOTH, expand=True, padx=10)
        for p in profiles:
            lb.insert(tk.END, p)
        current = self.settings.get('current_profile')
        idx = profiles.index(current) if current in profiles else 0
        lb.selection_set(idx)
        lb.activate(idx)
        lb.see(idx)

        def do_load():
            sel = lb.curselection()
            if not sel:
                return
            name = lb.get(sel[0])
            dlg.destroy()
            self.load_profile_by_name(name)

        lb.bind('<Double-Button-1>', lambda _e: do_load())
        lb.bind('<Return>', lambda _e: do_load())
        bar = tk.Frame(dlg)
        bar.pack(fill=tk.X, pady=8, padx=10)
        tk.Button(bar, text="Load", width=10, command=do_load).pack(side=tk.RIGHT, padx=4)
        tk.Button(bar, text="Cancel", width=10, command=dlg.destroy).pack(side=tk.RIGHT)
        self._show_dialog(dlg, 320, 0)
        lb.focus_set()

    def _manage_profiles_dialog(self) -> None:
        dlg = self._make_dialog("Manage profiles")
        tk.Label(dlg, text="Saved profiles:", font=self.fonts['section']
                 ).pack(pady=10)
        lb = tk.Listbox(dlg, height=12, activestyle='dotbox')
        lb.pack(fill=tk.BOTH, expand=True, padx=10)
        for p in self.settings.list_profiles():
            lb.insert(tk.END, p)
        if lb.size():
            lb.selection_set(0)
        else:
            lb.insert(tk.END, "(no saved profiles)")
            lb.configure(state='disabled')

        def do_delete():
            sel = lb.curselection()
            if not sel:
                return
            name = lb.get(sel[0])
            if messagebox.askyesno("Confirm", f"Delete profile '{name}'?",
                                   parent=dlg):
                if self.settings.delete_profile(name):
                    lb.delete(sel[0])
                    self.tray.rebuild_menu()
                else:
                    messagebox.showerror("EaseView", "Delete failed.")

        bar = tk.Frame(dlg)
        bar.pack(fill=tk.X, pady=8, padx=10)
        tk.Button(bar, text="Delete", width=10, command=do_delete).pack(side=tk.LEFT)
        tk.Button(bar, text="Close", width=10, command=dlg.destroy).pack(side=tk.RIGHT)
        lb.bind('<Delete>', lambda _e: do_delete())
        self._show_dialog(dlg, 340, 0)

    def _reset_to_defaults(self) -> None:
        if not messagebox.askyesno(
                "Reset EaseView",
                "Reset ALL settings, hotkeys, and the overlay to defaults?\n\n"
                "Saved profiles are kept. The overlay will be hidden."):
            return
        try:
            self._cancel_pause()
            self.overlay.destroy()
            was_startup = self.settings.get('auto_startup', False)
            self.settings.settings = SettingsManager._deep_copy(
                self.settings.defaults)
            self.settings.save()
            if was_startup:
                WindowsIntegration.set_startup(False)
            self._reapply_runtime_settings()
            self.active_preset = None
            self.custom_color = self.settings.get("custom_color")
            self._rebuild_ui()
            self._restore_overlay_state()
            self.tray.update_color(self.current_color())
            self.tray.rebuild_menu()
            messagebox.showinfo("EaseView", "Settings reset to defaults.")
            logger.info("Settings reset to defaults by user")
        except Exception as exc:
            logger.error(f"Reset to defaults failed: {exc}")
            messagebox.showerror("EaseView", f"Reset failed: {exc}")

    def _export_settings(self) -> None:
        path = filedialog.asksaveasfilename(
            defaultextension=".json", title="Export settings",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
            parent=self.root)
        if not path: return
        if self.settings.export_settings(path):
            messagebox.showinfo("EaseView", f"Settings exported to:\n{path}")
        else:
            messagebox.showerror("EaseView", "Failed to export settings.")

    def _import_settings(self) -> None:
        if not messagebox.askyesno("EaseView",
                                    "Importing will replace your current settings.\n"
                                    "Continue?"):
            return
        path = filedialog.askopenfilename(
            defaultextension=".json", title="Import settings",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
            parent=self.root)
        if not path: return
        if self.settings.import_settings(path):
            self._cancel_pause()
            self._reapply_runtime_settings()
            WindowsIntegration.set_startup(
                self.settings.get('auto_startup', False),
                self.settings.get('start_minimized', False))
            self._refresh_from_settings()
            self._rebuild_ui()
            color = self.current_color()
            if color and self.settings.get('overlay_enabled'):
                self.apply_overlay(color)
            elif self.overlay.is_active:
                self.hide_overlay()
            self.tray.rebuild_menu()
            messagebox.showinfo("EaseView", "Settings imported successfully.")
        else:
            messagebox.showerror("EaseView", "Failed to import settings.")

    def _startup_options(self) -> None:
        dlg = self._make_dialog("Startup options")

        auto_v   = tk.BooleanVar(value=self.settings.get('auto_startup', False))
        min_v    = tk.BooleanVar(value=self.settings.get('start_minimized', False))
        min_tray = tk.BooleanVar(value=self.settings.get('minimize_to_tray', True))
        close_tray = tk.BooleanVar(value=self.settings.get('close_to_tray', True))

        for var, text in (
            (auto_v,   "Start EaseView with Windows"),
            (min_v,    "Start minimised (hide to tray on launch)"),
            (min_tray, "Minimise hides to tray"),
            (close_tray, "Close button (X) hides to tray"),
        ):
            tk.Checkbutton(dlg, text=text, variable=var,
                           font=self.fonts['body']).pack(anchor='w', padx=20, pady=4)
        if not WIN32_AVAILABLE:
            tk.Label(dlg, text="Start with Windows needs the 'pywin32' package.",
                     fg=self.colours['text_secondary'],
                     font=self.fonts['footer']).pack(anchor='w', padx=20)

        def save():
            self.settings.set('auto_startup',     auto_v.get(), save_immediately=False)
            self.settings.set('start_minimized',  min_v.get(),  save_immediately=False)
            self.settings.set('minimize_to_tray', min_tray.get(), save_immediately=False)
            self.settings.set('close_to_tray',    close_tray.get(), save_immediately=False)
            self.settings.save()
            if (not WindowsIntegration.set_startup(auto_v.get(), min_v.get())
                    and auto_v.get()):
                messagebox.showwarning(
                    "EaseView", "Settings saved, but EaseView could not add "
                    "itself to Windows startup. See the log file.", parent=dlg)
            dlg.destroy()

        bar = tk.Frame(dlg)
        bar.pack(fill=tk.X, pady=8, padx=10, side=tk.BOTTOM)
        tk.Button(bar, text="Save", width=10, command=save).pack(side=tk.RIGHT, padx=4)
        tk.Button(bar, text="Cancel", width=10, command=dlg.destroy).pack(side=tk.RIGHT)
        dlg.bind('<Return>', lambda _e: save())
        self._show_dialog(dlg, 360, 0)

    def _hotkey_settings(self) -> None:
        dlg = self._make_dialog("Hotkey settings")

        tk.Label(dlg, justify='left', wraplength=int(460 * UI_SCALE),
                 font=self.fonts['body'],
                 text=("In-window shortcuts (Ctrl+Shift+O, Esc, Ctrl+Shift+arrows) "
                       "always work when EaseView is focused. They need no extras.\n\n"
                       "Global system-wide hotkeys (active even when EaseView is "
                       "not focused) require the 'keyboard' package and admin "
                       "privileges on Windows. They are OFF by default.")
                 ).pack(anchor='w', padx=12, pady=(12, 8))

        global_v = tk.BooleanVar(
            value=self.settings.get('enable_global_hotkeys', False))

        global_chk = tk.Checkbutton(
            dlg, text="Enable global system-wide hotkeys"
                     + ("" if KEYBOARD_AVAILABLE
                        else "  (install the 'keyboard' package first)"),
            variable=global_v, font=self.fonts['body'])
        global_chk.pack(anchor='w', padx=12)
        if not KEYBOARD_AVAILABLE:
            global_chk.configure(state='disabled')
            global_v.set(False)

        tk.Label(dlg, text="Format: 'ctrl', 'shift', 'alt' joined by '+'.\n"
                            "Example: ctrl+shift+o",
                 font=self.fonts['subtitle'], justify='left',
                 fg=self.colours['text_secondary'],
                 bg=dlg.cget('bg')
                 ).pack(anchor='w', padx=12, pady=(6, 4))

        rows = (
            ('toggle',           "Toggle overlay"),
            ('increase_opacity', "Increase strength"),
            ('decrease_opacity', "Decrease strength"),
            ('increase_density', "Increase density"),
            ('decrease_density', "Decrease density"),
        )
        entries: Dict[str, tk.StringVar] = {}
        body = tk.Frame(dlg)
        body.pack(fill=tk.X, padx=12, pady=4)
        current = self.settings.get('hotkeys', {})
        for r, (key, label) in enumerate(rows):
            tk.Label(body, text=label, font=self.fonts['body']
                     ).grid(row=r, column=0, sticky='w', pady=4)
            v = tk.StringVar(value=current.get(key, ''))
            entries[key] = v
            entry = tk.Entry(body, textvariable=v, width=24)
            entry.grid(row=r, column=1, sticky='ew', padx=8)
            if not KEYBOARD_AVAILABLE:
                entry.configure(state='disabled')
        body.grid_columnconfigure(1, weight=1)

        def save():
            new_map: Dict[str, str] = {}
            for k, v in entries.items():
                norm = HotkeyManager.tk_to_keyboard(v.get().strip())
                if norm:
                    new_map[k] = norm
            combos = list(new_map.values())
            if len(combos) != len(set(combos)):
                messagebox.showerror("EaseView",
                                     "Two actions share the same hotkey.",
                                     parent=dlg)
                return
            self.settings.set('hotkeys', new_map, save_immediately=False)
            self.settings.set('enable_global_hotkeys', global_v.get())
            self.hotkey_manager.stop()
            failed = self._setup_hotkeys_from_settings()
            if failed:
                labels = dict(rows)
                messagebox.showwarning(
                    "EaseView",
                    "These global hotkeys could not be registered:\n\n  "
                    + "\n  ".join(labels.get(n, n) for n in failed)
                    + "\n\nCheck the key names, or run EaseView as "
                      "administrator.", parent=dlg)
            dlg.destroy()

        bar = tk.Frame(dlg)
        bar.pack(fill=tk.X, pady=10, padx=12, side=tk.BOTTOM)
        tk.Button(bar, text="Save", width=10, command=save).pack(side=tk.RIGHT, padx=4)
        tk.Button(bar, text="Cancel", width=10, command=dlg.destroy).pack(side=tk.RIGHT)
        self._show_dialog(dlg, 480, 0)

    def _schedule_settings(self) -> None:
        dlg = self._make_dialog("Schedule overlay")

        sch = self.settings.get('schedule', {})
        enabled_v   = tk.BooleanVar(value=sch.get('enabled', False))
        mode_v      = tk.StringVar(value=sch.get('mode', 'fixed'))
        start_v     = tk.StringVar(value=sch.get('start_time', '09:00'))
        end_v       = tk.StringVar(value=sch.get('end_time', '17:00'))
        loc = sch.get('location', {})
        lat_v = tk.StringVar(value=str(loc.get('latitude', 55.9533)))
        lon_v = tk.StringVar(value=str(loc.get('longitude', -3.1883)))

        tk.Checkbutton(dlg, text="Enable scheduled overlay", variable=enabled_v,
                       font=self.fonts['body']).pack(anchor='w', padx=14, pady=6)
        mode_frame = tk.LabelFrame(dlg, text="Mode")
        mode_frame.pack(fill=tk.X, padx=12, pady=6)
        tk.Radiobutton(mode_frame, text="Fixed times (overnight supported)",
                       variable=mode_v, value='fixed').pack(anchor='w', padx=8, pady=2)
        sunset_btn = tk.Radiobutton(mode_frame, text="Sunset to sunrise (uses location)",
                                     variable=mode_v, value='sunset')
        sunset_btn.pack(anchor='w', padx=8, pady=2)
        if not ASTRAL_AVAILABLE:
            sunset_btn.configure(state='disabled')
            tk.Label(mode_frame, text="Install 'astral' to enable sunset mode.",
                     font=self.fonts['footer']).pack(anchor='w', padx=8)

        tf = tk.LabelFrame(dlg, text="Fixed times")
        tf.pack(fill=tk.X, padx=12, pady=6)
        tk.Label(tf, text="Start (HH:MM):", font=self.fonts['body']
                 ).grid(row=0, column=0, padx=6, pady=4, sticky='w')
        tk.Entry(tf, textvariable=start_v, width=10).grid(row=0, column=1, padx=6)
        tk.Label(tf, text="End (HH:MM):", font=self.fonts['body']
                 ).grid(row=0, column=2, padx=6, pady=4, sticky='w')
        tk.Entry(tf, textvariable=end_v, width=10).grid(row=0, column=3, padx=6)

        lf = tk.LabelFrame(dlg, text="Location (for sunset mode)")
        lf.pack(fill=tk.X, padx=12, pady=6)
        for r, (label, var) in enumerate((("Latitude:", lat_v),
                                          ("Longitude:", lon_v))):
            tk.Label(lf, text=label, font=self.fonts['body']
                     ).grid(row=r, column=0, padx=6, pady=2, sticky='w')
            tk.Entry(lf, textvariable=var, width=20).grid(row=r, column=1,
                                                          padx=6, pady=2, sticky='w')
        tk.Label(lf, text="Times follow this PC's clock (GMT / BST).",
                 font=self.fonts['footer'], fg=self.colours['text_secondary']
                 ).grid(row=2, column=0, columnspan=2, padx=6, pady=(0, 4), sticky='w')

        def save():
            start, end = start_v.get().strip(), end_v.get().strip()
            try:
                if mode_v.get() == 'fixed':
                    dt_time.fromisoformat(start)
                    dt_time.fromisoformat(end)
            except ValueError:
                messagebox.showerror("EaseView", "Invalid time. Use HH:MM (24-hour).",
                                     parent=dlg)
                return
            try:
                lat, lon = float(lat_v.get()), float(lon_v.get())
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    raise ValueError
            except ValueError:
                messagebox.showerror("EaseView",
                                     "Latitude must be -90 to 90 and longitude "
                                     "-180 to 180 (e.g. Ayr: 55.46, -4.63).",
                                     parent=dlg)
                return
            self.settings.set('schedule', {
                'enabled': enabled_v.get(),
                'mode': mode_v.get(),
                'start_time': start,
                'end_time': end,
                'location': {
                    'latitude': lat,
                    'longitude': lon,
                    'timezone': loc.get('timezone', 'Europe/London'),
                },
            })
            self.schedule_manager.stop()
            if enabled_v.get():
                self.schedule_manager.start()
            dlg.destroy()

        bar = tk.Frame(dlg)
        bar.pack(fill=tk.X, pady=8, padx=12, side=tk.BOTTOM)
        tk.Button(bar, text="Save", width=10, command=save).pack(side=tk.RIGHT, padx=4)
        tk.Button(bar, text="Cancel", width=10, command=dlg.destroy).pack(side=tk.RIGHT)
        dlg.bind('<Return>', lambda _e: save())
        self._show_dialog(dlg, 420, 0)

    def _accessibility_settings(self) -> None:
        dlg = self._make_dialog("Accessibility")

        acc = self.settings.get('accessibility', {})
        scale_v = tk.DoubleVar(value=acc.get('font_scale', 1.0))
        high_v  = tk.BooleanVar(value=acc.get('high_contrast', False))
        fade_v  = tk.BooleanVar(value=self.settings.get('enable_fade', True))
        notif_v = tk.BooleanVar(value=self.settings.get('enable_notifications', True))
        upd_v   = tk.BooleanVar(value=self.settings.get('check_updates_on_startup', True))
        pre_v   = tk.BooleanVar(value=self.settings.get('include_prereleases', False))

        scale_label = tk.Label(dlg, text=f"Font scale: {scale_v.get():.1f}x",
                                font=self.fonts['body'])
        scale_label.pack(pady=(10, 0))
        tk.Scale(dlg, from_=0.8, to=2.0, resolution=0.1, orient=tk.HORIZONTAL,
                 variable=scale_v,
                 command=lambda v: scale_label.config(text=f"Font scale: {float(v):.1f}x")
                 ).pack(fill=tk.X, padx=24)
        tk.Checkbutton(dlg, text="High contrast (black, white and yellow)",
                       variable=high_v, font=self.fonts['body']
                       ).pack(anchor='w', padx=20, pady=4)
        tk.Checkbutton(dlg, text="Enable fade animations", variable=fade_v,
                       font=self.fonts['body']).pack(anchor='w', padx=20, pady=4)
        tk.Checkbutton(dlg, text="Show tray notifications", variable=notif_v,
                       font=self.fonts['body']).pack(anchor='w', padx=20, pady=4)
        if self.managed_updates:
            tk.Label(dlg, text="Your IT team manages updates.", font=self.fonts["body"]).pack(
                anchor="w", padx=20, pady=4)
        else:
            tk.Checkbutton(dlg, text="Check for updates on startup", variable=upd_v,
                           font=self.fonts['body']).pack(anchor='w', padx=20, pady=4)
            tk.Checkbutton(dlg, text="Include pre-releases when checking updates",
                           variable=pre_v, font=self.fonts['body']
                           ).pack(anchor='w', padx=20, pady=4)

        def save():
            self.settings.set('accessibility',
                              {'high_contrast': high_v.get(),
                               'font_scale': round(float(scale_v.get()), 1)},
                              save_immediately=False)
            self.settings.set('enable_fade', fade_v.get(), save_immediately=False)
            self.settings.set('enable_notifications', notif_v.get(), save_immediately=False)
            self.settings.set('check_updates_on_startup', upd_v.get(), save_immediately=False)
            self.settings.set('include_prereleases', pre_v.get(), save_immediately=False)
            self.settings.save()
            self.overlay.enable_fade = fade_v.get()
            dlg.destroy()
            self._rebuild_ui()  # font scale and contrast apply straight away

        bar = tk.Frame(dlg)
        bar.pack(fill=tk.X, pady=8, padx=12, side=tk.BOTTOM)
        tk.Button(bar, text="Save", width=10, command=save).pack(side=tk.RIGHT, padx=4)
        tk.Button(bar, text="Cancel", width=10, command=dlg.destroy).pack(side=tk.RIGHT)
        self._show_dialog(dlg, 380, 0)

    def check_updates_async(self, manual: bool) -> None:
        if self.managed_updates:
            if manual:
                messagebox.showinfo("EaseView", f"Version {VERSION} is installed. Your IT team manages updates.")
            return
        if not REQUESTS_AVAILABLE:
            if manual:
                messagebox.showinfo("EaseView",
                                    "Update checks require the 'requests' package.\n"
                                    "Install with: pip install requests")
            return

        include_pre = bool(self.settings.get('include_prereleases', False))
        skip_version = self.settings.get('skipped_version', '')

        def worker():
            try:
                result = UpdateChecker.check(VERSION, include_prereleases=include_pre)
            except Exception as exc:
                logger.warning(f"Update check exception: {exc}")
                result = None
            self.call_in_main(lambda: self._on_update_result(result, manual,
                                                             skip_version))

        threading.Thread(target=worker, daemon=True,
                         name="EaseViewUpdate").start()

    def _on_update_result(self, result: Optional[Dict[str, Any]],
                          manual: bool, skip_version: str) -> None:
        if result is None:
            if manual:
                messagebox.showwarning(
                    "EaseView",
                    "Could not contact the update server.\n"
                    "Please check your internet connection and try again.")
            return
        if not result.get('available'):
            if manual:
                messagebox.showinfo("EaseView",
                                    f"You are running the latest version ({VERSION}).")
            return
        new_v = result['latest_version']
        if not manual and new_v == skip_version:
            return
        self._pending_update = (new_v, result.get('url', ''))
        if self.update_banner is not None:
            self.update_banner.show_for(new_v, result.get('url', ''), VERSION)
            self.update_banner.pack(fill=tk.X)
        if manual:
            if messagebox.askyesno(
                "Update available",
                f"EaseView v{new_v} is available "
                f"(you have v{VERSION}).\n\nOpen the download page?"):
                try:
                    import webbrowser
                    webbrowser.open(result.get('url', ''), new=2)
                except Exception:
                    pass

    def _on_update_skipped(self, version: str) -> None:
        self._pending_update = None
        self.settings.set('skipped_version', version)
        logger.info(f"User skipped version {version}")

    def show_about(self) -> None:
        messagebox.showinfo(
            "About EaseView",
            f"EaseView - Screen Colour Overlay\n\n"
            f"Version {VERSION}\n"
            f"Portable mode: {'yes' if PORTABLE_MODE else 'no'}\n"
            f"Settings folder: {SETTINGS_DIR}\n"
            f"Optional features: {self._feature_summary()}\n\n"
            f"Project: https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}\n"
            f"Contact: Ross.paxton@south-ayrshire.gov.uk")

    @staticmethod
    def _feature_summary() -> str:
        parts = [name for name, ok in (("win32", WIN32_AVAILABLE),
                                       ("tray", PYSTRAY_AVAILABLE),
                                       ("global hotkeys", KEYBOARD_AVAILABLE),
                                       ("update checks", REQUESTS_AVAILABLE),
                                       ("sunset schedule", ASTRAL_AVAILABLE)) if ok]
        return ", ".join(parts) or "none"

    def show_help(self) -> None:
        messagebox.showinfo(
            "How to use EaseView",
            "1. Pick a colour from the list (or click 'Choose custom colour').\n"
            "2. Adjust 'Overlay strength' for transparency.\n"
            "3. Adjust 'Colour density' for vibrancy.\n"
            "4. Use the toggle, the tray icon, or Ctrl+Shift+O to enable.\n"
            "5. Press Esc in this window to instantly hide the overlay.\n"
            "6. Closing the window keeps EaseView in the system tray; "
            "use File > Exit or the tray menu to quit.\n\n"
            "EaseView remembers your settings across sessions and across "
            "monitor changes.")

    def show_shortcuts(self) -> None:
        messagebox.showinfo(
            "Keyboard shortcuts",
            "Inside EaseView window:\n"
            "  Ctrl+Shift+O   Toggle overlay\n"
            "  Ctrl+Shift+↑/↓ Increase/decrease strength\n"
            "  Ctrl+Shift+←/→ Decrease/increase density\n"
            "  Esc            Hide overlay immediately\n"
            "  Tab            Move between controls\n"
            "  Enter / Space  Activate focused control\n\n"
            "Global hotkeys can be customised under Settings → Hotkey "
            "settings (requires the 'keyboard' package, admin on Windows).")

    @staticmethod
    def _open_path(path: str) -> None:
        try:
            if os.path.isdir(path):
                target = path
            else:
                target = os.path.dirname(path) or '.'
                if not os.path.exists(path):
                    Path(path).touch(exist_ok=True)
            if os.name == "nt":
                # Open the file itself (e.g. the log in Notepad), not just its folder.
                os.startfile(path if os.path.isfile(path) else target)  # type: ignore[attr-defined]
            else:
                import webbrowser
                webbrowser.open('file://' + os.path.abspath(target))
        except Exception as exc:
            logger.warning(f"Open path failed: {exc}")

    def run(self) -> None:
        try:
            self.root.mainloop()
        except Exception as exc:
            logger.error(f"Mainloop crash: {exc}\n{traceback.format_exc()}")
            try:
                messagebox.showerror("EaseView - fatal error", str(exc))
            except Exception:
                pass


# --- entry point ------------------------------------------------------------
def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="EaseView - Screen Colour Overlay")
    p.add_argument("--minimized", "--minimised", action="store_true",
                   dest="minimized", help="Start hidden to the system tray.")
    p.add_argument("--version", action="version",
                   version=f"EaseView {VERSION}")
    args, _ = p.parse_known_args()
    return args


def main() -> int:
    args = parse_args()
    try:
        app = EaseViewApp(args)
        app.run()
        return 0
    except SystemExit:
        raise
    except Exception as exc:
        logger.error(f"Fatal error: {exc}\n{traceback.format_exc()}")
        try:
            tk_root = tk.Tk(); tk_root.withdraw()
            messagebox.showerror("EaseView - fatal error",
                                  f"{exc}\n\nSee log file:\n{LOG_FILE}")
            tk_root.destroy()
        except Exception:
            print(f"Fatal error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
