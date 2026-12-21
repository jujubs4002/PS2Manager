from __future__ import annotations

import json
import os
import platform
import shutil
import sys
import threading
from tkinter import messagebox
import customtkinter as ctk

from scripts.core_backend import (
    APP_BUILTIN_PATCH_LEVEL,
    APP_DATA_DIR,
    APP_VERSION,
    BASE_DIR,
    LIVE_PATCH_DIR,
    LZ4_SUPPORT,
    PIL_SUPPORT,
    PYCDLIB_SUPPORT,
    PYGAME_SUPPORT,
    apply_console_visibility,
    cfg,
    db,
    format_size,
    freeze_redraw,
    get_python_arch,
    get_system_arch,
    open_path_in_file_manager,
    prepare_modal_window,
    reveal_modal_window,
    sound_fx,
    sync_ctk_layout,
    sys_logger,
    t,
)
from scripts.tool_workers import ArchiveInstallWorker, DriveManager
from scripts.remote_control import (
    PATCH_CACHE_DIR,
    fetch_latest_patch_for_version_sync,
    get_patch_status_summary,
    restart_ps2manager,
    rollback_last_patch,
)
from scripts.telemetry import telemetry
from scripts.ui_pages import NotificationPopup, apply_window_icon, create_segmented_tabs

_ACTIVE_DEBUG_MODAL = None


