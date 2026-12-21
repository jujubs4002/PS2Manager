from __future__ import annotations

import os
import shutil
import threading
import webbrowser
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox
import customtkinter as ctk

try:
    from PIL import (
        Image as _PILImg,
        ImageEnhance as _PILEnh,
        ImageFilter as _PILFlt,
        ImageTk as _PILTk,
    )
    _STUDIO_PIL_OK = True
    _RESAMPLE_LANCZOS = getattr(
        getattr(_PILImg, "Resampling", None), "LANCZOS", getattr(_PILImg, "LANCZOS", 1)
    )
    _RESAMPLE_BILINEAR = getattr(
        getattr(_PILImg, "Resampling", None), "BILINEAR", getattr(_PILImg, "BILINEAR", 2)
    )
except Exception:
    _STUDIO_PIL_OK = False
    _RESAMPLE_LANCZOS = 1
    _RESAMPLE_BILINEAR = 2

from scripts.core_backend import (
    APP_DATA_DIR,
    APP_VERSION,
    LZ4_SUPPORT,
    THEMES,
    cfg,
    format_size,
    freeze_redraw,
    get_res_path,
    open_path_in_file_manager,
    safe_widget_call,
    sound_fx,
    sync_ctk_layout,
    sys_logger,
    t,
    GameAnalyzer,
)
from scripts.tool_workers import (
    APAManager,
    ArchiveInstallWorker,
    ArtScraperWorker,
    BatchInstallWorker,
    CloneWorker,
    DriveManager,
    MigrationWorker,
    PCSX2Integration,
    PhysicalDriveRipper,
    SingleInstallWorker,
    USBUtilWorker,
    UsbDetector,
)
from scripts.ui_pages import (
    NotificationPopup,
    PageHeader,
    create_segmented_tabs,
)
from scripts.ui_modals import (
    ChangelogTimelineModal,
    GameDetailsModal,
    TelemetryConfirmModal,
)
from scripts.remote_control import (
    FeedbackModal,
    MyFeedbacksPanel,
    PatchStatusPanel,
    get_patch_status_summary,
    handle_operation_error,
)
from scripts.telemetry import telemetry
from scripts.ui_beta_menu import open_beta_options_modal
from scripts.ui_debug_menu import open_debug_modal


def _detect_pcsx2_exe() -> str:
    custom_p = str(cfg.data.get("custom_pcsx2_path", "") or "").strip()
    if custom_p and os.path.exists(custom_p):
        if os.path.isfile(custom_p):
            return custom_p
        if os.path.isdir(custom_p):
            for e in ("pcsx2-qt.exe", "pcsx2-qtx64.exe", "pcsx2.exe"):
                cand = os.path.join(custom_p, e)
                if os.path.isfile(cand):
                    return cand
    base = get_res_path("pcsx2")
    for e in ("pcsx2-qt.exe", "pcsx2-qtx64.exe", "pcsx2.exe"):
        cand = os.path.join(base, e)
        if os.path.isfile(cand):
            return cand
    return ""


def _find_local_cover_for_game(game_id: str) -> str:
    if not game_id or game_id == "Unknown":
        return ""
    opl_id = ArtScraperWorker.format_opl_id(game_id)
    repo_id = ArtScraperWorker.get_repo_id(game_id)
    candidates = []
    for d in UsbDetector.get_removable_drives(force=False):
        mp = d.get("mountpoint", "")
        if mp:
            art_dir = os.path.join(mp, "ART")
            for ext in (".jpg", ".png", ".jpeg"):
                candidates.append(os.path.join(art_dir, f"{opl_id}_COV{ext}"))
                candidates.append(os.path.join(art_dir, f"{repo_id}_COV{ext}"))
    pcsx2_cov = os.path.join(PCSX2Integration.get_pcsx2_docs_dir(), "covers")
    for ext in (".jpg", ".png", ".jpeg"):
        candidates.append(os.path.join(pcsx2_cov, f"{repo_id}{ext}"))
        candidates.append(os.path.join(pcsx2_cov, f"{opl_id}{ext}"))
    for p in candidates:
        if os.path.isfile(p):
            return p
    return ""


