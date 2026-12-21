from __future__ import annotations

import os
import sys
import json
import time
import re
import runpy
import threading
import shutil
import psutil
import random
import subprocess
import ctypes
import struct
import zlib
import hashlib
import urllib.request
import urllib.error
import customtkinter as ctk

try:
    from scripts.win8_compat import apply_platform_compat as _apply_platform_compat
    _PLATFORM_COMPAT_INFO = _apply_platform_compat()
except Exception:
    _PLATFORM_COMPAT_INFO = {}


def apply_console_visibility(show):
    try:
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 5 if show else 0)
    except Exception:
        pass


def get_system_arch():
    if os.environ.get("PROCESSOR_ARCHITECTURE") == "AMD64" or os.environ.get("PROCESSOR_ARCHITEW6432") == "AMD64":
        return "x64"
    return "x86"


def get_python_arch():
    return "x64" if sys.maxsize > 2**32 else "x86"


def is_legacy_windows():
    try:
        return sys.getwindowsversion().major < 10
    except Exception:
        return False


if getattr(sys, 'frozen', False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    MEIPASS_DIR = sys._MEIPASS
else:
    _argv0 = os.path.abspath(sys.argv[0]) if (sys.argv and sys.argv[0] and os.path.exists(sys.argv[0])) else ""
    if _argv0 and os.path.isfile(_argv0) and os.path.basename(_argv0).lower().endswith(".py"):
        BASE_DIR = os.path.dirname(_argv0)
    else:
        BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    MEIPASS_DIR = BASE_DIR

APP_DATA_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PS2Manager")
os.makedirs(APP_DATA_DIR, exist_ok=True)
LIVE_PATCH_DIR = os.path.join(APP_DATA_DIR, "live_patch")

# Execute staged pre-boot patch operations (semi-load) BEFORE pygame.mixer or UI opens!
try:
    from scripts.patch_ops import run_pending_preboot_stage as _run_pending_preboot_stage
    _PREBOOT_RESULTS = _run_pending_preboot_stage(BASE_DIR, LIVE_PATCH_DIR, APP_DATA_DIR)
except Exception:
    _PREBOOT_RESULTS = []


def get_res_path(rel_path):
    """
    Resolves bundled & patched assets with live-updated files taking priority over
    frozen PyInstaller _MEIPASS resources so patched sounds/tools always activate.
    """
    for root in (
        BASE_DIR,
        LIVE_PATCH_DIR,
        os.path.join(LIVE_PATCH_DIR, "patch_assets"),
        MEIPASS_DIR,
    ):
        if root:
            cand = os.path.join(root, rel_path)
            if os.path.exists(cand):
                return cand
    return os.path.join(BASE_DIR, rel_path)


def get_sounds_dir():
    """Returns the highest-priority directory that contains the active PS2 sound pack."""
    candidates = [
        os.path.join(BASE_DIR, "sounds"),
        os.path.join(LIVE_PATCH_DIR, "sounds"),
        os.path.join(LIVE_PATCH_DIR, "patch_assets", "sounds"),
        os.path.join(MEIPASS_DIR, "sounds"),
    ]
    for d in candidates:
        if os.path.isdir(d):
            try:
                if any(f.lower().endswith((".wav", ".ogg", ".mp3")) for f in os.listdir(d)):
                    return d
            except Exception:
                pass
    return candidates[0]


def build_internal_python_cmd(*cli_args):
    if getattr(sys, 'frozen', False):
        return [sys.executable, *cli_args]
    entry_script = os.path.join(BASE_DIR, "ps2manager.py")
    return [sys.executable, entry_script, *cli_args]


def run_internal_script(script_rel_path, run_name="__main__"):
    target = get_res_path(script_rel_path)
    if not os.path.exists(target):
        target = os.path.join(BASE_DIR, "scripts", os.path.basename(script_rel_path))
    return runpy.run_path(target, run_name=run_name)


def run_watchdog_loop(pid, lock_file, warn_msg):
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k32.CloseHandle.restype = ctypes.c_int
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    while True:
        handle = k32.OpenProcess(0x1000, False, int(pid))
        if not handle:
            break
        exit_code = ctypes.c_ulong()
        k32.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(exit_code))
        k32.CloseHandle(ctypes.c_void_p(handle))
        if exit_code.value != 259:
            break
        time.sleep(0.4)

    if os.path.exists(lock_file):
        try:
            os.remove(lock_file)
        except Exception:
            pass
        if warn_msg:
            try:
                ctypes.windll.user32.MessageBoxW(0, warn_msg, "PS2Manager", 0x10 | 0x40000 | 0x1000)
            except Exception:
                pass


import contextlib
import platform
import traceback

_FREEZE_DEPTH: dict[int, int] = {}


@contextlib.contextmanager
def freeze_redraw(widget, flush_idletasks: bool = True):
    """
    Suspends Win32 GDI repainting (WM_SETREDRAW) on the top-level window while
    Tkinter/CustomTkinter swaps tabs or rebuilds child widgets, then flushes all
    layout geometry + CTkScrollableFrame canvases and blits in ONE atomic frame
    with zero half-cut widgets, zero ghosting, and zero flicker.
    """
    hwnd = 0
    top_w = None
    if sys.platform == "win32" and widget is not None:
        try:
            if widget.winfo_exists():
                top_w = widget.winfo_toplevel()
                if top_w is not None and top_w.winfo_exists() and top_w.winfo_ismapped():
                    u32 = ctypes.windll.user32
                    u32.GetParent.restype = ctypes.c_void_p
                    wid = top_w.winfo_id()
                    hwnd = int(u32.GetParent(wid) or wid)
        except Exception:
            hwnd = 0

    if not hwnd:
        yield
        if flush_idletasks and widget is not None:
            try:
                if widget.winfo_exists():
                    widget.update_idletasks()
            except Exception:
                pass
        return

    u32 = ctypes.windll.user32
    WM_SETREDRAW = 0x000B
    RDW_FLAGS = 0x0004 | 0x0400 | 0x0001 | 0x0080 | 0x0100  # ERASE|FRAME|INVALIDATE|ALLCHILDREN|UPDATENOW

    depth = _FREEZE_DEPTH.get(hwnd, 0)
    _FREEZE_DEPTH[hwnd] = depth + 1
    if depth == 0:
        try:
            u32.SendMessageW(ctypes.c_void_p(hwnd), WM_SETREDRAW, 0, 0)
        except Exception:
            pass
    try:
        yield
        if flush_idletasks:
            target_flush = top_w if (top_w is not None and top_w.winfo_exists()) else widget
            if target_flush is not None and target_flush.winfo_exists():
                try:
                    target_flush.update_idletasks()
                except Exception:
                    pass
    finally:
        rem = _FREEZE_DEPTH.get(hwnd, 1) - 1
        if rem <= 0:
            _FREEZE_DEPTH.pop(hwnd, None)
            try:
                u32.SendMessageW(ctypes.c_void_p(hwnd), WM_SETREDRAW, 1, 0)
                u32.RedrawWindow(ctypes.c_void_p(hwnd), None, None, RDW_FLAGS)
            except Exception:
                pass
        else:
            _FREEZE_DEPTH[hwnd] = rem


def sync_ctk_layout(widget, reset_scroll: bool = False):
    """
    Forces full geometry computation and inner canvas width/scrollregion fitting on
    every CTkScrollableFrame inside `widget`. Fixes CustomTkinter bugs where newly
    shown tabs or modals render half-cut at 200px, or filtered/emptied lists remain
    scrolled past the bottom showing blank space.
    """
    if widget is None:
        return
    try:
        if not widget.winfo_exists():
            return
        widget.update_idletasks()
        stack = [widget]
        scrollables = []
        while stack:
            cur = stack.pop()
            if isinstance(cur, ctk.CTkScrollableFrame):
                scrollables.append(cur)
            try:
                stack.extend(cur.winfo_children())
            except Exception:
                pass
        for sf in scrollables:
            try:
                if not sf.winfo_exists():
                    continue
                cv = getattr(sf, "_parent_canvas", None)
                wid = getattr(sf, "_create_window_id", None)
                if cv is not None and wid is not None and cv.winfo_exists():
                    ori = getattr(sf, "_orientation", "vertical")
                    cw = cv.winfo_width()
                    ch = cv.winfo_height()
                    if ori == "vertical" and cw > 10:
                        cv.itemconfigure(wid, width=cw)
                    elif ori == "horizontal" and ch > 10:
                        cv.itemconfigure(wid, height=ch)
                    sf.update_idletasks()
                    bbox = cv.bbox("all")
                    if bbox:
                        x1, y1, x2, y2 = bbox
                        sr_w = max(cw, x2)
                        sr_h = max(ch, y2)
                        cv.configure(scrollregion=(0, 0, sr_w, sr_h))
                        if reset_scroll or (ori == "vertical" and ch > 10 and y2 <= ch + 2):
                            cv.yview_moveto(0.0)
                    elif reset_scroll:
                        cv.yview_moveto(0.0)
            except Exception:
                pass
        widget.update_idletasks()
    except Exception:
        pass


def open_path_in_file_manager(path: str) -> bool:
    """Cross-platform helper to open a folder or file in the native OS file manager."""
    if not path or not os.path.exists(path):
        return False
    try:
        if sys.platform == "win32":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except Exception:
        return False


def prepare_modal_window(win):
    """Withdraws a CTkToplevel before building widgets so Windows never flashes a blank/cut dialog."""
    try:
        win.withdraw()
    except Exception:
        pass


def reveal_modal_window(win, parent=None, width: int | None = None, height: int | None = None, grab: bool = True):
    """
    Atomically flushes layout, centers the modal within visible monitor bounds, applies
    dark/light Win32 titlebar, and reveals the fully-painted window in a single frame.
    """
    try:
        if not win.winfo_exists():
            return
        sync_ctk_layout(win)
        w = int(width or win.winfo_reqwidth() or 520)
        h = int(height or win.winfo_reqheight() or 420)
        sw = max(640, win.winfo_screenwidth())
        sh = max(480, win.winfo_screenheight())
        w = min(w, sw - 40)
        h = min(h, sh - 60)
        if parent is not None and hasattr(parent, "winfo_exists") and parent.winfo_exists():
            try:
                px = parent.winfo_rootx()
                py = parent.winfo_rooty()
                pw = parent.winfo_width()
                ph = parent.winfo_height()
                x = px + (pw - w) // 2
                y = py + (ph - h) // 2
            except Exception:
                x = (sw - w) // 2
                y = (sh - h) // 2
        else:
            x = (sw - w) // 2
            y = (sh - h) // 2
        x = max(16, min(x, sw - w - 16))
        y = max(16, min(y, sh - h - 40))
        win.geometry(f"{w}x{h}+{x}+{y}")
        win.update_idletasks()
        if sys.platform == "win32":
            try:
                hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
                is_dark = ctypes.c_int(0 if (cfg.data.get("theme") == "Light" and not cfg.is_christmas_mode()) else 1)
                for attr_id in (20, 19):
                    try:
                        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr_id, ctypes.byref(is_dark), 4)
                    except Exception:
                        pass
            except Exception:
                pass
        win.deiconify()
        win.lift()
        try:
            win.focus_force()
        except Exception:
            pass
        if grab:
            try:
                win.grab_set()
            except Exception:
                pass
        win.after(20, lambda: sync_ctk_layout(win))
    except Exception:
        try:
            win.deiconify()
        except Exception:
            pass


class AppLogger:
    def __init__(self):
        self._lock = threading.Lock()
        self.logs: list[str] = []
        self.active_tab: str = "startup"
        self.session_start: float = time.time()
        self._session_file = os.path.join(APP_DATA_DIR, "session_detailed.log")
        self._init_session_header()

    def _collect_system_header(self) -> list[str]:
        lines = [
            "========================================================================",
            "  PS2MANAGER - LOG DETALHADO DE SESSÃO (DIAGNÓSTICO COMPLETO)",
            "========================================================================",
            f"Início da Sessão : {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(self.session_start))}",
            f"Versão App       : V1.11 ({'EXE Compilado' if getattr(sys, 'frozen', False) else 'Script Python'})",
            f"PID              : {os.getpid()}",
            f"Sistema          : {platform.system()} {platform.release()} ({platform.version()})",
            f"Arquitetura      : OS={get_system_arch()} | Python={get_python_arch()} ({platform.python_version()})",
            f"Legacy Windows   : {is_legacy_windows()}",
            f"Diretório Base   : {BASE_DIR}",
            f"Diretório Dados  : {APP_DATA_DIR}",
        ]
        try:
            vm = psutil.virtual_memory()
            lines.append(
                f"CPU / RAM        : {psutil.cpu_count(logical=True)} threads | "
                f"RAM Total: {vm.total / (1024**3):.2f} GB | Livre: {vm.available / (1024**3):.2f} GB ({vm.percent:.1f}% uso)"
            )
        except Exception:
            pass
        lines.append("========================================================================")
        return lines

    def _init_session_header(self):
        hdr = self._collect_system_header()
        with self._lock:
            self.logs.extend(hdr)
            try:
                with open(self._session_file, "w", encoding="utf-8") as f:
                    f.write("\n".join(hdr) + "\n")
            except Exception:
                pass
        self.log("PS2Manager V1.11 inicializado e monitorando eventos detalhados", "INFO", component="BOOT")

    def set_active_tab(self, tab_key: str):
        prev = self.active_tab
        self.active_tab = str(tab_key or "unknown")
        if prev != self.active_tab:
            self.log(f"Troca de aba: {prev} -> {self.active_tab}", "NAV", component="UI")

    def log(self, msg, level="INFO", component="APP", details=None):
        now = time.time()
        ms = int((now - int(now)) * 1000)
        timestamp = f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now))}.{ms:03d}"
        th_name = threading.current_thread().name
        det_str = ""
        if isinstance(details, dict) and details:
            pairs = []
            for k, v in details.items():
                val_s = str(v).replace("\n", " ").strip()
                if len(val_s) > 180:
                    val_s = val_s[:177] + "..."
                pairs.append(f"{k}={val_s}")
            det_str = " | " + ", ".join(pairs)
        entry = f"[{timestamp}] [{str(level).upper():<5}] [{th_name}] [Tab:{self.active_tab}] [{component}] {msg}{det_str}"
        with self._lock:
            self.logs.append(entry)
            if len(self.logs) > 4000:
                del self.logs[20:520]
            try:
                with open(self._session_file, "a", encoding="utf-8") as f:
                    f.write(entry + "\n")
            except Exception:
                pass
        try:
            print(entry)
        except Exception:
            pass

    def log_event(self, component: str, action: str, **details):
        self.log(action, level="EVENT", component=component, details=details if details else None)

    def _runtime_snapshot(self) -> list[str]:
        uptime = max(0.0, time.time() - self.session_start)
        snap = [
            "",
            "--- SNAPSHOT DO SISTEMA NO MOMENTO DO RELATÓRIO ---",
            f"Uptime da Sessão : {uptime:.1f}s",
            f"Aba Ativa        : {self.active_tab}",
            f"Transfer Busy    : {TransferLockManager.is_busy() if 'TransferLockManager' in globals() else 'N/A'}",
            f"Threads Ativas   : {threading.active_count()} ({', '.join(t.name for t in threading.enumerate()[:12])})",
        ]
        try:
            proc = psutil.Process(os.getpid())
            rss_mb = proc.memory_info().rss / (1024 * 1024)
            vm = psutil.virtual_memory()
            snap.append(f"Memória Processo : {rss_mb:.1f} MB RSS | RAM Livre OS: {vm.available / (1024**3):.2f} GB")
        except Exception:
            pass
        try:
            if "db" in globals():
                c = db.config
                snap.append(
                    f"Config Ativa     : theme={c.get('theme')} | lang={c.get('language')} | "
                    f"potato={c.get('laptop_mode')} | anim={c.get('animations')} | "
                    f"ps2={c.get('ps2_type')}/{c.get('ps2_model')} | lib_games={len(db.library)}"
                )
        except Exception:
            pass
        return snap

    def build_critical_report_log(self, source: str, error_text: str, tb_text: str = "") -> str:
        """
        Returns the ENTIRE detailed session log up to the crash/failure point,
        with the exact error wrapped inside:
            ------ERRO AQUI-------
            (erro)
            ------FIM DO ERRO-------
        """
        err_clean = str(error_text or "Erro desconhecido").strip()
        tb_clean = str(tb_text or "").strip()
        ts_now = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        th_name = threading.current_thread().name

        err_lines = [
            "------ERRO AQUI-------",
            f"Timestamp   : {ts_now}",
            f"Origem      : {source}",
            f"Aba Ativa   : {self.active_tab}",
            f"Thread      : {th_name}",
            f"Erro        : {err_clean}",
        ]
        if tb_clean and tb_clean != "NoneType: None":
            err_lines.append("Traceback Completo:")
            err_lines.append(tb_clean)
        err_lines.append("------FIM DO ERRO-------")
        err_block = "\n".join(err_lines)

        with self._lock:
            self.logs.append(err_block)
            try:
                with open(self._session_file, "a", encoding="utf-8") as f:
                    f.write("\n" + err_block + "\n")
            except Exception:
                pass
            full_lines = list(self.logs)

        full_lines.extend(self._runtime_snapshot())
        return "\n".join(full_lines)

    def get_full_log_text(self) -> str:
        with self._lock:
            lines = list(self.logs)
        lines.extend(self._runtime_snapshot())
        return "\n".join(lines)

    def export(self):
        try:
            desktop = os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "Desktop")
            os.makedirs(desktop, exist_ok=True)
            filename = os.path.join(desktop, f"PS2Manager_Diagnostic_Report_{int(time.time())}.log")
            with open(filename, "w", encoding="utf-8") as f:
                f.write(self.get_full_log_text())
            self.log(f"Log diagnóstico exportado para: {filename}", "INFO", component="LOGGER")
            return filename
        except Exception:
            return None


sys_logger = AppLogger()

try:
    import winsound
    SOUND_SUPPORT = True
except Exception:
    SOUND_SUPPORT = False

try:
    os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = "hide"
    import pygame
    pygame.mixer.init()
    PYGAME_SUPPORT = True
except Exception:
    PYGAME_SUPPORT = False

try:
    import lz4.block
    LZ4_SUPPORT = True
except Exception:
    LZ4_SUPPORT = False

try:
    import pycdlib
    PYCDLIB_SUPPORT = True
except Exception:
    PYCDLIB_SUPPORT = False

try:
    from PIL import Image
    PIL_SUPPORT = True
except Exception:
    PIL_SUPPORT = False

try:
    import win32com.client
    WIN32COM_SUPPORT = True
except Exception:
    WIN32COM_SUPPORT = False

APP_NAME = "PS2 MANAGER"
APP_VERSION = "V1.11"
APP_BUILTIN_PATCH_LEVEL = 1
VERSION_COLOR_CODE = '9'

THEMES = {
    "Natal": {
        "bg_main": "#0C1512", "bg_sidebar": "#080F0C", "card_base": "#13201B",
        "card_hover": "#1B2E27", "accent": "#C92A3E", "accent_hover": "#A51F30",
        "text_main": "#F0F6F3", "text_muted": "#8FA79D", "success": "#249F62",
        "warning": "#E2AF3B", "danger": "#DF4444", "border": "#22382F",
        "chip_bg": "#1A2B24", "highlight": "#ECC25A"
    },
    "Midnight Neon": {
        "bg_main": "#111419", "bg_sidebar": "#0C0E12", "card_base": "#171B22",
        "card_hover": "#202631", "accent": "#236CE0", "accent_hover": "#1B58BC",
        "text_main": "#E6EAF2", "text_muted": "#858F9E", "success": "#1F9D55",
        "warning": "#D48817", "danger": "#CF3A3A", "border": "#242A35",
        "chip_bg": "#1D232E", "highlight": "#5C9EFF"
    },
    "PS2 Classic": {
        "bg_main": "#0E1117", "bg_sidebar": "#090B10", "card_base": "#141923",
        "card_hover": "#1D2433", "accent": "#2171E5", "accent_hover": "#1A5DC2",
        "text_main": "#EDF1F8", "text_muted": "#8793A8", "success": "#1F9D55",
        "warning": "#D48817", "danger": "#CF3A3A", "border": "#222B3B",
        "chip_bg": "#1A2230", "highlight": "#6BA7FF"
    },
    "Dark": {
        "bg_main": "#141416", "bg_sidebar": "#0E0E10", "card_base": "#1B1B1F",
        "card_hover": "#25252B", "accent": "#2B72D6", "accent_hover": "#215DB3",
        "text_main": "#E8E9EC", "text_muted": "#8E929B", "success": "#1F9D55",
        "warning": "#D48817", "danger": "#CF3A3A", "border": "#2A2A32",
        "chip_bg": "#222229", "highlight": "#6EA8F8"
    },
    "Ocean": {
        "bg_main": "#0F161E", "bg_sidebar": "#0A1016", "card_base": "#15202B",
        "card_hover": "#1D2B39", "accent": "#0E86B8", "accent_hover": "#0B6E99",
        "text_main": "#ECF2F7", "text_muted": "#8396A9", "success": "#189989",
        "warning": "#D48817", "danger": "#D13B4F", "border": "#223243",
        "chip_bg": "#1B2836", "highlight": "#4CB7E6"
    },
    "Obsidian": {
        "bg_main": "#0C0C0E", "bg_sidebar": "#08080A", "card_base": "#141417",
        "card_hover": "#1E1E24", "accent": "#C92A3E", "accent_hover": "#A82132",
        "text_main": "#EFEFF2", "text_muted": "#92929D", "success": "#1F9D55",
        "warning": "#C78A18", "danger": "#CF3A3A", "border": "#25252C",
        "chip_bg": "#1C1C22", "highlight": "#E85C6E"
    },
    "Light": {
        "bg_main": "#F3F4F6", "bg_sidebar": "#E8EAEE", "card_base": "#FFFFFF",
        "card_hover": "#EFF1F5", "accent": "#1B5FD1", "accent_hover": "#154EB0",
        "text_main": "#16191F", "text_muted": "#5C6472", "success": "#168043",
        "warning": "#B4690E", "danger": "#C02D2D", "border": "#D2D7E0",
        "chip_bg": "#E6EAF0", "highlight": "#1B5FD1"
    }
}

ANIM_STYLES = ["Slide", "Rise", "Zoom", "Step"]

LANGS = {"EN": 0, "PT_BR": 1, "PT": 2, "ES": 3, "RU": 4, "JA": 5}

