from __future__ import annotations

import atexit
import json
import mmap
import os
import queue
import re
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import tkinter as tk
import customtkinter as ctk

try:
    from PIL import Image as _PILImage, ImageTk as _PILImageTk
    _PIL_OK = True
except Exception:
    _PIL_OK = False

try:
    import requests as _req
except Exception:
    _req = None

try:
    from bs4 import BeautifulSoup as _BS4
except Exception:
    _BS4 = None

from scripts.core_backend import (
    build_internal_python_cmd, cfg, format_size, sound_fx, t
)
from scripts.ui_pages import NotificationPopup, PageHeader

ROMSFUN_HOME = "https://romsfun.com/roms/playstation-2/"
ROMSFUN_PREFIX = "https://romsfun.com"

_ARCHIVE_EXTS = (".zip", ".7z", ".rar", ".iso", ".zso", ".chd", ".bin", ".cue", ".gz", ".xz")
_SHM_HEADER_FMT = "<IIII"
_SHM_HEADER_SIZE = 16
_SHM_TOTAL_BYTES = 16 * 1024 * 1024


def is_allowed_romsfun_url(url: str) -> bool:
    u = str(url or "").strip()
    if not u:
        return False
    low = u.lower()
    return (
        low == ROMSFUN_PREFIX
        or low.startswith(ROMSFUN_PREFIX + "/")
        or low.startswith(ROMSFUN_PREFIX + "?")
        or low == "https://www.romsfun.com"
        or low.startswith("https://www.romsfun.com/")
        or low.startswith("https://www.romsfun.com?")
    )


def _is_download_file_url(url: str) -> bool:
    u = str(url or "").strip().lower()
    if not u.startswith(("http://", "https://")):
        return False
    parsed = urllib.parse.urlparse(u)
    host = (parsed.hostname or "").lower()
    path = parsed.path or ""
    if any(path.endswith(ext) for ext in _ARCHIVE_EXTS):
        return True
    if host.endswith(".romsfun.com") or host == "romsfun.com":
        return True
    return False


def _has_qt_webengine() -> bool:
    if not _PIL_OK:
        return False
    import importlib.util
    if sys.platform != "win32":
        try:
            if importlib.util.find_spec("scripts.web_host") is None:
                return False
        except Exception:
            return False
    for mod_name in ("PySide6.QtWebEngineWidgets", "PyQt5.QtWebEngineWidgets"):
        try:
            if importlib.util.find_spec(mod_name) is not None:
                return True
        except Exception:
            continue
    return False


