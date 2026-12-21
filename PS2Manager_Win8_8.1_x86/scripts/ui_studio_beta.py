from __future__ import annotations

import tkinter as tk
import customtkinter as ctk

from scripts.core_backend import (
    APP_VERSION,
    LZ4_SUPPORT,
    cfg,
    format_size,
    freeze_redraw,
    safe_widget_call,
    sound_fx,
    sync_ctk_layout,
    sys_logger,
    t,
)
from scripts.tool_workers import ArchiveInstallWorker, UsbDetector
from scripts.ui_pages import (
    ArchiveInstallPage,
    ArtScraperV2Page,
    IsoPatcherV2Page,
    IsoStudioPage,
    MemoryCardPage,
    NotificationPopup,
    OplConfigPage,
    PopStarterPage,
    UsbOptimizerPage,
)
from scripts.ui_modals import (
    AppsManagerPage,
    CheatManagerPage,
    DvdBurnerPage,
    EmulatorTestPage,
)
from scripts.iso_browser import IsoDownloadBrowserPage
from scripts.telemetry import telemetry
from scripts.remote_control import get_patch_status_summary
from scripts.ui_v4_shell import _V4LazyPageMap
from scripts.ui_beta_menu import open_beta_options_modal
from scripts.ui_studio_pages import (
    StudioApaPage,
    StudioDashboardPage,
    StudioDiskOpsPage,
    StudioGamesPage,
    StudioInstallPage,
    StudioOpticalDiscPage,
    StudioSettingsPage,
    _detect_pcsx2_exe,
)


def _draw_ps2_studio_mark(parent, bg_hex: str, cobalt_hex: str, silver_hex: str):
    """Crisp geometric PlayStation 2 chassis vent mark rendered natively on Canvas."""
    cv = tk.Canvas(parent, width=22, height=18, bg=bg_hex, bd=0, highlightthickness=0)
    cv.create_rectangle(1, 1, 20, 3, fill=cobalt_hex, outline="")
    cv.create_rectangle(1, 6, 15, 8, fill=silver_hex, outline="")
    cv.create_rectangle(1, 11, 20, 13, fill=cobalt_hex, outline="")
    cv.create_rectangle(1, 16, 11, 17, fill=silver_hex, outline="")
    return cv


STUDIO_NAV_GROUPS = (
    ("nav_sec_main", (
        ("dash", "OV", "tab_dash"),
        ("games", "LB", "tab_lib"),
        ("iso_dl", "DL", "tab_iso_dl"),
    )),
    ("nav_sec_install", (
        ("install", "IS", "tab_install"),
        ("archive_install", "AR", "tab_archive_inst"),
        ("usb", "US", "tab_usb"),
    )),
    ("nav_sec_media", (
        ("opl_cfg", "CF", "tab_opl_cfg"),
        ("art", "AT", "tab_art"),
        ("mc", "MC", "tab_mc"),
        ("cheats", "CH", "tab_cht"),
        ("apps", "EL", "tab_apps"),
    )),
    ("nav_sec_disk", (
        ("test", "EM", "tab_emu"),
        ("iso", "ZS", "tab_iso"),
        ("patcher", "WS", "tab_patcher"),
        ("pops", "P1", "tab_pops"),
        ("burn", "DV", "tab_burn"),
        ("rip_disc", "RP", "tab_rip"),
        ("disk_ops", "CL", "tab_mig"),
        ("apa", "AP", "apa_title"),
    )),
)


