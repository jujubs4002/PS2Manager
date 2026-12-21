from __future__ import annotations

import ctypes
import math
import random
import sys
import tkinter as tk

from scripts.core_backend import cfg

try:
    from scripts.platform_profile import SNOW_PARTICLE_COUNT as _DEFAULT_SNOW_COUNT
except Exception:
    _DEFAULT_SNOW_COUNT = 28

_KEY_COLOR = "#010203"


def _apply_win32_clickthrough(ov_win: tk.Toplevel, app_win) -> bool:
    """
    Applies WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    strictly to the overrideredirect snow overlay GA_ROOT HWND so 100% of mouse clicks,
    hovers, and scroll events pass directly through to PS2Manager with zero interference.
    """
    if sys.platform != "win32":
        return False
    try:
        u32 = ctypes.windll.user32
        ov_win.update_idletasks()
        GA_ROOT = 2
        u32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        u32.GetAncestor.restype = ctypes.c_void_p

        ow = int(ov_win.winfo_id())
        hwnd = int(u32.GetAncestor(ctypes.c_void_p(ow), GA_ROOT) or 0)
        if not hwnd:
            return False

        # Absolute safety guard: NEVER touch the main app's own HWND
        app_wid = int(app_win.winfo_id()) if (app_win and app_win.winfo_exists()) else 0
        app_top = int(u32.GetAncestor(ctypes.c_void_p(app_wid), GA_ROOT) or app_wid) if app_wid else 0
        if hwnd in (app_wid, app_top):
            return False

        GWL_EXSTYLE = -20
        WS_EX_TRANSPARENT = 0x00000020
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_LAYERED = 0x00080000
        WS_EX_NOACTIVATE = 0x08000000

        is_64 = ctypes.sizeof(ctypes.c_void_p) == 8
        get_wl = u32.GetWindowLongPtrW if (is_64 and hasattr(u32, "GetWindowLongPtrW")) else u32.GetWindowLongW
        set_wl = u32.SetWindowLongPtrW if (is_64 and hasattr(u32, "SetWindowLongPtrW")) else u32.SetWindowLongW
        get_wl.argtypes = [ctypes.c_void_p, ctypes.c_int]
        get_wl.restype = ctypes.c_ssize_t
        set_wl.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
        set_wl.restype = ctypes.c_ssize_t

        ex_style = int(get_wl(ctypes.c_void_p(hwnd), GWL_EXSTYLE))
        new_ex = ex_style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        set_wl(ctypes.c_void_p(hwnd), GWL_EXSTYLE, new_ex)
        # Apply frame/style change without activating or moving
        u32.SetWindowPos(ctypes.c_void_p(hwnd), None, 0, 0, 0, 0, 0x0037)
        return True
    except Exception:
        return False