TRANSLATIONS = {
    "nav_sec_main": ["GENERAL", "INÍCIO", "INÍCIO", "INICIO", "ГЛАВНАЯ", "ホーム"],
    "nav_sec_install": ["INSTALLATION", "INSTALAÇÃO", "INSTALAÇÃO", "INSTALACIÓN", "УСТАНОВКА", "インストール"],
    "nav_sec_media": ["OPL & MEDIA", "OPL & MÍDIA", "OPL & MÉDIA", "OPL Y MEDIOS", "OPL И МЕДИА", "OPL・メディア"],
    "nav_sec_disk": ["DISC & TOOLS", "DISCO & FERRAMENTAS", "DISCO & FERRAMENTAS", "DISCO Y HERRAMIENTAS", "ДИСК И УТИЛИТЫ", "ディスク・ツール"],
    "nav_sec_tools": ["TOOLS", "FERRAMENTAS", "FERRAMENTAS", "HERRAMIENTAS", "ИНСТРУМЕНТЫ", "ツール"],
    "tab_dash": ["Overview", "Painel Geral", "Painel Geral", "Panel General", "Обзор", "概要"],
    "tab_lib": ["Game Library", "Biblioteca", "Biblioteca", "Biblioteca", "Библиотека", "ライブラリ"],
    "tab_iso_dl": ["Download ISOs", "Baixar ISOs", "Descarregar ISOs", "Descargar ISOs", "Скачать ISO", "ISOダウンロード"],
    "tab_install": ["Install ISO", "Instalar ISO", "Instalar ISO", "Instalar ISO", "Установить ISO", "ISO転送"],
    "tab_archive_inst": ["Install Archive", "Extrair e Instalar", "Extrair e Instalar", "Extraer e Instalar", "Из архива на USB", "圧縮ファイル転送"],
    "tab_batch": ["Batch Queue", "Fila em Lote", "Fila por Lotes", "Cola por Lotes", "Пакетная очередь", "一括キュー"],
    "tab_usb": ["USB & Defrag", "Otimizador USB", "Otimizador USB", "Optimizador USB", "USB и Дефраг", "USB管理・最適化"],
    "tab_opl_cfg": ["OPL Modes & GSM", "Configurações OPL", "Configurações OPL", "Ajustes OPL y GSM", "Режимы OPL и GSM", "OPL互換・GSM設定"],
    "tab_art": ["OPL Artwork", "Capas & Artes OPL", "Capas & Artes OPL", "Carátulas OPL", "Обложки OPL", "OPLアート取得"],
    "tab_mc": ["Memory Card", "Memory Card", "Cartão de Memória", "Memory Card", "Карта памяти", "メモリーカード"],
    "tab_emu": ["PCSX2 Runner", "Emulador PCSX2", "Emulador PCSX2", "Emulador PCSX2", "Эмулятор PCSX2", "PCSX2テスト"],
    "tab_burn": ["DVD Burner", "Gravador de DVD", "Gravador de DVD", "Grabar DVD", "Запись DVD", "DVD書き込み"],
    "sub_clone": ["  Clone Drive", "  Clonar Pendrive", "  Clonar Unidade", "  Clonar Unidad", "  Клонировать диск", "  ドライブ複製"],
    "tab_mig": ["Clone & Format", "Clonar & Formatar", "Clonar & Formatar", "Clonar y Formatear", "Клон и Формат", "複製・フォーマット"],
    "tab_apps": ["OPL Apps (.ELF)", "Aplicativos ELF", "Aplicações ELF", "Aplicaciones ELF", "OPL Приложения", "OPLアプリ (.ELF)"],
    "tab_iso": ["ISO / ZSO Studio", "Estúdio ISO / ZSO", "Estúdio ISO / ZSO", "Estudio ISO / ZSO", "Студия ISO / ZSO", "ISO / ZSOツール"],
    "tab_pops": ["PS1 POPStarter (.VCD)", "PS1 POPStarter (.VCD)", "PS1 POPStarter (.VCD)", "PS1 POPStarter (.VCD)", "PS1 POPStarter (.VCD)", "PS1 POPStarter (.VCD)"],
    "tab_rip": ["Optical Disc Rip", "Leitor de Disco (RIP)", "Leitor de Disco (RIP)", "Lector de Disco (RIP)", "Привод DVD/CD", "光学ディスク抽出"],
    "tab_util": ["USBUtil Split", "USBUtil (Dividir)", "USBUtil (Dividir)", "USBUtil (Dividir)", "USBUtil (Разделение)", "USBUtil分割"],
    "tab_disc": ["Disc Inspector", "Analisador de Disco", "Analisador de Disco", "Analizador de Disco", "Анализатор диска", "ディスク検査"],
    "tab_set": ["Preferences", "Configurações", "Definições", "Ajustes", "Настройки", "環境設定"],
    "tab_more": ["Advanced Tools  ›", "Mais Ferramentas  ›", "Mais Ferramentas  ›", "Más Herramientas  ›", "Инструменты  ›", "高度なツール  ›"],
    "tab_patcher": ["16:9 & NTSC Patcher", "Patcher 16:9 & NTSC", "Patcher 16:9 & NTSC", "Parche 16:9 y NTSC", "Патчер 16:9 и NTSC", "16:9・NTSCパッチ"],
    "tab_cht": ["Cheats (.CHT)", "Cheats (.CHT)", "Cheats (.CHT)", "Cheats (.CHT)", "Читы (.CHT)", "チート管理 (.CHT)"],
    "tab_apa": ["APA HDD Explorer", "Explorador HDD APA", "Explorador HDD APA", "Explorador HDD APA", "Проводник APA HDD", "APA HDD管理"],

    "btn_back": ["‹  Main Menu", "‹  Menu Principal", "‹  Menu Principal", "‹  Menú Principal", "‹  Главное меню", "‹  メインメニュー"],
    "btn_select": ["Select...", "Selecionar...", "Selecionar...", "Seleccionar...", "Выбрать...", "選択..."],
    "btn_browse": ["Browse...", "Procurar...", "Procurar...", "Examinar...", "Обзор...", "参照..."],
    "btn_cancel": ["Cancel", "Cancelar", "Cancelar", "Cancelar", "Отмена", "キャンセル"],
    "btn_close": ["Close", "Fechar", "Fechar", "Cerrar", "Закрыть", "閉じる"],
    "btn_refresh": ["Refresh", "Atualizar", "Atualizar", "Actualizar", "Обновить", "更新"],
    "btn_save": ["Save", "Salvar", "Guardar", "Guardar", "Сохранить", "保存"],
    "btn_open_folder": ["Open Folder", "Abrir Pasta", "Abrir Pasta", "Abrir Carpeta", "Открыть папку", "フォルダを開く"],
    "confirm": ["Confirm", "Confirmar", "Confirmar", "Confirmar", "Подтверждение", "確認"],
    "success": ["Success", "Sucesso", "Sucesso", "Éxito", "Успешно", "成功"],
    "error": ["Error", "Erro", "Erro", "Error", "Ошибка", "エラー"],
    "warning": ["Warning", "Aviso", "Aviso", "Aviso", "Предупреждение", "警告"],
    "warn_title": ["Important Warning", "Aviso Importante", "Aviso Importante", "Aviso Importante", "Важное предупреждение", "重要なお知らせ"],

    # Dashboard
    "dash_sub": ["Overview of your PlayStation 2 library, connected OPL drives, and quick actions.", "Visão geral da sua biblioteca de PS2, pendrives OPL conectados e atalhos rápidos.", "Visão geral da sua biblioteca PS2, unidades OPL ligadas e atalhos rápidos.", "Resumen de tu biblioteca de PS2, unidades OPL conectadas y accesos rápidos.", "Обзор вашей библиотеки PS2, подключенных накопителей OPL и быстрых действий.", "PS2ライブラリ、接続中のOPLドライブ、クイックアクションの概要。"],
    "dash_games": ["LIBRARY GAMES", "JOGOS NA BIBLIOTECA", "JOGOS NA BIBLIOTECA", "JUEGOS EN BIBLIOTECA", "ИГР В БИБЛИОТЕКЕ", "登録済みゲーム"],
    "dash_usb": ["CONNECTED DRIVES", "UNIDADES CONECTADAS", "UNIDADES LIGADAS", "UNIDADES CONECTADAS", "ПОДКЛЮЧЕННЫЕ ДИСКИ", "接続ドライブ"],
    "dash_size": ["TOTAL LIBRARY SIZE", "TAMANHO DA BIBLIOTECA", "TAMANHO DA BIBLIOTECA", "TAMAÑO TOTAL", "ОБЩИЙ РАЗМЕР", "合計容量"],
    "dash_console": ["CONSOLE PROFILE", "MEU CONSOLE PS2", "A MINHA CONSOLA PS2", "PERFIL CONSOLA", "ПРОФИЛЬ КОНСОЛИ", "本体プロファイル"],
    "dash_quick": ["QUICK ACTIONS", "ATALHOS RÁPIDOS", "ATALHOS RÁPIDOS", "ACCIONES RÁPIDAS", "БЫСТРЫЕ ДЕЙСТВИЯ", "クイックアクション"],
    "dash_storage": ["CONNECTED OPL STORAGE", "DISPOSITIVOS OPL CONECTADOS", "DISPOSITIVOS OPL LIGADOS", "UNIDADES OPL CONECTADAS", "ПОДКЛЮЧЕННЫЕ НАКОПИТЕЛИ OPL", "接続中のOPLストレージ"],
    "dash_no_usb": ["Connect a FAT32 or exFAT USB drive to manage OPL games.", "Conecte um pendrive ou HD USB (FAT32 / exFAT) para gerenciar seus jogos do OPL.", "Ligue uma pen USB ou disco (FAT32 / exFAT) para gerir os seus jogos do OPL.", "Conecta una unidad USB FAT32 o exFAT para gestionar juegos OPL.", "Подключите USB-накопитель FAT32 или exFAT для управления играми OPL.", "FAT32またはexFATのUSBドライブを接続してOPLゲームを管理します。"],

    # Biblioteca
    "lib_sub": ["Manage your PS2 ISO/ZSO games, inspect IDs, configure GSM, or send to USB.", "Gerencie seus jogos ISO/ZSO, verifique IDs, ajuste GSM ou envie para o pendrive.", "Gira os seus jogos ISO/ZSO, verifique IDs, ajuste GSM ou envie para a pen USB.", "Gestiona tus juegos ISO/ZSO, revisa IDs, ajusta GSM o envía al USB.", "Управляйте играми ISO/ZSO, проверяйте ID, настраивайте GSM или копируйте на USB.", "ISO/ZSOゲームの管理、ID確認、GSM設定、USB転送を行います。"],
    "lib_scan": ["+ SCAN FOLDER", "+ ESCANEAR PASTA", "+ VERIFICAR PASTA", "+ ESCANEAR CARPETA", "+ СКАНИРОВАТЬ ПАПКУ", "+ フォルダをスキャン"],
    "lib_add_iso": ["+ ADD FILE", "+ ADICIONAR JOGO", "+ ADICIONAR JOGO", "+ AÑADIR JUEGO", "+ ДОБАВИТЬ ФАЙЛ", "+ ゲーム追加"],
    "lib_search": ["Search game by title, ID, or region...", "Pesquisar jogo por nome, ID ou região...", "Pesquisar jogo por nome, ID ou região...", "Buscar juego por título, ID o región...", "Поиск по названию, ID или региону...", "タイトル・ID・リージョンで検索..."],
    "lib_empty": ["No games in library yet. Click '+ SCAN FOLDER' to add your ISOs/ZSOs.", "Nenhum jogo na biblioteca ainda. Clique em '+ ESCANEAR PASTA' para adicionar suas ISOs.", "Nenhum jogo na biblioteca. Clique em '+ VERIFICAR PASTA' para adicionar as suas ISOs.", "No hay juegos en la biblioteca. Haz clic en '+ ESCANEAR CARPETA'.", "Библиотека пуста. Нажмите '+ СКАНИРОВАТЬ ПАПКУ' для добавления ISO.", "ライブラリにゲームがありません。「+ フォルダをスキャン」から追加してください。"],
    "lib_scan_done": ["Scan complete!", "Escaneamento concluído!", "Verificação concluída!", "¡Escaneo completado!", "Сканирование завершено!", "スキャン完了！"],
    "lib_btn_close": ["CLOSE", "FECHAR", "FECHAR", "CERRAR", "ЗАКРЫТЬ", "閉じる"],
    "lib_btn_test": ["TEST ON PCSX2", "TESTAR NO PCSX2", "TESTAR NO PCSX2", "PROBAR EN PCSX2", "ТЕСТ В PCSX2", "PCSX2でテスト"],
    "lib_btn_inst": ["INSTALL TO USB", "INSTALAR NO PENDRIVE", "INSTALAR NA PEN USB", "INSTALAR EN USB", "УСТАНОВИТЬ НА USB", "USBに転送"],
    "lib_btn_cfg": ["OPL MODES / CFG", "MODOS OPL / CFG", "MODOS OPL / CFG", "MODOS OPL / CFG", "РЕЖИМЫ OPL / CFG", "OPLモード設定"],
    "lib_btn_rem": ["REMOVE", "REMOVER", "REMOVER", "ELIMINAR", "УДАЛИТЬ", "削除"],
    "msg_remove_confirm": ["Do you want to remove this game from the library view?", "Deseja remover este jogo da visualização da biblioteca?", "Deseja remover este jogo da biblioteca?", "¿Deseas eliminar este juego de la biblioteca?", "Удалить эту игру из списка библиотеки?", "このゲームをライブラリ表示から削除しますか？"],
    "cfg_vid": ["Video Output Mode:", "Modo de Saída de Vídeo:", "Modo de Saída de Vídeo:", "Modo de Video:", "Режим видеовыхода:", "ビデオ出力モード:"],
    "cfg_res": ["GSM Resolution Override:", "Resolução Forçada GSM:", "Resolução Forçada GSM:", "Resolución GSM:", "Разрешение GSM:", "GSM解像度指定:"],
    "cfg_save": ["SAVE CONFIG", "SALVAR CONFIG", "GUARDAR CONFIG", "GUARDAR CFG", "СОХРАНИТЬ", "設定保存"],
    "cfg_succ": ["Config saved successfully at:", "Configuração salva com sucesso em:", "Configuração guardada com sucesso em:", "Configuración guardada en:", "Конфигурация успешно сохранена в:", "設定が保存されました:"],

    # Instalação unificada no USB (1-Clique, Lote e USBUtil)
    "inst_sub": ["Install single games, process a batch queue, or split >4GB ISOs for FAT32 drives.", "Instale jogos individuais, processe vários em fila ou divida ISOs >4GB para FAT32.", "Instale jogos individuais, processe uma fila ou divida ISOs >4GB para FAT32.", "Instala juegos individuales, procesa colas por lotes o divide ISOs >4GB para FAT32.", "Одиночная установка, пакетная очередь или разделение ISO >4 ГБ для FAT32.", "単体インストール、一括キュー処理、FAT32用4GB超ISO分割を統合。"],
    "inst_mode_single": ["1-Click Install", "Instalação 1-Clique", "Instalação 1-Clique", "Instalación 1-Clic", "В 1 клик", "1クリック転送"],
    "inst_mode_batch": ["Batch Queue", "Fila em Lote", "Fila por Lotes", "Cola por Lotes", "Очередь", "一括キュー"],
    "inst_mode_split": ["USBUtil Split (FAT32)", "Dividir >4GB (USBUtil)", "Dividir >4GB (USBUtil)", "Dividir >4GB (USBUtil)", "USBUtil (FAT32)", "USBUtil分割"],
    "inst_step1": ["1. Select ISO / Game File:", "1. Selecione o arquivo ISO / Jogo:", "1. Selecione o ficheiro ISO / Jogo:", "1. Seleccione archivo ISO / Juego:", "1. Выберите файл ISO / Игру:", "1. ISO / ゲームファイルを選択:"],
    "inst_step2": ["2. Game Title (Max 32 chars):", "2. Nome do Jogo (Máx 32 caracteres):", "2. Nome do Jogo (Máx 32 caracteres):", "2. Nombre del Juego (Máx 32):", "2. Название игры (до 32 симв.):", "2. ゲーム名（最大32文字）:"],
    "inst_step3": ["3. Target USB Drive:", "3. Dispositivo USB de Destino:", "3. Dispositivo USB de Destino:", "3. Unidad USB Destino:", "3. Целевой USB накопитель:", "3. 対象USBドライブ:"],
    "inst_auto_art": ["Automatically download cover art for OPL", "Baixar capa automaticamente para o OPL", "Descarregar capa automaticamente para o OPL", "Descargar carátula para OPL automáticamente", "Автоматически скачать обложку для OPL", "OPL用ジャケット画像を自動取得"],
    "inst_btn": ["INSTALL GAME TO USB", "INICIAR INSTALAÇÃO NO PENDRIVE", "INICIAR INSTALAÇÃO NA PEN USB", "INSTALAR JUEGO EN USB", "УСТАНОВИТЬ ИГРУ НА USB", "USBにゲームをインストール"],
    "inst_ready": ["Ready to install.", "Pronto para instalar.", "Pronto a instalar.", "Listo para instalar.", "Готов к установке.", "インストールの準備ができました。"],
    "inst_err_select": ["Please select an ISO file and target USB drive.", "Selecione o arquivo ISO e o pendrive de destino.", "Selecione o ficheiro ISO e a pen USB de destino.", "Seleccione el archivo ISO y la unidad USB.", "Выберите файл ISO и целевой накопитель USB.", "ISOファイルと対象USBドライブを選択してください。"],
    "inst_err_nodrive": ["No USB drive detected", "Nenhum pendrive detectado", "Nenhuma pen USB detetada", "Ningún USB detectado", "USB не обнаружен", "USBドライブ未検出"],
    "inst_starting": ["Starting installation to USB drive...", "Iniciando instalação no pendrive...", "A iniciar a instalação na pen USB...", "Iniciando instalación en USB...", "Запуск установки на USB...", "USBへのインストールを開始中..."],
    "inst_done": ["Installation completed successfully!", "Instalação concluída com sucesso!", "Instalação concluída com sucesso!", "¡Instalación completada con éxito!", "Установка успешно завершена!", "インストールが正常に完了しました！"],
    "inst_succ_msg": ["Game installed successfully to USB drive!", "Jogo instalado com sucesso no pendrive!", "Jogo instalado com sucesso na pen USB!", "¡Juego instalado con éxito en USB!", "Игра успешно установлена на USB!", "ゲームがUSBに正常にインストールされました！"],
    "inst_err_fail": ["Installation failed:", "Falha na instalação:", "Falha na instalação:", "Fallo en la instalación:", "Ошибка установки:", "インストールに失敗しました:"],

    # Fila em Lote
    "batch_add": ["+ ADD FILES", "+ ADICIONAR ISOS", "+ ADICIONAR ISOS", "+ AÑADIR ISOS", "+ ДОБАВИТЬ ФАЙЛЫ", "+ ファイル追加"],
    "batch_folder": ["+ ADD FOLDER", "+ ADICIONAR PASTA", "+ ADICIONAR PASTA", "+ AÑADIR CARPETA", "+ ДОБАВИТЬ ПАПКУ", "+ フォルダ追加"],
    "batch_clear": ["CLEAR", "LIMPAR", "LIMPAR", "LIMPIAR", "ОЧИСТИТЬ", "クリア"],
    "batch_start": ["PROCESS ENTIRE QUEUE", "INSTALAR TODA A FILA", "INSTALAR TODA A FILA", "PROCESAR TODA LA COLA", "УСТАНОВИТЬ ВСЮ ОЧЕРЕДЬ", "キューを一括インストール"],
    "batch_prog_total": ["Overall Queue Progress:", "Progresso Geral da Fila:", "Progresso Geral da Fila:", "Progreso General de la Cola:", "Общий прогресс очереди:", "キュー全体の進捗:"],
    "batch_prog_cur": ["Current Game Progress:", "Progresso do Jogo Atual:", "Progresso do Jogo Atual:", "Progreso del Juego Actual:", "Прогресс текущей игры:", "現在のゲームの進捗:"],
    "batch_empty": ["Queue is empty. Add ISO/ZSO files or folders above.", "Fila vazia. Adicione arquivos ISO/ZSO ou pastas acima.", "Fila vazia. Adicione ficheiros ISO/ZSO ou pastas acima.", "Cola vacía. Agregue archivos o carpetas arriba.", "Очередь пуста. Добавьте файлы или папки выше.", "キューは空です。上部のボタンからファイルまたはフォルダを追加してください。"],
    "batch_warn_empty": ["Please add games to the queue first.", "Adicione jogos à fila primeiro.", "Adicione jogos à fila primeiro.", "Agregue juegos a la cola primero.", "Сначала добавьте игры в очередь.", "最初にキューにゲームを追加してください。"],
    "batch_err_nodrive": ["Please select a target USB drive.", "Selecione a unidade USB de destino.", "Selecione a unidade USB de destino.", "Seleccione la unidad USB de destino.", "Выберите целевой накопитель USB.", "対象USBドライブを選択してください。"],
    "batch_done_title": ["Batch Complete", "Fila Finalizada", "Fila Finalizada", "Cola Completada", "Очередь завершена", "一括処理完了"],
    "batch_done_msg": ["All queued games have been processed!", "Todos os jogos da fila foram processados!", "Todos os jogos da fila foram processados!", "¡Todos los juegos han sido procesados!", "Все игры из очереди успешно обработаны!", "キュー内のすべてのゲームが処理されました！"],

    "usb_sub": ["Manage OPL folder structure, verify MD5/SHA-1 hashes, and fix USB game fragmentation.", "Gerencie pastas do OPL, verifique integridade MD5/SHA-1 e corrija fragmentação (Anti-Tela Preta).", "Gira pastas do OPL, verifique hashes MD5/SHA-1 e corrija a fragmentação USB (Anti-Ecrã Preto).", "Gestiona carpetas OPL, verifica hashes y repara la fragmentación USB (Anti-Pantalla Negra).", "Структура папок OPL, проверка MD5/SHA-1 и дефрагментация игр (защита от черного экрана).", "OPLフォルダ管理、ハッシュ検証、USB断片化の解消（ブラックスクリーン対策）。"],
    "usb_mode_drives": ["OPL Drives & Folders", "Unidades & Estrutura OPL", "Unidades & Estrutura OPL", "Unidades y Carpetas OPL", "Диски и папки OPL", "ドライブ＆OPL構造"],
    "usb_mode_defrag": ["Anti-Black Screen (Defrag & Hash)", "Anti-Tela Preta (Fragmentação & Hash)", "Anti-Ecrã Preto (Fragmentação & Hash)", "Anti-Pantalla Negra (Defrag y Hash)", "Дефрагментация и Хеш", "断片化チェック＆最適化"],
    "usb_ref": ["REFRESH", "ATUALIZAR", "ATUALIZAR", "ACTUALIZAR", "ОБНОВИТЬ", "更新"],
    "usb_fix_btn": ["CREATE / FIX OPL FOLDERS", "CRIAR / REPARAR PASTAS OPL", "CRIAR / REPARAR PASTAS OPL", "CREAR CARPETAS OPL", "СОЗДАТЬ ПАПКИ OPL", "OPLフォルダを作成・修復"],
    "usb_fix_done": ["OPL folders verified & created!", "Estrutura de pastas do OPL criada/verificada com sucesso!", "Estrutura de pastas do OPL criada/verificada com sucesso!", "¡Carpetas OPL verificadas con éxito!", "Папки OPL успешно созданы!", "OPLフォルダ構造を作成・確認しました！"],
    "notif_usb_connected": ["USB Device Connected", "Dispositivo USB Conectado", "Dispositivo USB Ligado", "Dispositivo USB Conectado", "USB-накопитель подключен", "USBデバイスが接続されました"],
    "defrag_scan_btn": ["SCAN USB FRAGMENTATION", "ANALISAR FRAGMENTAÇÃO", "ANALISAR FRAGMENTAÇÃO", "ANALIZAR FRAGMENTACIÓN", "ПРОВЕРИТЬ ФРАГМЕНТАЦИЮ", "断片化をスキャン"],
    "defrag_fix_one": ["OPTIMIZE SELECTED", "DESFRAGMENTAR SELECIONADO", "DESFRAGMENTAR SELECIONADO", "OPTIMIZAR SELECCIONADO", "ОПТИМИЗИРОВАТЬ ВЫБРАННЫЙ", "選択項目を最適化"],
    "defrag_fix_all": ["OPTIMIZE ALL FRAGMENTED", "OTIMIZAR TODOS FRAGMENTADOS", "OTIMIZAR TODOS FRAGMENTADOS", "OPTIMIZAR TODOS", "ОПТИМИЗИРОВАТЬ ВСЕ", "断片化ファイルを一括最適化"],
    "defrag_hash_btn": ["VERIFY HASH (MD5/SHA1)", "VERIFICAR HASH (MD5/SHA1)", "VERIFICAR HASH (MD5/SHA1)", "VERIFICAR HASH (MD5/SHA1)", "ПРОВЕРИТЬ ХЕШ (MD5/SHA1)", "ハッシュ検証 (MD5/SHA1)"],
    "defrag_ok": ["CONTIGUOUS (1 Frag)", "ÍNTEGRO (1 Frag)", "ÍNTEGRO (1 Frag)", "ÓPTIMO (1 Frag)", "ЦЕЛЬНЫЙ (1 фрагм.)", "連続領域 (断片なし)"],
    "defrag_bad": ["FRAGMENTED ({n} Frags - Black Screen Risk!)", "FRAGMENTADO ({n} Frags - Risco Tela Preta!)", "FRAGMENTADO ({n} Frags - Risco Ecrã Preto!)", "FRAGMENTADO ({n} Frags - ¡Riesgo!)", "ФРАГМЕНТИРОВАН ({n} фрагм.!)", "断片化 ({n}個 - 起動不良の恐れ)"],
    "defrag_empty": ["Select a USB drive or OPL folder and click Scan to inspect game extents.", "Selecione o pendrive/pasta OPL acima e clique em Analisar Fragmentação.", "Selecione a pen USB/pasta OPL acima e clique em Analisar Fragmentação.", "Selecciona la unidad USB y haz clic en Analizar Fragmentación.", "Выберите USB-диск выше и нажмите Проверить фрагментацию.", "USBドライブを選択して「断片化をスキャン」をクリックしてください。"],
    "defrag_done": ["Optimization finished! Contiguous clusters rewritten.", "Otimização concluída! Arquivo regravado em blocos contínuos.", "Otimização concluída! Ficheiro regravado em blocos contínuos.", "¡Optimización completada en bloques contiguos!", "Оптимизация завершена! Кластеры перезаписаны последовательно.", "最適化が完了しました！連続クラスタとして再配置されました。"],

    "opl_cfg_sub": ["Configure per-game OPL Compatibility Modes (1–6), DMA, GSM HD Upscaling, and Widescreen.", "Configure Modos de Compatibilidade (1 a 6), DMA, GSM (480p/720p/1080i) e Widescreen por jogo.", "Configure Modos de Compatibilidade (1 a 6), DMA, GSM (480p/720p/1080i) e Widescreen por jogo.", "Configura Modos OPL (1 a 6), DMA, GSM HD y Widescreen para cada juego.", "Настройка режимов совместимости OPL (1–6), DMA, GSM и широкоэкранного режима.", "ゲーム別のOPL互換モード(1〜6)、DMA、GSM解像度、ワイド画面を設定します。"],
    "opl_target_root": ["OPL Drive / Folder:", "Pendrive / Pasta do OPL:", "Pen USB / Pasta do OPL:", "Unidad / Carpeta OPL:", "Диск / Папка OPL:", "OPLドライブ / フォルダ:"],
    "opl_game_sel": ["Detected Game:", "Jogo Detectado:", "Jogo Detetado:", "Juego Detectado:", "Обнаруженная игра:", "対象ゲーム:"],
    "opl_preset_lbl": ["Community Fix Preset:", "Preset de Correção Rápida:", "Predefinição de Correção:", "Preset de Compatibilidad:", "Готовый пресет:", "互換プリセット:"],
    "opl_modes_hdr": ["OPL COMPATIBILITY MODES (MODES 1–6)", "MODOS DE COMPATIBILIDADE DO OPL (1 A 6)", "MODOS DE COMPATIBILIDADE DO OPL (1 A 6)", "MODOS DE COMPATIBILIDAD OPL (1 A 6)", "РЕЖИМЫ СОВМЕСТИМОСТИ OPL (1–6)", "OPL互換性モード (モード1〜6)"],
    "opl_m1": ["Mode 1 — Accurate Reads (Fixes audio/loading glitches)", "Modo 1 — Leituras Precisas (Corrige falhas de áudio/loading)", "Modo 1 — Leituras Precisas (Corrige falhas de áudio/loading)", "Modo 1 — Lecturas Precisas (Corrige audio/carga)", "Режим 1 — Точное чтение (исправляет звук/загрузку)", "モード1 — 正確な読み込み（音声・ロード不具合修正）"],
    "opl_m2": ["Mode 2 — Synchronous Mode (Fixes freezes in cutscenes)", "Modo 2 — Modo Síncrono (Evita travamentos em cutscenes)", "Modo 2 — Modo Síncrono (Evita bloqueios em cutscenes)", "Modo 2 — Modo Síncrono (Evita cuelgues en videos)", "Режим 2 — Синхронный режим (против зависаний)", "モード2 — 同期モード（ムービーフリーズ対策）"],
    "opl_m3": ["Mode 3 — Unhook Syscalls (Fixes black screen after boot)", "Modo 3 — Desvincular Syscalls (Corrige tela preta pós-boot)", "Modo 3 — Desvincular Syscalls (Corrige ecrã preto pós-boot)", "Modo 3 — Desvincular Syscalls (Corrige pantalla negra)", "Режим 3 — Сброс Syscalls (против черного экрана)", "モード3 — Syscall解除（起動直後の暗転対策）"],
    "opl_m4": ["Mode 4 — Skip Videos / PSS (Fixes FMV stutter on USB)", "Modo 4 — Pular Vídeos PSS (Evita engasgos em CGs via USB)", "Modo 4 — Saltar Vídeos PSS (Evita lentidão em CGs via USB)", "Modo 4 — Saltar Videos PSS (Fluidez en USB)", "Режим 4 — Пропуск видео PSS (для медленных USB)", "モード4 — PSSムービースキップ（USB再生カクつき対策）"],
    "opl_m5": ["Mode 5 — Emulate DVD-DL (For DVD9 games like GoW II / GT4)", "Modo 5 — Emular DVD-DL (Para jogos DVD9 como GoW II / GT4)", "Modo 5 — Emular DVD-DL (Para jogos DVD9 como GoW II / GT4)", "Modo 5 — Emular DVD-DL (Para juegos DVD9: GoW II / GT4)", "Режим 5 — Эмуляция DVD-DL (для игр DVD9)", "モード5 — DVD-DLエミュレート（GoW2・GT4等のDVD9用）"],
    "opl_m6": ["Mode 6 — Disable IGR (In-Game Reset compatibility)", "Modo 6 — Desativar IGR (Corrige jogos incompatíveis com Reset)", "Modo 6 — Desativar IGR (Corrige incompatibilidade com Reset)", "Modo 6 — Desactivar IGR (Reinicio en juego)", "Режим 6 — Отключить IGR (совместимость)", "モード6 — IGR無効化（ゲーム内リセット競合回避）"],
    "opl_gsm_hdr": ["GSM VIDEO UPSCALER & WIDESCREEN", "VÍDEO GSM, WIDESCREEN & DMA", "VÍDEO GSM, WIDESCREEN & DMA", "VIDEO GSM, WIDESCREEN Y DMA", "ВИДЕО GSM, 16:9 И DMA", "GSM映像出力・ワイド画面・DMA"],
    "opl_enable_gsm": ["Enable GSM Video Override ($EnableGSM)", "Ativar Forçamento de Vídeo GSM ($EnableGSM)", "Ativar Forçamento de Vídeo GSM ($EnableGSM)", "Activar Video GSM ($EnableGSM)", "Включить GSM видео ($EnableGSM)", "GSM映像強制出力を有効化 ($EnableGSM)"],
    "opl_gsm_vmode": ["Target GSM Video Mode:", "Resolução / Sistema GSM:", "Resolução / Sistema GSM:", "Modo de Video GSM:", "Видеорежим GSM:", "GSM出力解像度モード:"],
    "opl_field_fix": ["GSM Field Flipping / VSync Fix", "Correção de Campo Entrelaçado (Field Fix)", "Correção de Campo Entrelaçado (Field Fix)", "Corrección de Campo GSM", "Исправление полей GSM", "GSMフィールド反転補正"],
    "opl_wide_chk": ["Enable PS2RD Widescreen / Cheats ($EnableCheat + 16:9 Flag)", "Ativar Flag Widescreen 16:9 + PS2RD ($EnableCheat)", "Ativar Flag Widescreen 16:9 + PS2RD ($EnableCheat)", "Activar Widescreen 16:9 + PS2RD ($EnableCheat)", "Включить 16:9 Widescreen + PS2RD ($EnableCheat)", "16:9ワイド設定＆PS2RD有効化 ($EnableCheat)"],
    "opl_dma_lbl": ["Transfer DMA Mode (HDD/SMB):", "Modo de Transferência DMA:", "Modo de Transferência DMA:", "Modo DMA:", "Режим DMA:", "DMA転送モード:"],
    "opl_load_btn": ["LOAD EXISTING .CFG", "CARREGAR .CFG", "CARREGAR .CFG", "CARGAR .CFG", "ЗАГРУЗИТЬ .CFG", "既存.CFG読込"],
    "opl_save_btn": ["SAVE GAME .CFG TO OPL", "SALVAR .CFG NO OPL", "GUARDAR .CFG NO OPL", "GUARDAR .CFG EN OPL", "СОХРАНИТЬ .CFG В OPL", "OPL用.CFGを保存"],

    "pops_sub": ["Converts PS1 .CUE/.BIN discs into POPStarter .VCD format and saves directly to your Downloads folder.", "Converte jogos de PS1 (.BIN/.CUE) para o formato .VCD do POPStarter e salva direto na sua pasta Downloads.", "Converte jogos PS1 (.BIN/.CUE) para o formato .VCD do POPStarter e guarda na sua pasta Transferências/Downloads.", "Convierte juegos de PS1 (.BIN/.CUE) a formato .VCD de POPStarter y lo guarda en tu carpeta Descargas.", "Конвертирует диски PS1 (.BIN/.CUE) в формат .VCD (POPStarter) и сохраняет прямо в папку Загрузки.", "PS1の.BIN/.CUEイメージをPOPStarter用.VCDに変換し、ダウンロードフォルダへ直接保存します。"],
    "pops_src": ["Select PS1 .CUE or .BIN Image:", "Selecione o arquivo .CUE ou .BIN de PS1:", "Selecione o ficheiro .CUE ou .BIN de PS1:", "Selecciona imagen .CUE o .BIN de PS1:", "Выберите образ PS1 (.CUE или .BIN):", "PS1の.CUEまたは.BINファイルを選択:"],
    "pops_name": ["Output .VCD Filename (saved in Downloads):", "Nome do arquivo .VCD (será salvo em Downloads):", "Nome do ficheiro .VCD (guardado em Downloads):", "Nombre del archivo .VCD (en Descargas):", "Имя файла .VCD (в папку Загрузки):", "出力.VCDファイル名（Downloadsに保存）:"],
    "pops_dest_note": ["Destination locked to User Downloads folder (does not install POPStarter ELFs):", "Destino automático na pasta Downloads do usuário (apenas converte para .VCD):", "Destino automático na pasta Downloads do utilizador (apenas converte para .VCD):", "Destino automático en la carpeta Descargas del usuario:", "Автоматическое сохранение в папку Загрузки пользователя:", "保存先はユーザーのDownloadsフォルダに固定されています（変換のみ）:"],
    "pops_btn": ["CONVERT TO .VCD IN DOWNLOADS", "CONVERTER PARA .VCD EM DOWNLOADS", "CONVERTER PARA .VCD EM DOWNLOADS", "CONVERTIR A .VCD EN DESCARGAS", "КОНВЕРТИРОВАТЬ В .VCD (ЗАГРУЗКИ)", ".VCDに変換してDownloadsへ保存"],
    "pops_done": ["PS1 .VCD created in your Downloads folder!", "Arquivo .VCD criado com sucesso na sua pasta Downloads!", "Ficheiro .VCD criado com sucesso na sua pasta Downloads!", "¡Archivo .VCD creado en tu carpeta Descargas!", "Файл .VCD успешно создан в папке Загрузки!", "Downloadsフォルダに.VCDファイルを作成しました！"],

    "patch_sub": ["Apply permanent 16:9 Widescreen (.pnach or auto), PAL 50Hz ➔ NTSC 60Hz video fix, IPS patches, and ESR unlock.", "Aplique Widescreen 16:9 definitivo, conversão PAL (50Hz) ➔ NTSC (60Hz), traduções IPS e desbloqueio ESR.", "Aplique Widescreen 16:9 definitivo, conversão PAL (50Hz) ➔ NTSC (60Hz), patches IPS e desbloqueio ESR.", "Aplica Widescreen 16:9 permanente, conversión PAL ➔ NTSC 60Hz, parches IPS y desbloqueo ESR.", "Постоянный патч 16:9 Widescreen, конвертер PAL ➔ NTSC 60 Гц, IPS патчи и снятие защиты ESR.", "恒久的な16:9ワイド化、PAL➔NTSC(60Hz)変換、IPSパッチ、ESRリージョン解除をISOへ直接適用します。"],
    "patch_iso": ["1. Source PS2 ISO Image:", "1. Imagem ISO Original de PS2:", "1. Imagem ISO Original de PS2:", "1. Imagen ISO Original de PS2:", "1. Исходный образ ISO PS2:", "1. 元のPS2 ISOイメージ:"],
    "patch_out": ["2. Output Patched ISO:", "2. Salvar Nova ISO Modificada Como:", "2. Guardar Nova ISO Modificada Como:", "2. Guardar ISO Modificada Como:", "2. Куда сохранить новый ISO:", "2. パッチ適用後のISO保存先:"],
    "patch_file": ["Optional Patch (.IPS or PCSX2 .PNACH):", "Patch Opcional (.IPS ou Widescreen .PNACH):", "Patch Opcional (.IPS ou Widescreen .PNACH):", "Parche Opcional (.IPS o .PNACH):", "Доп. патч (.IPS или .PNACH):", "追加パッチ（.IPS または .PNACH 任意）:"],
    "patch_wide": ["Permanent Widescreen 16:9 Patch (ELF Aspect / .pnach injection)", "Patch Permanente Widescreen 16:9 (Injeção direta no ELF da ISO)", "Patch Permanente Widescreen 16:9 (Injeção direta no ELF da ISO)", "Parche Permanente Widescreen 16:9 (Inyección ELF)", "Постоянный патч Widescreen 16:9 (в ELF образа)", "恒久16:9ワイドスクリーン化パッチ（ELF直接書換）"],
    "patch_ntsc": ["Convert Video PAL (50Hz) ➔ NTSC (60Hz) in Boot ELF", "Converter Vídeo PAL (50Hz) ➔ NTSC (60Hz) no ELF Principal", "Converter Vídeo PAL (50Hz) ➔ NTSC (60Hz) no ELF Principal", "Convertir Video PAL (50Hz) ➔ NTSC (60Hz) en ELF", "Конвертировать видео PAL (50 Гц) ➔ NTSC (60 Гц)", "映像方式をPAL(50Hz)からNTSC(60Hz)へ恒久変換"],
    "patch_reg": ["Remove Region Protection (ESR Disc Signature)", "Remover Trava de Região (Assinatura ESR)", "Remover Bloqueio de Região (Assinatura ESR)", "Quitar Bloqueo de Región (ESR)", "Снять региональную защиту (ESR)", "リージョンロック解除 (ESR署名)"],
    "patch_btn": ["BUILD PATCHED ISO", "GERAR ISO MODIFICADA", "GERAR ISO MODIFICADA", "GENERAR ISO PARCHEADA", "СОЗДАТЬ ПРОПАТЧЕННЫЙ ISO", "パッチ適用ISOを生成"],
    "patch_success": ["ISO patched successfully!", "ISO modificada com sucesso!", "ISO modificada com sucesso!", "¡ISO parcheada con éxito!", "Образ ISO успешно пропатчен!", "ISOへのパッチ適用が完了しました！"],

    "art_title": ["OPL Artwork Downloader", "Capas & Artes do OPL", "Capas & Artes do OPL", "Carátulas y Artes OPL", "Загрузчик графики OPL", "OPLアートダウンローダー"],
    "art_desc": ["Download full OPL art kits (Front/Back Cover, Disc, Background, Screenshot, Logo) with live preview.", "Baixe o kit completo de artes do OPL (Capa, Verso, Disco, Fundo, Print e Logo) com prévia visual.", "Descarregue o kit completo de artes do OPL (Capa, Verso, Disco, Fundo, Captura e Logo) com pré-visualização.", "Descarga el kit completo de artes OPL (Carátula, Reverso, Disco, Fondo, Captura, Logo) con vista previa.", "Полный набор графики OPL (обложки, диск, фон, скриншот, логотип) с предпросмотром.", "OPL用フルアートキット（表紙・裏面・ディスク・背景・スクショ・ロゴ）を一括取得＆プレビュー。"],
    "art_scan": ["1. Scan Games", "1. Escanear Jogos", "1. Verificar Jogos", "1. Escanear Juegos", "1. Сканировать игры", "1. ゲーム検出"],
    "art_dl": ["2. Download Selected Arts", "2. Baixar Kit de Artes", "2. Descarregar Artes", "2. Descargar Kit de Artes", "2. Скачать выбранные арты", "2. 選択アートを一括取得"],
    "art_preview_hdr": ["Artwork Preview", "Pré-visualização das Artes", "Pré-visualização das Artes", "Vista Previa de Artes", "Предпросмотр графики", "アートワーク・プレビュー"],
    "art_cov": ["Front Cover (_COV)", "Capa Frontal (_COV)", "Capa Frontal (_COV)", "Portada (_COV)", "Обложка (_COV)", "表面カバー (_COV)"],
    "art_cov2": ["Back Cover (_COV2)", "Capa Traseira (_COV2)", "Capa Traseira (_COV2)", "Contraportada (_COV2)", "Задняя обложка (_COV2)", "裏面カバー (_COV2)"],
    "art_disc": ["Disc Icon (_DISC)", "Disco / Mídia (_DISC)", "Disco / Multimédia (_DISC)", "Disco (_DISC)", "Диск (_DISC)", "ディスク画像 (_DISC)"],
    "art_bg": ["Background (_BG)", "Plano de Fundo (_BG)", "Plano de Fundo (_BG)", "Fondo (_BG)", "Фон (_BG)", "背景画像 (_BG)"],
    "art_scr": ["Screenshot (_SCR)", "Screenshot (_SCR)", "Captura (_SCR)", "Captura (_SCR)", "Скриншот (_SCR)", "スクリーンショット (_SCR)"],
    "art_lgo": ["Game Logo (_LGO)", "Logo do Jogo (_LGO)", "Logótipo (_LGO)", "Logo (_LGO)", "Логотип (_LGO)", "タイトルロゴ (_LGO)"],
    "art_no_img": ["No local image yet", "Sem imagem local", "Sem imagem local", "Sin imagen local", "Нет изображения", "画像なし"],
    "art_done": ["Artwork kit download completed!", "Download do kit de artes concluído!", "Descarregamento do kit de artes concluído!", "¡Descarga de artes completada!", "Загрузка графики завершена!", "アートキットのダウンロードが完了しました！"],

    "mc_sub": ["Manage PS2 saves (.psu import/export) and convert between PCSX2 (.ps2 ECC) and OPL VMC (.bin).", "Gerencie saves de PS2 (.psu) e converta cartões entre PCSX2 (.ps2 com ECC) e VMC do OPL (.bin).", "Gira gravações PS2 (.psu) e converta cartões entre PCSX2 (.ps2 com ECC) e VMC do OPL (.bin).", "Gestiona partidas PS2 (.psu) y convierte tarjetas entre PCSX2 (.ps2) y VMC de OPL (.bin).", "Управление сохранениями PS2 (.psu) и конвертация карт между PCSX2 (.ps2) и OPL VMC (.bin).", "PS2セーブデータ(.psu)の管理と、PCSX2(.ps2)⇄OPL VMC(.bin)の相互変換・新規作成。"],
    "mc_mode_exp": ["Save Explorer (.ps2 / .bin)", "Explorador de Saves (.ps2 / .bin)", "Explorador de Saves (.ps2 / .bin)", "Explorador de Saves (.ps2 / .bin)", "Проводник сохранений", "セーブデータ管理"],
    "mc_mode_conv": ["Converter & VMC Creator", "Conversor & Criador de VMC", "Conversor & Criador de VMC", "Conversor y Creador VMC", "Конвертер и создание VMC", "変換＆VMC新規作成"],
    "mc_open_card": ["OPEN CARD (.PS2 / .BIN)", "ABRIR CARTÃO (.PS2 / .BIN)", "ABRIR CARTÃO (.PS2 / .BIN)", "ABRIR TARJETA (.PS2 / .BIN)", "ОТКРЫТЬ КАРТУ (.PS2/.BIN)", "カードを開く (.PS2/.BIN)"],
    "mc_find_pcsx2": ["OPEN PCSX2 MEMCARDS", "PASTA MEMCARDS DO PCSX2", "PASTA MEMCARDS DO PCSX2", "CARPETA MEMCARDS PCSX2", "ПАПКА КАРТ PCSX2", "PCSX2カードフォルダ"],
    "mc_export_psu": ["EXPORT SAVE (.PSU)", "EXPORTAR SAVE (.PSU)", "EXPORTAR SAVE (.PSU)", "EXPORTAR SAVE (.PSU)", "ЭКСПОРТ (.PSU)", "セーブ書き出し (.PSU)"],
    "mc_import_psu": ["IMPORT SAVE (.PSU)", "IMPORTAR SAVE (.PSU)", "IMPORTAR SAVE (.PSU)", "IMPORTAR SAVE (.PSU)", "ИМПОРТ (.PSU)", "セーブ取り込み (.PSU)"],
    "mc_del_save": ["DELETE SAVE", "EXCLUIR SAVE", "ELIMINAR SAVE", "ELIMINAR SAVE", "УДАЛИТЬ", "セーブ削除"],
    "mc_empty_card": ["No saves found on this Memory Card (or no card opened yet).", "Nenhum save encontrado neste Memory Card (ou nenhum cartão aberto).", "Nenhum save encontrado neste Cartão de Memória.", "No se encontraron partidas en esta tarjeta.", "Сохранения не найдены (или карта не открыта).", "セーブデータが見つからないか、カードが開かれていません。"],
    "mc_conv_hdr": ["CONVERT PCSX2 (.PS2 ECC) ⇄ OPL VMC (.BIN RAW)", "CONVERTER PCSX2 (.PS2 ECC) ⇄ VMC DO OPL (.BIN)", "CONVERTER PCSX2 (.PS2 ECC) ⇄ VMC DO OPL (.BIN)", "CONVERTIR PCSX2 (.PS2) ⇄ OPL VMC (.BIN)", "КОНВЕРТЕР PCSX2 (.PS2) ⇄ OPL VMC (.BIN)", "PCSX2 (.PS2) ⇄ OPL VMC (.BIN) フォーマット変換"],
    "mc_conv_btn": ["CONVERT MEMORY CARD", "CONVERTER CARTÃO AGORA", "CONVERTER CARTÃO AGORA", "CONVERTIR TARJETA", "КОНВЕРТИРОВАТЬ КАРТУ", "メモリーカードを変換"],
    "mc_new_hdr": ["CREATE BLANK FORMATTED MEMORY CARD / VMC", "CRIAR NOVO MEMORY CARD / VMC FORMATADO", "CRIAR NOVO CARTÃO / VMC FORMATADO", "CREAR NUEVA TARJETA / VMC FORMATEADA", "СОЗДАТЬ НОВУЮ ОТФОРМАТИРОВАННУЮ КАРТУ", "フォーマット済み新規メモリーカード / VMC作成"],
    "mc_new_btn": ["CREATE NEW CARD", "CRIAR CARTÃO FORMATADO", "CRIAR CARTÃO FORMATADO", "CREAR TARJETA", "СОЗДАТЬ КАРТУ", "新規カードを作成"],

    # Gravação de DVD
    "burn_title": ["DISC BURN ENGINE", "GRAVAÇÃO DE DVD", "GRAVAÇÃO DE DVD", "GRABACIÓN DE DVD", "ПРОЖИГ DVD ДИСКОВ", "DVD書き込みエンジン"],
    "burn_iso": ["1. Select ISO Image to Burn:", "1. Selecione a Imagem ISO para Gravar:", "1. Selecione a Imagem ISO para Gravar:", "1. Selecciona la Imagen ISO:", "1. Выберите образ ISO для записи:", "1. 書き込むISOイメージを選択:"],
    "burn_drv": ["2. Optical Writer Drive:", "2. Gravador de DVD Óptico:", "2. Gravador de DVD Óptico:", "2. Grabadora de DVD:", "2. Привод для записи диска:", "2. 光学書き込みドライブ:"],
    "burn_spd": ["3. Burning Speed:", "3. Velocidade de Gravação:", "3. Velocidade de Gravação:", "3. Velocidad de Grabación:", "3. Скорость записи:", "3. 書き込み速度:"],
    "burn_btn": ["BURN DISC NOW", "GRAVAR DISCO AGORA", "GRAVAR DISCO AGORA", "GRABAR DISCO AHORA", "ЗАПИСАТЬ ДИСК СЕЙЧАС", "今すぐディスクを書き込む"],
    "burn_ready": ["Ready to burn disc.", "Pronto para gravação.", "Pronto para gravação.", "Listo para grabar.", "Готов к записи.", "書き込み準備完了。"],
    "burn_done": ["Disc burned successfully!", "Disco gravado com sucesso!", "Disco gravado com sucesso!", "¡Disco grabado con éxito!", "Диск успешно записан!", "書き込みが完了しました！"],
    "burn_err_nomedia": ["No optical recorder drive detected on this computer.", "Nenhum gravador de DVD óptico detectado neste computador.", "Nenhum gravador de DVD óptico detetado neste computador.", "No se detectó grabadora de DVD en este ordenador.", "Оптический привод для записи не обнаружен на этом ПК.", "光学書き込みドライブが検出されませんでした。"],
    "burn_err_select_iso": ["Select an ISO file to burn.", "Selecione o arquivo ISO para gravar.", "Selecione o ficheiro ISO para gravar.", "Seleccione un archivo ISO para grabar.", "Выберите файл ISO для записи.", "書き込むISOファイルを選択してください。"],
    "burn_progress_msg": ["Burning disc... Do not eject media.", "Gravando disco... Não ejete a mídia.", "A gravar disco... Não ejete o disco.", "Grabando disco... No expulse el medio.", "Идет запись диска... Не извлекайте носитель.", "書き込み中... ディスクを取り出さないでください。"],
    "burn_err_title": ["Burn Error", "Erro de Gravação", "Erro de Gravação", "Error de Grabación", "Ошибка записи", "書き込みエラー"],
    "burn_no_drives": ["No optical burner detected", "Nenhum gravador de DVD/CD detectado", "Nenhum gravador de DVD/CD detetado", "No se detectó grabadora de DVD/CD", "Оптический привод не обнаружен", "光学ドライブが検出されませんでした"],
    "burn_writing_sectors": ["Writing sectors...", "Gravando setores...", "A gravar setores...", "Escribiendo sectores...", "Запись секторов...", "セクター書き込み中..."],

    # Emulador PCSX2
    "emu_sel": ["SELECT GAME TO TEST ON PCSX2", "SELECIONE UM JOGO PARA TESTAR NO PCSX2", "SELECIONE UM JOGO PARA TESTAR NO PCSX2", "SELECCIONA UN JUEGO PARA PROBAR", "ВЫБЕРИТЕ ИГРУ ДЛЯ ТЕСТА В PCSX2", "PCSX2でテストするゲームを選択"],
    "emu_btn": ["LAUNCH PCSX2 EMULATOR", "INICIAR EMULADOR PCSX2", "INICIAR EMULADOR PCSX2", "INICIAR EMULADOR PCSX2", "ЗАПУСТИТЬ ЭМУЛЯТОР PCSX2", "PCSX2エミュレータ起動"],
    "emu_browse_iso": ["OR TEST EXTERNAL ISO...", "OU TESTAR ISO AVULSA...", "OU TESTAR ISO EXTERNA...", "O PROBAR ISO EXTERNA...", "ИЛИ ВЫБРАТЬ ДРУГОЙ ISO...", "外部ISOを直接起動..."],
    "emu_info": ["First launch automatically configures PCSX2 BIOS from internal resources.", "Na primeira execução, a BIOS do PCSX2 será configurada automaticamente.", "No primeiro arranque, a BIOS do PCSX2 será configurada automaticamente.", "El primer inicio configurará automáticamente la BIOS de PCSX2.", "При первом запуске BIOS PCSX2 настроится автоматически.", "初回起動時に内蔵リソースからPCSX2のBIOSが自動設定されます。"],
    "emu_err_notfound": ["PCSX2 executable not found in the 'pcsx2' folder.", "Executável do PCSX2 não encontrado na pasta 'pcsx2'.", "Executável do PCSX2 não encontrado na pasta 'pcsx2'.", "No se encontró el ejecutable de PCSX2 en la carpeta 'pcsx2'.", "Исполняемый файл PCSX2 не найден в папке 'pcsx2'.", "'pcsx2' フォルダ内にPCSX2本体が見つかりません。"],

    # Extração / Repack / ZSO / BIN->ISO
    "iso_mode_ext": ["Extract ISO", "Extrair ISO", "Extrair ISO", "Extraer ISO", "Извлечь ISO", "ISO展開"],
    "iso_mode_rep": ["Repack Folder ➔ ISO", "Reempacotar ➔ ISO", "Reempacotar ➔ ISO", "Reempaquetar ➔ ISO", "Собрать в ISO", "フォルダ➔ISO再構築"],
    "iso_mode_zso": ["Compress ZSO", "Comprimir ZSO", "Comprimir ZSO", "Comprimir ZSO", "Сжать в ZSO", "ZSO圧縮"],
    "iso_mode_bin": ["BIN ➔ ISO", "BIN ➔ ISO", "BIN ➔ ISO", "BIN ➔ ISO", "BIN ➔ ISO", "BIN ➔ ISO変換"],
    "iso_file": ["Source File or Folder:", "Arquivo ou Pasta de Origem:", "Ficheiro ou Pasta de Origem:", "Archivo o Carpeta de Origen:", "Исходный файл / папка:", "ソースファイル / フォルダ:"],
    "iso_out": ["Output Destination:", "Local de Saída / Destino:", "Local de Saída / Destino:", "Destino de Salida:", "Куда сохранить:", "出力先:"],
    "iso_zso_lvl": ["ZSO Compression Mode:", "Modo de Compressão ZSO:", "Modo de Compressão ZSO:", "Modo de Compresión ZSO:", "Режим сжатия ZSO:", "ZSO圧縮モード:"],
    "iso_btn_ext": ["START EXTRACTION", "INICIAR EXTRAÇÃO", "INICIAR EXTRAÇÃO", "INICIAR EXTRACCIÓN", "НАЧАТЬ ИЗВЛЕЧЕНИЕ", "展開を開始"],
    "iso_btn_rep": ["BUILD ISO FROM FOLDER", "GERAR ISO DA PASTA", "GERAR ISO DA PASTA", "CREAR ISO DESDE CARPETA", "СОБРАТЬ ОБРАЗ ISO", "ISOを再構築"],
    "iso_btn_zso": ["COMPRESS TO ZSO", "COMPRIMIR PARA ZSO", "COMPRIMIR PARA ZSO", "COMPRIMIR A ZSO", "СЖАТЬ В ZSO", "ZSOへ圧縮"],
    "iso_btn_bin": ["CONVERT BIN TO ISO", "CONVERTER BIN PARA ISO", "CONVERTER BIN PARA ISO", "CONVERTIR BIN A ISO", "КОНВЕРТИРОВАТЬ BIN В ISO", "BINをISOに変換"],
    "iso_succ": ["Process completed successfully!", "Processo concluído com sucesso!", "Processo concluído com sucesso!", "¡Proceso completado!", "Процесс успешно завершен!", "処理が正常に完了しました！"],
    "iso_empty": ["Please select source and destination paths.", "Selecione a origem e o destino primeiro.", "Selecione a origem e o destino primeiro.", "Seleccione origen y destino.", "Укажите пути источника и назначения.", "ソースと出力先を指定してください。"],

    # USB Util
    "util_iso": ["Original ISO Image (>4GB):", "Imagem ISO Original (>4GB):", "Imagem ISO Original (>4GB):", "Imagen ISO Original (>4GB):", "Оригинальный образ ISO (>4 ГБ):", "元のISOイメージ (>4GB):"],
    "util_dst": ["Target FAT32 USB Drive / Folder:", "Unidade USB FAT32 / Pasta de Destino:", "Unidade USB FAT32 / Pasta de Destino:", "Carpeta / USB FAT32 Destino:", "Целевой USB-накопитель FAT32:", "対象FAT32ドライブ / フォルダ:"],
    "util_name": ["Game Title (Max 32 chars):", "Nome do Jogo (Máx 32 caracteres):", "Nome do Jogo (Máx 32 caracteres):", "Nombre del Juego (Máx 32):", "Название игры (до 32 симв.):", "ゲーム名（最大32文字）:"],
    "util_btn": ["SPLIT & GENERATE UL.CFG", "DIVIDIR E GERAR UL.CFG", "DIVIDIR E GERAR UL.CFG", "DIVIDIR Y CREAR UL.CFG", "РАЗДЕЛИТЬ И СОЗДАТЬ UL.CFG", "分割してUL.CFGを生成"],
    "util_succ": ["Game split successfully for OPL FAT32!", "Jogo dividido com sucesso para OPL (FAT32)!", "Jogo dividido com sucesso para OPL (FAT32)!", "¡Juego dividido con éxito para FAT32!", "Игра успешно разделена для FAT32!", "OPL FAT32用に分割が完了しました！"],

    # Analisador / Ripper de Disco Óptico
    "disc_drv": ["Optical Drive:", "Leitor Óptico (DVD/CD):", "Leitor Óptico (DVD/CD):", "Lector Óptico:", "Оптический привод:", "光学ドライブ:"],
    "disc_btn": ["ANALYZE PHYSICAL DISC", "ANALISAR DISCO FÍSICO", "ANALISAR DISCO FÍSICO", "ANALIZAR DISCO", "АНАЛИЗИРОВАТЬ ДИСК", "ディスクを解析"],
    "disc_none": ["No optical disc detected", "Nenhum leitor óptico detectado", "Nenhum leitor óptico detetado", "Ningún lector detectado", "Привод не обнаружен", "光学ドライブ未検出"],
    "rip_out": ["Save Extracted ISO Folder:", "Pasta para Salvar a ISO:", "Pasta para Guardar a ISO:", "Carpeta de Destino:", "Папка для сохранения:", "ISO保存先フォルダ:"],
    "rip_btn": ["RIP DISC TO ISO", "EXTRAIR DISCO PARA ISO", "EXTRAIR DISCO PARA ISO", "RIPEAR DISCO A ISO", "РИПНУТЬ ДИСК В ISO", "ディスクをISOとして抽出"],
    "rip_done": ["Disc ripped successfully!", "Disco extraído para ISO com sucesso!", "Disco extraído para ISO com sucesso!", "¡Disco extraído con éxito!", "Диск успешно скопирован в ISO!", "ディスクのISO抽出が完了しました！"],

    # Clonar e Migrar
    "clone_src": ["Source Drive (Copy From):", "Unidade de Origem (Copiar De):", "Unidade de Origem (Copiar De):", "Unidad Origen (Copiar De):", "Исходный диск (копировать из):", "コピー元ドライブ:"],
    "clone_dst": ["Destination Drive (Copy To):", "Unidade de Destino (Copiar Para):", "Unidade de Destino (Copiar Para):", "Unidad Destino (Copiar A):", "Целевой диск (копировать в):", "コピー先ドライブ:"],
    "clone_fmt_dst": ["Format destination drive prior to clone", "Formatar unidade de destino antes de clonar", "Formatar unidade de destino antes de clonar", "Formatear destino antes de copiar", "Форматировать целевой диск перед копированием", "コピー前にコピー先をフォーマット"],
    "clone_btn": ["START DRIVE CLONE", "INICIAR CLONAGEM DE PENDRIVE", "INICIAR CLONAGEM DE UNIDADE", "INICIAR CLONACIÓN", "НАЧАТЬ КЛОНИРОВАНИЕ", "ドライブ複製を開始"],
    "mig_drv": ["Target Removable Drive:", "Unidade USB de Destino:", "Unidade USB de Destino:", "Unidad Destino:", "Целевой накопитель:", "対象USBドライブ:"],
    "mig_fs": ["Target Filesystem:", "Novo Sistema de Arquivos:", "Novo Sistema de Ficheiros:", "Sistema de Archivos:", "Файловая система:", "変換先ファイルシステム:"],
    "mig_btn": ["BACKUP, FORMAT & RESTORE DRIVE", "FAZER BACKUP, FORMATAR E MIGRAR", "FAZER BACKUP, FORMATAR E MIGRAR", "FORMATEAR Y MIGRAR UNIDAD", "ФОРМАТ И МИГРАЦИЯ ДИСКА", "退避・フォーマット・復元を開始"],
    "mig_conf": ["Formatting will erase and rebuild the partition (files are backed up temporarily). Continue?", "O pendrive será formatado e os arquivos restaurados automaticamente. Deseja continuar?", "A unidade será formatada e os ficheiros restaurados automaticamente. Continuar?", "¿Seguro que deseas formatear y migrar la unidad?", "Диск будет отформатирован с переносом данных. Продолжить?", "一時バックアップ後にフォーマットして復元します。続行しますか？"],

    # Cheats
    "cht_folder": ["CHT Folder:", "Pasta CHT:", "Pasta CHT:", "Carpeta CHT:", "Папка CHT:", "CHTフォルダ:"],
    "cht_disabled": ["DISABLED", "DESATIVADO", "DESATIVADO", "DESACTIVADO", "ОТКЛЮЧЕНО", "無効"],
    "cht_enabled": ["ENABLED", "ATIVO", "ATIVO", "ACTIVADO", "АКТИВНО", "有効"],
    "cht_add": ["+ ADD CHEAT", "+ ADICIONAR CHEAT", "+ ADICIONAR CHEAT", "+ AÑADIR CHEAT", "+ ДОБАВИТЬ ЧИТ", "+ チート追加"],
    "cht_edit": ["EDIT CHEAT", "EDITAR CHEAT", "EDITAR CHEAT", "EDITAR CHEAT", "РЕДАКТИРОВАТЬ", "チート編集"],
    "cht_enable": ["ENABLE", "HABILITAR", "ATIVAR", "HABILITAR", "ВКЛЮЧИТЬ", "有効化"],
    "cht_disable": ["DISABLE", "DESABILITAR", "DESATIVAR", "DESHABILITAR", "ОТКЛЮЧИТЬ", "無効化"],
    "cht_import": ["Import .cht File", "Importar arquivo .cht", "Importar ficheiro .cht", "Importar archivo .cht", "Импортировать файл .cht", ".chtファイルをインポート"],
    "cht_create": ["Create from Scratch", "Criar do Zero", "Criar de Raiz", "Crear desde Cero", "Создать с нуля", "新規作成"],
    "cht_name": ["Cheat Filename (Game ID):", "Nome do Arquivo (ID do Jogo):", "Nome do Ficheiro (ID do Jogo):", "Nombre (ID de Juego):", "Имя файла (ID игры):", "ファイル名 (ゲームID):"],
    "cht_save": ["SAVE CHEAT", "SALVAR CHEAT", "GUARDAR CHEAT", "GUARDAR CHEAT", "СОХРАНИТЬ ЧИТ", "チート保存"],
    "cht_none": ["No cheat selected!", "Nenhum cheat selecionado!", "Nenhum cheat selecionado!", "¡Ningún cheat seleccionado!", "Чит не выбран!", "チートが選択されていません！"],
    "cht_err": ["Error processing cheat:", "Erro ao processar cheat:", "Erro ao processar cheat:", "Error al procesar cheat:", "Ошибка обработки чита:", "チート処理エラー:"],
    "cht_succ": ["Cheat saved successfully!", "Cheat salvo com sucesso!", "Cheat guardado com sucesso!", "¡Cheat guardado con éxito!", "Чит успешно сохранен!", "チートが正常に保存されました！"],
    "cht_sel_game": ["Select Game from Library:", "Selecionar Jogo da Biblioteca:", "Selecionar Jogo da Biblioteca:", "Seleccionar Juego de la Biblioteca:", "Выбрать игру из библиотеки:", "ライブラリからゲームを選択:"],
    "cht_manual": ["Custom / Manual", "Personalizado / Manual", "Personalizado / Manual", "Personalizado / Manual", "Пользовательский / Вручную", "カスタム / 手動"],

    # APA HDD
    "apa_title": ["APA HDD EXPLORER", "EXPLORADOR DE HDD APA", "EXPLORADOR DE HDD APA", "EXPLORADOR HDD APA", "ПРОВОДНИК APA HDD", "APA HDDエクスプローラー"],
    "apa_drv": ["Physical PS2 Drive or Raw .IMG:", "HD Físico de PS2 ou Imagem .IMG:", "Disco Físico PS2 ou Imagem .IMG:", "Unidad Física o Imagen .IMG:", "Физический диск или образ .IMG:", "PS2物理ドライブまたは.IMGイメージ:"],
    "apa_btn_open": ["INSPECT .IMG", "ABRIR .IMG", "ABRIR .IMG", "ABRIR .IMG", "ОТКРЫТЬ .IMG", ".IMGを開く"],
    "apa_btn_scan_drv": ["SCAN DRIVE", "LER HD FÍSICO", "LER DISCO FÍSICO", "LEER DISCO", "ЧИТАТЬ ДИСК", "物理ドライブ読込"],
    "apa_btn_raw": ["BACKUP RAW .IMG", "CRIAR IMAGEM .IMG", "CRIAR IMAGEM .IMG", "COPIA A .IMG", "ДАМП В .IMG", "RAW .IMGバックアップ"],
    "apa_btn_ext": ["EXTRACT HDL GAMES", "EXTRAIR JOGOS DO HD", "EXTRAIR JOGOS DO DISCO", "EXTRAER JUEGOS", "ИЗВЛЕЧЬ ИГРЫ", "HDLゲーム抽出"],

    # Homebrews Apps
    "app_name": ["Application Display Title:", "Nome do Aplicativo no OPL:", "Nome da Aplicação no OPL:", "Nombre de Aplicación:", "Имя приложения в OPL:", "OPL上の表示アプリ名:"],
    "app_elf": ["Path to .ELF Binary:", "Arquivo Executável .ELF:", "Ficheiro Executável .ELF:", "Ejecutable .ELF:", "Путь к файлу .ELF:", ".ELFバイナリのパス:"],
    "app_drv": ["Target OPL USB Drive:", "Pendrive OPL de Destino:", "Pen USB OPL de Destino:", "Unidad USB Destino:", "Целевой диск OPL:", "インストール先USBドライブ:"],
    "app_btn": ["INSTALL HOMEBREW TO OPL APPS", "INSTALAR APLICATIVO NO OPL", "INSTALAR APLICAÇÃO NO OPL", "INSTALAR EN MENÚ APPS", "УСТАНОВИТЬ В OPL APPS", "OPLのAPPSへインストール"],
    "app_succ": ["Homebrew installed successfully!", "Aplicativo instalado com sucesso!", "Aplicação instalada com sucesso!", "¡Instalado con éxito!", "Приложение успешно установлено!", "正常にインストールされました！"],

    "set_sub": ["Customize theme, language, audio channels, animation style, and Potato Mode performance.", "Personalize tema, idioma, canais de áudio, estilo de animação e desempenho do Modo Batata.", "Personalize tema, idioma, canais de áudio, estilo de animação e desempenho do Modo Batata.", "Personaliza tema, idioma, canales de audio, estilo de animación y Modo Patata.", "Настройте тему, язык, звуковые эффекты, стиль анимации и Режим Картошки.", "テーマ、言語、効果音・タブ切替音、アニメーション種類、ポテトモードを設定します。"],
    "set_app": ["APPEARANCE & LANGUAGE", "APARÊNCIA, TEMA & IDIOMA", "APARÊNCIA, TEMA & IDIOMA", "APARIENCIA E IDIOMA", "ВНЕШНИЙ ВИД И ЯЗЫК", "外観・テーマ・言語"],
    "set_theme": ["INTERFACE THEME", "TEMA VISUAL", "TEMA VISUAL", "TEMA DE LA INTERFAZ", "ТЕМА ИНТЕРФЕЙСА", "インターフェーステーマ"],
    "set_anim_style": ["PAGE ANIMATION VARIATION", "VARIAÇÃO DA ANIMAÇÃO DE ABAS", "VARIAÇÃO DA ANIMAÇÃO DE ABAS", "ESTILO DE ANIMACIÓN", "ВАРИАНТ АНИМАЦИИ ВКЛАДОК", "画面切替アニメーションの種類"],
    "anim_slide": ["Horizontal Slide", "Deslize Lateral (Slide)", "Deslize Lateral (Slide)", "Deslizamiento Lateral", "Горизонтальный слайд", "横スライド (Slide)"],
    "anim_rise": ["Vertical Rise", "Subida Suave (Rise)", "Subida Suave (Rise)", "Elevación Suave", "Плавный подъем", "縦ライズ (Rise)"],
    "anim_zoom": ["Center Pop / Zoom", "Expansão Central (Zoom)", "Expansão Central (Zoom)", "Zoom Central", "Масштабирование (Zoom)", "ズームポップ (Zoom)"],
    "anim_step": ["Crisp Flash Step", "Transição Rápida (Step)", "Transição Rápida (Step)", "Paso Rápido", "Быстрый переход", "高速ステップ (Step)"],
    "set_beh": ["AUDIO & PERFORMANCE", "ÁUDIO & DESEMPENHO", "ÁUDIO & DESEMPENHO", "AUDIO Y RENDIMIENTO", "ЗВУК И ПРОИЗВОДИТЕЛЬНОСТЬ", "サウンド＆パフォーマンス"],
    "set_snd": ["Enable sound effects (clicks & alerts)", "Ativar efeitos sonoros (cliques e avisos)", "Ativar efeitos sonoros (cliques e avisos)", "Activar efectos de sonido", "Звуковые эффекты (клики и уведомления)", "操作音・通知サウンドを有効化"],
    "set_tab_snd": ["Play sound when switching tabs", "Tocar som ao mudar de aba", "Tocar som ao mudar de separador", "Sonido al cambiar de pestaña", "Звук при переключении вкладок", "タブ切り替え時の効果音を鳴らす"],
    "set_bgm": ["Background ambience music", "Música ambiente de fundo", "Música ambiente de fundo", "Música ambiental de fondo", "Фоновая музыка", "BGM（環境音楽）を再生"],
    "set_anim": ["Smooth interface transitions", "Animações suaves na interface", "Animações suaves na interface", "Animaciones suaves", "Плавные анимации интерфейса", "スムーズな画面アニメーション"],
    "set_potato": ["Potato Mode (Low-Spec / Max FPS)", "Modo Batata (PC Fraco / Desempenho Máximo)", "Modo Batata (PC Fraco / Desempenho Máximo)", "Modo Patata (PC Bajo Recursos / Máx FPS)", "Режим Картошки (Слабый ПК / Макс. скорость)", "ポテトモード（超軽量・低スペックPC向け）"],
    "set_potato_badge": ["POTATO MODE ACTIVE", "MODO BATATA ATIVO", "MODO BATATA ATIVO", "MODO PATATA ACTIVO", "РЕЖИМ КАРТОШКИ", "ポテトモード有効"],
    "set_lang": ["Language", "Idioma do Sistema", "Idioma do Sistema", "Idioma del Sistema", "Язык системы", "表示言語"],
    "set_rate": ["Rate Project", "Avaliar o PS2Manager", "Avaliar o PS2Manager", "Calificar Proyecto", "Оценить проект", "プロジェクトを評価"],
    "dev_tools": ["System & Diagnostics", "Sistema, Histórico & Diagnóstico", "Sistema, Histórico & Diagnóstico", "Sistema y Diagnóstico", "Система и диагностика", "システム＆診断ツール"],
    "dev_apa_sim": ["Create Test APA HDD Image (.IMG)", "Gerar Imagem APA de Teste (.IMG)", "Gerar Imagem APA de Teste (.IMG)", "Crear Imagen APA de Prueba", "Создать тестовый образ APA (.IMG)", "テスト用APA HDDイメージ生成"],
    "set_log": ["Export Diagnostic Log", "Exportar Relatório de Diagnóstico", "Exportar Relatório de Diagnóstico", "Exportar Reporte de Log", "Экспортировать отчет", "診断ログレポートを出力"],
    "ver_btn": ["Version Rollback (/VER)", "Versões Anteriores (/VER)", "Versões Anteriores (/VER)", "Volver a Versión Previa", "Откат версии (/VER)", "以前のバージョンを起動"],
    "roadmap_btn": ["Release History & Changelog", "Histórico de Versões", "Histórico de Versões", "Historial de Versiones", "История обновлений", "アップデート履歴"],

    # Roadmap
    "roadmap_title": ["UPDATE ROADMAP & HISTORY", "LINHA DO TEMPO & HISTÓRICO", "HISTÓRICO & ROADMAP", "HISTORIAL Y CRONOGRAMA", "ИСТОРИЯ И ПЛАНЫ ОБНОВЛЕНИЙ", "アップデート履歴とロードマップ"],
    "roadmap_sub": ["Drag the timeline to explore past and current releases.", "Arraste a linha do tempo para explorar todas as versões do PS2Manager.", "Arraste a linha do tempo para explorar todas as versões do PS2Manager.", "Arrastra la línea temporal para ver las versiones.", "Перемещайте ползунок для просмотра версий.", "スライダーを動かして各バージョンを確認できます。"],
    "roadmap_prev": ["◀ Previous Version", "◀ Versão Anterior", "◀ Versão Anterior", "◀ Versión Anterior", "◀ Предыдущая версия", "◀ 前のバージョン"],
    "roadmap_next": ["Next Version ▶", "Próxima Versão ▶", "Próxima Versão ▶", "Siguiente Versión ▶", "Следующая версия ▶", "次のバージョン ▶"],
    "roadmap_cur": ["CURRENT VERSION", "VERSÃO ATUAL", "VERSÃO ATUAL", "VERSIÓN ACTUAL", "ТЕКУЩАЯ ВЕРСИЯ", "現在のバージョン"],

    # Setup inicial
    "setup_welcome": ["Welcome to PS2Manager V1.11", "Bem-vindo ao PS2Manager V1.11", "Bem-vindo ao PS2Manager V1.11", "Bienvenido a PS2Manager V1.11", "Добро пожаловать в PS2Manager V1.11", "PS2Manager V1.11へようこそ"],
    "setup_continue": ["CONTINUE", "CONTINUAR", "CONTINUAR", "CONTINUAR", "ПРОДОЛЖИТЬ", "次へ進む"],
    "setup_lang": ["Select your language:", "Selecione o seu idioma:", "Selecione o seu idioma:", "Selecciona tu idioma:", "Выберите ваш язык:", "言語を選択してください:"],
    "setup_model": ["Select your PS2 model:", "Qual o modelo do seu PS2?", "Qual o modelo da sua PS2?", "¿Cuál es el modelo de tu PS2?", "Модель вашей PS2:", "PS2本体の型番:"],
    "setup_type": ["Console Form Factor:", "Versão do Console:", "Versão da Consola:", "Tipo de Consola:", "Тип консоли:", "本体タイプ:"],
    "setup_finish": ["Configuration ready! Let's get started.", "Tudo pronto! Vamos começar.", "Tudo pronto! Vamos começar.", "¡Todo listo! Comencemos.", "Все готово! Начинаем работу.", "準備完了！始めましょう。"],

    # Mensagens de Integridade e Modais
    "msg_corruption_warn": [
        "Active disk operation in progress! Closing now may corrupt your game files.",
        "Há uma gravação em andamento! Fechar agora pode corromper seus arquivos.",
        "Há uma gravação em curso! Fechar agora pode corromper os seus ficheiros.",
        "¡Operación en curso! Cerrar ahora podría dañar tus archivos.",
        "Идет запись файлов! Закрытие программы может повредить данные.",
        "ディスク書き込み処理中です！今閉じるとファイルが破損する恐れがあります。"
    ],
    "msg_download_warn": [
        "A download is in progress, closing PS2Manager may corrupt this file.",
        "Um download está em progresso, fechando o PS2Manager pode corromper esse arquivo.",
        "Um download está em progresso, fechar o PS2Manager pode corromper esse ficheiro.",
        "Hay una descarga en progreso, cerrar PS2Manager puede corromper este archivo.",
        "Идет загрузка файла, закрытие PS2Manager может повредить этот файл.",
        "ダウンロードが進行中です。PS2Managerを閉じるとファイルが破損する可能性があります。"
    ],
    "msg_warned": [
        "I tried to warn you.",
        "Eu tentei avisar.",
        "Tentei avisar.",
        "Intenté avisar.",
        "Я пытался предупредить.",
        "警告しました。"
    ],
    "modal_game_profile": ["PS2Manager - Game Profile", "PS2Manager - Perfil do Jogo", "PS2Manager - Perfil do Jogo", "PS2Manager - Perfil del Juego", "PS2Manager - Профиль игры", "PS2Manager - ゲームプロファイル"],
    "modal_rollback": ["PS2Manager - Version Rollback", "PS2Manager - Histórico de Versões", "PS2Manager - Histórico de Versões", "PS2Manager - Historial de Versiones", "PS2Manager - Откат версии", "PS2Manager - バージョン履歴"],
    "ver_empty": ["No previous executables in /VER folder.", "Nenhum executável anterior na pasta /VER.", "Nenhum executável anterior na pasta /VER.", "No hay ejecutables anteriores en /VER.", "Нет предыдущих исполняемых файлов в /VER.", "/VERフォルダに以前の実行ファイルがありません。"],
    "ver_launch": ["Launch", "Executar", "Executar", "Ejecutar", "Запустить", "実行"],
    "game_id": ["Game ID", "ID do Jogo", "ID do Jogo", "ID del Juego", "ID игры", "ゲームID"],
    "game_format": ["Format / Media", "Formato / Mídia", "Formato / Multimédia", "Formato / Medio", "Формат / Носитель", "フォーマット/メディア"],
    "game_size": ["Size", "Tamanho", "Tamanho", "Tamaño", "Размер", "サイズ"],
    "game_region": ["Region", "Região", "Região", "Región", "Регион", "リージョン"],
    "recovery_title": ["Recovery", "Recuperação", "Recuperação", "Recuperación", "Восстановление", "復元"],
    "recovery_msg": ["Interrupted file transfer detected from a previous session!\nDo you want to open the queue?", "Transferência interrompida anteriormente detectada!\nDeseja abrir a área de instalação?", "Transferência interrompida anteriormente detetada!\nDeseja abrir a área de instalação?", "¡Se detectó una transferencia interrumpida anterior!\n¿Desea revisar?", "Обнаружена прерванная передача файлов!\nОткрыть установщик?", "以前の中断されたファイル転送が検出されました！\nインストール画面を開きますか？"],
    "iso_files": ["PS2 Game Images", "Jogos de PS2 (*.iso *.zso *.bin)", "Jogos de PS2 (*.iso *.zso *.bin)", "Juegos de PS2 (*.iso *.zso *.bin)", "Образы PS2 (*.iso *.zso *.bin)", "PS2イメージ (*.iso *.zso *.bin)"],
    "news_btn_update": ["Update", "Fazer Update", "Fazer Update", "Actualizar", "Обновить", "アップデート"],
    "set_bg_title": ["Background & Window Appearance", "Plano de Fundo & Transparência", "Plano de Fundo & Transparência", "Fondo y Transparencia", "Фон и прозрачность", "背景・透明度・ぼかし設定"],
    "set_bg_img": ["Select Image...", "Escolher Imagem...", "Escolher Imagem...", "Elegir Imagen...", "Выбрать фото...", "背景画像を選択..."],
    "set_bg_col": ["Solid Color...", "Cor Sólida...", "Cor Sólida...", "Color Sólido...", "Цвет фона...", "背景色を選択..."],
    "set_bg_reset": ["Reset", "Padrão", "Padrão", "Restablecer", "Сброс", "リセット"],
    "set_bg_transp": ["Window Opacity / Transparency", "Transparência da Janela", "Transparência da Janela", "Transparencia de Ventana", "Прозрачность окна", "ウィンドウの透明度"],
    "set_bg_blur": ["Backdrop Blur", "Desfoque do Fundo (Blur)", "Desfoque do Fundo (Blur)", "Desenfoque del Fondo", "Размытие фона", "背景のぼかし"],

    # Download de ISOs (Mini Navegador restrito ao romsfun.com)
    "dl_sub": [
        "Browse and download PS2 ISO games directly from romsfun.com.",
        "Navegue e baixe jogos ISO de PS2 diretamente pelo romsfun.com.",
        "Navegue e descarregue jogos ISO de PS2 diretamente em romsfun.com.",
        "Explora y descarga juegos ISO de PS2 directamente desde romsfun.com.",
        "Скачивайте образы PS2 ISO напрямую с romsfun.com.",
        "romsfun.comからPS2のISOゲームを直接検索・ダウンロードします。"
    ],
    "dl_go": ["Go", "Ir", "Ir", "Ir", "Перейти", "移動"],
    "dl_open_downloads": ["Downloads Folder", "Pasta Downloads", "Pasta Transferências", "Carpeta Descargas", "Папка Загрузки", "ダウンロードフォルダ"],
    "dl_loading": ["Loading romsfun.com...", "Carregando romsfun.com...", "A carregar romsfun.com...", "Cargando romsfun.com...", "Загрузка romsfun.com...", "romsfun.comを読み込み中..."],
    "dl_downloading": ["Downloading:", "Baixando:", "A transferir:", "Descargando:", "Загрузка:", "ダウンロード中:"],
    "dl_finished": ["Download finished!", "Download concluído!", "Transferência concluída!", "¡Descarga completada!", "Загрузка завершена!", "ダウンロード完了！"],
    "dl_smart_msg": [
        "Think you're clever, huh?",
        "Você se acha esperto né?",
        "Achas-te esperto, não é?",
        "¿Te crees muy listo, no?",
        "Думаешь, самый умный, да?",
        "賢いと思ってるんだろう？"
    ],

    # Privacidade & Telemetria
    "set_priv_hdr": ["PRIVACY & TELEMETRY", "PRIVACIDADE & TELEMETRIA", "PRIVACIDADE & TELEMETRIA", "PRIVACIDAD Y TELEMETRÍA", "КОНФИДЕНЦИАЛЬНОСТЬ И ТЕЛЕМЕТРИЯ", "プライバシーと利用統計"],
    "set_priv_main": [
        "I don't want to send which features I'm using or what I'm doing.",
        "Não quero enviar quais funções estou usando ou o que estou fazendo.",
        "Não quero enviar quais funções estou a usar ou o que estou a fazer.",
        "No quiero enviar qué funciones estoy usando ni lo que estoy haciendo.",
        "Я не хочу отправлять данные о том, какие функции я использую.",
        "使用中の機能や操作内容を送信したくない。"
    ],
    "set_priv_sub": [
        "Send very little information (only accessed features and time in PS2Manager)",
        "Enviar bem poucas informações (somente funções acessadas e tempo no PS2Manager)",
        "Enviar muito poucas informações (apenas funções acedidas e tempo no PS2Manager)",
        "Enviar muy poca información (solo funciones usadas y tiempo en PS2Manager)",
        "Отправлять минимум данных (только открытые функции и время в PS2Manager)",
        "最小限の情報のみ送信（開いた機能と使用時間のみ）"
    ],
    "priv_modal_title": ["Are you sure?", "Tem certeza?", "Tem a certeza?", "¿Estás seguro?", "Вы уверены?", "本当によろしいですか？"],
    "priv_modal_body": [
        "Are you sure? Keeping this enabled does not expose your location or IP; the only things it shows are which features you used and how long PS2Manager stayed open on your PC, along with some other information. If you don't want it to send literally everything about what you do in PS2Manager, here is a sub-option to send very little information: with this option enabled, only the features you enter and the time you spend in PS2Manager remain available.",
        "Tem certeza? Deixar isso habilitado não expõe sua localização ou IP, as únicas coisas que mostra é quais funções você usou e quanto tempo o PS2Manager ficou aberto dentro do seu PC, além de algumas outras informações. Se você não quer que envie literalmente tudo sobre o que você faz no PS2Manager, aqui está uma sub-opção de enviar bem poucas informações: com essa opção habilitada, somente as funções que você entra e o tempo que você passa no PS2Manager ficam disponíveis.",
        "Tem a certeza? Deixar isto ativado não expõe a sua localização ou IP, as únicas coisas que mostra é quais funções usou e quanto tempo o PS2Manager ficou aberto dentro do seu PC, além de algumas outras informações. Se não quer que envie literalmente tudo sobre o que faz no PS2Manager, aqui está uma sub-opção de enviar muito poucas informações: com esta opção ativada, somente as funções em que entra e o tempo que passa no PS2Manager ficam disponíveis.",
        "¿Estás seguro? Dejar esto habilitado no expone tu ubicación ni tu IP; lo único que muestra es qué funciones usaste y cuánto tiempo estuvo abierto PS2Manager dentro de tu PC, además de otras informaciones. Si no quieres que envíe literalmente todo sobre lo que haces en PS2Manager, aquí tienes una sub-opción para enviar muy poca información: con esta opción habilitada, solo quedan disponibles las funciones a las que entras y el tiempo que pasas en PS2Manager.",
        "Вы уверены? Включение этой функции не раскрывает ваше местоположение или IP — отображаются только используемые функции, время работы PS2Manager на вашем ПК и базовая системная информация. Если вы не хотите отправлять всё, ниже есть под-опция для отправки минимума данных: будут доступны только открытые функции и время в PS2Manager.",
        "本当によろしいですか？これを有効にしたままでも位置情報やIPアドレスは公開されません。表示されるのは、使用した機能とPCでPS2Managerを開いていた時間、その他の基本情報のみです。すべての操作情報を送りたくない場合は、下のサブオプションを有効にすると、開いた機能とPS2Managerの使用時間のみが送信されます。"
    ],
    "priv_btn_keep": ["Nah, never mind", "Nah, deixa pra la", "Nah, deixa para lá", "Nah, déjalo así", "Да ладно, оставить", "いや、このままでいい"],
    "priv_btn_disable_all": [
        "I want to disable this without enabling sub-options",
        "Quero desativar isso sem ligar sub-escolhas",
        "Quero desativar isto sem ligar sub-escolhas",
        "Quiero desactivar esto sin activar sub-opciones",
        "Отключить это без включения под-опций",
        "サブオプションを有効にせず無効化する"
    ],

    # Bloqueio Remoto, Patch Obrigatório, Manutenção de Abas e Feedback (v1.10)
    "blk_title": ["Access Blocked", "Acesso Bloqueado", "Acesso Bloqueado", "Acceso Bloqueado", "Доступ заблокирован", "アクセスがブロックされました"],
    "blk_default_msg": [
        "PS2Manager access has been temporarily blocked by the developer.",
        "O acesso ao PS2Manager foi bloqueado pelo desenvolvedor.",
        "O acesso ao PS2Manager foi bloqueado pelo programador.",
        "El acceso a PS2Manager ha sido bloqueado por el desarrollador.",
        "Доступ к PS2Manager был заблокирован разработчиком.",
        "PS2Managerへのアクセスは開発者によってブロックされました。"
    ],
    "blk_btn_close": ["Close App", "Fechar App", "Fechar App", "Cerrar App", "Закрыть приложение", "アプリを閉じる"],

    "patch_avail_title": [
        "Patch available!",
        "Patch disponível!",
        "Patch disponível!",
        "¡Parche disponible!",
        "Доступен патч!",
        "パッチが利用可能です！"
    ],
    "patch_ask_sub": [
        "Do you want to update?",
        "Você quer atualizar?",
        "Deseja atualizar?",
        "¿Quieres actualizar?",
        "Хотите обновиться?",
        "アップデートしますか？"
    ],
    "patch_btn_yes": [
        "Yes, I want to update",
        "Sim, eu quero atualizar",
        "Sim, eu quero atualizar",
        "Sí, quiero actualizar",
        "Да, я хочу обновиться",
        "はい、アップデートします"
    ],
    "patch_btn_no_crit": [
        "No, even with critical fixes I don't want to update",
        "Não, mesmo tendo erros críticos eu não quero atualizar",
        "Não, mesmo tendo erros críticos eu não quero atualizar",
        "No, aunque haya errores críticos no quiero actualizar",
        "Нет, даже при критических ошибках я не хочу обновляться",
        "いいえ、重大な修正があってもアップデートしません"
    ],
    "patch_confirm_body": [
        "Are you sure? This patch may have fixed critical bugs, and you won't need to open any external link! It updates right here without changing your version!",
        "Você tem certeza? Esse patch pode ter corrigido erros críticos, além que você não vai precisar entrar em link nenhum! Ele vai atualizar aqui mesmo, sem mudar você de versão!",
        "Tem a certeza? Este patch pode ter corrigido erros críticos, além de não precisar de abrir nenhum link! Ele atualiza aqui mesmo sem mudar de versão!",
        "¿Estás seguro? Este parche puede haber corregido errores críticos y no tendrás que abrir ningún enlace. ¡Se actualiza aquí mismo sin cambiarte de versión!",
        "Вы уверены? Этот патч может исправлять критические ошибки, и вам не нужно переходить по ссылкам — обновление произойдет прямо здесь без смены версии!",
        "本当によろしいですか？このパッチには重大なエラーの修正が含まれている可能性があり、外部リンクを開く必要なく、バージョンを変えずにここで直接更新されます！"
    ],
    "patch_btn_still_no": [
        "Either way, I don't want to",
        "Do mesmo jeito, eu não quero",
        "Do mesmo jeito, eu não quero",
        "De todos modos, no quiero",
        "Всё равно не хочу",
        "それでもアップデートしない"
    ],
    "patch_boot_updating": [
        "Updating...",
        "Atualizando...",
        "A atualizar...",
        "Actualizando...",
        "Обновление...",
        "アップデート中..."
    ],
    "patch_boot_checking": [
        "Checking latest fixes...",
        "Verificando atualizações...",
        "A verificar atualizações...",
        "Buscando correcciones...",
        "Проверка исправлений...",
        "最新の修正を確認中..."
    ],
    "patch_mandatory_hint": [
        "Updating directly inside PS2Manager...",
        "Atualizando diretamente no PS2Manager...",
        "A atualizar diretamente no PS2Manager...",
        "Actualizando directamente en PS2Manager...",
        "Обновление прямо внутри PS2Manager...",
        "PS2Manager内で直接アップデート中..."
    ],
    "patch_btn_download": ["Download", "Download", "Transferir", "Descargar", "Скачать", "ダウンロード"],
    "patch_downloading": ["Downloading patch...", "Baixando patch...", "A transferir patch...", "Descargando parche...", "Загрузка патча...", "パッチをダウンロード中..."],
    "patch_applying": ["Applying patch...", "Aplicando patch...", "A aplicar patch...", "Aplicando parche...", "Применение патча...", "パッチを適用中..."],
    "patch_restarting": ["Patch installed! Restarting...", "Patch instalado! Reiniciando...", "Patch instalado! A reiniciar...", "¡Parche instalado! Reiniciando...", "Патч установлен! Перезапуск...", "パッチ適用完了！再起動中..."],

    "tab_maint_msg": [
        "Under maintenance, will be fixed soon",
        "Em manutenção, será corrigido em breve",
        "Em manutenção, será corrigido em breve",
        "En mantenimiento, se corregirá pronto",
        "На техническом обслуживании, скоро будет исправлено",
        "メンテナンス中です。まもなく修正されます"
    ],

    "fb_btn": ["Send Feedback", "Enviar Feedback", "Enviar Feedback", "Enviar Comentarios", "Отправить отзыв", "フィードバックを送信"],
    "fb_title": ["Send Feedback", "Enviar Feedback", "Enviar Feedback", "Enviar Comentarios", "Отправить отзыв", "フィードバックを送信"],
    "fb_sub": [
        "Write a message, bug report, or suggestion directly to the PS2Manager developer:",
        "Escreva uma mensagem, relato de bug ou sugestão direto para o desenvolvedor:",
        "Escreva uma mensagem, relato de erro ou sugestão diretamente para o programador:",
        "Escribe un mensaje, reporte de error o sugerencia directamente al desarrollador:",
        "Напишите сообщение, отчёт об ошибке или предложение напрямую разработчику:",
        "開発者へ直接メッセージ・バグ報告・要望を送信できます："
    ],
    "fb_send_btn": ["Send Feedback", "Enviar Feedback", "Enviar Feedback", "Enviar", "Отправить", "送信"],
    "fb_sending": ["Sending...", "Enviando...", "A enviar...", "Enviando...", "Отправка...", "送信中..."],
    "fb_sent_ok": ["Feedback sent! Thank you.", "Feedback enviado com sucesso!", "Feedback enviado com sucesso!", "¡Feedback enviado con éxito!", "Отзыв отправлен!", "フィードバックを送信しました！"],
    "fb_send_err": ["Failed to send feedback", "Erro ao enviar feedback", "Erro ao enviar feedback", "Error al enviar feedback", "Ошибка отправки отзыва", "送信に失敗しました"],
    "fb_empty_err": ["Please type a message first.", "Digite uma mensagem antes de enviar.", "Escreva uma mensagem antes de enviar.", "Escribe un mensaje primero.", "Сначала введите сообщение.", "メッセージを入力してください。"],

    # Relatório de Erro Crítico (Log Detalhado)
    "crash_prompt_title": ["Critical Error", "Erro Crítico", "Erro Crítico", "Error Crítico", "Критическая ошибка", "重大なエラー"],
    "crash_prompt_q": [
        "Do you want to send this error to be fixed?",
        "Deseja enviar esse erro para conserto?",
        "Deseja enviar esse erro para conserto?",
        "¿Deseas enviar este error para su corrección?",
        "Отправить отчет об этой ошибке для исправления?",
        "このエラーを修正のために送信しますか？"
    ],
    "crash_prompt_sub": [
        "A detailed technical log will be sent to the developer with the exact location of the error.",
        "Um log técnico detalhado será enviado ao desenvolvedor marcando exatamente onde o erro aconteceu.",
        "Será enviado um registo técnico detalhado ao programador indicando exatamente onde o erro ocorreu.",
        "Se enviará un registro técnico detallado al desarrollador indicando exactamente dónde ocurrió el error.",
        "Разработчику будет отправлен подробный журнал с точным местом ошибки.",
        "エラー発生箇所を明示した詳細ログが開発者へ送信されます。"
    ],
    "btn_yes": ["Yes", "Sim", "Sim", "Sí", "Да", "はい"],
    "btn_no": ["No", "Não", "Não", "No", "Нет", "いいえ"],
    "crash_sending": ["Sending detailed log...", "Enviando log detalhado...", "A enviar log detalhado...", "Enviando registro...", "Отправка журнала...", "詳細ログを送信中..."],
    "crash_sent_ok": ["Error report sent! Thank you.", "Relatório de erro enviado para conserto!", "Relatório de erro enviado!", "¡Reporte enviado para corrección!", "Отчет об ошибке отправлен!", "エラーレポートを送信しました！"],
    "crash_sent_err": ["Could not send error report.", "Não foi possível enviar o relatório de erro.", "Não foi possível enviar o relatório.", "No se pudo enviar el reporte.", "Не удалось отправить отчет.", "エラーレポートを送信できませんでした。"],

    # Erro Normal / Operacional ("O programa respondeu com isso:" + apenas Fechar)
    "norm_err_title": [
        "The program responded with this:",
        "O programa respondeu com isso:",
        "O programa respondeu com isto:",
        "El programa respondió con esto:",
        "Программа ответила следующим:",
        "プログラムの応答:"
    ],
    "btn_close": ["Close", "Fechar", "Fechar", "Cerrar", "Закрыть", "閉じる"],

    # Meus Feedbacks & Respostas do Desenvolvedor
    "fb_my_title": [
        "My Feedbacks & Dev Replies",
        "Meus Feedbacks & Respostas",
        "Os Meus Feedbacks & Respostas",
        "Mis Comentarios y Respuestas",
        "Мои отзывы и ответы",
        "送信済みフィードバックと返信"
    ],
    "fb_my_empty": [
        "You haven't sent any feedback yet.",
        "Você ainda não enviou nenhum feedback.",
        "Ainda não enviou nenhum feedback.",
        "Todavía no has enviado ningún comentario.",
        "Вы еще не отправляли отзывов.",
        "まだフィードバックを送信していません。"
    ],
    "fb_my_loading": [
        "Checking replies...",
        "Verificando respostas...",
        "A verificar respostas...",
        "Comprobando respuestas...",
        "Проверка ответов...",
        "返信を確認中..."
    ],
    "fb_status_wait": [
        "Awaiting reply",
        "Sem resposta ainda",
        "Sem resposta ainda",
        "Esperando respuesta",
        "Ожидает ответа",
        "返信待ち"
    ],
    "fb_status_replied": [
        "Replied by Dev",
        "Respondido pelo Dev",
        "Respondido pelo Dev",
        "Respondido por el Dev",
        "Есть ответ разработчика",
        "開発者から返信あり"
    ],
    "fb_dev_reply": [
        "Developer Reply:",
        "Resposta do Desenvolvedor:",
        "Resposta do Programador:",
        "Respuesta del Desarrollador:",
        "Ответ разработчика:",
        "開発者からの返信:"
    ],
    "fb_refresh": ["Refresh", "Atualizar", "Atualizar", "Actualizar", "Обновить", "更新"],
    "fb_tab_send": ["Send New", "Enviar Novo", "Enviar Novo", "Enviar Nuevo", "Отправить", "新規送信"],
    "fb_tab_history": ["My Feedbacks", "Meus Feedbacks", "Meus Feedbacks", "Mis Envíos", "Мои отзывы", "送信履歴"],
    "patch_boot_installing": [
        "Installing required patch...",
        "Instalando patch mais recente...",
        "A instalar patch mais recente...",
        "Instalando el parche más reciente...",
        "Установка последнего патча...",
        "最新パッチをインストール中..."
    ],
    "patch_st_title": [
        "PATCH STATUS",
        "STATUS DE PATCHES",
        "ESTADO DE PATCHES",
        "ESTADO DE PARCHES",
        "СТАТУС ПАТЧЕЙ",
        "パッチ状況"
    ],
    "patch_st_current": [
        "Current Patch:",
        "Patch Atual:",
        "Patch Atual:",
        "Parche Actual:",
        "Текущий патч:",
        "現在のパッチ:"
    ],
    "patch_st_downloaded": [
        "Downloaded Patches:",
        "Patches Baixados:",
        "Patches Transferidos:",
        "Parches Descargados:",
        "Скачанные патчи:",
        "ダウンロード済み:"
    ],
    "patch_st_pending": [
        "Pending Patch:",
        "Patch Pendente:",
        "Patch Pendente:",
        "Parche Pendiente:",
        "Ожидающий патч:",
        "保留中のパッチ:"
    ],
    "patch_st_base": [
        "Base (Original)",
        "Original (Sem Patch)",
        "Original (Sem Patch)",
        "Original (Sin Parche)",
        "Базовая версия",
        "オリジナル (未適用)"
    ],
    "patch_st_none": [
        "None",
        "Nenhum",
        "Nenhum",
        "Ninguno",
        "Нет",
        "なし"
    ],
    "patch_st_uptodate": [
        "Up to date",
        "Em dia (Atualizado)",
        "Em dia (Atualizado)",
        "Al día (Actualizado)",
        "Актуально",
        "最新です"
    ],
    "patch_st_install_now": [
        "Install Pending Patch",
        "Instalar Patch Pendente",
        "Instalar Patch Pendente",
        "Instalar Parche Pendiente",
        "Установить патч",
        "保留パッチを適用"
    ],
    "patch_btn_later": [
        "Close for now",
        "Fechar por agora",
        "Fechar por agora",
        "Cerrar por ahora",
        "Закрыть пока",
        "後で閉じる"
    ],

    # Extrator Rápido & Instalador Direto (.ZIP, .7Z, .RAR, .TAR, .GZ...)
    "arch_title": [
        "Direct Archive Installer (.ZIP / .7Z / .RAR)",
        "Extrair e Instalar (.ZIP / .7Z / .RAR)",
        "Extrair e Instalar (.ZIP / .7Z / .RAR)",
        "Extraer e Instalar (.ZIP / .7Z / .RAR)",
        "Установка из архива (.ZIP / .7Z / .RAR)",
        "圧縮ゲーム直接インストール (.ZIP/.7Z/.RAR)"
    ],
    "arch_sub": [
        "Extracts compressed PS2 games with the built-in fast engine, checks free space before and after extraction, and sends directly to USB or HDD.",
        "Descompacta jogos direto pelo extrator integrado de alta velocidade, verifica espaço no Windows e no pendrive/HD antes e depois, e envia pronto pro OPL.",
        "Descompacta jogos pelo extrator integrado rápido, verifica espaço antes e depois da extração e envia pronto para a pen USB ou disco.",
        "Descomprime juegos con el extractor integrado rápido, verifica espacio antes y después de extraer y los instala directo en el USB o HDD.",
        "Быстрая распаковка игр встроенным движком с двойной проверкой свободного места (до и после) и прямой установкой на USB/HDD.",
        "内蔵高速エンジンで展開し、展開前後の空き容量を二重確認してUSB/HDDへ直接インストールします。"
    ],
    "arch_src_lbl": [
        "Compressed Game Archive (.zip, .7z, .rar, .tar, .gz, .xz, .bz2):",
        "Arquivo Compactado do Jogo (.zip, .7z, .rar, .tar, .gz, .xz, .bz2):",
        "Ficheiro Compactado do Jogo (.zip, .7z, .rar, .tar, .gz, .xz, .bz2):",
        "Archivo Comprimido del Juego (.zip, .7z, .rar, .tar, .gz, .xz, .bz2):",
        "Архив с игрой (.zip, .7z, .rar, .tar, .gz, .xz, .bz2):",
        "圧縮ゲームファイル (.zip, .7z, .rar, .tar, .gz, .xz, .bz2):"
    ],
    "arch_dst_lbl": [
        "Destination Drive / Folder (USB or HDD):",
        "Destino (Pendrive ou HD):",
        "Destino (Pen USB ou Disco):",
        "Destino (Pendrive o Disco HDD):",
        "Назначение (USB или HDD):",
        "転送先ドライブ / フォルダ (USB/HDD):"
    ],
    "arch_name_lbl": [
        "Custom Game Name (optional — auto-detected from extracted image):",
        "Nome do Jogo (opcional — detectado automaticamente após extrair):",
        "Nome do Jogo (opcional — detetado automaticamente após extrair):",
        "Nombre del Juego (opcional — detectado al descomprimir):",
        "Название игры (необязательно — определится автоматически):",
        "ゲーム名（任意 — 展開後に自動検出）:"
    ],
    "arch_auto_split": [
        "Auto-split games > 4 GB on FAT32 drives (USBUtil / ul.cfg)",
        "Dividir automaticamente jogos > 4 GB em pendrive FAT32 (USBUtil)",
        "Dividir automaticamente jogos > 4 GB em FAT32 (USBUtil)",
        "Dividir automáticamente juegos > 4 GB en FAT32 (USBUtil)",
        "Авто-разделение игр > 4 ГБ на FAT32 (USBUtil)",
        "FAT32の4GB超ゲームを自動分割 (USBUtil)"
    ],
    "arch_auto_art": [
        "Download OPL cover art after install",
        "Baixar capa OPL após instalar",
        "Descarregar capa OPL após instalar",
        "Descargar carátula OPL al finalizar",
        "Скачать обложку OPL после установки",
        "インストール後にOPLカバーを取得"
    ],
    "arch_btn_inspect": [
        "Analyze Archive & Space",
        "Verificar Espaço",
        "Verificar Espaço",
        "Verificar Espacio",
        "Проверить место",
        "容量と中身を確認"
    ],
    "arch_btn_start": [
        "EXTRACT & INSTALL TO DRIVE",
        "DESCOMPACTAR E INSTALAR",
        "DESCOMPACTAR E INSTALAR",
        "DESCOMPRIMIR E INSTALAR",
        "РАСПАКОВАТЬ И УСТАНОВИТЬ",
        "展開してドライブへ転送"
    ],
    "arch_btn_cancel": [
        "Cancel",
        "Cancelar",
        "Cancelar",
        "Cancelar",
        "Отмена",
        "キャンセル"
    ],
    "arch_space_box": [
        "SPACE VERIFICATION (PRE & POST EXTRACTION)",
        "VERIFICAÇÃO DE ESPAÇO (PRÉ E PÓS-EXTRAÇÃO)",
        "VERIFICAÇÃO DE ESPAÇO (PRÉ E PÓS-EXTRAÇÃO)",
        "VERIFICACIÓN DE ESPACIO (ANTES Y DESPUÉS)",
        "ПРОВЕРКА СВОБОДНОГО МЕСТА (ДО И ПОСЛЕ)",
        "空き容量チェック（展開前・展開後）"
    ],
    "arch_lbl_est": [
        "Estimated uncompressed size",
        "Tamanho provável descompactado",
        "Tamanho provável descompactado",
        "Tamaño estimado descomprimido",
        "Ожидаемый размер после распаковки",
        "展開後の予想サイズ"
    ],
    "arch_lbl_win": [
        "Windows temporary drive free space",
        "Espaço livre no Windows (extração)",
        "Espaço livre no Windows (extração)",
        "Espacio libre en Windows (extracción)",
        "Свободно на диске Windows (врем.)",
        "Windows一時領域の空き容量"
    ],
    "arch_lbl_dst": [
        "Destination drive free space",
        "Espaço livre no Pendrive / HD",
        "Espaço livre na Pen / Disco",
        "Espacio libre en Pendrive / HDD",
        "Свободно на USB / HDD",
        "転送先ドライブの空き容量"
    ],
    "arch_lbl_real": [
        "Verified real extracted size",
        "Tamanho real pós-extração",
        "Tamanho real pós-extração",
        "Tamaño real tras extraer",
        "Фактический размер после распаковки",
        "展開後の実測サイズ"
    ],
    "arch_ready": [
        "Select a compressed archive and destination drive.",
        "Selecione um arquivo compactado e o pendrive ou HD de destino.",
        "Selecione um ficheiro compactado e o destino.",
        "Selecciona un archivo comprimido y la unidad destino.",
        "Выберите архив и целевой диск.",
        "圧縮ファイルと転送先ドライブを選択してください。"
    ],
    "arch_done": [
        "Archive extracted and installed to destination successfully!",
        "Jogo descompactado e instalado no destino com sucesso!",
        "Jogo descompactado e instalado no destino com sucesso!",
        "¡Juego descomprimido e instalado en el destino con éxito!",
        "Игра успешно распакована и установлена!",
        "ゲームの展開とインストールが完了しました！"
    ],
    "arch_browse_folder": [
        "Folder...",
        "Pasta...",
        "Pasta...",
        "Carpeta...",
        "Папка...",
        "フォルダ..."
    ],

    # Beta Options & PS2 Hardware Studio UI (Beta)
    "beta_open_btn": [
        "Developer / Beta Options...",
        "Opções em Desenvolvimento (Beta)...",
        "Opções em Desenvolvimento (Beta)...",
        "Opciones en Desarrollo (Beta)...",
        "Экспериментальные функции (Beta)...",
        "開発中オプション (Beta)..."
    ],
    "beta_title": [
        "Developer & Beta Options",
        "Opções em Desenvolvimento (Beta)",
        "Opções em Desenvolvimento (Beta)",
        "Opciones en Desarrollo (Beta)",
        "Функции в разработке (Beta)",
        "開発中・ベータ機能"
    ],
    "beta_sub": [
        "Experimental features disabled by default. Toggle safely at any time without losing your data.",
        "Recursos experimentais desativados por padrão. Você pode ativar ou desativar a qualquer momento sem perder seus dados.",
        "Recursos experimentais desativados por padrão. Pode ativar ou desativar a qualquer momento sem perder dados.",
        "Funciones experimentales desactivadas por defecto. Actívalas o desactívalas cuando quieras sin perder datos.",
        "Экспериментальные функции отключены по умолчанию. Их можно безопасно включать и отключать в любой момент.",
        "デフォルトでは無効の実験的機能です。データを失うことなくいつでも切り替えられます。"
    ],
    "beta_notice": [
        "BETA CHANNEL — Changes apply immediately and remain saved in your profile.",
        "CANAL BETA — As alterações são aplicadas na hora e ficam salvas na sua configuração.",
        "CANAL BETA — As alterações são aplicadas de imediato e guardadas na sua configuração.",
        "CANAL BETA — Los cambios se aplican al instante y se guardan en tu perfil.",
        "БЕТА-КАНАЛ — Изменения применяются сразу и сохраняются в профиле.",
        "ベータ機能 — 変更は即座に適用され、設定に保存されます。"
    ],
    "beta_ui_title": [
        "PS2 Hardware Studio Interface (Rebuilt from Scratch)",
        "Nova Interface PS2 Hardware Studio (Refeita do Zero)",
        "Nova Interface PS2 Hardware Studio (Refeita de Raiz)",
        "Nueva Interfaz PS2 Hardware Studio (Hecha desde Cero)",
        "Новый интерфейс PS2 Hardware Studio (с нуля)",
        "新UI: PS2 Hardware Studio（完全刷新）"
    ],
    "beta_ui_desc": [
        "Replaces the default layout with a matte hardware-inspired PS2 workstation: top command bar, collapsible rail, split-pane library inspector, live OPL folder matrix, and hardware status strip.",
        "Substitui a interface padrão por uma estação de trabalho PS2 feita do zero: barra superior de comandos, menu lateral retrátil, inspetor lateral na Biblioteca, matriz de pastas OPL ao vivo e barra de status de hardware.",
        "Substitui a interface padrão por uma estação PS2 construída de raiz: barra superior, painel lateral retrátil, inspetor na Biblioteca e matriz OPL ao vivo.",
        "Reemplaza la interfaz estándar por una estación PS2 desde cero: barra superior, riel colapsable, inspector lateral de biblioteca y matriz OPL en vivo.",
        "Заменяет стандартный интерфейс на рабочую станцию PS2: верхняя панель команд, складное меню, боковой инспектор библиотеки и строка состояния железа.",
        "標準UIを刷新し、上部コマンドバー、折りたたみサイドレール、ライブラリ詳細インスペクター、OPLフォルダ状態表示を備えます。"
    ],
    "beta_compact_title": [
        "High-Density Compact Mode",
        "Modo Compacto de Alta Densidade",
        "Modo Compacto de Alta Densidade",
        "Modo Compacto de Alta Densidad",
        "Компактный режим высокой плотности",
        "高密度コンパクト表示"
    ],
    "beta_compact_desc": [
        "Reduces row heights and panel margins in the Studio UI to display more games and technical metrics on screen.",
        "Reduz altura de linhas e margens na Nova Interface para exibir mais jogos e informações técnicas simultaneamente.",
        "Reduz altura de linhas e margens na Nova Interface para mostrar mais jogos e dados técnicos no ecrã.",
        "Reduce altura de filas y márgenes en la Nueva Interfaz para mostrar más juegos y métricas en pantalla.",
        "Уменьшает отступы и высоту строк в новом интерфейсе для отображения большего числа игр.",
        "行の高さと余白を詰め、新UIでより多くのゲームと情報を一覧表示します。"
    ],
    "beta_hwrail_title": [
        "Live Bottom Hardware & Engine Status Bar",
        "Barra Inferior de Hardware & Motores ao Vivo",
        "Barra Inferior de Hardware & Motores ao Vivo",
        "Barra Inferior de Hardware y Motores en Vivo",
        "Нижняя панель статуса железа и движков",
        "下部ハードウェア＆エンジン状態バー"
    ],
    "beta_hwrail_desc": [
        "Displays active USB free space, library total, patch level, and 7-Zip/LZ4/PCSX2 engine readiness at the bottom of the Studio window.",
        "Exibe espaço livre do USB ativo, total da biblioteca, nível de patch e status dos motores (7-Zip / LZ4 / PCSX2) na base da janela Studio.",
        "Mostra espaço livre USB, total da biblioteca, patch ativo e estado dos motores na base da janela Studio.",
        "Muestra espacio libre USB, total de biblioteca, nivel de parche y estado de motores (7-Zip / LZ4 / PCSX2) en la parte inferior.",
        "Показывает свободное место USB, размер библиотеки, уровень патча и готовность 7-Zip/LZ4/PCSX2 внизу окна.",
        "ウィンドウ下部にUSB空き容量、ライブラリ合計、パッチ状態、各エンジンの準備状況を表示します。"
    ],
    "beta_keys_title": [
        "Desktop Keyboard Shortcuts (Ctrl+K, F5, Ctrl+,)",
        "Atalhos de Teclado Desktop (Ctrl+K, F5, Ctrl+,)",
        "Atalhos de Teclado Desktop (Ctrl+K, F5, Ctrl+,)",
        "Atajos de Teclado (Ctrl+K, F5, Ctrl+,)",
        "Горячие клавиши (Ctrl+K, F5, Ctrl+,)",
        "キーボードショートカット (Ctrl+K, F5, Ctrl+,)"
    ],
    "beta_keys_desc": [
        "Enables Ctrl+K quick command & game palette, F5 drive/library refresh, and Ctrl+, for Preferences.",
        "Ativa Ctrl+K (Paleta de Comandos para ir a qualquer aba ou jogo), F5 (atualizar pendrives) e Ctrl+, (Configurações).",
        "Ativa Ctrl+K (Paleta de Comandos), F5 (atualizar unidades) e Ctrl+, (Definições).",
        "Activa Ctrl+K (Paleta de Comandos), F5 (actualizar unidades) y Ctrl+, (Ajustes).",
        "Включает Ctrl+K (палитра команд и игр), F5 (обновить USB) и Ctrl+, (настройки).",
        "Ctrl+K（コマンドパレット）、F5（更新）、Ctrl+,（設定）を有効にします。"
    ],
    "beta_patchpanel_title": [
        "Show Patch Status Panel inside Settings",
        "Exibir Painel de Status de Patches nas Configurações",
        "Mostrar Painel de Estado de Patches nas Definições",
        "Mostrar Panel de Estado de Parches en Ajustes",
        "Показывать панель статуса патчей в настройках",
        "設定画面にパッチ状態パネルを表示"
    ],
    "beta_patchpanel_desc": [
        "Shows installed patch level, downloaded patch history, and 1-click pending patch install inside Preferences.",
        "Exibe o patch instalado atualmente, histórico de patches baixados e botão de atualização em 1 clique dentro das Configurações.",
        "Mostra o patch instalado, histórico e instalação com 1 clique nas Definições.",
        "Muestra el parche actual, historial y botón de instalación en 1 clic dentro de Ajustes.",
        "Показывает текущий патч, историю и установку ожидающего патча в 1 клик.",
        "現在のパッチレベル、履歴、待機パッチのワンクリック導入を設定画面に表示します。"
    ],
    "beta_reset_btn": [
        "Reset Beta Defaults",
        "Desativar Todas as Opções Beta",
        "Desativar Todas as Opções Beta",
        "Restablecer Valores Beta",
        "Сбросить все бета-опции",
        "ベータ設定をすべて初期化"
    ],
    "beta_apply_btn": [
        "Apply & Close",
        "Aplicar e Fechar",
        "Aplicar e Fechar",
        "Aplicar y Cerrar",
        "Применить и закрыть",
        "適用して閉じる"
    ],
    "beta_badge_off": [
        "OFF (Default)",
        "DESATIVADO (Padrão)",
        "DESATIVADO (Padrão)",
        "DESACTIVADO (Por defecto)",
        "ВЫКЛ (По умолч.)",
        "OFF（標準）"
    ],
    "beta_badge_on": [
        "ENABLED",
        "ATIVADO",
        "ATIVADO",
        "ACTIVADO",
        "ВКЛЮЧЕНО",
        "ON"
    ],
    "studio_cmd_placeholder": [
        "Jump to tool or search game... (Ctrl+K)",
        "Ir para ferramenta ou buscar jogo... (Ctrl+K)",
        "Ir para ferramenta ou procurar jogo... (Ctrl+K)",
        "Ir a herramienta o buscar juego... (Ctrl+K)",
        "Перейти к инструменту или игре... (Ctrl+K)",
        "ツール・ゲームをクイック検索... (Ctrl+K)"
    ],
    "studio_inspector_empty": [
        "Select a game on the left to inspect its ID, format, OPL artwork, and launch actions.",
        "Selecione um jogo na lista ao lado para ver detalhes, ID, capa OPL local e ações rápidas.",
        "Selecione um jogo na lista ao lado para ver detalhes, ID, capa OPL e ações rápidas.",
        "Selecciona un juego en la lista para ver su ID, formato, carátula OPL y acciones.",
        "Выберите игру слева для просмотра ID, формата, обложки OPL и быстрых действий.",
        "左のリストからゲームを選択すると、ID・形式・OPLカバー・操作が表示されます。"
    ],

    # Christmas Theme & Snow Mode
    "set_xmas_mode": [
        "Christmas Mode (Festive Theme + Falling Snowflakes)",
        "Modo Natal (Tema Natalino + Flocos de Neve Caindo)",
        "Modo Natal (Tema Natalício + Flocos de Neve)",
        "Modo Navidad (Tema Navideño + Copos de Nieve)",
        "Рождественский режим (Тема + Падающий снег)",
        "クリスマスモード（ホリデーテーマ＋雪アニメーション）"
    ],

    # Debug Console Window
    "debug_btn": [
        "Debug",
        "Debug",
        "Debug",
        "Debug",
        "Debug",
        "Debug"
    ],
    "debug_title": [
        "PS2Manager — Debug & Diagnostics",
        "PS2Manager — Console de Debug & Diagnóstico",
        "PS2Manager — Consola de Debug & Diagnóstico",
        "PS2Manager — Consola de Debug y Diagnóstico",
        "PS2Manager — Отладка и Диагностика",
        "PS2Manager — デバッグ＆診断ツール"
    ],

    # Batch ISO <-> ZSO Converter
    "iso_mode_batch_zso": [
        "Batch ISO ⇄ ZSO",
        "Lote ISO ⇄ ZSO",
        "Lote ISO ⇄ ZSO",
        "Lote ISO ⇄ ZSO",
        "Пакетный ISO ⇄ ZSO",
        "一括 ISO ⇄ ZSO"
    ],
    "iso_batch_add": [
        "+ Add Files",
        "+ Adicionar Arquivos",
        "+ Adicionar Ficheiros",
        "+ Añadir Archivos",
        "+ Добавить файлы",
        "+ ファイル追加"
    ],
    "iso_batch_folder": [
        "+ Add Folder",
        "+ Adicionar Pasta",
        "+ Adicionar Pasta",
        "+ Añadir Carpeta",
        "+ Добавить папку",
        "+ フォルダ追加"
    ],
    "iso_batch_start": [
        "CONVERT ALL IN QUEUE",
        "CONVERTER TODA A FILA",
        "CONVERTER TODA A FILA",
        "CONVERTIR TODA LA COLA",
        "КОНВЕРТИРОВАТЬ ВСЮ ОЧЕРЕДЬ",
        "キューを一括変換"
    ],

    # V1.11 Complete English-first Localization Keys (Setup, Debug, Studio, Batch ZSO, Dashboard)
    "usb_none_short": ["USB: none", "USB: nenhum", "USB: nenhum", "USB: ninguno", "USB: нет", "USB: なし"],
    "usb_disconnected": ["USB: disconnected", "USB: desconectado", "USB: desligado", "USB: desconectado", "USB: отключен", "USB: 未接続"],
    "usb_active_fmt": ["USB: {n} active", "USB: {n} ativo(s)", "USB: {n} ativo(s)", "USB: {n} activo(s)", "USB: {n} актив.", "USB: {n}台接続"],
    "usb_connected_fmt": ["USB: {n} connected", "USB: {n} conectado(s)", "USB: {n} ligado(s)", "USB: {n} conectado(s)", "USB: {n} подкл.", "USB: {n}台接続"],
    "free_word": ["free", "livre", "livre", "libre", "свободно", "空き"],
    "hint_install_short": ["ISO / ZSO  |  Batch  |  USBUtil >4GB", "ISO / ZSO  |  Lote  |  USBUtil >4GB", "ISO / ZSO  |  Lote  |  USBUtil >4GB", "ISO / ZSO  |  Lote  |  USBUtil >4GB", "ISO / ZSO  |  Пакет  |  USBUtil >4ГБ", "ISO / ZSO  |  一括  |  USBUtil >4GB"],
    "hint_lib_short": ["Browse local ISOs & test in PCSX2", "Explorar ISOs locais & testar no PCSX2", "Explorar ISOs locais & testar no PCSX2", "Explorar ISOs locales y probar en PCSX2", "Локальные ISO и запуск в PCSX2", "ローカルISO閲覧＆PCSX2テスト"],
    "hint_usb_short": ["OPL Folders, Defrag & MD5/SHA-1", "Estrutura OPL, Defrag & MD5/SHA-1", "Estrutura OPL, Defrag & MD5/SHA-1", "Carpetas OPL, Defrag y MD5/SHA-1", "Папки OPL, Дефраг и MD5/SHA-1", "OPLフォルダ・最適化・ハッシュ検証"],
    "hint_opl_short": ["Modes 1-6, DMA, GSM & Widescreen", "Modos 1-6, DMA, GSM & Widescreen", "Modos 1-6, DMA, GSM & Widescreen", "Modos 1-6, DMA, GSM y 16:9", "Режимы 1-6, DMA, GSM и 16:9", "互換モード1-6・DMA・GSM・16:9"],
    "hint_mc_short": [".PSU Saves & .PS2 / .BIN Converter", "Saves .PSU e Conversor .PS2 / .BIN", "Saves .PSU e Conversor .PS2 / .BIN", "Partidas .PSU y Conversor .PS2 / .BIN", "Сейвы .PSU и Конвертер .PS2 / .BIN", ".PSUセーブ＆.PS2/.BIN変換"],
    "btn_back_short": ["< Back", "< Voltar", "< Voltar", "< Atrás", "< Назад", "< 戻る"],
    "setup_step_1": ["1. Language", "1. Idioma", "1. Idioma", "1. Idioma", "1. Язык", "1. 言語"],
    "setup_step_2": ["2. PS2 Console", "2. Console PS2", "2. Consola PS2", "2. Consola PS2", "2. Консоль PS2", "2. PS2本体"],
    "setup_step_3": ["3. Appearance", "3. Aparência", "3. Aparência", "3. Apariencia", "3. Внешний вид", "3. 外観"],
    "setup_step_4": ["4. Environment", "4. Ambiente", "4. Ambiente", "4. Entorno", "4. Среда", "4. 環境"],
    "setup_step_5": ["5. Finish", "5. Concluir", "5. Concluir", "5. Finalizar", "5. Готово", "5. 完了"],
    "setup_welcome_title": ["Welcome to PS2 Manager", "Bem-vindo ao PS2 Manager", "Bem-vindo ao PS2 Manager", "Bienvenido a PS2 Manager", "Добро пожаловать в PS2 Manager", "PS2 Manager へようこそ"],
    "setup_console_title": ["Your PlayStation 2 Profile", "Perfil do seu PlayStation 2", "Perfil da sua PlayStation 2", "Perfil de tu PlayStation 2", "Профиль вашей PlayStation 2", "PlayStation 2 プロファイル"],
    "setup_play_method": ["How do you usually play your PS2 games?", "Como você costuma rodar seus jogos?", "Como costuma correr os seus jogos?", "¿Cómo sueles jugar tus juegos de PS2?", "Как вы обычно запускаете игры PS2?", "普段どの方法でPS2ゲームをプレイしますか？"],
    "setup_appearance_title": ["Appearance, Christmas Mode & Audio", "Aparência, Tema Natal & Áudio", "Aparência, Modo Natal & Áudio", "Apariencia, Modo Navidad y Audio", "Внешний вид, Рождество и Звук", "外観・クリスマスモード・オーディオ"],
    "setup_enable_studio": ["Enable New PS2 Hardware Studio UI (Beta)", "Ativar Nova Interface PS2 Hardware Studio (Beta)", "Ativar Nova Interface PS2 Hardware Studio (Beta)", "Activar Nueva Interfaz PS2 Hardware Studio (Beta)", "Включить новый интерфейс PS2 Hardware Studio (Beta)", "新UI「PS2 Hardware Studio (Beta)」を有効化"],
    "setup_env_title": ["System Detection, Library & Privacy", "Detecção do Sistema, Biblioteca & Privacidade", "Deteção do Sistema, Biblioteca & Privacidade", "Detección del Sistema, Biblioteca y Privacidad", "Диагностика системы, Библиотека и Приватность", "システム検出・ライブラリ・プライバシー"],
    "setup_iso_folder_lbl": ["Initial PS2 ISO folder (optional — scans on finish):", "Pasta inicial de ISOs PS2 (opcional — escaneia ao concluir):", "Pasta inicial de ISOs PS2 (opcional — analisa ao concluir):", "Carpeta inicial de ISOs PS2 (opcional — escanea al terminar):", "Начальная папка с ISO PS2 (необязательно):", "初期PS2 ISOフォルダ（任意・完了時にスキャン）:"],
    "setup_iso_folder_ph": ["No folder selected (you can add games later)", "Nenhuma pasta selecionada (pode adicionar depois)", "Nenhuma pasta selecionada (pode adicionar depois)", "Ninguna carpeta seleccionada (puedes añadir después)", "Папка не выбрана (можно добавить позже)", "フォルダ未選択（後から追加できます）"],
    "setup_telem_lbl": ["Telemetry & Diagnostics:", "Telemetria e Diagnóstico:", "Telemetria e Diagnóstico:", "Telemetría y Diagnóstico:", "Телеметрия и диагностика:", "テレメトリと診断:"],
    "setup_telem_full": ["Full (helps improve PS2Manager — recommended)", "Completa (ajuda a melhorar o PS2Manager — recomendado)", "Completa (ajuda a melhorar o PS2Manager — recomendado)", "Completa (ayuda a mejorar PS2Manager — recomendado)", "Полная (помогает улучшать PS2Manager — рекомендуется)", "フル（改善に協力 — 推奨）"],
    "setup_telem_min": ["Minimal (basic online presence only)", "Mínima (apenas presença online básica)", "Mínima (apenas presença online básica)", "Mínima (solo presencia online básica)", "Минимальная (только статус онлайн)", "最小（オンライン状態のみ）"],
    "setup_telem_off": ["Disabled (maximum privacy)", "Desativada (privacidade máxima)", "Desativada (privacidade máxima)", "Desactivada (privacidad máxima)", "Отключена (максимальная приватность)", "無効（最大プライバシー）"],
    "setup_launch_btn": ["Launch PS2Manager", "Iniciar PS2Manager", "Iniciar PS2Manager", "Iniciar PS2Manager", "Запустить PS2Manager", "PS2Manager を起動"],
    "setup_sum_lang": ["Language", "Idioma", "Idioma", "Idioma", "Язык", "言語"],
    "setup_sum_console": ["PS2 Console", "Console PS2", "Consola PS2", "Consola PS2", "Консоль PS2", "PS2本体"],
    "setup_sum_theme": ["Theme / Christmas", "Tema / Modo Natal", "Tema / Modo Natal", "Tema / Navidad", "Тема / Рождество", "テーマ / クリスマス"],
    "setup_sum_ui": ["Interface", "Interface", "Interface", "Interfaz", "Интерфейс", "インターフェース"],
    "setup_sum_audio": ["Audio / BGM", "Áudio / BGM", "Áudio / BGM", "Audio / BGM", "Звук / Музыка", "効果音 / BGM"],
    "setup_sum_telem": ["Telemetry", "Telemetria", "Telemetria", "Telemetría", "Телеметрия", "テレメトリ"],
    "setup_sum_scan": ["Scan ISOs", "Escanear ISOs", "Analisar ISOs", "Escanear ISOs", "Скан ISO", "ISOスキャン"],
    "setup_ui_std": ["Standard V4", "Padrão V4", "Padrão V4", "Estándar V4", "Стандартный V4", "標準 V4"],
    "word_on": ["ENABLED", "ATIVADO", "ATIVADO", "ACTIVADO", "ВКЛ", "有効"],
    "word_off": ["DISABLED", "DESATIVADO", "DESATIVADO", "DESACTIVADO", "ВЫКЛ", "無効"],
    "word_no": ["No", "Não", "Não", "No", "Нет", "いいえ"],
    "word_yes": ["Yes", "Sim", "Sim", "Sí", "Да", "はい"],
    "word_ready": ["READY", "PRONTO", "PRONTO", "LISTO", "ГОТОВ", "準備完了"],
    "word_all": ["All", "Todos", "Todos", "Todos", "Все", "すべて"],
    "studio_diag_hdr": ["ENGINE DIAGNOSTICS", "DIAGNÓSTICO DE MOTORES", "DIAGNÓSTICO DE MOTORES", "DIAGNÓSTICO DE MOTORES", "ДИАГНОСТИКА ДВИЖКОВ", "エンジン診断"],
    "studio_lib_hdr": ["LIBRARY & SHORTCUTS", "BIBLIOTECA & ATALHOS", "BIBLIOTECA & ATALHOS", "BIBLIOTECA Y ATAJOS", "БИБЛИОТЕКА И ЯРЛЫКИ", "ライブラリ＆ショートカット"],
    "studio_no_games": ["No games listed in library.", "Nenhum jogo listado na biblioteca.", "Nenhum jogo listado na biblioteca.", "No hay juegos en la biblioteca.", "В библиотеке нет игр.", "ライブラリにゲームがありません。"],
    "studio_title_col": ["TITLE", "TÍTULO", "TÍTULO", "TÍTULO", "НАЗВАНИЕ", "タイトル"],
    "studio_inspector_hdr": ["GAME INSPECTOR", "INSPETOR DE JOGO", "INSPETOR DE JOGO", "INSPECTOR DE JUEGO", "ИНСПЕКТОР ИГРЫ", "ゲームインスペクター"],
    "studio_cmd_empty": ["No matching command or game found.", "Nenhum comando ou jogo encontrado.", "Nenhum comando ou jogo encontrado.", "No se encontró ningún comando o juego.", "Команды или игры не найдены.", "該当するコマンドやゲームがありません。"],
    "studio_cmd_refresh": ["Refresh USB Drives & Library (F5)", "Atualizar Unidades USB & Biblioteca (F5)", "Atualizar Unidades USB & Biblioteca (F5)", "Actualizar USB y Biblioteca (F5)", "Обновить USB и библиотеку (F5)", "USBドライブとライブラリを更新 (F5)"],
    "studio_refreshed": ["USB drives and library refreshed.", "Unidades USB e biblioteca atualizadas.", "Unidades USB e biblioteca atualizadas.", "Unidades USB y biblioteca actualizadas.", "USB и библиотека обновлены.", "USBドライブとライブラリを更新しました。"],
    "studio_log_exported": ["Diagnostic log exported to Desktop.", "Log de diagnóstico exportado na Área de Trabalho.", "Log exportado para o Ambiente de Trabalho.", "Log exportado al Escritorio.", "Лог экспортирован на Рабочий стол.", "診断ログをデスクトップへ出力しました。"],
    "studio_module_pfx": ["MODULE", "MÓDULO", "MÓDULO", "MÓDULO", "МОДУЛЬ", "モジュール"],
    "studio_lib_stat": ["LIBRARY", "BIBLIOTECA", "BIBLIOTECA", "BIBLIOTECA", "БИБЛИОТЕКА", "ライブラリ"],
    "studio_games_word": ["games", "jogos", "jogos", "juegos", "игр", "本"],
    "studio_create_opl": ["Create OPL", "Criar OPL", "Criar OPL", "Crear OPL", "Создать OPL", "OPL作成"],
    "studio_sort_name": ["Name A-Z", "Nome A-Z", "Nome A-Z", "Nombre A-Z", "Имя A-Z", "名前順"],
    "studio_sort_size": ["Size ↓", "Tamanho ↓", "Tamanho ↓", "Tamaño ↓", "Размер ↓", "サイズ順"],
    "studio_sort_id": ["Game ID", "Game ID", "Game ID", "Game ID", "Game ID", "ゲームID"],
    "studio_banner_title": ["PS2 Hardware Studio (Beta) is active", "PS2 Hardware Studio (Beta) está ativo", "PS2 Hardware Studio (Beta) está ativo", "PS2 Hardware Studio (Beta) está activo", "PS2 Hardware Studio (Beta) активен", "PS2 Hardware Studio (Beta) が有効です"],
    "studio_banner_desc": ["Manage experimental features or return to the standard interface anytime.", "Gerencie recursos experimentais ou volte para a interface padrão a qualquer momento.", "Gira recursos experimentais ou volte à interface padrão a qualquer momento.", "Administra funciones experimentales o vuelve a la interfaz estándar.", "Управляйте экспериментальными функциями или вернитесь к стандартному UI.", "実験的機能の管理や標準UIへの切替をいつでも行えます。"],
    "studio_pcsx2_lbl": ["Custom PCSX2 Path (optional):", "Caminho Personalizado do PCSX2 (opcional):", "Caminho Personalizado do PCSX2 (opcional):", "Ruta Personalizada de PCSX2 (opcional):", "Свой путь к PCSX2 (необязательно):", "カスタムPCSX2パス（任意）:"],
    "studio_pcsx2_ph": ["Automatic (pcsx2/ folder)", "Automático (pasta pcsx2/)", "Automático (pasta pcsx2/)", "Automático (carpeta pcsx2/)", "Автоматически (папка pcsx2/)", "自動検出 (pcsx2/ フォルダ)"],
    "studio_pcsx2_saved": ["PCSX2 path saved!", "Caminho do PCSX2 salvo!", "Caminho do PCSX2 guardado!", "¡Ruta de PCSX2 guardada!", "Путь PCSX2 сохранен!", "PCSX2パスを保存しました！"],
    "studio_apa_empty": ["No APA partitions found.", "Nenhuma partição APA encontrada.", "Nenhuma partição APA encontrada.", "No se encontraron particiones APA.", "Разделы APA не найдены.", "APAパーティションが見つかりません。"],
    "studio_inst_hint": ["Select an .ISO, .ZSO or .BIN image to inspect ID, size, and OPL compatibility.", "Selecione uma imagem .ISO, .ZSO ou .BIN para inspecionar ID, tamanho e compatibilidade OPL.", "Selecione uma imagem .ISO, .ZSO ou .BIN para inspecionar ID, tamanho e compatibilidade.", "Selecciona una imagen .ISO, .ZSO o .BIN para inspeccionar ID y compatibilidad.", "Выберите .ISO, .ZSO или .BIN для проверки ID, размера и совместимости.", ".ISO/.ZSO/.BIN を選択するとID・サイズ・OPL互換性を確認できます。"],
    "studio_inst_wait": ["Space & write mode: waiting for selection", "Espaço e modo de gravação: aguardando seleção", "Espaço e modo de gravação: a aguardar seleção", "Espacio y modo de escritura: esperando selección", "Место и режим записи: ожидание выбора", "容量と書き込み方式: ファイル選択待ち"],
    "bz_dir_to_zso": ["ISO -> ZSO (Compress)", "ISO -> ZSO (Comprimir)", "ISO -> ZSO (Comprimir)", "ISO -> ZSO (Comprimir)", "ISO -> ZSO (Сжать)", "ISO -> ZSO (圧縮)"],
    "bz_dir_to_iso": ["ZSO -> ISO (Decompress)", "ZSO -> ISO (Descomprimir)", "ZSO -> ISO (Descomprimir)", "ZSO -> ISO (Descomprimir)", "ZSO -> ISO (Распаковать)", "ZSO -> ISO (展開)"],
    "bz_out_lbl": ["Output Folder (optional):", "Pasta de Saída (opcional):", "Pasta de Saída (opcional):", "Carpeta de Salida (opcional):", "Папка вывода (необязательно):", "出力フォルダ（任意）:"],
    "bz_out_ph": ["Same folder as each source file", "Mesma pasta de cada arquivo original", "Mesma pasta de cada ficheiro original", "Misma carpeta que cada archivo original", "Та же папка, что у исходника", "各元ファイルと同じフォルダ"],
    "bz_del_orig": ["Delete originals after converting", "Apagar originais após converter", "Apagar originais após converter", "Eliminar originales al convertir", "Удалить исходники после конвертации", "変換後に元ファイルを削除"],
    "bz_cur_size": ["CURRENT SIZE", "TAMANHO ATUAL", "TAMANHO ATUAL", "TAMAÑO ACTUAL", "ТЕКУЩИЙ РАЗМЕР", "現在のサイズ"],
    "bz_est_size": ["ESTIMATED OUTPUT", "ESTIMADO PÓS-CONVERSÃO", "ESTIMADO PÓS-CONVERSÃO", "ESTIMADO FINAL", "ОЖИДАЕМЫЙ РАЗМЕР", "変換後予測サイズ"],
    "bz_est_save": ["ESTIMATED SAVINGS", "ECONOMIA ESTIMADA", "POUPANÇA ESTIMADA", "AHORRO ESTIMADO", "ОЖИД. ЭКОНОМИЯ", "予測節約容量"],
    "bz_queue_hdr": ["QUEUE", "FILA", "FILA", "COLA", "ОЧЕРЕДЬ", "キュー"],
    "bz_files_cnt": ["{n} file(s)", "{n} arquivo(s)", "{n} ficheiro(s)", "{n} archivo(s)", "{n} файл(ов)", "{n} ファイル"],
    "bz_empty_hint": ["Add .ISO or .ZSO files to estimate real space savings.", "Adicione arquivos .ISO ou .ZSO para estimar economia de espaço.", "Adicione ficheiros .ISO ou .ZSO para estimar poupança de espaço.", "Añade archivos .ISO o .ZSO para estimar ahorro de espacio.", "Добавьте .ISO или .ZSO для оценки экономии места.", ".ISO または .ZSO を追加して節約容量を予測します。"],
    "bz_calc_est": ["Calculating real compression estimate (LZ4 sampling)...", "Calculando estimativa real de compressão (amostragem LZ4)...", "A calcular estimativa real de compressão (LZ4)...", "Calculando estimación real de compresión (LZ4)...", "Расчёт реальной оценки сжатия (LZ4)...", "実際の圧縮率を予測中 (LZ4サンプリング)..."],
    "bz_ready_fmt": ["Ready — {n} file(s) in queue.", "Pronto — {n} arquivo(s) na fila.", "Pronto — {n} ficheiro(s) na fila.", "Listo — {n} archivo(s) en cola.", "Готово — в очереди {n} файл(ов).", "準備完了 — キューに {n} 件。"],
    "bz_queue_empty": ["Queue is empty.", "Fila vazia.", "Fila vazia.", "Cola vacía.", "Очередь пуста.", "キューは空です。"],
    "bz_done_toast": ["Batch ISO/ZSO completed!", "Lote ISO/ZSO concluído!", "Lote ISO/ZSO concluído!", "¡Lote ISO/ZSO completado!", "Пакет ISO/ZSO завершён!", "一括 ISO/ZSO 変換完了！"],
    "arch_waiting": ["Waiting for extraction", "Aguardando extração", "A aguardar extração", "Esperando extracción", "Ожидание распаковки", "展開待機中"],
    "arch_cancelling": ["Cancelling and cleaning temporary files...", "Cancelando e limpando arquivos temporários...", "A cancelar e limpar ficheiros temporários...", "Cancelando y limpiando archivos temporales...", "Отмена и очистка временных файлов...", "キャンセル中・一時ファイルを削除しています..."],
    "beta_applied_studio": ["PS2 Hardware Studio (Beta) enabled", "PS2 Hardware Studio (Beta) ativado", "PS2 Hardware Studio (Beta) ativado", "PS2 Hardware Studio (Beta) activado", "PS2 Hardware Studio (Beta) включен", "PS2 Hardware Studio (Beta) を有効化しました"],
    "beta_applied_std": ["Beta options applied", "Opções Beta aplicadas", "Opções Beta aplicadas", "Opciones Beta aplicadas", "Бета-настройки применены", "ベータ設定を適用しました"],
    "dbg_tab_userdata": ["Userdata & Reset", "Userdata & Reset", "Userdata & Reset", "Userdata y Reset", "Данные и Сброс", "データ＆リセット"],
    "dbg_tab_system": ["System & Engines", "Sistema & Motores", "Sistema & Motores", "Sistema y Motores", "Система и Движки", "システム＆エンジン"],
    "dbg_tab_patches": ["Patches & Files", "Patches & Arquivos", "Patches & Ficheiros", "Parches y Archivos", "Патчи и Файлы", "パッチ＆ファイル"],
    "dbg_tab_logs": ["Logs & JSON", "Logs & JSON", "Logs & JSON", "Logs y JSON", "Логи и JSON", "ログ＆JSON"],
    "dbg_open_userdata": ["Open Userdata Folder", "Abrir Pasta Userdata", "Abrir Pasta Userdata", "Abrir Carpeta Userdata", "Открыть папку Userdata", "Userdataフォルダを開く"],
    "dbg_open_app": ["Open App Folder", "Abrir Pasta do App", "Abrir Pasta do App", "Abrir Carpeta del App", "Открыть папку App", "アプリフォルダを開く"],
    "dbg_reset_setup_t": ["Reset First-Run Setup Wizard", "Resetar Assistente de Primeira Execução (Setup)", "Repor Assistente de Configuração (Setup)", "Reiniciar Asistente Inicial (Setup)", "Сбросить мастер первой настройки", "初回セットアップをリセット"],
    "dbg_reset_setup_d": ["Sets setup_done=False and reopens the initial setup wizard to reconfigure PS2Manager.", "Marca setup_done=False e reabre a tela de configuração inicial para testar ou reconfigurar o PS2Manager.", "Define setup_done=False e reabre o assistente inicial.", "Establece setup_done=False y reabre el asistente inicial.", "Устанавливает setup_done=False и заново открывает мастер настройки.", "setup_done=False にして初回ウィザードを再表示します。"],
    "dbg_reset_setup_b": ["Reopen Setup", "Reabrir Setup", "Reabrir Setup", "Reabrir Setup", "Открыть Setup", "セットアップ再開"],
    "dbg_clear_lib_t": ["Clear Local Game Library", "Limpar Biblioteca de Jogos Local", "Limpar Biblioteca de Jogos Local", "Limpiar Biblioteca Local", "Очистить локальную библиотеку", "ローカルライブラリを消去"],
    "dbg_clear_lib_d": ["Removes all saved game entries from the Library list (does NOT delete your .ISO/.ZSO files from disk).", "Remove todos os jogos salvos na lista da Biblioteca (NÃO apaga seus arquivos .ISO/.ZSO do disco).", "Remove todos os jogos da Biblioteca (NÃO apaga os ficheiros ISO do disco).", "Elimina la lista de juegos de la Biblioteca (NO borra tus archivos .ISO/.ZSO).", "Удаляет записи игр из списка (НЕ удаляет файлы .ISO/.ZSO с диска).", "ライブラリ一覧のみ消去します（ディスク上のISO/ZSOは削除されません）。"],
    "dbg_clear_lib_b": ["Clear Library", "Limpar Biblioteca", "Limpar Biblioteca", "Limpiar Biblioteca", "Очистить список", "ライブラリ消去"],
    "dbg_clear_cache_t": ["Clear Temporary Caches & Locks", "Limpar Caches Temporários & Locks", "Limpar Caches Temporárias & Locks", "Limpiar Cachés Temporales y Locks", "Очистить временные кэши и блокировки", "一時キャッシュ＆ロック消去"],
    "dbg_clear_cache_d": ["Deletes old patches/*.zip cache, extract_tmp/, jogos.tmp, and stale active_transfer.lock files.", "Apaga patches/*.zip antigos, extract_tmp/, jogos.tmp e active_transfer.lock travados.", "Apaga caches antigas de patches, extract_tmp/ e locks presos.", "Elimina patches/*.zip antiguos, extract_tmp/ y bloqueos atascados.", "Удаляет старые кэши патчей, extract_tmp/ и зависшие блокировки.", "古いパッチキャッシュ・一時展開フォルダ・ロックファイルを削除します。"],
    "dbg_clear_cache_b": ["Clear Caches", "Limpar Caches", "Limpar Caches", "Limpiar Cachés", "Очистить кэш", "キャッシュ消去"],
    "dbg_clear_lp_t": ["Delete live_patch Folder (Revert to Base Code)", "Deletar Pasta live_patch (Voltar ao Código Base)", "Apagar Pasta live_patch (Voltar à Base)", "Eliminar Carpeta live_patch (Volver a Base)", "Удалить папку live_patch (Вернуться к базе)", "live_patch フォルダを削除（ベースに戻す）"],
    "dbg_clear_lp_d": ["Removes the live_patch folder inside user data to clear any applied hot-patch files.", "Remove o diretório live_patch na pasta de dados para eliminar qualquer hot-patch antigo aplicado.", "Remove a pasta live_patch nos dados do utilizador.", "Elimina la carpeta live_patch de los datos de usuario para quitar parches aplicados.", "Удаляет live_patch из папки данных для сброса всех хотфиксов.", "ユーザーデータ内の live_patch を削除して適用済みパッチをリセットします。"],
    "dbg_clear_lp_b": ["Clear live_patch", "Limpar live_patch", "Limpar live_patch", "Limpiar live_patch", "Удалить live_patch", "live_patch消去"],
    "dbg_del_data_t": ["Delete data.json (Reset Settings)", "Deletar data.json (Resetar Configurações)", "Apagar data.json (Repor Definições)", "Eliminar data.json (Restablecer Ajustes)", "Удалить data.json (Сбросить настройки)", "data.json を削除（設定初期化）"],
    "dbg_del_data_d": ["Deletes data.json (backs up to data.json.bak first) and restarts PS2Manager with default settings.", "Apaga data.json (cria cópia data.json.bak antes) e reinicia o PS2Manager com configurações padrão.", "Apaga data.json (cria cópia .bak) e reinicia o PS2Manager.", "Elimina data.json (crea respaldo .bak) y reinicia PS2Manager con valores predeterminados.", "Удаляет data.json (с резервной копией .bak) и перезапускает PS2Manager.", "data.json をバックアップ後に削除し、初期設定で再起動します。"],
    "dbg_del_data_b": ["Delete data.json", "Deletar data.json", "Apagar data.json", "Eliminar data.json", "Удалить data.json", "data.json削除"],
    "dbg_wipe_all_t": ["DELETE ALL USERDATA (Full Factory Reset)", "DELETAR TODO O USERDATA (Reset de Fábrica Completo)", "APAGAR TODO O USERDATA (Reposição de Fábrica)", "ELIMINAR TODO USERDATA (Restablecimiento de Fábrica)", "УДАЛИТЬ ВСЕ ДАННЫЕ (Полный сброс)", "全ユーザーデータを削除（完全初期化）"],
    "dbg_wipe_all_b": ["Delete Userdata", "Deletar Userdata", "Apagar Userdata", "Eliminar Userdata", "Удалить данные", "全データ削除"],
    "dbg_refresh_sys": ["Refresh Diagnostics", "Atualizar Diagnóstico", "Atualizar Diagnóstico", "Actualizar Diagnóstico", "Обновить диагностику", "診断を更新"],
    "dbg_rescan_usb": ["Force USB Rescan", "Forçar Rescan USB", "Forçar Rescan USB", "Forzar Escaneo USB", "Пересканировать USB", "USB強制再検出"],
    "dbg_test_snd": ["Test PS2 Sounds", "Testar Sons PS2", "Testar Sons PS2", "Probar Sonidos PS2", "Тест звуков PS2", "PS2音声テスト"],
    "dbg_toggle_con": ["Toggle Win32 Console", "Alternar Console Win32", "Alternar Consola Win32", "Alternar Consola Win32", "Консоль Win32", "Win32コンソール切替"],
    "dbg_check_patch": ["Check Server for Patch", "Verificar Patch no Servidor", "Verificar Patch no Servidor", "Buscar Parche en Servidor", "Проверить патчи на сервере", "サーバーのパッチ確認"],
    "dbg_rollback": ["Rollback Last Patch", "Reverter Último Patch (Rollback)", "Reverter Último Patch (Rollback)", "Revertir Último Parche", "Откатить последний патч", "最新パッチをロールバック"],
    "dbg_copy_all": ["Copy All", "Copiar Tudo", "Copiar Tudo", "Copiar Todo", "Копировать всё", "すべてコピー"],
    "dbg_export_log": ["Export .LOG", "Exportar .LOG", "Exportar .LOG", "Exportar .LOG", "Экспорт .LOG", ".LOG出力"]
}