class StudioCommandPalette(ctk.CTkFrame):
    """
    Native desktop Ctrl+K quick jump palette for PS2 Hardware Studio.
    Searches all 20 workstation tools, quick hardware actions, and every game in the library.
    """

    def __init__(self, app):
        super().__init__(
            app,
            fg_color=cfg.get_color("card_base"),
            corner_radius=4,
            border_width=1,
            border_color=cfg.get_color("accent"),
        )
        self.app = app
        self._items: list[dict] = []
        self._filtered: list[dict] = []
        self._sel_idx = 0
        self._row_widgets: list[ctk.CTkFrame] = []

        self._build_index()

        inp_row = ctk.CTkFrame(self, fg_color=cfg.get_color("bg_sidebar"), corner_radius=0)
        inp_row.pack(fill="x")
        ctk.CTkLabel(
            inp_row, text="Search:", font=("Segoe UI Semibold", 10.5),
            text_color=cfg.get_color("text_muted"),
        ).pack(side="left", padx=(12, 6), pady=10)

        self.ent = ctk.CTkEntry(
            inp_row,
            placeholder_text=t("studio_cmd_placeholder"),
            fg_color="transparent",
            border_width=0,
            font=("Segoe UI", 12),
            text_color=cfg.get_color("text_main"),
            height=30,
        )
        self.ent.pack(side="left", fill="x", expand=True, padx=(0, 8), pady=6)
        self.ent.bind("<KeyRelease>", self._on_key)
        self.ent.bind("<Down>", self._move_down)
        self.ent.bind("<Up>", self._move_up)
        self.ent.bind("<Return>", self._execute_selected)
        self.ent.bind("<Escape>", lambda _e: self.close())

        ctk.CTkButton(
            inp_row, text="ESC", width=44, height=24, font=("Consolas", 9, "bold"),
            fg_color=cfg.get_color("card_base"), hover_color=cfg.get_hover("card_hover", "card_base"),
            border_width=1, border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_muted"), corner_radius=3,
            command=self.close,
        ).pack(side="right", padx=(0, 10))

        ctk.CTkFrame(self, height=1, fg_color=cfg.get_color("border"), corner_radius=0).pack(fill="x")

        self.list_frame = ctk.CTkScrollableFrame(self, fg_color="transparent", height=290, corner_radius=0)
        self.list_frame.pack(fill="both", expand=True, padx=6, pady=6)

        self.place(relx=0.5, rely=0.11, anchor="n", relwidth=0.56)
        self.lift()
        self._render_results("")
        self.after(20, lambda: self.ent.focus_set() if self.winfo_exists() else None)

    def _build_index(self):
        self._items.clear()
        for _sec_k, entries in STUDIO_NAV_GROUPS:
            for nav_k, code, title_k in entries:
                self._items.append({
                    "kind": "ABA",
                    "code": code,
                    "title": t(title_k),
                    "sub": nav_k,
                    "action": lambda k=nav_k: self.app.show(k),
                })
        self._items.append({
            "kind": "ABA",
            "code": "ST",
            "title": t("tab_set"),
            "sub": "settings",
            "action": lambda: self.app.show("settings"),
        })
        self._items.append({
            "kind": "ACT",
            "code": "BT",
            "title": t("beta_title"),
            "sub": "beta options / interface",
            "action": lambda: open_beta_options_modal(self.app),
        })
        self._items.append({
            "kind": "ACT",
            "code": "RF",
            "title": t("studio_cmd_refresh"),
            "sub": "refresh usb drives",
            "action": lambda: (
                UsbDetector.get_removable_drives(force=True),
                self.app.library.sync_drives(force=True),
                self.app.refresh_all(),
                NotificationPopup(self.app, t("studio_refreshed"), "info"),
            ),
        })
        self._items.append({
            "kind": "ACT",
            "code": "LG",
            "title": t("set_log"),
            "sub": "export diagnostic log",
            "action": lambda: (
                sys_logger.export(),
                NotificationPopup(self.app, t("studio_log_exported"), "success"),
            ),
        })

        for g in self.app.library.games[:120]:
            gp = g.get("path", "")
            gid = g.get("id", "N/A")
            gnm = g.get("name") or "Unknown"
            gsz = g.get("size_str", "")
            self._items.append({
                "kind": "JOGO",
                "code": g.get("format", "ISO")[:3],
                "title": gnm,
                "sub": f"{gid} · {gsz}",
                "action": lambda p=gp: self._jump_game(p),
            })

    def _jump_game(self, game_path: str):
        self.app.show("games")
        pg = self.app.pages.get("games")
        if pg is not None and hasattr(pg, "select_game_by_path"):
            pg.select_game_by_path(game_path)

    def _on_key(self, e):
        if e.keysym in ("Up", "Down", "Return", "Escape"):
            return
        self._render_results(self.ent.get().strip().lower())

    def _move_down(self, _e=None):
        if self._filtered:
            self._sel_idx = (self._sel_idx + 1) % len(self._filtered)
            self._highlight_sel()
        return "break"

    def _move_up(self, _e=None):
        if self._filtered:
            self._sel_idx = (self._sel_idx - 1) % len(self._filtered)
            self._highlight_sel()
        return "break"

    def _execute_selected(self, _e=None):
        if 0 <= self._sel_idx < len(self._filtered):
            item = self._filtered[self._sel_idx]
            self.close(play_snd=False)
            sound_fx.play_confirm()
            try:
                item["action"]()
            except Exception:
                pass
        return "break"

    def _highlight_sel(self):
        for idx, rw in enumerate(self._row_widgets):
            safe_widget_call(
                rw,
                "configure",
                fg_color=cfg.get_color("chip_bg") if idx == self._sel_idx else cfg.get_color("bg_main"),
                border_color=cfg.get_color("accent") if idx == self._sel_idx else cfg.get_color("border"),
            )

    def _render_results(self, q: str):
        if q:
            self._filtered = [
                it for it in self._items
                if q in it["title"].lower() or q in it["sub"].lower() or q in it["kind"].lower()
            ][:24]
        else:
            self._filtered = self._items[:18]
        self._sel_idx = 0
        self._row_widgets.clear()

        for w in self.list_frame.winfo_children():
            w.destroy()
        if not self._filtered:
            ctk.CTkLabel(
                self.list_frame, text=t("studio_cmd_empty"),
                font=("Segoe UI", 11), text_color=cfg.get_color("text_muted"),
            ).pack(pady=28)
            return

        for idx, item in enumerate(self._filtered):
            is_sel = (idx == 0)
            row = ctk.CTkFrame(
                self.list_frame,
                height=32,
                corner_radius=3,
                fg_color=cfg.get_color("chip_bg") if is_sel else cfg.get_color("bg_main"),
                border_width=1,
                border_color=cfg.get_color("accent") if is_sel else cfg.get_color("border"),
                cursor="hand2",
            )
            row.pack(fill="x", pady=2, padx=2)
            row.pack_propagate(False)

            tag = ctk.CTkLabel(
                row, text=item["code"], width=34, font=("Consolas", 9, "bold"),
                text_color=cfg.get_color("highlight"),
            )
            tag.pack(side="left", padx=(6, 6))

            lbl_t = ctk.CTkLabel(
                row, text=item["title"], font=("Segoe UI Semibold", 10.5),
                text_color=cfg.get_color("text_main"), anchor="w",
            )
            lbl_t.pack(side="left", fill="x", expand=True)

            lbl_s = ctk.CTkLabel(
                row, text=f"{item['kind']} · {item['sub']}", font=("Consolas", 9),
                text_color=cfg.get_color("text_muted"), anchor="e",
            )
            lbl_s.pack(side="right", padx=10)

            self._row_widgets.append(row)
            for wc in (row, tag, lbl_t, lbl_s):
                wc.bind("<Button-1>", lambda _e, i=idx: self._pick_index(i))

    def _pick_index(self, idx: int):
        self._sel_idx = idx
        self._execute_selected()

    def close(self, play_snd: bool = True):
        if play_snd:
            sound_fx.play_cancel()
        if getattr(self.app, "_studio_cmd_palette", None) is self:
            self.app._studio_cmd_palette = None
        try:
            self.destroy()
        except Exception:
            pass


