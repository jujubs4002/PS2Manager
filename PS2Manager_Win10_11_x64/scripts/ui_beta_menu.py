from __future__ import annotations

import tkinter as tk
import customtkinter as ctk

from scripts.core_backend import (
    cfg, prepare_modal_window, reveal_modal_window, sound_fx, sys_logger, t
)
from scripts.ui_pages import NotificationPopup, apply_window_icon

_ACTIVE_BETA_MODAL = None


def _draw_beta_emblem(parent, bg_hex: str, accent_hex: str, muted_hex: str):
    cv = tk.Canvas(parent, width=22, height=20, bg=bg_hex, bd=0, highlightthickness=0)
    cv.create_rectangle(2, 2, 20, 4, fill=accent_hex, outline="")
    cv.create_rectangle(2, 7, 15, 9, fill=muted_hex, outline="")
    cv.create_rectangle(2, 12, 20, 14, fill=accent_hex, outline="")
    cv.create_rectangle(2, 17, 11, 19, fill=muted_hex, outline="")
    return cv


class BetaOptionsModal(ctk.CTkToplevel):
    """
    Dedicated 'Opções em Desenvolvimento (Beta)' control menu.
    All experimental features — including the rebuilt-from-scratch PS2 Hardware Studio UI —
    are opt-in (disabled by default) and can be toggled cleanly at runtime.
    """

    FEATURE_SPECS = (
        ("beta_studio_ui", "beta_ui_title", "beta_ui_desc", False, True),
        ("beta_compact_density", "beta_compact_title", "beta_compact_desc", False, False),
        ("beta_live_hw_rail", "beta_hwrail_title", "beta_hwrail_desc", True, False),
        ("beta_keyboard_shortcuts", "beta_keys_title", "beta_keys_desc", False, False),
        ("beta_show_patch_panel", "beta_patchpanel_title", "beta_patchpanel_desc", True, False),
    )

    def __init__(self, app):
        global _ACTIVE_BETA_MODAL
        super().__init__(app)
        prepare_modal_window(self)
        self.app = app
        _ACTIVE_BETA_MODAL = self

        self.title(t("beta_title"))
        self.minsize(580, 520)
        self.configure(fg_color=cfg.get_color("bg_main"))
        self.transient(app)
        self.protocol("WM_DELETE_WINDOW", self._close)
        apply_window_icon(self)
        self.after(80, lambda: apply_window_icon(self))

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # Header
        hdr = ctk.CTkFrame(self, fg_color=cfg.get_color("bg_sidebar"), corner_radius=0)
        hdr.grid(row=1, column=0, sticky="ew")
        hdr.grid_columnconfigure(0, weight=1)

        top_row = ctk.CTkFrame(hdr, fg_color="transparent")
        top_row.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 4))

        ctk.CTkLabel(
            top_row,
            text=t("beta_title"),
            font=("Segoe UI Semibold", 16),
            text_color=cfg.get_color("text_main"),
        ).pack(side="left")

        ctk.CTkLabel(
            hdr,
            text=t("beta_sub"),
            font=("Segoe UI", 10.5),
            text_color=cfg.get_color("text_muted"),
            anchor="w",
            justify="left",
            wraplength=590,
        ).grid(row=1, column=0, sticky="ew", padx=20, pady=(0, 12))

        ctk.CTkFrame(hdr, height=1, fg_color=cfg.get_color("border"), corner_radius=0).grid(
            row=2, column=0, sticky="ew"
        )

        # Body scroll
        body = ctk.CTkScrollableFrame(
            self,
            fg_color=cfg.get_color("bg_main"),
            corner_radius=0,
        )
        body.grid(row=2, column=0, sticky="nsew", padx=16, pady=12)
        body.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            body,
            text=t("beta_notice"),
            font=("Segoe UI", 10),
            text_color=cfg.get_color("text_muted"),
            anchor="w",
            justify="left",
            wraplength=560,
        ).pack(fill="x", padx=4, pady=(0, 10))

        self._vars: dict[str, ctk.BooleanVar] = {}
        self._badges: dict[str, ctk.CTkLabel] = {}
        self._bars: dict[str, ctk.CTkFrame] = {}

        for key, title_k, desc_k, default_val, is_featured in self.FEATURE_SPECS:
            cur_val = bool(cfg.data.get(key, default_val))
            var = ctk.BooleanVar(value=cur_val)
            self._vars[key] = var

            card = ctk.CTkFrame(
                body,
                fg_color=cfg.get_color("card_base"),
                corner_radius=6,
                border_width=1,
                border_color=cfg.get_color("border"),
            )
            card.pack(fill="x", pady=(0, 8))

            inner = ctk.CTkFrame(card, fg_color="transparent")
            inner.pack(side="left", fill="both", expand=True, padx=14, pady=11)
            inner.grid_columnconfigure(0, weight=1)

            title_line = ctk.CTkFrame(inner, fg_color="transparent")
            title_line.grid(row=0, column=0, sticky="ew")

            ctk.CTkLabel(
                title_line,
                text=t(title_k),
                font=("Segoe UI Semibold", 11.5),
                text_color=cfg.get_color("text_main"),
                anchor="w",
            ).pack(side="left")

            state_lbl = ctk.CTkLabel(
                title_line,
                text=t("beta_badge_on") if cur_val else t("beta_badge_off"),
                font=("Segoe UI", 9.5),
                text_color=cfg.get_color("success") if cur_val else cfg.get_color("text_muted"),
            )
            state_lbl.pack(side="left", padx=(10, 0))
            self._badges[key] = state_lbl

            sw = ctk.CTkSwitch(
                inner,
                text="",
                width=42,
                variable=var,
                progress_color=cfg.get_color("accent"),
                command=lambda k=key, c=card, feat=is_featured: self._on_toggle(k, c, feat),
            )
            sw.grid(row=0, column=1, rowspan=2, sticky="e", padx=(12, 0))

            ctk.CTkLabel(
                inner,
                text=t(desc_k),
                font=("Segoe UI", 10),
                text_color=cfg.get_color("text_muted"),
                anchor="w",
                justify="left",
                wraplength=470,
            ).grid(row=1, column=0, sticky="w", pady=(4, 0))

        # Footer action bar
        ctk.CTkFrame(self, height=1, fg_color=cfg.get_color("border"), corner_radius=0).grid(
            row=3, column=0, sticky="ew"
        )
        foot = ctk.CTkFrame(self, fg_color=cfg.get_color("bg_sidebar"), corner_radius=0)
        foot.grid(row=4, column=0, sticky="ew")

        ctk.CTkButton(
            foot,
            text=t("beta_reset_btn"),
            height=34,
            font=("Segoe UI", 10.5),
            fg_color="transparent",
            hover_color=cfg.get_hover("card_hover", "bg_sidebar"),
            border_width=1,
            border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_muted"),
            corner_radius=3,
            command=self._reset_defaults,
        ).pack(side="left", padx=18, pady=12)

        ctk.CTkButton(
            foot,
            text=t("beta_apply_btn"),
            width=150,
            height=34,
            font=("Segoe UI Semibold", 11),
            fg_color=cfg.get_color("accent"),
            hover_color=cfg.get_hover("accent_hover", "accent"),
            text_color="#FFFFFF",
            corner_radius=3,
            command=self._apply_and_close,
        ).pack(side="right", padx=(6, 18), pady=12)

        ctk.CTkButton(
            foot,
            text=t("btn_cancel"),
            width=96,
            height=34,
            font=("Segoe UI", 10.5),
            fg_color=cfg.get_color("card_base"),
            hover_color=cfg.get_hover("card_hover", "card_base"),
            border_width=1,
            border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_main"),
            corner_radius=3,
            command=self._close,
        ).pack(side="right", padx=6, pady=12)

        reveal_modal_window(self, app, 650, 620, grab=True)

    def _on_toggle(self, key: str, card, is_featured: bool):
        sound_fx.play_click()
        val = bool(self._vars[key].get())
        self._badges[key].configure(
            text=t("beta_badge_on") if val else t("beta_badge_off"),
            text_color=cfg.get_color("success") if val else cfg.get_color("text_muted"),
        )
        bar = self._bars.get(key)
        if bar is not None:
            bar.configure(
                fg_color=cfg.get_color("accent") if val else cfg.get_color("border")
            )
        if is_featured:
            card.configure(
                border_color=cfg.get_color("accent") if val else cfg.get_color("border")
            )

    def _reset_defaults(self):
        sound_fx.play_click()
        for key, _tk, _dk, default_val, _feat in self.FEATURE_SPECS:
            self._vars[key].set(default_val)
            self._badges[key].configure(
                text=t("beta_badge_on") if default_val else t("beta_badge_off"),
                text_color=cfg.get_color("success") if default_val else cfg.get_color("text_muted"),
            )
            bar = self._bars.get(key)
            if bar is not None:
                bar.configure(
                    fg_color=cfg.get_color("accent") if default_val else cfg.get_color("border")
                )
        self._apply_and_close()

    def _apply_and_close(self):
        sound_fx.play_confirm()
        changed = False
        for key, _tk, _dk, default_val, _feat in self.FEATURE_SPECS:
            new_val = bool(self._vars[key].get())
            if bool(cfg.data.get(key, default_val)) != new_val:
                changed = True
            cfg.data[key] = new_val

        cfg.invalidate_palette()
        cfg.save()
        sys_logger.log_event(
            "BETA_OPTIONS",
            "Opções Beta atualizadas",
            studio_ui=cfg.is_beta_studio_ui(),
            compact=cfg.is_beta_compact(),
            hw_rail=cfg.beta_live_hw_rail(),
            shortcuts=cfg.beta_keyboard_shortcuts(),
            patch_panel=cfg.beta_show_patch_panel(),
        )
        app_ref = self.app
        self._close(play_snd=False)
        if changed and app_ref is not None and app_ref.winfo_exists():
            app_ref.after(30, app_ref.refresh_all_ui)
            app_ref.after(
                180,
                lambda: NotificationPopup(
                    app_ref,
                    t("beta_applied_studio")
                    if cfg.is_beta_studio_ui()
                    else t("beta_applied_std"),
                    "success",
                )
                if app_ref.winfo_exists()
                else None,
            )

    def _close(self, play_snd: bool = True):
        global _ACTIVE_BETA_MODAL
        if play_snd:
            sound_fx.play_cancel()
        if _ACTIVE_BETA_MODAL is self:
            _ACTIVE_BETA_MODAL = None
        try:
            self.grab_release()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass


def open_beta_options_modal(app):
    global _ACTIVE_BETA_MODAL
    if _ACTIVE_BETA_MODAL is not None:
        try:
            if _ACTIVE_BETA_MODAL.winfo_exists():
                _ACTIVE_BETA_MODAL.deiconify()
                _ACTIVE_BETA_MODAL.lift()
                _ACTIVE_BETA_MODAL.focus_force()
                return _ACTIVE_BETA_MODAL
        except Exception:
            pass
        _ACTIVE_BETA_MODAL = None
    return BetaOptionsModal(app)