class ChristmasSnowController:
    """
    Smooth, non-intrusive falling-snowflakes engine for Christmas Mode ("Modo Natal").
    - On Windows: uses a single borderless transparent click-through Canvas Toplevel
      synced to the main window geometry -> ZERO opaque boxes over cards, ZERO mouse
      click blocking, ZERO widget redraw flicker, crisp multi-size flakes.
    - On Linux/macOS: lightweight fallback with non-blocking small top-to-bottom flakes.
    - Auto-hides whenever a modal dialog, patch/block/news overlay, or Chromium WebView
      is open, or when the window is minimized.
    """

    GLYPHS = ("❄", "*", "·")
    DARK_COLORS = ("#FFFFFF", "#E6F2FF", "#CFE4F7", "#F2F8FF", "#DCECF9")
    LIGHT_COLORS = ("#5EA6E8", "#7FB7EC", "#4B92D8", "#90C3F0")

    def __init__(self, app):
        self.app = app
        self._flakes: list[dict] = []
        self._job = None
        self._running = False
        self._paused = False
        self._in_step = False
        self._tick_n = 0
        self._use_overlay = (sys.platform == "win32")
        self._ov: tk.Toplevel | None = None
        self._canvas: tk.Canvas | None = None
        self._ov_visible = False
        self._last_rect: tuple[int, int, int, int] | None = None
        self._cfg_bind_id = None
        self._unmap_bind_id = None

    def sync(self):
        want = cfg.is_christmas_mode() and not cfg.is_potato()
        if want and not self._running:
            self.start()
        elif not want and self._running:
            self.stop()
        elif want and self._running:
            self._sync_overlay_geometry(force=True)
            self._rebind_colors()

    def set_paused(self, paused: bool):
        self._paused = bool(paused)
        if self._paused:
            self._hide_visuals()

    def _hide_visuals(self):
        if self._ov is not None:
            try:
                if self._ov.winfo_exists() and self._ov_visible:
                    self._ov.withdraw()
            except Exception:
                pass
            self._ov_visible = False
            return
        for fl in self._flakes:
            w = fl.get("w")
            if w is not None:
                try:
                    if w.winfo_exists():
                        w.place_forget()
                except Exception:
                    pass

    def _has_blocking_modal_or_overlay(self) -> bool:
        try:
            for ov_attr in ("_block_overlay", "_patch_overlay", "_news_overlay", "_studio_cmd_palette"):
                ov = getattr(self.app, ov_attr, None)
                if ov is not None and ov.winfo_exists():
                    try:
                        if ov.winfo_ismapped():
                            return True
                    except Exception:
                        return True
            for ch in self.app.winfo_children():
                if ch is self._ov:
                    continue
                if isinstance(ch, tk.Toplevel):
                    try:
                        if ch.winfo_exists() and ch.winfo_ismapped():
                            return True
                    except Exception:
                        pass
        except Exception:
            pass
        return False

    def _is_light_surface(self) -> bool:
        try:
            return (cfg.data.get("theme") == "Light") and not cfg.is_christmas_mode()
        except Exception:
            return False

    def _palette(self) -> tuple[str, ...]:
        return self.LIGHT_COLORS if self._is_light_surface() else self.DARK_COLORS

    def _sync_overlay_geometry(self, force: bool = False) -> tuple[int, int]:
        if not self.app or not self.app.winfo_exists():
            return (1080, 720)
        try:
            rw = max(320, int(self.app.winfo_width() or 1080))
            rh = max(240, int(self.app.winfo_height() or 720))
            rx = int(self.app.winfo_rootx())
            ry = int(self.app.winfo_rooty())
        except Exception:
            return (1080, 720)

        if self._ov is not None and self._ov.winfo_exists():
            rect = (rx, ry, rw, rh)
            if force or rect != self._last_rect:
                self._last_rect = rect
                try:
                    self._ov.geometry(f"{rw}x{rh}+{rx}+{ry}")
                except Exception:
                    pass
        return (rw, rh)

    def _on_app_configure(self, event):
        if event.widget is self.app and self._running and self._ov is not None:
            self._sync_overlay_geometry(force=False)

    def _on_app_unmap(self, event):
        if event.widget is self.app and self._running:
            self._hide_visuals()

    def start(self, count: int | None = None):
        if count is None:
            count = _DEFAULT_SNOW_COUNT
        self.stop()
        if not self.app or not self.app.winfo_exists():
            return
        if not cfg.is_christmas_mode() or cfg.is_potato():
            return

        self._running = True
        self._paused = False
        self._tick_n = 0
        self._last_rect = None

        w_win = max(920, self.app.winfo_width() or 1080)
        h_win = max(620, self.app.winfo_height() or 720)
        colors = self._palette()

        if self._use_overlay:
            try:
                ov = tk.Toplevel(self.app)
                ov.withdraw()
                ov.overrideredirect(True)
                ov.transient(self.app)
                ov.configure(bg=_KEY_COLOR)
                ov.wm_attributes("-transparentcolor", _KEY_COLOR)

                cv = tk.Canvas(ov, bg=_KEY_COLOR, bd=0, highlightthickness=0)
                cv.pack(fill="both", expand=True)

                self._ov = ov
                self._canvas = cv
                self._ov_visible = False

                w_win, h_win = self._sync_overlay_geometry(force=True)
                ok_ct = _apply_win32_clickthrough(ov, self.app)
                if not ok_ct:
                    # Fallback cleanly if click-through style could not be applied
                    ov.destroy()
                    self._ov = None
                    self._canvas = None
                    self._use_overlay = False
                else:
                    for i in range(count):
                        fx = random.uniform(8, max(24, w_win - 16))
                        fy = random.uniform(-h_win * 0.45, h_win * 0.35) if i < count // 2 else random.uniform(-160, -10)
                        col = random.choice(colors)
                        kind = "dot" if random.random() < 0.72 else "glyph"
                        if kind == "dot":
                            rad = random.choice((1.4, 1.8, 2.2, 2.7))
                            cid = cv.create_oval(
                                fx - rad, fy - rad, fx + rad, fy + rad,
                                fill=col, outline="",
                            )
                        else:
                            rad = 0.0
                            glyph = random.choice(self.GLYPHS)
                            sz = random.choice((8, 9, 10))
                            cid = cv.create_text(
                                fx, fy, text=glyph, fill=col,
                                font=("Segoe UI", sz),
                            )
                        self._flakes.append({
                            "cid": cid,
                            "kind": kind,
                            "rad": rad,
                            "x": fx,
                            "y": fy,
                            "vy": random.uniform(1.4, 3.1),
                            "amp": random.uniform(0.3, 1.05),
                            "freq": random.uniform(0.028, 0.07),
                            "phase": random.uniform(0.0, math.tau),
                        })
                    self._cfg_bind_id = self.app.bind("<Configure>", self._on_app_configure, add="+")
                    self._unmap_bind_id = self.app.bind("<Unmap>", self._on_app_unmap, add="+")
            except Exception:
                if self._ov is not None:
                    try:
                        self._ov.destroy()
                    except Exception:
                        pass
                self._ov = None
                self._canvas = None
                self._use_overlay = False

        if not self._use_overlay:
            # Lightweight non-Windows fallback (small unobtrusive flakes)
            bg_main = cfg.get_color("bg_main")
            unix_count = max(12, min(count, 20))
            for i in range(unix_count):
                col = random.choice(colors)
                sz = random.choice((3, 4, 5))
                lbl = tk.Frame(self.app, width=sz, height=sz, bg=col, bd=0, highlightthickness=0)
                fx = random.uniform(8, max(24, w_win - 16))
                fy = random.uniform(-h_win * 0.4, h_win * 0.3) if i < unix_count // 2 else random.uniform(-140, -10)
                self._flakes.append({
                    "w": lbl,
                    "x": fx,
                    "y": fy,
                    "vy": random.uniform(1.5, 3.2),
                    "amp": random.uniform(0.3, 0.95),
                    "freq": random.uniform(0.03, 0.07),
                    "phase": random.uniform(0.0, math.tau),
                    "last_bg": bg_main,
                })

        self._schedule_next()

    def _rebind_colors(self):
        colors = self._palette()
        if self._canvas is not None and self._canvas.winfo_exists():
            for fl in self._flakes:
                cid = fl.get("cid")
                if cid is not None:
                    try:
                        self._canvas.itemconfig(cid, fill=random.choice(colors))
                    except Exception:
                        pass
            return
        for fl in self._flakes:
            w = fl.get("w")
            if w is not None:
                try:
                    if w.winfo_exists():
                        w.configure(bg=random.choice(colors))
                except Exception:
                    pass

    def _schedule_next(self):
        if self._job is not None and self.app:
            try:
                if self.app.winfo_exists():
                    self.app.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        if not self._running or not self.app or not self.app.winfo_exists():
            return
        self._job = self.app.after(42 if self._use_overlay else 55, self._step)

    def _step(self):
        self._job = None
        if self._in_step or not self._running or not self.app or not self.app.winfo_exists():
            return
        self._in_step = True
        try:
            if not cfg.is_christmas_mode() or cfg.is_potato():
                self.stop()
                return

            try:
                app_state = self.app.state()
                mapped = bool(self.app.winfo_viewable())
            except Exception:
                app_state = "normal"
                mapped = True

            if self._paused or app_state in ("iconic", "withdrawn") or not mapped or self._has_blocking_modal_or_overlay():
                self._hide_visuals()
                self._schedule_next()
                return

            self._tick_n += 1

            if self._use_overlay and self._ov is not None and self._canvas is not None:
                if not self._ov.winfo_exists() or not self._canvas.winfo_exists():
                    self.stop()
                    return
                w_win, h_win = self._sync_overlay_geometry(force=False)
                if not self._ov_visible:
                    try:
                        self._ov.deiconify()
                        _apply_win32_clickthrough(self._ov, self.app)
                        self._ov_visible = True
                    except Exception:
                        pass

                cv = self._canvas
                for fl in self._flakes:
                    fl["y"] += fl["vy"]
                    fl["x"] += math.sin(self._tick_n * fl["freq"] + fl["phase"]) * fl["amp"]

                    if fl["y"] > h_win + 8:
                        fl["y"] = random.uniform(-26, -6)
                        fl["x"] = random.uniform(6, max(20, w_win - 14))
                    elif fl["x"] < 2:
                        fl["x"] = w_win - 12
                    elif fl["x"] > w_win - 8:
                        fl["x"] = 6

                    cid = fl["cid"]
                    fx = fl["x"]
                    fy = fl["y"]
                    if fl["kind"] == "dot":
                        r = fl["rad"]
                        cv.coords(cid, fx - r, fy - r, fx + r, fy + r)
                    else:
                        cv.coords(cid, fx, fy)

                self._schedule_next()
                return

            # Non-Windows fallback stepping
            w_win = max(400, self.app.winfo_width() or 1080)
            h_win = max(300, self.app.winfo_height() or 720)
            for fl in self._flakes:
                w = fl.get("w")
                if w is None or not w.winfo_exists():
                    continue
                fl["y"] += fl["vy"]
                fl["x"] += math.sin(self._tick_n * fl["freq"] + fl["phase"]) * fl["amp"]
                if fl["y"] > h_win + 6:
                    fl["y"] = random.uniform(-24, -6)
                    fl["x"] = random.uniform(6, max(20, w_win - 14))
                elif fl["x"] < 2:
                    fl["x"] = w_win - 12
                elif fl["x"] > w_win - 10:
                    fl["x"] = 6
                if fl["y"] < -10:
                    w.place_forget()
                else:
                    w.place(x=int(fl["x"]), y=int(fl["y"]))

            self._schedule_next()
        except Exception:
            pass
        finally:
            self._in_step = False

    def stop(self):
        self._running = False
        self._ov_visible = False
        if self._job is not None:
            try:
                if self.app and self.app.winfo_exists():
                    self.app.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        if self._cfg_bind_id and self.app:
            try:
                if self.app.winfo_exists():
                    self.app.unbind("<Configure>", self._cfg_bind_id)
            except Exception:
                pass
            self._cfg_bind_id = None
        if self._unmap_bind_id and self.app:
            try:
                if self.app.winfo_exists():
                    self.app.unbind("<Unmap>", self._unmap_bind_id)
            except Exception:
                pass
            self._unmap_bind_id = None
        if self._ov is not None:
            try:
                if self._ov.winfo_exists():
                    self._ov.destroy()
            except Exception:
                pass
            self._ov = None
            self._canvas = None
        for fl in self._flakes:
            w = fl.get("w")
            if w is not None:
                try:
                    if w.winfo_exists():
                        w.destroy()
                except Exception:
                    pass
        self._flakes.clear()