class DataManager:
    def __init__(self):
        self._save_lock = threading.Lock()
        self.filepath = os.path.join(APP_DATA_DIR, "data.json")
        self.config = {
            "theme": "Midnight Neon",
            "sound_enabled": True,
            "tab_sound_enabled": True,
            "custom_pcsx2_path": "",
            "language": "EN",
            "setup_done": False,
            "ps2_model": "SCPH-9000x",
            "ps2_type": "SLIM",
            "animations": True,
            "anim_style": "Slide",
            "laptop_mode": False,
            "bgm_enabled": True,
            "last_cht_folder": "",
            "show_console": False,
            "last_news_id": 0,
            "bg_transparency": 0,
            "bg_blur": 0,
            "custom_bg_color": "",
            "custom_bg_image": "",
            "telemetry_mode": "full",
            "telemetry_install_id": "",
            "telemetry_user_num": 0,
            "telemetry_first_open": "",
            "telemetry_first_open_ts": 0,
            "telemetry_total_open_sec": 0,
            "telemetry_sessions": 0,
            "telemetry_tabs_time": {},
            "telemetry_tabs_count": {},
            "applied_patch_ids": [],
            "last_patch_id": 0,
            "installed_patch_version": 0,
            "installed_patch_versions": {},
            "downloaded_patch_versions": {},
            "last_downloaded_patch_version": 0,
            "patch_download_history": [],
            "last_pending_patch_version": 0,
            "last_pending_patch_id": 0,
            "boot_patch_checked_version": "",
            "boot_patch_verified_clean": False,
            "my_feedbacks": [],
            "beta_studio_ui": False,
            "beta_compact_density": False,
            "beta_live_hw_rail": True,
            "beta_keyboard_shortcuts": False,
            "beta_show_patch_panel": True,
            "studio_rail_collapsed": False,
            "christmas_mode": True,
            "ps2_play_method": "USB OPL"
        }
        self.library = []
        self.state = None
        self.load()

    def save(self):
        with self._save_lock:
            payload = {"config": self.config, "library": self.library, "state": self.state}
            tmp_p = f"{self.filepath}.{os.getpid()}.{threading.get_ident()}.tmp"
            try:
                os.makedirs(os.path.dirname(self.filepath), exist_ok=True)
                with open(tmp_p, 'w', encoding='utf-8') as f:
                    json.dump(payload, f, indent=4, ensure_ascii=False)
                    f.flush()
                    os.fsync(f.fileno())
                replaced = False
                for attempt in range(3):
                    try:
                        os.replace(tmp_p, self.filepath)
                        replaced = True
                        break
                    except PermissionError:
                        time.sleep(0.04 * (attempt + 1))
                if not replaced:
                    os.replace(tmp_p, self.filepath)
            except Exception:
                try:
                    with open(self.filepath, 'w', encoding='utf-8') as f:
                        json.dump(payload, f, indent=4, ensure_ascii=False)
                except Exception:
                    pass
            finally:
                if os.path.exists(tmp_p):
                    try:
                        os.remove(tmp_p)
                    except Exception:
                        pass

    def load(self):
        if not os.path.exists(self.filepath):
            return
        try:
            with open(self.filepath, 'r', encoding='utf-8') as f:
                parsed = json.load(f)
            self.config.update(parsed.get("config", {}))
            if self.config.get("language") not in LANGS:
                self.config["language"] = "EN"
            if self.config.get("theme") not in THEMES:
                self.config["theme"] = "Midnight Neon"
            if self.config.get("anim_style") not in ANIM_STYLES:
                self.config["anim_style"] = "Slide"
            self.library = parsed.get("library", [])
            self.state = parsed.get("state", None)
        except Exception:
            pass


