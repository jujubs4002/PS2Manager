from __future__ import annotations

import json
import os
import sys

# Prepend live hot-patch directory ONLY when live_patch matches our version AND is newer
# than local source files (prevents stale older patches in AppData from shadowing newer scripts!)
_LOCAL_BUILTIN_PATCH_LEVEL = 1
_LOCAL_APP_VERSION = "v1.11"
_LIVE_PATCH_DIR = os.path.join(
    os.environ.get("APPDATA", os.path.expanduser("~")),
    "PS2Manager",
    "live_patch"
)


def _should_use_live_patch() -> bool:
    if not os.path.isdir(_LIVE_PATCH_DIR):
        return False
    lp_ver = ""
    lp_pv = 0
    for fn in (".patch_version", "patch_manifest.json"):
        p = os.path.join(_LIVE_PATCH_DIR, fn)
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    lp_pv = max(lp_pv, int(d.get("patch_version", 0) or 0))
                    cand_v = str(d.get("app_version") or d.get("pc_target") or "").strip().lower()
                    if cand_v:
                        lp_ver = cand_v if cand_v.startswith("v") else f"v{cand_v}"
            except Exception:
                pass
    if lp_ver and lp_ver != _LOCAL_APP_VERSION:
        return False
    return lp_pv > _LOCAL_BUILTIN_PATCH_LEVEL


if _should_use_live_patch() and _LIVE_PATCH_DIR not in sys.path:
    sys.path.insert(0, _LIVE_PATCH_DIR)

if len(sys.argv) >= 2 and sys.argv[1] in ("--watchdog", "--run-script", "--web-host"):
    if sys.argv[1] == "--web-host" and len(sys.argv) >= 4:
        from scripts.web_host import run_web_host_process
        parent_pid = int(sys.argv[4]) if len(sys.argv) >= 5 else 0
        run_web_host_process(int(sys.argv[2]), sys.argv[3], parent_pid)
        sys.exit(0)
    from scripts.core_backend import run_watchdog_loop, run_internal_script
    if sys.argv[1] == "--watchdog" and len(sys.argv) >= 5:
        run_watchdog_loop(int(sys.argv[2]), sys.argv[3], sys.argv[4])
        sys.exit(0)
    elif sys.argv[1] == "--run-script" and len(sys.argv) >= 3:
        run_internal_script(sys.argv[2])
        sys.exit(0)

import queue
import shutil
import threading
import time
import traceback
import webbrowser
import ctypes
import tkinter as tk
import customtkinter as ctk
from tkinter import filedialog, messagebox, colorchooser

try:
    from PIL import Image as _BgPILImage, ImageFilter as _BgPILFilter, ImageEnhance as _BgPILEnhance, ImageTk as _BgPILTk
    _BG_PIL_OK = True
    _BG_RESAMPLE_BILINEAR = getattr(getattr(_BgPILImage, "Resampling", None), "BILINEAR", getattr(_BgPILImage, "BILINEAR", 2))
except Exception:
    _BG_PIL_OK = False
    _BG_RESAMPLE_BILINEAR = 2

from scripts.core_backend import (
    APP_DATA_DIR, APP_NAME, APP_VERSION, THEMES,
    cfg, db, format_size, freeze_redraw, is_stale_tk_error,
    safe_widget_call, sound_fx, sync_ctk_layout, sys_logger, t,
    GameAnalyzer, LibraryManager, TransferLockManager
)
from scripts.tool_workers import (
    APAManager, BatchInstallWorker, CloneWorker, DriveManager,
    MigrationWorker, PhysicalDriveRipper, SingleInstallWorker,
    USBUtilWorker, UsbDetector
)
from scripts.ui_pages import (
    apply_window_icon, ArchiveInstallPage, NotificationPopup, HoverCard, PageHeader,
    create_segmented_tabs, UsbOptimizerPage, OplConfigPage,
    ArtScraperV2Page, MemoryCardPage, PopStarterPage,
    IsoPatcherV2Page, IsoStudioPage
)
from scripts.ui_modals import (
    SetupFrame, RemoteNoticeClient, NewsOverlayModal, TelemetryConfirmModal,
    ChangelogTimelineModal, GameDetailsModal, CheatManagerPage, EmulatorTestPage,
    DvdBurnerPage, AppsManagerPage
)
from scripts.ui_v4_shell import (
    V4DashboardPage, build_v4_main_ui_inner, v4_show_tab, v4_update_sidebar_status
)
from scripts.ui_beta_menu import open_beta_options_modal
from scripts.ui_debug_menu import open_debug_modal
from scripts.christmas_snow import ChristmasSnowController
from scripts.ui_studio_beta import (
    build_studio_beta_shell, studio_show_tab, studio_update_status,
    toggle_studio_command_palette
)
from scripts.ui_studio_pages import (
    StudioApaPage, StudioDiskOpsPage, StudioOpticalDiscPage
)
from scripts.telemetry import telemetry
from scripts.iso_browser import IsoDownloadBrowserPage
from scripts.remote_control import (
    AppBlockedOverlay, FeedbackModal, RemoteControlClient,
    MandatoryPatchOverlay, MyFeedbacksPanel, PatchStatusPanel, TabMaintenanceView,
    handle_operation_error, report_critical_error, run_startup_auto_patch_check
)

try:
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ps2manager.suite.v111")
except Exception:
    pass


class DashboardPage(V4DashboardPage):
    pass