def _draw_ps2_case_art(canvas: tk.Canvas, game_id: str, media_type: str, region: str):
    """Handcrafted PS2 DVD/CD hardware spine & disc case graphic when no local cover exists."""
    canvas.delete("all")
    w = int(canvas.cget("width"))
    h = int(canvas.cget("height"))
    bg = cfg.get_color("bg_main")
    panel = cfg.get_color("card_base")
    brd = cfg.get_color("border")
    acc = cfg.get_color("accent")
    txt = cfg.get_color("text_main")
    mut = cfg.get_color("text_muted")

    canvas.configure(bg=bg)
    # Outer DVD keepcase frame
    canvas.create_rectangle(6, 6, w - 6, h - 6, fill=panel, outline=brd, width=1)
    # Classic PlayStation 2 top header strip (black + cobalt line)
    canvas.create_rectangle(7, 7, w - 7, 30, fill="#090B10", outline="")
    canvas.create_rectangle(7, 30, w - 7, 32, fill=acc, outline="")
    canvas.create_text(16, 19, text="PLAYSTATION 2", anchor="w", fill="#DCE6F5", font=("Segoe UI Semibold", 8))
    canvas.create_text(w - 14, 19, text=media_type or "DVD", anchor="e", fill=acc, font=("Consolas", 8, "bold"))

    # Minimal geometric optical disc silhouette in center
    cx, cy = w // 2, (h // 2) + 4
    r_out = min(w, h) // 4
    r_in = max(7, r_out // 3)
    canvas.create_oval(cx - r_out, cy - r_out, cx + r_out, cy + r_out, outline=brd, width=1, fill=bg)
    canvas.create_oval(cx - r_in, cy - r_in, cx + r_in, cy + r_in, outline=acc, width=1, fill=panel)

    # Bottom technical readout
    canvas.create_line(14, h - 34, w - 14, h - 34, fill=brd)
    canvas.create_text(16, h - 20, text=game_id or "NO-ID", anchor="w", fill=txt, font=("Consolas", 9, "bold"))
    canvas.create_text(w - 16, h - 20, text=(region or "---").upper(), anchor="e", fill=mut, font=("Consolas", 8))


# ==============================================================================
# 1. STUDIO DASHBOARD PAGE (Rebuilt from Scratch)
# ==============================================================================

class StudioDashboardPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._last_drives_sig = None
        self._last_stats_sig = None
        self._last_recent_sig = None
        compact = cfg.is_beta_compact()

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        def _hdr_actions(box):
            ctk.CTkButton(
                box,
                text=t("btn_refresh"),
                width=82,
                height=28,
                font=("Segoe UI", 10.5),
                fg_color=cfg.get_color("card_base"),
                hover_color=cfg.get_hover("card_hover", "card_base"),
                border_width=1,
                border_color=cfg.get_color("border"),
                text_color=cfg.get_color("text_main"),
                corner_radius=3,
                command=self._force_refresh,
            ).pack(side="left", padx=(0, 6))
            ctk.CTkButton(
                box,
                text=t("tab_archive_inst"),
                height=28,
                font=("Segoe UI Semibold", 10.5),
                fg_color=cfg.get_color("accent"),
                hover_color=cfg.get_hover("accent_hover", "accent"),
                text_color="#FFFFFF",
                corner_radius=3,
                command=lambda: self._jump("archive_install"),
            ).pack(side="left")

        PageHeader(
            self,
            t("tab_dash"),
            "",
            badge_text="",
            right_widget_builder=_hdr_actions,
        ).grid(row=0, column=0, sticky="ew", pady=(0, 8 if compact else 10))

        # Telemetry Hardware Strip (4 hairline-separated readouts)
        strip = ctk.CTkFrame(
            self,
            fg_color=cfg.get_color("card_base"),
            corner_radius=4,
            border_width=1,
            border_color=cfg.get_color("border"),
        )
        strip.grid(row=1, column=0, sticky="ew", pady=(0, 8 if compact else 10))
        strip.grid_columnconfigure((0, 2, 4, 6), weight=1)

        def _cell(col, label_txt, init_val, val_col):
            f = ctk.CTkFrame(strip, fg_color="transparent")
            f.grid(row=0, column=col, sticky="nsew", padx=14, pady=8 if compact else 10)
            ctk.CTkLabel(
                f, text=label_txt, font=("Consolas", 9),
                text_color=cfg.get_color("text_muted"), anchor="w"
            ).pack(anchor="w")
            v = ctk.CTkLabel(
                f, text=init_val, font=("Consolas", 16 if compact else 17, "bold"),
                text_color=val_col, anchor="w"
            )
            v.pack(anchor="w", pady=(2, 0))
            return v

        def _sep(col):
            ctk.CTkFrame(strip, width=1, fg_color=cfg.get_color("border"), corner_radius=0).grid(
                row=0, column=col, sticky="ns", pady=8
            )

        self.val_games = _cell(0, t("dash_games"), "0", cfg.get_color("text_main"))
        _sep(1)
        self.val_usb = _cell(2, t("dash_usb"), "0", cfg.get_color("success"))
        _sep(3)
        self.val_size = _cell(4, t("dash_size"), "0 B", cfg.get_color("text_main"))
        _sep(5)
        self.val_console = _cell(
            6, t("dash_console"),
            f"{cfg.data.get('ps2_model', 'SCPH-9000x')}",
            cfg.get_color("highlight"),
        )

        # Asymmetric 2-column Studio Body
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=2, column=0, sticky="nsew")
        body.grid_columnconfigure(0, weight=13)
        body.grid_columnconfigure(1, weight=8)
        body.grid_rowconfigure(0, weight=1)

        # LEFT: OPL Storage Decks with live 8-folder readiness matrix
        left = ctk.CTkFrame(
            body,
            fg_color=cfg.get_color("card_base"),
            corner_radius=4,
            border_width=1,
            border_color=cfg.get_color("border"),
        )
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(2, weight=1)

        lh = ctk.CTkFrame(left, fg_color="transparent")
        lh.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 7))
        ctk.CTkLabel(
            lh, text=t("dash_storage"), font=("Segoe UI Semibold", 11),
            text_color=cfg.get_color("text_main")
        ).pack(side="left")
        self.lbl_usb_hint = ctk.CTkLabel(
            lh, text="OPL FAT32 / exFAT", font=("Consolas", 9.5),
            text_color=cfg.get_color("text_muted")
        )
        self.lbl_usb_hint.pack(side="right")

        ctk.CTkFrame(left, height=1, fg_color=cfg.get_color("border"), corner_radius=0).grid(
            row=1, column=0, sticky="ew"
        )

        self.usb_scroll = ctk.CTkScrollableFrame(left, fg_color="transparent", corner_radius=0)
        self.usb_scroll.grid(row=2, column=0, sticky="nsew", padx=8, pady=8)

        # RIGHT: Stacked Diagnostics + Recent Games & Direct Shortcuts
        right = ctk.CTkFrame(body, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)

        # Top Right: Hardware & Engine Diagnostic Card
        diag = ctk.CTkFrame(
            right,
            fg_color=cfg.get_color("card_base"),
            corner_radius=4,
            border_width=1,
            border_color=cfg.get_color("border"),
        )
        diag.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ctk.CTkLabel(
            diag, text=t("studio_diag_hdr"), font=("Consolas", 9.5, "bold"),
            text_color=cfg.get_color("text_muted"), anchor="w"
        ).pack(fill="x", padx=14, pady=(9, 6))
        ctk.CTkFrame(diag, height=1, fg_color=cfg.get_color("border"), corner_radius=0).pack(fill="x")

        self.diag_box = ctk.CTkFrame(diag, fg_color="transparent")
        self.diag_box.pack(fill="x", padx=14, pady=8)
        self._render_engine_diagnostics()

        # Bottom Right: Recent Library + Quick Commands
        recent_card = ctk.CTkFrame(
            right,
            fg_color=cfg.get_color("card_base"),
            corner_radius=4,
            border_width=1,
            border_color=cfg.get_color("border"),
        )
        recent_card.grid(row=1, column=0, sticky="nsew")
        recent_card.grid_columnconfigure(0, weight=1)
        recent_card.grid_rowconfigure(2, weight=1)

        rh = ctk.CTkFrame(recent_card, fg_color="transparent")
        rh.grid(row=0, column=0, sticky="ew", padx=14, pady=(9, 6))
        ctk.CTkLabel(
            rh, text=t("studio_lib_hdr"), font=("Consolas", 9.5, "bold"),
            text_color=cfg.get_color("text_muted")
        ).pack(side="left")
        ctk.CTkButton(
            rh, text=t("tab_lib"), width=78, height=22, font=("Segoe UI", 9.5),
            fg_color=cfg.get_color("bg_main"), hover_color=cfg.get_hover("card_hover", "bg_main"),
            border_width=1, border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_muted"), corner_radius=3,
            command=lambda: self._jump("games"),
        ).pack(side="right")

        ctk.CTkFrame(recent_card, height=1, fg_color=cfg.get_color("border"), corner_radius=0).grid(
            row=1, column=0, sticky="ew"
        )

        self.recent_list = ctk.CTkFrame(recent_card, fg_color="transparent")
        self.recent_list.grid(row=2, column=0, sticky="nsew", padx=10, pady=(6, 6))

        ctk.CTkFrame(recent_card, height=1, fg_color=cfg.get_color("border"), corner_radius=0).grid(
            row=3, column=0, sticky="ew"
        )

        qgrid = ctk.CTkFrame(recent_card, fg_color="transparent")
        qgrid.grid(row=4, column=0, sticky="ew", padx=10, pady=8)
        qgrid.grid_columnconfigure((0, 1), weight=1)
        quick_btns = [
            (t("tab_install"), "install"),
            (t("tab_opl_cfg"), "opl_cfg"),
            (t("tab_mc"), "mc"),
            (t("tab_usb"), "usb_defrag"),
        ]
        for idx, (lbl, target) in enumerate(quick_btns):
            ctk.CTkButton(
                qgrid,
                text=lbl,
                height=28,
                font=("Segoe UI", 10.5),
                fg_color=cfg.get_color("bg_main"),
                hover_color=cfg.get_hover("card_hover", "bg_main"),
                border_width=1,
                border_color=cfg.get_color("border"),
                text_color=cfg.get_color("text_main"),
                corner_radius=3,
                command=lambda k=target: self._jump(k),
            ).grid(row=idx // 2, column=idx % 2, sticky="ew", padx=3, pady=3)

    def _render_engine_diagnostics(self):
        for w in self.diag_box.winfo_children():
            w.destroy()
        eng, _ = ArchiveInstallWorker.find_fast_extractor()
        eng_txt = "Bundled 7-Zip" if eng == "7z" else ("System bsdtar" if eng == "tar" else "Python Zip")
        pcsx2_ok = bool(_detect_pcsx2_exe())
        pst = get_patch_status_summary()
        cur_p = int(pst.get("current", 0) or 0)
        pend_p = int(pst.get("pending", 0) or 0)
        patch_txt = f"Patch {cur_p}" if cur_p > 0 else f"Base {APP_VERSION.lower()}"
        if pend_p > 0:
            patch_txt += f" (P{pend_p} pend.)"

        rows = [
            ("CONSOLE", f"PS2 {cfg.data.get('ps2_type', 'SLIM')} · {cfg.data.get('ps2_model', 'SCPH-9000x')}", cfg.get_color("text_main")),
            ("EXTRACTOR", eng_txt, cfg.get_color("success") if eng == "7z" else cfg.get_color("highlight")),
            ("ZSO ENGINE", "LZ4 Active" if LZ4_SUPPORT else "Unavailable", cfg.get_color("success") if LZ4_SUPPORT else cfg.get_color("warning")),
            ("PCSX2", "Ready" if pcsx2_ok else "Not found", cfg.get_color("success") if pcsx2_ok else cfg.get_color("text_muted")),
            ("PATCH / CHANNEL", patch_txt, cfg.get_color("warning") if pend_p > 0 else cfg.get_color("highlight")),
        ]
        for k_lbl, v_lbl, v_col in rows:
            r = ctk.CTkFrame(self.diag_box, fg_color="transparent")
            r.pack(fill="x", pady=1)
            ctk.CTkLabel(r, text=k_lbl, font=("Consolas", 9.5), text_color=cfg.get_color("text_muted")).pack(side="left")
            ctk.CTkLabel(r, text=v_lbl, font=("Consolas", 9.5, "bold"), text_color=v_col).pack(side="right")

    def _force_refresh(self):
        sound_fx.play_click()
        UsbDetector.get_removable_drives(force=True)
        self.app.library.sync_drives(force=True)
        self._last_drives_sig = None
        self._last_stats_sig = None
        self._last_recent_sig = None
        self._render_engine_diagnostics()
        self.refresh()

    def _jump(self, key: str):
        sound_fx.play_click()
        if key == "usb_defrag":
            self.app.show("usb")
            if "usb" in self.app.pages:
                self.app.pages["usb"].switch_to_defrag()
        else:
            self.app.show(key)

    def _open_game_in_library(self, game_path: str):
        sound_fx.play_click()
        self.app.show("games")
        pg = self.app.pages.get("games")
        if pg is not None and hasattr(pg, "select_game_by_path"):
            pg.select_game_by_path(game_path)

    def _quick_fix_opl(self, mp: str):
        sound_fx.play_click()
        DriveManager.create_opl_structure(mp)
        sound_fx.play_success()
        NotificationPopup(self.app, t("usb_fix_done"), "success")
        self._last_drives_sig = None
        self.refresh()

    def refresh(self):
        games = self.app.library.games
        drives = UsbDetector.get_removable_drives(force=False)
        total_b = sum(g.get("size_bytes", 0) for g in games)
        console_txt = str(cfg.data.get("ps2_model", "SCPH-9000x"))
        stats_sig = (len(games), len(drives), total_b, console_txt)
        if stats_sig != self._last_stats_sig:
            self._last_stats_sig = stats_sig
            safe_widget_call(self.val_games, "configure", text=str(len(games)))
            safe_widget_call(
                self.val_usb, "configure", text=str(len(drives)),
                text_color=cfg.get_color("success") if drives else cfg.get_color("text_muted"),
            )
            safe_widget_call(self.val_size, "configure", text=format_size(total_b))
            safe_widget_call(self.val_console, "configure", text=console_txt)

        if hasattr(self.app, "_update_sidebar_status"):
            self.app._update_sidebar_status(len(drives))

        # Refresh recent games list
        recent = list(games[-5:])[::-1]
        rec_sig = tuple((g.get("path"), g.get("id"), g.get("name"), g.get("size_str")) for g in recent)
        if rec_sig != self._last_recent_sig:
            self._last_recent_sig = rec_sig
            for w in self.recent_list.winfo_children():
                w.destroy()
            if not recent:
                ctk.CTkLabel(
                    self.recent_list,
                    text=t("studio_no_games"),
                    font=("Segoe UI", 10.5),
                    text_color=cfg.get_color("text_muted"),
                ).pack(pady=18)
            else:
                for g in recent:
                    row = ctk.CTkFrame(
                        self.recent_list,
                        fg_color=cfg.get_color("bg_main"),
                        corner_radius=3,
                        height=30,
                        border_width=1,
                        border_color=cfg.get_color("border"),
                        cursor="hand2",
                    )
                    row.pack(fill="x", pady=2)
                    row.pack_propagate(False)
                    l_id = ctk.CTkLabel(
                        row, text=g.get("id", "N/A"), width=86, anchor="w",
                        font=("Consolas", 9.5, "bold"), text_color=cfg.get_color("highlight"),
                    )
                    l_id.pack(side="left", padx=(8, 4))
                    l_nm = ctk.CTkLabel(
                        row, text=(g.get("name") or "Unknown")[:28], anchor="w",
                        font=("Segoe UI", 10.5), text_color=cfg.get_color("text_main"),
                    )
                    l_nm.pack(side="left", fill="x", expand=True)
                    l_sz = ctk.CTkLabel(
                        row, text=g.get("size_str", ""), anchor="e",
                        font=("Consolas", 9), text_color=cfg.get_color("text_muted"),
                    )
                    l_sz.pack(side="right", padx=8)
                    gp = g.get("path", "")
                    for w_c in (row, l_id, l_nm, l_sz):
                        w_c.bind("<Button-1>", lambda _e, p=gp: self._open_game_in_library(p))

        # Refresh OPL storage decks
        opl_map = {}
        sig_rows = []
        for d in drives:
            mp = d["mountpoint"]
            opl_info = DriveManager.analyze_opl_structure(mp)
            opl_map[mp] = opl_info
            sig_rows.append((
                mp, d["fstype"], d["used_str"], d["total_str"], d["percent"],
                tuple(sorted(opl_info["folders"].items())),
            ))
        drives_sig = tuple(sig_rows)
        if drives_sig == self._last_drives_sig:
            return
        self._last_drives_sig = drives_sig

        with freeze_redraw(self.app):
            for w in self.usb_scroll.winfo_children():
                w.destroy()
            if not drives:
                empty = ctk.CTkFrame(self.usb_scroll, fg_color="transparent")
                empty.pack(fill="x", pady=36, padx=16)
                ctk.CTkLabel(
                    empty, text=t("dash_no_usb"),
                    font=("Segoe UI", 11.5), text_color=cfg.get_color("text_muted"),
                    wraplength=380, justify="center",
                ).pack(pady=(0, 14))
                ctk.CTkButton(
                    empty, text=t("tab_lib"), width=180, height=32,
                    font=("Segoe UI Semibold", 11),
                    fg_color=cfg.get_color("bg_main"),
                    hover_color=cfg.get_hover("card_hover", "bg_main"),
                    border_width=1, border_color=cfg.get_color("border"),
                    text_color=cfg.get_color("text_main"), corner_radius=3,
                    command=lambda: self._jump("games"),
                ).pack()
                sync_ctk_layout(self.usb_scroll, reset_scroll=True)
                return

            for d in drives:
                mp = d["mountpoint"]
                fs = d.get("fstype", "FAT32")
                pct = float(d.get("percent", 0) or 0)
                opl_info = opl_map[mp]
                bar_col = (
                    cfg.get_color("danger") if pct >= 90
                    else (cfg.get_color("warning") if pct >= 78 else cfg.get_color("accent"))
                )

                deck = ctk.CTkFrame(
                    self.usb_scroll,
                    fg_color=cfg.get_color("bg_main"),
                    corner_radius=4,
                    border_width=1,
                    border_color=cfg.get_color("border"),
                )
                deck.pack(fill="x", padx=2, pady=(0, 8))

                top = ctk.CTkFrame(deck, fg_color="transparent")
                top.pack(fill="x", padx=12, pady=(10, 6))

                tag_drv = ctk.CTkFrame(
                    top, fg_color=cfg.get_color("card_base"),
                    corner_radius=3, border_width=1, border_color=cfg.get_color("border"),
                )
                tag_drv.pack(side="left", padx=(0, 8))
                ctk.CTkLabel(
                    tag_drv, text=mp, font=("Consolas", 11, "bold"),
                    text_color=cfg.get_color("text_main"),
                ).pack(padx=7, pady=1)

                fs_col = cfg.get_color("warning") if fs == "FAT32" else cfg.get_color("success")
                ctk.CTkLabel(
                    top, text=fs, font=("Consolas", 10, "bold"), text_color=fs_col
                ).pack(side="left")

                ctk.CTkLabel(
                    top,
                    text=f"{d['used_str']} / {d['total_str']}  ({d['free_str']} {t('free_word')})",
                    font=("Consolas", 10),
                    text_color=cfg.get_color("text_muted"),
                ).pack(side="right")

                pb = ctk.CTkProgressBar(deck, height=5, progress_color=bar_col)
                pb.pack(fill="x", padx=12, pady=(0, 8))
                pb.set(min(1.0, pct / 100.0))

                # 8-slot OPL folder readiness matrix + actions
                bot = ctk.CTkFrame(deck, fg_color="transparent")
                bot.pack(fill="x", padx=12, pady=(0, 10))

                pills = ctk.CTkFrame(bot, fg_color="transparent")
                pills.pack(side="left", fill="x", expand=True)
                all_ok = True
                for fname, ok in opl_info["folders"].items():
                    if not ok:
                        all_ok = False
                    slot = ctk.CTkFrame(
                        pills,
                        fg_color=cfg.get_color("card_base"),
                        corner_radius=2,
                        border_width=1,
                        border_color=cfg.get_color("success") if ok else cfg.get_color("border"),
                    )
                    slot.pack(side="left", padx=(0, 4), pady=1)
                    ctk.CTkLabel(
                        slot,
                        text=fname,
                        font=("Consolas", 8.5, "bold" if ok else "normal"),
                        text_color=cfg.get_color("success") if ok else cfg.get_color("text_muted"),
                    ).pack(padx=5, pady=1)

                if not all_ok:
                    ctk.CTkButton(
                        bot, text=t("studio_create_opl"), width=76, height=23,
                        font=("Segoe UI Semibold", 9.5),
                        fg_color=cfg.get_color("accent"),
                        hover_color=cfg.get_hover("accent_hover", "accent"),
                        text_color="#FFFFFF", corner_radius=3,
                        command=lambda m=mp: self._quick_fix_opl(m),
                    ).pack(side="right", padx=(6, 0))
                ctk.CTkButton(
                    bot, text="Defrag", width=62, height=23,
                    font=("Segoe UI", 9.5),
                    fg_color=cfg.get_color("card_base"),
                    hover_color=cfg.get_hover("card_hover", "card_base"),
                    border_width=1, border_color=cfg.get_color("border"),
                    text_color=cfg.get_color("text_main"), corner_radius=3,
                    command=lambda: self._jump("usb_defrag"),
                ).pack(side="right", padx=(6, 0))
            sync_ctk_layout(self.usb_scroll, reset_scroll=True)


# ==============================================================================
# 2. STUDIO GAMES PAGE (Master-Detail Table + Live Inspector Pane)
# ==============================================================================

class StudioGamesPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._search_job = None
        self._last_render_sig = None
        self._filter_mode = "ALL"
        self._sort_mode = "name"
        self._selected_game = None
        self._row_frames: dict[str, tuple] = {}
        self._cover_ctk_img = None
        self._compact = cfg.is_beta_compact()

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        def _hdr_actions(box):
            ctk.CTkButton(
                box, text=t("lib_add_iso"), font=("Segoe UI Semibold", 10.5),
                height=30, corner_radius=3,
                fg_color=cfg.get_color("card_base"), hover_color=cfg.get_hover("card_hover", "card_base"),
                border_width=1, border_color=cfg.get_color("border"),
                text_color=cfg.get_color("text_main"),
                command=self.add_single_file,
            ).pack(side="left", padx=(0, 6))
            ctk.CTkButton(
                box, text=t("lib_scan"), font=("Segoe UI Semibold", 10.5),
                height=30, corner_radius=3,
                fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
                text_color="#FFFFFF",
                command=self.scan_folder,
            ).pack(side="left")

        PageHeader(self, t("tab_lib"), "", right_widget_builder=_hdr_actions).grid(
            row=0, column=0, sticky="ew", pady=(0, 8)
        )

        # Toolbar: Search + Region/Media Filters + Sort
        tb = ctk.CTkFrame(self, fg_color="transparent")
        tb.grid(row=1, column=0, sticky="ew", pady=(0, 8))

        self.ent_search = ctk.CTkEntry(
            tb, placeholder_text=t("lib_search"),
            fg_color=cfg.get_color("card_base"), border_color=cfg.get_color("border"),
            height=32, corner_radius=3,
        )
        self.ent_search.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.ent_search.bind("<KeyRelease>", self._on_search_key)

        self._filter_btns: dict[str, ctk.CTkButton] = {}
        for f_key, f_lbl in (("ALL", t("word_all")), ("USA", "USA"), ("Europe", "EUR"), ("Japan", "JPN"), ("DVD", "DVD"), ("CD", "CD")):
            b = ctk.CTkButton(
                tb, text=f_lbl, width=48 if f_key != "ALL" else 56, height=30,
                font=("Consolas", 9.5, "bold"),
                fg_color=cfg.get_color("accent") if f_key == "ALL" else cfg.get_color("card_base"),
                hover_color=cfg.get_hover("card_hover", "card_base"),
                border_width=1, border_color=cfg.get_color("border"),
                text_color="#FFFFFF" if f_key == "ALL" else cfg.get_color("text_muted"),
                corner_radius=3,
                command=lambda k=f_key: self._set_filter(k),
            )
            b.pack(side="left", padx=2)
            self._filter_btns[f_key] = b

        self._sort_vals = [t("studio_sort_name"), t("studio_sort_size"), t("studio_sort_id")]
        self.var_sort = ctk.StringVar(value=self._sort_vals[0])
        ctk.CTkOptionMenu(
            tb, variable=self.var_sort,
            values=self._sort_vals,
            width=112, height=30, corner_radius=3,
            font=("Segoe UI", 10),
            command=self._on_sort_change,
        ).pack(side="right", padx=(8, 0))

        # Split Workspace: Left Table (64%) + Right Live Inspector (36%)
        split = ctk.CTkFrame(self, fg_color="transparent")
        split.grid(row=2, column=0, sticky="nsew")
        split.grid_columnconfigure(0, weight=16)
        split.grid_columnconfigure(1, weight=9)
        split.grid_rowconfigure(0, weight=1)

        # LEFT TABLE CONTAINER
        left = ctk.CTkFrame(
            split, fg_color=cfg.get_color("card_base"),
            corner_radius=4, border_width=1, border_color=cfg.get_color("border"),
        )
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(2, weight=1)

        hdr_row = ctk.CTkFrame(left, height=28, fg_color=cfg.get_color("bg_sidebar"), corner_radius=0)
        hdr_row.grid(row=0, column=0, sticky="ew")
        hdr_row.pack_propagate(False)
        ctk.CTkLabel(hdr_row, text="GAME ID", width=98, anchor="w", font=("Consolas", 9, "bold"), text_color=cfg.get_color("text_muted")).pack(side="left", padx=(14, 6))
        ctk.CTkLabel(hdr_row, text=t("studio_title_col"), anchor="w", font=("Consolas", 9, "bold"), text_color=cfg.get_color("text_muted")).pack(side="left", fill="x", expand=True)
        self.lbl_count = ctk.CTkLabel(hdr_row, text="0  |  0 B", anchor="e", font=("Consolas", 9), text_color=cfg.get_color("highlight"))
        self.lbl_count.pack(side="right", padx=12)

        ctk.CTkFrame(left, height=1, fg_color=cfg.get_color("border"), corner_radius=0).grid(row=1, column=0, sticky="ew")

        self.list_box = ctk.CTkScrollableFrame(left, fg_color="transparent", corner_radius=0)
        self.list_box.grid(row=2, column=0, sticky="nsew", padx=2, pady=2)

        # RIGHT LIVE INSPECTOR PANE
        self.inspector = ctk.CTkFrame(
            split, fg_color=cfg.get_color("card_base"),
            corner_radius=4, border_width=1, border_color=cfg.get_color("border"),
        )
        self.inspector.grid(row=0, column=1, sticky="nsew")
        self.inspector.grid_columnconfigure(0, weight=1)
        self.inspector.grid_rowconfigure(1, weight=1)

        insp_hdr = ctk.CTkFrame(self.inspector, height=28, fg_color=cfg.get_color("bg_sidebar"), corner_radius=0)
        insp_hdr.grid(row=0, column=0, sticky="ew")
        insp_hdr.pack_propagate(False)
        ctk.CTkLabel(
            insp_hdr, text=t("studio_inspector_hdr"), font=("Consolas", 9, "bold"),
            text_color=cfg.get_color("text_muted"),
        ).pack(side="left", padx=12)

        self.insp_scroll = ctk.CTkScrollableFrame(self.inspector, fg_color="transparent", corner_radius=0)
        self.insp_scroll.grid(row=1, column=0, sticky="nsew", padx=6, pady=6)
        self._render_inspector(None)

    def _set_filter(self, f_key: str):
        sound_fx.play_click()
        self._filter_mode = f_key
        for k, btn in self._filter_btns.items():
            active = (k == f_key)
            btn.configure(
                fg_color=cfg.get_color("accent") if active else cfg.get_color("card_base"),
                text_color="#FFFFFF" if active else cfg.get_color("text_muted"),
            )
        self.render_list(force=True)

    def _on_sort_change(self, val: str):
        sound_fx.play_click()
        if val == self._sort_vals[1]:
            self._sort_mode = "size"
        elif val == self._sort_vals[2]:
            self._sort_mode = "id"
        else:
            self._sort_mode = "name"
        self.render_list(force=True)

    def _on_search_key(self, _e=None):
        if self._search_job:
            try:
                self.after_cancel(self._search_job)
            except Exception:
                pass
        self._search_job = self.after(100, self.render_list)

    def add_single_file(self):
        sound_fx.play_click()
        files = filedialog.askopenfilenames(filetypes=[(t("iso_files"), "*.iso *.zso *.bin")])
        if files:
            last_path = ""
            for f in files:
                try:
                    self.app.library.add(GameAnalyzer.analyze(f))
                    last_path = f
                except Exception:
                    pass
            sound_fx.play_success()
            self._last_render_sig = None
            self.app.refresh_all()
            if last_path:
                self.select_game_by_path(last_path)

    def scan_folder(self):
        sound_fx.play_click()
        p = filedialog.askdirectory()
        if p:
            self.app.library.scan_directory(p)
            sound_fx.play_success()
            self._last_render_sig = None
            NotificationPopup(self.app, t("lib_scan_done"), "success")
            self.app.refresh_all()

    def select_game_by_path(self, path: str):
        if not path:
            return
        norm = os.path.normcase(os.path.abspath(path))
        found = next(
            (g for g in self.app.library.games if os.path.normcase(os.path.abspath(g.get("path", ""))) == norm),
            None,
        )
        if found:
            self._select_game(found)

    def refresh(self):
        self.render_list()

    def render_list(self, force: bool = False):
        self._search_job = None
        q = self.ent_search.get().lower().strip()
        sig = (
            q,
            self._filter_mode,
            self._sort_mode,
            tuple((g.get("path"), g.get("name"), g.get("id"), g.get("size_bytes")) for g in self.app.library.games),
        )
        if not force and sig == self._last_render_sig:
            return
        self._last_render_sig = sig

        games = []
        for g in self.app.library.games:
            if q and not (
                q in g.get("name", "").lower()
                or q in g.get("id", "").lower()
                or q in g.get("region", "").lower()
            ):
                continue
            fm = self._filter_mode
            if fm in ("USA", "Europe", "Japan") and g.get("region") != fm:
                continue
            if fm in ("DVD", "CD") and g.get("media_type") != fm:
                continue
            games.append(g)

        if self._sort_mode == "size":
            games.sort(key=lambda x: int(x.get("size_bytes", 0) or 0), reverse=True)
        elif self._sort_mode == "id":
            games.sort(key=lambda x: str(x.get("id", "")).upper())
        else:
            games.sort(key=lambda x: str(x.get("name", "")).lower())

        tot_sz = sum(g.get("size_bytes", 0) for g in games)
        safe_widget_call(self.lbl_count, "configure", text=f"{len(games)} {t('studio_games_word')}  |  {format_size(tot_sz)}")

        self._row_frames.clear()
        row_h = 30 if self._compact else 35
        sel_path = self._selected_game.get("path") if isinstance(self._selected_game, dict) else None

        with freeze_redraw(self.app):
            for w in self.list_box.winfo_children():
                w.destroy()
            if not games:
                ctk.CTkLabel(
                    self.list_box, text=t("lib_empty"),
                    font=("Segoe UI", 11), text_color=cfg.get_color("text_muted"),
                    wraplength=360,
                ).pack(pady=46)
                self._render_inspector(None)
                sync_ctk_layout(self.list_box, reset_scroll=True)
                return

            for idx, g in enumerate(games):
                gp = g.get("path", "")
                is_sel = (gp == sel_path)
                base_bg = cfg.get_color("bg_main") if (idx % 2 == 0) else cfg.get_color("card_base")
                row = ctk.CTkFrame(
                    self.list_box,
                    height=row_h,
                    corner_radius=2,
                    fg_color=cfg.get_color("chip_bg") if is_sel else base_bg,
                    cursor="hand2",
                )
                row.pack(fill="x", pady=1, padx=3)
                row.pack_propagate(False)

                ind = ctk.CTkFrame(
                    row, width=3, corner_radius=0,
                    fg_color=cfg.get_color("accent") if is_sel else "transparent",
                )
                ind.pack(side="left", fill="y", padx=(0, 8))

                l_id = ctk.CTkLabel(
                    row, text=g.get("id", "N/A"), width=94, anchor="w",
                    font=("Consolas", 9.5, "bold"), text_color=cfg.get_color("highlight"),
                )
                l_id.pack(side="left", padx=(0, 6))

                l_nm = ctk.CTkLabel(
                    row, text=g.get("name") or "Unknown", anchor="w",
                    font=("Segoe UI Semibold" if is_sel else "Segoe UI", 11),
                    text_color=cfg.get_color("text_main"),
                )
                l_nm.pack(side="left", fill="x", expand=True)

                meta_txt = f"{g.get('region', '')[:3].upper()} · {g.get('format', '')} · {g.get('size_str', '')}"
                l_meta = ctk.CTkLabel(
                    row, text=meta_txt, anchor="e",
                    font=("Consolas", 9.5), text_color=cfg.get_color("text_muted"),
                )
                l_meta.pack(side="right", padx=10)

                self._row_frames[gp] = (row, ind, base_bg)
                for wc in (row, ind, l_id, l_nm, l_meta):
                    wc.bind("<Button-1>", lambda _e, gd=g: self._select_game(gd))
                    wc.bind("<Double-Button-1>", lambda _e, gd=g: GameDetailsModal(self.app, gd))

        if sel_path and any(g.get("path") == sel_path for g in games):
            cur = next(g for g in games if g.get("path") == sel_path)
            self._render_inspector(cur)
        elif games:
            self._select_game(games[0], play_snd=False)

    def _select_game(self, game_data: dict, play_snd: bool = True):
        if play_snd:
            sound_fx.play_click()
        prev_p = self._selected_game.get("path") if isinstance(self._selected_game, dict) else None
        new_p = game_data.get("path")
        if prev_p and prev_p in self._row_frames:
            r, ind, b_bg = self._row_frames[prev_p]
            safe_widget_call(r, "configure", fg_color=b_bg)
            safe_widget_call(ind, "configure", fg_color="transparent")
        if new_p and new_p in self._row_frames:
            r, ind, _b_bg = self._row_frames[new_p]
            safe_widget_call(r, "configure", fg_color=cfg.get_color("chip_bg"))
            safe_widget_call(ind, "configure", fg_color=cfg.get_color("accent"))
        self._selected_game = game_data
        self._render_inspector(game_data)

    def _render_inspector(self, gd: dict | None):
        for w in self.insp_scroll.winfo_children():
            w.destroy()
        self._cover_ctk_img = None

        if not gd:
            ctk.CTkLabel(
                self.insp_scroll,
                text=t("studio_inspector_empty"),
                font=("Segoe UI", 10.5),
                text_color=cfg.get_color("text_muted"),
                wraplength=240,
                justify="center",
            ).pack(pady=48, padx=14)
            return

        # Cover Art or Handcrafted PS2 Keepcase Vector Graphic
        art_box = ctk.CTkFrame(self.insp_scroll, fg_color="transparent")
        art_box.pack(fill="x", pady=(6, 10))
        cov_path = _find_local_cover_for_game(gd.get("id", ""))
        loaded_cover = False
        if cov_path and _STUDIO_PIL_OK:
            try:
                with _PILImg.open(cov_path) as im:
                    im_rgb = im.convert("RGB")
                    im_rgb.thumbnail((156, 214), _RESAMPLE_LANCZOS)
                    self._cover_ctk_img = ctk.CTkImage(
                        light_image=im_rgb, dark_image=im_rgb, size=im_rgb.size
                    )
                ctk.CTkLabel(art_box, image=self._cover_ctk_img, text="").pack()
                loaded_cover = True
            except Exception:
                loaded_cover = False

        if not loaded_cover:
            cv = tk.Canvas(art_box, width=156, height=192, bd=0, highlightthickness=0)
            cv.pack()
            _draw_ps2_case_art(cv, gd.get("id", "N/A"), gd.get("media_type", "DVD"), gd.get("region", ""))

        ctk.CTkLabel(
            self.insp_scroll,
            text=gd.get("name") or "Unknown",
            font=("Segoe UI Semibold", 13),
            text_color=cfg.get_color("text_main"),
            wraplength=255,
            justify="center",
        ).pack(fill="x", padx=10, pady=(0, 8))

        # Technical spec readout card
        spec = ctk.CTkFrame(
            self.insp_scroll,
            fg_color=cfg.get_color("bg_main"),
            corner_radius=3,
            border_width=1,
            border_color=cfg.get_color("border"),
        )
        spec.pack(fill="x", padx=6, pady=(0, 10))
        for k_lbl, v_lbl in (
            ("GAME ID", gd.get("id", "Unknown")),
            ("REGIÃO", gd.get("region", "Unknown")),
            ("MÍDIA / FMT", f"{gd.get('media_type', 'DVD')} · {gd.get('format', 'ISO')}"),
            ("TAMANHO", gd.get("size_str", "0 B")),
            ("VÍDEO / GSM", f"{gd.get('video_mode', 'Auto')} / {gd.get('resolution', 'Default')}"),
        ):
            r = ctk.CTkFrame(spec, fg_color="transparent")
            r.pack(fill="x", padx=10, pady=2)
            ctk.CTkLabel(r, text=k_lbl, font=("Consolas", 9), text_color=cfg.get_color("text_muted")).pack(side="left")
            ctk.CTkLabel(r, text=v_lbl, font=("Consolas", 9.5, "bold"), text_color=cfg.get_color("text_main")).pack(side="right")

        ctk.CTkLabel(
            spec,
            text=gd.get("path", ""),
            font=("Consolas", 8.5),
            text_color=cfg.get_color("text_muted"),
            wraplength=236,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=10, pady=(4, 8))

        # Direct Actions
        act = ctk.CTkFrame(self.insp_scroll, fg_color="transparent")
        act.pack(fill="x", padx=6, pady=(0, 8))

        ctk.CTkButton(
            act, text=t("lib_btn_test"), height=34, font=("Segoe UI Semibold", 11),
            fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
            text_color="#FFFFFF", corner_radius=3,
            command=lambda g=gd: self._act_test(g),
        ).pack(fill="x", pady=(0, 5))

        ctk.CTkButton(
            act, text=t("lib_btn_inst"), height=32, font=("Segoe UI Semibold", 10.5),
            fg_color=cfg.get_color("bg_main"), hover_color=cfg.get_hover("card_hover", "bg_main"),
            border_width=1, border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_main"), corner_radius=3,
            command=lambda g=gd: self._act_install(g),
        ).pack(fill="x", pady=(0, 5))

        ctk.CTkButton(
            act, text=t("lib_btn_cfg"), height=32, font=("Segoe UI", 10.5),
            fg_color=cfg.get_color("bg_main"), hover_color=cfg.get_hover("card_hover", "bg_main"),
            border_width=1, border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_main"), corner_radius=3,
            command=lambda g=gd: self._act_opl_cfg(g),
        ).pack(fill="x", pady=(0, 5))

        row_mini = ctk.CTkFrame(act, fg_color="transparent")
        row_mini.pack(fill="x", pady=(2, 0))
        row_mini.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(
            row_mini, text=t("btn_open_folder"), height=28, font=("Segoe UI", 10),
            fg_color=cfg.get_color("bg_main"), hover_color=cfg.get_hover("card_hover", "bg_main"),
            border_width=1, border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_muted"), corner_radius=3,
            command=lambda g=gd: self._act_open_dir(g),
        ).grid(row=0, column=0, sticky="ew", padx=(0, 3))
        ctk.CTkButton(
            row_mini, text=t("lib_btn_rem"), height=28, font=("Segoe UI", 10),
            fg_color=cfg.get_color("bg_main"), hover_color=cfg.get_hover("card_hover", "bg_main"),
            border_width=1, border_color=cfg.get_color("danger"),
            text_color=cfg.get_color("danger"), corner_radius=3,
            command=lambda g=gd: self._act_remove(g),
        ).grid(row=0, column=1, sticky="ew", padx=(3, 0))

    def _act_test(self, gd):
        sound_fx.play_click()
        PCSX2Integration.test_iso(
            gd["path"],
            lambda e: self.app.after(0, lambda err=e: handle_operation_error(self.app, "Emulador PCSX2", err)),
        )

    def _act_install(self, gd):
        sound_fx.play_click()
        self.app.show("install")
        pg = self.app.pages.get("install")
        if pg is not None and hasattr(pg, "set_iso"):
            pg.set_iso(gd["path"])

    def _act_opl_cfg(self, gd):
        sound_fx.play_click()
        self.app.show("opl_cfg")
        pg = self.app.pages.get("opl_cfg")
        if pg is not None and hasattr(pg, "select_external_game"):
            pg.select_external_game(gd)

    def _act_open_dir(self, gd):
        sound_fx.play_click()
        p = os.path.dirname(gd.get("path", ""))
        if p and os.path.isdir(p):
            open_path_in_file_manager(p)

    def _act_remove(self, gd):
        sound_fx.play_click()
        if messagebox.askyesno(t("confirm"), t("msg_remove_confirm")):
            self.app.library.games = [g for g in self.app.library.games if g.get("path") != gd.get("path")]
            from scripts.core_backend import db
            db.save()
            self._selected_game = None
            self._last_render_sig = None
            sound_fx.play_success()
            self.app.refresh_all()


# ==============================================================================
# 3. STUDIO UNIFIED INSTALL PAGE (Live Auto-Probe + Real OPL CRC32 Preview)
# ==============================================================================

class StudioInstallPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.queue_items = []
        self.batch_worker = None
        self._last_drive_vals = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        PageHeader(self, t("tab_install"), t("inst_sub")).grid(
            row=0, column=0, sticky="ew", pady=(0, 10)
        )

        self.modes = [t("inst_mode_single"), t("inst_mode_batch"), t("inst_mode_split")]
        self.seg = create_segmented_tabs(self, self.modes, self.switch_submode)
        self.seg.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.grid(row=2, column=0, sticky="nsew")
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(0, weight=1)

        self.f_single = ctk.CTkFrame(self.body, fg_color="transparent")
        self.f_batch = ctk.CTkFrame(self.body, fg_color="transparent")
        self.f_split = ctk.CTkFrame(self.body, fg_color="transparent")

        self._build_single()
        self._build_batch()
        self._build_split()
        self.switch_submode(self.modes[0])

    def _build_single(self):
        self.f_single.grid_columnconfigure(0, weight=12)
        self.f_single.grid_columnconfigure(1, weight=8)
        self.f_single.grid_rowconfigure(0, weight=1)

        # Left Form Card
        left = ctk.CTkFrame(
            self.f_single, fg_color=cfg.get_color("card_base"),
            corner_radius=4, border_width=1, border_color=cfg.get_color("border"),
        )
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        ctk.CTkLabel(left, text=t("inst_step1"), font=("Segoe UI Semibold", 11.5)).pack(anchor="w", padx=18, pady=(16, 4))
        f_iso = ctk.CTkFrame(left, fg_color="transparent")
        f_iso.pack(fill="x", padx=18)
        self.ent_iso = ctk.CTkEntry(f_iso, fg_color=cfg.get_color("bg_main"), height=32, corner_radius=3)
        self.ent_iso.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(
            f_iso, text=t("btn_select"), width=92, height=32, corner_radius=3,
            fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"),
            border_width=1, border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_main"),
            command=self.browse_iso,
        ).pack(side="left")

        ctk.CTkLabel(left, text=t("inst_step2"), font=("Segoe UI Semibold", 11.5)).pack(anchor="w", padx=18, pady=(14, 4))
        self.ent_name = ctk.CTkEntry(left, fg_color=cfg.get_color("bg_main"), height=32, corner_radius=3)
        self.ent_name.pack(fill="x", padx=18)

        # Live ISO Probe Box
        self.probe_box = ctk.CTkFrame(
            left, fg_color=cfg.get_color("bg_main"),
            corner_radius=3, border_width=1, border_color=cfg.get_color("border"),
        )
        self.probe_box.pack(fill="x", padx=18, pady=(14, 12))
        self.lbl_probe = ctk.CTkLabel(
            self.probe_box,
            text=t("studio_inst_hint"),
            font=("Consolas", 9.5), text_color=cfg.get_color("text_muted"),
            anchor="w", justify="left", wraplength=420,
        )
        self.lbl_probe.pack(fill="x", padx=12, pady=10)

        self.var_art = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            left, text=t("inst_auto_art"), variable=self.var_art,
            font=("Segoe UI", 11), command=sound_fx.play_click,
        ).pack(anchor="w", padx=18, pady=(4, 14))

        # Right Execution Deck
        right = ctk.CTkFrame(
            self.f_single, fg_color=cfg.get_color("card_base"),
            corner_radius=4, border_width=1, border_color=cfg.get_color("border"),
        )
        right.grid(row=0, column=1, sticky="nsew")

        ctk.CTkLabel(right, text=t("inst_step3"), font=("Segoe UI Semibold", 11.5)).pack(anchor="w", padx=16, pady=(16, 4))
        self.var_drive = ctk.StringVar(value=t("inst_err_nodrive"))
        self.cmb_drive = ctk.CTkOptionMenu(
            right, variable=self.var_drive, values=[t("inst_err_nodrive")],
            height=32, corner_radius=3,
            command=lambda _: [sound_fx.play_click(), self._probe_selected_iso()],
        )
        self.cmb_drive.pack(fill="x", padx=16)

        self.lbl_fit = ctk.CTkLabel(
            right, text=t("studio_inst_wait"),
            font=("Consolas", 9.5), text_color=cfg.get_color("text_muted"),
            anchor="w", justify="left", wraplength=280,
        )
        self.lbl_fit.pack(fill="x", padx=16, pady=(12, 12))

        self.lbl_status = ctk.CTkLabel(
            right, text=t("inst_ready"), font=("Segoe UI", 10.5),
            text_color=cfg.get_color("text_muted"), anchor="w",
        )
        self.lbl_status.pack(fill="x", padx=16, pady=(6, 4))

        self.prog = ctk.CTkProgressBar(right, height=6, progress_color=cfg.get_color("accent"))
        self.prog.pack(fill="x", padx=16, pady=(0, 14))
        self.prog.set(0)

        self.btn_install = ctk.CTkButton(
            right, text=t("inst_btn"), font=("Segoe UI Semibold", 12),
            height=40, fg_color=cfg.get_color("accent"),
            hover_color=cfg.get_hover("accent_hover", "accent"),
            text_color="#FFFFFF", corner_radius=3,
            command=self.start_install,
        )
        self.btn_install.pack(fill="x", padx=16, pady=(0, 16), side="bottom")

    def _build_batch(self):
        self.f_batch.grid_columnconfigure(0, weight=1)
        self.f_batch.grid_rowconfigure(1, weight=1)

        b_top = ctk.CTkFrame(self.f_batch, fg_color="transparent")
        b_top.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ctk.CTkButton(b_top, text=t("batch_add"), height=30, corner_radius=3, command=self.add_batch_files).pack(side="left", padx=(0, 6))
        ctk.CTkButton(b_top, text=t("batch_folder"), height=30, corner_radius=3, command=self.add_batch_folder).pack(side="left", padx=4)
        self.lbl_batch_sum = ctk.CTkLabel(b_top, text="0 jogos · 0 B", font=("Consolas", 10), text_color=cfg.get_color("highlight"))
        self.lbl_batch_sum.pack(side="left", padx=14)
        ctk.CTkButton(
            b_top, text=t("batch_clear"), height=30, corner_radius=3,
            fg_color=cfg.get_color("card_base"), hover_color=cfg.get_hover("card_hover", "card_base"),
            border_width=1, border_color=cfg.get_color("danger"), text_color=cfg.get_color("danger"),
            command=self.clear_queue,
        ).pack(side="right")

        self.batch_list = ctk.CTkScrollableFrame(
            self.f_batch, fg_color=cfg.get_color("card_base"),
            corner_radius=4, border_width=1, border_color=cfg.get_color("border"),
        )
        self.batch_list.grid(row=1, column=0, sticky="nsew", pady=(0, 8))

        b_bot = ctk.CTkFrame(
            self.f_batch, fg_color=cfg.get_color("card_base"),
            corner_radius=4, border_width=1, border_color=cfg.get_color("border"),
        )
        b_bot.grid(row=2, column=0, sticky="ew")

        drv_r = ctk.CTkFrame(b_bot, fg_color="transparent")
        drv_r.pack(fill="x", padx=14, pady=(10, 8))
        ctk.CTkLabel(drv_r, text=t("inst_step3"), font=("Segoe UI Semibold", 10.5)).pack(side="left", padx=(0, 8))
        self.var_b_drv = ctk.StringVar(value=t("inst_err_nodrive"))
        self.cmb_b_drv = ctk.CTkOptionMenu(drv_r, variable=self.var_b_drv, values=[t("inst_err_nodrive")], height=30, corner_radius=3)
        self.cmb_b_drv.pack(side="left", fill="x", expand=True)
        self.var_b_art = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(drv_r, text=t("inst_auto_art"), variable=self.var_b_art, font=("Segoe UI", 10.5)).pack(side="left", padx=12)

        self.prog_b_total = ctk.CTkProgressBar(b_bot, height=5, progress_color=cfg.get_color("accent"))
        self.prog_b_total.pack(fill="x", padx=14, pady=(2, 5))
        self.prog_b_total.set(0)
        self.prog_b_item = ctk.CTkProgressBar(b_bot, height=4, progress_color=cfg.get_color("highlight"))
        self.prog_b_item.pack(fill="x", padx=14, pady=(0, 8))
        self.prog_b_item.set(0)

        self.btn_batch = ctk.CTkButton(
            b_bot, text=t("batch_start"), height=36, font=("Segoe UI Semibold", 11.5),
            fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
            text_color="#FFFFFF", corner_radius=3, command=self.start_batch,
        )
        self.btn_batch.pack(fill="x", padx=14, pady=(0, 12))
        self.refresh_queue_view()

    def _build_split(self):
        card = ctk.CTkFrame(
            self.f_split, fg_color=cfg.get_color("card_base"),
            corner_radius=4, border_width=1, border_color=cfg.get_color("border"),
        )
        card.pack(fill="both", expand=True)

        ctk.CTkLabel(card, text=t("util_iso"), font=("Segoe UI Semibold", 11.5)).pack(anchor="w", padx=18, pady=(16, 4))
        r1 = ctk.CTkFrame(card, fg_color="transparent")
        r1.pack(fill="x", padx=18)
        self.ent_u_iso = ctk.CTkEntry(r1, fg_color=cfg.get_color("bg_main"), height=32, corner_radius=3)
        self.ent_u_iso.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(r1, text=t("btn_browse"), width=90, height=32, corner_radius=3, command=self.browse_split_iso).pack(side="left")

        ctk.CTkLabel(card, text=t("util_dst"), font=("Segoe UI Semibold", 11.5)).pack(anchor="w", padx=18, pady=(12, 4))
        r2 = ctk.CTkFrame(card, fg_color="transparent")
        r2.pack(fill="x", padx=18)
        self.ent_u_dst = ctk.CTkEntry(r2, fg_color=cfg.get_color("bg_main"), height=32, corner_radius=3)
        self.ent_u_dst.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(r2, text=t("btn_browse"), width=90, height=32, corner_radius=3, command=self.browse_split_dst).pack(side="left")

        ctk.CTkLabel(card, text=t("util_name"), font=("Segoe UI Semibold", 11.5)).pack(anchor="w", padx=18, pady=(12, 4))
        self.ent_u_name = ctk.CTkEntry(card, fg_color=cfg.get_color("bg_main"), height=32, corner_radius=3)
        self.ent_u_name.pack(fill="x", padx=18)
        self.ent_u_name.bind("<KeyRelease>", lambda _e: self._update_crc_preview())

        self.lbl_crc_prev = ctk.CTkLabel(
            card, text="OPL CRC32 Preview: ul.--------.GAME_ID.00",
            font=("Consolas", 9.5), text_color=cfg.get_color("highlight"), anchor="w",
        )
        self.lbl_crc_prev.pack(fill="x", padx=18, pady=(8, 4))

        self.btn_split = ctk.CTkButton(
            card, text=t("util_btn"), height=38, font=("Segoe UI Semibold", 11.5),
            fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
            text_color="#FFFFFF", corner_radius=3, command=self.run_split,
        )
        self.btn_split.pack(fill="x", padx=18, pady=(12, 10))

        self.prog_u = ctk.CTkProgressBar(card, height=6, progress_color=cfg.get_color("highlight"))
        self.prog_u.pack(fill="x", padx=18, pady=(0, 18))
        self.prog_u.set(0)

    def _update_crc_preview(self):
        nm = self.ent_u_name.get().strip()
        if not nm:
            safe_widget_call(self.lbl_crc_prev, "configure", text="OPL CRC32 Preview: ul.--------.GAME_ID.00")
            return
        safe_nm = USBUtilWorker._sanitize_opl_ascii_name(nm)
        crc = USBUtilWorker.opl_usbutil_crc32(safe_nm.encode("ascii", "ignore"))
        iso_p = self.ent_u_iso.get().strip()
        gid = GameAnalyzer.extract_game_id(iso_p) if (iso_p and os.path.isfile(iso_p)) else "SLUS-20000"
        oid = ArtScraperWorker.format_opl_id(gid) if gid != "Unknown" else "SLUS_200.00"
        safe_widget_call(
            self.lbl_crc_prev, "configure",
            text=f"OPL USBUtil CRC32: ul.{crc:08X}.{oid}.00  (\"{safe_nm}\")",
        )

    def _probe_selected_iso(self):
        iso = self.ent_iso.get().strip()
        if not iso or not os.path.isfile(iso):
            return
        try:
            info = GameAnalyzer.analyze(iso)
            ext = os.path.splitext(iso)[1].lower()
            extra = ""
            if ext == ".bin":
                extra = "\nNota: CD .BIN 2352B será convertido automaticamente para .ISO 2048B."
            safe_widget_call(
                self.lbl_probe,
                "configure",
                text=f"ID: {info['id']}  |  Região: {info['region']}  |  {info['media_type']} ({info['format']})  |  {info['size_str']}{extra}",
                text_color=cfg.get_color("text_main"),
            )
            drv = self._resolve_drive(self.var_drive.get())
            if drv:
                ok_space = drv["free"] >= (info["size_bytes"] + 8 * 1024 * 1024)
                mode_str = "Cópia direta para DVD/CD"
                if drv["fstype"] == "FAT32" and info["size_bytes"] > 4294967295:
                    if ext == ".zso":
                        mode_str = "BLOQUEADO: .ZSO >4GB não suportado em FAT32 (use exFAT ou .ISO)"
                    else:
                        mode_str = "Divisão automática >4GB (USBUtil ul.cfg com CRC32 OPL)"
                safe_widget_call(
                    self.lbl_fit,
                    "configure",
                    text=f"Destino: {drv['mountpoint']} ({drv['fstype']}) · Livre: {drv['free_str']}\nModo: {mode_str}",
                    text_color=cfg.get_color("success") if (ok_space and "BLOQUEADO" not in mode_str) else cfg.get_color("danger"),
                )
        except Exception:
            pass

    def _set_entry(self, ent, val):
        if val:
            ent.delete(0, "end")
            ent.insert(0, val)

    def switch_submode(self, val):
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
        self._set_entry(self.ent_iso, path)
        self._set_entry(self.ent_name, GameAnalyzer.clean_display_title(os.path.basename(path))[:32])
        self._probe_selected_iso()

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
            self._update_crc_preview()

    def browse_split_dst(self):
        sound_fx.play_click()
        self._set_entry(self.ent_u_dst, filedialog.askdirectory())

    def refresh(self):
        drives = UsbDetector.get_removable_drives(force=False)
        vals = [f"{d['mountpoint']} [{d['fstype']}] - {d['free_str']} free" for d in drives] or [t("inst_err_nodrive")]
        if self._last_drive_vals != vals:
            self._last_drive_vals = list(vals)
            for cmb, var in ((self.cmb_drive, self.var_drive), (self.cmb_b_drv, self.var_b_drv)):
                cmb.configure(values=vals)
                if var.get() not in vals:
                    var.set(vals[0])
        if drives and not self.ent_u_dst.get().strip():
            self.ent_u_dst.insert(0, drives[0]["mountpoint"])
        self._probe_selected_iso()

    def _resolve_drive(self, drv_str):
        if drv_str == t("inst_err_nodrive"):
            return None
        mp = drv_str.split(" ")[0]
        return next((d for d in UsbDetector.get_removable_drives() if d["mountpoint"].upper() == mp.upper()), None)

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

        def _done(_res):
            def _ui():
                self.app.end_tab_task("install")
                safe_widget_call(self.btn_install, "configure", state="normal")
                safe_widget_call(self.prog, "set", 1.0)
                safe_widget_call(self.lbl_status, "configure", text=t("inst_done"))
                sound_fx.play_success()
                NotificationPopup(self.app, t("inst_succ_msg"), "success")
                self.app.refresh_all()
            self.app.after(0, _ui)

        def _err(e):
            def _ui():
                self.app.end_tab_task("install")
                safe_widget_call(self.btn_install, "configure", state="normal")
                sound_fx.play_error()
                handle_operation_error(self.app, "Instalar no USB (1-Clique)", e)
            self.app.after(0, _ui)

        SingleInstallWorker.install(
            iso, target_d, self.ent_name.get().strip(), self.var_art.get(),
            cb_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog, "set", val)),
            cb_done=_done, cb_err=_err,
        )

    def add_batch_files(self):
        sound_fx.play_click()
        for f in filedialog.askopenfilenames(filetypes=[(t("iso_files"), "*.iso *.bin *.zso")]):
            if not any(x["path"] == f for x in self.queue_items):
                sz = os.path.getsize(f)
                self.queue_items.append({
                    "path": f,
                    "name": GameAnalyzer.clean_display_title(os.path.basename(f))[:32],
                    "size_bytes": sz,
                    "size": format_size(sz),
                })
        self.refresh_queue_view()

    def add_batch_folder(self):
        sound_fx.play_click()
        folder = filedialog.askdirectory()
        if folder:
            for root, _, files in os.walk(folder):
                for f in files:
                    if f.lower().endswith((".iso", ".bin", ".zso")):
                        fp = os.path.join(root, f)
                        if not any(x["path"] == fp for x in self.queue_items):
                            sz = os.path.getsize(fp)
                            self.queue_items.append({
                                "path": fp,
                                "name": GameAnalyzer.clean_display_title(f)[:32],
                                "size_bytes": sz,
                                "size": format_size(sz),
                            })
            self.refresh_queue_view()

    def clear_queue(self):
        sound_fx.play_click()
        self.queue_items.clear()
        self.refresh_queue_view()

    def refresh_queue_view(self):
        tot_b = sum(int(x.get("size_bytes", 0) or 0) for x in self.queue_items)
        safe_widget_call(self.lbl_batch_sum, "configure", text=f"{len(self.queue_items)} jogos · {format_size(tot_b)}")
        for w in self.batch_list.winfo_children():
            w.destroy()
        if not self.queue_items:
            ctk.CTkLabel(self.batch_list, text=t("batch_empty"), text_color=cfg.get_color("text_muted")).pack(pady=32)
            return
        for idx, item in enumerate(self.queue_items):
            row = ctk.CTkFrame(
                self.batch_list, fg_color=cfg.get_color("bg_main"),
                height=32, corner_radius=3, border_width=1, border_color=cfg.get_color("border"),
            )
            row.pack(fill="x", pady=2, padx=4)
            row.pack_propagate(False)
            ctk.CTkLabel(row, text=f"{idx+1:02d}. {item['name']}", font=("Segoe UI", 10.5, "bold")).pack(side="left", padx=10)
            ctk.CTkLabel(row, text=item["size"], font=("Consolas", 9.5), text_color=cfg.get_color("text_muted")).pack(side="left", padx=8)
            ctk.CTkButton(
                row, text="X", width=26, height=22, font=("Consolas", 9.5, "bold"),
                fg_color="transparent", hover_color=cfg.get_color("danger"),
                border_width=1, border_color=cfg.get_color("border"),
                text_color=cfg.get_color("text_muted"), corner_radius=2,
                command=lambda i=idx: self._remove_queue_idx(i),
            ).pack(side="right", padx=6)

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

        def _done(_res):
            def _ui():
                self.app.end_tab_task("install")
                self.btn_batch.configure(state="normal")
                sound_fx.play_success()
                NotificationPopup(self.app, t("batch_done_msg"), "success")
                self.clear_queue()
            self.app.after(0, _ui)

        self.batch_worker = BatchInstallWorker(
            self.queue_items.copy(), target_d, self.var_b_art.get(),
            cb_item_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog_b_item, "set", val)),
            cb_total_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog_b_total, "set", val)),
            cb_log=lambda m: sys_logger.log(m, "BATCH"),
            cb_done=_done,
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

        def _done(_res):
            def _ui():
                self.app.end_tab_task("install")
                self.btn_split.configure(state="normal")
                sound_fx.play_success()
                NotificationPopup(self.app, t("util_succ"), "success")
            self.app.after(0, _ui)

        def _err(e):
            def _ui():
                self.app.end_tab_task("install")
                self.btn_split.configure(state="normal")
                sound_fx.play_error()
                handle_operation_error(self.app, "USBUtil Split (FAT32)", e)
            self.app.after(0, _ui)

        USBUtilWorker.split_and_generate(
            s, d, self.ent_u_name.get().strip() or GameAnalyzer.clean_display_title(os.path.basename(s))[:32],
            cb_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog_u, "set", val)),
            cb_done=_done, cb_err=_err,
        )