db = DataManager()
apply_console_visibility(db.config.get("show_console", False))


class ConfigManager:
    _pal_key = None
    _pal_cache = None

    @property
    def data(self):
        return db.config

    def save(self):
        self._pal_key = None
        db.save()

    def invalidate_palette(self):
        self._pal_key = None

    def is_potato(self):
        return bool(self.data.get("laptop_mode", False))

    def is_beta_studio_ui(self):
        return bool(self.data.get("beta_studio_ui", False))

    def is_beta_compact(self):
        return bool(self.data.get("beta_compact_density", False))

    def beta_live_hw_rail(self):
        return bool(self.data.get("beta_live_hw_rail", True))

    def beta_keyboard_shortcuts(self):
        return bool(self.data.get("beta_keyboard_shortcuts", False))

    def beta_show_patch_panel(self):
        return bool(self.data.get("beta_show_patch_panel", True))

    def is_christmas_mode(self):
        return bool(self.data.get("christmas_mode", True))

    def apply_theme(self):
        self._pal_key = None
        if self.is_christmas_mode():
            ctk.set_appearance_mode("dark")
        else:
            th = self.data.get("theme", "Midnight Neon")
            if th in THEMES:
                ctk.set_appearance_mode("light" if th == "Light" else "dark")
            else:
                ctk.set_appearance_mode("dark")
        try:
            bg = self.get_color("bg_main")
            card = self.get_color("card_base")
            hover = self.get_color("card_hover")
            chip = self.get_color("chip_bg")
            brd = self.get_color("border")
            acc = self.get_color("accent")
            acc_h = self.get_color("accent_hover")
            txt = self.get_color("text_main")
            mut = self.get_color("text_muted")
            tm = ctk.ThemeManager.theme
            if "CTkFrame" in tm:
                tm["CTkFrame"]["fg_color"] = [card, card]
                tm["CTkFrame"]["top_fg_color"] = [bg, bg]
                tm["CTkFrame"]["border_color"] = [brd, brd]
            if "CTkButton" in tm:
                tm["CTkButton"]["fg_color"] = [acc, acc]
                tm["CTkButton"]["hover_color"] = [acc_h, acc_h]
                tm["CTkButton"]["border_color"] = [brd, brd]
                tm["CTkButton"]["text_color"] = ["#FFFFFF", "#FFFFFF"]
                tm["CTkButton"]["text_color_disabled"] = [mut, mut]
            if "CTkLabel" in tm:
                tm["CTkLabel"]["text_color"] = [txt, txt]
            if "CTkTextbox" in tm:
                tm["CTkTextbox"]["fg_color"] = [bg, bg]
                tm["CTkTextbox"]["border_color"] = [brd, brd]
                tm["CTkTextbox"]["text_color"] = [txt, txt]
                tm["CTkTextbox"]["scrollbar_button_color"] = [brd, brd]
                tm["CTkTextbox"]["scrollbar_button_hover_color"] = [hover, hover]
            if "CTkProgressBar" in tm:
                tm["CTkProgressBar"]["fg_color"] = [brd, brd]
                tm["CTkProgressBar"]["progress_color"] = [acc, acc]
                tm["CTkProgressBar"]["border_color"] = [brd, brd]
            if "CTkSegmentedButton" in tm:
                tm["CTkSegmentedButton"]["fg_color"] = [card, card]
                tm["CTkSegmentedButton"]["selected_color"] = [acc, acc]
                tm["CTkSegmentedButton"]["selected_hover_color"] = [acc_h, acc_h]
                tm["CTkSegmentedButton"]["unselected_color"] = [card, card]
                tm["CTkSegmentedButton"]["unselected_hover_color"] = [hover, hover]
                tm["CTkSegmentedButton"]["text_color"] = [txt, txt]
                tm["CTkSegmentedButton"]["text_color_disabled"] = [mut, mut]
            if "CTkOptionMenu" in tm:
                tm["CTkOptionMenu"]["fg_color"] = [chip, chip]
                tm["CTkOptionMenu"]["button_color"] = [brd, brd]
                tm["CTkOptionMenu"]["button_hover_color"] = [hover, hover]
                tm["CTkOptionMenu"]["text_color"] = [txt, txt]
                tm["CTkOptionMenu"]["text_color_disabled"] = [mut, mut]
            if "CTkComboBox" in tm:
                tm["CTkComboBox"]["fg_color"] = [bg, bg]
                tm["CTkComboBox"]["border_color"] = [brd, brd]
                tm["CTkComboBox"]["button_color"] = [chip, chip]
                tm["CTkComboBox"]["button_hover_color"] = [hover, hover]
                tm["CTkComboBox"]["text_color"] = [txt, txt]
                tm["CTkComboBox"]["text_color_disabled"] = [mut, mut]
            if "DropdownMenu" in tm:
                tm["DropdownMenu"]["fg_color"] = [card, card]
                tm["DropdownMenu"]["hover_color"] = [hover, hover]
                tm["DropdownMenu"]["text_color"] = [txt, txt]
            if "CTkEntry" in tm:
                tm["CTkEntry"]["fg_color"] = [bg, bg]
                tm["CTkEntry"]["border_color"] = [brd, brd]
                tm["CTkEntry"]["text_color"] = [txt, txt]
                tm["CTkEntry"]["placeholder_text_color"] = [mut, mut]
            if "CTkScrollbar" in tm:
                tm["CTkScrollbar"]["button_color"] = [brd, brd]
                tm["CTkScrollbar"]["button_hover_color"] = [hover, hover]
            if "CTkScrollableFrame" in tm:
                tm["CTkScrollableFrame"]["label_fg_color"] = [chip, chip]
            if "CTkSwitch" in tm:
                tm["CTkSwitch"]["fg_color"] = [brd, brd]
                tm["CTkSwitch"]["progress_color"] = [acc, acc]
                tm["CTkSwitch"]["button_color"] = [txt, txt]
                tm["CTkSwitch"]["button_hover_color"] = [txt, txt]
                tm["CTkSwitch"]["text_color"] = [txt, txt]
            if "CTkCheckBox" in tm:
                tm["CTkCheckBox"]["fg_color"] = [acc, acc]
                tm["CTkCheckBox"]["border_color"] = [brd, brd]
                tm["CTkCheckBox"]["hover_color"] = [acc_h, acc_h]
                tm["CTkCheckBox"]["text_color"] = [txt, txt]
            if "CTkSlider" in tm:
                tm["CTkSlider"]["fg_color"] = [brd, brd]
                tm["CTkSlider"]["progress_color"] = [acc, acc]
                tm["CTkSlider"]["button_color"] = [acc, acc]
                tm["CTkSlider"]["button_hover_color"] = [acc_h, acc_h]
        except Exception:
            pass

    @staticmethod
    def _hex_rgb(h):
        s = str(h or "").strip().lstrip("#")
        if len(s) == 6:
            try:
                return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
            except Exception:
                pass
        return None

    @staticmethod
    def _rgb_hex(rgb):
        r, g, b = [max(0, min(255, int(round(x)))) for x in rgb]
        return f"#{r:02X}{g:02X}{b:02X}"

    @staticmethod
    def _mix(c1, c2, ratio):
        return tuple(c1[i] * (1.0 - ratio) + c2[i] * ratio for i in range(3))

    def _build_palette(self):
        if self.is_christmas_mode():
            th = "Natal"
        else:
            th = self.data.get("theme", "Midnight Neon")
            if th not in THEMES:
                th = "Midnight Neon"
        pal = dict(THEMES[th])
        is_light = (th == "Light")

        # PS2 / Sony Hardware Studio palette refinement when Beta Studio UI is enabled (respects Christmas mode!)
        if self.is_beta_studio_ui() and not self.is_christmas_mode():
            if is_light:
                pal.update({
                    "bg_main": "#EEF0F4",
                    "bg_sidebar": "#E4E7ED",
                    "card_base": "#F8F9FB",
                    "card_hover": "#E6EAF2",
                    "accent": "#1858C8",
                    "accent_hover": "#1347A3",
                    "text_main": "#141820",
                    "text_muted": "#566070",
                    "success": "#177E46",
                    "warning": "#B56A0D",
                    "danger": "#C03232",
                    "border": "#CDD3DE",
                    "chip_bg": "#E1E6F0",
                    "highlight": "#1858C8",
                })
            elif th in ("Midnight Neon", "PS2 Classic", "Dark"):
                pal.update({
                    "bg_main": "#101318",
                    "bg_sidebar": "#0B0D11",
                    "card_base": "#161A22",
                    "card_hover": "#1E2430",
                    "accent": "#1E66E3",
                    "accent_hover": "#1752BC",
                    "text_main": "#E8ECF3",
                    "text_muted": "#8792A2",
                    "success": "#23A55A",
                    "warning": "#D98A1A",
                    "danger": "#D64545",
                    "border": "#242B36",
                    "chip_bg": "#1B212C",
                    "highlight": "#5B9BFF",
                })

        c_col = str(self.data.get("custom_bg_color", "") or "").strip()
        c_img = str(self.data.get("custom_bg_image", "") or "").strip()
        blur_pct = max(0, min(100, int(self.data.get("bg_blur", 0) or 0)))
        transp_pct = max(0, min(100, int(self.data.get("bg_transparency", 0) or 0)))

        base_rgb = self._hex_rgb(c_col)
        if base_rgb is None and c_img and PIL_SUPPORT and os.path.exists(c_img):
            try:
                with Image.open(c_img) as im:
                    px = list(im.convert("RGB").resize((8, 8)).getdata())
                avg = [sum(p[i] for p in px) / len(px) for i in range(3)]
                base_rgb = self._mix(avg, (240, 244, 248) if is_light else (8, 11, 18), 0.58)
            except Exception:
                base_rgb = None

        if base_rgb is None and blur_pct == 0 and transp_pct == 0:
            return pal

        if base_rgb is None:
            base_rgb = self._hex_rgb(pal["bg_main"]) or (9, 13, 22)

        if blur_pct > 0:
            frost = (232, 238, 246) if is_light else (24, 30, 44)
            base_rgb = self._mix(base_rgb, frost, (blur_pct / 100.0) * 0.34)

        lum = 0.299 * base_rgb[0] + 0.587 * base_rgb[1] + 0.114 * base_rgb[2]
        light_surface = lum > 155
        sb_rgb = self._mix(base_rgb, (215, 223, 234) if light_surface else (2, 4, 8), 0.30)
        elev = 0.14 * (1.0 - (transp_pct / 100.0) * 0.55)
        card_rgb = self._mix(base_rgb, (255, 255, 255) if not light_surface else (255, 255, 255), elev if not light_surface else 0.45)
        hover_rgb = self._mix(card_rgb, (255, 255, 255) if not light_surface else (200, 212, 226), 0.08)
        chip_rgb = self._mix(card_rgb, self._hex_rgb(pal["accent"]) or (59, 130, 246), 0.14)
        brd_rgb = self._mix(card_rgb, (255, 255, 255) if not light_surface else (148, 163, 184), 0.16 + (blur_pct / 100.0) * 0.10)

        pal["bg_main"] = self._rgb_hex(base_rgb)
        pal["bg_sidebar"] = self._rgb_hex(sb_rgb)
        pal["card_base"] = self._rgb_hex(card_rgb)
        pal["card_hover"] = self._rgb_hex(hover_rgb)
        pal["chip_bg"] = self._rgb_hex(chip_rgb)
        pal["border"] = self._rgb_hex(brd_rgb)
        pal["text_main"] = "#0F172A" if light_surface else "#F8FAFC"
        pal["text_muted"] = "#475569" if light_surface else "#94A3B8"
        return pal

    def get_color(self, key):
        c_img = str(self.data.get("custom_bg_image", "") or "")
        k_sig = (
            self.data.get("theme", "Midnight Neon"),
            self.data.get("custom_bg_color", ""),
            c_img,
            int(self.data.get("bg_blur", 0) or 0),
            int(self.data.get("bg_transparency", 0) or 0),
            bool(self.data.get("beta_studio_ui", False)),
            bool(self.data.get("christmas_mode", True)),
        )
        if k_sig != self._pal_key or self._pal_cache is None:
            self._pal_cache = self._build_palette()
            self._pal_key = k_sig
        return self._pal_cache.get(key, "#000000")

    def get_hover(self, hover_key="card_hover", base_key="card_base"):
        if self.is_potato():
            return self.get_color(base_key)
        return self.get_color(hover_key)

    def get_radius(self, widget_type="default"):
        if self.is_potato():
            return 0
        if self.is_beta_studio_ui():
            if widget_type == "card":
                return 4
            return 3
        if widget_type == "card":
            return 6
        return 4

    def get_border_width(self):
        return 0 if self.is_potato() else 1