class _LegacyDashboardUnused(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure((0, 1, 2, 3), weight=1)
        self.grid_rowconfigure(5, weight=1)

        PageHeader(self, t("tab_dash"), t("dash_sub"), badge_text=APP_VERSION.lower()).grid(
            row=0, column=0, columnspan=4, sticky="ew", pady=(0, 14)
        )

        self.card_games = self._stat_card(0, t("dash_games"), "0", cfg.get_color("accent"))
        self.card_usb = self._stat_card(1, t("dash_usb"), "0", cfg.get_color("success"))
        self.card_size = self._stat_card(2, t("dash_size"), "0 B", cfg.get_color("highlight"))
        self.card_console = self._stat_card(
            3, t("dash_console"),
            f"{cfg.data.get('ps2_type', 'SLIM')}",
            cfg.get_color("text_muted")
        )

        ctk.CTkLabel(
            self, text=t("dash_quick"), font=("Segoe UI Semibold", 11),
            text_color=cfg.get_color("text_muted")
        ).grid(row=2, column=0, columnspan=4, sticky="w", pady=(16, 6))

        q_bar = ctk.CTkFrame(self, fg_color="transparent")
        q_bar.grid(row=3, column=0, columnspan=4, sticky="ew")
        q_bar.grid_columnconfigure((0, 1, 2, 3), weight=1)

        quick_actions = [
            (t("tab_install"), "install", True),
            (t("usb_mode_defrag"), "usb_defrag", False),
            (t("tab_opl_cfg"), "opl_cfg", False),
            (t("tab_mc"), "mc", False)
        ]
        for idx, (label, target_key, is_primary) in enumerate(quick_actions):
            pad_l = 0 if idx == 0 else 4
            pad_r = 0 if idx == 3 else 4
            ctk.CTkButton(
                q_bar, text=label, height=36, font=("Segoe UI Semibold", 11),
                fg_color=cfg.get_color("accent") if is_primary else cfg.get_color("card_base"),
                hover_color=cfg.get_hover("accent_hover", "accent") if is_primary else cfg.get_hover("card_hover", "card_base"),
                text_color="#FFFFFF" if is_primary else cfg.get_color("text_main"),
                border_width=0 if is_primary else cfg.get_border_width(),
                border_color=cfg.get_color("border"),
                corner_radius=cfg.get_radius("button"),
                command=lambda k=target_key: self._jump(k)
            ).grid(row=0, column=idx, sticky="ew", padx=(pad_l, pad_r))

        ctk.CTkLabel(
            self, text=t("dash_storage"), font=("Segoe UI Semibold", 11),
            text_color=cfg.get_color("text_muted")
        ).grid(row=4, column=0, columnspan=4, sticky="w", pady=(16, 6))

        self.usb_panel = ctk.CTkScrollableFrame(
            self, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        self.usb_panel.grid(row=5, column=0, columnspan=4, sticky="nsew")
        self._last_drives_sig = None
        self._last_stats_sig = None

    def _jump(self, key):
        if key == "usb_defrag":
            self.app.show("usb")
            if "usb" in self.app.pages:
                self.app.pages["usb"].switch_to_defrag()
        else:
            self.app.show(key)

    def _stat_card(self, col, title, initial_val, bar_color):
        pad_l = 0 if col == 0 else 4
        pad_r = 0 if col == 3 else 4
        c = HoverCard(self, fg_color=cfg.get_color("card_base"), height=86)
        c.grid(row=1, column=col, padx=(pad_l, pad_r), sticky="nsew")
        c.pack_propagate(False)

        ctk.CTkFrame(c, width=3, fg_color=bar_color, corner_radius=0).pack(side="left", fill="y")
        inner = ctk.CTkFrame(c, fg_color="transparent")
        inner.pack(side="left", fill="both", expand=True, padx=14, pady=12)

        ctk.CTkLabel(
            inner, text=title, font=("Segoe UI Semibold", 10),
            text_color=cfg.get_color("text_muted"), anchor="w"
        ).pack(anchor="w")
        lbl_val = ctk.CTkLabel(
            inner, text=initial_val, font=("Segoe UI Semibold", 20),
            text_color=cfg.get_color("text_main"), anchor="w"
        )
        lbl_val.pack(anchor="w", pady=(2, 0))
        c.bind_children()
        return lbl_val

    def refresh(self):
        games = self.app.library.games
        drives = UsbDetector.get_removable_drives(force=False)
        total_b = sum(g.get('size_bytes', 0) for g in games)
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

        drives_sig = tuple((d['mountpoint'], d['fstype'], d['used_str'], d['total_str'], d['percent']) for d in drives)
        if drives_sig == self._last_drives_sig:
            return
        self._last_drives_sig = drives_sig

        with freeze_redraw(self.app):
            for w in self.usb_panel.winfo_children():
                w.destroy()
            if not drives:
                ctk.CTkLabel(
                    self.usb_panel, text=t("dash_no_usb"),
                    font=("Segoe UI", 12), text_color=cfg.get_color("text_muted")
                ).pack(pady=30)
                sync_ctk_layout(self.usb_panel, reset_scroll=True)
                return
            for d in drives:
                row = ctk.CTkFrame(
                    self.usb_panel, fg_color=cfg.get_color("bg_main"),
                    corner_radius=cfg.get_radius("chip"),
                    border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
                )
                row.pack(fill="x", padx=8, pady=4)
                top = ctk.CTkFrame(row, fg_color="transparent")
                top.pack(fill="x", padx=14, pady=(8, 4))
                ctk.CTkLabel(
                    top, text=f"{d['mountpoint']}  [{d['fstype']}]",
                    font=("Consolas", 12, "bold"), text_color=cfg.get_color("text_main")
                ).pack(side="left")
                ctk.CTkLabel(
                    top, text=f"{d['used_str']} / {d['total_str']}  ({d['free_str']} free)",
                    font=("Consolas", 10), text_color=cfg.get_color("text_muted")
                ).pack(side="right")
                pb = ctk.CTkProgressBar(row, height=5, progress_color=cfg.get_color("accent"))
                pb.pack(fill="x", padx=14, pady=(0, 10))
                pb.set(min(1.0, d["percent"] / 100.0))


class GamesPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        def build_actions(box):
            ctk.CTkButton(
                box, text=t("lib_add_iso"), font=("Segoe UI Semibold", 11),
                height=32, corner_radius=cfg.get_radius("button"),
                fg_color=cfg.get_color("card_base"), hover_color=cfg.get_hover("card_hover", "card_base"),
                border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
                text_color=cfg.get_color("text_main"),
                command=self.add_single_file
            ).pack(side="left", padx=(0, 6))
            ctk.CTkButton(
                box, text=t("lib_scan"), font=("Segoe UI Semibold", 11),
                height=32, corner_radius=cfg.get_radius("button"),
                fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
                text_color="#FFFFFF",
                command=self.scan_folder
            ).pack(side="left")

        PageHeader(self, t("tab_lib"), "", right_widget_builder=build_actions).grid(
            row=0, column=0, sticky="ew", pady=(0, 10)
        )

        self._search_job = None
        self._last_render_sig = None

        search_bar = ctk.CTkFrame(self, fg_color="transparent")
        search_bar.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self.ent_search = ctk.CTkEntry(
            search_bar, placeholder_text=t("lib_search"),
            fg_color=cfg.get_color("card_base"), border_color=cfg.get_color("border"),
            height=34, corner_radius=cfg.get_radius("entry")
        )
        self.ent_search.pack(side="left", fill="x", expand=True)
        self.ent_search.bind("<KeyRelease>", self._on_search_key)
        self.lbl_count = ctk.CTkLabel(
            search_bar, text="0", font=("Consolas", 10.5),
            text_color=cfg.get_color("text_muted")
        )
        self.lbl_count.pack(side="right", padx=(12, 2))

        # Native table column header bar (PCSX2 Qt style)
        col_hdr = ctk.CTkFrame(
            self, height=28, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("chip"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        col_hdr.grid(row=2, column=0, sticky="ew", pady=(0, 4))
        col_hdr.pack_propagate(False)
        ctk.CTkLabel(col_hdr, text="GAME ID", width=108, anchor="w", font=("Consolas", 9.5, "bold"), text_color=cfg.get_color("text_muted")).pack(side="left", padx=(14, 8))
        ctk.CTkLabel(col_hdr, text="TITLE", anchor="w", font=("Consolas", 9.5, "bold"), text_color=cfg.get_color("text_muted")).pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(col_hdr, text="REGION / FORMAT / SIZE", anchor="e", font=("Consolas", 9.5, "bold"), text_color=cfg.get_color("text_muted")).pack(side="right", padx=18)

        self.list_box = ctk.CTkScrollableFrame(
            self, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        self.list_box.grid(row=3, column=0, sticky="nsew")

    def _on_search_key(self, _e=None):
        if self._search_job:
            try:
                self.after_cancel(self._search_job)
            except Exception:
                pass
        self._search_job = self.after(110, self.render_list)

    def add_single_file(self):
        sound_fx.play_click()
        files = filedialog.askopenfilenames(filetypes=[(t("iso_files"), "*.iso *.zso *.bin")])
        if files:
            for f in files:
                try:
                    self.app.library.add(GameAnalyzer.analyze(f))
                except Exception:
                    pass
            sound_fx.play_success()
            self._last_render_sig = None
            self.app.refresh_all()

    def scan_folder(self):
        sound_fx.play_click()
        p = filedialog.askdirectory()
        if p:
            self.app.library.scan_directory(p)
            sound_fx.play_success()
            self._last_render_sig = None
            NotificationPopup(self.app, t("lib_scan_done"), "success")
            self.app.refresh_all()

    def refresh(self):
        self.render_list()

    def render_list(self, force=False):
        self._search_job = None
        q = self.ent_search.get().lower().strip()
        sig = (
            q,
            tuple((g.get('path'), g.get('name'), g.get('id'), g.get('size_bytes')) for g in self.app.library.games)
        )
        if not force and sig == self._last_render_sig:
            return
        self._last_render_sig = sig

        games = [
            g for g in self.app.library.games
            if q in g.get('name', '').lower() or q in g.get('id', '').lower() or q in g.get('region', '').lower()
        ]
        tot_sz = sum(g.get('size_bytes', 0) for g in games)
        safe_widget_call(self.lbl_count, "configure", text=f"{len(games)}  |  {format_size(tot_sz)}")

        with freeze_redraw(self.app):
            for w in self.list_box.winfo_children():
                w.destroy()
            if not games:
                ctk.CTkLabel(
                    self.list_box, text=t("lib_empty"),
                    font=("Segoe UI", 11.5), text_color=cfg.get_color("text_muted")
                ).pack(pady=46)
                sync_ctk_layout(self.list_box, reset_scroll=True)
                return
            for idx, g in enumerate(games):
                row_bg = cfg.get_color("bg_main") if (idx % 2 == 0) else cfg.get_color("card_base")
                card = HoverCard(
                    self.list_box, height=36, corner_radius=3,
                    border_width=0,
                    fg_color=row_bg, hover_color=cfg.get_color("card_hover"),
                    command=lambda gd=g: GameDetailsModal(self.app, gd)
                )
                card.pack(fill="x", pady=1, padx=4)
                card.pack_propagate(False)

                ctk.CTkLabel(
                    card, text=g.get('id', 'N/A'), width=106, anchor="w",
                    font=("Consolas", 10, "bold"), text_color=cfg.get_color("highlight")
                ).pack(side="left", padx=(10, 8))
                ctk.CTkLabel(
                    card, text=g.get('name') or g.get('title') or 'Unknown',
                    font=("Segoe UI", 11.5), text_color=cfg.get_color("text_main"), anchor="w"
                ).pack(side="left", fill="x", expand=True)
                ctk.CTkLabel(
                    card, text=f"{g.get('region', '')}   |   {g.get('format', '')}   |   {g.get('size_str', '')}",
                    font=("Consolas", 10), text_color=cfg.get_color("text_muted"), anchor="e"
                ).pack(side="right", padx=10)
                card.bind_children()


class UnifiedInstallPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.queue_items = []
        self.batch_worker = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        PageHeader(self, t("tab_install"), t("inst_sub")).grid(
            row=0, column=0, sticky="ew", pady=(0, 12)
        )

        self.modes = [t("inst_mode_single"), t("inst_mode_batch"), t("inst_mode_split")]
        self.seg = create_segmented_tabs(self, self.modes, self.switch_submode)
        self.seg.grid(row=1, column=0, sticky="ew", pady=(0, 12))

        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.grid(row=2, column=0, sticky="nsew")
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(0, weight=1)

        self.f_single = ctk.CTkFrame(self.body, fg_color=cfg.get_color("card_base"), corner_radius=cfg.get_radius("card"), border_width=cfg.get_border_width(), border_color=cfg.get_color("border"))
        self.f_batch = ctk.CTkFrame(self.body, fg_color="transparent")
        self.f_split = ctk.CTkFrame(self.body, fg_color=cfg.get_color("card_base"), corner_radius=cfg.get_radius("card"), border_width=cfg.get_border_width(), border_color=cfg.get_color("border"))

        self._build_single()
        self._build_batch()
        self._build_split()
        self.switch_submode(self.modes[0])

    def _build_single(self):
        ctk.CTkLabel(self.f_single, text=t("inst_step1"), font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=22, pady=(20, 5))
        f_iso = ctk.CTkFrame(self.f_single, fg_color="transparent")
        f_iso.pack(fill="x", padx=22)
        self.ent_iso = ctk.CTkEntry(f_iso, fg_color=cfg.get_color("bg_main"), height=34, corner_radius=cfg.get_radius("entry"))
        self.ent_iso.pack(side="left", fill="x", expand=True, padx=(0, 10))
        ctk.CTkButton(f_iso, text=t("btn_select"), width=95, height=34, corner_radius=cfg.get_radius("button"), command=self.browse_iso).pack(side="left")

        ctk.CTkLabel(self.f_single, text=t("inst_step2"), font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=22, pady=(14, 5))
        self.ent_name = ctk.CTkEntry(self.f_single, fg_color=cfg.get_color("bg_main"), height=34, corner_radius=cfg.get_radius("entry"))
        self.ent_name.pack(fill="x", padx=22)

        ctk.CTkLabel(self.f_single, text=t("inst_step3"), font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=22, pady=(14, 5))
        self.var_drive = ctk.StringVar(value=t("inst_err_nodrive"))
        self.cmb_drive = ctk.CTkOptionMenu(self.f_single, variable=self.var_drive, values=[t("inst_err_nodrive")], height=34, corner_radius=cfg.get_radius("entry"), command=lambda _: sound_fx.play_click())
        self.cmb_drive.pack(fill="x", padx=22)

        self.var_art = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(self.f_single, text=t("inst_auto_art"), variable=self.var_art, font=("Segoe UI", 12), command=sound_fx.play_click).pack(anchor="w", padx=22, pady=15)

        self.btn_install = ctk.CTkButton(
            self.f_single, text=t("inst_btn"), font=("Segoe UI", 13, "bold"),
            height=44, fg_color=cfg.get_color("success"), corner_radius=cfg.get_radius("button"),
            command=self.start_install
        )
        self.btn_install.pack(pady=(6, 12), padx=22, fill="x")

        self.lbl_status = ctk.CTkLabel(self.f_single, text=t("inst_ready"), font=("Segoe UI", 11), text_color=cfg.get_color("text_muted"))
        self.lbl_status.pack(pady=(0, 4))
        self.prog = ctk.CTkProgressBar(self.f_single, progress_color=cfg.get_color("highlight"))
        self.prog.pack(fill="x", padx=22, pady=(0, 20))
        self.prog.set(0)

    def _build_batch(self):
        self.f_batch.grid_columnconfigure(0, weight=1)
        self.f_batch.grid_rowconfigure(1, weight=1)

        b_top = ctk.CTkFrame(self.f_batch, fg_color="transparent")
        b_top.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ctk.CTkButton(b_top, text=t("batch_add"), height=32, corner_radius=cfg.get_radius("button"), command=self.add_batch_files).pack(side="left", padx=(0, 6))
        ctk.CTkButton(b_top, text=t("batch_folder"), height=32, corner_radius=cfg.get_radius("button"), command=self.add_batch_folder).pack(side="left", padx=6)
        ctk.CTkButton(b_top, text=t("batch_clear"), height=32, fg_color=cfg.get_color("danger"), corner_radius=cfg.get_radius("button"), command=self.clear_queue).pack(side="right")

        self.batch_list = ctk.CTkScrollableFrame(self.f_batch, fg_color=cfg.get_color("card_base"), corner_radius=cfg.get_radius("card"), border_width=cfg.get_border_width(), border_color=cfg.get_color("border"))
        self.batch_list.grid(row=1, column=0, sticky="nsew", pady=(0, 10))

        b_bot = ctk.CTkFrame(self.f_batch, fg_color=cfg.get_color("card_base"), corner_radius=cfg.get_radius("card"), border_width=cfg.get_border_width(), border_color=cfg.get_color("border"))
        b_bot.grid(row=2, column=0, sticky="ew")

        drv_r = ctk.CTkFrame(b_bot, fg_color="transparent")
        drv_r.pack(fill="x", padx=16, pady=(12, 8))
        ctk.CTkLabel(drv_r, text=t("inst_step3"), font=("Segoe UI", 11, "bold")).pack(side="left", padx=(0, 10))
        self.var_b_drv = ctk.StringVar(value=t("inst_err_nodrive"))
        self.cmb_b_drv = ctk.CTkOptionMenu(drv_r, variable=self.var_b_drv, values=[t("inst_err_nodrive")], height=30, corner_radius=cfg.get_radius("entry"), command=lambda _: sound_fx.play_click())
        self.cmb_b_drv.pack(side="left", fill="x", expand=True)
        self.var_b_art = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(drv_r, text=t("inst_auto_art"), variable=self.var_b_art, font=("Segoe UI", 11), command=sound_fx.play_click).pack(side="left", padx=14)

        self.prog_b_total = ctk.CTkProgressBar(b_bot, progress_color=cfg.get_color("accent"))
        self.prog_b_total.pack(fill="x", padx=16, pady=(2, 6))
        self.prog_b_total.set(0)
        self.prog_b_item = ctk.CTkProgressBar(b_bot, progress_color=cfg.get_color("highlight"))
        self.prog_b_item.pack(fill="x", padx=16, pady=(0, 10))
        self.prog_b_item.set(0)

        self.btn_batch = ctk.CTkButton(b_bot, text=t("batch_start"), height=40, font=("Segoe UI", 12, "bold"), fg_color=cfg.get_color("success"), corner_radius=cfg.get_radius("button"), command=self.start_batch)
        self.btn_batch.pack(fill="x", padx=16, pady=(0, 14))
        self.refresh_queue_view()

    def _build_split(self):
        ctk.CTkLabel(self.f_split, text=t("util_iso"), font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=22, pady=(20, 5))
        r1 = ctk.CTkFrame(self.f_split, fg_color="transparent")
        r1.pack(fill="x", padx=22)
        self.ent_u_iso = ctk.CTkEntry(r1, fg_color=cfg.get_color("bg_main"), height=34, corner_radius=cfg.get_radius("entry"))
        self.ent_u_iso.pack(side="left", fill="x", expand=True, padx=(0, 10))
        ctk.CTkButton(r1, text=t("btn_browse"), width=95, height=34, corner_radius=cfg.get_radius("button"), command=self.browse_split_iso).pack(side="left")

        ctk.CTkLabel(self.f_split, text=t("util_dst"), font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=22, pady=(14, 5))
        r2 = ctk.CTkFrame(self.f_split, fg_color="transparent")
        r2.pack(fill="x", padx=22)
        self.ent_u_dst = ctk.CTkEntry(r2, fg_color=cfg.get_color("bg_main"), height=34, corner_radius=cfg.get_radius("entry"))
        self.ent_u_dst.pack(side="left", fill="x", expand=True, padx=(0, 10))
        ctk.CTkButton(r2, text=t("btn_browse"), width=95, height=34, corner_radius=cfg.get_radius("button"), command=self.browse_split_dst).pack(side="left")

        ctk.CTkLabel(self.f_split, text=t("util_name"), font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=22, pady=(14, 5))
        self.ent_u_name = ctk.CTkEntry(self.f_split, fg_color=cfg.get_color("bg_main"), height=34, corner_radius=cfg.get_radius("entry"))
        self.ent_u_name.pack(fill="x", padx=22)

        self.btn_split = ctk.CTkButton(self.f_split, text=t("util_btn"), height=40, font=("Segoe UI Semibold", 12), fg_color=cfg.get_color("accent"), corner_radius=cfg.get_radius("button"), command=self.run_split)
        self.btn_split.pack(fill="x", padx=22, pady=20)
        self.prog_u = ctk.CTkProgressBar(self.f_split, progress_color=cfg.get_color("highlight"))
        self.prog_u.pack(fill="x", padx=22, pady=(0, 20))
        self.prog_u.set(0)

    def browse_split_dst(self):
        sound_fx.play_click()
        self._set_entry(self.ent_u_dst, filedialog.askdirectory())

    def _set_entry(self, ent, val):
        if val:
            ent.delete(0, "end")
            ent.insert(0, val)

    def switch_submode(self, val):
        sys_logger.log_event("INSTALL_UI", "Sub-aba selecionada", mode=val)
        with freeze_redraw(self.app):
            self.f_single.grid_remove()
            self.f_batch.grid_remove()
            self.f_split.grid_remove()
            if val == self.modes[0]:
                self.f_single.grid(row=0, column=0, sticky="nsew")
                sync_ctk_layout(self.f_single, reset_scroll=True)
            elif val == self.modes[1]:
                self.f_batch.grid(row=0, column=0, sticky="nsew")
                sync_ctk_layout(self.f_batch, reset_scroll=True)
            else:
                self.f_split.grid(row=0, column=0, sticky="nsew")
                sync_ctk_layout(self.f_split, reset_scroll=True)

    def set_iso(self, path):
        self.seg.set(self.modes[0])
        self.switch_submode(self.modes[0])
        self.ent_iso.delete(0, 'end')
        self.ent_iso.insert(0, path)
        self.ent_name.delete(0, 'end')
        self.ent_name.insert(0, GameAnalyzer.clean_display_title(os.path.basename(path))[:32])

    def browse_iso(self):
        sound_fx.play_click()
        f = filedialog.askopenfilename(filetypes=[(t("iso_files"), "*.iso *.bin *.zso")])
        if f:
            self.set_iso(f)

    def browse_split_iso(self):
        sound_fx.play_click()
        f = filedialog.askopenfilename(filetypes=[(t("iso_files"), "*.iso")])
        if f:
            self._set_entry(self.ent_u_iso, f)
            self._set_entry(self.ent_u_name, GameAnalyzer.clean_display_title(os.path.basename(f))[:32])

    def refresh(self):
        drives = UsbDetector.get_removable_drives(force=False)
        vals = [f"{d['mountpoint']} [{d['fstype']}] - {d['free_str']} free" for d in drives] or [t("inst_err_nodrive")]
        if getattr(self, "_last_drive_vals", None) != vals:
            self._last_drive_vals = list(vals)
            for cmb, var in [(self.cmb_drive, self.var_drive), (self.cmb_b_drv, self.var_b_drv)]:
                cmb.configure(values=vals)
                if var.get() not in vals:
                    var.set(vals[0])
        if drives and not self.ent_u_dst.get().strip():
            self.ent_u_dst.insert(0, drives[0]["mountpoint"])

    def _resolve_drive(self, drv_str):
        if drv_str == t("inst_err_nodrive"):
            return None
        mp = drv_str.split(" ")[0]
        return next((d for d in UsbDetector.get_removable_drives() if d['mountpoint'].upper() == mp.upper()), None)

    def start_install(self):
        sound_fx.play_click()
        iso = self.ent_iso.get().strip()
        target_d = self._resolve_drive(self.var_drive.get())
        if not iso or not os.path.exists(iso) or not target_d:
            sound_fx.play_error()
            messagebox.showerror(t("error"), t("inst_err_select"))
            return
        self.btn_install.configure(state="disabled")
        self.prog.set(0)
        self.lbl_status.configure(text=t("inst_starting"))
        self.app.begin_tab_task("install")

        def _inst_done(_res):
            def _ui():
                self.app.end_tab_task("install")
                self.btn_install.configure(state="normal")
                self.prog.set(1.0)
                self.lbl_status.configure(text=t("inst_done"))
                sound_fx.play_success()
                messagebox.showinfo(t("success"), t("inst_succ_msg"))
            self.app.after(0, _ui)

        def _inst_err(e):
            def _ui():
                self.app.end_tab_task("install")
                self.btn_install.configure(state="normal")
                sound_fx.play_error()
                handle_operation_error(self.app, "Instalar no USB (1-Clique)", e)
            self.app.after(0, _ui)

        sys_logger.log_event("INSTALL", "Iniciando instalação 1-Clique", iso=os.path.basename(iso), drive=target_d.get("mountpoint"))
        SingleInstallWorker.install(
            iso, target_d, self.ent_name.get().strip(), self.var_art.get(),
            cb_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog, "set", val)),
            cb_done=_inst_done,
            cb_err=_inst_err
        )

    def add_batch_files(self):
        sound_fx.play_click()
        for f in filedialog.askopenfilenames(filetypes=[(t("iso_files"), "*.iso *.bin *.zso")]):
            if not any(x['path'] == f for x in self.queue_items):
                self.queue_items.append({'path': f, 'name': GameAnalyzer.clean_display_title(os.path.basename(f))[:32], 'size': format_size(os.path.getsize(f))})
        self.refresh_queue_view()

    def add_batch_folder(self):
        sound_fx.play_click()
        folder = filedialog.askdirectory()
        if folder:
            for root, _, files in os.walk(folder):
                for f in files:
                    if f.lower().endswith(('.iso', '.bin', '.zso')):
                        fp = os.path.join(root, f)
                        if not any(x['path'] == fp for x in self.queue_items):
                            self.queue_items.append({'path': fp, 'name': GameAnalyzer.clean_display_title(f)[:32], 'size': format_size(os.path.getsize(fp))})
            self.refresh_queue_view()

    def clear_queue(self):
        sound_fx.play_click()
        self.queue_items.clear()
        self.refresh_queue_view()

    def refresh_queue_view(self):
        for w in self.batch_list.winfo_children():
            w.destroy()
        if not self.queue_items:
            ctk.CTkLabel(self.batch_list, text=t("batch_empty"), text_color=cfg.get_color("text_muted")).pack(pady=35)
            return
        for idx, item in enumerate(self.queue_items):
            row = ctk.CTkFrame(self.batch_list, fg_color=cfg.get_color("bg_main"), height=38, corner_radius=cfg.get_radius("chip"))
            row.pack(fill="x", pady=2, padx=4)
            row.pack_propagate(False)
            ctk.CTkLabel(row, text=f"{idx+1}. {item['name']}", font=("Segoe UI", 11, "bold")).pack(side="left", padx=12)
            ctk.CTkLabel(row, text=item['size'], font=("Consolas", 10), text_color=cfg.get_color("text_muted")).pack(side="left", padx=8)
            ctk.CTkButton(row, text="✕", width=28, height=24, fg_color=cfg.get_color("danger"), corner_radius=cfg.get_radius("button"), command=lambda i=idx: self._remove_queue_idx(i)).pack(side="right", padx=10)

    def _remove_queue_idx(self, idx):
        sound_fx.play_click()
        if 0 <= idx < len(self.queue_items):
            self.queue_items.pop(idx)
        self.refresh_queue_view()

    def start_batch(self):
        sound_fx.play_click()
        if not self.queue_items:
            messagebox.showwarning(t("warning"), t("batch_warn_empty"))
            return
        target_d = self._resolve_drive(self.var_b_drv.get())
        if not target_d:
            messagebox.showerror(t("error"), t("batch_err_nodrive"))
            return
        self.btn_batch.configure(state="disabled")
        self.prog_b_total.set(0)
        self.prog_b_item.set(0)
        self.app.begin_tab_task("install")

        def _batch_done(_res):
            def _ui():
                self.app.end_tab_task("install")
                self.btn_batch.configure(state="normal")
                sound_fx.play_success()
                messagebox.showinfo(t("batch_done_title"), t("batch_done_msg"))
                self.clear_queue()
            self.app.after(0, _ui)

        self.batch_worker = BatchInstallWorker(
            self.queue_items.copy(), target_d, self.var_b_art.get(),
            cb_item_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog_b_item, "set", val)),
            cb_total_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog_b_total, "set", val)),
            cb_log=lambda m: sys_logger.log(m, "BATCH"),
            cb_done=_batch_done
        )
        self.batch_worker.start()

    def run_split(self):
        sound_fx.play_click()
        s, d = self.ent_u_iso.get().strip(), self.ent_u_dst.get().strip()
        if not s or not d:
            sound_fx.play_error()
            return
        self.btn_split.configure(state="disabled")
        self.prog_u.set(0)
        self.app.begin_tab_task("install")

        def _split_done(_res):
            def _ui():
                self.app.end_tab_task("install")
                self.btn_split.configure(state="normal")
                sound_fx.play_success()
                messagebox.showinfo(t("success"), t("util_succ"))
            self.app.after(0, _ui)

        def _split_err(e):
            def _ui():
                self.app.end_tab_task("install")
                self.btn_split.configure(state="normal")
                sound_fx.play_error()
                handle_operation_error(self.app, "USBUtil Split (FAT32)", e)
            self.app.after(0, _ui)

        sys_logger.log_event("USBUTIL", "Iniciando divisão USBUtil", iso=os.path.basename(s), dst=d)
        USBUtilWorker.split_and_generate(
            s, d, self.ent_u_name.get().strip() or GameAnalyzer.clean_display_title(os.path.basename(s))[:32],
            cb_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog_u, "set", val)),
            cb_done=_split_done,
            cb_err=_split_err
        )


