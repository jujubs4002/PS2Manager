from __future__ import annotations

import os
import tkinter as tk
import customtkinter as ctk

from scripts.core_backend import (
    APP_VERSION, cfg, format_size, freeze_redraw, safe_widget_call,
    sound_fx, sync_ctk_layout, sys_logger, t
)
from scripts.tool_workers import UsbDetector
from scripts.ui_pages import (
    ArchiveInstallPage, ArtScraperV2Page, IsoPatcherV2Page,
    IsoStudioPage, MemoryCardPage, OplConfigPage, PageHeader,
    PopStarterPage, UsbOptimizerPage
)
from scripts.ui_modals import (
    AppsManagerPage, CheatManagerPage, DvdBurnerPage, EmulatorTestPage
)
from scripts.iso_browser import IsoDownloadBrowserPage
from scripts.telemetry import telemetry


class _V4LazyPageMap(dict):
    def __init__(self, factories: dict, aliases: dict = None):
        super().__init__()
        self._factories = dict(factories)
        self._aliases = dict(aliases or {})

    def _resolve_key(self, key):
        return self._aliases.get(key, key)

    def __contains__(self, key):
        rk = self._resolve_key(key)
        return super().__contains__(rk) or (rk in self._factories)

    def __getitem__(self, key):
        rk = self._resolve_key(key)
        if not super().__contains__(rk):
            if rk not in self._factories:
                raise KeyError(key)
            super().__setitem__(rk, self._factories[rk]())
        return super().__getitem__(rk)

    def get(self, key, default=None):
        rk = self._resolve_key(key)
        if rk in self._factories or super().__contains__(rk):
            return self[rk]
        return default

    def instantiated(self):
        return list(super().values())


def _draw_ps2_emblem(parent, bg_hex: str, accent_hex: str, highlight_hex: str):
    """
    Minimal geometric hardware mark inspired by the PlayStation 2 console vents.
    Pure native vector lines on a 20x18 Canvas — zero emojis, zero generic pills.
    """
    cv = tk.Canvas(parent, width=20, height=18, bg=bg_hex, bd=0, highlightthickness=0)
    cv.create_rectangle(1, 2, 18, 4, fill=highlight_hex, outline="")
    cv.create_rectangle(1, 6, 14, 8, fill=accent_hex, outline="")
    cv.create_rectangle(1, 10, 18, 12, fill=accent_hex, outline="")
    cv.create_rectangle(1, 14, 10, 16, fill=highlight_hex, outline="")
    return cv