def toggle_studio_command_palette(app):
    cur = getattr(app, "_studio_cmd_palette", None)
    if cur is not None:
        try:
            if cur.winfo_exists():
                cur.close(play_snd=True)
                return
        except Exception:
            pass
        app._studio_cmd_palette = None
    sound_fx.play_click()
    app._studio_cmd_palette = StudioCommandPalette(app)


def teardown_studio_chrome(app):
    """Destroys all Studio-only chrome widgets cleanly before rebuilding classic or Studio UI."""
    pal = getattr(app, "_studio_cmd_palette", None)
    if pal is not None:
        try:
            if pal.winfo_exists():
                pal.destroy()
        except Exception:
            pass
        app._studio_cmd_palette = None

    for attr in (
        "_studio_cobalt_line",
        "_studio_topbar",
        "_studio_top_sep",
        "_studio_mid",
        "_studio_bot_sep",
        "_studio_statusbar",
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


def build_studio_beta_shell(app, old_cur_key):
    """
    Completely rebuilt-from-scratch PS2 / Sony Hardware Studio workstation shell (Beta).
    Disabled by default — enabled via Settings -> Opções em Desenvolvimento (Beta).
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

    teardown_studio_chrome(app)
    sound_fx.sync_from_config()
    cfg.apply_theme()
    app.configure(fg_color=cfg.get_color("bg_main"))
    if hasattr(app, "apply_window_effects"):
        app.apply_window_effects(live_alpha_only=False)

    app._studio_beta_active = True
    compact = cfg.is_beta_compact()
    collapsed = bool(cfg.data.get("studio_rail_collapsed", False))
    show_hw_bar = cfg.beta_live_hw_rail()

    # Reset root grid cleanly for 5-row vertical stack:
    # row 0: 2px PS2 cobalt accent strip
    # row 1: 44px Top Hardware Command Bar
    # row 2: 1px hairline border
    # row 3: Main Body (Left Collapsible Rail + 1px seam + Workspace) [weight=1]
    # row 4: 1px hairline + 26px Bottom Hardware Status Bar (optional)
    for c_idx in range(4):
        app.grid_columnconfigure(c_idx, weight=0)
    for r_idx in range(6):
        app.grid_rowconfigure(r_idx, weight=0)
    app.grid_columnconfigure(0, weight=1)
    app.grid_rowconfigure(3, weight=1)

    # Row 0: clean 0-height spacer (kept for teardown attribute compatibility)
    app._studio_cobalt_line = None

    # Row 1: Top Command Bar
    topbar = ctk.CTkFrame(
        app, height=44, fg_color=cfg.get_color("bg_sidebar"), corner_radius=0
    )
    topbar.grid(row=1, column=0, sticky="ew")
    topbar.pack_propagate(False)
    app._studio_topbar = topbar

    # Left: Rail Toggle + Title
    tb_left = ctk.CTkFrame(topbar, fg_color="transparent")
    tb_left.pack(side="left", padx=(10, 8), fill="y")

    def _toggle_rail():
        sound_fx.play_click()
        cfg.data["studio_rail_collapsed"] = not bool(cfg.data.get("studio_rail_collapsed", False))
        cfg.save()
        app.after(10, app.refresh_all_ui)

    ctk.CTkButton(
        tb_left,
        text="»" if collapsed else "«",
        width=28,
        height=26,
        font=("Consolas", 12, "bold"),
        fg_color=cfg.get_color("card_base"),
        hover_color=cfg.get_hover("card_hover", "card_base"),
        border_width=1,
        border_color=cfg.get_color("border"),
        text_color=cfg.get_color("text_muted"),
        corner_radius=3,
        command=_toggle_rail,
    ).pack(side="left", padx=(0, 10), pady=9)

    ctk.CTkLabel(
        tb_left, text="PS2 Manager", font=("Segoe UI Semibold", 13.5),
        text_color=cfg.get_color("text_main"),
    ).pack(side="left")

    ctk.CTkLabel(
        tb_left, text=APP_VERSION,
        font=("Segoe UI", 10), text_color=cfg.get_color("text_muted"),
    ).pack(side="left", padx=(6, 0), pady=(2, 0))

    # Right: Live USB Status Chip + Console Tag + Quick Beta Button
    tb_right = ctk.CTkFrame(topbar, fg_color="transparent")
    tb_right.pack(side="right", padx=(8, 12), fill="y")

    ctk.CTkButton(
        tb_right,
        text="BETA",
        width=54,
        height=26,
        font=("Consolas", 9.5, "bold"),
        fg_color=cfg.get_color("card_base"),
        hover_color=cfg.get_hover("card_hover", "card_base"),
        border_width=1,
        border_color=cfg.get_color("accent"),
        text_color=cfg.get_color("highlight"),
        corner_radius=3,
        command=lambda: (sound_fx.play_click(), open_beta_options_modal(app)),
    ).pack(side="right", padx=(6, 0), pady=9)

    console_chip = ctk.CTkFrame(
        tb_right, fg_color=cfg.get_color("card_base"),
        corner_radius=3, border_width=1, border_color=cfg.get_color("border"),
    )
    console_chip.pack(side="right", padx=(6, 0), pady=9)
    ctk.CTkLabel(
        console_chip,
        text=f"{cfg.data.get('ps2_type', 'SLIM')} · {cfg.data.get('ps2_model', 'SCPH-9000x')}",
        font=("Consolas", 9),
        text_color=cfg.get_color("text_muted"),
    ).pack(padx=8, pady=3)

    usb_pill = ctk.CTkFrame(
        tb_right, fg_color=cfg.get_color("card_base"),
        corner_radius=3, border_width=1, border_color=cfg.get_color("border"),
        cursor="hand2",
    )
    usb_pill.pack(side="right", padx=(6, 0), pady=9)
    usb_led_cv = tk.Canvas(usb_pill, width=8, height=8, bg=cfg.get_color("card_base"), bd=0, highlightthickness=0)
    usb_led_id = usb_led_cv.create_oval(1, 1, 7, 7, fill=cfg.get_color("border"), outline="")
    usb_led_cv.pack(side="left", padx=(8, 5), pady=5)
    usb_pill_lbl = ctk.CTkLabel(
        usb_pill, text=t("usb_none_short"), font=("Consolas", 9.5),
        text_color=cfg.get_color("text_muted"),
    )
    usb_pill_lbl.pack(side="left", padx=(0, 8), pady=2)
    app._studio_usb_led = (usb_led_cv, usb_led_id)
    app._studio_usb_lbl = usb_pill_lbl
    for w_u in (usb_pill, usb_led_cv, usb_pill_lbl):
        w_u.bind("<Button-1>", lambda _e: app.show("usb"))

    # Center: Quick Command Bar (opens Ctrl+K palette)
    cmd_btn = ctk.CTkButton(
        topbar,
        text=f"  {t('studio_cmd_placeholder')}",
        height=28,
        font=("Segoe UI", 10),
        anchor="w",
        fg_color=cfg.get_color("bg_main"),
        hover_color=cfg.get_hover("card_hover", "bg_main"),
        border_width=1,
        border_color=cfg.get_color("border"),
        text_color=cfg.get_color("text_muted"),
        corner_radius=3,
        command=lambda: toggle_studio_command_palette(app),
    )
    cmd_btn.pack(side="left", fill="x", expand=True, padx=14, pady=8)

    # Row 2: Hairline border
    app._studio_top_sep = ctk.CTkFrame(app, height=1, fg_color=cfg.get_color("border"), corner_radius=0)
    app._studio_top_sep.grid(row=2, column=0, sticky="ew")

    # Row 3: Middle Container (Rail + Seam + Workspace)
    mid = ctk.CTkFrame(app, fg_color="transparent", corner_radius=0)
    mid.grid(row=3, column=0, sticky="nsew")
    mid.grid_rowconfigure(0, weight=1)
    mid.grid_columnconfigure(0, weight=0)
    mid.grid_columnconfigure(1, weight=0)
    mid.grid_columnconfigure(2, weight=1)
    app._studio_mid = mid

    rail_w = 56 if collapsed else (204 if compact else 218)
    app.sb = ctk.CTkFrame(
        mid, width=rail_w, corner_radius=0,
        fg_color=cfg.get_color("bg_sidebar"), border_width=0,
    )
    app.sb.grid(row=0, column=0, sticky="nsew")
    app.sb.grid_propagate(False)
    app.sb.grid_columnconfigure(0, weight=1)
    app.sb.grid_rowconfigure(0, weight=1)

    app._sb_sep = ctk.CTkFrame(mid, width=1, corner_radius=0, fg_color=cfg.get_color("border"))
    app._sb_sep.grid(row=0, column=1, sticky="ns")

    pad_x = 14 if compact else 18
    pad_y = 10 if compact else 14
    app.content = ctk.CTkFrame(mid, fg_color="transparent")
    app.content.grid(row=0, column=2, sticky="nsew", padx=pad_x, pady=pad_y)
    app.content.grid_rowconfigure(0, weight=1)
    app.content.grid_columnconfigure(0, weight=1)

    # Populate Collapsible Navigation Rail
    app.btns = {}
    app._nav_indicators = {}
    app._studio_nav_labels = {}
    app.nav_main = []
    app.nav_more = []
    app.cur = None
    app.cur_key = None

    nav_scroll = ctk.CTkScrollableFrame(
        app.sb,
        fg_color="transparent",
        scrollbar_button_color=cfg.get_color("border"),
        scrollbar_button_hover_color=cfg.get_color("card_hover"),
    )
    nav_scroll.grid(row=0, column=0, sticky="nsew", padx=2, pady=(6, 4))
    nav_scroll.grid_columnconfigure(0, weight=1)
    app._nav_scroll = nav_scroll

    btn_h = 26 if compact else 29

    def _add_nav_item(container, key: str, code: str, label_txt: str):
        app._studio_nav_labels[key] = label_txt
        row = ctk.CTkFrame(container, fg_color="transparent", corner_radius=0)
        row.pack(fill="x", padx=3, pady=1)

        ind = ctk.CTkFrame(row, width=2, height=18, fg_color="transparent", corner_radius=0)
        ind.pack(side="left", padx=(0, 4))

        display_txt = code if collapsed else f"  {label_txt}"
        b = ctk.CTkButton(
            row,
            text=display_txt,
            font=("Consolas", 9.5, "bold") if collapsed else ("Segoe UI", 11),
            fg_color="transparent",
            text_color=cfg.get_color("text_muted"),
            anchor="center" if collapsed else "w",
            height=btn_h,
            corner_radius=3,
            hover_color=cfg.get_hover("card_base", "bg_sidebar"),
            command=lambda k=key: app.show(k),
        )
        b.pack(side="left", fill="x", expand=True)
        app.btns[key] = b
        app._nav_indicators[key] = ind
        app.nav_main.append(key)

    for g_idx, (sec_k, items) in enumerate(STUDIO_NAV_GROUPS):
        if not collapsed:
            ctk.CTkLabel(
                nav_scroll,
                text=t(sec_k),
                font=("Consolas", 8.5, "bold"),
                text_color=cfg.get_color("text_muted"),
                anchor="w",
            ).pack(fill="x", padx=10, pady=(10 if g_idx > 0 else 2, 2))
        elif g_idx > 0:
            ctk.CTkFrame(nav_scroll, height=1, fg_color=cfg.get_color("border"), corner_radius=0).pack(
                fill="x", padx=8, pady=5
            )
        for nav_k, code, title_k in items:
            _add_nav_item(nav_scroll, nav_k, code, t(title_k))

    # Pinned Bottom Rail: Settings
    ctk.CTkFrame(app.sb, height=1, fg_color=cfg.get_color("border"), corner_radius=0).grid(
        row=1, column=0, sticky="ew", padx=8, pady=(4, 4)
    )
    bot_rail = ctk.CTkFrame(app.sb, fg_color="transparent")
    bot_rail.grid(row=2, column=0, sticky="ew", padx=2, pady=(0, 8))
    _add_nav_item(bot_rail, "settings", "ST", t("tab_set"))

    # Row 4 & 5: Optional Bottom Live Hardware & Engine Status Bar
    if show_hw_bar:
        app._studio_bot_sep = ctk.CTkFrame(app, height=1, fg_color=cfg.get_color("border"), corner_radius=0)
        app._studio_bot_sep.grid(row=4, column=0, sticky="ew")

        sbar = ctk.CTkFrame(app, height=26, fg_color=cfg.get_color("bg_sidebar"), corner_radius=0)
        sbar.grid(row=5, column=0, sticky="ew")
        sbar.pack_propagate(False)
        app._studio_statusbar = sbar

        app._studio_sb_left = ctk.CTkLabel(
            sbar, text=t("word_ready"), font=("Consolas", 9),
            text_color=cfg.get_color("text_muted"), anchor="w",
        )
        app._studio_sb_left.pack(side="left", padx=12)

        app._studio_sb_mid = ctk.CTkLabel(
            sbar, text="", font=("Consolas", 9),
            text_color=cfg.get_color("highlight"), anchor="center",
        )
        app._studio_sb_mid.pack(side="left", fill="x", expand=True)

        pst = get_patch_status_summary()
        pv = int(pst.get("current", 0) or 0)
        right_txt = f"PS2Manager {APP_VERSION} · Patch {pv}" if pv > 0 else f"PS2Manager {APP_VERSION}"
        app._studio_sb_right = ctk.CTkLabel(
            sbar, text=right_txt, font=("Segoe UI", 9.5),
            text_color=cfg.get_color("text_muted"), anchor="e",
        )
        app._studio_sb_right.pack(side="right", padx=12)
    else:
        app._studio_sb_left = None
        app._studio_sb_mid = None
        app._studio_sb_right = None

    # Build Lazy Page Map with all Studio-native rebuilt pages + seamless tool pages
    app.pages = _V4LazyPageMap(
        {
            "dash": lambda: StudioDashboardPage(app.content, app),
            "games": lambda: StudioGamesPage(app.content, app),
            "iso_dl": lambda: IsoDownloadBrowserPage(app.content, app),
            "install": lambda: StudioInstallPage(app.content, app),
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
            "rip_disc": lambda: StudioOpticalDiscPage(app.content, app),
            "disk_ops": lambda: StudioDiskOpsPage(app.content, app),
            "cheats": lambda: CheatManagerPage(app.content, app),
            "apps": lambda: AppsManagerPage(app.content, app),
            "apa": lambda: StudioApaPage(app.content, app),
            "settings": lambda: StudioSettingsPage(app.content, app),
        },
        aliases={"single_install": "install"},
    )

    target_init = old_cur_key if old_cur_key in app.pages else "dash"
    app.show(target_init, play_snd=False)
    studio_update_status(app, len(UsbDetector.get_removable_drives(force=False)))


def studio_show_tab(app, k, play_snd: bool = True):
    nav_key = "install" if k == "single_install" else k
    if nav_key not in app.pages:
        return

    # Close command palette if open
    pal = getattr(app, "_studio_cmd_palette", None)
    if pal is not None:
        try:
            if pal.winfo_exists():
                pal.close(play_snd=False)
        except Exception:
            pass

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

    if hasattr(app, "_sync_library_async"):
        app._sync_library_async()

    collapsed = bool(cfg.data.get("studio_rail_collapsed", False))
    prev_key = getattr(app, "_active_nav_key", None)
    indicators = getattr(app, "_nav_indicators", {})
    if prev_key and prev_key != nav_key and prev_key in app.btns:
        app.btns[prev_key].configure(
            fg_color="transparent",
            text_color=cfg.get_color("text_muted"),
            font=("Consolas", 9.5, "bold") if collapsed else ("Segoe UI", 11),
        )
        if prev_key in indicators:
            indicators[prev_key].configure(fg_color="transparent")
    if nav_key in app.btns:
        app.btns[nav_key].configure(
            fg_color=cfg.get_color("chip_bg"),
            text_color=cfg.get_color("text_main"),
            font=("Consolas", 9.5, "bold") if collapsed else ("Segoe UI Semibold", 11),
        )
        if nav_key in indicators:
            indicators[nav_key].configure(fg_color=cfg.get_color("accent"))
    app._active_nav_key = nav_key

    # Update bottom breadcrumb
    sb_mid = getattr(app, "_studio_sb_mid", None)
    if sb_mid is not None and sb_mid.winfo_exists():
        lbl_map = getattr(app, "_studio_nav_labels", {})
        safe_widget_call(sb_mid, "configure", text=lbl_map.get(nav_key, nav_key))

    old_page = app.cur
    is_webview_transition = isinstance(old_page, IsoDownloadBrowserPage) or isinstance(
        target_page, IsoDownloadBrowserPage
    )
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
            lbl_map = getattr(app, "_studio_nav_labels", {})
            mv.set_tab_label(lbl_map.get(nav_key, nav_key))
            mv.grid(row=0, column=0, sticky="nsew")
            mv.lift()
            sync_ctk_layout(mv)
        return

    app._showing_maint = False
    app.cur = target_page

    # Pause Christmas snow while embedded Chromium WebView tab is visible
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


def studio_update_status(app, usb_count: int):
    drives = UsbDetector.get_removable_drives(force=False)
    lbl = getattr(app, "_studio_usb_lbl", None)
    if lbl is not None and lbl.winfo_exists():
        if drives:
            d0 = drives[0]
            extra = f" (+{len(drives) - 1})" if len(drives) > 1 else ""
            txt = f"{d0['mountpoint']} {d0['fstype']} · {d0['free_str']} {t('free_word')}{extra}"
            col = cfg.get_color("text_main")
        else:
            txt = t("usb_disconnected")
            col = cfg.get_color("text_muted")
        safe_widget_call(lbl, "configure", text=txt, text_color=col)

    led = getattr(app, "_studio_usb_led", None)
    if led is not None:
        try:
            cv, dot_id = led
            if cv.winfo_exists():
                cv.itemconfig(
                    dot_id,
                    fill=cfg.get_color("success") if drives else cfg.get_color("border"),
                )
        except Exception:
            pass

    sb_left = getattr(app, "_studio_sb_left", None)
    if sb_left is not None and sb_left.winfo_exists():
        games = getattr(app.library, "games", []) if hasattr(app, "library") else []
        tot_b = sum(g.get("size_bytes", 0) for g in games)
        usb_s = t("usb_connected_fmt").format(n=len(drives)) if drives else t("usb_disconnected")
        safe_widget_call(
            sb_left,
            "configure",
            text=f"{usb_s}   |   {t('studio_lib_stat')}: {len(games)} {t('studio_games_word')} ({format_size(tot_b)})",
        )