# ==============================================================================
# 4. STUDIO SETTINGS PAGE (Categorized Preferences + Beta Card + Patch Panel)
# ==============================================================================

class StudioSettingsPage(ctk.CTkFrame):
    _has_native_fb_panel = True

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._bg_commit_job = None
        self._preview_photo = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        def _hdr_right(box):
            ctk.CTkButton(
                box,
                text=t("debug_btn"),
                height=30,
                width=92,
                font=("Consolas", 10.5, "bold"),
                fg_color=cfg.get_color("card_base"),
                hover_color=cfg.get_hover("card_hover", "card_base"),
                border_width=1,
                border_color=cfg.get_color("warning"),
                text_color=cfg.get_color("warning"),
                corner_radius=3,
                command=self.open_debug,
            ).pack(side="left", padx=(0, 6))
            ctk.CTkButton(
                box,
                text=t("beta_open_btn"),
                height=30,
                font=("Segoe UI Semibold", 10.5),
                fg_color=cfg.get_color("accent"),
                hover_color=cfg.get_hover("accent_hover", "accent"),
                text_color="#FFFFFF",
                corner_radius=3,
                command=self.open_beta_menu,
            ).pack(side="right")

        PageHeader(
            self, t("tab_set"), t("set_sub"),
            badge_text="studio beta",
            right_widget_builder=_hdr_right,
        ).grid(row=0, column=0, sticky="ew", pady=(0, 10))

        # Top Hardware Beta Banner Strip (always accessible to toggle Studio Beta ON/OFF)
        beta_bar = ctk.CTkFrame(
            self,
            fg_color=cfg.get_color("card_base"),
            corner_radius=4,
            border_width=1,
            border_color=cfg.get_color("accent"),
        )
        beta_bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        ctk.CTkFrame(beta_bar, width=3, fg_color=cfg.get_color("accent"), corner_radius=0).pack(side="left", fill="y")
        bi = ctk.CTkFrame(beta_bar, fg_color="transparent")
        bi.pack(side="left", fill="x", expand=True, padx=12, pady=8)
        ctk.CTkLabel(
            bi, text=t("studio_banner_title"),
            font=("Segoe UI Semibold", 11.5), text_color=cfg.get_color("text_main"), anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            bi, text=t("studio_banner_desc"),
            font=("Segoe UI", 10), text_color=cfg.get_color("text_muted"), anchor="w",
        ).pack(anchor="w")
        ctk.CTkButton(
            beta_bar, text=t("beta_open_btn"), height=30, font=("Segoe UI Semibold", 10.5),
            fg_color=cfg.get_color("bg_main"), hover_color=cfg.get_hover("card_hover", "bg_main"),
            border_width=1, border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_main"), corner_radius=3,
            command=self.open_beta_menu,
        ).pack(side="right", padx=12, pady=8)

        # Two clean scrollable workstation columns
        cols = ctk.CTkFrame(self, fg_color="transparent")
        cols.grid(row=2, column=0, sticky="nsew")
        cols.grid_columnconfigure((0, 1), weight=1)
        cols.grid_rowconfigure(0, weight=1)

        left = ctk.CTkScrollableFrame(
            cols, fg_color=cfg.get_color("card_base"),
            corner_radius=4, border_width=1, border_color=cfg.get_color("border"),
        )
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        right = ctk.CTkScrollableFrame(
            cols, fg_color=cfg.get_color("card_base"),
            corner_radius=4, border_width=1, border_color=cfg.get_color("border"),
        )
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        # --- LEFT COLUMN: Appearance, Behavior, PCSX2 Path, Telemetry ---
        ctk.CTkLabel(left, text=t("set_app"), font=("Consolas", 10, "bold"), text_color=cfg.get_color("highlight")).pack(anchor="w", padx=14, pady=(12, 8))

        LANG_MAP = {
            "EN": "English [EN]",
            "PT_BR": "Português (Brasil) [PT_BR]",
            "PT": "Português (Portugal) [PT]",
            "ES": "Español [ES]",
            "RU": "Русский [RU]",
            "JA": "日本語 [JA]",
        }
        INV_LANG = {v: k for k, v in LANG_MAP.items()}
        self.lang_var = ctk.StringVar(value=LANG_MAP.get(cfg.data.get("language", "EN"), LANG_MAP["EN"]))

        def _on_lang(val):
            sound_fx.play_click()
            cfg.data["language"] = INV_LANG.get(val, "EN")
            cfg.save()
            self.app.after(40, self.app.refresh_all_ui)

        ctk.CTkLabel(left, text=t("set_lang"), font=("Segoe UI", 10, "bold"), text_color=cfg.get_color("text_muted")).pack(anchor="w", padx=16)
        ctk.CTkOptionMenu(left, variable=self.lang_var, values=list(LANG_MAP.values()), height=30, corner_radius=3, command=_on_lang).pack(fill="x", padx=16, pady=(2, 10))

        self.theme_var = ctk.StringVar(value="Natal" if cfg.is_christmas_mode() else cfg.data.get("theme", "Midnight Neon"))

        def _on_theme(choice):
            sound_fx.play_click()
            if choice == "Natal":
                cfg.data["christmas_mode"] = True
            else:
                cfg.data["theme"] = choice
                cfg.data["christmas_mode"] = False
            cfg.save()
            self.app.after(40, self.app.refresh_all_ui)

        ctk.CTkLabel(left, text=t("set_theme"), font=("Segoe UI", 10, "bold"), text_color=cfg.get_color("text_muted")).pack(anchor="w", padx=16)
        ctk.CTkOptionMenu(left, variable=self.theme_var, values=list(THEMES.keys()), height=30, corner_radius=3, command=_on_theme).pack(fill="x", padx=16, pady=(2, 8))

        self.xmas_var = ctk.BooleanVar(value=bool(cfg.is_christmas_mode()))

        def _on_xmas_toggle():
            sound_fx.play_click()
            enabled = bool(self.xmas_var.get())
            cfg.data["christmas_mode"] = enabled
            if not enabled and cfg.data.get("theme") == "Natal":
                cfg.data["theme"] = "Midnight Neon"
            cfg.save()
            self.app.after(30, self.app.refresh_all_ui)

        xbox = ctk.CTkFrame(
            left, fg_color=cfg.get_color("bg_main"), corner_radius=3,
            border_width=1, border_color="#DC2626" if cfg.is_christmas_mode() else cfg.get_color("border"),
        )
        xbox.pack(fill="x", padx=16, pady=(2, 10))
        ctk.CTkSwitch(
            xbox, text=t("set_xmas_mode"), font=("Segoe UI Semibold", 10.5),
            text_color="#F59E0B" if cfg.is_christmas_mode() else cfg.get_color("text_main"),
            progress_color="#DC2626",
            variable=self.xmas_var, command=_on_xmas_toggle,
        ).pack(anchor="w", padx=10, pady=8)

        # Custom PCSX2 Path Picker
        ctk.CTkLabel(left, text=t("studio_pcsx2_lbl"), font=("Segoe UI", 10, "bold"), text_color=cfg.get_color("text_muted")).pack(anchor="w", padx=16, pady=(4, 2))
        pcs_r = ctk.CTkFrame(left, fg_color="transparent")
        pcs_r.pack(fill="x", padx=16, pady=(0, 10))
        self.ent_pcsx2 = ctk.CTkEntry(pcs_r, fg_color=cfg.get_color("bg_main"), height=30, corner_radius=3, placeholder_text=t("studio_pcsx2_ph"))
        self.ent_pcsx2.pack(side="left", fill="x", expand=True, padx=(0, 6))
        if cfg.data.get("custom_pcsx2_path"):
            self.ent_pcsx2.insert(0, str(cfg.data.get("custom_pcsx2_path")))
        ctk.CTkButton(
            pcs_r, text=t("btn_browse"), width=82, height=30, corner_radius=3,
            fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"),
            border_width=1, border_color=cfg.get_color("border"), text_color=cfg.get_color("text_main"),
            command=self._pick_pcsx2,
        ).pack(side="left")

        ctk.CTkFrame(left, height=1, fg_color=cfg.get_color("border"), corner_radius=0).pack(fill="x", padx=14, pady=6)
        ctk.CTkLabel(left, text=t("set_beh"), font=("Consolas", 10, "bold"), text_color=cfg.get_color("highlight")).pack(anchor="w", padx=14, pady=(4, 6))

        self.snd_var = ctk.BooleanVar(value=bool(cfg.data.get("sound_enabled", True)))
        self.tab_snd_var = ctk.BooleanVar(value=bool(cfg.data.get("tab_sound_enabled", True)))
        self.bgm_var = ctk.BooleanVar(value=bool(cfg.data.get("bgm_enabled", True)))
        self.anim_var = ctk.BooleanVar(value=bool(cfg.data.get("animations", True)))
        self.potato_var = ctk.BooleanVar(value=bool(cfg.data.get("laptop_mode", False)))

        def _save_prefs(rebuild=False):
            cfg.data.update({
                "sound_enabled": self.snd_var.get(),
                "tab_sound_enabled": self.tab_snd_var.get(),
                "bgm_enabled": self.bgm_var.get(),
                "animations": self.anim_var.get(),
                "laptop_mode": self.potato_var.get(),
            })
            cfg.save()
            sound_fx.sync_from_config()
            if self.snd_var.get():
                sound_fx.play_click()
            if rebuild:
                self.app.after(40, self.app.refresh_all_ui)

        ctk.CTkSwitch(left, text=t("set_snd"), font=("Segoe UI", 10.5), variable=self.snd_var, command=_save_prefs).pack(anchor="w", padx=16, pady=4)
        ctk.CTkSwitch(left, text=t("set_tab_snd"), font=("Segoe UI", 10.5), variable=self.tab_snd_var, command=_save_prefs).pack(anchor="w", padx=16, pady=4)
        ctk.CTkSwitch(left, text=t("set_bgm"), font=("Segoe UI", 10.5), variable=self.bgm_var, command=_save_prefs).pack(anchor="w", padx=16, pady=4)
        ctk.CTkSwitch(left, text=t("set_anim"), font=("Segoe UI", 10.5), variable=self.anim_var, command=_save_prefs).pack(anchor="w", padx=16, pady=4)

        pbox = ctk.CTkFrame(left, fg_color=cfg.get_color("bg_main"), corner_radius=3, border_width=1, border_color=cfg.get_color("border"))
        pbox.pack(fill="x", padx=16, pady=(6, 10))
        ctk.CTkSwitch(
            pbox, text=t("set_potato"), font=("Segoe UI Semibold", 10.5),
            text_color=cfg.get_color("warning"), progress_color=cfg.get_color("warning"),
            variable=self.potato_var, command=lambda: _save_prefs(rebuild=True),
        ).pack(anchor="w", padx=10, pady=8)

        # Privacy & Telemetry
        ctk.CTkFrame(left, height=1, fg_color=cfg.get_color("border"), corner_radius=0).pack(fill="x", padx=14, pady=6)
        ctk.CTkLabel(left, text=t("set_priv_hdr"), font=("Consolas", 10, "bold"), text_color=cfg.get_color("highlight")).pack(anchor="w", padx=14, pady=(4, 6))

        self.priv_box = ctk.CTkFrame(left, fg_color=cfg.get_color("bg_main"), corner_radius=3, border_width=1, border_color=cfg.get_color("border"))
        self.priv_box.pack(fill="x", padx=16, pady=(0, 14))
        self.priv_main_var = ctk.BooleanVar(value=(telemetry.get_mode() == "full"))
        self.priv_sub_var = ctk.BooleanVar(value=(telemetry.get_mode() == "minimal"))

        self.sw_priv_main = ctk.CTkSwitch(
            self.priv_box, text=t("set_priv_main"), font=("Segoe UI", 10.5),
            variable=self.priv_main_var, command=self._on_priv_main_toggle,
        )
        try:
            self.sw_priv_main._text_label.configure(wraplength=250, justify="left")
        except Exception:
            pass
        self.sw_priv_main.pack(anchor="w", fill="x", padx=10, pady=(8, 6))

        self.priv_sub_frame = ctk.CTkFrame(self.priv_box, fg_color=cfg.get_color("card_base"), corner_radius=3, border_width=1, border_color=cfg.get_color("border"))
        self.sw_priv_sub = ctk.CTkSwitch(
            self.priv_sub_frame, text=t("set_priv_sub"), font=("Segoe UI Semibold", 9.5),
            text_color=cfg.get_color("highlight"), variable=self.priv_sub_var, command=self._on_priv_sub_toggle,
        )
        try:
            self.sw_priv_sub._text_label.configure(wraplength=230, justify="left")
        except Exception:
            pass
        self.sw_priv_sub.pack(anchor="w", fill="x", padx=8, pady=6)
        self._sync_privacy_widgets()

        # --- RIGHT COLUMN: Patch Status, Background/Window, Feedback & Tools ---
        if cfg.beta_show_patch_panel():
            self.patch_panel = PatchStatusPanel(right, self.app)
            self.patch_panel.pack(fill="x", padx=14, pady=(12, 10))
        else:
            self.patch_panel = None

        ctk.CTkLabel(right, text=t("set_bg_title"), font=("Consolas", 10, "bold"), text_color=cfg.get_color("highlight")).pack(anchor="w", padx=14, pady=(6, 6))
        bg_box = ctk.CTkFrame(right, fg_color=cfg.get_color("bg_main"), corner_radius=3, border_width=1, border_color=cfg.get_color("border"))
        bg_box.pack(fill="x", padx=14, pady=(0, 12))

        self.bg_preview_lbl = tk.Label(bg_box, bg=cfg.get_color("bg_main"), height=2, bd=0, highlightthickness=0)
        self.bg_preview_lbl.pack(fill="x", padx=10, pady=(8, 6))

        bg_btns = ctk.CTkFrame(bg_box, fg_color="transparent")
        bg_btns.pack(fill="x", padx=10, pady=(0, 8))
        bg_btns.grid_columnconfigure((0, 1), weight=3)
        bg_btns.grid_columnconfigure(2, weight=2)
        ctk.CTkButton(bg_btns, text=t("set_bg_img"), height=28, font=("Segoe UI Semibold", 10), fg_color=cfg.get_color("accent"), text_color="#FFFFFF", corner_radius=3, command=self.pick_bg_image).grid(row=0, column=0, sticky="ew", padx=(0, 3))
        ctk.CTkButton(bg_btns, text=t("set_bg_col"), height=28, font=("Segoe UI Semibold", 10), fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"), border_width=1, border_color=cfg.get_color("border"), text_color=cfg.get_color("text_main"), corner_radius=3, command=self.pick_bg_color).grid(row=0, column=1, sticky="ew", padx=3)
        ctk.CTkButton(bg_btns, text=t("set_bg_reset"), height=28, font=("Segoe UI Semibold", 10), fg_color=cfg.get_color("danger"), text_color="#FFFFFF", corner_radius=3, command=self.reset_bg_custom).grid(row=0, column=2, sticky="ew", padx=(3, 0))

        cur_tr = max(0, min(100, int(cfg.data.get("bg_transparency", 0) or 0)))
        cur_bl = max(0, min(100, int(cfg.data.get("bg_blur", 0) or 0)))

        tr_h = ctk.CTkFrame(bg_box, fg_color="transparent")
        tr_h.pack(fill="x", padx=10)
        ctk.CTkLabel(tr_h, text=t("set_bg_transp"), font=("Segoe UI", 9.5, "bold"), text_color=cfg.get_color("text_muted")).pack(side="left")
        self.lbl_transp_val = ctk.CTkLabel(tr_h, text=f"{cur_tr}%", font=("Consolas", 10, "bold"), text_color=cfg.get_color("highlight"))
        self.lbl_transp_val.pack(side="right")
        self.sld_transp = ctk.CTkSlider(bg_box, from_=0, to=100, number_of_steps=100, command=self._on_transp_slide)
        self.sld_transp.set(cur_tr)
        self.sld_transp.pack(fill="x", padx=10, pady=(2, 6))

        bl_h = ctk.CTkFrame(bg_box, fg_color="transparent")
        bl_h.pack(fill="x", padx=10)
        ctk.CTkLabel(bl_h, text=t("set_bg_blur"), font=("Segoe UI", 9.5, "bold"), text_color=cfg.get_color("text_muted")).pack(side="left")
        self.lbl_blur_val = ctk.CTkLabel(bl_h, text=f"{cur_bl}%", font=("Consolas", 10, "bold"), text_color=cfg.get_color("highlight"))
        self.lbl_blur_val.pack(side="right")
        self.sld_blur = ctk.CTkSlider(bg_box, from_=0, to=100, number_of_steps=100, command=self._on_blur_slide)
        self.sld_blur.set(cur_bl)
        self.sld_blur.pack(fill="x", padx=10, pady=(2, 10))
        self._update_bg_preview()

        ctk.CTkLabel(right, text=t("dev_tools"), font=("Consolas", 10, "bold"), text_color=cfg.get_color("highlight")).pack(anchor="w", padx=14, pady=(4, 6))

        for txt_k, cmd, primary in (
            ("roadmap_btn", self.open_roadmap, False),
            ("set_rate", self.open_rate_form, False),
            ("fb_btn", self.open_feedback, True),
        ):
            ctk.CTkButton(
                right, text=t(txt_k), height=32, font=("Segoe UI Semibold", 10.5),
                fg_color=cfg.get_color("accent") if primary else cfg.get_color("bg_main"),
                hover_color=cfg.get_hover("accent_hover", "accent") if primary else cfg.get_hover("card_hover", "bg_main"),
                border_width=0 if primary else 1, border_color=cfg.get_color("border"),
                text_color="#FFFFFF" if primary else cfg.get_color("text_main"),
                corner_radius=3, command=cmd,
            ).pack(fill="x", padx=14, pady=3)

        self.my_fb_panel = MyFeedbacksPanel(right, self.app, compact=True)
        self.my_fb_panel.pack(fill="x", padx=14, pady=(6, 8))

        ctk.CTkButton(
            right, text=t("debug_btn"), height=32, font=("Consolas", 10.5, "bold"),
            fg_color=cfg.get_color("bg_main"), hover_color=cfg.get_hover("card_hover", "bg_main"),
            border_width=1, border_color=cfg.get_color("warning"),
            text_color=cfg.get_color("warning"), corner_radius=3, command=self.open_debug,
        ).pack(fill="x", padx=14, pady=(2, 4))

        for txt_k, cmd in (("dev_apa_sim", self.make_apa_test), ("set_log", self.export_log)):
            ctk.CTkButton(
                right, text=t(txt_k), height=30, font=("Segoe UI", 10.5),
                fg_color=cfg.get_color("bg_main"), hover_color=cfg.get_hover("card_hover", "bg_main"),
                border_width=1, border_color=cfg.get_color("border"),
                text_color=cfg.get_color("text_main"), corner_radius=3, command=cmd,
            ).pack(fill="x", padx=14, pady=3)
        ctk.CTkFrame(right, height=10, fg_color="transparent").pack()

    def open_beta_menu(self):
        sound_fx.play_click()
        open_beta_options_modal(self.app)

    open_beta_options = open_beta_menu

    def open_debug(self):
        sound_fx.play_click()
        open_debug_modal(self.app)

    def _pick_pcsx2(self):
        sound_fx.play_click()
        fp = filedialog.askopenfilename(filetypes=[("PCSX2 Executable", "*.exe")])
        if fp:
            self.ent_pcsx2.delete(0, "end")
            self.ent_pcsx2.insert(0, fp)
            cfg.data["custom_pcsx2_path"] = fp
            cfg.save()
            sound_fx.play_success()
            NotificationPopup(self.app, t("studio_pcsx2_saved"), "success")

    def _sync_privacy_widgets(self):
        mode = telemetry.get_mode()
        self.priv_main_var.set(mode == "full")
        if mode == "minimal":
            self.priv_sub_var.set(True)
            self.priv_sub_frame.pack(fill="x", padx=10, pady=(0, 8))
        else:
            self.priv_sub_var.set(False)
            self.priv_sub_frame.pack_forget()

    def _on_priv_main_toggle(self):
        if self.priv_main_var.get():
            sound_fx.play_click()
            telemetry.set_mode("full")
            self._sync_privacy_widgets()
            return
        self.priv_main_var.set(True)
        TelemetryConfirmModal(
            self.app,
            on_enable_minimal=lambda: (telemetry.set_mode("minimal"), self._sync_privacy_widgets()),
            on_keep=self._sync_privacy_widgets,
            on_disable_all=lambda: (telemetry.set_mode("off"), self._sync_privacy_widgets()),
        )

    def _on_priv_sub_toggle(self):
        if self.priv_sub_var.get():
            sound_fx.play_click()
            telemetry.set_mode("minimal")
            self._sync_privacy_widgets()
            return
        self.priv_sub_var.set(True)
        TelemetryConfirmModal(
            self.app,
            on_enable_minimal=lambda: (telemetry.set_mode("minimal"), self._sync_privacy_widgets()),
            on_keep=self._sync_privacy_widgets,
            on_disable_all=lambda: (telemetry.set_mode("off"), self._sync_privacy_widgets()),
        )

    def open_roadmap(self):
        sound_fx.play_click()
        ChangelogTimelineModal(self.app)

    def open_rate_form(self):
        sound_fx.play_click()
        webbrowser.open("https://docs.google.com/forms/d/e/1FAIpQLSdV8WZMSQGHtGOnhsdI1mxxAwzIdifNLrkBN1adfvRR9vDkYQ/viewform?usp=publish-editor")

    def open_feedback(self):
        sound_fx.play_click()
        FeedbackModal(self.app, on_sent=self._refresh_panels)

    def _refresh_panels(self):
        try:
            if self.my_fb_panel and self.my_fb_panel.winfo_exists():
                self.my_fb_panel.refresh_async()
        except Exception:
            pass
        try:
            if self.patch_panel and self.patch_panel.winfo_exists():
                self.patch_panel.render_local()
        except Exception:
            pass

    def refresh(self):
        self._refresh_panels()

    def _update_bg_preview(self):
        try:
            c_img = str(cfg.data.get("custom_bg_image", "") or "")
            blur_v = int(cfg.data.get("bg_blur", 0) or 0)
            transp_v = int(cfg.data.get("bg_transparency", 0) or 0)
            if _STUDIO_PIL_OK and c_img and os.path.exists(c_img):
                with _PILImg.open(c_img) as im:
                    prev = im.convert("RGB").resize((320, 44), _RESAMPLE_BILINEAR)
                if blur_v > 0:
                    prev = prev.filter(_PILFlt.GaussianBlur(radius=blur_v * 0.16))
                if transp_v > 0:
                    prev = _PILEnh.Brightness(prev).enhance(max(0.35, 1.0 - transp_v * 0.005))
                self._preview_photo = _PILTk.PhotoImage(prev)
                self.bg_preview_lbl.configure(image=self._preview_photo, height=44, bg=cfg.get_color("bg_main"))
            else:
                self._preview_photo = None
                self.bg_preview_lbl.configure(image="", height=2, bg=cfg.get_color("bg_main"))
        except Exception:
            pass

    def _schedule_bg_commit(self):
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

        self._bg_commit_job = self.after(200, _commit)

    def _on_transp_slide(self, val):
        iv = max(0, min(100, int(round(float(val)))))
        self.lbl_transp_val.configure(text=f"{iv}%")
        cfg.data["bg_transparency"] = iv
        cfg.invalidate_palette()
        self.app.apply_window_effects(live_alpha_only=True)
        self._schedule_bg_commit()

    def _on_blur_slide(self, val):
        iv = max(0, min(100, int(round(float(val)))))
        self.lbl_blur_val.configure(text=f"{iv}%")
        cfg.data["bg_blur"] = iv
        cfg.invalidate_palette()
        self._update_bg_preview()
        self._schedule_bg_commit()

    def pick_bg_image(self):
        sound_fx.play_click()
        fp = filedialog.askopenfilename(filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp")])
        if fp and os.path.exists(fp):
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

    def destroy(self):
        if self._bg_commit_job:
            try:
                self.after_cancel(self._bg_commit_job)
            except Exception:
                pass
            self._bg_commit_job = None
        super().destroy()


# ==============================================================================
# 5. STUDIO REFRESHABLE DISK / OPTICAL / APA PAGES (Fixes missing refresh() bug!)
# ==============================================================================

class StudioOpticalDiscPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        PageHeader(self, t("tab_rip"), "").grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.tabs = [t("tab_rip"), t("tab_disc")]
        self.f_rip = ctk.CTkFrame(self, fg_color=cfg.get_color("card_base"), corner_radius=4, border_width=1, border_color=cfg.get_color("border"))
        self.f_ana = ctk.CTkFrame(self, fg_color=cfg.get_color("card_base"), corner_radius=4, border_width=1, border_color=cfg.get_color("border"))

        self.seg = create_segmented_tabs(self, self.tabs, self._sw)
        self.seg.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        drvs = PhysicalDriveRipper.get_optical_drives() or [t("disc_none")]
        ctk.CTkLabel(self.f_rip, text=t("disc_drv"), font=("Segoe UI Semibold", 11)).pack(anchor="w", padx=18, pady=(16, 4))
        self.cmb_d = ctk.CTkComboBox(self.f_rip, values=drvs, height=32, corner_radius=3)
        self.cmb_d.pack(fill="x", padx=18)

        ctk.CTkLabel(self.f_rip, text=t("rip_out"), font=("Segoe UI Semibold", 11)).pack(anchor="w", padx=18, pady=(12, 4))
        r_o = ctk.CTkFrame(self.f_rip, fg_color="transparent")
        r_o.pack(fill="x", padx=18)
        self.e_o = ctk.CTkEntry(r_o, fg_color=cfg.get_color("bg_main"), height=32, corner_radius=3)
        self.e_o.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(r_o, text=t("btn_browse"), width=90, height=32, corner_radius=3, command=self._pick_out).pack(side="left")

        self.prog = ctk.CTkProgressBar(self.f_rip, height=6, progress_color=cfg.get_color("highlight"))
        self.prog.pack(fill="x", padx=18, pady=(18, 10))
        self.prog.set(0)
        self.btn_r = ctk.CTkButton(
            self.f_rip, text=t("rip_btn"), font=("Segoe UI Semibold", 11.5),
            fg_color=cfg.get_color("accent"), height=38, corner_radius=3, command=self._go_rip,
        )
        self.btn_r.pack(pady=(4, 18), padx=18, fill="x")

        self.cmb_a = ctk.CTkComboBox(self.f_ana, values=drvs, height=32, corner_radius=3)
        self.cmb_a.pack(fill="x", padx=18, pady=(16, 8))
        self.txt = ctk.CTkTextbox(self.f_ana, font=("Consolas", 11), height=190, fg_color=cfg.get_color("bg_main"), corner_radius=3)
        self.txt.pack(fill="x", padx=18, pady=8)
        ctk.CTkButton(
            self.f_ana, text=t("disc_btn"), font=("Segoe UI Semibold", 11.5),
            fg_color=cfg.get_color("accent"), height=38, corner_radius=3, command=self._go_ana,
        ).pack(pady=12, padx=18, fill="x")
        self._sw(self.tabs[0])

    def _sw(self, v):
        with freeze_redraw(self.app):
            self.f_rip.grid_remove()
            self.f_ana.grid_remove()
            target = self.f_rip if v == self.tabs[0] else self.f_ana
            target.grid(row=2, column=0, sticky="nsew")
            sync_ctk_layout(target, reset_scroll=True)

    def refresh(self):
        drvs = PhysicalDriveRipper.get_optical_drives() or [t("disc_none")]
        for cmb in (self.cmb_d, self.cmb_a):
            cmb.configure(values=drvs)
            if cmb.get() not in drvs:
                cmb.set(drvs[0])

    def _pick_out(self):
        sound_fx.play_click()
        p = filedialog.asksaveasfilename(defaultextension=".iso", filetypes=[(t("iso_files"), "*.iso")])
        if p:
            self.e_o.delete(0, "end")
            self.e_o.insert(0, p)

    def _go_rip(self):
        sound_fx.play_click()
        if self.cmb_d.get() == t("disc_none") or not self.e_o.get():
            return
        self.btn_r.configure(state="disabled")
        self.app.begin_tab_task("rip_disc")

        def _done(out_f):
            def _ui():
                self.app.end_tab_task("rip_disc")
                self.btn_r.configure(state="normal")
                sound_fx.play_success()
                messagebox.showinfo(t("success"), f"{t('rip_done')}\n{out_f}")
            self.app.after(0, _ui)

        def _err(e):
            def _ui():
                self.app.end_tab_task("rip_disc")
                self.btn_r.configure(state="normal")
                sound_fx.play_error()
                handle_operation_error(self.app, "Leitor de Disco (RIP)", e)
            self.app.after(0, _ui)

        PhysicalDriveRipper.rip_drive(
            self.cmb_d.get(), self.e_o.get(), True,
            lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog, "set", val)),
            _done, _err,
        )

    def _go_ana(self):
        sound_fx.play_click()
        if self.cmb_a.get() == t("disc_none"):
            return
        self.txt.delete("1.0", "end")
        self.txt.insert("end", "Reading physical optical disc...\n")

        def _bg():
            info = PhysicalDriveRipper.analyze_disc(self.cmb_a.get())
            out = (
                f"Drive  : {self.cmb_a.get()}\nStatus : {info['status']}\n"
                f"Volume : {info['size_str']}\nGame ID: {info['game_id']}\nRegion : {info['region']}\n"
            )
            self.app.after(0, lambda: (self.txt.delete("1.0", "end"), self.txt.insert("end", out), sound_fx.play_success()))

        threading.Thread(target=_bg, daemon=True).start()


class StudioDiskOpsPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        PageHeader(self, t("tab_mig"), "").grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.tabs = [t("sub_clone").strip(), t("tab_mig")]
        self.f_cln = ctk.CTkFrame(self, fg_color=cfg.get_color("card_base"), corner_radius=4, border_width=1, border_color=cfg.get_color("border"))
        self.f_mig = ctk.CTkFrame(self, fg_color=cfg.get_color("card_base"), corner_radius=4, border_width=1, border_color=cfg.get_color("border"))

        create_segmented_tabs(self, self.tabs, self._sw).grid(row=1, column=0, sticky="ew", pady=(0, 10))
        d_vals = [f"{d['device']} [{d['fstype']}]" for d in DriveManager.get_drives()] or ["None"]

        # Clone
        ctk.CTkLabel(self.f_cln, text=t("clone_src"), font=("Segoe UI Semibold", 11)).pack(anchor="w", padx=18, pady=(16, 4))
        self.cmb_s = ctk.CTkComboBox(self.f_cln, values=d_vals, height=32, corner_radius=3)
        self.cmb_s.pack(fill="x", padx=18)
        ctk.CTkLabel(self.f_cln, text=t("clone_dst"), font=("Segoe UI Semibold", 11)).pack(anchor="w", padx=18, pady=(10, 4))
        self.cmb_d = ctk.CTkComboBox(self.f_cln, values=d_vals, height=32, corner_radius=3)
        self.cmb_d.pack(fill="x", padx=18)
        self.chk_f = ctk.CTkCheckBox(self.f_cln, text=t("clone_fmt_dst"), font=("Segoe UI", 10.5), command=sound_fx.play_click)
        self.chk_f.pack(anchor="w", padx=18, pady=10)
        self.log_c = ctk.CTkTextbox(self.f_cln, font=("Consolas", 10), height=100, fg_color=cfg.get_color("bg_main"))
        self.log_c.pack(fill="x", padx=18, pady=4)
        self.prog_c = ctk.CTkProgressBar(self.f_cln, height=6, progress_color=cfg.get_color("highlight"))
        self.prog_c.pack(fill="x", padx=18, pady=8)
        self.prog_c.set(0)
        ctk.CTkButton(self.f_cln, text=t("clone_btn"), font=("Segoe UI Semibold", 11.5), fg_color=cfg.get_color("accent"), height=38, corner_radius=3, command=self._run_c).pack(pady=12, padx=18, fill="x")

        # Migrate
        ctk.CTkLabel(self.f_mig, text=t("mig_drv"), font=("Segoe UI Semibold", 11)).pack(anchor="w", padx=18, pady=(16, 4))
        self.cmb_md = ctk.CTkComboBox(self.f_mig, values=d_vals, height=32, corner_radius=3)
        self.cmb_md.pack(fill="x", padx=18)
        ctk.CTkLabel(self.f_mig, text=t("mig_fs"), font=("Segoe UI Semibold", 11)).pack(anchor="w", padx=18, pady=(10, 4))
        self.cmb_mf = ctk.CTkComboBox(self.f_mig, values=["exFAT", "FAT32"], height=32, corner_radius=3)
        self.cmb_mf.pack(fill="x", padx=18)
        self.log_m = ctk.CTkTextbox(self.f_mig, font=("Consolas", 10), height=110, fg_color=cfg.get_color("bg_main"))
        self.log_m.pack(fill="x", padx=18, pady=10)
        self.prog_m = ctk.CTkProgressBar(self.f_mig, height=6, progress_color=cfg.get_color("highlight"))
        self.prog_m.pack(fill="x", padx=18, pady=4)
        self.prog_m.set(0)
        ctk.CTkButton(self.f_mig, text=t("mig_btn"), font=("Segoe UI Semibold", 11.5), fg_color=cfg.get_color("danger"), height=38, corner_radius=3, command=self._run_m).pack(pady=12, padx=18, fill="x")
        self._sw(self.tabs[0])

    def _sw(self, v):
        with freeze_redraw(self.app):
            self.f_cln.grid_remove()
            self.f_mig.grid_remove()
            target = self.f_cln if v == self.tabs[0] else self.f_mig
            target.grid(row=2, column=0, sticky="nsew")
            sync_ctk_layout(target, reset_scroll=True)

    def refresh(self):
        d_vals = [f"{d['device']} [{d['fstype']}]" for d in DriveManager.get_drives()] or ["None"]
        for cmb in (self.cmb_s, self.cmb_d, self.cmb_md):
            cmb.configure(values=d_vals)
            if cmb.get() not in d_vals:
                cmb.set(d_vals[0])

    def _run_c(self):
        sound_fx.play_click()
        s_val, d_val = self.cmb_s.get().split(" ")[0], self.cmb_d.get().split(" ")[0]
        if s_val == "None" or d_val == "None" or s_val == d_val:
            return
        drives = DriveManager.get_drives()
        s_d = next((d for d in drives if d["device"] == s_val), None)
        d_d = next((d for d in drives if d["device"] == d_val), None)
        if not s_d or not d_d:
            return
        self.app.begin_tab_task("disk_ops")
        last_msg = [""]

        def _on_log(m):
            last_msg[0] = str(m)
            self.app.after(0, lambda msg=m: safe_widget_call(self.log_c, "insert", "end", msg + "\n"))

        def _on_done(ok):
            def _ui():
                self.app.end_tab_task("disk_ops")
                if ok:
                    sound_fx.play_success()
                    NotificationPopup(self.app, "Clonagem concluída!", "success")
                else:
                    sound_fx.play_error()
                    handle_operation_error(self.app, "Clonar Pendrive", last_msg[0] or "Falha durante a clonagem.")
            self.app.after(0, _ui)

        w = CloneWorker(s_d, d_d, self.chk_f.get(), False, {
            "log": _on_log,
            "prog_total": lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog_c, "set", val)),
            "done": _on_done,
        })
        threading.Thread(target=w.run, daemon=True).start()

    def _run_m(self):
        sound_fx.play_click()
        dev = self.cmb_md.get().split(" ")[0]
        d = next((x for x in DriveManager.get_drives() if x["device"] == dev), None)
        if not d or not messagebox.askyesno(t("confirm"), t("mig_conf")):
            return
        self.app.begin_tab_task("disk_ops")
        last_msg = [""]

        def _on_log(m):
            last_msg[0] = str(m)
            self.app.after(0, lambda msg=m: safe_widget_call(self.log_m, "insert", "end", msg + "\n"))

        def _on_done(ok):
            def _ui():
                self.app.end_tab_task("disk_ops")
                if ok:
                    sound_fx.play_success()
                    NotificationPopup(self.app, "Formatação & migração concluída!", "success")
                else:
                    sound_fx.play_error()
                    handle_operation_error(self.app, "Formatar & Migrar Unidade", last_msg[0] or "Falha durante a migração.")
            self.app.after(0, _ui)

        w = MigrationWorker(d, self.cmb_mf.get(), {
            "log": _on_log,
            "prog_total": lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog_m, "set", val)),
            "prog_step": lambda _v: None,
            "done": _on_done,
        })
        threading.Thread(target=w.run, daemon=True).start()


class StudioApaPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        PageHeader(self, t("apa_title"), "").grid(row=0, column=0, sticky="ew", pady=(0, 10))
        top = ctk.CTkFrame(self, fg_color=cfg.get_color("card_base"), corner_radius=4, border_width=1, border_color=cfg.get_color("border"))
        top.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        ctk.CTkLabel(top, text=t("apa_drv"), font=("Segoe UI Semibold", 11)).pack(anchor="w", padx=16, pady=(12, 4))
        d_vals = APAManager.list_physical_drives() or ["\\\\.\\PhysicalDrive1"]
        self.cmb_p = ctk.CTkComboBox(top, values=d_vals, height=32, corner_radius=3)
        self.cmb_p.pack(fill="x", padx=16, pady=4)
        self.prog = ctk.CTkProgressBar(top, height=5, progress_color=cfg.get_color("highlight"))
        self.prog.pack(fill="x", padx=16, pady=(6, 4))
        self.prog.set(0)

        bar = ctk.CTkFrame(top, fg_color="transparent")
        bar.pack(fill="x", padx=16, pady=(6, 12))
        ctk.CTkButton(bar, text=t("apa_btn_open"), height=32, corner_radius=3, command=self._open_img).pack(side="left", expand=True, fill="x", padx=(0, 4))
        ctk.CTkButton(bar, text=t("apa_btn_scan_drv"), height=32, fg_color=cfg.get_color("chip_bg"), corner_radius=3, command=self._scan_drv).pack(side="left", expand=True, fill="x", padx=4)
        ctk.CTkButton(bar, text=t("apa_btn_raw"), height=32, corner_radius=3, command=self._dump_raw).pack(side="left", expand=True, fill="x", padx=4)
        ctk.CTkButton(bar, text=t("apa_btn_ext"), height=32, fg_color=cfg.get_color("success"), corner_radius=3, command=self._ext_games).pack(side="left", expand=True, fill="x", padx=(4, 0))

        self.list_apa = ctk.CTkScrollableFrame(self, fg_color=cfg.get_color("card_base"), corner_radius=4, border_width=1, border_color=cfg.get_color("border"))
        self.list_apa.grid(row=2, column=0, sticky="nsew")

    def refresh(self):
        d_vals = APAManager.list_physical_drives() or ["\\\\.\\PhysicalDrive1"]
        cur = self.cmb_p.get()
        self.cmb_p.configure(values=d_vals)
        if not cur or (not os.path.isfile(cur) and cur not in d_vals):
            self.cmb_p.set(d_vals[0])

    def _render_parts(self, parts):
        for w in self.list_apa.winfo_children():
            w.destroy()
        if not parts:
            ctk.CTkLabel(self.list_apa, text=t("studio_apa_empty"), text_color=cfg.get_color("text_muted")).pack(pady=30)
            sync_ctk_layout(self.list_apa, reset_scroll=True)
            return
        for p in parts:
            r = ctk.CTkFrame(self.list_apa, fg_color=cfg.get_color("bg_main"), height=34, corner_radius=3, border_width=1, border_color=cfg.get_color("border"))
            r.pack(fill="x", pady=2, padx=6)
            r.pack_propagate(False)
            ctk.CTkLabel(r, text=p["name"], font=("Consolas", 11, "bold"), text_color=cfg.get_color("highlight" if p["is_game"] else "accent")).pack(side="left", padx=12)
            ctk.CTkLabel(r, text=f"{p['size_str']} · Sector {p['start']} · Type 0x{int(p.get('type', 0)):04X}", font=("Consolas", 9.5), text_color=cfg.get_color("text_muted")).pack(side="right", padx=12)

    def _open_img(self):
        sound_fx.play_click()
        f = filedialog.askopenfilename(filetypes=[("APA Disk Image", "*.img *.bin *.raw")])
        if f:
            self.cmb_p.set(f)
            parts = APAManager.read_apa_partitions(f)
            sound_fx.play_success()
            self._render_parts(parts)

    def _scan_drv(self):
        sound_fx.play_click()
        parts = APAManager.read_apa_partitions(self.cmb_p.get())
        sound_fx.play_success() if parts else sound_fx.play_warning()
        self._render_parts(parts)

    def _apa_ok(self, msg):
        self.app.after(0, lambda: (self.app.end_tab_task("apa"), sound_fx.play_success(), NotificationPopup(self.app, msg, "success")))

    def _apa_err(self, err):
        self.app.after(0, lambda: (self.app.end_tab_task("apa"), sound_fx.play_error(), handle_operation_error(self.app, "Explorador HDD APA", err)))

    def _dump_raw(self):
        sound_fx.play_click()
        dst = filedialog.asksaveasfilename(defaultextension=".img", filetypes=[("Raw Image", "*.img")])
        if dst:
            self.app.begin_tab_task("apa")
            APAManager.backup_raw(
                self.cmb_p.get(), dst,
                cb_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog, "set", val)),
                cb_done=lambda _: self._apa_ok("Backup APA salvo!"),
                cb_err=self._apa_err,
            )

    def _ext_games(self):
        sound_fx.play_click()
        dst = filedialog.askdirectory()
        if dst:
            self.app.begin_tab_task("apa")
            APAManager.extract_contents(
                self.cmb_p.get(), dst,
                cb_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog, "set", val)),
                cb_done=lambda _: self._apa_ok(t("iso_succ")),
                cb_err=self._apa_err,
            )