cfg = ConfigManager()
cfg.apply_theme()


def t(key):
    lang_code = cfg.data.get("language", "EN")
    idx = LANGS.get(lang_code, 0)
    items = TRANSLATIONS.get(key)
    if not items:
        return key
    if idx < len(items):
        return items[idx]
    return items[0]


def format_size(bytes_size):
    if bytes_size <= 0:
        return "0 B"
    sz = float(bytes_size)
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if sz < 1024.0:
            return f"{sz:.2f} {unit}"
        sz /= 1024.0
    return f"{sz:.2f} PB"


class TransferLockManager:
    _active_count = 0
    _lock_path = os.path.join(APP_DATA_DIR, "active_transfer.lock")
    _watchdog_proc = None

    @classmethod
    def is_busy(cls):
        return cls._active_count > 0

    @classmethod
    def acquire(cls, task_desc="Operação em andamento"):
        cls._active_count += 1
        try:
            with open(cls._lock_path, "w", encoding="utf-8") as f:
                f.write(f"PID={os.getpid()}\nTASK={task_desc}\nTIME={time.time()}\n")
            if not cls._watchdog_proc or cls._watchdog_proc.poll() is not None:
                cls._spawn_watchdog()
        except Exception:
            pass

    @classmethod
    def release(cls):
        cls._active_count = max(0, cls._active_count - 1)
        if cls._active_count == 0:
            try:
                if os.path.exists(cls._lock_path):
                    os.remove(cls._lock_path)
            except Exception:
                pass

    @classmethod
    def _spawn_watchdog(cls):
        try:
            cmd = build_internal_python_cmd("--watchdog", str(os.getpid()), cls._lock_path, t("msg_warned"))
            # NEVER combine CREATE_NO_WINDOW with DETACHED_PROCESS (causes WinError 87 on Windows!)
            flags = (
                getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            )
            cls._watchdog_proc = subprocess.Popen(cmd, creationflags=flags)
        except Exception:
            pass


