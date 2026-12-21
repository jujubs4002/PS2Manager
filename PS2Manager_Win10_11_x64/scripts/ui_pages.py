from __future__ import annotations

import os
import sys
import ctypes
import threading
import subprocess
import customtkinter as ctk
from tkinter import filedialog, messagebox

from scripts.core_backend import (
    cfg, t, format_size, freeze_redraw, open_path_in_file_manager,
    prepare_modal_window, reveal_modal_window, safe_widget_call,
    sound_fx, sync_ctk_layout, sys_logger, get_res_path, PIL_SUPPORT
)


def _report_crit(app, source: str, err):
    try:
        from scripts.remote_control import handle_operation_error
        handle_operation_error(app, source, err)
    except Exception:
        messagebox.showerror(t("norm_err_title"), str(err))
from scripts.tool_workers import (
    ArchiveInstallWorker, BatchIsoZsoWorker, DriveManager, UsbDetector,
    ArtScraperWorker, RealIsoTool, BinConverter, PCSX2Integration
)
from scripts.v108_workers import (
    UsbDefragWorker, OplCfgManager, PopStarterConverter,
    WidescreenNtscPatcher, ArtScraperV2Worker, MemoryCardManager
)

if PIL_SUPPORT:
    from PIL import Image


def apply_window_icon(w):
    icon_path = get_res_path("icon.ico")
    if os.path.exists(icon_path):
        try:
            w.iconbitmap(icon_path)
        except Exception:
            pass
        if sys.platform == "win32":
            try:
                u32 = ctypes.windll.user32
                u32.GetParent.restype = ctypes.c_void_p
                u32.LoadImageW.restype = ctypes.c_void_p
                hwnd = u32.GetParent(w.winfo_id()) or w.winfo_id()
                LR_LOADFROMFILE = 0x00000010
                IMAGE_ICON = 1
                WM_SETICON = 0x0080
                h_icon_sm = u32.LoadImageW(None, icon_path, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
                if h_icon_sm and hwnd:
                    u32.SendMessageW(hwnd, WM_SETICON, 0, h_icon_sm)
                h_icon_lg = u32.LoadImageW(None, icon_path, IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
                if h_icon_lg and hwnd:
                    u32.SendMessageW(hwnd, WM_SETICON, 1, h_icon_lg)
            except Exception:
                pass


class NotificationPopup(ctk.CTkFrame):
    def __init__(self, master, message, kind="info"):
        # Dismiss any previous active toast on this window to prevent visual stacking collisions
        prev = getattr(master, "_ps2m_active_toast", None)
        if prev is not None:
            try:
                if prev.winfo_exists():
                    prev.dismiss()
            except Exception:
                pass
            try:
                master._ps2m_active_toast = None
            except Exception:
                pass

        accent = cfg.get_color("accent")
        if kind == "success":
            accent = cfg.get_color("success")
        elif kind == "error":
            accent = cfg.get_color("danger")
        elif kind == "warning":
            accent = cfg.get_color("warning")
        is_studio = cfg.is_beta_studio_ui()
        super().__init__(
            master, fg_color=cfg.get_color("card_base"),
            corner_radius=3 if is_studio else cfg.get_radius("chip"),
            border_width=1,
            border_color=cfg.get_color("border") if is_studio else accent
        )
        self._master_ref = master
        self._dismiss_job = None
        try:
            master._ps2m_active_toast = self
        except Exception:
            pass
        bar = ctk.CTkFrame(self, width=3, fg_color=accent, corner_radius=0)
        bar.pack(side="left", fill="y", padx=(0, 10))
        ctk.CTkLabel(
            self, text=str(message),
            font=("Segoe UI Semibold", 11), text_color=cfg.get_color("text_main"),
            wraplength=420, justify="left", anchor="w",
        ).pack(side="left", padx=(4, 18), pady=7 if is_studio else 8)
        if is_studio:
            self.place(relx=0.985, rely=0.075, anchor="ne")
        else:
            self.place(relx=0.5, rely=0.035, anchor="n")
        self.lift()
        self._dismiss_job = self.after(3200, self.dismiss)

    def dismiss(self):
        if self._dismiss_job is not None:
            try:
                self.after_cancel(self._dismiss_job)
            except Exception:
                pass
            self._dismiss_job = None
        if getattr(self._master_ref, "_ps2m_active_toast", None) is self:
            try:
                self._master_ref._ps2m_active_toast = None
            except Exception:
                pass
        try:
            if self.winfo_exists():
                self.destroy()
        except Exception:
            pass


class HoverCard(ctk.CTkFrame):
    def __init__(self, master, **kwargs):
        self.default_fg = kwargs.get("fg_color", cfg.get_color("card_base"))
        self.hover_fg = kwargs.pop("hover_color", cfg.get_color("card_hover"))
        self.on_click_cb = kwargs.pop("command", None)
        self._hovered = False
        kwargs.setdefault("corner_radius", cfg.get_radius("card"))
        kwargs.setdefault("border_width", cfg.get_border_width())
        kwargs.setdefault("border_color", cfg.get_color("border"))
        super().__init__(master, **kwargs)
        if not cfg.is_potato():
            self.bind("<Enter>", self._on_enter)
            self.bind("<Leave>", self._on_leave)
        if self.on_click_cb:
            self.bind("<Button-1>", self._on_click)

    def _pointer_inside(self, e) -> bool:
        try:
            if not self.winfo_exists():
                return False
            rx = self.winfo_rootx()
            ry = self.winfo_rooty()
            rw = self.winfo_width()
            rh = self.winfo_height()
            return (rx <= e.x_root < rx + rw) and (ry <= e.y_root < ry + rh)
        except Exception:
            return False

    def _on_enter(self, e):
        if cfg.data.get("animations", True) and not cfg.is_potato() and not self._hovered:
            self._hovered = True
            self.configure(fg_color=self.hover_fg)

    def _on_leave(self, e):
        if not cfg.is_potato() and self._hovered and not self._pointer_inside(e):
            self._hovered = False
            self.configure(fg_color=self.default_fg)

    def _on_click(self, e):
        if self.on_click_cb:
            sound_fx.play_click()
            self.on_click_cb()

    def bind_children(self, widget=None):
        target = widget or self
        if target is not self:
            if not cfg.is_potato():
                target.bind("<Enter>", self._on_enter, add="+")
                target.bind("<Leave>", self._on_leave, add="+")
            if self.on_click_cb:
                target.bind("<Button-1>", self._on_click, add="+")
        for child in target.winfo_children():
            self.bind_children(child)


class PageHeader(ctk.CTkFrame):
    def __init__(self, master, title_text, subtitle_text="", badge_text=None, right_widget_builder=None):
        super().__init__(master, fg_color="transparent")
        self.grid_columnconfigure(0, weight=1)
        is_studio = cfg.is_beta_studio_ui()

        top_bar = ctk.CTkFrame(self, fg_color="transparent")
        top_bar.grid(row=0, column=0, sticky="ew")
        top_bar.grid_columnconfigure(0, weight=1)

        title_row = ctk.CTkFrame(top_bar, fg_color="transparent")
        title_row.grid(row=0, column=0, sticky="w")

        if is_studio:
            ctk.CTkFrame(
                title_row, width=3, height=19, fg_color=cfg.get_color("accent"), corner_radius=0
            ).pack(side="left", padx=(0, 9), pady=(2, 0))

        ctk.CTkLabel(
            title_row, text=title_text,
            font=("Segoe UI Semibold", 16.5 if is_studio else 18), text_color=cfg.get_color("text_main")
        ).pack(side="left")

        if badge_text:
            badge = ctk.CTkFrame(
                title_row, fg_color=cfg.get_color("bg_main"),
                corner_radius=3 if is_studio else 4,
                border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
            )
            badge.pack(side="left", padx=(10, 0), pady=(2, 0))
            ctk.CTkLabel(
                badge, text=badge_text, font=("Consolas", 9.5 if is_studio else 10),
                text_color=cfg.get_color("highlight") if is_studio else cfg.get_color("text_muted")
            ).pack(padx=7, pady=1)

        if subtitle_text:
            ctk.CTkLabel(
                top_bar, text=subtitle_text,
                font=("Segoe UI", 10.5 if is_studio else 11), text_color=cfg.get_color("text_muted"),
                anchor="w"
            ).grid(row=1, column=0, sticky="w", padx=(12, 0) if is_studio else (0, 0), pady=(2, 0))

        if right_widget_builder:
            right_box = ctk.CTkFrame(top_bar, fg_color="transparent")
            right_box.grid(row=0, column=1, rowspan=2 if subtitle_text else 1, sticky="e")
            right_widget_builder(right_box)

        divider = ctk.CTkFrame(self, height=1, fg_color=cfg.get_color("border"), corner_radius=0)
        divider.grid(row=1, column=0, sticky="ew", pady=(8 if is_studio else 10, 0))


def create_segmented_tabs(master, values, on_change):
    seg_holder = [None]

    def _sync_contrast(active_val):
        seg_w = seg_holder[0]
        if seg_w is None:
            return
        try:
            bdict = getattr(seg_w, "_buttons_dict", {})
            for val_k, btn in bdict.items():
                btn.configure(text_color="#FFFFFF" if val_k == active_val else cfg.get_color("text_main"))
        except Exception:
            pass

    def _wrapped(val):
        sound_fx.play_tab()
        _sync_contrast(val)
        on_change(val)

    seg = ctk.CTkSegmentedButton(
        master,
        values=values,
        font=("Segoe UI Semibold", 11),
        height=32,
        corner_radius=cfg.get_radius("button"),
        fg_color=cfg.get_color("card_base"),
        selected_color=cfg.get_color("accent"),
        selected_hover_color=cfg.get_hover("accent_hover", "accent"),
        unselected_color=cfg.get_color("card_base"),
        unselected_hover_color=cfg.get_hover("card_hover", "card_base"),
        text_color=cfg.get_color("text_main"),
        command=_wrapped
    )
    seg_holder[0] = seg
    orig_set = seg.set

    def _patched_set(value, from_variable_callback=False, from_button_callback=False):
        res = orig_set(value, from_variable_callback=from_variable_callback, from_button_callback=from_button_callback)
        _sync_contrast(value)
        return res

    seg.set = _patched_set
    if values:
        seg.set(values[0])
    return seg


class HashReportModal(ctk.CTkToplevel):
    def __init__(self, master, info):
        super().__init__(master)
        prepare_modal_window(self)
        self.title("MD5 / SHA-1 / CRC32")
        self.configure(fg_color=cfg.get_color("bg_main"))
        self.transient(master)
        apply_window_icon(self)
        self.after(80, lambda: apply_window_icon(self))

        ctk.CTkLabel(
            self, text=info["filename"], font=("Segoe UI Semibold", 14),
            text_color=cfg.get_color("text_main")
        ).pack(pady=(18, 4), padx=20, anchor="w")
        ctk.CTkLabel(
            self, text=f"{t('game_size')}: {info['size_str']}",
            font=("Consolas", 11), text_color=cfg.get_color("text_muted")
        ).pack(pady=(0, 12), padx=20, anchor="w")

        box = ctk.CTkTextbox(
            self, font=("Consolas", 12), height=130,
            fg_color=cfg.get_color("card_base"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
            corner_radius=cfg.get_radius("card")
        )
        box.pack(fill="x", padx=20, pady=6)
        report_txt = (
            f"CRC32 : {info['crc32']}\n"
            f"MD5   : {info['md5']}\n"
            f"SHA-1 : {info['sha1']}\n"
        )
        box.insert("1.0", report_txt)

        def copy_clip():
            self.clipboard_clear()
            self.clipboard_append(report_txt)
            sound_fx.play_success()

        def close_modal():
            sound_fx.play_close()
            self.destroy()

        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(fill="x", padx=20, pady=15)
        ctk.CTkButton(
            btn_row, text="Copy Hashes", height=34,
            fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
            corner_radius=cfg.get_radius("button"), command=copy_clip
        ).pack(side="left", expand=True, fill="x", padx=(0, 6))
        ctk.CTkButton(
            btn_row, text=t("btn_close"), height=34,
            fg_color=cfg.get_color("card_base"), hover_color=cfg.get_hover("card_hover", "card_base"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_main"),
            corner_radius=cfg.get_radius("button"), command=close_modal
        ).pack(side="right", expand=True, fill="x", padx=(6, 0))
        reveal_modal_window(self, master, 540, 330, grab=True)


class UsbOptimizerPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        PageHeader(self, t("tab_usb"), t("usb_sub")).grid(
            row=0, column=0, sticky="ew", pady=(0, 12)
        )

        self.tab_names = [t("usb_mode_drives"), t("usb_mode_defrag")]
        self.seg = create_segmented_tabs(self, self.tab_names, self.switch_mode)
        self.seg.grid(row=1, column=0, sticky="ew", pady=(0, 12))

        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.grid(row=2, column=0, sticky="nsew")
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(0, weight=1)

        self.frm_drives = ctk.CTkFrame(self.body, fg_color="transparent")
        self.frm_defrag = ctk.CTkFrame(self.body, fg_color="transparent")
        self.selected_game_item = None
        self.scanned_items = []

        self._build_drives_subpage()
        self._build_defrag_subpage()
        self.switch_mode(self.tab_names[0])

    def _build_drives_subpage(self):
        self.frm_drives.grid_columnconfigure(0, weight=1)
        self.frm_drives.grid_rowconfigure(1, weight=1)

        top = ctk.CTkFrame(self.frm_drives, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ctk.CTkButton(
            top, text=t("usb_ref"), width=110, height=32, font=("Segoe UI Semibold", 11),
            fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
            corner_radius=cfg.get_radius("button"),
            command=self._manual_refresh
        ).pack(side="right")

        self.drives_list = ctk.CTkScrollableFrame(
            self.frm_drives, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        self.drives_list.grid(row=1, column=0, sticky="nsew")

    def _manual_refresh(self):
        sound_fx.play_click()
        self._last_usb_page_sig = None
        UsbDetector.get_removable_drives(force=True)
        self.refresh()

    def _build_defrag_subpage(self):
        self.frm_defrag.grid_columnconfigure(0, weight=1)
        self.frm_defrag.grid_rowconfigure(1, weight=1)

        ctrl = ctk.CTkFrame(
            self.frm_defrag, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        ctrl.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ctrl.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(ctrl, text=t("opl_target_root"), font=("Segoe UI", 12, "bold")).grid(row=0, column=0, padx=15, pady=12, sticky="w")
        self.cmb_defrag_drv = ctk.CTkComboBox(
            ctrl, values=[t("inst_err_nodrive")], height=34,
            corner_radius=cfg.get_radius("entry")
        )
        self.cmb_defrag_drv.grid(row=0, column=1, padx=(0, 8), pady=12, sticky="ew")

        ctk.CTkButton(
            ctrl, text=t("btn_browse"), width=95, height=34, font=("Segoe UI", 11, "bold"),
            fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"),
            corner_radius=cfg.get_radius("button"), command=self.browse_defrag_folder
        ).grid(row=0, column=2, padx=(0, 8), pady=12)

        self.btn_scan_defrag = ctk.CTkButton(
            ctrl, text=t("defrag_scan_btn"), height=34, font=("Segoe UI", 11, "bold"),
            fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
            corner_radius=cfg.get_radius("button"), command=self.scan_fragmentation
        )
        self.btn_scan_defrag.grid(row=0, column=3, padx=(0, 15), pady=12)

        self.defrag_scroll = ctk.CTkScrollableFrame(
            self.frm_defrag, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        self.defrag_scroll.grid(row=1, column=0, sticky="nsew", pady=(0, 10))

        bot = ctk.CTkFrame(
            self.frm_defrag, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        bot.grid(row=2, column=0, sticky="ew")

        btn_row = ctk.CTkFrame(bot, fg_color="transparent")
        btn_row.pack(fill="x", padx=15, pady=(12, 8))

        self.btn_opt_sel = ctk.CTkButton(
            btn_row, text=t("defrag_fix_one"), height=36, font=("Segoe UI", 11, "bold"),
            fg_color=cfg.get_color("success"), corner_radius=cfg.get_radius("button"),
            command=self.optimize_selected
        )
        self.btn_opt_sel.pack(side="left", expand=True, fill="x", padx=(0, 6))

        self.btn_opt_all = ctk.CTkButton(
            btn_row, text=t("defrag_fix_all"), height=36, font=("Segoe UI", 11, "bold"),
            fg_color=cfg.get_color("warning"), text_color="#000000",
            corner_radius=cfg.get_radius("button"), command=self.optimize_all
        )
        self.btn_opt_all.pack(side="left", expand=True, fill="x", padx=6)

        self.btn_hash = ctk.CTkButton(
            btn_row, text=t("defrag_hash_btn"), height=36, font=("Segoe UI", 11, "bold"),
            fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
            corner_radius=cfg.get_radius("button"), command=self.verify_selected_hash
        )
        self.btn_hash.pack(side="left", expand=True, fill="x", padx=(6, 0))

        self.lbl_defrag_status = ctk.CTkLabel(
            bot, text=t("inst_ready"), font=("Consolas", 11),
            text_color=cfg.get_color("text_muted")
        )
        self.lbl_defrag_status.pack(anchor="w", padx=16, pady=(0, 4))

        self.prog_defrag = ctk.CTkProgressBar(bot, progress_color=cfg.get_color("highlight"))
        self.prog_defrag.pack(fill="x", padx=16, pady=(0, 12))
        self.prog_defrag.set(0)

    def switch_mode(self, mode_label):
        with freeze_redraw(self.app):
            self.frm_drives.grid_remove()
            self.frm_defrag.grid_remove()
            if mode_label == self.tab_names[0]:
                self.frm_drives.grid(row=0, column=0, sticky="nsew")
                sync_ctk_layout(self.frm_drives, reset_scroll=True)
            else:
                self.frm_defrag.grid(row=0, column=0, sticky="nsew")
                if not self.scanned_items:
                    self._render_defrag_items()
                sync_ctk_layout(self.frm_defrag, reset_scroll=True)

    def switch_to_defrag(self):
        self.seg.set(self.tab_names[1])
        self.switch_mode(self.tab_names[1])

    def browse_defrag_folder(self):
        sound_fx.play_click()
        p = filedialog.askdirectory()
        if p:
            self.cmb_defrag_drv.set(p)
            self.scan_fragmentation()

    def _fix_opl_folders(self, mp):
        sound_fx.play_click()
        DriveManager.create_opl_structure(mp)
        sound_fx.play_success()
        NotificationPopup(self.app, t("usb_fix_done"), "success")
        self._last_usb_page_sig = None
        self.refresh()

    def refresh(self):
        drives = UsbDetector.get_removable_drives(force=False)
        # Atualiza combo da aba de desfragmentação
        d_vals = [d["mountpoint"] for d in drives]
        if getattr(self, "_last_defrag_vals", None) != d_vals:
            self._last_defrag_vals = list(d_vals)
            if d_vals:
                self.cmb_defrag_drv.configure(values=d_vals)
                if self.cmb_defrag_drv.get() in ("", t("inst_err_nodrive")):
                    self.cmb_defrag_drv.set(d_vals[0])
            else:
                self.cmb_defrag_drv.configure(values=[t("inst_err_nodrive")])

        opl_cache = {}
        sig_items = []
        for d in drives:
            mp = d["mountpoint"]
            opl_info = DriveManager.analyze_opl_structure(mp)
            opl_cache[mp] = opl_info
            sig_items.append((
                mp, d["fstype"], d["used_str"], d["total_str"], d["percent"],
                tuple(sorted(opl_info["folders"].items()))
            ))
        sig = tuple(sig_items)
        if getattr(self, "_last_usb_page_sig", None) == sig:
            return
        self._last_usb_page_sig = sig

        # Renderiza lista de unidades OPL atomicamente sem piscar
        with freeze_redraw(self.app):
            for w in self.drives_list.winfo_children():
                w.destroy()
            if not drives:
                ctk.CTkLabel(
                    self.drives_list, text=t("dash_no_usb"),
                    font=("Segoe UI", 13), text_color=cfg.get_color("text_muted")
                ).pack(pady=50)
                sync_ctk_layout(self.drives_list, reset_scroll=True)
                return

            for d in drives:
                mp = d["mountpoint"]
                opl_info = opl_cache.get(mp) or DriveManager.analyze_opl_structure(mp)
                card = HoverCard(self.drives_list, fg_color=cfg.get_color("bg_main"))
                card.pack(fill="x", padx=10, pady=6)

                top_r = ctk.CTkFrame(card, fg_color="transparent")
                top_r.pack(fill="x", padx=16, pady=(12, 6))
                ctk.CTkLabel(
                    top_r, text=f"{mp}  [{d['fstype']}]",
                    font=("Consolas", 13, "bold"), text_color=cfg.get_color("text_main")
                ).pack(side="left")
                ctk.CTkLabel(
                    top_r, text=f"{d['used_str']} / {d['total_str']}  ({d['free_str']} free)",
                    font=("Consolas", 11), text_color=cfg.get_color("text_muted")
                ).pack(side="right")

                bar = ctk.CTkProgressBar(card, height=6, progress_color=cfg.get_color("accent"))
                bar.pack(fill="x", padx=16, pady=(0, 10))
                bar.set(min(1.0, d["percent"] / 100.0))

                pills_row = ctk.CTkFrame(card, fg_color="transparent")
                pills_row.pack(fill="x", padx=16, pady=(0, 12))
                for folder_name, exists in opl_info["folders"].items():
                    col = cfg.get_color("success") if exists else cfg.get_color("text_muted")
                    lbl_txt = f"[{folder_name}]" if exists else f"{folder_name}"
                    ctk.CTkLabel(
                        pills_row, text=lbl_txt, font=("Consolas", 10, "bold" if exists else "normal"), text_color=col
                    ).pack(side="left", padx=(0, 10))

                ctk.CTkButton(
                    pills_row, text=t("usb_fix_btn"), height=28, font=("Segoe UI Semibold", 11),
                    fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
                    corner_radius=cfg.get_radius("button"),
                    command=lambda m=mp: self._fix_opl_folders(m)
                ).pack(side="right")

    def scan_fragmentation(self):
        sound_fx.play_click()
        root = self.cmb_defrag_drv.get().strip()
        if not root or root == t("inst_err_nodrive") or not os.path.exists(root):
            sound_fx.play_error()
            messagebox.showerror(t("error"), t("batch_err_nodrive"))
            return
        self.scanned_items = UsbDefragWorker.scan_usb_games(root)
        self.selected_game_item = self.scanned_items[0] if self.scanned_items else None
        frag_count = sum(1 for x in self.scanned_items if x["is_fragmented"])
        self.lbl_defrag_status.configure(
            text=f"Scanned {len(self.scanned_items)} file(s) — Fragmented: {frag_count}"
        )
        sound_fx.play_success()
        self._render_defrag_items()

    def _render_defrag_items(self):
        for w in self.defrag_scroll.winfo_children():
            w.destroy()
        if not self.scanned_items:
            ctk.CTkLabel(
                self.defrag_scroll, text=t("defrag_empty"),
                font=("Segoe UI", 12), text_color=cfg.get_color("text_muted")
            ).pack(pady=45)
            return

        for item in self.scanned_items:
            is_sel = self.selected_game_item and self.selected_game_item["path"] == item["path"]
            is_frag = item["is_fragmented"]
            status_col = cfg.get_color("danger") if is_frag else cfg.get_color("success")
            status_txt = t("defrag_bad").replace("{n}", str(item["fragments"])) if is_frag else t("defrag_ok")

            row = ctk.CTkFrame(
                self.defrag_scroll,
                fg_color=cfg.get_color("card_hover") if is_sel else cfg.get_color("bg_main"),
                corner_radius=cfg.get_radius("chip"),
                border_width=cfg.get_border_width(),
                border_color=cfg.get_color("accent") if is_sel else cfg.get_color("border"),
                height=48
            )
            row.pack(fill="x", padx=6, pady=3)
            row.pack_propagate(False)

            ctk.CTkFrame(row, width=4, fg_color=status_col, corner_radius=0).pack(side="left", fill="y", padx=(0, 10))
            ctk.CTkLabel(
                row, text=item["name"], font=("Segoe UI", 12, "bold"),
                text_color=cfg.get_color("text_main")
            ).pack(side="left", padx=(0, 8))
            ctk.CTkLabel(
                row, text=f"[{item['rel_path']} • {item['size_str']}]",
                font=("Consolas", 10), text_color=cfg.get_color("text_muted")
            ).pack(side="left")
            ctk.CTkLabel(
                row, text=status_txt, font=("Segoe UI", 11, "bold"), text_color=status_col
            ).pack(side="right", padx=14)

            def on_sel(e, it=item):
                sound_fx.play_click()
                self.selected_game_item = it
                self._render_defrag_items()

            row.bind("<Button-1>", on_sel)
            for ch in row.winfo_children():
                ch.bind("<Button-1>", on_sel)

    def _run_defrag_targets(self, paths):
        if not paths:
            sound_fx.play_warning()
            return
        self.btn_opt_sel.configure(state="disabled")
        self.btn_opt_all.configure(state="disabled")
        self.prog_defrag.set(0)
        if hasattr(self.app, "begin_tab_task"):
            self.app.begin_tab_task("usb")

        def on_done(summary):
            def ui():
                if hasattr(self.app, "end_tab_task"):
                    self.app.end_tab_task("usb")
                self.btn_opt_sel.configure(state="normal")
                self.btn_opt_all.configure(state="normal")
                self.prog_defrag.set(1.0)
                sound_fx.play_success()
                self.scan_fragmentation()
                messagebox.showinfo(t("success"), t("defrag_done"))
            self.app.after(0, ui)

        def on_err(err):
            def ui():
                if hasattr(self.app, "end_tab_task"):
                    self.app.end_tab_task("usb")
                self.btn_opt_sel.configure(state="normal")
                self.btn_opt_all.configure(state="normal")
                sound_fx.play_error()
                _report_crit(self.app, "Otimizador USB (Defrag)", err)
            self.app.after(0, ui)

        UsbDefragWorker.defragment_files(
            paths,
            cb_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog_defrag, "set", val)),
            cb_log=lambda m: self.app.after(0, lambda msg=m: safe_widget_call(self.lbl_defrag_status, "configure", text=msg)),
            cb_done=on_done,
            cb_err=on_err
        )

    def optimize_selected(self):
        sound_fx.play_click()
        if not self.selected_game_item:
            return
        self._run_defrag_targets([self.selected_game_item["path"]])

    def optimize_all(self):
        sound_fx.play_click()
        frag_paths = [x["path"] for x in self.scanned_items if x["is_fragmented"]]
        if not frag_paths and self.scanned_items:
            NotificationPopup(self.app, t("defrag_ok"), "success")
            return
        self._run_defrag_targets(frag_paths)

    def verify_selected_hash(self):
        sound_fx.play_click()
        if not self.selected_game_item:
            return
        self.btn_hash.configure(state="disabled")
        self.prog_defrag.set(0)
        self.lbl_defrag_status.configure(text=f"Calculating CRC32 / MD5 / SHA-1: {self.selected_game_item['filename']}...")
        if hasattr(self.app, "begin_tab_task"):
            self.app.begin_tab_task("usb")

        UsbDefragWorker.compute_hashes(
            self.selected_game_item["path"],
            cb_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog_defrag, "set", val)),
            cb_done=self._on_hash_done,
            cb_err=self._on_hash_err
        )

    def _on_hash_done(self, info):
        def _ui():
            if hasattr(self.app, "end_tab_task"):
                self.app.end_tab_task("usb")
            self.btn_hash.configure(state="normal")
            self.lbl_defrag_status.configure(text=f"MD5: {info['md5']}")
            sound_fx.play_success()
            HashReportModal(self.app, info)
        self.app.after(0, _ui)

    def _on_hash_err(self, err):
        def _ui():
            if hasattr(self.app, "end_tab_task"):
                self.app.end_tab_task("usb")
            self.btn_hash.configure(state="normal")
            sound_fx.play_error()
            _report_crit(self.app, "Verificar Hash (MD5/SHA-1)", err)
        self.app.after(0, _ui)


class OplConfigPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure((0, 1), weight=1)
        self.grid_rowconfigure(2, weight=1)

        PageHeader(self, t("tab_opl_cfg"), t("opl_cfg_sub")).grid(
            row=0, column=0, columnspan=2, sticky="ew", pady=(0, 14)
        )

        top_card = ctk.CTkFrame(
            self, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        top_card.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        top_card.grid_columnconfigure((1, 3), weight=1)

        ctk.CTkLabel(top_card, text=t("opl_target_root"), font=("Segoe UI", 11, "bold")).grid(row=0, column=0, padx=(16, 8), pady=(14, 6), sticky="w")
        self.cmb_root = ctk.CTkComboBox(
            top_card, values=[t("inst_err_nodrive")], height=32,
            corner_radius=cfg.get_radius("entry"), command=lambda _: self.populate_games()
        )
        self.cmb_root.grid(row=0, column=1, padx=(0, 6), pady=(14, 6), sticky="ew")
        ctk.CTkButton(
            top_card, text=t("btn_browse"), width=85, height=32, font=("Segoe UI", 11, "bold"),
            fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"),
            corner_radius=cfg.get_radius("button"), command=self.browse_root
        ).grid(row=0, column=2, padx=(0, 14), pady=(14, 6))

        ctk.CTkLabel(top_card, text=t("opl_preset_lbl"), font=("Segoe UI", 11, "bold"), text_color=cfg.get_color("highlight")).grid(row=0, column=3, padx=(4, 8), pady=(14, 6), sticky="w")
        self.var_preset = ctk.StringVar(value="— Custom / Manual —")
        ctk.CTkOptionMenu(
            top_card, variable=self.var_preset, values=list(OplCfgManager.COMMUNITY_PRESETS.keys()),
            height=32, corner_radius=cfg.get_radius("entry"), command=self.apply_preset
        ).grid(row=0, column=3, padx=(155, 16), pady=(14, 6), sticky="ew")

        ctk.CTkLabel(top_card, text=t("opl_game_sel"), font=("Segoe UI", 11, "bold")).grid(row=1, column=0, padx=(16, 8), pady=(4, 14), sticky="w")
        self.cmb_games = ctk.CTkComboBox(
            top_card, values=["SLUS_209.46 - God of War II"], height=32,
            corner_radius=cfg.get_radius("entry"), command=self.on_game_picked
        )
        self.cmb_games.grid(row=1, column=1, columnspan=2, padx=(0, 14), pady=(4, 14), sticky="ew")

        id_box = ctk.CTkFrame(top_card, fg_color="transparent")
        id_box.grid(row=1, column=3, padx=(4, 16), pady=(4, 14), sticky="ew")
        ctk.CTkLabel(id_box, text="ID:", font=("Consolas", 12, "bold"), text_color=cfg.get_color("accent")).pack(side="left", padx=(0, 6))
        self.ent_id = ctk.CTkEntry(id_box, width=130, height=32, font=("Consolas", 12, "bold"), corner_radius=cfg.get_radius("entry"))
        self.ent_id.pack(side="left", padx=(0, 8))
        self.ent_id.insert(0, "SLUS_209.46")
        self.ent_title = ctk.CTkEntry(id_box, placeholder_text="Game Title", height=32, corner_radius=cfg.get_radius("entry"))
        self.ent_title.pack(side="left", fill="x", expand=True)

        # Coluna Esquerda: Modos 1..6
        left_card = ctk.CTkFrame(
            self, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        left_card.grid(row=2, column=0, sticky="nsew", padx=(0, 6))

        ctk.CTkLabel(
            left_card, text=t("opl_modes_hdr"), font=("Segoe UI", 12, "bold"),
            text_color=cfg.get_color("accent")
        ).pack(anchor="w", padx=18, pady=(16, 10))

        self.mode_vars = {}
        for m in range(1, 7):
            v = ctk.BooleanVar(value=False)
            self.mode_vars[m] = v
            ctk.CTkSwitch(
                left_card, text=t(f"opl_m{m}"), variable=v,
                font=("Segoe UI", 10), progress_color=cfg.get_color("accent"),
                command=sound_fx.play_click
            ).pack(anchor="w", padx=16, pady=8)

        right_card = ctk.CTkFrame(
            self, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        right_card.grid(row=2, column=1, sticky="nsew", padx=(6, 0))

        ctk.CTkLabel(
            right_card, text=t("opl_gsm_hdr"), font=("Segoe UI", 12, "bold"),
            text_color=cfg.get_color("highlight")
        ).pack(anchor="w", padx=18, pady=(16, 10))

        self.var_gsm = ctk.BooleanVar(value=False)
        ctk.CTkSwitch(
            right_card, text=t("opl_enable_gsm"), variable=self.var_gsm,
            font=("Segoe UI", 11, "bold"), progress_color=cfg.get_color("success"),
            command=sound_fx.play_click
        ).pack(anchor="w", padx=18, pady=(4, 8))

        ctk.CTkLabel(right_card, text=t("opl_gsm_vmode"), font=("Segoe UI", 11)).pack(anchor="w", padx=18, pady=(2, 4))
        self.var_gsm_mode = ctk.StringVar(value="HDTV 480p @60Hz (Progressive)")
        ctk.CTkOptionMenu(
            right_card, variable=self.var_gsm_mode,
            values=list(OplCfgManager.GSM_MODES.keys()),
            height=32, corner_radius=cfg.get_radius("entry"),
            command=lambda _: sound_fx.play_click()
        ).pack(fill="x", padx=18, pady=(0, 8))

        self.var_field_fix = ctk.BooleanVar(value=False)
        ctk.CTkSwitch(
            right_card, text=t("opl_field_fix"), variable=self.var_field_fix,
            font=("Segoe UI", 10), command=sound_fx.play_click
        ).pack(anchor="w", padx=18, pady=6)

        self.var_wide = ctk.BooleanVar(value=False)
        ctk.CTkSwitch(
            right_card, text=t("opl_wide_chk"), variable=self.var_wide,
            font=("Segoe UI", 10, "bold"), text_color=cfg.get_color("highlight"),
            progress_color=cfg.get_color("accent"), command=sound_fx.play_click
        ).pack(anchor="w", padx=18, pady=8)

        ctk.CTkLabel(right_card, text=t("opl_dma_lbl"), font=("Segoe UI", 11)).pack(anchor="w", padx=18, pady=(4, 4))
        self.var_dma = ctk.StringVar(value="UDMA 4 (Fastest / Default)")
        ctk.CTkOptionMenu(
            right_card, variable=self.var_dma,
            values=list(OplCfgManager.DMA_MODES.keys()),
            height=32, corner_radius=cfg.get_radius("entry"),
            command=lambda _: sound_fx.play_click()
        ).pack(fill="x", padx=18, pady=(0, 14))

        act = ctk.CTkFrame(right_card, fg_color="transparent")
        act.pack(fill="x", padx=18, pady=(4, 16), side="bottom")
        ctk.CTkButton(
            act, text=t("opl_load_btn"), height=38, font=("Segoe UI", 11, "bold"),
            fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"),
            corner_radius=cfg.get_radius("button"), command=self.load_current_cfg
        ).pack(side="left", expand=True, fill="x", padx=(0, 6))
        ctk.CTkButton(
            act, text=t("opl_save_btn"), height=38, font=("Segoe UI", 12, "bold"),
            fg_color=cfg.get_color("success"), corner_radius=cfg.get_radius("button"),
            command=self.save_current_cfg
        ).pack(side="right", expand=True, fill="x", padx=(6, 0))

    def select_external_game(self, game_data):
        gid = game_data.get("id", "")
        if gid and gid != "Unknown":
            self.ent_id.delete(0, "end")
            self.ent_id.insert(0, ArtScraperWorker.format_opl_id(gid))
        self.ent_title.delete(0, "end")
        self.ent_title.insert(0, game_data.get("name", ""))
        self.load_current_cfg(silent=True)

    def browse_root(self):
        sound_fx.play_click()
        p = filedialog.askdirectory()
        if p:
            self.cmb_root.set(p)
            self.populate_games()

    def refresh(self):
        drives = UsbDetector.get_removable_drives()
        vals = [d["mountpoint"] for d in drives]
        if vals:
            self.cmb_root.configure(values=vals)
            if self.cmb_root.get() in ("", t("inst_err_nodrive")):
                self.cmb_root.set(vals[0])
        else:
            fallback = os.path.join(os.path.expanduser("~"), "Desktop")
            self.cmb_root.configure(values=[fallback])
            if self.cmb_root.get() in ("", t("inst_err_nodrive")):
                self.cmb_root.set(fallback)
        self.populate_games()

    def populate_games(self):
        root = self.cmb_root.get().strip()
        games = OplCfgManager.discover_games(root, self.app.library.games)
        if games:
            labels = [f"{g['opl_id']} - {g['title']}" for g in games]
            self.cmb_games.configure(values=labels)
            self.cmb_games.set(labels[0])
            self.on_game_picked(labels[0], play_snd=False)

    def on_game_picked(self, val, play_snd=True):
        if play_snd:
            sound_fx.play_click()
        if " - " in val:
            oid, title = val.split(" - ", 1)
            self.ent_id.delete(0, "end")
            self.ent_id.insert(0, oid.strip())
            self.ent_title.delete(0, "end")
            self.ent_title.insert(0, title.strip())
            self.load_current_cfg(silent=True)

    def apply_preset(self, preset_name):
        sound_fx.play_click()
        preset = OplCfgManager.COMMUNITY_PRESETS.get(preset_name)
        if not preset:
            return
        for m in range(1, 7):
            self.mode_vars[m].set(m in preset["modes"])
        self.var_dma.set(OplCfgManager.INV_DMA_MODES.get(preset.get("dma", 7), "UDMA 4 (Fastest / Default)"))
        self.var_wide.set(bool(preset.get("wide", False)))

    def load_current_cfg(self, silent=False):
        if not silent:
            sound_fx.play_click()
        root = self.cmb_root.get().strip()
        gid = self.ent_id.get().strip()
        if not root or not gid:
            return
        st = OplCfgManager.load_cfg(root, gid)
        for m in range(1, 7):
            self.mode_vars[m].set(st["modes"].get(m, False))
        self.var_dma.set(st["dma_label"])
        self.var_gsm.set(st["enable_gsm"])
        self.var_gsm_mode.set(st["gsm_mode_label"])
        self.var_field_fix.set(st["gsm_field_fix"])
        self.var_wide.set(st["widescreen"])
        if st["title"]:
            self.ent_title.delete(0, "end")
            self.ent_title.insert(0, st["title"])
        if not silent:
            NotificationPopup(self.app, f"Loaded {st['opl_id']}.cfg" if st["exists"] else "No existing .cfg (defaults shown)", "info")

    def save_current_cfg(self):
        sound_fx.play_click()
        root = self.cmb_root.get().strip()
        gid = self.ent_id.get().strip()
        if not root or not os.path.exists(root) or not gid:
            sound_fx.play_error()
            messagebox.showerror(t("error"), t("batch_err_nodrive"))
            return
        try:
            payload = {
                "title": self.ent_title.get().strip(),
                "modes": {m: self.mode_vars[m].get() for m in range(1, 7)},
                "dma_label": self.var_dma.get(),
                "enable_gsm": self.var_gsm.get(),
                "gsm_mode_label": self.var_gsm_mode.get(),
                "gsm_field_fix": self.var_field_fix.get(),
                "widescreen": self.var_wide.get()
            }
            saved_path = OplCfgManager.save_cfg(root, gid, payload)
            sound_fx.play_success()
            NotificationPopup(self.app, f"Saved: {os.path.basename(saved_path)}", "success")
            messagebox.showinfo(t("success"), f"{t('cfg_succ')}\n{saved_path}")
        except Exception as e:
            sound_fx.play_error()
            _report_crit(self.app, "Configurações OPL (.CFG)", e)


class ArtScraperV2Page(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.detected_ids = []
        self._img_refs = []
        self.grid_columnconfigure(0, weight=5)
        self.grid_columnconfigure(1, weight=6)
        self.grid_rowconfigure(1, weight=1)

        PageHeader(self, t("art_title"), t("art_desc")).grid(
            row=0, column=0, columnspan=2, sticky="ew", pady=(0, 14)
        )

        left = ctk.CTkFrame(
            self, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        left.grid(row=1, column=0, sticky="nsew", padx=(0, 6))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(4, weight=1)

        drv_frm = ctk.CTkFrame(left, fg_color="transparent")
        drv_frm.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 10))
        self.cmb_drv = ctk.CTkComboBox(drv_frm, values=["None"], height=32, corner_radius=cfg.get_radius("entry"))
        self.cmb_drv.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(
            drv_frm, text=t("btn_browse"), width=85, height=32, font=("Segoe UI", 11, "bold"),
            fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"),
            corner_radius=cfg.get_radius("button"), command=self.browse_target
        ).pack(side="left")

        chk_grid = ctk.CTkFrame(left, fg_color=cfg.get_color("bg_main"), corner_radius=cfg.get_radius("chip"))
        chk_grid.grid(row=1, column=0, sticky="ew", padx=16, pady=6)
        chk_grid.grid_columnconfigure((0, 1), weight=1)

        slot_labels = [
            ("COV", t("art_cov")), ("COV2", t("art_cov2")),
            ("DISC", t("art_disc")), ("BG", t("art_bg")),
            ("SCR", t("art_scr")), ("LGO", t("art_lgo"))
        ]
        self.slot_vars = {}
        for idx, (slot_code, lbl_txt) in enumerate(slot_labels):
            v = ctk.BooleanVar(value=True)
            self.slot_vars[slot_code] = v
            ctk.CTkCheckBox(
                chk_grid, text=lbl_txt, variable=v, font=("Segoe UI", 11),
                command=sound_fx.play_click
            ).grid(row=idx // 2, column=idx % 2, sticky="w", padx=12, pady=6)

        btn_row = ctk.CTkFrame(left, fg_color="transparent")
        btn_row.grid(row=2, column=0, sticky="ew", padx=16, pady=8)
        ctk.CTkButton(
            btn_row, text=t("art_scan"), height=36, font=("Segoe UI", 11, "bold"),
            fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
            corner_radius=cfg.get_radius("button"), command=self.scan_games
        ).pack(side="left", expand=True, fill="x", padx=(0, 5))
        self.btn_dl = ctk.CTkButton(
            btn_row, text=t("art_dl"), height=36, font=("Segoe UI", 11, "bold"),
            fg_color=cfg.get_color("success"), corner_radius=cfg.get_radius("button"),
            command=self.start_download
        )
        self.btn_dl.pack(side="right", expand=True, fill="x", padx=(5, 0))

        self.prog = ctk.CTkProgressBar(left, progress_color=cfg.get_color("highlight"))
        self.prog.grid(row=3, column=0, sticky="ew", padx=16, pady=(2, 8))
        self.prog.set(0)

        self.log_box = ctk.CTkTextbox(
            left, font=("Consolas", 10), fg_color=cfg.get_color("bg_main"),
            corner_radius=cfg.get_radius("entry")
        )
        self.log_box.grid(row=4, column=0, sticky="nsew", padx=16, pady=(0, 16))

        # Painel Direito: Pré-visualização ao vivo das 6 Artes
        right = ctk.CTkFrame(
            self, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        right.grid(row=1, column=1, sticky="nsew", padx=(6, 0))
        right.grid_columnconfigure((0, 1, 2), weight=1)
        right.grid_rowconfigure((2, 3), weight=1)

        hdr_r = ctk.CTkFrame(right, fg_color="transparent")
        hdr_r.grid(row=0, column=0, columnspan=3, sticky="ew", padx=16, pady=(14, 6))
        ctk.CTkLabel(
            hdr_r, text=t("art_preview_hdr"), font=("Segoe UI", 12, "bold"),
            text_color=cfg.get_color("highlight")
        ).pack(side="left")
        ctk.CTkButton(
            hdr_r, text=t("btn_open_folder"), width=110, height=28, font=("Segoe UI", 10, "bold"),
            fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"),
            corner_radius=cfg.get_radius("button"), command=self.open_art_dir
        ).pack(side="right")

        self.cmb_prev_id = ctk.CTkComboBox(
            right, values=["SLUS-20946"], height=32,
            corner_radius=cfg.get_radius("entry"),
            command=lambda _: [sound_fx.play_click(), self.render_preview()]
        )
        self.cmb_prev_id.grid(row=1, column=0, columnspan=3, sticky="ew", padx=16, pady=(0, 10))

        self.preview_tiles = {}
        for idx, slot_code in enumerate(ArtScraperV2Worker.ART_SLOTS):
            tile = ctk.CTkFrame(
                right, fg_color=cfg.get_color("bg_main"),
                corner_radius=cfg.get_radius("chip"),
                border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
            )
            tile.grid(row=2 + (idx // 3), column=idx % 3, sticky="nsew", padx=6, pady=6)
            ctk.CTkLabel(
                tile, text=slot_code, font=("Consolas", 10, "bold"),
                text_color=cfg.get_color("accent")
            ).pack(pady=(6, 2))
            img_lbl = ctk.CTkLabel(
                tile, text=t("art_no_img"), font=("Segoe UI", 10),
                text_color=cfg.get_color("text_muted")
            )
            img_lbl.pack(expand=True, fill="both", padx=6, pady=(0, 6))
            self.preview_tiles[slot_code] = img_lbl

    def browse_target(self):
        sound_fx.play_click()
        p = filedialog.askdirectory()
        if p:
            self.cmb_drv.set(p)
            self.scan_games()

    def open_art_dir(self):
        sound_fx.play_click()
        root = self.cmb_drv.get().strip()
        if root and os.path.exists(root):
            art_d = os.path.join(root, "ART") if not root.upper().endswith("ART") else root
            os.makedirs(art_d, exist_ok=True)
            open_path_in_file_manager(art_d)

    def refresh(self):
        drives = DriveManager.get_drives()
        vals = [d["mountpoint"] for d in drives]
        if vals:
            self.cmb_drv.configure(values=vals)
            if self.cmb_drv.get() in ("", "None"):
                self.cmb_drv.set(vals[0])

    def scan_games(self):
        sound_fx.play_click()
        mp = self.cmb_drv.get().strip()
        ids = []
        if mp and os.path.exists(mp):
            ids.extend(ArtScraperWorker.scan_for_ids(mp))
        for g in self.app.library.games:
            gid = g.get("id", "Unknown")
            if gid != "Unknown" and gid not in ids:
                ids.append(gid)
        self.detected_ids = sorted(set(ids))
        self.log_box.insert("end", f"Detected {len(self.detected_ids)} game ID(s).\n")
        self.log_box.see("end")
        if self.detected_ids:
            self.cmb_prev_id.configure(values=self.detected_ids)
            self.cmb_prev_id.set(self.detected_ids[0])
            sound_fx.play_success()
            self.render_preview()

    def render_preview(self):
        self._img_refs.clear()
        root = self.cmb_drv.get().strip()
        gid = self.cmb_prev_id.get().strip()
        if not root or not os.path.exists(root) or not gid:
            return
        local_map = ArtScraperV2Worker.find_local_arts(root, gid)
        for slot_code, lbl in self.preview_tiles.items():
            fp = local_map.get(slot_code)
            if fp and PIL_SUPPORT and os.path.exists(fp):
                try:
                    pil_im = Image.open(fp)
                    pil_im.thumbnail((115, 125))
                    ctk_im = ctk.CTkImage(light_image=pil_im, dark_image=pil_im, size=pil_im.size)
                    self._img_refs.append(ctk_im)
                    lbl.configure(image=ctk_im, text="")
                    continue
                except Exception:
                    pass
            lbl.configure(image=None, text="Saved" if fp else t("art_no_img"))

    def start_download(self):
        sound_fx.play_click()
        root = self.cmb_drv.get().strip()
        if not root or root == "None" or not os.path.exists(root):
            sound_fx.play_error()
            messagebox.showerror(t("error"), t("batch_err_nodrive"))
            return
        ids = self.detected_ids or ([self.cmb_prev_id.get().strip()] if self.cmb_prev_id.get().strip() else [])
        if not ids:
            self.scan_games()
            ids = self.detected_ids
        if not ids:
            return

        selected_slots = [k for k, v in self.slot_vars.items() if v.get()]
        self.btn_dl.configure(state="disabled")
        self.prog.set(0)
        if hasattr(self.app, "begin_tab_task"):
            self.app.begin_tab_task("art")

        ArtScraperV2Worker.download_full_kit(
            root, ids, selected_slots, overwrite=False,
            cb_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog, "set", val)),
            cb_log=self._append_art_log,
            cb_item_done=self._on_art_item_done,
            cb_done=self._on_art_all_done,
            cb_err=self._on_art_err
        )

    def _append_art_log(self, msg):
        def _ui():
            self.log_box.insert("end", msg + "\n")
            self.log_box.see("end")
        self.app.after(0, _ui)

    def _on_art_item_done(self, gid):
        def _ui():
            self.cmb_prev_id.set(gid)
            self.render_preview()
        self.app.after(0, _ui)

    def _on_art_all_done(self, _s):
        def _ui():
            if hasattr(self.app, "end_tab_task"):
                self.app.end_tab_task("art")
            self.btn_dl.configure(state="normal")
            self.render_preview()
            sound_fx.play_success()
            messagebox.showinfo(t("success"), t("art_done"))
        self.app.after(0, _ui)

    def _on_art_err(self, err):
        def _ui():
            if hasattr(self.app, "end_tab_task"):
                self.app.end_tab_task("art")
            self.btn_dl.configure(state="normal")
            sound_fx.play_error()
            _report_crit(self.app, "Capas & Artes OPL", err)
        self.app.after(0, _ui)


class MemoryCardPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.current_card_path = ""
        self.selected_save_dir = None
        self.loaded_saves = []

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        PageHeader(self, t("tab_mc"), t("mc_sub")).grid(
            row=0, column=0, sticky="ew", pady=(0, 12)
        )

        self.tab_names = [t("mc_mode_exp"), t("mc_mode_conv")]
        self.seg = create_segmented_tabs(self, self.tab_names, self.switch_mode)
        self.seg.grid(row=1, column=0, sticky="ew", pady=(0, 12))

        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.grid(row=2, column=0, sticky="nsew")
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(0, weight=1)

        self.frm_exp = ctk.CTkFrame(self.body, fg_color="transparent")
        self.frm_conv = ctk.CTkFrame(self.body, fg_color="transparent")

        self._build_explorer()
        self._build_converter()
        self.switch_mode(self.tab_names[0])

    def _build_explorer(self):
        self.frm_exp.grid_columnconfigure(0, weight=1)
        self.frm_exp.grid_rowconfigure(1, weight=1)

        top = ctk.CTkFrame(
            self.frm_exp, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        top.grid(row=0, column=0, sticky="ew", pady=(0, 10))

        ctk.CTkButton(
            top, text=t("mc_open_card"), height=34, font=("Segoe UI", 11, "bold"),
            fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
            corner_radius=cfg.get_radius("button"), command=self.open_card_dialog
        ).pack(side="left", padx=(14, 6), pady=12)

        ctk.CTkButton(
            top, text=t("mc_find_pcsx2"), height=34, font=("Segoe UI", 11, "bold"),
            fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"),
            corner_radius=cfg.get_radius("button"), command=self.open_pcsx2_memcards
        ).pack(side="left", padx=6, pady=12)

        self.lbl_card_meta = ctk.CTkLabel(
            top, text="—", font=("Consolas", 11, "bold"),
            text_color=cfg.get_color("highlight")
        )
        self.lbl_card_meta.pack(side="right", padx=16)

        self.saves_scroll = ctk.CTkScrollableFrame(
            self.frm_exp, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        self.saves_scroll.grid(row=1, column=0, sticky="nsew", pady=(0, 10))

        act = ctk.CTkFrame(self.frm_exp, fg_color="transparent")
        act.grid(row=2, column=0, sticky="ew")

        ctk.CTkButton(
            act, text=t("mc_import_psu"), height=38, font=("Segoe UI", 11, "bold"),
            fg_color=cfg.get_color("success"), corner_radius=cfg.get_radius("button"),
            command=self.import_psu_save
        ).pack(side="left", expand=True, fill="x", padx=(0, 6))

        ctk.CTkButton(
            act, text=t("mc_export_psu"), height=38, font=("Segoe UI", 11, "bold"),
            fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
            corner_radius=cfg.get_radius("button"), command=self.export_psu_save
        ).pack(side="left", expand=True, fill="x", padx=6)

        ctk.CTkButton(
            act, text=t("mc_del_save"), height=38, font=("Segoe UI", 11, "bold"),
            fg_color=cfg.get_color("danger"), corner_radius=cfg.get_radius("button"),
            command=self.delete_selected_save
        ).pack(side="left", expand=True, fill="x", padx=(6, 0))

        self._render_saves_list()

    def _build_converter(self):
        self.frm_conv.grid_columnconfigure((0, 1), weight=1)
        self.frm_conv.grid_rowconfigure(0, weight=1)

        # Card Esquerdo: Conversor .ps2 <-> .bin
        c_left = ctk.CTkFrame(
            self.frm_conv, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        c_left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        ctk.CTkLabel(
            c_left, text=t("mc_conv_hdr"), font=("Segoe UI", 12, "bold"),
            text_color=cfg.get_color("accent"), wraplength=380, justify="left"
        ).pack(anchor="w", padx=18, pady=(18, 12))

        ctk.CTkLabel(c_left, text=t("iso_file"), font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=18, pady=(4, 4))
        r1 = ctk.CTkFrame(c_left, fg_color="transparent")
        r1.pack(fill="x", padx=18)
        self.ent_mc_src = ctk.CTkEntry(r1, height=32, corner_radius=cfg.get_radius("entry"))
        self.ent_mc_src.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(
            r1, text=t("btn_browse"), width=85, height=32, corner_radius=cfg.get_radius("button"),
            command=self.browse_conv_src
        ).pack(side="left")

        ctk.CTkLabel(c_left, text="Target Format:", font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=18, pady=(12, 4))
        self.var_conv_mode = ctk.StringVar(value="OPL VMC (.bin Raw 512B)")
        ctk.CTkOptionMenu(
            c_left, variable=self.var_conv_mode,
            values=["OPL VMC (.bin Raw 512B)", "PCSX2 Card (.ps2 + ECC 528B)"],
            height=32, corner_radius=cfg.get_radius("entry"),
            command=lambda _: sound_fx.play_click()
        ).pack(fill="x", padx=18)

        ctk.CTkLabel(c_left, text=t("iso_out"), font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=18, pady=(12, 4))
        r2 = ctk.CTkFrame(c_left, fg_color="transparent")
        r2.pack(fill="x", padx=18)
        self.ent_mc_dst = ctk.CTkEntry(r2, height=32, corner_radius=cfg.get_radius("entry"))
        self.ent_mc_dst.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(
            r2, text=t("btn_browse"), width=85, height=32, corner_radius=cfg.get_radius("button"),
            command=self.browse_conv_dst
        ).pack(side="left")

        self.prog_mc = ctk.CTkProgressBar(c_left, progress_color=cfg.get_color("highlight"))
        self.prog_mc.pack(fill="x", padx=18, pady=(18, 8))
        self.prog_mc.set(0)

        ctk.CTkButton(
            c_left, text=t("mc_conv_btn"), height=40, font=("Segoe UI", 12, "bold"),
            fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
            corner_radius=cfg.get_radius("button"), command=self.run_conversion
        ).pack(fill="x", padx=18, pady=(6, 18))

        # Card Direito: Criar Novo Cartão Formatado
        c_right = ctk.CTkFrame(
            self.frm_conv, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        c_right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        ctk.CTkLabel(
            c_right, text=t("mc_new_hdr"), font=("Segoe UI", 12, "bold"),
            text_color=cfg.get_color("highlight"), wraplength=380, justify="left"
        ).pack(anchor="w", padx=18, pady=(18, 12))

        ctk.CTkLabel(c_right, text="Card Architecture:", font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=18, pady=(6, 4))
        self.var_new_type = ctk.StringVar(value="OPL VMC (.bin Raw)")
        ctk.CTkOptionMenu(
            c_right, variable=self.var_new_type,
            values=["OPL VMC (.bin Raw)", "PCSX2 Card (.ps2 + ECC)"],
            height=32, corner_radius=cfg.get_radius("entry"),
            command=lambda _: sound_fx.play_click()
        ).pack(fill="x", padx=18)

        ctk.CTkLabel(c_right, text=t("game_size") + ":", font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=18, pady=(14, 4))
        self.var_new_sz = ctk.StringVar(value="8 MB (Standard Sony PS2)")
        ctk.CTkOptionMenu(
            c_right, variable=self.var_new_sz,
            values=["8 MB (Standard Sony PS2)", "16 MB (OPL Extended)", "32 MB (OPL Large)", "64 MB (OPL Max)"],
            height=32, corner_radius=cfg.get_radius("entry"),
            command=lambda _: sound_fx.play_click()
        ).pack(fill="x", padx=18)

        ctk.CTkButton(
            c_right, text=t("mc_new_btn"), height=42, font=("Segoe UI", 12, "bold"),
            fg_color=cfg.get_color("success"), corner_radius=cfg.get_radius("button"),
            command=self.create_new_card
        ).pack(fill="x", padx=18, pady=28)

    def switch_mode(self, val):
        with freeze_redraw(self.app):
            self.frm_exp.grid_remove()
            self.frm_conv.grid_remove()
            if val == self.tab_names[0]:
                self.frm_exp.grid(row=0, column=0, sticky="nsew")
                sync_ctk_layout(self.frm_exp, reset_scroll=True)
            else:
                self.frm_conv.grid(row=0, column=0, sticky="nsew")
                sync_ctk_layout(self.frm_conv, reset_scroll=True)

    def open_card_dialog(self, initial_dir=None):
        sound_fx.play_click()
        fp = filedialog.askopenfilename(
            initialdir=initial_dir,
            filetypes=[("PS2 Memory Cards", "*.ps2 *.bin *.vmc"), ("All Files", "*.*")]
        )
        if fp:
            self.load_card_path(fp)

    def open_pcsx2_memcards(self):
        d = os.path.join(PCSX2Integration.get_pcsx2_docs_dir(), "memcards")
        os.makedirs(d, exist_ok=True)
        self.open_card_dialog(initial_dir=d)

    def load_card_path(self, fp):
        try:
            info = MemoryCardManager.inspect_card(fp)
            self.current_card_path = fp
            self.loaded_saves = info["saves"]
            self.selected_save_dir = self.loaded_saves[0]["dir_name"] if self.loaded_saves else None
            self.lbl_card_meta.configure(
                text=f"{os.path.basename(fp)} • {info['format_label']} • Free: {info['free_str']} / {info['total_str']}"
            )
            sound_fx.play_success()
            self._render_saves_list()
        except Exception as e:
            sound_fx.play_error()
            _report_crit(self.app, "Memory Card (Leitura)", e)

    def _render_saves_list(self):
        with freeze_redraw(self.app):
            for w in self.saves_scroll.winfo_children():
                w.destroy()
            if not self.loaded_saves:
                ctk.CTkLabel(
                    self.saves_scroll, text=t("mc_empty_card"),
                    font=("Segoe UI", 12), text_color=cfg.get_color("text_muted")
                ).pack(pady=45)
                sync_ctk_layout(self.saves_scroll, reset_scroll=True)
                return

            for sv in self.loaded_saves:
                is_sel = (self.selected_save_dir == sv["dir_name"])
                row = ctk.CTkFrame(
                    self.saves_scroll,
                    fg_color=cfg.get_color("card_hover") if is_sel else cfg.get_color("bg_main"),
                    corner_radius=cfg.get_radius("chip"),
                    border_width=cfg.get_border_width(),
                    border_color=cfg.get_color("accent") if is_sel else cfg.get_color("border"),
                    height=50
                )
                row.pack(fill="x", padx=6, pady=3)
                row.pack_propagate(False)

                ctk.CTkFrame(row, width=4, fg_color=cfg.get_color("accent"), corner_radius=0).pack(side="left", fill="y", padx=(0, 10))
                ctk.CTkLabel(row, text=sv["title"], font=("Segoe UI", 12, "bold"), text_color=cfg.get_color("text_main")).pack(side="left", padx=(0, 10))
                ctk.CTkLabel(row, text=sv["dir_name"], font=("Consolas", 10, "bold"), text_color=cfg.get_color("highlight")).pack(side="left", padx=(0, 8))
                ctk.CTkLabel(
                    row, text=f"{sv['files_count']} files • {sv['size_str']} • {sv['modified']}",
                    font=("Consolas", 10), text_color=cfg.get_color("text_muted")
                ).pack(side="right", padx=14)

                def pick(e, dname=sv["dir_name"]):
                    sound_fx.play_click()
                    self.selected_save_dir = dname
                    self._render_saves_list()

                row.bind("<Button-1>", pick)
                for ch in row.winfo_children():
                    ch.bind("<Button-1>", pick)

    def export_psu_save(self):
        sound_fx.play_click()
        if not self.current_card_path or not self.selected_save_dir:
            return
        out = filedialog.asksaveasfilename(
            initialfile=f"{self.selected_save_dir}.psu",
            defaultextension=".psu",
            filetypes=[("EMS PS2 Save (.psu)", "*.psu")]
        )
        if out:
            try:
                MemoryCardManager.export_psu(self.current_card_path, self.selected_save_dir, out)
                sound_fx.play_success()
                NotificationPopup(self.app, f"Exported {os.path.basename(out)}", "success")
            except Exception as e:
                sound_fx.play_error()
                _report_crit(self.app, "Memory Card (Exportar .PSU)", e)

    def import_psu_save(self):
        sound_fx.play_click()
        if not self.current_card_path:
            messagebox.showwarning(t("warning"), t("mc_open_card"))
            return
        psu = filedialog.askopenfilename(filetypes=[("EMS PS2 Save (.psu)", "*.psu")])
        if psu:
            try:
                sname = MemoryCardManager.import_psu(self.current_card_path, psu)
                self.load_card_path(self.current_card_path)
                NotificationPopup(self.app, f"Imported {sname}!", "success")
            except Exception as e:
                sound_fx.play_error()
                _report_crit(self.app, "Memory Card (Importar .PSU)", e)

    def delete_selected_save(self):
        sound_fx.play_click()
        if not self.current_card_path or not self.selected_save_dir:
            return
        if messagebox.askyesno(t("confirm"), f"Delete save '{self.selected_save_dir}' from Memory Card?"):
            try:
                MemoryCardManager.delete_save(self.current_card_path, self.selected_save_dir)
                self.load_card_path(self.current_card_path)
            except Exception as e:
                sound_fx.play_error()
                _report_crit(self.app, "Memory Card (Excluir Save)", e)

    def browse_conv_src(self):
        sound_fx.play_click()
        fp = filedialog.askopenfilename(filetypes=[("Memory Cards", "*.ps2 *.bin *.vmc")])
        if fp:
            self.ent_mc_src.delete(0, "end")
            self.ent_mc_src.insert(0, fp)
            base, ext = os.path.splitext(fp)
            if ext.lower() == ".ps2":
                self.var_conv_mode.set("OPL VMC (.bin Raw 512B)")
                self.ent_mc_dst.delete(0, "end")
                self.ent_mc_dst.insert(0, base + "_OPL.bin")
            else:
                self.var_conv_mode.set("PCSX2 Card (.ps2 + ECC 528B)")
                self.ent_mc_dst.delete(0, "end")
                self.ent_mc_dst.insert(0, base + "_PCSX2.ps2")

    def browse_conv_dst(self):
        sound_fx.play_click()
        want_ecc = ".ps2" in self.var_conv_mode.get()
        ext = ".ps2" if want_ecc else ".bin"
        fp = filedialog.asksaveasfilename(defaultextension=ext, filetypes=[("Memory Card", f"*{ext}")])
        if fp:
            self.ent_mc_dst.delete(0, "end")
            self.ent_mc_dst.insert(0, fp)

    def run_conversion(self):
        sound_fx.play_click()
        src = self.ent_mc_src.get().strip()
        dst = self.ent_mc_dst.get().strip()
        if not src or not dst or not os.path.exists(src):
            sound_fx.play_error()
            messagebox.showerror(t("error"), t("iso_empty"))
            return
        want_ecc = ".ps2" in self.var_conv_mode.get()
        self.prog_mc.set(0)
        if hasattr(self.app, "begin_tab_task"):
            self.app.begin_tab_task("mc")

        def _conv_done(p):
            def _ui():
                if hasattr(self.app, "end_tab_task"):
                    self.app.end_tab_task("mc")
                sound_fx.play_success()
                messagebox.showinfo(t("success"), f"{t('iso_succ')}\n{p}")
            self.app.after(0, _ui)

        def _conv_err(e):
            def _ui():
                if hasattr(self.app, "end_tab_task"):
                    self.app.end_tab_task("mc")
                sound_fx.play_error()
                _report_crit(self.app, "Conversor de Memory Card", e)
            self.app.after(0, _ui)

        MemoryCardManager.convert_card(
            src, dst, want_ecc,
            cb_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog_mc, "set", val)),
            cb_done=_conv_done,
            cb_err=_conv_err
        )

    def create_new_card(self):
        sound_fx.play_click()
        with_ecc = ".ps2" in self.var_new_type.get()
        sz_mb = int(self.var_new_sz.get().split(" ")[0])
        if with_ecc and sz_mb != 8:
            sz_mb = 8
        ext = ".ps2" if with_ecc else ".bin"
        out = filedialog.asksaveasfilename(
            initialfile=f"OPL_VMC_{sz_mb}MB{ext}" if not with_ecc else f"Mcd001{ext}",
            defaultextension=ext,
            filetypes=[("Memory Card", f"*{ext}")]
        )
        if out:
            try:
                MemoryCardManager.create_blank_card(out, size_mb=sz_mb, with_ecc=with_ecc)
                sound_fx.play_success()
                self.seg.set(self.tab_names[0])
                self.switch_mode(self.tab_names[0])
                self.load_card_path(out)
                NotificationPopup(self.app, f"Created {os.path.basename(out)}", "success")
            except Exception as e:
                sound_fx.play_error()
                _report_crit(self.app, "Memory Card (Criar Cartão)", e)


class PopStarterPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)

        PageHeader(self, t("tab_pops"), t("pops_sub")).grid(
            row=0, column=0, sticky="ew", pady=(0, 15)
        )

        card = ctk.CTkFrame(
            self, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        card.grid(row=1, column=0, sticky="nsew")

        ctk.CTkLabel(card, text=t("pops_src"), font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=22, pady=(22, 6))
        r_src = ctk.CTkFrame(card, fg_color="transparent")
        r_src.pack(fill="x", padx=22)
        self.ent_src = ctk.CTkEntry(r_src, height=34, fg_color=cfg.get_color("bg_main"), corner_radius=cfg.get_radius("entry"))
        self.ent_src.pack(side="left", fill="x", expand=True, padx=(0, 10))
        ctk.CTkButton(
            r_src, text=t("btn_browse"), width=100, height=34, font=("Segoe UI", 11, "bold"),
            corner_radius=cfg.get_radius("button"), command=self.browse_ps1
        ).pack(side="left")

        self.lbl_cue_info = ctk.CTkLabel(
            card, text="—", font=("Consolas", 11),
            text_color=cfg.get_color("highlight")
        )
        self.lbl_cue_info.pack(anchor="w", padx=22, pady=(6, 10))

        ctk.CTkLabel(card, text=t("pops_name"), font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=22, pady=(6, 6))
        self.ent_name = ctk.CTkEntry(card, height=34, fg_color=cfg.get_color("bg_main"), corner_radius=cfg.get_radius("entry"))
        self.ent_name.pack(fill="x", padx=22)

        ctk.CTkLabel(
            card, text=t("pops_dest_note"), font=("Segoe UI", 11),
            text_color=cfg.get_color("text_muted")
        ).pack(anchor="w", padx=22, pady=(16, 4))

        dl_bar = ctk.CTkFrame(card, fg_color=cfg.get_color("bg_main"), corner_radius=cfg.get_radius("chip"))
        dl_bar.pack(fill="x", padx=22, pady=(0, 18))
        self.dl_dir = PopStarterConverter.get_user_downloads_dir()
        ctk.CTkLabel(
            dl_bar, text=self.dl_dir, font=("Consolas", 11),
            text_color=cfg.get_color("text_main")
        ).pack(side="left", padx=14, pady=8)
        ctk.CTkButton(
            dl_bar, text=t("btn_open_folder"), width=120, height=28, font=("Segoe UI", 10, "bold"),
            fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"),
            corner_radius=cfg.get_radius("button"),
            command=self._open_downloads_dir
        ).pack(side="right", padx=10, pady=6)

        self.btn_conv = ctk.CTkButton(
            card, text=t("pops_btn"), height=40, font=("Segoe UI Semibold", 12),
            fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
            corner_radius=cfg.get_radius("button"), command=self.start_vcd_convert
        )
        self.btn_conv.pack(fill="x", padx=22, pady=(4, 12))

        self.prog = ctk.CTkProgressBar(card, progress_color=cfg.get_color("highlight"))
        self.prog.pack(fill="x", padx=22, pady=(0, 22))
        self.prog.set(0)

    def _open_downloads_dir(self):
        sound_fx.play_click()
        open_path_in_file_manager(PopStarterConverter.get_user_downloads_dir())

    def browse_ps1(self):
        sound_fx.play_click()
        fp = filedialog.askopenfilename(filetypes=[("PS1 Disc Images (.cue / .bin / .img)", "*.cue *.bin *.img"), ("All Files", "*.*")])
        if fp:
            self.ent_src.delete(0, "end")
            self.ent_src.insert(0, fp)
            base = os.path.splitext(os.path.basename(fp))[0]
            self.ent_name.delete(0, "end")
            self.ent_name.insert(0, f"{base}.VCD")
            try:
                files_ent, tracks, total_secs = PopStarterConverter.parse_cue_or_bin(fp)
                est_sz = format_size(0x100000 + total_secs * 2352)
                self.lbl_cue_info.configure(
                    text=f"{len(tracks)} track(s) • {len(files_ent)} file(s) • {total_secs:,} sectors (~{est_sz})",
                    text_color=cfg.get_color("highlight")
                )
            except Exception as e:
                self.lbl_cue_info.configure(text=f"Aviso: {e}", text_color=cfg.get_color("warning"))

    def start_vcd_convert(self):
        sound_fx.play_click()
        src = self.ent_src.get().strip()
        if not src or not os.path.exists(src):
            sound_fx.play_error()
            messagebox.showerror(t("error"), t("iso_empty"))
            return
        self.btn_conv.configure(state="disabled")
        self.prog.set(0)
        if hasattr(self.app, "begin_tab_task"):
            self.app.begin_tab_task("pops")

        def _done(out_vcd):
            def _ui():
                if hasattr(self.app, "end_tab_task"):
                    self.app.end_tab_task("pops")
                self.btn_conv.configure(state="normal")
                self.prog.set(1.0)
                sound_fx.play_success()
                NotificationPopup(self.app, t("pops_done"), "success")
                messagebox.showinfo(t("success"), f"{t('pops_done')}\n\n{out_vcd}")
            self.app.after(0, _ui)

        def _err(e):
            def _ui():
                if hasattr(self.app, "end_tab_task"):
                    self.app.end_tab_task("pops")
                self.btn_conv.configure(state="normal")
                sound_fx.play_error()
                _report_crit(self.app, "PS1 POPStarter (.VCD)", e)
            self.app.after(0, _ui)

        PopStarterConverter.convert_to_downloads(
            src, self.ent_name.get().strip(),
            cb_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog, "set", val)),
            cb_done=_done,
            cb_err=_err
        )


class IsoPatcherV2Page(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)

        PageHeader(self, t("tab_patcher"), t("patch_sub")).grid(
            row=0, column=0, sticky="ew", pady=(0, 14)
        )

        card = ctk.CTkFrame(
            self, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        card.grid(row=1, column=0, sticky="nsew")

        ctk.CTkLabel(card, text=t("patch_iso"), font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=20, pady=(18, 4))
        f1 = ctk.CTkFrame(card, fg_color="transparent")
        f1.pack(fill="x", padx=20)
        self.ent_iso = ctk.CTkEntry(f1, fg_color=cfg.get_color("bg_main"), height=32, corner_radius=cfg.get_radius("entry"))
        self.ent_iso.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(f1, text=t("btn_browse"), width=90, height=32, corner_radius=cfg.get_radius("button"), command=self.browse_iso).pack(side="left")

        ctk.CTkLabel(card, text=t("patch_out"), font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=20, pady=(12, 4))
        f2 = ctk.CTkFrame(card, fg_color="transparent")
        f2.pack(fill="x", padx=20)
        self.ent_out = ctk.CTkEntry(f2, fg_color=cfg.get_color("bg_main"), height=32, corner_radius=cfg.get_radius("entry"))
        self.ent_out.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(f2, text=t("btn_browse"), width=90, height=32, corner_radius=cfg.get_radius("button"), command=self.browse_out).pack(side="left")

        ctk.CTkLabel(card, text=t("patch_file"), font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=20, pady=(12, 4))
        f3 = ctk.CTkFrame(card, fg_color="transparent")
        f3.pack(fill="x", padx=20)
        self.ent_patch = ctk.CTkEntry(f3, fg_color=cfg.get_color("bg_main"), height=32, corner_radius=cfg.get_radius("entry"))
        self.ent_patch.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(f3, text=t("btn_browse"), width=90, height=32, corner_radius=cfg.get_radius("button"), command=self.browse_patch).pack(side="left")

        opts = ctk.CTkFrame(card, fg_color=cfg.get_color("bg_main"), corner_radius=cfg.get_radius("chip"))
        opts.pack(fill="x", padx=20, pady=14)

        self.var_wide = ctk.BooleanVar(value=True)
        self.var_ntsc = ctk.BooleanVar(value=False)
        self.var_reg = ctk.BooleanVar(value=True)

        ctk.CTkSwitch(opts, text=t("patch_wide"), variable=self.var_wide, font=("Segoe UI", 11, "bold"), command=sound_fx.play_click).pack(anchor="w", padx=14, pady=(10, 6))
        ctk.CTkSwitch(opts, text=t("patch_ntsc"), variable=self.var_ntsc, font=("Segoe UI", 11, "bold"), command=sound_fx.play_click).pack(anchor="w", padx=14, pady=6)
        ctk.CTkSwitch(opts, text=t("patch_reg"), variable=self.var_reg, font=("Segoe UI", 11), command=sound_fx.play_click).pack(anchor="w", padx=14, pady=(6, 10))

        self.btn_run = ctk.CTkButton(
            card, text=t("patch_btn"), height=42, font=("Segoe UI", 12, "bold"),
            fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
            corner_radius=cfg.get_radius("button"), command=self.apply_all_patches
        )
        self.btn_run.pack(fill="x", padx=20, pady=(2, 10))

        self.prog = ctk.CTkProgressBar(card, progress_color=cfg.get_color("highlight"))
        self.prog.pack(fill="x", padx=20, pady=(0, 18))
        self.prog.set(0)

    def browse_iso(self):
        sound_fx.play_click()
        f = filedialog.askopenfilename(filetypes=[(t("iso_files"), "*.iso")])
        if f:
            self.ent_iso.delete(0, "end")
            self.ent_iso.insert(0, f)
            if not self.ent_out.get().strip():
                b, ext = os.path.splitext(f)
                self.ent_out.insert(0, f"{b}_16x9_Patched{ext}")

    def browse_out(self):
        sound_fx.play_click()
        f = filedialog.asksaveasfilename(defaultextension=".iso", filetypes=[(t("iso_files"), "*.iso")])
        if f:
            self.ent_out.delete(0, "end")
            self.ent_out.insert(0, f)

    def browse_patch(self):
        sound_fx.play_click()
        f = filedialog.askopenfilename(filetypes=[("IPS / PCSX2 PNACH", "*.ips *.pnach")])
        if f:
            self.ent_patch.delete(0, "end")
            self.ent_patch.insert(0, f)

    def apply_all_patches(self):
        sound_fx.play_click()
        self.btn_run.configure(state="disabled")
        self.prog.set(0)
        if hasattr(self.app, "begin_tab_task"):
            self.app.begin_tab_task("patcher")

        def _done(rep):
            def _ui():
                if hasattr(self.app, "end_tab_task"):
                    self.app.end_tab_task("patcher")
                self.btn_run.configure(state="normal")
                sound_fx.play_success()
                messagebox.showinfo(t("success"), f"{t('patch_success')}\n\n{rep}")
            self.app.after(0, _ui)

        def _err(e):
            def _ui():
                if hasattr(self.app, "end_tab_task"):
                    self.app.end_tab_task("patcher")
                self.btn_run.configure(state="normal")
                sound_fx.play_error()
                _report_crit(self.app, "Patcher 16:9 & NTSC", e)
            self.app.after(0, _ui)

        WidescreenNtscPatcher.patch_iso(
            self.ent_iso.get().strip(),
            self.ent_out.get().strip(),
            self.ent_patch.get().strip(),
            self.var_wide.get(),
            self.var_ntsc.get(),
            self.var_reg.get(),
            cb_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog, "set", val)),
            cb_done=_done,
            cb_err=_err
        )


class IsoStudioPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        PageHeader(self, t("tab_iso"), "").grid(
            row=0, column=0, sticky="ew", pady=(0, 12)
        )

        self.modes = [
            t("iso_mode_ext"),
            t("iso_mode_rep"),
            t("iso_mode_zso"),
            t("iso_mode_bin"),
            t("iso_mode_batch_zso"),
        ]
        self.cur_mode_idx = 0
        self.seg = create_segmented_tabs(self, self.modes, self.on_mode_change)
        self.seg.grid(row=1, column=0, sticky="ew", pady=(0, 12))

        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.grid(row=2, column=0, sticky="nsew")
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(0, weight=1)

        # ---- Single-file card (modes 0..3) ----
        self.card_single = ctk.CTkFrame(
            self.body, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        card = self.card_single

        ctk.CTkLabel(card, text=t("iso_file"), font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=20, pady=(20, 5))
        s_row = ctk.CTkFrame(card, fg_color="transparent")
        s_row.pack(fill="x", padx=20)
        self.ent_src = ctk.CTkEntry(s_row, fg_color=cfg.get_color("bg_main"), height=34, corner_radius=cfg.get_radius("entry"))
        self.ent_src.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(s_row, text=t("btn_browse"), width=95, height=34, corner_radius=cfg.get_radius("button"), command=self.browse_src).pack(side="left")

        ctk.CTkLabel(card, text=t("iso_out"), font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=20, pady=(14, 5))
        d_row = ctk.CTkFrame(card, fg_color="transparent")
        d_row.pack(fill="x", padx=20)
        self.ent_dst = ctk.CTkEntry(d_row, fg_color=cfg.get_color("bg_main"), height=34, corner_radius=cfg.get_radius("entry"))
        self.ent_dst.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(d_row, text=t("btn_browse"), width=95, height=34, corner_radius=cfg.get_radius("button"), command=self.browse_dst).pack(side="left")

        self.zso_frm = ctk.CTkFrame(card, fg_color="transparent")
        ctk.CTkLabel(self.zso_frm, text=t("iso_zso_lvl"), font=("Segoe UI", 11, "bold")).pack(side="left", padx=(0, 10))
        self.var_zso = ctk.StringVar(value="Fast (LZ4 Standard - Recommended)")
        ctk.CTkOptionMenu(
            self.zso_frm, variable=self.var_zso,
            values=["Fast (LZ4 Standard - Recommended)", "Ultra (LZ4-HC Maximum Compression)"],
            height=32, width=280, corner_radius=cfg.get_radius("entry"),
            command=lambda _: sound_fx.play_click()
        ).pack(side="left")

        self.btn_action = ctk.CTkButton(
            card, text=t("iso_btn_ext"), height=42, font=("Segoe UI", 12, "bold"),
            fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
            corner_radius=cfg.get_radius("button"), command=self.execute
        )
        self.btn_action.pack(fill="x", padx=20, pady=20)

        self.prog = ctk.CTkProgressBar(card, progress_color=cfg.get_color("highlight"))
        self.prog.pack(fill="x", padx=20, pady=(0, 22))
        self.prog.set(0)

        # ---- Batch ISO <-> ZSO Converter + Space Savings Estimator (mode 4) ----
        self.card_batch = ctk.CTkFrame(self.body, fg_color="transparent")
        self.card_batch.grid_columnconfigure(0, weight=1)
        self.card_batch.grid_rowconfigure(2, weight=1)
        self.bz_items: list[dict] = []
        self.bz_worker = None
        self._build_batch_zso_panel()

        self.card_single.grid(row=0, column=0, sticky="nsew")

    def _build_batch_zso_panel(self):
        p = self.card_batch

        # Top control bar
        top = ctk.CTkFrame(
            p, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
        )
        top.grid(row=0, column=0, sticky="ew", pady=(0, 8))

        r1 = ctk.CTkFrame(top, fg_color="transparent")
        r1.pack(fill="x", padx=14, pady=(10, 6))
        self._bz_dir_to_zso = t("bz_dir_to_zso")
        self._bz_dir_to_iso = t("bz_dir_to_iso")
        self.var_bz_dir = ctk.StringVar(value=self._bz_dir_to_zso)
        ctk.CTkOptionMenu(
            r1, variable=self.var_bz_dir,
            values=[self._bz_dir_to_zso, self._bz_dir_to_iso],
            width=210, height=30, corner_radius=3,
            command=lambda _: [sound_fx.play_click(), self._recalc_bz_estimates()],
        ).pack(side="left", padx=(0, 8))

        self.var_bz_lvl = ctk.StringVar(value="Fast (LZ4)")
        ctk.CTkOptionMenu(
            r1, variable=self.var_bz_lvl,
            values=["Fast (LZ4)", "Ultra (LZ4-HC)"],
            width=140, height=30, corner_radius=3,
            command=lambda _: [sound_fx.play_click(), self._recalc_bz_estimates()],
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(r1, text=t("iso_batch_add"), height=30, corner_radius=3, command=self._bz_add_files).pack(side="left", padx=4)
        ctk.CTkButton(
            r1, text=t("iso_batch_folder"), height=30, corner_radius=3,
            fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_main"), command=self._bz_add_folder,
        ).pack(side="left", padx=4)
        ctk.CTkButton(
            r1, text=t("batch_clear"), height=30, width=76, corner_radius=3,
            fg_color="transparent", border_width=1, border_color=cfg.get_color("danger"),
            text_color=cfg.get_color("danger"), command=self._bz_clear,
        ).pack(side="right")

        r2 = ctk.CTkFrame(top, fg_color="transparent")
        r2.pack(fill="x", padx=14, pady=(0, 10))
        ctk.CTkLabel(r2, text=t("bz_out_lbl"), font=("Segoe UI", 10.5, "bold"), text_color=cfg.get_color("text_muted")).pack(side="left", padx=(0, 8))
        self.ent_bz_out = ctk.CTkEntry(r2, placeholder_text=t("bz_out_ph"), fg_color=cfg.get_color("bg_main"), height=30, corner_radius=3)
        self.ent_bz_out.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(r2, text=t("btn_browse"), width=86, height=30, corner_radius=3, command=self._bz_pick_out).pack(side="left", padx=(0, 10))
        self.var_bz_del = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(r2, text=t("bz_del_orig"), variable=self.var_bz_del, font=("Segoe UI", 10.5)).pack(side="left")

        # Space Savings Estimator Strip
        est = ctk.CTkFrame(
            p, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
        )
        est.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        est.grid_columnconfigure((0, 2, 4, 6), weight=1)

        def _ecell(col, title):
            box = ctk.CTkFrame(est, fg_color="transparent")
            box.grid(row=0, column=col, sticky="nsew", padx=12, pady=8)
            ctk.CTkLabel(box, text=title, font=("Consolas", 9), text_color=cfg.get_color("text_muted"), anchor="w").pack(anchor="w")
            lbl = ctk.CTkLabel(box, text="0 B", font=("Consolas", 13, "bold"), text_color=cfg.get_color("text_main"), anchor="w")
            lbl.pack(anchor="w", pady=(2, 0))
            return lbl

        def _esep(col):
            ctk.CTkFrame(est, width=1, fg_color=cfg.get_color("border"), corner_radius=0).grid(row=0, column=col, sticky="ns", pady=6)

        self.lbl_bz_in = _ecell(0, t("bz_cur_size"))
        _esep(1)
        self.lbl_bz_out = _ecell(2, t("bz_est_size"))
        _esep(3)
        self.lbl_bz_save = _ecell(4, t("bz_est_save"))
        _esep(5)
        self.lbl_bz_cnt = _ecell(6, t("bz_queue_hdr"))
        self.lbl_bz_cnt.configure(text=t("bz_files_cnt").format(n=0))

        # Queue List
        self.bz_list = ctk.CTkScrollableFrame(
            p, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
        )
        self.bz_list.grid(row=2, column=0, sticky="nsew", pady=(0, 8))

        # Bottom execution controls
        bot = ctk.CTkFrame(
            p, fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
        )
        bot.grid(row=3, column=0, sticky="ew")
        self.lbl_bz_status = ctk.CTkLabel(bot, text=t("bz_empty_hint"), font=("Segoe UI", 10.5), text_color=cfg.get_color("text_muted"), anchor="w")
        self.lbl_bz_status.pack(fill="x", padx=14, pady=(10, 4))
        self.prog_bz_tot = ctk.CTkProgressBar(bot, height=6, progress_color=cfg.get_color("accent"))
        self.prog_bz_tot.pack(fill="x", padx=14, pady=(0, 4))
        self.prog_bz_tot.set(0)
        self.prog_bz_cur = ctk.CTkProgressBar(bot, height=4, progress_color=cfg.get_color("highlight"))
        self.prog_bz_cur.pack(fill="x", padx=14, pady=(0, 10))
        self.prog_bz_cur.set(0)

        act = ctk.CTkFrame(bot, fg_color="transparent")
        act.pack(fill="x", padx=14, pady=(0, 12))
        self.btn_bz_run = ctk.CTkButton(
            act, text=t("iso_batch_start"), height=36, font=("Segoe UI Semibold", 11.5),
            fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
            text_color="#FFFFFF", corner_radius=3, command=self._bz_start,
        )
        self.btn_bz_run.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.btn_bz_cancel = ctk.CTkButton(
            act, text=t("btn_cancel"), width=100, height=36, font=("Segoe UI Semibold", 10.5),
            fg_color=cfg.get_color("bg_main"), border_width=1, border_color=cfg.get_color("danger"),
            text_color=cfg.get_color("danger"), state="disabled", corner_radius=3, command=self._bz_cancel,
        )
        self.btn_bz_cancel.pack(side="right")
        self._bz_render_queue()

    def _bz_is_to_zso(self) -> bool:
        return "ISO -> ZSO" in self.var_bz_dir.get()

    def _bz_pick_out(self):
        sound_fx.play_click()
        d = filedialog.askdirectory()
        if d:
            self.ent_bz_out.delete(0, "end")
            self.ent_bz_out.insert(0, d)

    def _bz_add_files(self):
        sound_fx.play_click()
        to_zso = self._bz_is_to_zso()
        ft = [("PS2 ISO", "*.iso")] if to_zso else [("PS2 ZSO", "*.zso")]
        files = filedialog.askopenfilenames(filetypes=ft)
        self._bz_append_paths(files)

    def _bz_add_folder(self):
        sound_fx.play_click()
        d = filedialog.askdirectory()
        if not d:
            return
        ext = ".iso" if self._bz_is_to_zso() else ".zso"
        found = []
        for r, _, files in os.walk(d):
            for fn in sorted(files):
                if fn.lower().endswith(ext):
                    found.append(os.path.join(r, fn))
        self._bz_append_paths(found)

    def _bz_append_paths(self, paths):
        added = False
        for fp in paths or ():
            if not os.path.isfile(fp):
                continue
            if any(os.path.normcase(x["path"]) == os.path.normcase(fp) for x in self.bz_items):
                continue
            sz = os.path.getsize(fp)
            self.bz_items.append({"path": fp, "name": os.path.basename(fp), "size": sz, "est": sz})
            added = True
        if added:
            self._recalc_bz_estimates()

    def _bz_clear(self):
        sound_fx.play_click()
        self.bz_items.clear()
        self._bz_render_queue()

    def _recalc_bz_estimates(self):
        to_zso = self._bz_is_to_zso()
        fast = "Fast" in self.var_bz_lvl.get()
        items_copy = list(self.bz_items)
        safe_widget_call(self.lbl_bz_status, "configure", text=t("bz_calc_est"))

        def _bg():
            for it in items_copy:
                it["est"] = RealIsoTool.estimate_zso_output_size(it["path"], to_zso=to_zso, fast_mode=fast)
            self.app.after(0, self._bz_render_queue)

        threading.Thread(target=_bg, daemon=True).start()

    def _bz_render_queue(self):
        tot_in = sum(int(x.get("size", 0)) for x in self.bz_items)
        tot_est = sum(int(x.get("est", 0)) for x in self.bz_items)
        diff = tot_in - tot_est
        pct = (abs(diff) / float(tot_in) * 100.0) if tot_in > 0 else 0.0

        safe_widget_call(self.lbl_bz_in, "configure", text=format_size(tot_in))
        safe_widget_call(self.lbl_bz_out, "configure", text=format_size(tot_est))
        if diff >= 0:
            safe_widget_call(
                self.lbl_bz_save, "configure",
                text=f"-{format_size(diff)} ({pct:.1f}%)" if tot_in > 0 else "0 B",
                text_color=cfg.get_color("success") if diff > 0 else cfg.get_color("text_muted"),
            )
        else:
            safe_widget_call(
                self.lbl_bz_save, "configure",
                text=f"+{format_size(abs(diff))} ({pct:.1f}%)",
                text_color=cfg.get_color("warning"),
            )
        safe_widget_call(self.lbl_bz_cnt, "configure", text=t("bz_files_cnt").format(n=len(self.bz_items)))
        safe_widget_call(
            self.lbl_bz_status, "configure",
            text=t("bz_ready_fmt").format(n=len(self.bz_items)) if self.bz_items else t("bz_empty_hint"),
        )

        for w in self.bz_list.winfo_children():
            w.destroy()
        if not self.bz_items:
            ctk.CTkLabel(self.bz_list, text=t("bz_queue_empty"), text_color=cfg.get_color("text_muted")).pack(pady=28)
            sync_ctk_layout(self.bz_list, reset_scroll=True)
            return
        for idx, it in enumerate(self.bz_items):
            row = ctk.CTkFrame(
                self.bz_list, fg_color=cfg.get_color("bg_main"),
                height=32, corner_radius=3, border_width=1, border_color=cfg.get_color("border"),
            )
            row.pack(fill="x", pady=2, padx=4)
            row.pack_propagate(False)
            ctk.CTkLabel(row, text=f"{idx+1:02d}. {it['name']}", font=("Segoe UI", 10.5, "bold")).pack(side="left", padx=10)
            ctk.CTkLabel(
                row, text=f"{format_size(it['size'])} -> ~{format_size(it['est'])}",
                font=("Consolas", 9.5), text_color=cfg.get_color("highlight"),
            ).pack(side="right", padx=8)
            ctk.CTkButton(
                row, text="X", width=24, height=22, font=("Consolas", 9, "bold"),
                fg_color="transparent", border_width=1, border_color=cfg.get_color("border"),
                text_color=cfg.get_color("text_muted"), corner_radius=2,
                command=lambda i=idx: self._bz_remove(i),
            ).pack(side="right", padx=4)

    def _bz_remove(self, idx: int):
        sound_fx.play_click()
        if 0 <= idx < len(self.bz_items):
            self.bz_items.pop(idx)
        self._bz_render_queue()

    def _bz_start(self):
        sound_fx.play_confirm()
        if not self.bz_items:
            messagebox.showwarning(t("warning"), t("batch_warn_empty"))
            return
        self.btn_bz_run.configure(state="disabled")
        self.btn_bz_cancel.configure(state="normal")
        self.prog_bz_tot.set(0)
        self.prog_bz_cur.set(0)
        if hasattr(self.app, "begin_tab_task"):
            self.app.begin_tab_task("iso")

        def _done(res):
            def _ui():
                if hasattr(self.app, "end_tab_task"):
                    self.app.end_tab_task("iso")
                self.bz_worker = None
                safe_widget_call(self.btn_bz_run, "configure", state="normal")
                safe_widget_call(self.btn_bz_cancel, "configure", state="disabled")
                saved = int(res.get("saved_bytes", 0))
                s_txt = f"-{format_size(saved)}" if saved >= 0 else f"+{format_size(abs(saved))}"
                msg = f"{t('bz_done_toast')}\n{t('bz_files_cnt').format(n=res.get('count', 0))}\n{format_size(res.get('total_in', 0))} -> {format_size(res.get('total_out', 0))} ({s_txt})"
                safe_widget_call(self.lbl_bz_status, "configure", text=msg.replace("\n", " | "))
                sound_fx.play_success()
                NotificationPopup(self.app, f"{t('bz_done_toast')} ({s_txt})", "success")
                messagebox.showinfo(t("success"), msg)
            self.app.after(0, _ui)

        def _err(e):
            def _ui():
                if hasattr(self.app, "end_tab_task"):
                    self.app.end_tab_task("iso")
                self.bz_worker = None
                safe_widget_call(self.btn_bz_run, "configure", state="normal")
                safe_widget_call(self.btn_bz_cancel, "configure", state="disabled")
                sound_fx.play_error()
                _report_crit(self.app, "Lote ISO ⇄ ZSO", e)
            self.app.after(0, _ui)

        self.bz_worker = BatchIsoZsoWorker(
            items=self.bz_items,
            out_dir=self.ent_bz_out.get().strip(),
            to_zso=self._bz_is_to_zso(),
            level_str=self.var_bz_lvl.get(),
            delete_originals=bool(self.var_bz_del.get()),
            cb_item_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog_bz_cur, "set", val)),
            cb_total_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog_bz_tot, "set", val)),
            cb_status=lambda m: self.app.after(0, lambda msg=m: safe_widget_call(self.lbl_bz_status, "configure", text=msg)),
            cb_done=_done,
            cb_err=_err,
        )
        self.bz_worker.start()

    def _bz_cancel(self):
        sound_fx.play_cancel()
        if self.bz_worker is not None:
            self.bz_worker.cancel()

    def on_mode_change(self, label):
        self.cur_mode_idx = self.modes.index(label) if label in self.modes else 0
        with freeze_redraw(self.app):
            if self.cur_mode_idx == 4:
                self.card_single.grid_remove()
                self.card_batch.grid(row=0, column=0, sticky="nsew")
                sync_ctk_layout(self.card_batch)
                return
            self.card_batch.grid_remove()
            self.card_single.grid(row=0, column=0, sticky="nsew")
            self.ent_src.delete(0, "end")
            self.ent_dst.delete(0, "end")
            self.zso_frm.pack_forget()
            btn_keys = ["iso_btn_ext", "iso_btn_rep", "iso_btn_zso", "iso_btn_bin"]
            self.btn_action.configure(text=t(btn_keys[self.cur_mode_idx]))
            if self.cur_mode_idx == 2:
                self.zso_frm.pack(fill="x", padx=20, pady=(14, 0), before=self.btn_action)
            sync_ctk_layout(self.card_single)

    def browse_src(self):
        sound_fx.play_click()
        if self.cur_mode_idx == 1:
            p = filedialog.askdirectory()
        elif self.cur_mode_idx == 3:
            p = filedialog.askopenfilename(filetypes=[("BIN Disc Image", "*.bin")])
        else:
            p = filedialog.askopenfilename(filetypes=[(t("iso_files"), "*.iso")])
        if p:
            self.ent_src.delete(0, "end")
            self.ent_src.insert(0, p)
            if not self.ent_dst.get().strip():
                b = os.path.splitext(p)[0]
                if self.cur_mode_idx == 0:
                    self.ent_dst.insert(0, b + "_Extracted")
                elif self.cur_mode_idx == 1:
                    self.ent_dst.insert(0, p.rstrip("\\/") + "_Repacked.iso")
                elif self.cur_mode_idx == 2:
                    self.ent_dst.insert(0, b + ".zso")
                elif self.cur_mode_idx == 3:
                    self.ent_dst.insert(0, b + ".iso")

    def browse_dst(self):
        sound_fx.play_click()
        if self.cur_mode_idx == 0:
            p = filedialog.askdirectory()
        elif self.cur_mode_idx == 2:
            p = filedialog.asksaveasfilename(defaultextension=".zso", filetypes=[("ZSO Compressed", "*.zso")])
        else:
            p = filedialog.asksaveasfilename(defaultextension=".iso", filetypes=[(t("iso_files"), "*.iso")])
        if p:
            self.ent_dst.delete(0, "end")
            self.ent_dst.insert(0, p)

    def execute(self):
        sound_fx.play_click()
        s = self.ent_src.get().strip()
        d = self.ent_dst.get().strip()
        if not s or not d:
            sound_fx.play_error()
            messagebox.showerror(t("error"), t("iso_empty"))
            return

        self.btn_action.configure(state="disabled")
        self.prog.set(0)
        if hasattr(self.app, "begin_tab_task"):
            self.app.begin_tab_task("iso")

        on_p = lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog, "set", val))

        def on_ok(_res):
            def _ui():
                if hasattr(self.app, "end_tab_task"):
                    self.app.end_tab_task("iso")
                self.btn_action.configure(state="normal")
                self.prog.set(1.0)
                sound_fx.play_success()
                messagebox.showinfo(t("success"), t("iso_succ"))
            self.app.after(0, _ui)

        def on_err(e):
            def _ui():
                if hasattr(self.app, "end_tab_task"):
                    self.app.end_tab_task("iso")
                self.btn_action.configure(state="normal")
                sound_fx.play_error()
                _report_crit(self.app, "Estúdio ISO / ZSO", e)
            self.app.after(0, _ui)

        if self.cur_mode_idx == 0:
            RealIsoTool.extract(s, d, on_p, on_ok, on_err)
        elif self.cur_mode_idx == 1:
            RealIsoTool.repack(s, d, on_p, on_ok, on_err)
        elif self.cur_mode_idx == 2:
            RealIsoTool.compress_zso(s, d, self.var_zso.get(), on_p, on_ok, on_err)
        else:
            BinConverter.convert(s, d, on_p, on_ok, on_err, ps1_mode=True)


class ArchiveInstallPage(ctk.CTkFrame):
    """
    Dedicated Direct Archive Installer tab (.zip, .7z, .rar, .tar, .gz, .xz, .bz2...).
    Shows live pre-extraction AND post-extraction space verification for both Windows
    staging disk and destination Pendrive/HDD before transferring the extracted PS2 game.
    """

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._worker = None
        self._drives_map: dict[str, str] = {}
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        PageHeader(self, t("arch_title"), t("arch_sub")).grid(
            row=0, column=0, sticky="ew", pady=(0, 12)
        )

        # Main configuration card
        form = ctk.CTkFrame(
            self,
            fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(),
            border_color=cfg.get_color("border"),
        )
        form.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        form.grid_columnconfigure(0, weight=1)

        # Row 1: Archive file selector
        ctk.CTkLabel(
            form, text=t("arch_src_lbl"), font=("Segoe UI Semibold", 11),
            text_color=cfg.get_color("text_main"), anchor="w"
        ).pack(anchor="w", padx=16, pady=(14, 4))

        src_row = ctk.CTkFrame(form, fg_color="transparent")
        src_row.pack(fill="x", padx=16)
        self.ent_src = ctk.CTkEntry(
            src_row, fg_color=cfg.get_color("bg_main"),
            border_color=cfg.get_color("border"), height=34,
            corner_radius=cfg.get_radius("entry"),
            placeholder_text="Game.zip / Game.7z / Game.rar ..."
        )
        self.ent_src.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(
            src_row, text=t("btn_browse"), width=102, height=34,
            font=("Segoe UI Semibold", 11),
            fg_color=cfg.get_color("chip_bg"),
            hover_color=cfg.get_hover("card_hover", "chip_bg"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
            corner_radius=cfg.get_radius("button"),
            command=self._browse_archive
        ).pack(side="left")

        # Row 2: Destination drive / HDD selector
        ctk.CTkLabel(
            form, text=t("arch_dst_lbl"), font=("Segoe UI Semibold", 11),
            text_color=cfg.get_color("text_main"), anchor="w"
        ).pack(anchor="w", padx=16, pady=(12, 4))

        dst_row = ctk.CTkFrame(form, fg_color="transparent")
        dst_row.pack(fill="x", padx=16)
        self.cmb_dst = ctk.CTkComboBox(
            dst_row, values=[t("inst_err_nodrive")], height=34,
            corner_radius=cfg.get_radius("entry"),
            command=lambda _v: self._trigger_auto_inspect()
        )
        self.cmb_dst.pack(side="left", fill="x", expand=True, padx=(0, 6))

        ctk.CTkButton(
            dst_row, text=t("btn_refresh"), width=86, height=34,
            font=("Segoe UI Semibold", 11),
            fg_color=cfg.get_color("chip_bg"),
            hover_color=cfg.get_hover("card_hover", "chip_bg"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
            corner_radius=cfg.get_radius("button"),
            command=self.refresh
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            dst_row, text=t("arch_browse_folder"), width=86, height=34,
            font=("Segoe UI Semibold", 11),
            fg_color=cfg.get_color("chip_bg"),
            hover_color=cfg.get_hover("card_hover", "chip_bg"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
            corner_radius=cfg.get_radius("button"),
            command=self._browse_dest_folder
        ).pack(side="left")

        # Row 3: Optional custom name + options
        ctk.CTkLabel(
            form, text=t("arch_name_lbl"), font=("Segoe UI Semibold", 11),
            text_color=cfg.get_color("text_muted"), anchor="w"
        ).pack(anchor="w", padx=16, pady=(12, 4))
        self.ent_name = ctk.CTkEntry(
            form, fg_color=cfg.get_color("bg_main"),
            border_color=cfg.get_color("border"), height=32,
            corner_radius=cfg.get_radius("entry")
        )
        self.ent_name.pack(fill="x", padx=16)

        opts_row = ctk.CTkFrame(form, fg_color="transparent")
        opts_row.pack(fill="x", padx=16, pady=(10, 14))
        self.var_split = ctk.BooleanVar(value=True)
        self.var_art = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            opts_row, text=t("arch_auto_split"), font=("Segoe UI", 11),
            variable=self.var_split, command=sound_fx.play_click
        ).pack(side="left", padx=(0, 18))
        ctk.CTkCheckBox(
            opts_row, text=t("arch_auto_art"), font=("Segoe UI", 11),
            variable=self.var_art, command=sound_fx.play_click
        ).pack(side="left")

        # Lower panel: Dual Space Verification + Progress & Action Controls
        lower = ctk.CTkFrame(
            self,
            fg_color=cfg.get_color("card_base"),
            corner_radius=cfg.get_radius("card"),
            border_width=cfg.get_border_width(),
            border_color=cfg.get_color("border"),
        )
        lower.grid(row=2, column=0, sticky="nsew")
        lower.grid_columnconfigure(0, weight=1)

        hdr_sp = ctk.CTkFrame(lower, fg_color="transparent")
        hdr_sp.pack(fill="x", padx=16, pady=(12, 6))
        ctk.CTkLabel(
            hdr_sp, text=t("arch_space_box"), font=("Consolas", 10, "bold"),
            text_color=cfg.get_color("text_muted")
        ).pack(side="left")
        self.lbl_engine = ctk.CTkLabel(
            hdr_sp, text="", font=("Consolas", 10),
            text_color=cfg.get_color("highlight")
        )
        self.lbl_engine.pack(side="right")

        sp_grid = ctk.CTkFrame(
            lower, fg_color=cfg.get_color("bg_main"),
            corner_radius=cfg.get_radius("chip"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border")
        )
        sp_grid.pack(fill="x", padx=16, pady=(0, 10))
        sp_grid.grid_columnconfigure((0, 2, 4, 6), weight=1)

        def _metric(col, title):
            box = ctk.CTkFrame(sp_grid, fg_color="transparent")
            box.grid(row=0, column=col, sticky="nsew", padx=12, pady=10)
            ctk.CTkLabel(
                box, text=title, font=("Segoe UI", 9.5),
                text_color=cfg.get_color("text_muted"), anchor="w"
            ).pack(anchor="w")
            val = ctk.CTkLabel(
                box, text="--", font=("Consolas", 11.5, "bold"),
                text_color=cfg.get_color("text_main"), anchor="w"
            )
            val.pack(anchor="w", pady=(3, 0))
            return val

        def _sp_sep(col):
            ctk.CTkFrame(sp_grid, width=1, fg_color=cfg.get_color("border"), corner_radius=0).grid(
                row=0, column=col, sticky="ns", pady=8
            )

        self.lbl_est = _metric(0, t("arch_lbl_est"))
        _sp_sep(1)
        self.lbl_win = _metric(2, t("arch_lbl_win"))
        _sp_sep(3)
        self.lbl_dst = _metric(4, t("arch_lbl_dst"))
        _sp_sep(5)
        self.lbl_real = _metric(6, t("arch_lbl_real"))

        self.lbl_status = ctk.CTkLabel(
            lower, text=t("arch_ready"), font=("Segoe UI Semibold", 11),
            text_color=cfg.get_color("text_muted"), anchor="w"
        )
        self.lbl_status.pack(fill="x", padx=16, pady=(2, 6))

        self.prog = ctk.CTkProgressBar(lower, height=8, progress_color=cfg.get_color("accent"))
        self.prog.pack(fill="x", padx=16, pady=(0, 10))
        self.prog.set(0)

        self.log_box = ctk.CTkTextbox(
            lower, height=84, font=("Consolas", 10),
            fg_color=cfg.get_color("bg_main"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
            corner_radius=cfg.get_radius("entry")
        )
        self.log_box.pack(fill="both", expand=True, padx=16, pady=(0, 12))

        act_bar = ctk.CTkFrame(lower, fg_color="transparent")
        act_bar.pack(fill="x", padx=16, pady=(0, 14))
        self.btn_inspect = ctk.CTkButton(
            act_bar, text=t("arch_btn_inspect"), width=150, height=38,
            font=("Segoe UI Semibold", 11),
            fg_color=cfg.get_color("chip_bg"),
            hover_color=cfg.get_hover("card_hover", "chip_bg"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
            corner_radius=cfg.get_radius("button"),
            command=self.inspect_now
        )
        self.btn_inspect.pack(side="left", padx=(0, 8))

        self.btn_start = ctk.CTkButton(
            act_bar, text=t("arch_btn_start"), height=38,
            font=("Segoe UI Semibold", 12),
            fg_color=cfg.get_color("accent"),
            hover_color=cfg.get_hover("accent_hover", "accent"),
            text_color="#FFFFFF",
            corner_radius=cfg.get_radius("button"),
            command=self.start_install
        )
        self.btn_start.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.btn_cancel = ctk.CTkButton(
            act_bar, text=t("arch_btn_cancel"), width=96, height=38,
            font=("Segoe UI Semibold", 11),
            fg_color=cfg.get_color("bg_main"),
            hover_color=cfg.get_hover("card_hover", "bg_main"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("danger"),
            text_color=cfg.get_color("danger"),
            corner_radius=cfg.get_radius("button"),
            state="disabled",
            command=self.cancel_install
        )
        self.btn_cancel.pack(side="right")

        eng, _ = ArchiveInstallWorker.find_fast_extractor()
        eng_lbl = "7-Zip Integrado (Multi-Thread)" if eng == "7z" else ("Windows bsdtar" if eng == "tar" else "Python Zip")
        self.lbl_engine.configure(text=eng_lbl)
        self.refresh()

    def _log(self, msg: str):
        safe_widget_call(self.log_box, "insert", "end", f"{msg}\n")
        safe_widget_call(self.log_box, "see", "end")

    def _resolve_dest_path(self) -> str:
        sel = self.cmb_dst.get().strip()
        if sel in self._drives_map:
            return self._drives_map[sel]
        if os.path.isdir(sel):
            return sel
        return ""

    def refresh(self):
        drives = DriveManager.get_drives()
        self._drives_map = {}
        vals = []
        for d in drives:
            mp = d.get("mountpoint", d.get("device", ""))
            lbl = f"{mp}  [{d.get('fstype', '')} — {d.get('free_str', '')} livre]"
            self._drives_map[lbl] = mp
            vals.append(lbl)
        if not vals:
            vals = [t("inst_err_nodrive")]
        cur = self.cmb_dst.get().strip()
        self.cmb_dst.configure(values=vals)
        if cur not in self._drives_map and not os.path.isdir(cur):
            self.cmb_dst.set(vals[0])

    def _browse_archive(self):
        sound_fx.play_click()
        fp = filedialog.askopenfilename(
            filetypes=[
                ("Arquivos Compactados", "*.zip *.7z *.rar *.tar *.gz *.tgz *.bz2 *.xz *.cab *.001"),
                ("Todos os arquivos", "*.*"),
            ]
        )
        if fp:
            self.ent_src.delete(0, "end")
            self.ent_src.insert(0, fp)
            self._trigger_auto_inspect()

    def _browse_dest_folder(self):
        sound_fx.play_click()
        d = filedialog.askdirectory()
        if d:
            self._drives_map[d] = d
            self.cmb_dst.set(d)
            self._trigger_auto_inspect()

    def _trigger_auto_inspect(self):
        if self.ent_src.get().strip() and os.path.isfile(self.ent_src.get().strip()):
            self.inspect_now(silent_click=True)

    def _apply_space_report(self, data: dict):
        if not self.winfo_exists():
            return
        est_b = data.get("predicted_bytes", 0)
        win_b = data.get("win_free", 0)
        dst_b = data.get("dst_free", 0)
        real_b = data.get("real_bytes")
        win_ok = bool(data.get("win_ok", True))
        dst_ok = bool(data.get("dst_ok", True))
        win_drv = data.get("win_drive", "Win")
        dst_fs = data.get("dst_fs", "")

        safe_widget_call(self.lbl_est, "configure", text=format_size(est_b), text_color=cfg.get_color("text_main"))
        safe_widget_call(
            self.lbl_win, "configure",
            text=f"{format_size(win_b)} ({win_drv})",
            text_color=cfg.get_color("success") if win_ok else cfg.get_color("danger")
        )
        if dst_b > 0:
            fs_tag = f" {dst_fs}" if dst_fs and dst_fs != "UNKNOWN" else ""
            safe_widget_call(
                self.lbl_dst, "configure",
                text=f"{format_size(dst_b)}{fs_tag}",
                text_color=cfg.get_color("success") if dst_ok else cfg.get_color("danger")
            )
        else:
            safe_widget_call(self.lbl_dst, "configure", text="--", text_color=cfg.get_color("text_muted"))

        if real_b is not None:
            safe_widget_call(
                self.lbl_real, "configure",
                text=format_size(real_b),
                text_color=cfg.get_color("success") if dst_ok else cfg.get_color("danger")
            )
        else:
            safe_widget_call(self.lbl_real, "configure", text=t("arch_waiting"), text_color=cfg.get_color("text_muted"))

        if data.get("engine_label"):
            safe_widget_call(self.lbl_engine, "configure", text=data["engine_label"])

    def inspect_now(self, silent_click: bool = False):
        if not silent_click:
            sound_fx.play_click()
        arch = self.ent_src.get().strip()
        dst = self._resolve_dest_path()
        if not arch or not os.path.isfile(arch):
            if not silent_click:
                sound_fx.play_warning()
                _report_crit(self.app, t("arch_title"), "Selecione um arquivo compactado (.zip, .7z, .rar, etc.) primeiro.")
            return

        safe_widget_call(self.lbl_status, "configure", text="Analisando cabeçalho do arquivo compactado...", text_color=cfg.get_color("highlight"))

        def _bg():
            try:
                info = ArchiveInstallWorker.inspect_archive(arch, dst)
                def _ok():
                    self._apply_space_report({
                        "predicted_bytes": info["predicted_extract_bytes"],
                        "win_free": info["win_free_bytes"],
                        "win_drive": info["win_drive"],
                        "win_ok": info["win_ok"],
                        "dst_free": info["dst_free_bytes"],
                        "dst_fs": info["dst_fs"],
                        "dst_ok": info["dst_ok"],
                        "real_bytes": None,
                        "engine_label": info["engine_label"],
                    })
                    n_g = len(info.get("game_entries") or [])
                    st_msg = (
                        f"Pronto — {info['entries_count']} item(ns) no arquivo ({n_g} jogo(s) detectado(s)). "
                        f"Espaço provável: {format_size(info['predicted_extract_bytes'])}."
                    )
                    if not info["win_ok"]:
                        st_msg = f"Aviso: espaço insuficiente no Windows ({info['win_drive']}) para extrair."
                    elif dst and not info["dst_ok"]:
                        st_msg = "Aviso: espaço insuficiente no pendrive/HD selecionado."
                    safe_widget_call(
                        self.lbl_status, "configure", text=st_msg,
                        text_color=cfg.get_color("success") if (info["win_ok"] and (not dst or info["dst_ok"])) else cfg.get_color("danger")
                    )
                self.app.after(0, _ok)
            except Exception as ex:
                self.app.after(0, lambda e=ex: (
                    safe_widget_call(self.lbl_status, "configure", text=str(e), text_color=cfg.get_color("danger")),
                    None if silent_click else _report_crit(self.app, t("arch_title"), e)
                ))

        threading.Thread(target=_bg, name="PS2Manager-ArchiveInspect", daemon=True).start()

    def start_install(self):
        sound_fx.play_confirm()
        arch = self.ent_src.get().strip()
        dst = self._resolve_dest_path()
        if not arch or not os.path.isfile(arch):
            sound_fx.play_error()
            _report_crit(self.app, t("arch_title"), "Selecione um arquivo compactado válido (.zip, .7z, .rar, etc.).")
            return
        if not dst or not os.path.exists(dst):
            sound_fx.play_error()
            _report_crit(self.app, t("arch_title"), "Selecione um pendrive, HD ou pasta de destino válido.")
            return

        self.btn_start.configure(state="disabled")
        self.btn_inspect.configure(state="disabled")
        self.btn_cancel.configure(state="normal")
        self.prog.set(0)
        safe_widget_call(self.log_box, "delete", "1.0", "end")
        if hasattr(self.app, "begin_tab_task"):
            self.app.begin_tab_task("archive_install")
        self.app.active_transfers = getattr(self.app, "active_transfers", 0) + 1

        def _finish_cleanup():
            self.app.active_transfers = max(0, getattr(self.app, "active_transfers", 1) - 1)
            if hasattr(self.app, "end_tab_task"):
                self.app.end_tab_task("archive_install")
            self._worker = None
            safe_widget_call(self.btn_start, "configure", state="normal")
            safe_widget_call(self.btn_inspect, "configure", state="normal")
            safe_widget_call(self.btn_cancel, "configure", state="disabled")

        def _on_done(res):
            def _ui():
                _finish_cleanup()
                safe_widget_call(self.prog, "set", 1.0)
                safe_widget_call(self.lbl_status, "configure", text=t("arch_done"), text_color=cfg.get_color("success"))
                sound_fx.play_success()
                NotificationPopup(self.app, t("arch_done"), "success")
                if hasattr(self.app, "refresh_all"):
                    self.app.refresh_all()
            self.app.after(0, _ui)

        def _on_err(err):
            def _ui():
                _finish_cleanup()
                safe_widget_call(self.lbl_status, "configure", text=str(err), text_color=cfg.get_color("danger"))
                sound_fx.play_error()
                _report_crit(self.app, t("arch_title"), err)
            self.app.after(0, _ui)

        self._worker = ArchiveInstallWorker(
            archive_path=arch,
            dest_path=dst,
            custom_name=self.ent_name.get().strip(),
            auto_split_fat32=bool(self.var_split.get()),
            auto_cover=bool(self.var_art.get()),
            cb_prog=lambda v: self.app.after(0, lambda val=v: safe_widget_call(self.prog, "set", val)),
            cb_status=lambda m: self.app.after(0, lambda msg=m: safe_widget_call(self.lbl_status, "configure", text=msg, text_color=cfg.get_color("highlight"))),
            cb_space=lambda d: self.app.after(0, lambda data=d: self._apply_space_report(data)),
            cb_log=lambda m: self.app.after(0, lambda msg=m: self._log(msg)),
            cb_done=_on_done,
            cb_err=_on_err,
        )
        self._worker.start()

    def cancel_install(self):
        sound_fx.play_cancel()
        if self._worker is not None:
            self._worker.cancel()
            safe_widget_call(self.lbl_status, "configure", text=t("arch_cancelling"), text_color=cfg.get_color("warning"))