class DebugConsoleModal(ctk.CTkToplevel):
    """
    Full Debug & Diagnostics Window opened via the 'Debug' button in Settings.
    Provides Userdata deletion / factory reset, System & Engine diagnostics,
    Live Patch inspector + rollback, and real-time Session Logs & data.json viewer.
    """

    def __init__(self, app):
        global _ACTIVE_DEBUG_MODAL
        super().__init__(app)
        prepare_modal_window(self)
        self.app = app
        _ACTIVE_DEBUG_MODAL = self

        self.title(t("debug_title"))
        self.minsize(720, 560)
        self.configure(fg_color=cfg.get_color("bg_main"))
        self.transient(app)
        self.protocol("WM_DELETE_WINDOW", self._close)
        apply_window_icon(self)
        self.after(80, lambda: apply_window_icon(self))

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        # Header
        hdr = ctk.CTkFrame(self, fg_color=cfg.get_color("bg_sidebar"), corner_radius=0)
        hdr.grid(row=1, column=0, sticky="ew")
        top_r = ctk.CTkFrame(hdr, fg_color="transparent")
        top_r.pack(fill="x", padx=18, pady=(12, 10))
        ctk.CTkLabel(
            top_r, text=t("debug_title"), font=("Segoe UI Semibold", 15),
            text_color=cfg.get_color("text_main"),
        ).pack(side="left")
        ctk.CTkLabel(
            top_r, text=f"{APP_VERSION} · {sys.platform}",
            font=("Segoe UI", 10), text_color=cfg.get_color("text_muted"),
        ).pack(side="right")
        ctk.CTkFrame(hdr, height=1, fg_color=cfg.get_color("border"), corner_radius=0).pack(fill="x")

        # Tabs
        self.tab_names = [
            t("dbg_tab_userdata"),
            t("dbg_tab_system"),
            t("dbg_tab_patches"),
            t("dbg_tab_logs"),
        ]
        self.seg = create_segmented_tabs(self, self.tab_names, self._switch_tab)
        self.seg.grid(row=2, column=0, sticky="ew", padx=16, pady=(12, 8))

        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.grid(row=3, column=0, sticky="nsew", padx=16, pady=(0, 10))
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(0, weight=1)

        self.frames: dict[str, ctk.CTkFrame] = {}
        self._build_userdata_tab()
        self._build_system_tab()
        self._build_patches_tab()
        self._build_logs_tab()

        # Footer
        foot = ctk.CTkFrame(self, fg_color=cfg.get_color("bg_sidebar"), corner_radius=0)
        foot.grid(row=4, column=0, sticky="ew")
        ctk.CTkFrame(foot, height=1, fg_color=cfg.get_color("border"), corner_radius=0).pack(fill="x")
        frow = ctk.CTkFrame(foot, fg_color="transparent")
        frow.pack(fill="x", padx=16, pady=10)
        ctk.CTkButton(
            frow, text=t("dbg_open_userdata"), height=30, font=("Segoe UI", 10.5),
            fg_color=cfg.get_color("card_base"), hover_color=cfg.get_hover("card_hover", "card_base"),
            border_width=1, border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_main"), corner_radius=3,
            command=lambda: (sound_fx.play_click(), open_path_in_file_manager(APP_DATA_DIR)),
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            frow, text=t("dbg_open_app"), height=30, font=("Segoe UI", 10.5),
            fg_color=cfg.get_color("card_base"), hover_color=cfg.get_hover("card_hover", "card_base"),
            border_width=1, border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_main"), corner_radius=3,
            command=lambda: (sound_fx.play_click(), open_path_in_file_manager(BASE_DIR)),
        ).pack(side="left", padx=4)
        ctk.CTkButton(
            frow, text=t("btn_close"), width=104, height=30, font=("Segoe UI Semibold", 10.5),
            fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
            text_color="#FFFFFF", corner_radius=3, command=self._close,
        ).pack(side="right")

        self._switch_tab(self.tab_names[0])
        reveal_modal_window(self, app, 780, 620, grab=True)

    def _switch_tab(self, name: str):
        with freeze_redraw(self):
            for k, frm in self.frames.items():
                if k != name:
                    frm.grid_remove()
            target = self.frames.get(name)
            if target is not None:
                target.grid(row=0, column=0, sticky="nsew")
                if name == self.tab_names[1]:
                    self._refresh_system_info()
                elif name == self.tab_names[2]:
                    self._refresh_patch_info()
                elif name == self.tab_names[3]:
                    self._refresh_logs()
                sync_ctk_layout(target, reset_scroll=True)

    # ---- TAB 1: USERDATA & RESET ----
    def _build_userdata_tab(self):
        scr = ctk.CTkScrollableFrame(
            self.body, fg_color=cfg.get_color("card_base"),
            corner_radius=4, border_width=1, border_color=cfg.get_color("border"),
        )
        self.frames[self.tab_names[0]] = scr

        def _action_row(title: str, desc: str, btn_txt: str, cmd, danger: bool = False):
            card = ctk.CTkFrame(
                scr, fg_color=cfg.get_color("bg_main"),
                corner_radius=3, border_width=1,
                border_color=cfg.get_color("danger") if danger else cfg.get_color("border"),
            )
            card.pack(fill="x", padx=12, pady=5)
            left = ctk.CTkFrame(card, fg_color="transparent")
            left.pack(side="left", fill="x", expand=True, padx=12, pady=10)
            ctk.CTkLabel(
                left, text=title, font=("Segoe UI Semibold", 11.5),
                text_color=cfg.get_color("danger") if danger else cfg.get_color("text_main"), anchor="w",
            ).pack(anchor="w")
            ctk.CTkLabel(
                left, text=desc, font=("Segoe UI", 10),
                text_color=cfg.get_color("text_muted"), anchor="w", wraplength=470, justify="left",
            ).pack(anchor="w", pady=(2, 0))
            ctk.CTkButton(
                card, text=btn_txt, width=148, height=32, font=("Segoe UI Semibold", 10.5),
                fg_color=cfg.get_color("danger") if danger else cfg.get_color("chip_bg"),
                hover_color="#A82424" if danger else cfg.get_hover("card_hover", "chip_bg"),
                border_width=0 if danger else 1, border_color=cfg.get_color("border"),
                text_color="#FFFFFF" if danger else cfg.get_color("text_main"),
                corner_radius=3, command=cmd,
            ).pack(side="right", padx=12, pady=10)

        _action_row(
            t("dbg_reset_setup_t"),
            t("dbg_reset_setup_d"),
            t("dbg_reset_setup_b"),
            self._reset_setup_only,
        )
        _action_row(
            t("dbg_clear_lib_t"),
            t("dbg_clear_lib_d"),
            t("dbg_clear_lib_b"),
            self._clear_library,
        )
        _action_row(
            t("dbg_clear_cache_t"),
            t("dbg_clear_cache_d"),
            t("dbg_clear_cache_b"),
            self._clear_caches,
        )
        _action_row(
            t("dbg_clear_lp_t"),
            t("dbg_clear_lp_d"),
            t("dbg_clear_lp_b"),
            self._clear_live_patch,
        )
        _action_row(
            t("dbg_del_data_t"),
            t("dbg_del_data_d"),
            t("dbg_del_data_b"),
            self._delete_data_json,
            danger=True,
        )
        _action_row(
            t("dbg_wipe_all_t"),
            f"{APP_DATA_DIR}",
            t("dbg_wipe_all_b"),
            self._wipe_all_userdata,
            danger=True,
        )

    def _reset_setup_only(self):
        sound_fx.play_click()
        cfg.data["setup_done"] = False
        cfg.save()
        self._close(play_snd=False)
        from scripts.ui_modals import SetupFrame
        if self.app and self.app.winfo_exists():
            if hasattr(self.app, "_snow_ctrl") and self.app._snow_ctrl:
                self.app._snow_ctrl.stop()
            for attr in ("sb", "_sb_sep", "content", "_studio_cobalt_line", "_studio_topbar", "_studio_top_sep", "_studio_mid", "_studio_bot_sep", "_studio_statusbar"):
                w = getattr(self.app, attr, None)
                if w is not None:
                    try:
                        w.destroy()
                    except Exception:
                        pass
                    setattr(self.app, attr, None)
            self.app.setup_frame = SetupFrame(self.app, self.app)

    def _clear_library(self):
        sound_fx.play_click()
        if not messagebox.askyesno("Debug", "Limpar toda a lista da Biblioteca de jogos? (Os arquivos ISO no disco NÃO serão apagados)"):
            return
        db.library = []
        db.save()
        sound_fx.play_success()
        if self.app and hasattr(self.app, "refresh_all"):
            self.app.refresh_all()
        NotificationPopup(self.app, "Biblioteca limpa com sucesso.", "success")

    def _clear_caches(self):
        sound_fx.play_click()
        removed = []
        for sub in ("patches", "extract_tmp", "jogos.tmp", "active_transfer.lock"):
            p = os.path.join(APP_DATA_DIR, sub)
            try:
                if os.path.isdir(p):
                    shutil.rmtree(p, ignore_errors=True)
                    removed.append(sub)
                elif os.path.isfile(p):
                    os.remove(p)
                    removed.append(sub)
            except Exception:
                pass
        sound_fx.play_success()
        NotificationPopup(self.app, f"Caches limpos: {', '.join(removed) if removed else 'já limpo'}", "success")

    def _clear_live_patch(self):
        sound_fx.play_click()
        if not messagebox.askyesno("Debug", "Remover a pasta live_patch na pasta de dados do usuário?"):
            return
        try:
            if os.path.isdir(LIVE_PATCH_DIR):
                shutil.rmtree(LIVE_PATCH_DIR, ignore_errors=True)
            cfg.data["installed_patch_versions"] = {}
            cfg.data["installed_patch_version"] = 0
            cfg.save()
            sound_fx.play_success()
            NotificationPopup(self.app, "live_patch removido com sucesso.", "success")
            self._refresh_patch_info()
        except Exception as ex:
            messagebox.showerror("Erro", str(ex))

    def _delete_data_json(self):
        sound_fx.play_warning()
        if not messagebox.askyesno(
            "Confirmar Exclusão de data.json",
            "Isso apagará todas as suas configurações salvas e reiniciará o PS2Manager.\nContinuar?",
        ):
            return
        try:
            if os.path.isfile(db.filepath):
                try:
                    shutil.copy2(db.filepath, db.filepath + ".bak")
                except Exception:
                    pass
                os.remove(db.filepath)
            restart_ps2manager(None, app=self.app)
        except Exception as ex:
            messagebox.showerror("Erro", str(ex))

    def _wipe_all_userdata(self):
        sound_fx.play_warning()
        if not messagebox.askyesno(
            "RESET DE FÁBRICA — DELETAR USERDATA",
            f"ATENÇÃO: Todos os arquivos dentro de:\n{APP_DATA_DIR}\nserão permanentemente apagados (configurações, biblioteca, patches, caches, logs).\n\nDeseja continuar?",
        ):
            return
        if not messagebox.askyesno("Última Confirmação", "Confirmar exclusão completa do Userdata e reiniciar o PS2Manager?"):
            return
        try:
            for entry in list(os.listdir(APP_DATA_DIR)):
                fp = os.path.join(APP_DATA_DIR, entry)
                try:
                    if os.path.isdir(fp):
                        shutil.rmtree(fp, ignore_errors=True)
                    else:
                        os.remove(fp)
                except Exception:
                    pass
            restart_ps2manager(None, app=self.app)
        except Exception as ex:
            messagebox.showerror("Erro", str(ex))

    # ---- TAB 2: SYSTEM & ENGINES ----
    def _build_system_tab(self):
        frm = ctk.CTkFrame(
            self.body, fg_color=cfg.get_color("card_base"),
            corner_radius=4, border_width=1, border_color=cfg.get_color("border"),
        )
        self.frames[self.tab_names[1]] = frm
        frm.grid_columnconfigure(0, weight=1)
        frm.grid_rowconfigure(0, weight=1)

        self.txt_sys = ctk.CTkTextbox(
            frm, font=("Consolas", 10.5), fg_color=cfg.get_color("bg_main"),
            text_color=cfg.get_color("text_main"), corner_radius=3,
        )
        self.txt_sys.grid(row=0, column=0, sticky="nsew", padx=12, pady=(12, 8))

        bar = ctk.CTkFrame(frm, fg_color="transparent")
        bar.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 12))
        ctk.CTkButton(bar, text=t("dbg_refresh_sys"), height=30, corner_radius=3, text_color="#FFFFFF", command=self._refresh_system_info).pack(side="left", padx=(0, 6))
        ctk.CTkButton(bar, text=t("dbg_rescan_usb"), height=30, corner_radius=3, fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"), border_width=1, border_color=cfg.get_color("border"), text_color=cfg.get_color("text_main"), command=self._force_usb).pack(side="left", padx=4)
        ctk.CTkButton(bar, text=t("dbg_test_snd"), height=30, corner_radius=3, fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"), border_width=1, border_color=cfg.get_color("border"), text_color=cfg.get_color("text_main"), command=self._test_sounds).pack(side="left", padx=4)
        if sys.platform == "win32":
            ctk.CTkButton(bar, text=t("dbg_toggle_con"), height=30, corner_radius=3, fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"), border_width=1, border_color=cfg.get_color("border"), text_color=cfg.get_color("text_main"), command=self._toggle_console).pack(side="right")

    def _refresh_system_info(self):
        eng, eng_p = ArchiveInstallWorker.find_fast_extractor()
        drives = DriveManager.get_drives(force=True)
        try:
            from scripts.platform_profile import get_platform_summary
            plat_line = get_platform_summary()
        except Exception:
            plat_line = f"{sys.platform} | {platform.system()}"
        lines = [
            f"APP VERSION      : {APP_VERSION} (Builtin Patch Level: {APP_BUILTIN_PATCH_LEVEL})",
            f"BUILD PROFILE    : {plat_line}",
            f"EXEC MODE        : {'Frozen EXE' if getattr(sys, 'frozen', False) else 'Python Source'}",
            f"PLATFORM / OS    : {sys.platform} | {platform.system()} {platform.release()} ({platform.version()})",
            f"ARCH             : OS={get_system_arch()} | Python={get_python_arch()} ({platform.python_version()})",
            f"CTK / PIL / PYG  : CTk={getattr(ctk, '__version__', '?')} | PIL={PIL_SUPPORT} | Pygame={PYGAME_SUPPORT}",
            f"LZ4 / PYCDLIB    : LZ4={LZ4_SUPPORT} | PyCdlib={PYCDLIB_SUPPORT}",
            f"EXTRACTOR        : {eng} ({eng_p or 'built-in'})",
            f"BASE_DIR         : {BASE_DIR}",
            f"APP_DATA_DIR     : {APP_DATA_DIR}",
            f"LIVE_PATCH_DIR   : {LIVE_PATCH_DIR} (exists={os.path.isdir(LIVE_PATCH_DIR)})",
            f"TELEMETRY        : mode={telemetry.get_mode()} | id={cfg.data.get('telemetry_install_id', '')} | user=#{cfg.data.get('telemetry_user_num', 0)}",
            f"UI MODE          : beta_studio_ui={cfg.is_beta_studio_ui()} | christmas_mode={cfg.is_christmas_mode()} | potato={cfg.is_potato()}",
            f"THREADS ATIVAS   : {threading.active_count()} ({', '.join(th.name for th in threading.enumerate()[:12])})",
            f"BIBLIOTECA       : {len(db.library)} jogo(s)",
            f"DRIVES USB       : {len(drives)}",
        ]
        for d in drives:
            lines.append(f"   -> {d['mountpoint']} [{d['fstype']}] Livre: {d['free_str']} / Total: {d['total_str']}")
        self.txt_sys.delete("1.0", "end")
        self.txt_sys.insert("1.0", "\n".join(lines))

    def _force_usb(self):
        sound_fx.play_click()
        DriveManager.get_drives(force=True)
        if self.app and hasattr(self.app, "refresh_all"):
            self.app.refresh_all()
        self._refresh_system_info()

    def _test_sounds(self):
        sound_fx.play_confirm()
        self.after(260, sound_fx.play_success)
        NotificationPopup(self.app, "Teste de áudio PS2 disparado!", "info")

    def _toggle_console(self):
        sound_fx.play_click()
        new_v = not bool(cfg.data.get("show_console", False))
        cfg.data["show_console"] = new_v
        cfg.save()
        apply_console_visibility(new_v)

    # ---- TAB 3: PATCHES & FILES ----
    def _build_patches_tab(self):
        frm = ctk.CTkFrame(
            self.body, fg_color=cfg.get_color("card_base"),
            corner_radius=4, border_width=1, border_color=cfg.get_color("border"),
        )
        self.frames[self.tab_names[2]] = frm
        frm.grid_columnconfigure(0, weight=1)
        frm.grid_rowconfigure(0, weight=1)

        self.txt_patch = ctk.CTkTextbox(
            frm, font=("Consolas", 10), fg_color=cfg.get_color("bg_main"),
            text_color=cfg.get_color("text_main"), corner_radius=3,
        )
        self.txt_patch.grid(row=0, column=0, sticky="nsew", padx=12, pady=(12, 8))

        bar = ctk.CTkFrame(frm, fg_color="transparent")
        bar.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 12))
        ctk.CTkButton(bar, text=t("dbg_check_patch"), height=30, corner_radius=3, fg_color=cfg.get_color("accent"), text_color="#FFFFFF", command=self._check_patch_now).pack(side="left", padx=(0, 6))
        ctk.CTkButton(bar, text=t("dbg_rollback"), height=30, corner_radius=3, fg_color=cfg.get_color("danger"), text_color="#FFFFFF", command=self._do_rollback).pack(side="right")

    def _refresh_patch_info(self):
        st = get_patch_status_summary()
        lines = [
            f"VERSÃO ALVO       : {APP_VERSION}",
            f"PATCH EMBUTIDO    : P{APP_BUILTIN_PATCH_LEVEL}",
            f"PATCH ATUAL ATIVO : P{st.get('current', 0)}",
            f"HISTÓRICO BAIXADO : {st.get('downloaded', [])}",
            f"PATCH PENDENTE    : P{st.get('pending', 0)} (id={st.get('pending_id', 0)})",
            "",
            "--- ARQUIVOS EM live_patch/ ---",
        ]
        if os.path.isdir(LIVE_PATCH_DIR):
            for r, dirs, files in os.walk(LIVE_PATCH_DIR):
                if "__pycache__" in r:
                    continue
                for fn in sorted(files):
                    fp = os.path.join(r, fn)
                    rel = os.path.relpath(fp, LIVE_PATCH_DIR)
                    lines.append(f"  {rel}  ({format_size(os.path.getsize(fp))})")
        else:
            lines.append("  (live_patch inexistente — rodando código base)")

        rep_p = os.path.join(LIVE_PATCH_DIR, "last_patch_report.json")
        if os.path.isfile(rep_p):
            lines.append("\n--- ÚLTIMO RELATÓRIO DE TRANSAÇÃO (last_patch_report.json) ---")
            try:
                lines.append(open(rep_p, "r", encoding="utf-8").read())
            except Exception:
                pass
        self.txt_patch.delete("1.0", "end")
        self.txt_patch.insert("1.0", "\n".join(lines))

    def _check_patch_now(self):
        sound_fx.play_click()

        def _bg():
            ok, meta = fetch_latest_patch_for_version_sync(timeout=6)
            msg = f"Patch pendente encontrado: P{meta.get('patch_version')}" if meta else ("Servidor verificado: tudo atualizado." if ok else "Banco de dados remoto desativado na build open-source.")
            self.after(0, lambda: (self._refresh_patch_info(), NotificationPopup(self.app, msg, "info")))

        threading.Thread(target=_bg, daemon=True).start()

    def _do_rollback(self):
        sound_fx.play_warning()
        if not messagebox.askyesno("Rollback de Patch", "Reverter live_patch para o estado anterior (ou base)?"):
            return
        ok, msg = rollback_last_patch()
        self._refresh_patch_info()
        messagebox.showinfo("Rollback", msg) if ok else messagebox.showerror("Rollback", msg)

    # ---- TAB 4: LOGS & JSON ----
    def _build_logs_tab(self):
        frm = ctk.CTkFrame(
            self.body, fg_color=cfg.get_color("card_base"),
            corner_radius=4, border_width=1, border_color=cfg.get_color("border"),
        )
        self.frames[self.tab_names[3]] = frm
        frm.grid_columnconfigure(0, weight=1)
        frm.grid_rowconfigure(1, weight=1)

        top = ctk.CTkFrame(frm, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 6))
        self.var_log_view = ctk.StringVar(value="Session Log (ALL)")
        ctk.CTkOptionMenu(
            top, variable=self.var_log_view,
            values=["Session Log (ALL)", "WARN / ERROR only", "data.json (Config)"],
            height=28, width=210, corner_radius=3,
            command=lambda _: self._refresh_logs(),
        ).pack(side="left")
        ctk.CTkButton(top, text=t("dbg_copy_all"), width=100, height=28, corner_radius=3, fg_color=cfg.get_color("chip_bg"), hover_color=cfg.get_hover("card_hover", "chip_bg"), border_width=1, border_color=cfg.get_color("border"), text_color=cfg.get_color("text_main"), command=self._copy_log).pack(side="right", padx=(6, 0))
        ctk.CTkButton(top, text=t("dbg_export_log"), width=106, height=28, corner_radius=3, fg_color=cfg.get_color("accent"), text_color="#FFFFFF", command=self._export_log).pack(side="right", padx=4)

        self.txt_logs = ctk.CTkTextbox(
            frm, font=("Consolas", 9.5), fg_color=cfg.get_color("bg_main"),
            text_color=cfg.get_color("text_main"), corner_radius=3,
        )
        self.txt_logs.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))

    def _refresh_logs(self):
        mode = self.var_log_view.get()
        if "data.json" in mode:
            txt = json.dumps({"config": db.config, "library_count": len(db.library), "state": db.state}, indent=2, ensure_ascii=False)
        else:
            raw = sys_logger.get_full_log_text()
            if "WARN" in mode:
                txt = "\n".join(ln for ln in raw.splitlines() if "[WARN" in ln or "[ERROR" in ln or "ERRO AQUI" in ln) or "(Nenhum aviso ou erro nesta sessão)"
            else:
                txt = raw
        self.txt_logs.delete("1.0", "end")
        self.txt_logs.insert("1.0", txt)
        self.txt_logs.see("end")

    def _copy_log(self):
        sound_fx.play_click()
        self.clipboard_clear()
        self.clipboard_append(self.txt_logs.get("1.0", "end"))
        NotificationPopup(self.app, "Conteúdo copiado para a área de transferência.", "success")

    def _export_log(self):
        sound_fx.play_click()
        p = sys_logger.export()
        if p:
            sound_fx.play_success()
            NotificationPopup(self.app, f"Log exportado: {os.path.basename(p)}", "success")

    def _close(self, play_snd: bool = True):
        global _ACTIVE_DEBUG_MODAL
        if play_snd:
            sound_fx.play_cancel()
        if _ACTIVE_DEBUG_MODAL is self:
            _ACTIVE_DEBUG_MODAL = None
        try:
            self.grab_release()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass


def open_debug_modal(app):
    global _ACTIVE_DEBUG_MODAL
    if _ACTIVE_DEBUG_MODAL is not None:
        try:
            if _ACTIVE_DEBUG_MODAL.winfo_exists():
                _ACTIVE_DEBUG_MODAL.deiconify()
                _ACTIVE_DEBUG_MODAL.lift()
                _ACTIVE_DEBUG_MODAL.focus_force()
                return _ACTIVE_DEBUG_MODAL
        except Exception:
            pass
        _ACTIVE_DEBUG_MODAL = None
    return DebugConsoleModal(app)