class TransferStateManager:
    @staticmethod
    def save(job_type, src, dst, current_file, copied_bytes, total_bytes, extra_data=None):
        data = {
            "type": job_type, "src": src, "dst": dst, "file": current_file,
            "copied": copied_bytes, "total": total_bytes
        }
        if extra_data:
            data.update(extra_data)
        db.state = data
        db.save()

    @staticmethod
    def clear():
        db.state = None
        db.save()

    @staticmethod
    def load():
        return db.state


class SoundManager:
    """
    Multi-variant authentic PlayStation 2 audio engine.
    Plays randomized non-repeating PS2 system sound variants for clicks, tabs,
    confirms, cancels/close, notifications, errors, RSOD critical alerts, USB events,
    startup sequences, and looping ambient PS2 menu background tracks.
    """

    def __init__(self):
        self.enabled = bool(cfg.data.get("sound_enabled", True))
        self.tab_sound_enabled = bool(cfg.data.get("tab_sound_enabled", True))
        self.bgm_enabled = bool(cfg.data.get("bgm_enabled", True))
        self._lock = threading.Lock()
        self.ch_sfx = None
        self.ch_accent = None
        self.ch_system = None
        self._pools: dict[str, list] = {}
        self._last_idx: dict[str, int] = {}
        self._bgm_files: list[str] = []
        self._bgm_current: str = ""
        self._startup_played: bool = False
        self.reload_sounds(start_bgm=True)

    def _scan_category(self, sdir: str, prefixes: tuple[str, ...], exact: tuple[str, ...] = ()) -> list:
        loaded = []
        if not sdir or not os.path.isdir(sdir):
            return loaded
        try:
            entries = sorted(os.listdir(sdir))
        except Exception:
            return loaded
        for fn in entries:
            low = fn.lower()
            if not low.endswith((".wav", ".ogg", ".mp3")):
                continue
            matched = (low in exact) or any(low.startswith(pref) for pref in prefixes)
            if not matched:
                continue
            fp = os.path.join(sdir, fn)
            try:
                loaded.append(pygame.mixer.Sound(fp))
            except Exception:
                pass
        return loaded

    def reload_sounds(self, start_bgm: bool = True):
        with self._lock:
            self._pools = {}
            self._last_idx = {}
            self._bgm_files = []
            if not PYGAME_SUPPORT:
                return
            try:
                if not pygame.mixer.get_init():
                    pygame.mixer.init()
                pygame.mixer.set_num_channels(8)
                self.ch_sfx = pygame.mixer.Channel(1)
                self.ch_accent = pygame.mixer.Channel(2)
                self.ch_system = pygame.mixer.Channel(3)
                sdir = get_sounds_dir()

                self._pools["click"] = self._scan_category(sdir, ("click_",), ("sound_c.wav",))
                self._pools["tab"] = self._scan_category(sdir, ("tab_",), ("sound_a.wav",))
                self._pools["confirm"] = self._scan_category(sdir, ("confirm_",), ("sound_cc.wav",))
                self._pools["cancel"] = self._scan_category(sdir, ("cancel_",), ("sound_ff.wav",))
                self._pools["success"] = self._scan_category(sdir, ("success_",), ("sound_cc.wav",))
                self._pools["notify"] = self._scan_category(sdir, ("notify_",), ("sound_e.wav",))
                self._pools["error"] = self._scan_category(sdir, ("error_1", "error_2", "error_3"), ("sound_e.wav",))
                self._pools["error_critical"] = self._scan_category(sdir, ("error_critical",), ())
                self._pools["usb_in"] = self._scan_category(sdir, ("usb_in",), ())
                self._pools["usb_out"] = self._scan_category(sdir, ("usb_out",), ())
                self._pools["startup"] = self._scan_category(sdir, ("startup_",), ())

                if os.path.isdir(sdir):
                    for fn in sorted(os.listdir(sdir)):
                        low = fn.lower()
                        if (low.startswith("bgm_") or low == "soundf.mp3") and low.endswith((".mp3", ".ogg", ".wav")):
                            self._bgm_files.append(os.path.join(sdir, fn))
            except Exception:
                pass
        if start_bgm:
            self.update_bgm(self.bgm_enabled)

    def unload_for_patch(self):
        """Stops and releases all open audio handles so patch pre-boot ops can replace sounds/ cleanly."""
        with self._lock:
            self._pools = {}
            self._bgm_files = []
            self._bgm_current = ""
            if PYGAME_SUPPORT:
                try:
                    pygame.mixer.music.stop()
                    if hasattr(pygame.mixer.music, "unload"):
                        pygame.mixer.music.unload()
                except Exception:
                    pass
                try:
                    pygame.mixer.stop()
                except Exception:
                    pass
                try:
                    pygame.mixer.quit()
                except Exception:
                    pass

    def _pick_variant(self, cat: str):
        pool = self._pools.get(cat) or []
        if not pool:
            return None
        if len(pool) == 1:
            return pool[0]
        prev = self._last_idx.get(cat, -1)
        candidates = [i for i in range(len(pool)) if i != prev]
        idx = random.choice(candidates)
        self._last_idx[cat] = idx
        return pool[idx]

    def _play_pool(self, cat: str, channel_name: str = "sfx", volume: float = 0.78) -> bool:
        if not PYGAME_SUPPORT:
            return False
        snd = self._pick_variant(cat)
        if snd is None:
            return False
        try:
            snd.set_volume(volume)
            ch = self.ch_accent if channel_name == "accent" else (self.ch_system if channel_name == "system" else self.ch_sfx)
            if ch is not None:
                ch.play(snd)
            else:
                snd.play()
            return True
        except Exception:
            return False

    def sync_from_config(self):
        self.enabled = bool(cfg.data.get("sound_enabled", True))
        self.tab_sound_enabled = bool(cfg.data.get("tab_sound_enabled", True))
        if not self.enabled and PYGAME_SUPPORT:
            for ch in (self.ch_sfx, self.ch_accent, self.ch_system):
                if ch is not None:
                    try:
                        ch.stop()
                    except Exception:
                        pass
        effective_bgm = bool(cfg.data.get("bgm_enabled", True)) and not cfg.is_potato()
        self.update_bgm(effective_bgm)

    def update_bgm(self, state):
        self.bgm_enabled = bool(state) and not cfg.is_potato()
        if not PYGAME_SUPPORT:
            return
        if self.bgm_enabled and self._bgm_files:
            try:
                if not pygame.mixer.get_init():
                    pygame.mixer.init()
                if not pygame.mixer.music.get_busy():
                    choices = [p for p in self._bgm_files if p != self._bgm_current] or self._bgm_files
                    track = random.choice(choices)
                    self._bgm_current = track
                    pygame.mixer.music.load(track)
                    pygame.mixer.music.set_volume(0.28)
                    pygame.mixer.music.play(-1)
                else:
                    pygame.mixer.music.unpause()
            except Exception:
                pass
        else:
            try:
                pygame.mixer.music.pause()
                pygame.mixer.music.stop()
            except Exception:
                pass

    def _play_freq(self, freqs_durations):
        if not self.enabled or not SOUND_SUPPORT:
            return

        def _beep_seq():
            for freq, dur in freqs_durations:
                try:
                    winsound.Beep(freq, dur)
                except Exception:
                    pass

        threading.Thread(target=_beep_seq, daemon=True).start()

    def play_startup(self):
        if not self.enabled or self._startup_played:
            return
        self._startup_played = True
        self._play_pool("startup", channel_name="system", volume=0.45)

    def play_click(self):
        if not self.enabled:
            return
        if self._play_pool("click", channel_name="sfx", volume=0.68):
            return
        self._play_freq([(4000, 10)])

    def play_confirm(self):
        if not self.enabled:
            return
        if self._play_pool("confirm", channel_name="accent", volume=0.72):
            return
        self.play_click()

    def play_tab(self):
        if not self.enabled or not self.tab_sound_enabled:
            return
        if self._play_pool("tab", channel_name="sfx", volume=0.62):
            return
        self._play_freq([(3000, 15)])

    def play_cancel(self):
        if not self.enabled:
            return
        if self._play_pool("cancel", channel_name="sfx", volume=0.68):
            return
        self._play_freq([(1000, 80), (800, 110)])

    def play_close(self):
        if not self.enabled:
            return
        if self._play_pool("cancel", channel_name="system", volume=0.75):
            return
        self._play_freq([(1000, 100), (800, 150)])

    def play_success(self):
        if not self.enabled:
            return
        if self._play_pool("success", channel_name="accent", volume=0.72):
            return
        self._play_freq([(1200, 40), (1800, 60)])

    def play_notify(self):
        if not self.enabled:
            return
        if self._play_pool("notify", channel_name="accent", volume=0.68):
            return
        self._play_freq([(900, 60), (1100, 70)])

    def play_warning(self):
        if not self.enabled:
            return
        if self._play_pool("notify", channel_name="accent", volume=0.72):
            return
        if self._play_pool("error", channel_name="accent", volume=0.72):
            return
        self._play_freq([(900, 70), (650, 90)])

    def play_error(self):
        if not self.enabled:
            return
        if self._play_pool("error", channel_name="accent", volume=0.78):
            return
        self._play_freq([(220, 140), (180, 160)])

    def play_critical_error(self):
        if not self.enabled:
            return
        if self._play_pool("error_critical", channel_name="system", volume=0.62):
            return
        self.play_error()

    def play_usb(self, connected=True):
        if not self.enabled:
            return
        cat = "usb_in" if connected else "usb_out"
        if self._play_pool(cat, channel_name="accent", volume=0.78):
            return
        if connected:
            self._play_freq([(800, 40), (1200, 40), (1800, 80)])
        else:
            self._play_freq([(1800, 40), (1200, 40), (800, 80)])