class IsoDownloadBrowserPage(ctk.CTkFrame):
    """
    100% pure-Tkinter embedded mini-browser locked strictly to https://romsfun.com.
    - Renders real offscreen Chromium (QWebEngineView WA_DontShowOnScreen) directly onto
      an internal tk.Canvas via shared memory (ZERO SetParent, ZERO floating windows,
      ZERO minimize/maximize buttons, ALWAYS locked pixel-perfectly inside PS2Manager!).
    - Falls back automatically to a built-in pure-Python RomsFun browser on Legacy PCs without PySide6.
    - Tracks downloads natively with bottom progress bar and close-blocking protection.
    """

    _active_instances: list["IsoDownloadBrowserPage"] = []

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._proc = None
        self._srv_sock = None
        self._cli_sock = None
        self._shm: mmap.mmap | None = None
        self._shm_name = ""
        self._last_shm_seq = 0
        self._canvas_photo = None
        self._send_lock = threading.Lock()
        self._evt_queue: queue.Queue = queue.Queue()
        self._loop_job = None
        self._resize_job = None
        self._last_sent_size = (0, 0)
        self._last_move_ts = 0.0
        self._lbtn_down = False
        self._launched = False
        self._launching = False
        self._ready = False
        self._guard_active = False
        self._guard_timer = None
        self._last_url = ROMSFUN_HOME

        self._use_fallback = False
        self._fallback_history: list[str] = []
        self._fallback_idx = -1
        self._fallback_cancel_flags: dict[int, threading.Event] = {}
        self._fallback_dl_seq = 1000

        self._active_downloads: dict[int, dict] = {}
        self._dl_rows: dict[int, dict] = {}
        self._current_dl_id: int | None = None

        IsoDownloadBrowserPage._active_instances.append(self)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        def build_hdr_right(box):
            ctk.CTkButton(
                box, text=t("dl_open_downloads"), height=32,
                font=("Segoe UI Semibold", 11),
                fg_color=cfg.get_color("chip_bg"),
                hover_color=cfg.get_hover("card_hover", "chip_bg"),
                border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
                corner_radius=cfg.get_radius("button"),
                command=self._open_downloads_folder
            ).pack(side="left")

        PageHeader(
            self, t("tab_iso_dl"), t("dl_sub"),
            badge_text="romsfun.com",
            right_widget_builder=build_hdr_right
        ).grid(row=0, column=0, sticky="ew", pady=(0, 8))

        # Mini Browser Toolbar
        nav_bar = ctk.CTkFrame(
            self, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        nav_bar.grid(row=1, column=0, sticky="ew", pady=(0, 8))

        btn_kw = dict(
            height=30, width=34, font=("Segoe UI", 13, "bold"),
            fg_color=cfg.get_color("bg_main"),
            hover_color=cfg.get_hover("card_hover", "bg_main"),
            text_color=cfg.get_color("text_main"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
            corner_radius=cfg.get_radius("button")
        )

        ctk.CTkButton(nav_bar, text="<", command=self.go_back, **btn_kw).pack(side="left", padx=(8, 3), pady=7)
        ctk.CTkButton(nav_bar, text=">", command=self.go_forward, **btn_kw).pack(side="left", padx=3, pady=7)
        ctk.CTkButton(nav_bar, text="↻", command=self.reload_page, **btn_kw).pack(side="left", padx=3, pady=7)
        ctk.CTkButton(
            nav_bar, text="⌂", command=self.go_home,
            height=30, width=36, font=("Segoe UI", 14, "bold"),
            fg_color=cfg.get_color("accent"),
            hover_color=cfg.get_hover("accent_hover", "accent"),
            text_color="#FFFFFF",
            corner_radius=cfg.get_radius("button")
        ).pack(side="left", padx=(3, 8), pady=7)

        self.ent_url = ctk.CTkEntry(
            nav_bar, height=30, font=("Consolas", 11),
            fg_color=cfg.get_color("bg_main"),
            border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_main"),
            corner_radius=cfg.get_radius("entry")
        )
        self.ent_url.pack(side="left", fill="x", expand=True, padx=(0, 6), pady=7)
        self.ent_url.insert(0, ROMSFUN_HOME)
        self.ent_url.bind("<Return>", lambda _e: self.navigate_from_bar())

        ctk.CTkButton(
            nav_bar, text=t("dl_go"), height=30, width=54,
            font=("Segoe UI Semibold", 11),
            fg_color=cfg.get_color("accent"),
            hover_color=cfg.get_hover("accent_hover", "accent"),
            corner_radius=cfg.get_radius("button"),
            command=self.navigate_from_bar
        ).pack(side="left", padx=(0, 8), pady=7)

        # Pure Native Tkinter Viewport Card (ZERO external HWNDs!)
        self.view_card = ctk.CTkFrame(
            self, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        self.view_card.grid(row=2, column=0, sticky="nsew")
        self.view_card.grid_rowconfigure(1, weight=1)
        self.view_card.grid_columnconfigure(0, weight=1)

        self.prog_load = ctk.CTkProgressBar(self.view_card, height=3, corner_radius=0, progress_color=cfg.get_color("accent"))
        self.prog_load.set(0)

        self.canvas = tk.Canvas(
            self.view_card, bg=cfg.get_color("bg_main"),
            bd=0, highlightthickness=0, takefocus=1
        )
        self.canvas.grid(row=1, column=0, sticky="nsew", padx=2, pady=2)
        self._canvas_img_item = self.canvas.create_image(0, 0, anchor="nw")

        self.lbl_loading = ctk.CTkLabel(
            self.canvas, text=t("dl_loading"),
            font=("Segoe UI Semibold", 13), text_color=cfg.get_color("text_muted"),
            fg_color=cfg.get_color("bg_main")
        )
        self.lbl_loading.place(relx=0.5, rely=0.5, anchor="center")

        self.fallback_scroll = ctk.CTkScrollableFrame(
            self.view_card, fg_color=cfg.get_color("bg_main"), corner_radius=0
        )

        # Guard Overlay ("Você se acha esperto né?" and ONLY that)
        self.guard_overlay = ctk.CTkFrame(
            self.view_card, fg_color=cfg.get_color("bg_main"), corner_radius=cfg.get_radius("card")
        )
        self.lbl_guard = ctk.CTkLabel(
            self.guard_overlay,
            text=t("dl_smart_msg"),
            font=("Segoe UI Semibold", 24),
            text_color=cfg.get_color("text_main")
        )
        self.lbl_guard.place(relx=0.5, rely=0.5, anchor="center")

        # Integrated Multi-Download Progress Panel (hidden until a download begins)
        self.dl_bar = ctk.CTkFrame(
            self, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("accent")
        )
        self.dl_rows_box = ctk.CTkFrame(self.dl_bar, fg_color="transparent")
        self.dl_rows_box.pack(fill="x", padx=10, pady=6)

        # Bind canvas input events directly to offscreen Chromium
        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.canvas.bind("<ButtonPress-1>", lambda e: self._on_mouse_btn("press", 1, e))
        self.canvas.bind("<ButtonRelease-1>", lambda e: self._on_mouse_btn("release", 1, e))
        self.canvas.bind("<ButtonPress-3>", lambda e: self._on_mouse_btn("press", 3, e))
        self.canvas.bind("<ButtonRelease-3>", lambda e: self._on_mouse_btn("release", 3, e))
        self.canvas.bind("<Motion>", self._on_mouse_move)
        self.canvas.bind("<Enter>", self._on_canvas_enter)
        self.canvas.bind("<MouseWheel>", self._on_mouse_wheel)
        self.canvas.bind("<KeyPress>", self._on_key_press)
        self.bind("<Unmap>", self._on_unmap)
        self.bind("<Map>", self._on_map)

    def _open_downloads_folder(self):
        sound_fx.play_click()
        dl_dir = os.path.join(os.path.expanduser("~"), "Downloads")
        os.makedirs(dl_dir, exist_ok=True)
        try:
            os.startfile(dl_dir)
        except Exception:
            pass

    def _send_ipc(self, payload: dict):
        cli = self._cli_sock
        if cli is None:
            return
        try:
            raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            with self._send_lock:
                cli.sendall(raw)
        except Exception:
            pass

    def _set_url_bar(self, url: str):
        try:
            if not self.winfo_exists():
                return
            focused = self.focus_get()
            if focused is self.ent_url or (hasattr(self.ent_url, "_entry") and focused is self.ent_url._entry):
                return
            if self.ent_url.get() != url:
                self.ent_url.delete(0, "end")
                self.ent_url.insert(0, url)
        except Exception:
            pass

    # Pure Tk canvas -> no external HWND to hide for modals!
    def _sync_browser_visibility(self, visible: bool):
        if not self._use_fallback:
            self._send_ipc({"cmd": "active", "on": bool(visible and not self._guard_active)})

    def set_modal_hidden(self, hidden: bool):
        self._sync_browser_visibility(not hidden)

    def _on_canvas_resize(self, event):
        if self._use_fallback or not self._launched:
            return
        w, h = max(120, int(event.width)), max(120, int(event.height))
        if (w, h) == self._last_sent_size:
            return
        if self._resize_job:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass

        def _commit():
            self._resize_job = None
            self._last_sent_size = (w, h)
            self._send_ipc({"cmd": "resize", "w": w, "h": h})

        self._resize_job = self.after(60, _commit)

    def _on_mouse_btn(self, act: str, btn: int, event):
        if self._guard_active or self._use_fallback:
            return
        if act == "press":
            try:
                self.canvas.focus_set()
            except Exception:
                pass
            if btn == 1:
                self._lbtn_down = True
        elif act == "release" and btn == 1:
            self._lbtn_down = False
        self._send_ipc({"cmd": "mouse", "act": act, "btn": btn, "x": event.x, "y": event.y, "lbtn": self._lbtn_down})

    def _on_mouse_move(self, event):
        if self._guard_active or self._use_fallback or not self._ready:
            return
        now = time.monotonic()
        if (now - self._last_move_ts) < 0.035:
            return
        self._last_move_ts = now
        self._send_ipc({"cmd": "mouse", "act": "move", "btn": 0, "x": event.x, "y": event.y, "lbtn": self._lbtn_down})

    def _on_canvas_enter(self, _event=None):
        if self._guard_active or self._use_fallback:
            return
        try:
            focused = self.focus_get()
            if focused is self.ent_url or (hasattr(self.ent_url, "_entry") and focused is self.ent_url._entry):
                return
            self.canvas.focus_set()
        except Exception:
            pass

    def _on_mouse_wheel(self, event):
        if self._guard_active or self._use_fallback or not self._ready:
            return
        self._send_ipc({"cmd": "wheel", "x": event.x, "y": event.y, "delta": int(event.delta)})

    def _on_key_press(self, event):
        if self._guard_active or self._use_fallback or not self._ready:
            return
        ctrl = bool(event.state & 0x4)
        if ctrl and event.keysym.lower() == "v":
            try:
                clip = self.clipboard_get()
                if clip:
                    self._send_ipc({"cmd": "text", "val": str(clip)})
            except Exception:
                pass
            return "break"
        self._send_ipc({"cmd": "key", "keysym": event.keysym, "char": event.char or "", "ctrl": ctrl})
        if event.keysym in ("Tab", "Return", "BackSpace", "Left", "Right", "Up", "Down"):
            return "break"

    def _on_unmap(self, _e=None):
        self._sync_browser_visibility(False)

    def _on_map(self, _e=None):
        if not self._launched and not self._launching:
            self.after(60, self._start_browser_engine)
        else:
            self._sync_browser_visibility(True)

    def refresh(self):
        self.lbl_guard.configure(text=t("dl_smart_msg"))
        if not self._launched and not self._launching:
            self.after(60, self._start_browser_engine)
        else:
            self._sync_browser_visibility(True)

    def _normalize_typed_url(self, raw: str) -> str:
        s = str(raw or "").strip()
        if not s:
            return ROMSFUN_HOME
        if "://" not in s:
            s = "https://" + s
        return s

    def navigate_from_bar(self):
        sound_fx.play_click()
        url = self._normalize_typed_url(self.ent_url.get())
        try:
            self.canvas.focus_set()
        except Exception:
            pass
        if not is_allowed_romsfun_url(url):
            self._trigger_smart_guard()
            return
        self._navigate_to(url)

    def go_home(self):
        sound_fx.play_click()
        self._cancel_guard_if_any()
        self._navigate_to(ROMSFUN_HOME)

    def reload_page(self):
        sound_fx.play_click()
        if self._guard_active:
            return
        if self._use_fallback:
            cur = self._fallback_history[self._fallback_idx] if 0 <= self._fallback_idx < len(self._fallback_history) else ROMSFUN_HOME
            self._fallback_load(cur, push_history=False)
        else:
            self._send_ipc({"cmd": "reload"})

    def go_back(self):
        sound_fx.play_click()
        if self._guard_active:
            return
        if self._use_fallback:
            if self._fallback_idx > 0:
                self._fallback_idx -= 1
                self._fallback_load(self._fallback_history[self._fallback_idx], push_history=False)
        else:
            self._send_ipc({"cmd": "back"})

    def go_forward(self):
        sound_fx.play_click()
        if self._guard_active:
            return
        if self._use_fallback:
            if self._fallback_idx + 1 < len(self._fallback_history):
                self._fallback_idx += 1
                self._fallback_load(self._fallback_history[self._fallback_idx], push_history=False)
        else:
            self._send_ipc({"cmd": "forward"})

    def _navigate_to(self, url: str):
        if not is_allowed_romsfun_url(url):
            self._trigger_smart_guard()
            return
        self._last_url = url
        self._set_url_bar(url)
        if self._use_fallback:
            self._fallback_load(url, push_history=True)
        else:
            self._send_ipc({"cmd": "navigate", "url": url})

    def _cancel_guard_if_any(self):
        if self._guard_timer:
            try:
                self.after_cancel(self._guard_timer)
            except Exception:
                pass
            self._guard_timer = None
        if self._guard_active:
            self._guard_active = False
            try:
                self.guard_overlay.grid_forget()
            except Exception:
                pass
            self._sync_browser_visibility(True)

    def _trigger_smart_guard(self):
        if self._guard_active:
            return
        self._guard_active = True
        sound_fx.play_warning()

        self._sync_browser_visibility(False)
        if not self._use_fallback:
            self._send_ipc({"cmd": "stop_blank"})

        self.lbl_guard.configure(text=t("dl_smart_msg"))
        self.guard_overlay.grid(row=1, column=0, sticky="nsew", padx=2, pady=2)
        self.guard_overlay.lift()

        if self._guard_timer:
            try:
                self.after_cancel(self._guard_timer)
            except Exception:
                pass
        self._guard_timer = self.after(3400, self._restore_after_guard)

    def _restore_after_guard(self):
        self._guard_timer = None
        self._guard_active = False
        try:
            self.guard_overlay.grid_forget()
        except Exception:
            pass
        self._last_url = ROMSFUN_HOME
        self._set_url_bar(ROMSFUN_HOME)
        if self._use_fallback:
            self._fallback_load(ROMSFUN_HOME, push_history=True)
        else:
            self._send_ipc({"cmd": "active", "on": True})
            self._send_ipc({"cmd": "navigate", "url": ROMSFUN_HOME})

    # ------------------------------------------------------------------
    # Download State Management & Multi-Download Tray + Close Protection
    # ------------------------------------------------------------------
    def _sync_download_ui(self):
        prev_cnt = getattr(self.app, "active_downloads", 0)
        new_cnt = len(self._active_downloads)
        self.app.active_downloads = new_cnt
        if prev_cnt > 0 and new_cnt == 0 and hasattr(self.app, "on_tab_idle_check"):
            self.app.after(150, lambda: self.app.on_tab_idle_check("iso_dl"))
        if not self.winfo_exists():
            return
        if not self._active_downloads:
            self._current_dl_id = None
            for r in list(self._dl_rows.values()):
                try:
                    r["frame"].destroy()
                except Exception:
                    pass
            self._dl_rows.clear()
            try:
                self.dl_bar.grid_forget()
            except Exception:
                pass
            return

        # Remove rows for finished/cancelled downloads
        for did in list(self._dl_rows.keys()):
            if did not in self._active_downloads:
                try:
                    self._dl_rows[did]["frame"].destroy()
                except Exception:
                    pass
                self._dl_rows.pop(did, None)

        # Create or update row for every active concurrent download
        for did in sorted(self._active_downloads.keys()):
            info = self._active_downloads[did]
            name = info.get("name", "game.iso")
            recv = int(info.get("recv", 0))
            total = int(info.get("total", 0))

            row_ui = self._dl_rows.get(did)
            if row_ui is None:
                rf = ctk.CTkFrame(self.dl_rows_box, fg_color="transparent")
                rf.pack(fill="x", pady=(2, 4))
                top = ctk.CTkFrame(rf, fg_color="transparent")
                top.pack(fill="x", pady=(0, 3))
                lbl_i = ctk.CTkLabel(
                    top, text=f"{t('dl_downloading')} {name}",
                    font=("Segoe UI Semibold", 11),
                    text_color=cfg.get_color("text_main"), anchor="w"
                )
                lbl_i.pack(side="left", fill="x", expand=True)
                lbl_s = ctk.CTkLabel(
                    top, text="", font=("Consolas", 10, "bold"),
                    text_color=cfg.get_color("highlight")
                )
                lbl_s.pack(side="right", padx=(8, 8))
                ctk.CTkButton(
                    top, text="✕", width=26, height=22,
                    fg_color=cfg.get_color("danger"), hover_color="#B91C1C",
                    text_color="#FFFFFF",
                    corner_radius=cfg.get_radius("button"),
                    command=lambda d=did: self._cancel_download(d)
                ).pack(side="right")
                pb = ctk.CTkProgressBar(rf, height=6, progress_color=cfg.get_color("accent"))
                pb.pack(fill="x")
                pb.set(0)
                row_ui = {"frame": rf, "info": lbl_i, "stats": lbl_s, "prog": pb}
                self._dl_rows[did] = row_ui

            row_ui["info"].configure(text=f"{t('dl_downloading')} {name}")
            if total > 0:
                pct = min(1.0, recv / float(total))
                row_ui["prog"].set(pct)
                row_ui["stats"].configure(text=f"{format_size(recv)} / {format_size(total)} ({int(pct * 100)}%)")
            else:
                row_ui["prog"].set(0.15)
                row_ui["stats"].configure(text=format_size(recv))

        if not self.dl_bar.winfo_ismapped():
            self.dl_bar.grid(row=3, column=0, sticky="ew", pady=(8, 0))

    def _cancel_download(self, did: int):
        sound_fx.play_click()
        if did in self._fallback_cancel_flags:
            self._fallback_cancel_flags[did].set()
        else:
            self._send_ipc({"cmd": "dl_cancel", "id": did})
        self._active_downloads.pop(did, None)
        self._sync_download_ui()

    def _cancel_current_download(self):
        if self._current_dl_id is not None:
            self._cancel_download(self._current_dl_id)

    def _handle_host_event(self, evt: dict):
        if not self.winfo_exists():
            return
        kind = evt.get("evt", "")
        if kind == "ready":
            self._ready = True
            w = max(120, self.canvas.winfo_width())
            h = max(120, self.canvas.winfo_height())
            self._last_sent_size = (w, h)
            self._send_ipc({"cmd": "resize", "w": w, "h": h})
            self._send_ipc({"cmd": "active", "on": bool(self.winfo_ismapped() and not self._guard_active)})
        elif kind == "loading":
            if evt.get("busy"):
                self.prog_load.set(0.15)
                if not self.prog_load.winfo_ismapped():
                    self.prog_load.grid(row=0, column=0, sticky="ew", padx=2, pady=(2, 0))
            else:
                self.prog_load.set(1.0)
                self.after(180, lambda: self.prog_load.grid_forget() if self.winfo_exists() else None)
        elif kind == "load_prog":
            val = max(0.05, min(1.0, int(evt.get("val", 0)) / 100.0))
            self.prog_load.set(val)
            if val < 1.0 and not self.prog_load.winfo_ismapped():
                self.prog_load.grid(row=0, column=0, sticky="ew", padx=2, pady=(2, 0))
        elif kind == "url":
            u = str(evt.get("url") or "")
            if is_allowed_romsfun_url(u):
                self._last_url = u
                self._set_url_bar(u)
        elif kind == "blocked":
            self._trigger_smart_guard()
        elif kind == "dl_start":
            did = int(evt.get("id", 0))
            self._active_downloads[did] = {
                "name": str(evt.get("name", "download")),
                "recv": 0,
                "total": int(evt.get("total", 0))
            }
            self._current_dl_id = did
            self._sync_download_ui()
        elif kind == "dl_prog":
            did = int(evt.get("id", 0))
            if did in self._active_downloads:
                self._active_downloads[did]["recv"] = int(evt.get("recv", 0))
                self._active_downloads[did]["total"] = int(evt.get("total", 0))
                self._sync_download_ui()
        elif kind == "dl_done":
            did = int(evt.get("id", 0))
            st = str(evt.get("state", ""))
            name = str(evt.get("name", ""))
            self._active_downloads.pop(did, None)
            self._sync_download_ui()
            if st == "completed":
                sound_fx.play_success()
                NotificationPopup(self.app, f"{t('dl_finished')} {name}", "success")

    # ------------------------------------------------------------------
    # Main-Thread Event & Shared-Memory Frame Pump (100% Pure Tkinter)
    # ------------------------------------------------------------------
    def _ensure_ui_loop(self):
        if self._loop_job is not None:
            return

        def _tick():
            self._loop_job = None
            try:
                if not self.winfo_exists():
                    return
                while True:
                    try:
                        evt = self._evt_queue.get_nowait()
                    except queue.Empty:
                        break
                    if evt.get("evt") == "_fallback":
                        self._activate_fallback_browser()
                        return
                    self._handle_host_event(evt)

                # Pull latest rendered RGBX frame from shared memory if new
                if self._shm is not None and not self._guard_active and self.winfo_ismapped():
                    try:
                        self._shm.seek(0)
                        hdr = self._shm.read(_SHM_HEADER_SIZE)
                        seq, w, h, byte_len = struct.unpack(_SHM_HEADER_FMT, hdr)
                        if seq != self._last_shm_seq and w > 0 and h > 0 and byte_len == (w * h * 4):
                            self._shm.seek(_SHM_HEADER_SIZE)
                            raw = self._shm.read(byte_len)
                            self._shm.seek(0)
                            seq_chk = struct.unpack("<I", self._shm.read(4))[0]
                            if seq_chk == seq:
                                pil_img = _PILImage.frombuffer("RGB", (w, h), raw, "raw", "RGBX", 0, 1)
                                self._canvas_photo = _PILImageTk.PhotoImage(pil_img)
                                self.canvas.itemconfig(self._canvas_img_item, image=self._canvas_photo)
                                self._last_shm_seq = seq
                                try:
                                    self.lbl_loading.place_forget()
                                except Exception:
                                    pass
                    except Exception:
                        pass

                if (not self._use_fallback and (self._launching or self._launched)) or bool(self._active_downloads):
                    self._loop_job = self.after(40, _tick)
            except Exception:
                pass

        self._loop_job = self.after(40, _tick)

    def _start_browser_engine(self):
        if self._launched or self._launching:
            return

        if not _has_qt_webengine():
            self._launched = True
            self._activate_fallback_browser()
            return

        try:
            self.update_idletasks()
            if not self.winfo_ismapped() or self.canvas.winfo_width() < 40 or self.canvas.winfo_height() < 40:
                self.after(70, self._start_browser_engine)
                return
        except Exception:
            self.after(90, self._start_browser_engine)
            return

        self._launching = True
        self._ensure_ui_loop()

        def _boot():
            try:
                srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                srv.bind(("127.0.0.1", 0))
                port = srv.getsockname()[1]
                srv.listen(1)
                srv.settimeout(30.0)
                self._srv_sock = srv

                shm_name = f"PS2ManagerWebShm_{os.getpid()}_{port}"
                self._shm_name = shm_name
                self._shm = mmap.mmap(-1, _SHM_TOTAL_BYTES, tagname=shm_name)

                cmd = build_internal_python_cmd("--web-host", str(port), shm_name, str(os.getpid()))
                creation = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
                proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=creation)
                self._proc = proc

                cli, _addr = srv.accept()
                self._cli_sock = cli
                try:
                    srv.close()
                except Exception:
                    pass
                self._srv_sock = None
                self._launching = False
                self._launched = True

                buf = b""
                while True:
                    chunk = cli.recv(4096)
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        if not line.strip():
                            continue
                        try:
                            evt = json.loads(line.decode("utf-8", errors="replace"))
                            self._evt_queue.put(evt)
                        except Exception:
                            pass
                # Host closed unexpectedly while page is still open -> trigger fallback cleanly
                if not getattr(self, "_shutting_down", False) and self.winfo_exists():
                    self._kill_host()
                    self._evt_queue.put({"evt": "_fallback"})
            except Exception:
                self._kill_host()
                self._launching = False
                self._launched = True
                self._evt_queue.put({"evt": "_fallback"})

        threading.Thread(target=_boot, name="PS2Manager-WebHostIPC", daemon=True).start()

    def _kill_host(self):
        try:
            self._send_ipc({"cmd": "quit"})
        except Exception:
            pass
        for s_attr in ("_cli_sock", "_srv_sock"):
            s = getattr(self, s_attr, None)
            setattr(self, s_attr, None)
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass
        proc = self._proc
        self._proc = None
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass
        if self._shm is not None:
            try:
                self._shm.close()
            except Exception:
                pass
            self._shm = None

    # ------------------------------------------------------------------
    # Fallback Engine: Pure-Python Integrated RomsFun Browser (Legacy Win7)
    # ------------------------------------------------------------------
    def _activate_fallback_browser(self):
        if not self.winfo_exists():
            return
        self._use_fallback = True
        self.canvas.grid_forget()
        self.fallback_scroll.grid(row=1, column=0, sticky="nsew", padx=2, pady=2)
        self._fallback_load(ROMSFUN_HOME, push_history=True)

    def _fallback_load(self, url: str, push_history: bool = True):
        if not is_allowed_romsfun_url(url):
            self._trigger_smart_guard()
            return
        if push_history:
            self._fallback_history = self._fallback_history[:self._fallback_idx + 1]
            self._fallback_history.append(url)
            self._fallback_idx = len(self._fallback_history) - 1
        self._last_url = url
        self._set_url_bar(url)

        for w in self.fallback_scroll.winfo_children():
            w.destroy()
        ctk.CTkLabel(
            self.fallback_scroll, text=t("dl_loading"),
            font=("Segoe UI Semibold", 13), text_color=cfg.get_color("text_muted")
        ).pack(pady=40)

        def _fetch():
            items = []
            dl_links = []
            err_msg = None
            try:
                hdrs = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"}
                if _req is not None:
                    r = _req.get(url, headers=hdrs, timeout=12)
                    html = r.text
                else:
                    req_obj = urllib.request.Request(url, headers=hdrs)
                    with urllib.request.urlopen(req_obj, timeout=12) as resp:
                        html = resp.read().decode("utf-8", errors="replace")

                if _BS4 is not None:
                    soup = _BS4(html, "html.parser")
                    seen = set()
                    for a in soup.find_all("a", href=True):
                        href = urllib.parse.urljoin(url, a["href"])
                        title = " ".join(a.get_text(" ", strip=True).split())
                        if not title or len(title) < 2 or href in seen:
                            continue
                        if _is_download_file_url(href) and any(href.lower().split("?")[0].endswith(ext) for ext in _ARCHIVE_EXTS):
                            seen.add(href)
                            dl_links.append((title[:75], href))
                        elif is_allowed_romsfun_url(href) and ("/roms/playstation-2/" in href.lower() or "/download/" in href.lower()):
                            seen.add(href)
                            items.append((title[:80], href))
                else:
                    for m in re.finditer(r'href="(https://romsfun\.com/[^"]+)"[^>]*>([^<]{3,80})<', html, re.I):
                        items.append((m.group(2).strip(), m.group(1).strip()))
            except Exception as ex:
                err_msg = str(ex)

            if self.winfo_exists():
                self.after(0, lambda: self._fallback_render(url, dl_links, items[:80], err_msg))

        threading.Thread(target=_fetch, daemon=True).start()

    def _fallback_start_download(self, file_url: str, label_hint: str):
        sound_fx.play_click()
        self._fallback_dl_seq += 1
        did = self._fallback_dl_seq
        cancel_evt = threading.Event()
        self._fallback_cancel_flags[did] = cancel_evt

        parsed_name = os.path.basename(urllib.parse.unquote(urllib.parse.urlparse(file_url).path)) or f"{label_hint[:30]}.zip"
        base_safe = re.sub(r'[<>:"/\\|?*]', '_', parsed_name)
        dl_dir = os.path.join(os.path.expanduser("~"), "Downloads")
        os.makedirs(dl_dir, exist_ok=True)
        busy_names = {str(v.get("name", "")).lower() for v in self._active_downloads.values()}
        safe_name = base_safe
        stem, ext = os.path.splitext(base_safe)
        n_idx = 2
        while safe_name.lower() in busy_names or os.path.exists(os.path.join(dl_dir, safe_name)):
            safe_name = f"{stem} ({n_idx}){ext}"
            n_idx += 1
        out_path = os.path.join(dl_dir, safe_name)

        self._active_downloads[did] = {"name": safe_name, "recv": 0, "total": 0}
        self._current_dl_id = did
        self._sync_download_ui()

        def _worker():
            ok = False
            part_path = out_path + ".part"
            try:
                hdrs = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126.0"}
                req_obj = urllib.request.Request(file_url, headers=hdrs)
                with urllib.request.urlopen(req_obj, timeout=20) as resp:
                    total = int(resp.headers.get("Content-Length") or 0)
                    recv = 0
                    last_t = 0.0
                    with open(part_path, "wb") as f_out:
                        while not cancel_evt.is_set():
                            chunk = resp.read(256 * 1024)
                            if not chunk:
                                ok = True
                                break
                            f_out.write(chunk)
                            recv += len(chunk)
                            now = time.monotonic()
                            if (now - last_t) >= 0.2:
                                last_t = now
                                self._evt_queue.put({"evt": "dl_prog", "id": did, "recv": recv, "total": total})
                if ok and not cancel_evt.is_set() and os.path.exists(part_path):
                    os.replace(part_path, out_path)
                else:
                    ok = False
            except Exception:
                ok = False
            finally:
                self._fallback_cancel_flags.pop(did, None)
                if os.path.exists(part_path):
                    try:
                        os.remove(part_path)
                    except Exception:
                        pass
                self._evt_queue.put({
                    "evt": "dl_done", "id": did, "name": safe_name,
                    "state": "completed" if ok else "cancelled", "path": out_path
                })

        self._ensure_ui_loop()
        threading.Thread(target=_worker, daemon=True).start()

    def _fallback_render(self, cur_url: str, dl_links: list, items: list, err_msg: str | None):
        if not self.winfo_exists():
            return
        for w in self.fallback_scroll.winfo_children():
            w.destroy()

        s_bar = ctk.CTkFrame(self.fallback_scroll, fg_color="transparent")
        s_bar.pack(fill="x", padx=12, pady=(10, 8))
        ent_q = ctk.CTkEntry(
            s_bar, placeholder_text=t("lib_search"), height=32,
            fg_color=cfg.get_color("card_base"), border_color=cfg.get_color("border")
        )
        ent_q.pack(side="left", fill="x", expand=True, padx=(0, 8))

        def do_search(_e=None):
            q = ent_q.get().strip()
            if q:
                self._fallback_load(f"{ROMSFUN_HOME}?s={urllib.parse.quote_plus(q)}", push_history=True)

        ent_q.bind("<Return>", do_search)
        ctk.CTkButton(s_bar, text=t("dl_go"), width=64, height=32, fg_color=cfg.get_color("accent"), command=do_search).pack(side="left")

        for title, href in dl_links:
            row = ctk.CTkFrame(
                self.fallback_scroll, fg_color=cfg.get_color("card_base"),
                corner_radius=cfg.get_radius("chip"), height=40,
                border_width=cfg.get_border_width(), border_color=cfg.get_color("success")
            )
            row.pack(fill="x", padx=12, pady=3)
            row.pack_propagate(False)
            ctk.CTkLabel(row, text=title, font=("Segoe UI Semibold", 11), text_color=cfg.get_color("text_main")).pack(side="left", padx=12)
            ctk.CTkButton(
                row, text="⬇", width=40, height=28,
                fg_color=cfg.get_color("success"), corner_radius=cfg.get_radius("button"),
                command=lambda u=href, nm=title: self._fallback_start_download(u, nm)
            ).pack(side="right", padx=8)

        if err_msg and not items and not dl_links:
            ctk.CTkLabel(
                self.fallback_scroll, text=err_msg,
                font=("Segoe UI", 12), text_color=cfg.get_color("text_muted"), wraplength=600
            ).pack(pady=30)
            return

        for title, href in items:
            row = ctk.CTkFrame(
                self.fallback_scroll, fg_color=cfg.get_color("card_base"),
                corner_radius=cfg.get_radius("chip"), height=38,
                border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
            )
            row.pack(fill="x", padx=12, pady=3)
            row.pack_propagate(False)
            ctk.CTkLabel(row, text=title, font=("Segoe UI Semibold", 11), text_color=cfg.get_color("text_main")).pack(side="left", padx=12)
            ctk.CTkButton(
                row, text="▶", width=34, height=26,
                fg_color=cfg.get_color("accent"), corner_radius=cfg.get_radius("button"),
                command=lambda u=href: self._navigate_to(u)
            ).pack(side="right", padx=8)

    def shutdown(self):
        self._shutting_down = True
        if self._loop_job is not None:
            try:
                self.after_cancel(self._loop_job)
            except Exception:
                pass
            self._loop_job = None
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass
            self._resize_job = None
        self._cancel_guard_if_any()
        for ev in list(self._fallback_cancel_flags.values()):
            ev.set()
        self._kill_host()

    def destroy(self):
        self.shutdown()
        try:
            if self in IsoDownloadBrowserPage._active_instances:
                IsoDownloadBrowserPage._active_instances.remove(self)
        except Exception:
            pass
        super().destroy()

    @classmethod
    def shutdown_all(cls):
        for inst in list(cls._active_instances):
            try:
                inst.shutdown()
            except Exception:
                pass
        cls._active_instances.clear()

    @classmethod
    def set_all_modal_hidden(cls, hidden: bool):
        for inst in list(cls._active_instances):
            try:
                if inst.winfo_exists():
                    inst.set_modal_hidden(hidden)
            except Exception:
                pass


atexit.register(IsoDownloadBrowserPage.shutdown_all)