class V4DashboardPage(ctk.CTkFrame):
    """
    Handcrafted native desktop Overview inspired by PCSX2 Qt / Playnite / OPL Manager:
    - Single hairline-separated 4-column telemetry summary bar.
    - Asymmetric 2-column workspace: Connected OPL Storage Monitor (left 64%)
      + Direct Workstation Actions panel (right 36%).
    """

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        PageHeader(self, t("tab_dash"), "", badge_text=APP_VERSION.lower()).grid(
            row=0, column=0, sticky="ew", pady=(0, 12)
        )

        # Unified hairline telemetry strip
        strip = ctk.CTkFrame(
            self,
            fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(),
            border_color=cfg.get_color("border"),
        )
        strip.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        strip.grid_columnconfigure((0, 2, 4, 6), weight=1)

        def _metric_cell(col, title, init_val, val_color):
            cell = ctk.CTkFrame(strip, fg_color="transparent")
            cell.grid(row=0, column=col, sticky="nsew", padx=16, pady=11)
            ctk.CTkLabel(
                cell, text=title, font=("Segoe UI", 9.5),
                text_color=cfg.get_color("text_muted"), anchor="w"
            ).pack(anchor="w")
            lbl = ctk.CTkLabel(
                cell, text=init_val, font=("Consolas", 17, "bold"),
                text_color=val_color, anchor="w"
            )
            lbl.pack(anchor="w", pady=(3, 0))
            return lbl

        def _vsep(col):
            ctk.CTkFrame(strip, width=1, fg_color=cfg.get_color("border"), corner_radius=0).grid(
                row=0, column=col, sticky="ns", pady=9
            )

        self.card_games = _metric_cell(0, t("dash_games"), "0", cfg.get_color("text_main"))
        _vsep(1)
        self.card_usb = _metric_cell(2, t("dash_usb"), "0", cfg.get_color("success"))
        _vsep(3)
        self.card_size = _metric_cell(4, t("dash_size"), "0 B", cfg.get_color("text_main"))
        _vsep(5)
        self.card_console = _metric_cell(
            6, t("dash_console"),
            f"{cfg.data.get('ps2_model', 'SCPH-9000x')}",
            cfg.get_color("highlight"),
        )

        # Asymmetric 2-column desktop workspace
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=2, column=0, sticky="nsew")
        body.grid_columnconfigure(0, weight=13)
        body.grid_columnconfigure(1, weight=7)
        body.grid_rowconfigure(0, weight=1)

        # LEFT PANEL: Connected OPL Storage Drives
        left_panel = ctk.CTkFrame(
            body,
            fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(),
            border_color=cfg.get_color("border"),
        )
        left_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left_panel.grid_columnconfigure(0, weight=1)
        left_panel.grid_rowconfigure(2, weight=1)

        lhdr = ctk.CTkFrame(left_panel, fg_color="transparent")
        lhdr.grid(row=0, column=0, sticky="ew", padx=14, pady=(11, 8))
        ctk.CTkLabel(
            lhdr, text=t("dash_storage"), font=("Segoe UI Semibold", 11),
            text_color=cfg.get_color("text_main")
        ).pack(side="left")
        ctk.CTkButton(
            lhdr, text=t("btn_refresh"), width=76, height=24,
            font=("Segoe UI", 10),
            fg_color=cfg.get_color("bg_main"),
            hover_color=cfg.get_hover("card_hover", "bg_main"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_muted"),
            corner_radius=cfg.get_radius("button"),
            command=self._force_refresh_drives,
        ).pack(side="right")

        ctk.CTkFrame(left_panel, height=1, fg_color=cfg.get_color("border"), corner_radius=0).grid(
            row=1, column=0, sticky="ew"
        )

        self.usb_panel = ctk.CTkScrollableFrame(
            left_panel,
            fg_color="transparent",
            corner_radius=0,
        )
        self.usb_panel.grid(row=2, column=0, sticky="nsew", padx=8, pady=8)

        # RIGHT PANEL: Direct Workstation Actions
        right_panel = ctk.CTkFrame(
            body,
            fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(),
            border_color=cfg.get_color("border"),
        )
        right_panel.grid(row=0, column=1, sticky="nsew", padx=(4, 0))
        right_panel.grid_columnconfigure(0, weight=1)

        rhdr = ctk.CTkFrame(right_panel, fg_color="transparent")
        rhdr.pack(fill="x", padx=14, pady=(11, 8))
        ctk.CTkLabel(
            rhdr, text=t("dash_quick"), font=("Segoe UI Semibold", 11),
            text_color=cfg.get_color("text_main")
        ).pack(side="left")
        ctk.CTkFrame(right_panel, height=1, fg_color=cfg.get_color("border"), corner_radius=0).pack(fill="x")

        actions_wrap = ctk.CTkFrame(right_panel, fg_color="transparent")
        actions_wrap.pack(fill="both", expand=True, padx=12, pady=10)

        shortcuts = [
            (t("tab_archive_inst"), ".ZIP  .7Z  .RAR  ->  USB / HD", "archive_install", True),
            (t("tab_install"), t("hint_install_short"), "install", False),
            (t("tab_lib"), t("hint_lib_short"), "games", False),
            (t("tab_usb"), t("hint_usb_short"), "usb_defrag", False),
            (t("tab_opl_cfg"), t("hint_opl_short"), "opl_cfg", False),
            (t("tab_mc"), t("hint_mc_short"), "mc", False),
        ]

        for title_s, hint_s, key_s, is_primary in shortcuts:
            item = ctk.CTkFrame(
                actions_wrap,
                fg_color=cfg.get_color("accent") if is_primary else cfg.get_color("bg_main"),
                corner_radius=cfg.get_radius("button"),
                border_width=0 if is_primary else cfg.get_border_width(),
                border_color=cfg.get_color("border"),
                cursor="hand2",
            )
            item.pack(fill="x", pady=(0, 6))

            inner = ctk.CTkFrame(item, fg_color="transparent")
            inner.pack(fill="x", padx=12, pady=8)

            l1 = ctk.CTkLabel(
                inner, text=title_s, font=("Segoe UI Semibold", 11.5),
                text_color="#FFFFFF" if is_primary else cfg.get_color("text_main"),
                anchor="w"
            )
            l1.pack(fill="x")
            l2 = ctk.CTkLabel(
                inner, text=hint_s, font=("Consolas", 9.5),
                text_color="#DCE9FF" if is_primary else cfg.get_color("text_muted"),
                anchor="w"
            )
            l2.pack(fill="x", pady=(1, 0))

            base_bg = cfg.get_color("accent") if is_primary else cfg.get_color("bg_main")
            hov_bg = cfg.get_hover("accent_hover", "accent") if is_primary else cfg.get_hover("card_hover", "bg_main")

            def _bind_tile(w_root, k_target, bg0, bg1):
                state = [False]
                def _inside(ev):
                    try:
                        rx, ry = w_root.winfo_rootx(), w_root.winfo_rooty()
                        return (rx <= ev.x_root < rx + w_root.winfo_width()) and (ry <= ev.y_root < ry + w_root.winfo_height())
                    except Exception:
                        return False
                def _on_in(_e):
                    if not cfg.is_potato() and not state[0]:
                        state[0] = True
                        w_root.configure(fg_color=bg1)
                def _on_out(ev):
                    if not cfg.is_potato() and state[0] and not _inside(ev):
                        state[0] = False
                        w_root.configure(fg_color=bg0)
                def _on_clk(_e):
                    sound_fx.play_click()
                    self._jump(k_target)
                for w in (w_root, inner, l1, l2):
                    w.bind("<Enter>", _on_in)
                    w.bind("<Leave>", _on_out)
                    w.bind("<Button-1>", _on_clk)

            _bind_tile(item, key_s, base_bg, hov_bg)

        self._last_drives_sig = None
        self._last_stats_sig = None

    def _force_refresh_drives(self):
        sound_fx.play_click()
        UsbDetector.get_removable_drives(force=True)
        self._last_drives_sig = None
        self.refresh()

    def _jump(self, key):
        if key == "usb_defrag":
            self.app.show("usb")
            if "usb" in self.app.pages:
                self.app.pages["usb"].switch_to_defrag()
        else:
            self.app.show(key)

    def refresh(self):
        games = self.app.library.games
        drives = UsbDetector.get_removable_drives(force=False)
        total_b = sum(g.get("size_bytes", 0) for g in games)
        console_txt = f"{cfg.data.get('ps2_model', 'PS2')}"
        stats_sig = (len(games), len(drives), total_b, console_txt)
        if stats_sig != self._last_stats_sig:
            self._last_stats_sig = stats_sig
            self.card_games.configure(text=str(len(games)))
            self.card_usb.configure(text=str(len(drives)))
            self.card_size.configure(text=format_size(total_b))
            self.card_console.configure(text=console_txt)
        if hasattr(self.app, "_update_sidebar_status"):
            self.app._update_sidebar_status(len(drives))

        drives_sig = tuple(
            (d["mountpoint"], d["fstype"], d["used_str"], d["total_str"], d["percent"])
            for d in drives
        )
        if drives_sig == self._last_drives_sig:
            return
        self._last_drives_sig = drives_sig

        with freeze_redraw(self.app):
            for w in self.usb_panel.winfo_children():
                w.destroy()
            if not drives:
                empty = ctk.CTkFrame(self.usb_panel, fg_color="transparent")
                empty.pack(fill="x", pady=36, padx=16)
                ctk.CTkLabel(
                    empty, text=t("dash_no_usb"),
                    font=("Segoe UI", 11.5), text_color=cfg.get_color("text_muted"),
                    wraplength=360, justify="center"
                ).pack(pady=(0, 12))
                ctk.CTkButton(
                    empty, text=t("tab_archive_inst"), height=32, width=190,
                    font=("Segoe UI Semibold", 11),
                    fg_color=cfg.get_color("chip_bg"),
                    hover_color=cfg.get_hover("card_hover", "chip_bg"),
                    border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
                    text_color=cfg.get_color("text_main"),
                    corner_radius=cfg.get_radius("button"),
                    command=lambda: self._jump("archive_install")
                ).pack()
                sync_ctk_layout(self.usb_panel, reset_scroll=True)
                return

            for d in drives:
                pct = float(d.get("percent", 0) or 0)
                bar_col = (
                    cfg.get_color("danger") if pct >= 90
                    else (cfg.get_color("warning") if pct >= 78 else cfg.get_color("accent"))
                )
                row = ctk.CTkFrame(
                    self.usb_panel, fg_color=cfg.get_color("bg_main"),
                    corner_radius=cfg.get_radius("chip"),
                    border_width=cfg.get_border_width(),
                    border_color=cfg.get_color("border"),
                )
                row.pack(fill="x", padx=2, pady=(0, 6))

                top = ctk.CTkFrame(row, fg_color="transparent")
                top.pack(fill="x", padx=12, pady=(9, 5))

                drv_tag = ctk.CTkFrame(
                    top, fg_color=cfg.get_color("card_base"),
                    corner_radius=3, border_width=cfg.get_border_width(),
                    border_color=cfg.get_color("border")
                )
                drv_tag.pack(side="left", padx=(0, 8))
                ctk.CTkLabel(
                    drv_tag, text=d["mountpoint"], font=("Consolas", 11, "bold"),
                    text_color=cfg.get_color("text_main")
                ).pack(padx=7, pady=1)

                ctk.CTkLabel(
                    top, text=d["fstype"], font=("Consolas", 10, "bold"),
                    text_color=cfg.get_color("highlight")
                ).pack(side="left")

                ctk.CTkButton(
                    top, text=t("tab_usb"), width=98, height=22,
                    font=("Segoe UI", 10),
                    fg_color=cfg.get_color("card_base"),
                    hover_color=cfg.get_hover("card_hover", "card_base"),
                    border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
                    text_color=cfg.get_color("text_muted"),
                    corner_radius=3,
                    command=lambda: self._jump("usb_defrag")
                ).pack(side="right", padx=(8, 0))

                ctk.CTkLabel(
                    top, text=f"{d['used_str']} / {d['total_str']}  ({d['free_str']} {t('free_word')})",
                    font=("Consolas", 10), text_color=cfg.get_color("text_muted")
                ).pack(side="right")

                pb = ctk.CTkProgressBar(row, height=4, progress_color=bar_col)
                pb.pack(fill="x", padx=12, pady=(0, 9))
                pb.set(min(1.0, pct / 100.0))
            sync_ctk_layout(self.usb_panel, reset_scroll=True)


def build_v4_main_ui_inner(app, old_cur_key, main_classes: dict):
    """
    Handcrafted V4 native desktop shell shared by both ps2manager.py (source)
    and already-compiled PS2Manager.exe via live_patch.
    """
    if hasattr(app, "pages"):
        existing = (
            app.pages.instantiated()
            if hasattr(app.pages, "instantiated")
            else list(set(app.pages.values()))
        )
        for p in existing:
            try:
                p.destroy()
            except Exception:
                pass
    if hasattr(app, "setup_frame") and app.setup_frame:
        app.setup_frame.destroy()
        app.setup_frame = None
    for attr in (
        "_studio_cobalt_line",
        "_studio_topbar",
        "_studio_top_sep",
        "_studio_mid",
        "_studio_bot_sep",
        "_studio_statusbar",
        "_studio_cmd_palette",
        "_right_pane",
        "_hiatus_banner",
        "sb",
        "_sb_sep",
        "content",
    ):
        w = getattr(app, attr, None)
        if w is not None:
            try:
                if w.winfo_exists():
                    w.destroy()
            except Exception:
                pass
            setattr(app, attr, None)

    app._studio_beta_active = False
    sound_fx.sync_from_config()
    app.configure(fg_color=cfg.get_color("bg_main"))
    if hasattr(app, "apply_window_effects"):
        app.apply_window_effects(live_alpha_only=False)

    for r_idx in range(6):
        app.grid_rowconfigure(r_idx, weight=0)
    for c_idx in range(4):
        app.grid_columnconfigure(c_idx, weight=0)
    app.grid_rowconfigure(0, weight=1)
    app.grid_columnconfigure(0, weight=0)
    app.grid_columnconfigure(1, weight=0)
    app.grid_columnconfigure(2, weight=1)

    app.sb = ctk.CTkFrame(
        app, width=228, corner_radius=0,
        fg_color=cfg.get_color("bg_sidebar"),
        border_width=0,
    )
    app.sb.grid(row=0, column=0, sticky="nsew")
    app.sb.grid_propagate(False)
    app.sb.grid_columnconfigure(0, weight=1)
    app.sb.grid_rowconfigure(2, weight=1)

    # Crisp 1px matte hardware seam separating sidebar and workspace
    app._sb_sep = ctk.CTkFrame(app, width=1, corner_radius=0, fg_color=cfg.get_color("border"))
    app._sb_sep.grid(row=0, column=1, sticky="ns")

    app.content = ctk.CTkFrame(app, fg_color="transparent")
    app.content.grid(row=0, column=2, sticky="nsew", padx=22, pady=16)
    app.content.grid_rowconfigure(0, weight=1)
    app.content.grid_columnconfigure(0, weight=1)

    app.btns = {}
    app._nav_indicators = {}
    app.nav_main = []
    app.nav_more = []
    app.cur = None
    app.cur_key = None

    # Bespoke hardware-inspired sidebar header
    brand = ctk.CTkFrame(app.sb, fg_color="transparent")
    brand.grid(row=0, column=0, pady=(14, 11), padx=14, sticky="ew")
    emblem = _draw_ps2_emblem(
        brand, cfg.get_color("bg_sidebar"),
        cfg.get_color("accent"), cfg.get_color("highlight")
    )
    emblem.pack(side="left", padx=(0, 9), pady=(1, 0))
    ctk.CTkLabel(
        brand, text="PS2Manager", font=("Segoe UI Semibold", 14.5),
        text_color=cfg.get_color("text_main")
    ).pack(side="left")
    ver_chip = ctk.CTkFrame(
        brand, fg_color=cfg.get_color("card_base"),
        corner_radius=3, border_width=cfg.get_border_width(),
        border_color=cfg.get_color("border")
    )
    ver_chip.pack(side="right")
    ctk.CTkLabel(
        ver_chip, text=APP_VERSION.lower(), font=("Consolas", 9.5),
        text_color=cfg.get_color("text_muted")
    ).pack(padx=5, pady=1)

    ctk.CTkFrame(app.sb, height=1, fg_color=cfg.get_color("border"), corner_radius=0).grid(
        row=1, column=0, sticky="ew", padx=12, pady=(0, 6)
    )

    # Scrollable grouped navigation (every tool visible cleanly in 1 click)
    nav_scroll = ctk.CTkScrollableFrame(
        app.sb,
        fg_color="transparent",
        scrollbar_button_color=cfg.get_color("border"),
        scrollbar_button_hover_color=cfg.get_color("card_hover"),
    )
    nav_scroll.grid(row=2, column=0, sticky="nsew", padx=4, pady=(0, 4))
    nav_scroll.grid_columnconfigure(0, weight=1)
    app._nav_scroll = nav_scroll

    groups = [
        (t("nav_sec_main"), [
            ("dash", t("tab_dash")),
            ("games", t("tab_lib")),
            ("iso_dl", t("tab_iso_dl")),
        ]),
        (t("nav_sec_install"), [
            ("install", t("tab_install")),
            ("archive_install", t("tab_archive_inst")),
            ("usb", t("tab_usb")),
        ]),
        (t("nav_sec_media"), [
            ("opl_cfg", t("tab_opl_cfg")),
            ("art", t("tab_art")),
            ("mc", t("tab_mc")),
            ("cheats", t("tab_cht")),
            ("apps", t("tab_apps")),
        ]),
        (t("nav_sec_disk"), [
            ("test", t("tab_emu")),
            ("iso", t("tab_iso")),
            ("patcher", t("tab_patcher")),
            ("pops", t("tab_pops")),
            ("burn", t("tab_burn")),
            ("rip_disc", t("tab_rip")),
            ("disk_ops", t("tab_mig")),
            ("apa", t("apa_title")),
        ]),
    ]

    for g_idx, (sec_label, items) in enumerate(groups):
        ctk.CTkLabel(
            nav_scroll, text=sec_label, font=("Segoe UI Semibold", 9),
            text_color=cfg.get_color("text_muted"), anchor="w"
        ).pack(fill="x", padx=11, pady=(11 if g_idx > 0 else 2, 3))

        for k, txt in items:
            row_f = ctk.CTkFrame(nav_scroll, fg_color="transparent", corner_radius=0)
            row_f.pack(fill="x", padx=4, pady=1)
            ind = ctk.CTkFrame(row_f, width=3, height=18, fg_color="transparent", corner_radius=1)
            ind.pack(side="left", padx=(0, 5))
            b = ctk.CTkButton(
                row_f, text=f" {txt}", font=("Segoe UI", 11.5),
                fg_color="transparent", text_color=cfg.get_color("text_muted"),
                anchor="w", height=29, corner_radius=cfg.get_radius("button"),
                hover_color=cfg.get_hover("card_base", "bg_sidebar"),
                command=lambda key=k: app.show(key),
            )
            b.pack(side="left", fill="x", expand=True)
            app.btns[k] = b
            app._nav_indicators[k] = ind
            app.nav_main.append(k)

    # Bottom Console & USB LED Status Rail + Settings button
    ctk.CTkFrame(app.sb, height=1, fg_color=cfg.get_color("border"), corner_radius=0).grid(
        row=3, column=0, sticky="ew", padx=12, pady=(4, 7)
    )

    hw_box = ctk.CTkFrame(
        app.sb, fg_color=cfg.get_color("card_base"),
        corner_radius=cfg.get_radius("button"),
        border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
    )
    hw_box.grid(row=4, column=0, padx=10, pady=(0, 7), sticky="ew")

    ps2_lbl = f"PS2 {cfg.data.get('ps2_type', 'SLIM')}  {cfg.data.get('ps2_model', 'SCPH-9000x')}"
    ctk.CTkLabel(
        hw_box, text=ps2_lbl, font=("Consolas", 9.5, "bold"),
        text_color=cfg.get_color("text_main"), anchor="w"
    ).pack(fill="x", padx=10, pady=(6, 2))

    usb_row = ctk.CTkFrame(hw_box, fg_color="transparent")
    usb_row.pack(fill="x", padx=10, pady=(0, 6))
    led_cv = tk.Canvas(usb_row, width=9, height=9, bg=cfg.get_color("card_base"), bd=0, highlightthickness=0)
    led_dot = led_cv.create_oval(1, 1, 8, 8, fill=cfg.get_color("border"), outline="")
    led_cv.pack(side="left", padx=(0, 6), pady=(1, 0))
    app._sb_usb_led = (led_cv, led_dot)

    app._sb_usb_lbl = ctk.CTkLabel(
        usb_row, text=t("usb_none_short"), font=("Consolas", 9.5),
        text_color=cfg.get_color("text_muted"), anchor="w"
    )
    app._sb_usb_lbl.pack(side="left", fill="x", expand=True)

    if cfg.is_potato():
        ctk.CTkLabel(
            hw_box, text=t("set_potato_badge"), font=("Consolas", 8.5, "bold"),
            text_color=cfg.get_color("warning"), anchor="w"
        ).pack(fill="x", padx=10, pady=(0, 5))

    set_row = ctk.CTkFrame(app.sb, fg_color="transparent")
    set_row.grid(row=5, column=0, padx=8, pady=(0, 10), sticky="ew")
    set_ind = ctk.CTkFrame(set_row, width=3, height=18, fg_color="transparent", corner_radius=1)
    set_ind.pack(side="left", padx=(0, 5))
    app.btns["settings"] = ctk.CTkButton(
        set_row, text=f" {t('tab_set')}", font=("Segoe UI Semibold", 11.5),
        fg_color="transparent", text_color=cfg.get_color("text_muted"),
        anchor="w", height=31, corner_radius=cfg.get_radius("button"),
        hover_color=cfg.get_hover("card_base", "bg_sidebar"),
        command=lambda: app.show("settings"),
    )
    app.btns["settings"].pack(side="left", fill="x", expand=True)
    app._nav_indicators["settings"] = set_ind

    games_cls = main_classes["GamesPage"]
    install_cls = main_classes["UnifiedInstallPage"]
    settings_cls = main_classes["SettingsPage"]

    app.pages = _V4LazyPageMap(
        {
            "dash": lambda: V4DashboardPage(app.content, app),
            "games": lambda: games_cls(app.content, app),
            "iso_dl": lambda: IsoDownloadBrowserPage(app.content, app),
            "install": lambda: install_cls(app.content, app),
            "archive_install": lambda: ArchiveInstallPage(app.content, app),
            "usb": lambda: UsbOptimizerPage(app.content, app),
            "opl_cfg": lambda: OplConfigPage(app.content, app),
            "art": lambda: ArtScraperV2Page(app.content, app),
            "mc": lambda: MemoryCardPage(app.content, app),
            "test": lambda: EmulatorTestPage(app.content, app),
            "iso": lambda: IsoStudioPage(app.content, app),
            "patcher": lambda: IsoPatcherV2Page(app.content, app),
            "pops": lambda: PopStarterPage(app.content, app),
            "burn": lambda: DvdBurnerPage(app.content, app),
            "rip_disc": app._build_optical_disc_page,
            "disk_ops": app._build_disk_ops_page,
            "cheats": lambda: CheatManagerPage(app.content, app),
            "apps": lambda: AppsManagerPage(app.content, app),
            "apa": app._build_apa_page,
            "settings": lambda: settings_cls(app.content, app),
        },
        aliases={"single_install": "install"},
    )

    target_init = old_cur_key if old_cur_key in app.pages else "dash"
    app.show(target_init, play_snd=False)


def v4_show_tab(app, k, play_snd=True):
    nav_key = "install" if k == "single_install" else k
    if nav_key not in app.pages:
        return

    if app.cur_key and app.cur_key != nav_key:
        app._tab_grace_set.discard(app.cur_key)

    want_maint = app._should_show_maintenance(nav_key)
    if not want_maint:
        target_page = app.pages.get(nav_key)
        if not target_page:
            return
        if app.cur == target_page and not app._showing_maint:
            return
    else:
        target_page = None
        if app.cur_key == nav_key and app._showing_maint:
            return

    if play_snd:
        sound_fx.play_tab()

    if getattr(app, "_anim_job", None):
        try:
            app.after_cancel(app._anim_job)
        except Exception:
            pass
        app._anim_job = None

    if hasattr(app, "_sync_library_async"):
        app._sync_library_async()

    prev_key = getattr(app, "_active_nav_key", None)
    indicators = getattr(app, "_nav_indicators", {})
    if prev_key and prev_key != nav_key and prev_key in app.btns:
        app.btns[prev_key].configure(
            fg_color="transparent",
            text_color=cfg.get_color("text_muted"),
            font=("Segoe UI", 11.5),
        )
        if prev_key in indicators:
            indicators[prev_key].configure(fg_color="transparent")
    if nav_key in app.btns:
        app.btns[nav_key].configure(
            fg_color=cfg.get_color("chip_bg"),
            text_color=cfg.get_color("text_main"),
            font=("Segoe UI Semibold", 11.5),
        )
        if nav_key in indicators:
            indicators[nav_key].configure(fg_color=cfg.get_color("accent"))
    app._active_nav_key = nav_key

    old_page = app.cur
    is_webview_transition = isinstance(old_page, IsoDownloadBrowserPage) or isinstance(target_page, IsoDownloadBrowserPage)
    if isinstance(old_page, IsoDownloadBrowserPage):
        old_page._sync_browser_visibility(False)

    app.cur_key = nav_key
    sys_logger.set_active_tab(nav_key)
    telemetry.on_tab_change(nav_key)

    if want_maint:
        with freeze_redraw(app):
            if old_page is not None:
                old_page.grid_remove()
                old_page.place_forget()
            app.cur = None
            app._showing_maint = True
            mv = app._ensure_maint_view()
            btn_txt = app.btns[nav_key].cget("text").strip() if nav_key in app.btns else nav_key
            mv.set_tab_label(btn_txt)
            mv.grid(row=0, column=0, sticky="nsew")
            mv.lift()
            sync_ctk_layout(mv)
        return

    app._showing_maint = False
    app.cur = target_page

    snow_ctl = getattr(app, "_snow_ctrl", None)
    if snow_ctl is not None:
        snow_ctl.set_paused(isinstance(target_page, IsoDownloadBrowserPage))

    if is_webview_transition:
        if app._maint_view and app._maint_view.winfo_exists():
            app._maint_view.grid_remove()
            app._maint_view.place_forget()
        if old_page is not None and old_page is not target_page:
            old_page.grid_remove()
            old_page.place_forget()
        getattr(app.cur, "refresh", lambda: None)()
        app.cur.grid(row=0, column=0, sticky="nsew")
        sync_ctk_layout(app.cur)
        return

    with freeze_redraw(app):
        if old_page is not None and old_page is not target_page:
            old_page.grid_remove()
            old_page.place_forget()
        if app._maint_view and app._maint_view.winfo_exists():
            app._maint_view.grid_remove()
            app._maint_view.place_forget()
        getattr(app.cur, "refresh", lambda: None)()
        app.cur.grid(row=0, column=0, sticky="nsew")
        app.cur.lift()
        sync_ctk_layout(app.cur)


def v4_update_sidebar_status(app, usb_count: int):
    lbl = getattr(app, "_sb_usb_lbl", None)
    if lbl is not None and lbl.winfo_exists():
        col = cfg.get_color("success") if usb_count > 0 else cfg.get_color("text_muted")
        txt = t("usb_active_fmt").format(n=usb_count) if usb_count > 0 else t("usb_disconnected")
        safe_widget_call(lbl, "configure", text=txt, text_color=col)
    led = getattr(app, "_sb_usb_led", None)
    if led is not None:
        try:
            cv, dot_id = led
            if cv.winfo_exists():
                cv.itemconfig(dot_id, fill=cfg.get_color("success") if usb_count > 0 else cfg.get_color("border"))
        except Exception:
            pass