sound_fx = SoundManager()


class GameAnalyzer:
    REGION_MAP = {
        'SLUS': 'USA', 'SCUS': 'USA', 'SLES': 'Europe', 'SCES': 'Europe',
        'SLED': 'Europe', 'SCED': 'Europe', 'SIPS': 'Japan', 'PBPX': 'System',
        'SLPS': 'Japan', 'SLPM': 'Japan', 'SCPS': 'Japan', 'SCAJ': 'Asia', 'SLKA': 'Korea'
    }
    _ID_RE_STR = r'((?:[Ss][LClc][UEPAKuepak][SMJADsmjad]|[Ss][Ii][Pp][Ss]|[Pp][Bb][Pp][Xx])[_\-]?\d{3}\.?\d{2})'
    _ID_RE_BYTES = rb'((?:[Ss][LClc][UEPAKuepak][SMJADsmjad]|[Ss][Ii][Pp][Ss]|[Pp][Bb][Pp][Xx])_?\d{3}\.?\d{2})'

    @staticmethod
    def extract_game_id(file_path):
        fname = os.path.basename(file_path)
        m_name = re.search(GameAnalyzer._ID_RE_STR, fname)
        if m_name:
            raw = m_name.group(1).upper().replace('_', '-').replace('.', '')
            if len(raw) == 9 and raw[4] != '-':
                raw = raw[:4] + '-' + raw[4:]
            return raw
        ext = os.path.splitext(fname)[1].lower()
        if ext in ('.cue', '.txt', '.cfg', '.cht'):
            return "Unknown"
        try:
            with open(file_path, 'rb') as f:
                chunk = f.read(4 * 1024 * 1024)
                match = re.search(GameAnalyzer._ID_RE_BYTES, chunk)
                if match:
                    raw = match.group(1).decode('latin1', errors='ignore').upper().replace('_', '-').replace('.', '')
                    if len(raw) == 9 and raw[4] != '-':
                        raw = raw[:4] + '-' + raw[4:]
                    return raw
        except Exception:
            pass
        return "Unknown"

    @staticmethod
    def clean_display_title(filename):
        base = os.path.splitext(filename)[0]
        base = re.sub(r'^[Ss][LClc][UEPAKuepak][SMJAsmja][_\-]?\d{3}\.?\d{2}\.', '', base)
        return base.replace('_', ' ').strip() or os.path.splitext(filename)[0]

    @staticmethod
    def analyze(file_path):
        size = os.stat(file_path).st_size
        filename = os.path.basename(file_path)
        ext = os.path.splitext(filename)[1].lower()
        game_id = GameAnalyzer.extract_game_id(file_path)
        reg = "Unknown"
        if game_id != "Unknown" and len(game_id) >= 4:
            reg = GameAnalyzer.REGION_MAP.get(game_id[:4], "Unknown")
        media_type = "CD" if size < (700 * 1024 * 1024) else "DVD"
        return {
            "path": file_path,
            "name": GameAnalyzer.clean_display_title(filename),
            "id": game_id,
            "region": reg,
            "size_bytes": size,
            "size_str": format_size(size),
            "format": ext[1:].upper() if ext else "N/A",
            "media_type": media_type,
            "status": "BAD" if game_id == "Unknown" else "EXCELLENT",
            "video_mode": "Auto",
            "resolution": "Default"
        }


