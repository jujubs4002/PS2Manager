from __future__ import annotations

import math
import random
import tkinter as tk

from scripts.core_backend import cfg

try:
    from scripts.platform_profile import SNOW_PARTICLE_COUNT as _DEFAULT_SNOW_COUNT
except Exception:
    _DEFAULT_SNOW_COUNT = 20


class ChristmasSnowController:
    """
    Lightweight pure-Unix falling-snowflakes engine for Christmas Mode ("Modo Natal").
    Uses tiny non-intrusive snow particles with zero Windows API dependencies.
    """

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

    def sync(self):
        want = cfg.is_christmas_mode() and not cfg.is_potato()
        if want and not self._running:
            self.start()
        elif not want and self._running:
            self.stop()
        elif want and self._running:
            self._rebind_colors()

    def set_paused(self, paused: bool):
        self._paused = bool(paused)
        if self._paused:
            self._hide_visuals()

    def _hide_visuals(self):
        for fl in self._flakes:
            w = fl.get("w")
            if w is not None:
                try:
                    if w.winfo_exists():
                        w.place_forget()
                except Exception:
                    pass

    def _palette(self) -> tuple[str, ...]:
        is_light = (cfg.data.get("theme") == "Light") and not cfg.is_christmas_mode()
        return self.LIGHT_COLORS if is_light else self.DARK_COLORS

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

        w_win = max(920, self.app.winfo_width() or 1080)
        h_win = max(620, self.app.winfo_height() or 720)
        colors = self._palette()
        n = max(12, min(int(count), 22))
        for i in range(n):
            sz = random.choice((3, 4, 5))
            dot = tk.Frame(self.app, width=sz, height=sz, bg=random.choice(colors), bd=0, highlightthickness=0)
            fx = random.uniform(8, max(24, w_win - 16))
            fy = random.uniform(-h_win * 0.4, h_win * 0.3) if i < n // 2 else random.uniform(-140, -10)
            self._flakes.append({
                "w": dot,
                "x": fx,
                "y": fy,
                "vy": random.uniform(1.5, 3.2),
                "amp": random.uniform(0.3, 0.95),
                "freq": random.uniform(0.03, 0.07),
                "phase": random.uniform(0.0, math.tau),
            })
        self._schedule_next()

    def _rebind_colors(self):
        colors = self._palette()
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
        self._job = self.app.after(55, self._step)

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
                if self._paused or self.app.state() in ("iconic", "withdrawn"):
                    self._hide_visuals()
                    self._schedule_next()
                    return
                for ov_attr in ("_block_overlay", "_patch_overlay", "_news_overlay", "_studio_cmd_palette"):
                    ov = getattr(self.app, ov_attr, None)
                    if ov is not None and ov.winfo_exists():
                        self._hide_visuals()
                        self._schedule_next()
                        return
            except Exception:
                pass

            w_win = max(400, self.app.winfo_width() or 1080)
            h_win = max(300, self.app.winfo_height() or 720)
            self._tick_n += 1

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
        finally:
            self._in_step = False

    def stop(self):
        self._running = False
        if self._job is not None:
            try:
                if self.app and self.app.winfo_exists():
                    self.app.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        for fl in self._flakes:
            w = fl.get("w")
            if w is not None:
                try:
                    if w.winfo_exists():
                        w.destroy()
                except Exception:
                    pass
        self._flakes.clear()