class SettingsPage(ctk.CTkFrame):
    _has_native_fb_panel = True

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._bg_commit_job = None
        self._preview_photo = None
        self.grid_columnconfigure((0, 1), weight=1)
        self.grid_rowconfigure(1, weight=1)

        PageHeader(self, t("tab_set"), t("set_sub")).grid(
            row=0, column=0, columnspan=2, sticky="ew", pady=(0, 14)
        )

        frm_left = ctk.CTkScrollableFrame(
            self, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        frm_left.grid(row=1, column=0, sticky="nsew", padx=(0, 6))

        ctk.CTkLabel(frm_left, text=t("set_app"), font=("Segoe UI", 12, "bold"), text_color=cfg.get_color("accent")).pack(anchor="w", padx=14, pady=(10, 8))

        LANG_MAP = {
            "EN": "English [EN]",
            "PT_BR": "Português (Brasil) [PT_BR]",
            "PT": "Português (Portugal) [PT]",
            "ES": "Español [ES]",
            "RU": "Русский [RU]",
            "JA": "日本語 [JA]"
        }
        INV_LANG_MAP = {v: k for k, v in LANG_MAP.items()}
        self.lang_var = ctk.StringVar(value=LANG_MAP.get(cfg.data.get("language", "EN"), LANG_MAP["EN"]))

        def on_lang_change(val):
            sound_fx.play_click()
            cfg.data["language"] = INV_LANG_MAP.get(val, "EN")
            cfg.save()
            self.app.after(40, self.app.refresh_all_ui)

        ctk.CTkLabel(frm_left, text=t("set_lang"), font=("Segoe UI", 10, "bold"), text_color=cfg.get_color("text_muted")).pack(anchor="w", padx=18)
        ctk.CTkOptionMenu(frm_left, variable=self.lang_var, values=list(LANG_MAP.values()), height=32, command=on_lang_change, corner_radius=cfg.get_radius("entry")).pack(fill="x", padx=18, pady=(2, 10))

        ctk.CTkLabel(frm_left, text=t("set_theme"), font=("Segoe UI", 10, "bold"), text_color=cfg.get_color("text_muted")).pack(anchor="w", padx=18)
        self.theme_var = ctk.StringVar(value="Natal" if cfg.is_christmas_mode() else cfg.data.get("theme", "Midnight Neon"))

        def on_theme_change(choice):
            sound_fx.play_click()
            if choice == "Natal":
                cfg.data["christmas_mode"] = True
            else:
                cfg.data["theme"] = choice
                cfg.data["christmas_mode"] = False
            cfg.save()
            self.app.after(40, self.app.refresh_all_ui)

        ctk.CTkOptionMenu(
            frm_left, variable=self.theme_var, values=list(THEMES.keys()), height=32,
            command=on_theme_change,
            corner_radius=cfg.get_radius("entry")
        ).pack(fill="x", padx=18, pady=(2, 8))

        self.xmas_var = ctk.BooleanVar(value=bool(cfg.is_christmas_mode()))

        def on_xmas_toggle():
            sound_fx.play_click()
            enabled = bool(self.xmas_var.get())
            cfg.data["christmas_mode"] = enabled
            if not enabled and cfg.data.get("theme") == "Natal":
                cfg.data["theme"] = "Midnight Neon"
            cfg.save()
            self.app.after(30, self.app.refresh_all_ui)

        xmas_box = ctk.CTkFrame(
            frm_left, fg_color=cfg.get_color("bg_main"),
            corner_radius=cfg.get_radius("chip"),
            border_width=cfg.get_border_width(),
            border_color="#DC2626" if cfg.is_christmas_mode() else cfg.get_color("border"),
        )
        xmas_box.pack(fill="x", padx=18, pady=(2, 10))
        ctk.CTkSwitch(
            xmas_box, text=t("set_xmas_mode"), font=("Segoe UI", 11, "bold"),
            text_color="#F59E0B" if cfg.is_christmas_mode() else cfg.get_color("text_main"),
            progress_color="#DC2626",
            variable=self.xmas_var, command=on_xmas_toggle,
        ).pack(anchor="w", padx=12, pady=10)

        ANIM_MAP = {
            "Slide": t("anim_slide"),
            "Rise": t("anim_rise"),
            "Zoom": t("anim_zoom"),
            "Step": t("anim_step")
        }
        INV_ANIM_MAP = {v: k for k, v in ANIM_MAP.items()}
        self.anim_style_var = ctk.StringVar(value=ANIM_MAP.get(cfg.data.get("anim_style", "Slide"), ANIM_MAP["Slide"]))

        def on_anim_style(val):
            sound_fx.play_click()
            cfg.data["anim_style"] = INV_ANIM_MAP.get(val, "Slide")
            cfg.save()

        ctk.CTkLabel(frm_left, text=t("set_anim_style"), font=("Segoe UI", 10, "bold"), text_color=cfg.get_color("text_muted")).pack(anchor="w", padx=18)
        ctk.CTkOptionMenu(
            frm_left, variable=self.anim_style_var, values=list(ANIM_MAP.values()),
            height=32, command=on_anim_style, corner_radius=cfg.get_radius("entry")
        ).pack(fill="x", padx=18, pady=(2, 14))

        ctk.CTkLabel(frm_left, text=t("set_beh"), font=("Segoe UI", 12, "bold"), text_color=cfg.get_color("highlight")).pack(anchor="w", padx=18, pady=(4, 8))

        self.snd_var = ctk.BooleanVar(value=bool(cfg.data.get("sound_enabled", True)))
        self.tab_snd_var = ctk.BooleanVar(value=bool(cfg.data.get("tab_sound_enabled", True)))
        self.bgm_var = ctk.BooleanVar(value=bool(cfg.data.get("bgm_enabled", True)))
        self.anim_var = ctk.BooleanVar(value=bool(cfg.data.get("animations", True)))
        self.potato_var = ctk.BooleanVar(value=bool(cfg.data.get("laptop_mode", False)))

        def save_prefs(rebuild=False):
            cfg.data.update({
                "sound_enabled": self.snd_var.get(),
                "tab_sound_enabled": self.tab_snd_var.get(),
                "bgm_enabled": self.bgm_var.get(),
                "animations": self.anim_var.get(),
                "laptop_mode": self.potato_var.get()
            })
            cfg.save()
            sound_fx.sync_from_config()
            if self.snd_var.get():
                sound_fx.play_click()
            if rebuild:
                self.app.after(40, self.app.refresh_all_ui)

        ctk.CTkSwitch(frm_left, text=t("set_snd"), font=("Segoe UI", 11), variable=self.snd_var, command=save_prefs).pack(anchor="w", padx=18, pady=5)
        ctk.CTkSwitch(frm_left, text=t("set_tab_snd"), font=("Segoe UI", 11), variable=self.tab_snd_var, command=save_prefs).pack(anchor="w", padx=18, pady=5)
        ctk.CTkSwitch(frm_left, text=t("set_bgm"), font=("Segoe UI", 11), variable=self.bgm_var, command=save_prefs).pack(anchor="w", padx=18, pady=5)
        ctk.CTkSwitch(frm_left, text=t("set_anim"), font=("Segoe UI", 11), variable=self.anim_var, command=save_prefs).pack(anchor="w", padx=18, pady=5)

        potato_box = ctk.CTkFrame(frm_left, fg_color=cfg.get_color("bg_main"), corner_radius=cfg.get_radius("chip"))
        potato_box.pack(fill="x", padx=18, pady=(8, 12))
        ctk.CTkSwitch(
            potato_box, text=t("set_potato"), font=("Segoe UI", 11, "bold"),
            text_color=cfg.get_color("warning"), progress_color=cfg.get_color("warning"),
            variable=self.potato_var, command=lambda: save_prefs(rebuild=True)
        ).pack(anchor="w", padx=12, pady=10)

        # Privacy & Telemetry section
        ctk.CTkLabel(
            frm_left, text=t("set_priv_hdr"), font=("Segoe UI", 12, "bold"),
            text_color=cfg.get_color("highlight")
        ).pack(anchor="w", padx=18, pady=(4, 6))

        self.priv_box = ctk.CTkFrame(
            frm_left, fg_color=cfg.get_color("bg_main"),
            corner_radius=cfg.get_radius("chip"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        self.priv_box.pack(fill="x", padx=18, pady=(0, 16))

        self.priv_main_var = ctk.BooleanVar(value=(telemetry.get_mode() == "full"))
        self.priv_sub_var = ctk.BooleanVar(value=(telemetry.get_mode() == "minimal"))

        self.sw_priv_main = ctk.CTkSwitch(
            self.priv_box, text=t("set_priv_main"),
            font=("Segoe UI", 11),
            text_color=cfg.get_color("text_main"),
            progress_color=cfg.get_color("accent"),
            variable=self.priv_main_var,
            command=self._on_priv_main_toggle
        )
        try:
            self.sw_priv_main._text_label.configure(wraplength=255, justify="left")
        except Exception:
            pass
        self.sw_priv_main.pack(anchor="w", fill="x", padx=12, pady=(10, 8))

        self.priv_sub_frame = ctk.CTkFrame(
            self.priv_box, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("chip"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        self.sw_priv_sub = ctk.CTkSwitch(
            self.priv_sub_frame, text=t("set_priv_sub"),
            font=("Segoe UI Semibold", 10),
            text_color=cfg.get_color("highlight"),
            progress_color=cfg.get_color("accent"),
            variable=self.priv_sub_var,
            command=self._on_priv_sub_toggle
        )
        try:
            self.sw_priv_sub._text_label.configure(wraplength=235, justify="left")
        except Exception:
            pass
        self.sw_priv_sub.pack(anchor="w", fill="x", padx=10, pady=8)
        self._sync_privacy_widgets()

        frm_right = ctk.CTkScrollableFrame(
            self, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        frm_right.grid(row=1, column=1, sticky="nsew", padx=(6, 0))

        r = cfg.get_radius("button")

        ctk.CTkLabel(
            frm_right, text=t("set_bg_title"), font=("Segoe UI", 12, "bold"),
            text_color=cfg.get_color("highlight")
        ).pack(anchor="w", padx=14, pady=(10, 8))

        bg_box = ctk.CTkFrame(
            frm_right, fg_color=cfg.get_color("bg_main"),
            corner_radius=cfg.get_radius("chip"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        bg_box.pack(fill="x", padx=14, pady=(0, 14))

        self.bg_preview_lbl = tk.Label(bg_box, bg=cfg.get_color("bg_main"), height=3, bd=0, highlightthickness=0)
        self.bg_preview_lbl.pack(fill="x", padx=10, pady=(10, 8))

        bg_btns = ctk.CTkFrame(bg_box, fg_color="transparent")
        bg_btns.pack(fill="x", padx=10, pady=(0, 10))
        bg_btns.grid_columnconfigure((0, 1), weight=3)
        bg_btns.grid_columnconfigure(2, weight=2)
        ctk.CTkButton(
            bg_btns, text=t("set_bg_img"), height=32, font=("Segoe UI Semibold", 10),
            fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
            corner_radius=r, command=self.pick_bg_image
        ).grid(row=0, column=0, sticky="ew", padx=(0, 3))
        ctk.CTkButton(
            bg_btns, text=t("set_bg_col"), height=32, font=("Segoe UI Semibold", 10),
            fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_main"),
            corner_radius=r, command=self.pick_bg_color
        ).grid(row=0, column=1, sticky="ew", padx=3)
        ctk.CTkButton(
            bg_btns, text=t("set_bg_reset"), height=32, font=("Segoe UI Semibold", 10),
            fg_color=cfg.get_color("danger"), corner_radius=r, command=self.reset_bg_custom
        ).grid(row=0, column=2, sticky="ew", padx=(3, 0))

        cur_tr = max(0, min(100, int(cfg.data.get("bg_transparency", 0) or 0)))
        cur_bl = max(0, min(100, int(cfg.data.get("bg_blur", 0) or 0)))

        tr_hdr = ctk.CTkFrame(bg_box, fg_color="transparent")
        tr_hdr.pack(fill="x", padx=12, pady=(2, 0))
        ctk.CTkLabel(tr_hdr, text=t("set_bg_transp"), font=("Segoe UI", 10, "bold"), text_color=cfg.get_color("text_muted")).pack(side="left")
        self.lbl_transp_val = ctk.CTkLabel(tr_hdr, text=f"{cur_tr}%", font=("Consolas", 11, "bold"), text_color=cfg.get_color("highlight"))
        self.lbl_transp_val.pack(side="right")

        self.sld_transp = ctk.CTkSlider(
            bg_box, from_=0, to=100, number_of_steps=100,
            progress_color=cfg.get_color("accent"), button_color=cfg.get_color("highlight"),
            command=self._on_transp_slide
        )
        self.sld_transp.set(cur_tr)
        self.sld_transp.pack(fill="x", padx=12, pady=(2, 8))

        bl_hdr = ctk.CTkFrame(bg_box, fg_color="transparent")
        bl_hdr.pack(fill="x", padx=12, pady=(2, 0))
        ctk.CTkLabel(bl_hdr, text=t("set_bg_blur"), font=("Segoe UI", 10, "bold"), text_color=cfg.get_color("text_muted")).pack(side="left")
        self.lbl_blur_val = ctk.CTkLabel(bl_hdr, text=f"{cur_bl}%", font=("Consolas", 11, "bold"), text_color=cfg.get_color("highlight"))
        self.lbl_blur_val.pack(side="right")

        self.sld_blur = ctk.CTkSlider(
            bg_box, from_=0, to=100, number_of_steps=100,
            progress_color=cfg.get_color("accent"), button_color=cfg.get_color("highlight"),
            command=self._on_blur_slide
        )
        self.sld_blur.set(cur_bl)
        self.sld_blur.pack(fill="x", padx=12, pady=(2, 12))
        self._update_bg_preview()

        ctk.CTkLabel(frm_right, text=t("dev_tools"), font=("Segoe UI", 12, "bold"), text_color=cfg.get_color("text_main")).pack(anchor="w", padx=14, pady=(6, 8))

        # Opções em Desenvolvimento (Beta) launcher card
        beta_card = ctk.CTkFrame(
            frm_right,
            fg_color=cfg.get_color("bg_main"),
            corner_radius=cfg.get_radius("chip"),
            border_width=cfg.get_border_width(),
            border_color=cfg.get_color("accent") if cfg.is_beta_studio_ui() else cfg.get_color("border"),
        )
        beta_card.pack(fill="x", padx=14, pady=(2, 8))
        beta_top = ctk.CTkFrame(beta_card, fg_color="transparent")
        beta_top.pack(fill="x", padx=12, pady=(8, 4))
        ctk.CTkLabel(
            beta_top, text=t("beta_title"), font=("Segoe UI Semibold", 11),
            text_color=cfg.get_color("text_main"),
        ).pack(side="left")
        ctk.CTkLabel(
            beta_top,
            text=t("beta_badge_on") if cfg.is_beta_studio_ui() else t("beta_badge_off"),
            font=("Consolas", 9, "bold"),
            text_color=cfg.get_color("success") if cfg.is_beta_studio_ui() else cfg.get_color("text_muted"),
        ).pack(side="right")
        ctk.CTkButton(
            beta_card, text=t("beta_open_btn"), font=("Segoe UI Semibold", 11),
            fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
            text_color="#FFFFFF", height=32, corner_radius=r,
            command=self.open_beta_options,
        ).pack(fill="x", padx=12, pady=(2, 10))

        if cfg.beta_show_patch_panel():
            self.patch_panel = PatchStatusPanel(frm_right, self.app)
            self.patch_panel.pack(fill="x", padx=14, pady=(0, 8))
        else:
            self.patch_panel = None

        ctk.CTkButton(
            frm_right, text=t("roadmap_btn"), font=("Segoe UI Semibold", 11),
            fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
            height=34, corner_radius=r, command=self.open_roadmap
        ).pack(fill="x", padx=14, pady=4)

        ctk.CTkButton(
            frm_right, text=t("set_rate"), font=("Segoe UI Semibold", 11),
            fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
            height=34, corner_radius=r,
            command=self.open_rate_form
        ).pack(fill="x", padx=14, pady=4)

        ctk.CTkButton(
            frm_right, text=t("fb_btn"), font=("Segoe UI Semibold", 11),
            fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
            text_color="#FFFFFF",
            height=34, corner_radius=r,
            command=self.open_feedback
        ).pack(fill="x", padx=14, pady=4)

        self.my_fb_panel = MyFeedbacksPanel(frm_right, self.app, compact=True)
        self.my_fb_panel.pack(fill="x", padx=14, pady=(6, 10))

        ctk.CTkButton(
            frm_right, text=t("debug_btn"), font=("Consolas", 11, "bold"),
            fg_color=cfg.get_color("bg_main"), hover_color=cfg.get_hover("card_hover", "bg_main"),
            border_width=1, border_color=cfg.get_color("warning"),
            text_color=cfg.get_color("warning"),
            height=34, corner_radius=r, command=self.open_debug
        ).pack(fill="x", padx=14, pady=4)

        ctk.CTkButton(
            frm_right, text=t("dev_apa_sim"), font=("Segoe UI Semibold", 11),
            fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_main"),
            height=34, corner_radius=r, command=self.make_apa_test
        ).pack(fill="x", padx=14, pady=4)

        ctk.CTkButton(
            frm_right, text=t("set_log"), font=("Segoe UI Semibold", 11),
            fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_main"),
            height=34, corner_radius=r, command=self.export_log
        ).pack(fill="x", padx=14, pady=(4, 14))

    def _sync_privacy_widgets(self):
        mode = telemetry.get_mode()
        self.priv_main_var.set(mode == "full")
        if mode == "minimal":
            self.priv_sub_var.set(True)
            self.priv_sub_frame.pack(fill="x", padx=12, pady=(0, 10))
        else:
            self.priv_sub_var.set(False)
            self.priv_sub_frame.pack_forget()

    def _on_priv_main_toggle(self):
        if self.priv_main_var.get():
            sound_fx.play_click()
            telemetry.set_mode("full")
            self._sync_privacy_widgets()
            return

        # Keep switch visually enabled until user decides inside the confirmation pop-up
        self.priv_main_var.set(True)
        TelemetryConfirmModal(
            self.app,
            on_enable_minimal=self._apply_minimal_telemetry,
            on_keep=self._sync_privacy_widgets,
            on_disable_all=self._apply_disable_all_telemetry
        )

    def _on_priv_sub_toggle(self):
        if self.priv_sub_var.get():
            sound_fx.play_click()
            telemetry.set_mode("minimal")
            self._sync_privacy_widgets()
            return

        # Trying to disable the sub-option displays the same confirmation pop-up
        self.priv_sub_var.set(True)
        TelemetryConfirmModal(
            self.app,
            on_enable_minimal=self._apply_minimal_telemetry,
            on_keep=self._sync_privacy_widgets,
            on_disable_all=self._apply_disable_all_telemetry
        )

    def _apply_minimal_telemetry(self):
        telemetry.set_mode("minimal")
        self._sync_privacy_widgets()

    def _apply_disable_all_telemetry(self):
        telemetry.set_mode("off")
        self._sync_privacy_widgets()

    def open_beta_options(self):
        sound_fx.play_click()
        open_beta_options_modal(self.app)

    def open_debug(self):
        sound_fx.play_click()
        open_debug_modal(self.app)

    def open_roadmap(self):
        sound_fx.play_click()
        ChangelogTimelineModal(self.app)

    def destroy(self):
        if getattr(self, "_bg_commit_job", None):
            try:
                self.after_cancel(self._bg_commit_job)
            except Exception:
                pass
            self._bg_commit_job = None
        super().destroy()

    def open_rate_form(self):
        sound_fx.play_click()
        webbrowser.open("https://docs.google.com/forms/d/e/1FAIpQLSdV8WZMSQGHtGOnhsdI1mxxAwzIdifNLrkBN1adfvRR9vDkYQ/viewform?usp=publish-editor")

    def open_feedback(self):
        sound_fx.play_click()
        FeedbackModal(self.app, on_sent=self._refresh_my_feedbacks)

    def _refresh_my_feedbacks(self):
        try:
            if hasattr(self, "my_fb_panel") and self.my_fb_panel and self.my_fb_panel.winfo_exists():
                self.my_fb_panel.refresh_async()
        except Exception:
            pass

    def refresh(self):
        self._refresh_my_feedbacks()
        try:
            if getattr(self, "patch_panel", None) and self.patch_panel.winfo_exists():
                self.patch_panel.render_local()
        except Exception:
            pass

    def _update_bg_preview(self):
        try:
            c_img = str(cfg.data.get("custom_bg_image", "") or "")
            blur_v = int(cfg.data.get("bg_blur", 0) or 0)
            transp_v = int(cfg.data.get("bg_transparency", 0) or 0)
            if _BG_PIL_OK and c_img and os.path.exists(c_img):
                with _BgPILImage.open(c_img) as im:
                    prev = im.convert("RGB").resize((360, 52), _BG_RESAMPLE_BILINEAR)
                if blur_v > 0:
                    prev = prev.filter(_BgPILFilter.GaussianBlur(radius=blur_v * 0.16))
                if transp_v > 0:
                    prev = _BgPILEnhance.Brightness(prev).enhance(max(0.35, 1.0 - transp_v * 0.005))
                self._preview_photo = _BgPILTk.PhotoImage(prev)
                self.bg_preview_lbl.configure(image=self._preview_photo, height=52, bg=cfg.get_color("bg_main"))
            else:
                self._preview_photo = None
                self.bg_preview_lbl.configure(image="", height=2, bg=cfg.get_color("bg_main"))
        except Exception:
            pass

    def _schedule_bg_commit(self, rebuild=False):
        if self._bg_commit_job:
            try:
                self.after_cancel(self._bg_commit_job)
            except Exception:
                pass

        def _commit():
            self._bg_commit_job = None
            if not self.winfo_exists() or not self.app.winfo_exists():
                return
            cfg.invalidate_palette()
            cfg.save()
            self.app.apply_window_effects(live_alpha_only=False)
            self._update_bg_preview()
            if rebuild:
                self.app.refresh_all_ui()
            else:
                self.app.configure(fg_color=cfg.get_color("bg_main"))
                if hasattr(self.app, "sb") and self.app.sb.winfo_exists():
                    self.app.sb.configure(fg_color=cfg.get_color("bg_sidebar"), border_color=cfg.get_color("border"))

        self._bg_commit_job = self.after(200, _commit)

    def _on_transp_slide(self, val):
        iv = max(0, min(100, int(round(float(val)))))
        self.lbl_transp_val.configure(text=f"{iv}%")
        cfg.data["bg_transparency"] = iv
        cfg.invalidate_palette()
        self.app.apply_window_effects(live_alpha_only=True)
        self._schedule_bg_commit(rebuild=False)

    def _on_blur_slide(self, val):
        iv = max(0, min(100, int(round(float(val)))))
        self.lbl_blur_val.configure(text=f"{iv}%")
        cfg.data["bg_blur"] = iv
        cfg.invalidate_palette()
        self._update_bg_preview()
        self._schedule_bg_commit(rebuild=False)

    def pick_bg_image(self):
        sound_fx.play_click()
        fp = filedialog.askopenfilename(
            filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp")]
        )
        if not fp or not os.path.exists(fp):
            return
        ext = os.path.splitext(fp)[1].lower() or ".png"
        dst = os.path.join(APP_DATA_DIR, f"custom_bg{ext}")
        try:
            shutil.copy2(fp, dst)
            cfg.data["custom_bg_image"] = dst
            cfg.data["custom_bg_color"] = ""
            cfg.save()
            sound_fx.play_success()
            self.app.after(30, self.app.refresh_all_ui)
        except Exception:
            sound_fx.play_error()

    def pick_bg_color(self):
        sound_fx.play_click()
        chosen = colorchooser.askcolor(color=cfg.get_color("bg_main"))
        if chosen and chosen[1]:
            cfg.data["custom_bg_color"] = chosen[1]
            cfg.data["custom_bg_image"] = ""
            cfg.save()
            sound_fx.play_success()
            self.app.after(30, self.app.refresh_all_ui)

    def reset_bg_custom(self):
        sound_fx.play_click()
        cfg.data["custom_bg_color"] = ""
        cfg.data["custom_bg_image"] = ""
        cfg.data["bg_transparency"] = 0
        cfg.data["bg_blur"] = 0
        cfg.save()
        self.app.apply_window_effects(live_alpha_only=False)
        self.app.after(30, self.app.refresh_all_ui)

    def make_apa_test(self):
        sound_fx.play_click()
        p = APAManager.create_fake_vhd()
        if p:
            sound_fx.play_success()
            messagebox.showinfo(t("success"), f"Created APA image:\n{p}")

    def export_log(self):
        sound_fx.play_click()
        p = sys_logger.export()
        if p:
            sound_fx.play_success()
            messagebox.showinfo(t("success"), f"{t('set_log')}:\n{p}")


class _LazyPageMap(dict):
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


class MainApp(ctk.CTk):
    _PS2M_V4_NATIVE = True

    def __init__(self):
        super().__init__()
        try:
            self.withdraw()
        except Exception:
            pass
        self.title(f"PS2 Manager {APP_VERSION.lower()}")
        sw = max(920, self.winfo_screenwidth())
        sh = max(620, self.winfo_screenheight())
        w_init, h_init = min(1080, sw - 40), min(720, sh - 60)
        x_init = max(0, (sw - w_init) // 2)
        y_init = max(0, (sh - h_init) // 2)
        self.geometry(f"{w_init}x{h_init}+{x_init}+{y_init}")
        self.minsize(920, 620)
        self.configure(fg_color=cfg.get_color("bg_main"))

        self.library = LibraryManager()
        self.cur = None
        self.cur_key = None
        self._active_nav_key = None
        self.last_usb = -1
        self.active_transfers = 0
        self.active_downloads = 0
        self._anim_job = None
        self._usb_job = None
        self._usb_probing = False
        self._lib_syncing = False
        self._prewarm_job = None
        self._bg_resize_job = None
        self.setup_frame = None
        self._news_checked = False
        self._news_overlay = None
        self._remote_client = None
        self._remote_queue: queue.Queue = queue.Queue()
        self._remote_poll_job = None
        self._last_remote_state = None
        self._block_overlay = None
        self._patch_overlay = None
        self._maint_view = None
        self._showing_maint = False
        self._disabled_tabs: set[str] = set()
        self._tab_busy_counts: dict[str, int] = {}
        self._tab_grace_set: set[str] = set()
        self._bg_wall_lbl = None
        self._bg_wall_photo = None
        self._bg_wall_sig = None
        self._snow_ctrl = ChristmasSnowController(self)

        self._install_global_error_hooks()
        self.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.bind("<Configure>", self._on_root_configure)
        self.bind_all("<Control-k>", self._on_shortcut_cmd_palette)
        self.bind_all("<Control-K>", self._on_shortcut_cmd_palette)
        self.bind_all("<F5>", self._on_shortcut_refresh)
        self.bind_all("<Control-comma>", self._on_shortcut_settings)
        telemetry.start()
        self.after(40, self.start_remote_control)

        if not cfg.data.get("setup_done", False):
            sys_logger.set_active_tab("setup")
            self.setup_frame = SetupFrame(self, self)
        else:
            self.build_main_ui()
            self.after(300, self.check_interrupted_transfer)
            self.after(120, self.check_remote_news)

        # Atomic first-frame reveal: flush complete layout while withdrawn so Windows
        # paints the fully styled frame on the very first visible millisecond (zero blank flash).
        try:
            sync_ctk_layout(self)
            apply_window_icon(self)
            self.apply_window_effects(live_alpha_only=False)
            self.update_idletasks()
            self.deiconify()
            self.lift()
            sync_ctk_layout(self)
        except Exception:
            try:
                self.deiconify()
            except Exception:
                pass
        self.after(30, lambda: self.apply_window_effects(live_alpha_only=False))
        self.after(80, lambda: apply_window_icon(self))
        self.after(140, sound_fx.play_startup)
        sys_logger.log_event("BOOT", "Janela principal pronta para exibicao", setup_done=bool(cfg.data.get("setup_done", False)))

    def _install_global_error_hooks(self):
        app_ref = self

        def _sys_hook(exc_type, exc_val, exc_tb):
            if issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
                return
            tb_txt = "".join(traceback.format_exception(exc_type, exc_val, exc_tb))
            report_critical_error(app_ref, f"Crash Crítico ({exc_type.__name__})", exc_val, tb_txt, is_fatal=False)

        def _thread_hook(args):
            if issubclass(args.exc_type, (KeyboardInterrupt, SystemExit)):
                return
            tb_txt = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
            th_name = getattr(args.thread, "name", "BackgroundThread")
            report_critical_error(app_ref, f"Falha na Thread ({th_name})", args.exc_value, tb_txt, is_fatal=False)

        sys.excepthook = _sys_hook
        if hasattr(threading, "excepthook"):
            threading.excepthook = _thread_hook

    def report_callback_exception(self, exc, val, tb):
        if issubclass(exc, (KeyboardInterrupt, SystemExit)):
            return
        if is_stale_tk_error(val):
            sys_logger.log(f"Ignored stale widget TclError: {val}", "WARN", "UI_GUARD")
            return
        tb_txt = "".join(traceback.format_exception(exc, val, tb))
        report_critical_error(self, f"Erro Crítico na Interface ({exc.__name__})", val, tb_txt, is_fatal=False)

    def apply_window_effects(self, live_alpha_only=False):
        try:
            transp = max(0, min(100, int(cfg.data.get("bg_transparency", 0) or 0)))
            alpha = 1.0 if transp <= 0 else round(1.0 - (transp / 100.0) * 0.88, 3)
            self.attributes("-alpha", alpha)
        except Exception:
            pass

        if live_alpha_only:
            return

        if sys.platform == "win32":
            try:
                from scripts.platform_profile import USE_WIN10_DWM_EFFECTS, is_runtime_windows_8
                use_dwm = bool(USE_WIN10_DWM_EFFECTS) and not is_runtime_windows_8()
            except Exception:
                use_dwm = True
            if use_dwm:
                try:
                    hwnd = ctypes.windll.user32.GetParent(self.winfo_id()) or self.winfo_id()
                    is_dark = ctypes.c_int(0 if (cfg.data.get("theme") == "Light" and not cfg.is_christmas_mode()) else 1)
                    for attr_id in (20, 19):
                        try:
                            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr_id, ctypes.byref(is_dark), 4)
                        except Exception:
                            pass
                    blur_pct = max(0, min(100, int(cfg.data.get("bg_blur", 0) or 0)))
                    backdrop_type = ctypes.c_int(1 if blur_pct <= 0 else (2 if blur_pct < 50 else 3))
                    try:
                        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 38, ctypes.byref(backdrop_type), 4)
                    except Exception:
                        pass
                except Exception:
                    pass

        self._render_custom_wallpaper()

    def _render_custom_wallpaper(self):
        c_img = str(cfg.data.get("custom_bg_image", "") or "").strip()
        if not (_BG_PIL_OK and c_img and os.path.exists(c_img)):
            if self._bg_wall_lbl is not None and self._bg_wall_lbl.winfo_exists():
                self._bg_wall_lbl.place_forget()
            self._bg_wall_sig = None
            return

        w = max(320, self.winfo_width())
        h = max(240, self.winfo_height())
        blur_pct = max(0, min(100, int(cfg.data.get("bg_blur", 0) or 0)))
        sig = (c_img, w // 16, h // 16, blur_pct)
        if sig == self._bg_wall_sig:
            return
        try:
            with _BgPILImage.open(c_img) as im:
                wall = im.convert("RGB").resize((w, h), _BG_RESAMPLE_BILINEAR)
            if blur_pct > 0:
                wall = wall.filter(_BgPILFilter.GaussianBlur(radius=blur_pct * 0.32))
            wall = _BgPILEnhance.Brightness(wall).enhance(0.55)
            self._bg_wall_photo = _BgPILTk.PhotoImage(wall)
            if self._bg_wall_lbl is None or not self._bg_wall_lbl.winfo_exists():
                self._bg_wall_lbl = tk.Label(self, bd=0, highlightthickness=0, bg=cfg.get_color("bg_main"))
            self._bg_wall_lbl.configure(image=self._bg_wall_photo)
            self._bg_wall_lbl.place(x=0, y=0, relwidth=1.0, relheight=1.0)
            self._bg_wall_lbl.lower()
            self._bg_wall_sig = sig
        except Exception:
            pass

    def _on_root_configure(self, event):
        if event.widget is self and cfg.data.get("custom_bg_image"):
            if self._bg_resize_job is not None:
                try:
                    self.after_cancel(self._bg_resize_job)
                except Exception:
                    pass
            self._bg_resize_job = self.after(90, self._render_custom_wallpaper)

    def build_main_ui(self):
        old_cur_key = self.cur_key
        self._maint_view = None
        self._showing_maint = False
        self._active_nav_key = None
        if self._prewarm_job is not None:
            try:
                self.after_cancel(self._prewarm_job)
            except Exception:
                pass
            self._prewarm_job = None
        if self._anim_job:
            try:
                self.after_cancel(self._anim_job)
            except Exception:
                pass
            self._anim_job = None

        with freeze_redraw(self):
            self._build_main_ui_inner(old_cur_key)

        if self._usb_job is None:
            self.monitor_usb()

        if self._news_overlay and self._news_overlay.winfo_exists():
            self._news_overlay.lift()
        if self._patch_overlay and self._patch_overlay.winfo_exists():
            self._patch_overlay.lift()
        if self._block_overlay and self._block_overlay.winfo_exists():
            self._block_overlay.lift()

        self.apply_window_effects(live_alpha_only=False)
        if getattr(self, "_snow_ctrl", None) is not None:
            self.after(120, self._snow_ctrl.sync)

    def _schedule_idle_prewarm(self):
        # Intentionally disabled in V1.11: instantiating CTkScrollableFrame pages offscreen
        # before they are mapped locked their internal canvas width to 200px (causing half-cut tabs).
        return

    def _on_shortcut_cmd_palette(self, _e=None):
        if getattr(self, "_studio_beta_active", False) or cfg.beta_keyboard_shortcuts():
            if self.setup_frame is None:
                toggle_studio_command_palette(self)
                return "break"

    def _on_shortcut_refresh(self, _e=None):
        if cfg.beta_keyboard_shortcuts() and self.setup_frame is None:
            UsbDetector.get_removable_drives(force=True)
            self.library.sync_drives(force=True)
            self.refresh_all()
            NotificationPopup(self, t("studio_refreshed"), "info")
            return "break"

    def _on_shortcut_settings(self, _e=None):
        if cfg.beta_keyboard_shortcuts() and self.setup_frame is None:
            self.show("settings")
            return "break"

    def _build_main_ui_inner(self, old_cur_key):
        if cfg.is_beta_studio_ui():
            build_studio_beta_shell(self, old_cur_key)
        else:
            build_v4_main_ui_inner(
                self,
                old_cur_key,
                {
                    "GamesPage": GamesPage,
                    "UnifiedInstallPage": UnifiedInstallPage,
                    "SettingsPage": SettingsPage,
                },
            )

    def begin_tab_task(self, tab_key: str):
        if not tab_key:
            return
        self._tab_busy_counts[tab_key] = int(self._tab_busy_counts.get(tab_key, 0)) + 1

    def end_tab_task(self, tab_key: str):
        if not tab_key:
            return
        cur = max(0, int(self._tab_busy_counts.get(tab_key, 0)) - 1)
        self._tab_busy_counts[tab_key] = cur
        if cur == 0:
            self.after(120, lambda tk=tab_key: self.on_tab_idle_check(tk))

    def is_tab_busy(self, tab_key: str) -> bool:
        if not tab_key:
            return False
        if int(self._tab_busy_counts.get(tab_key, 0)) > 0:
            return True
        if tab_key == "iso_dl" and getattr(self, "active_downloads", 0) > 0:
            return True
        if tab_key in ("install", "archive_install") and (getattr(self, "active_transfers", 0) > 0 or TransferLockManager.is_busy()):
            return True
        return False

    def on_tab_idle_check(self, tab_key: str):
        """Called when a tab finishes all active user operations."""
        if not self.winfo_exists():
            return
        if self.is_tab_busy(tab_key):
            return
        if tab_key in self._disabled_tabs:
            self._tab_grace_set.discard(tab_key)
            if self.cur_key == tab_key and not self._showing_maint:
                self._refresh_current_tab_maintenance()

    def _should_show_maintenance(self, nav_key: str) -> bool:
        if not nav_key or nav_key not in self._disabled_tabs:
            return False
        if self.is_tab_busy(nav_key):
            return False
        if nav_key in self._tab_grace_set:
            return False
        return True

    def _ensure_maint_view(self):
        if self._maint_view is None or not self._maint_view.winfo_exists():
            self._maint_view = TabMaintenanceView(self.content)
        return self._maint_view

    def _refresh_current_tab_maintenance(self):
        if not self.winfo_exists() or not hasattr(self, "content") or not self.cur_key:
            return
        nav_key = self.cur_key
        want_maint = self._should_show_maintenance(nav_key)
        if want_maint and not self._showing_maint:
            with freeze_redraw(self):
                if self.cur:
                    if isinstance(self.cur, IsoDownloadBrowserPage):
                        self.cur._sync_browser_visibility(False)
                    try:
                        self.cur.grid_remove()
                    except Exception:
                        pass
                    try:
                        self.cur.place_forget()
                    except Exception:
                        pass
                mv = self._ensure_maint_view()
                btn_txt = self.btns[nav_key].cget("text").strip() if nav_key in self.btns else nav_key
                mv.set_tab_label(btn_txt)
                mv.grid(row=0, column=0, sticky="nsew")
                mv.lift()
                sync_ctk_layout(mv)
            self._showing_maint = True
        elif not want_maint and self._showing_maint:
            with freeze_redraw(self):
                if self._maint_view and self._maint_view.winfo_exists():
                    try:
                        self._maint_view.grid_remove()
                    except Exception:
                        pass
                    try:
                        self._maint_view.place_forget()
                    except Exception:
                        pass
                self._showing_maint = False
                target_page = self.pages.get(nav_key)
                if target_page:
                    self.cur = target_page
                    self.cur.grid(row=0, column=0, sticky="nsew")
                    getattr(self.cur, "refresh", lambda: None)()
                    sync_ctk_layout(self.cur)

    def start_remote_control(self):
        if self._remote_client is not None:
            return
        self._remote_client = RemoteControlClient(
            on_state_change=lambda st: self._remote_queue.put(st)
        )
        self._remote_client.start()
        self._poll_remote_queue()

    def _poll_remote_queue(self):
        self._remote_poll_job = None
        if not self.winfo_exists():
            return
        latest = None
        while True:
            try:
                latest = self._remote_queue.get_nowait()
            except queue.Empty:
                break
        if latest is not None:
            self._last_remote_state = latest
            self._apply_remote_state(latest)
        if self.winfo_exists():
            self._remote_poll_job = self.after(70, self._poll_remote_queue)

    def _apply_remote_state(self, state: dict):
        if not self.winfo_exists() or not isinstance(state, dict):
            return

        # 1. App Block (highest priority — overrides everything)
        blk = state.get("block")
        if blk and blk.get("active"):
            msg = str(blk.get("message") or t("blk_default_msg"))
            if self._news_overlay and self._news_overlay.winfo_exists():
                self._news_overlay.destroy()
                self._news_overlay = None
            IsoDownloadBrowserPage.set_all_modal_hidden(True)
            if self._block_overlay is None or not self._block_overlay.winfo_exists():
                sound_fx.play_error()
                self._block_overlay = AppBlockedOverlay(self, msg)
                self._block_overlay.place(relx=0.0, rely=0.0, relwidth=1.0, relheight=1.0)
                self._block_overlay.lift()
                try:
                    if self.state() == "iconic":
                        self.deiconify()
                    self.lift()
                except Exception:
                    pass
            else:
                self._block_overlay.update_message(msg)
                self._block_overlay.lift()
        else:
            if self._block_overlay is not None:
                try:
                    if self._block_overlay.winfo_exists():
                        self._block_overlay.destroy()
                except Exception:
                    pass
                self._block_overlay = None
                if not (self._patch_overlay and self._patch_overlay.winfo_exists()):
                    IsoDownloadBrowserPage.set_all_modal_hidden(False)

        # 2. Patch prompt (suppressed while SetupFrame is active — fresh installs already auto-patch in standalone window BEFORE Setup!)
        setup_active = bool(self.setup_frame is not None and self.setup_frame.winfo_exists())
        patch_meta = None if setup_active else state.get("patch")
        if patch_meta and int(patch_meta.get("id", 0) or 0) > 0:
            pid = int(patch_meta["id"])
            if self._news_overlay and self._news_overlay.winfo_exists():
                self._news_overlay.destroy()
                self._news_overlay = None
            IsoDownloadBrowserPage.set_all_modal_hidden(True)
            if self._patch_overlay is None or not self._patch_overlay.winfo_exists():
                sound_fx.play_warning()
                self._patch_overlay = MandatoryPatchOverlay(self, patch_meta)
                self._patch_overlay.place(relx=0.0, rely=0.0, relwidth=1.0, relheight=1.0)
                self._patch_overlay.lift()
            elif self._patch_overlay.patch_id != pid and not self._patch_overlay.is_downloading:
                self._patch_overlay.destroy()
                self._patch_overlay = MandatoryPatchOverlay(self, patch_meta)
                self._patch_overlay.place(relx=0.0, rely=0.0, relwidth=1.0, relheight=1.0)
                self._patch_overlay.lift()
            if self._block_overlay and self._block_overlay.winfo_exists():
                self._block_overlay.lift()
        else:
            if self._patch_overlay is not None and not self._patch_overlay.is_downloading:
                try:
                    if self._patch_overlay.winfo_exists():
                        self._patch_overlay.destroy()
                except Exception:
                    pass
                self._patch_overlay = None
                if not (self._block_overlay and self._block_overlay.winfo_exists()):
                    IsoDownloadBrowserPage.set_all_modal_hidden(False)

        # 3. Notices (instant show & instant dismiss when cleared remotely)
        notice = state.get("notice")
        if not notice:
            if self._news_overlay and self._news_overlay.winfo_exists():
                try:
                    self._news_overlay.destroy()
                except Exception:
                    pass
                self._news_overlay = None
        elif (
            self.setup_frame is None
            and not (self._block_overlay and self._block_overlay.winfo_exists())
            and not (self._patch_overlay and self._patch_overlay.winfo_exists())
        ):
            if RemoteNoticeClient._claim_dispatch(notice):
                self._show_remote_news(notice)

        # 4. Per-Tab Maintenance (protects active tab & any tab running tasks!)
        new_disabled = set(state.get("disabled_tabs") or ())
        newly_disabled = new_disabled - self._disabled_tabs
        re_enabled = self._disabled_tabs - new_disabled
        for tk_en in re_enabled:
            self._tab_grace_set.discard(tk_en)
        if self.cur_key and self.cur_key in newly_disabled and not self._showing_maint:
            # User is currently inside this tab right when dev disabled it -> do not kick out
            self._tab_grace_set.add(self.cur_key)
        self._disabled_tabs = new_disabled
        self._refresh_current_tab_maintenance()

    def check_remote_news(self):
        if self.setup_frame is not None:
            return
        if self._remote_client is None:
            self.start_remote_control()
        if self._last_remote_state is not None:
            self._apply_remote_state(self._last_remote_state)
        if not self._news_checked:
            self._news_checked = True
            dispatch = lambda notice: self.after(0, lambda n=notice: self._show_remote_news(n))
            RemoteNoticeClient.fetch_gist_fallback_async(dispatch)

    def _show_remote_news(self, notice: dict):
        if not notice or not self.winfo_exists() or (self.setup_frame is not None):
            return
        news_id = int(notice.get("id", 0) or 0)
        prev_backdrop = None
        if self._news_overlay and self._news_overlay.winfo_exists():
            if getattr(self._news_overlay, "news_id", 0) == news_id:
                return
            prev_backdrop = getattr(self._news_overlay, "_base_dim_pil", None)
            self._news_overlay.destroy()
            self._news_overlay = None
            self.update_idletasks()
        try:
            if self.state() == "iconic":
                self.deiconify()
                self.update()
            self.lift()
            self.attributes("-topmost", True)
            self.after(220, lambda: self.attributes("-topmost", False) if self.winfo_exists() else None)
        except Exception:
            pass
        self._news_overlay = NewsOverlayModal(self, notice, base_dim_pil=prev_backdrop)

    def _build_optical_disc_page(self):
        return StudioOpticalDiscPage(self.content, self)

    def _build_disk_ops_page(self):
        return StudioDiskOpsPage(self.content, self)

    def _build_apa_page(self):
        return StudioApaPage(self.content, self)

    def enter_more_tools(self, play_snd=True):
        pass

    def exit_more_tools(self):
        self.show("dash", play_snd=False)

    def _update_sidebar_status(self, usb_count: int):
        if getattr(self, "_studio_beta_active", False):
            studio_update_status(self, usb_count)
        else:
            v4_update_sidebar_status(self, usb_count)

    def _sync_library_async(self):
        if self._lib_syncing:
            return
        self._lib_syncing = True

        def _bg():
            try:
                before = len(self.library.games)
                self.library.sync_drives(force=False)
                if len(self.library.games) != before and self.winfo_exists():
                    self.after(0, self.refresh_all)
            except Exception:
                pass
            finally:
                self._lib_syncing = False

        threading.Thread(target=_bg, name="PS2Manager-LibSync", daemon=True).start()

    def show(self, k, play_snd=True):
        if getattr(self, "_studio_beta_active", False):
            studio_show_tab(self, k, play_snd=play_snd)
        else:
            v4_show_tab(self, k, play_snd=play_snd)

    def refresh_all_ui(self):
        snow_ctl = getattr(self, "_snow_ctrl", None)
        if snow_ctl is not None:
            try:
                snow_ctl.set_paused(True)
            except Exception:
                pass
        with freeze_redraw(self):
            cfg.apply_theme()
            self.configure(fg_color=cfg.get_color("bg_main"))
            if hasattr(self, 'setup_frame') and self.setup_frame:
                self.setup_frame.configure(fg_color=cfg.get_color("bg_main"))
            else:
                self.build_main_ui()
            sync_ctk_layout(self)
        if snow_ctl is not None:
            self.after(140, lambda: (snow_ctl.set_paused(False), snow_ctl.sync()) if self.winfo_exists() else None)

    def force_close_app(self, play_close_sound: bool = False):
        if getattr(self, "_closing_in_progress", False):
            return
        self._closing_in_progress = True

        for job_attr in ("_remote_poll_job", "_usb_job", "_prewarm_job", "_bg_resize_job", "_anim_job"):
            job_id = getattr(self, job_attr, None)
            if job_id is not None:
                try:
                    self.after_cancel(job_id)
                except Exception:
                    pass
                setattr(self, job_attr, None)

        if play_close_sound:
            try:
                sound_fx.play_close()
            except Exception:
                pass

        # Hide window immediately so closing feels instant and never appears frozen
        try:
            self.withdraw()
        except Exception:
            pass

        if getattr(self, "_snow_ctrl", None) is not None:
            try:
                self._snow_ctrl.stop()
            except Exception:
                pass
        if self._remote_client is not None:
            try:
                self._remote_client.stop()
            except Exception:
                pass
        try:
            IsoDownloadBrowserPage.shutdown_all()
        except Exception:
            pass

        def _bg_cleanup():
            try:
                telemetry.shutdown()
            except Exception:
                pass

        threading.Thread(target=_bg_cleanup, name="PS2Manager-ExitCleanup", daemon=True).start()

        delay_ms = 420 if play_close_sound else 260
        try:
            self.after(delay_ms, lambda: os._exit(0))
        except Exception:
            time.sleep(delay_ms / 1000.0)
            os._exit(0)

    def on_closing(self):
        if self._block_overlay and self._block_overlay.winfo_exists():
            self.force_close_app(play_close_sound=True)
            return
        if self._patch_overlay and self._patch_overlay.winfo_exists() and self._patch_overlay.is_downloading:
            sound_fx.play_error()
            messagebox.showwarning(t("warning"), t("msg_download_warn"))
            return
        if getattr(self, "active_downloads", 0) > 0:
            sound_fx.play_error()
            messagebox.showwarning(t("warning"), t("msg_download_warn"))
            return
        if TransferLockManager.is_busy() or self.active_transfers > 0:
            sound_fx.play_error()
            messagebox.showwarning(t("warning"), t("msg_corruption_warn"))
            return
        self.force_close_app(play_close_sound=True)

    def check_interrupted_transfer(self):
        lock_file = os.path.join(APP_DATA_DIR, "active_transfer.lock")
        if os.path.exists(lock_file):
            sound_fx.play_warning()
            if messagebox.askyesno(t("recovery_title"), t("recovery_msg")):
                try:
                    os.remove(lock_file)
                except Exception:
                    pass
                self.show("install")
            else:
                try:
                    os.remove(lock_file)
                except Exception:
                    pass

    def refresh_all(self):
        active_pages = self.pages.instantiated() if hasattr(self.pages, "instantiated") else list(set(self.pages.values()))
        for p in active_pages:
            getattr(p, "refresh", lambda: None)()

    def _apply_usb_count(self, c: int):
        try:
            if not self.winfo_exists():
                return
            self._update_sidebar_status(c)
            if self.last_usb != -1 and c != self.last_usb:
                sound_fx.play_usb(connected=(c > self.last_usb))
                if c > self.last_usb:
                    NotificationPopup(self, t("notif_usb_connected"), "info")
                self.library.sync_drives(force=True)
                self.refresh_all()
            self.last_usb = c
        except Exception:
            pass

    def monitor_usb(self):
        if not self._usb_probing and not TransferLockManager.is_busy():
            self._usb_probing = True

            def _probe():
                try:
                    c = len(UsbDetector.get_removable_drives(force=True))
                    if self.winfo_exists():
                        self.after(0, lambda cnt=c: self._apply_usb_count(cnt))
                except Exception:
                    pass
                finally:
                    self._usb_probing = False

            threading.Thread(target=_probe, daemon=True).start()

        interval = 8000 if cfg.is_potato() else 3500
        self._usb_job = self.after(interval, self.monitor_usb)


if __name__ == "__main__":
    app = None
    try:
        # First-run & version-upgrade mini window ("Atualizando...") before Setup / MainApp
        if run_startup_auto_patch_check():
            sys.exit(0)
        app = MainApp()
        app.mainloop()
    except SystemExit:
        raise
    except Exception as _fatal_ex:
        _tb = traceback.format_exc()
        report_critical_error(app, "Fechamento Inesperado do Programa (Fatal)", _fatal_ex, _tb, is_fatal=True)
        sys.exit(1)