class LibraryManager:
    @property
    def games(self):
        return db.library

    @games.setter
    def games(self, val):
        db.library = val

    def __init__(self):
        self._lock = threading.RLock()
        self._last_sync_ts = 0.0
        self.sync_drives(force=True)

    def sync_drives(self, force=False):
        with self._lock:
            now = time.monotonic()
            if not force and (now - self._last_sync_ts) < 4.0:
                return
            self._last_sync_ts = now
            snapshot = list(self.games)
            valid = []
            for g in snapshot:
                p = g.get('path', '') if isinstance(g, dict) else ''
                if p and os.path.exists(p):
                    valid.append(g)
            if len(valid) != len(snapshot):
                self.games = valid
                db.save()

    def sync(self):
        self.sync_drives(force=True)

    def scan_directory(self, folder_path):
        if not folder_path or not os.path.exists(folder_path):
            return 0
        added = 0
        for root, _, files in os.walk(folder_path):
            for f in files:
                if f.lower().endswith(('.iso', '.zso', '.bin')):
                    full_p = os.path.join(root, f)
                    try:
                        info = GameAnalyzer.analyze(full_p)
                        if self.add(info, _save=False):
                            added += 1
                    except Exception:
                        pass
        db.save()
        return added

    def add(self, game_data, _save=True):
        with self._lock:
            for i, g in enumerate(self.games):
                if os.path.normcase(g['path']) == os.path.normcase(game_data['path']):
                    game_data['video_mode'] = g.get('video_mode', 'Auto')
                    game_data['resolution'] = g.get('resolution', 'Default')
                    self.games[i] = game_data
                    if _save:
                        db.save()
                    return False
            self.games.append(game_data)
            if _save:
                db.save()
            return True

    def stats(self):
        return {
            "total": len(self.games),
            "size_str": format_size(sum(g.get("size_bytes", 0) for g in self.games))
        }


class UserOperationalError(Exception):
    """Expected operational/validation/media/user error (NOT a critical crash bug)."""
    pass


_CRITICAL_EXC_TYPES = (
    TypeError, AttributeError, KeyError, IndexError, ZeroDivisionError,
    NameError, UnboundLocalError, ImportError, SyntaxError, RecursionError,
    MemoryError, SystemError, ReferenceError, NotImplementedError,
    AssertionError, struct.error,
)

_OPERATIONAL_EXC_TYPES = (
    UserOperationalError, ValueError, FileNotFoundError, PermissionError,
    IsADirectoryError, NotADirectoryError, FileExistsError, TimeoutError,
    ConnectionError, urllib.error.URLError,
)

_OPERATIONAL_KEYWORDS = (
    "not found", "não encontrado", "nao encontrado", "não encontrada", "nao encontrada",
    "invalid", "inválid", "invalid", "too small", "muito pequeno", "grande demais",
    "corrupt", "corrompid", "truncated", "truncado", "cancel", "cancelad",
    "permission denied", "permissão", "permissao", "access is denied", "acesso negado",
    "administrator", "administrador", "insufficient", "espaço insuficiente", "espaco insuficiente",
    "no space left", "disco cheio", "no valid", "nenhum arquivo", "nenhum disco", "nenhum pendrive",
    "no apa", "no hdl", "missing", "ausente", "not accessible", "inacessível", "inacessivel",
    "pcsx2", "isoburn", "diskpart", "7z", "pycdlib", "lz4",
    "selecione", "select ", "choose ", "escolha ", "empty", "vazio", "vazia",
    "already exists", "já existe", "já está", "ja esta", "formato .vcd",
    "track file", "cue sheet", "bin file", "expected 'patch'", "boot elf",
    "memory card", "signature", "assinatura", "fat32", "4 gb", "4gb",
    "sha-256", "http ", "conexão", "conexao", "timeout", "timed out", "offline",
    "unsupported", "não suportad", "nao suportad", "read-only", "somente leitura",
    "does not exist", "não existe", "nao existe", "must be a different file",
    "could not locate", "could not extract", "no disc", "sem mídia", "sem midia",
    "save '", "not enough free space", "invalid game id", "invalid elf",
    "invalid source", "invalid destination", "fonte do patch", "pacote .zip",
    "archive", "compactad", "descompact", "extração", "extracao", "password", "senha",
    "encrypted", "criptografad", "rar", "7-zip", "tar.exe", "nenhum jogo encontrado",
    "no ps2 game", "wrong password",
)


def is_normal_operational_error(err, source: str = "") -> bool:
    """
    Distinguishes normal operational/validation/media/network errors from real code bugs.
    Normal errors show 'O programa respondeu com isso:' with ONLY a Close button
    instead of triggering the critical crash-report dialog!
    """
    if err is None:
        return True
    if isinstance(err, _CRITICAL_EXC_TYPES):
        return False
    if isinstance(err, _OPERATIONAL_EXC_TYPES):
        return True
    if isinstance(err, OSError):
        # Disk full, permission denied, file not found, device disconnected, invalid path, etc.
        return True

    msg = str(err or "").strip()
    low = msg.lower()
    if not low:
        return False
    # If raw Python traceback markers or internal runtime bugs appear, treat as critical
    if "traceback (most recent call last)" in low:
        return False
    for crit_tok in (
        "typeerror:", "attributeerror:", "keyerror:", "indexerror:",
        "zerodivisionerror:", "nameerror:", "unboundlocalerror:",
        "importerror:", "syntaxerror:", "recursionerror:", "memoryerror:",
        "struct.error", "tclerror", "nonetype", "object has no attribute",
        "takes ", "positional argument", "not subscriptable",
    ):
        if crit_tok in low:
            return False

    for kw in _OPERATIONAL_KEYWORDS:
        if kw in low:
            return True

    # String-only errors from known worker validation callbacks are operational unless critical tokens matched
    if isinstance(err, str):
        src_low = str(source or "").lower()
        if any(tag in src_low for tag in (
            "popstarter", "vcd", "memory card", "patcher", "iso", "zso",
            "usb", "opl", "capa", "art", "cheat", "pcsx2", "dvd", "rip",
            "clon", "migra", "format", "apa", "hash", "patch #"
        )):
            return True
    return False


def is_stale_tk_error(exc: BaseException) -> bool:
    """Returns True when a TclError is caused solely by touching an already-destroyed widget."""
    msg = str(exc or "").lower()
    return (
        "invalid command name" in msg
        or "application has been destroyed" in msg
        or "can't invoke" in msg
    )


def safe_widget_call(widget, method_name: str, *args, **kwargs):
    """Safely invokes a widget method (e.g. set/configure/insert) only while the widget exists."""
    try:
        if widget is None or not hasattr(widget, "winfo_exists") or not widget.winfo_exists():
            return None
        fn = getattr(widget, method_name, None)
        if callable(fn):
            return fn(*args, **kwargs)
    except Exception as ex:
        if is_stale_tk_error(ex):
            return None
        raise
    return None


def _install_ctk_destroyed_widget_guards():
    """
    Idempotent runtime guard for CustomTkinter widgets (especially CTkProgressBar.set and
    CTkTextbox/CTkLabel updates called from background workers after a theme rebuild or tab destroy).
    Fixes destroyed-canvas TclErrors even inside already-compiled PS2Manager.exe via live_patch!
    """
    try:
        import tkinter as _tk
        import customtkinter as _ctk
    except Exception:
        return

    def _wrap_method(cls, attr_name: str):
        orig = getattr(cls, attr_name, None)
        if orig is None or getattr(orig, "_ps2m_safe_wrapped", False):
            return

        def _guarded(self, *args, **kwargs):
            try:
                if hasattr(self, "winfo_exists") and not self.winfo_exists():
                    return None
                canvas = getattr(self, "_canvas", None)
                if canvas is not None and hasattr(canvas, "winfo_exists") and not canvas.winfo_exists():
                    return None
            except _tk.TclError:
                return None
            except Exception:
                pass
            try:
                return orig(self, *args, **kwargs)
            except _tk.TclError as ex:
                if is_stale_tk_error(ex):
                    return None
                raise

        _guarded._ps2m_safe_wrapped = True
        setattr(cls, attr_name, _guarded)

    _wrap_method(_ctk.CTkProgressBar, "set")
    _wrap_method(_ctk.CTkProgressBar, "_draw")
    _wrap_method(_ctk.CTkBaseClass, "configure")
    _wrap_method(_ctk.CTkTextbox, "insert")
    _wrap_method(_ctk.CTkTextbox, "delete")
    _wrap_method(_ctk.CTkTextbox, "see")
    _wrap_method(_ctk.CTkEntry, "insert")
    _wrap_method(_ctk.CTkEntry, "delete")
    _wrap_method(_ctk.CTkOptionMenu, "set")
    _wrap_method(_ctk.CTkSwitch, "select")
    _wrap_method(_ctk.CTkSwitch, "deselect")

    # Fix CTkScrollableFrame mousewheel stealing events when hidden/unscrollable,
    # auto-fit inner canvas width on <Map>/<Configure>, and clamp scrollregion cleanly.
    try:
        orig_wheel = getattr(_ctk.CTkScrollableFrame, "_mouse_wheel_all", None)
        if orig_wheel is not None and not getattr(orig_wheel, "_ps2m_safe_wheel", False):
            def _safe_wheel(self, event):
                try:
                    if not self.winfo_exists() or not self.winfo_ismapped():
                        return
                    cv = getattr(self, "_parent_canvas", None)
                    if cv is not None and cv.winfo_exists():
                        ori = getattr(self, "_orientation", "vertical")
                        lo, hi = cv.yview() if ori == "vertical" else cv.xview()
                        if lo <= 0.0 and hi >= 1.0:
                            return
                except Exception:
                    return
                return orig_wheel(self, event)
            _safe_wheel._ps2m_safe_wheel = True
            _ctk.CTkScrollableFrame._mouse_wheel_all = _safe_wheel

        orig_sf_init = getattr(_ctk.CTkScrollableFrame, "__init__", None)
        if orig_sf_init is not None and not getattr(orig_sf_init, "_ps2m_autofit_wrapped", False):
            def _autofit_sf_init(self, *args, **kwargs):
                orig_sf_init(self, *args, **kwargs)
                try:
                    self._ps2m_reflow_job = None
                    cv = getattr(self, "_parent_canvas", None)
                    if cv is not None:
                        def _do_reflow(sf_ref=self):
                            try:
                                sf_ref._ps2m_reflow_job = None
                                if not sf_ref.winfo_exists():
                                    return
                                c2 = getattr(sf_ref, "_parent_canvas", None)
                                wid = getattr(sf_ref, "_create_window_id", None)
                                if c2 is None or wid is None or not c2.winfo_exists():
                                    return
                                ori = getattr(sf_ref, "_orientation", "vertical")
                                cw = c2.winfo_width()
                                ch = c2.winfo_height()
                                if ori == "vertical" and cw > 10:
                                    c2.itemconfigure(wid, width=cw)
                                elif ori == "horizontal" and ch > 10:
                                    c2.itemconfigure(wid, height=ch)
                                bb = c2.bbox("all")
                                if bb:
                                    c2.configure(scrollregion=(0, 0, max(cw, bb[2]), max(ch, bb[3])))
                                    if ori == "vertical" and ch > 10 and bb[3] <= ch + 2:
                                        c2.yview_moveto(0.0)
                            except Exception:
                                pass

                        def _schedule_reflow(_e=None, sf_ref=self):
                            try:
                                if not sf_ref.winfo_exists():
                                    return
                                if getattr(sf_ref, "_ps2m_reflow_job", None) is None:
                                    sf_ref._ps2m_reflow_job = sf_ref.after_idle(_do_reflow)
                            except Exception:
                                pass

                        cv.bind("<Map>", _schedule_reflow, add="+")
                        cv.bind("<Configure>", _schedule_reflow, add="+")
                        self.bind("<Configure>", _schedule_reflow, add="+")
                except Exception:
                    pass
            _autofit_sf_init._ps2m_autofit_wrapped = True
            _ctk.CTkScrollableFrame.__init__ = _autofit_sf_init
    except Exception:
        pass

    # Fix CustomTkinter 6.0.0 bug where _windows_set_titlebar_color() calls super().withdraw()
    # on Windows, causing windows to blink/vanish or stay withdrawn during theme/modal updates!
    if sys.platform == "win32":
        try:
            def _in_place_titlebar_color(self, color_mode: str):
                try:
                    from scripts.platform_profile import USE_WIN10_DWM_EFFECTS, is_runtime_windows_8
                    if not USE_WIN10_DWM_EFFECTS or is_runtime_windows_8():
                        return
                except Exception:
                    pass
                try:
                    if not self.winfo_exists():
                        return
                    val = 1 if str(color_mode or "dark").lower() == "dark" else 0
                    u32 = ctypes.windll.user32
                    u32.GetParent.restype = ctypes.c_void_p
                    hwnd = u32.GetParent(self.winfo_id()) or self.winfo_id()
                    if not hwnd:
                        return
                    c_val = ctypes.c_int(val)
                    if ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 20, ctypes.byref(c_val), 4) != 0:
                        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 19, ctypes.byref(c_val), 4)
                    # Repaint non-client frame in-place without withdraw or SetWindowPos
                    # (SetWindowPos while WM_SETREDRAW=0 causes Tk to see WS_VISIBLE=0 and mark state='withdrawn'!)
                    if _FREEZE_DEPTH.get(int(hwnd), 0) == 0:
                        u32.RedrawWindow(ctypes.c_void_p(hwnd), None, None, 0x0401)
                except Exception:
                    pass

            _in_place_titlebar_color._ps2m_no_withdraw = True
            for _wcls in (_ctk.CTk, _ctk.CTkToplevel):
                if hasattr(_wcls, "_windows_set_titlebar_color"):
                    _wcls._windows_set_titlebar_color = _in_place_titlebar_color
        except Exception:
            pass


_install_ctk_destroyed_widget_guards()
