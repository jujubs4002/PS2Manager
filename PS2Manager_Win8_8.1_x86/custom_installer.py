from __future__ import annotations

import contextlib
import ctypes
import hashlib
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
import zipfile
import customtkinter as ctk
from tkinter import filedialog, messagebox


APP_TARGET_VERSION = "V1.11"
try:
    from scripts.platform_profile import (
        DEFAULT_PROGRAM_FILES_ENV as _PF_ENV,
        EDITION_NAME as EDITION_LABEL,
        USE_WIN10_DWM_EFFECTS as _USE_WIN10_DWM,
    )
except Exception:
    EDITION_LABEL = "Windows 10 / 11 (64-bit)"
    _PF_ENV = "ProgramFiles"
    _USE_WIN10_DWM = True


@contextlib.contextmanager
def _freeze_redraw(widget):
    hwnd = 0
    if sys.platform == "win32" and widget is not None:
        try:
            top = widget.winfo_toplevel()
            if top.winfo_exists() and top.winfo_ismapped():
                u32 = ctypes.windll.user32
                u32.GetParent.restype = ctypes.c_void_p
                wid = top.winfo_id()
                hwnd = int(u32.GetParent(wid) or wid)
        except Exception:
            hwnd = 0
    if not hwnd:
        yield
        if widget is not None:
            try:
                widget.update_idletasks()
            except Exception:
                pass
        return
    u32 = ctypes.windll.user32
    try:
        u32.SendMessageW(ctypes.c_void_p(hwnd), 0x000B, 0, 0)
    except Exception:
        pass
    try:
        yield
        if widget.winfo_exists():
            try:
                widget.update_idletasks()
            except Exception:
                pass
    finally:
        try:
            u32.SendMessageW(ctypes.c_void_p(hwnd), 0x000B, 1, 0)
            u32.RedrawWindow(ctypes.c_void_p(hwnd), None, None, 0x0585)
        except Exception:
            pass


try:
    import winsound
    SOUND_SUPPORT = True
except ImportError:
    SOUND_SUPPORT = False


def is_admin() -> bool:
    if sys.platform != "win32":
        return True
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


if sys.platform == "win32" and not is_admin() and "--no-uac" not in sys.argv and "--test" not in sys.argv:
    params = " ".join([f'"{arg}"' for arg in sys.argv[1:]])
    try:
        if getattr(sys, "frozen", False):
            ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
        else:
            ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, f'"{sys.argv[0]}" {params}', None, 1)
        sys.exit(0)
    except Exception:
        pass


def _install_installer_ctk_fixes():
    """Fixes CustomTkinter 6.0.0 titlebar withdraw blink and CTkScrollableFrame 200px clip."""
    if sys.platform == "win32":
        try:
            def _in_place_titlebar_color(self, color_mode: str):
                if not _USE_WIN10_DWM:
                    return
                try:
                    if not self.winfo_exists():
                        return
                    val = 1 if str(color_mode or "dark").lower() == "dark" else 0
                    u32 = ctypes.windll.user32
                    u32.GetParent.restype = ctypes.c_void_p
                    hwnd = u32.GetParent(self.winfo_id()) or self.winfo_id()
                    if not hwnd:
                        return
                    c_val = ctypes.c_int(val)
                    if ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 20, ctypes.byref(c_val), 4) != 0:
                        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 19, ctypes.byref(c_val), 4)
                    u32.RedrawWindow(ctypes.c_void_p(hwnd), None, None, 0x0401)
                except Exception:
                    pass
            for _wcls in (ctk.CTk, ctk.CTkToplevel):
                if hasattr(_wcls, "_windows_set_titlebar_color"):
                    _wcls._windows_set_titlebar_color = _in_place_titlebar_color
        except Exception:
            pass
    try:
        orig_sf_init = getattr(ctk.CTkScrollableFrame, "__init__", None)
        if orig_sf_init is not None and not getattr(orig_sf_init, "_ps2m_inst_sf", False):
            def _sf_init(self, *args, **kwargs):
                orig_sf_init(self, *args, **kwargs)
                try:
                    cv = getattr(self, "_parent_canvas", None)
                    if cv is not None:
                        def _fit(_e=None, sf=self):
                            try:
                                if not sf.winfo_exists():
                                    return
                                c2 = getattr(sf, "_parent_canvas", None)
                                wid = getattr(sf, "_create_window_id", None)
                                if c2 is not None and wid is not None and c2.winfo_exists():
                                    cw = c2.winfo_width()
                                    ch = c2.winfo_height()
                                    if cw > 10:
                                        c2.itemconfigure(wid, width=cw)
                                    bb = c2.bbox("all")
                                    if bb:
                                        c2.configure(scrollregion=(0, 0, max(cw, bb[2]), max(ch, bb[3])))
                            except Exception:
                                pass
                        cv.bind("<Map>", _fit, add="+")
                        cv.bind("<Configure>", _fit, add="+")
                except Exception:
                    pass
            _sf_init._ps2m_inst_sf = True
            ctk.CTkScrollableFrame.__init__ = _sf_init
    except Exception:
        pass


_install_installer_ctk_fixes()


def _sync_installer_layout(widget):
    try:
        if not widget or not widget.winfo_exists():
            return
        widget.update_idletasks()
        stack = [widget]
        while stack:
            cur = stack.pop()
            if isinstance(cur, ctk.CTkScrollableFrame):
                cv = getattr(cur, "_parent_canvas", None)
                wid = getattr(cur, "_create_window_id", None)
                if cv is not None and wid is not None and cv.winfo_exists():
                    cw = cv.winfo_width()
                    ch = cv.winfo_height()
                    if cw > 10:
                        cv.itemconfigure(wid, width=cw)
                    bb = cv.bbox("all")
                    if bb:
                        cv.configure(scrollregion=(0, 0, max(cw, bb[2]), max(ch, bb[3])))
            try:
                stack.extend(cur.winfo_children())
            except Exception:
                pass
        widget.update_idletasks()
    except Exception:
        pass


def detect_system_language() -> str:
    # English is ALWAYS the universal default regardless of OS locale, keyboard, or region.
    return "EN"


def _detect_os_summary() -> str:
    try:
        ver = sys.getwindowsversion() if hasattr(sys, "getwindowsversion") else None
        arch = "64-bit" if (platform.machine().endswith("64") or "64" in os.environ.get("PROCESSOR_ARCHITEW6432", "")) else "32-bit"
        if ver:
            if ver.major == 10 and ver.build >= 22000:
                os_n = f"Windows 11 (Build {ver.build})"
            elif ver.major == 10:
                os_n = f"Windows 10 (Build {ver.build})"
            elif ver.major == 6 and ver.minor == 3:
                os_n = "Windows 8.1"
            elif ver.major == 6 and ver.minor == 2:
                os_n = "Windows 8"
            else:
                os_n = f"Windows {ver.major}.{ver.minor}"
            return f"{os_n} · {arch}"
    except Exception:
        pass
    return f"{platform.system()} {platform.release()}"


TRANSLATIONS = {
    "PT_BR": {
        "app_title": "PS2Manager V1.11 - Assistente de Instalação",
        "step1": "Boas-vindas",
        "step2": "Novidades & Termos",
        "step3": "Componentes",
        "step4": "Destino & Dados",
        "step5": "Instalação",
        "step6": "Concluído",
        "welcome_title": "Bem-vindo ao PS2Manager V1.11",
        "welcome_desc": "Assistente completo para instalar, atualizar ou reparar a suíte PS2Manager para jogos de PlayStation 2, OPL, capas, cheats, Memory Cards e conversões ISO/ZSO.",
        "badge_install": "NOVA INSTALAÇÃO",
        "badge_update": "ATUALIZAÇÃO DISPONÍVEL",
        "badge_reinstall": "REINSTALAÇÃO / REPARO",
        "badge_downgrade": "REVERSÃO (DOWNGRADE)",
        "info_current": "Versão Instalada:",
        "info_target": "Versão do Pacote:",
        "info_edition": "Edição do Pacote:",
        "info_system": "Sistema Detectado:",
        "info_none": "Nenhuma (Não instalado)",
        "terms_title": "Novidades da Versão V1.11 & Termos de Uso",
        "terms_desc": "Revise as melhorias desta edição e aceite os termos para continuar.",
        "terms_accept": "Li e aceito os termos de uso do PS2Manager V1.11",
        "terms_warn": "Marque a caixa de aceite dos termos para avançar.",
        "comp_title": "Seleção de Componentes",
        "comp_desc": "Escolha quais módulos opcionais e atalhos serão instalados no seu computador.",
        "comp_core": "Núcleo PS2Manager V1.11 (Obrigatório)",
        "comp_core_desc": "Executável principal, scripts do motor OPL, conversor ISO⇄ZSO, Debug e temas.",
        "comp_7z": "Motor 7-Zip Integrado (tools/)",
        "comp_7z_desc": "Extração ultrarrápida para arquivos .7z, .RAR e .ZIP direto no pendrive.",
        "comp_sounds": "Pacote de Sons PS2 (sounds/)",
        "comp_sounds_desc": "Efeitos sonoros autênticos de menu, clique, USB e música ambiente.",
        "comp_pcsx2": "Emulador PCSX2 Integrado (pcsx2/)",
        "comp_pcsx2_desc": "Permite testar ISOs e ZSOs com 1 clique diretamente dentro do PS2Manager.",
        "chk_desktop": "Criar atalho na Área de Trabalho (Desktop)",
        "chk_start": "Criar pasta e atalho no Menu Iniciar",
        "dest_title": "Pasta de Destino & Dados do Usuário",
        "dest_desc": "Defina onde o PS2Manager será instalado e se deseja manter seus dados e saves.",
        "dest_label": "Pasta de Destino:",
        "browse": "Procurar...",
        "space_req": "Espaço Necessário:",
        "space_free": "Espaço Livre no Disco:",
        "chk_keep_data": "Preservar configurações, biblioteca (AppData) e BIOS/saves do PCSX2",
        "chk_clean_patch": "Limpar cache de patches antigos (live_patch) para boot limpo na V1.11",
        "summary_box": "Resumo da Instalação",
        "installing_title": "Instalando o PS2Manager V1.11...",
        "installing_desc": "Aguarde enquanto preparamos o ambiente e copiamos os componentes selecionados.",
        "status_ready": "Pronto para iniciar.",
        "status_closing": "Encerrando instâncias abertas do PS2Manager / PCSX2...",
        "status_clean": "Preparando pasta de destino (preservando dados do usuário)...",
        "status_calc": "Calculando tamanho exato dos componentes selecionados...",
        "status_extracting": "Instalando",
        "status_appdata": "Atualizando assinatura do AppData e preservando biblioteca...",
        "status_shortcuts": "Criando atalhos no sistema...",
        "status_registry": "Registrando desinstalador no Painel de Controle...",
        "status_success": "Instalação concluída com sucesso!",
        "finish_title": "Instalação Concluída!",
        "finish_desc": "O PS2Manager V1.11 foi instalado com sucesso e está pronto para uso.",
        "finish_path": "Local Instalado:",
        "finish_ver": "Versão Ativa:",
        "finish_comps": "Componentes:",
        "chk_launch": "Iniciar o PS2Manager V1.11 ao concluir",
        "btn_open_dir": "Abrir Pasta Instalada",
        "btn_next": "Avançar >",
        "btn_back": "< Voltar",
        "btn_install": "Instalar PS2Manager",
        "btn_update": "Atualizar para V1.11",
        "btn_reinstall": "Reinstalar V1.11",
        "btn_downgrade": "Reverter Versão",
        "btn_finish": "Concluir",
        "sound_on": "Som: Ativado",
        "sound_off": "Som: Mudo",
        "warn_downgrade": "Você está prestes a reverter o PS2Manager de {old} para {new}.\n\nDeseja continuar?",
        "warn_space": "O disco selecionado não tem espaço livre suficiente!\nNecessário: ~{req} MB | Livre: {free} MB",
        "err_title": "Erro na Instalação",
        "select_folder": "Selecione a Pasta de Instalação",
        "step_counter": "ETAPA {cur} DE 6",
        "not_included": " (não incluído neste pacote)",
        "comp_sounds_short": "Sons PS2",
        "shortcuts_lbl": "Atalhos",
        "yes_word": "SIM",
        "no_word": "NÃO",
        "op_log_lbl": "Log de Operações:",
        "status_restore": "Restaurando dados preservados do usuário...",
    },
    "EN": {
        "app_title": "PS2Manager V1.11 - Setup Wizard",
        "step1": "Welcome",
        "step2": "What's New & Terms",
        "step3": "Components",
        "step4": "Destination & Data",
        "step5": "Installing",
        "step6": "Finished",
        "welcome_title": "Welcome to PS2Manager V1.11",
        "welcome_desc": "Complete setup wizard to install, upgrade, or repair PS2Manager for PlayStation 2 games, OPL, cover art, cheats, Memory Cards, and ISO/ZSO tools.",
        "badge_install": "NEW INSTALLATION",
        "badge_update": "UPDATE AVAILABLE",
        "badge_reinstall": "REINSTALL / REPAIR",
        "badge_downgrade": "DOWNGRADE",
        "info_current": "Installed Version:",
        "info_target": "Package Version:",
        "info_edition": "Package Edition:",
        "info_system": "Detected System:",
        "info_none": "None (Not installed)",
        "terms_title": "V1.11 Highlights & License Terms",
        "terms_desc": "Review the new features and accept the license terms to continue.",
        "terms_accept": "I have read and accept the PS2Manager V1.11 terms of use",
        "terms_warn": "Please check the terms acceptance box to proceed.",
        "comp_title": "Select Components",
        "comp_desc": "Choose which optional modules and shortcuts to install.",
        "comp_core": "PS2Manager V1.11 Core (Required)",
        "comp_core_desc": "Main executable, OPL engines, Batch ISO⇄ZSO converter, Debug console & themes.",
        "comp_7z": "Bundled 7-Zip Engine (tools/)",
        "comp_7z_desc": "High-speed .7z, .RAR and .ZIP extraction directly to USB.",
        "comp_sounds": "PS2 Sound Pack (sounds/)",
        "comp_sounds_desc": "Authentic menu clicks, USB alerts, and ambient sound effects.",
        "comp_pcsx2": "Bundled PCSX2 Emulator (pcsx2/)",
        "comp_pcsx2_desc": "Test PS2 ISO and ZSO images with 1 click inside PS2Manager.",
        "chk_desktop": "Create Desktop shortcut",
        "chk_start": "Create Start Menu folder & shortcut",
        "dest_title": "Destination Folder & User Data",
        "dest_desc": "Choose where to install PS2Manager and how to handle existing data.",
        "dest_label": "Destination Folder:",
        "browse": "Browse...",
        "space_req": "Required Space:",
        "space_free": "Free Disk Space:",
        "chk_keep_data": "Preserve AppData settings, library, and PCSX2 BIOS/saves",
        "chk_clean_patch": "Clear old hot-patch cache (live_patch) for a clean V1.11 boot",
        "summary_box": "Installation Summary",
        "installing_title": "Installing PS2Manager V1.11...",
        "installing_desc": "Please wait while selected components are installed and configured.",
        "status_ready": "Ready to start.",
        "status_closing": "Closing running PS2Manager / PCSX2 instances...",
        "status_clean": "Preparing destination folder (preserving user data)...",
        "status_calc": "Calculating selected components size...",
        "status_extracting": "Installing",
        "status_appdata": "Updating AppData signatures and preserving library...",
        "status_shortcuts": "Creating system shortcuts...",
        "status_registry": "Registering uninstaller in Control Panel...",
        "status_success": "Installation completed successfully!",
        "finish_title": "Installation Complete!",
        "finish_desc": "PS2Manager V1.11 has been installed and is ready to launch.",
        "finish_path": "Install Path:",
        "finish_ver": "Active Version:",
        "finish_comps": "Components:",
        "chk_launch": "Launch PS2Manager V1.11 now",
        "btn_open_dir": "Open Install Folder",
        "btn_next": "Next >",
        "btn_back": "< Back",
        "btn_install": "Install PS2Manager",
        "btn_update": "Upgrade to V1.11",
        "btn_reinstall": "Reinstall V1.11",
        "btn_downgrade": "Rollback Version",
        "btn_finish": "Finish",
        "sound_on": "Sound: On",
        "sound_off": "Sound: Mute",
        "warn_downgrade": "You are about to downgrade PS2Manager from {old} to {new}.\n\nContinue?",
        "warn_space": "Not enough free disk space on the target drive!\nRequired: ~{req} MB | Available: {free} MB",
        "err_title": "Installation Error",
        "select_folder": "Select Installation Folder",
        "step_counter": "STEP {cur} OF 6",
        "not_included": " (not included in this package)",
        "comp_sounds_short": "PS2 Sounds",
        "shortcuts_lbl": "Shortcuts",
        "yes_word": "YES",
        "no_word": "NO",
        "op_log_lbl": "Operation Log:",
        "status_restore": "Restoring preserved user data...",
    },
    "ES": {
        "app_title": "PS2Manager V1.11 - Asistente de Instalación",
        "step1": "Bienvenido",
        "step2": "Novedades y Términos",
        "step3": "Componentes",
        "step4": "Destino y Datos",
        "step5": "Instalación",
        "step6": "Completado",
        "welcome_title": "Bienvenido a PS2Manager V1.11",
        "welcome_desc": "Asistente completo para instalar, actualizar o reparar PS2Manager para PlayStation 2, OPL, carátulas, trucos y conversiones ISO/ZSO.",
        "badge_install": "NUEVA INSTALACIÓN",
        "badge_update": "ACTUALIZACIÓN DISPONIBLE",
        "badge_reinstall": "REINSTALACIÓN",
        "badge_downgrade": "REVERSIÓN",
        "terms_title": "Novedades V1.11 y Términos de Uso",
        "terms_accept": "He leído y acepto los términos de uso de PS2Manager V1.11",
        "comp_title": "Selección de Componentes",
        "dest_title": "Carpeta de Destino y Datos",
        "installing_title": "Instalando PS2Manager V1.11...",
        "finish_title": "¡Instalación Completada!",
        "btn_next": "Siguiente >",
        "btn_back": "< Atrás",
        "btn_install": "Instalar PS2Manager",
        "btn_finish": "Finalizar",
        "step_counter": "PASO {cur} DE 6",
        "not_included": " (no incluido en este paquete)",
        "comp_sounds_short": "Sonidos PS2",
        "shortcuts_lbl": "Accesos",
        "yes_word": "SÍ",
        "no_word": "NO",
        "op_log_lbl": "Registro de Operaciones:",
        "status_restore": "Restaurando datos de usuario preservados...",
    },
}

TERMS_BY_LANG = {
    "EN": """PS2Manager V1.11

What's new in V1.11:
- Multiple simultaneous downloads in Download ISOs.
- Batch ISO / ZSO converter with estimated space savings.
- Christmas theme with snow effect (can be disabled in Settings).
- Optional beta interface and Debug tools in Settings.
- Separate builds for Windows 10/11 (64-bit and 32-bit), Windows 8/8.1 (64-bit and 32-bit), Linux, and macOS.
- General bug fixes and faster tab switching.

Terms of Use:
1. PS2Manager is a utility for managing personal PlayStation 2 game backups, OPL folders, Memory Cards, and tools.
2. This software does not include copyrighted games or PlayStation 2 BIOS files.
3. Existing AppData settings and game library can be preserved when upgrading.
4. Formatting drives and modifying files are performed at your own responsibility; keep backups of important files.

© 2026 jujubs_4002""",
    "PT_BR": """PS2Manager V1.11

Novidades da V1.11:
- Suporte a múltiplos downloads simultâneos em Baixar ISOs.
- Conversor em lote ISO / ZSO com estimativa de espaço economizado.
- Modo Natal com neve na tela (pode ser desativado nas Configurações).
- Interface opcional em testes (Beta) e menu Debug nas Configurações.
- Versões separadas para Windows 10/11 (64-bit e 32-bit), Windows 8/8.1 (64-bit e 32-bit), Linux e macOS.
- Correções gerais de bugs e troca de abas mais rápida.

Termos de Uso:
1. O PS2Manager é um utilitário para organizar backups pessoais de PlayStation 2, pastas OPL, Memory Cards e arquivos auxiliares.
2. Este programa não inclui jogos protegidos por direitos autorais nem arquivos BIOS do PlayStation 2.
3. Suas configurações e biblioteca em AppData podem ser preservadas ao atualizar.
4. Formatação de pendrives e alterações em discos são de responsabilidade do usuário; mantenha backup de arquivos importantes.

© 2026 jujubs_4002""",
    "ES": """PS2Manager V1.11

Novedades de V1.11:
- Descargas simultáneas múltiples en Descargar ISOs.
- Conversor por lotes ISO / ZSO con estimación de espacio ahorrado.
- Modo Navidad con efecto de nieve (se puede desactivar en Ajustes).
- Interfaz opcional en pruebas (Beta) y menú Debug en Ajustes.
- Versiones separadas para Windows 10/11 (64-bit y 32-bit), Windows 8/8.1 (64-bit y 32-bit), Linux y macOS.
- Correcciones generales y cambio de pestañas más rápido.

Términos de Uso:
1. PS2Manager es una utilidad para organizar copias personales de PlayStation 2, carpetas OPL, Memory Cards y herramientas.
2. Este programa no incluye juegos con derechos de autor ni archivos BIOS de PlayStation 2.
3. Tus ajustes y biblioteca en AppData pueden conservarse al actualizar.

© 2026 jujubs_4002""",
}
TERMS_TEXT = TERMS_BY_LANG["EN"]


class InstallerSoundEngine:
    """Uses real sound files in sounds/ (click_1.wav, confirm_1.wav, error_1.wav, tab_1.wav)."""

    def __init__(self, base_dir: str):
        self.base_dir = base_dir
        self.enabled = True
        self.sounds_dir = os.path.join(base_dir, "sounds")
        if not os.path.exists(self.sounds_dir) and getattr(sys, "frozen", False):
            self.sounds_dir = os.path.join(getattr(sys, "_MEIPASS", ""), "sounds")

    def toggle(self) -> bool:
        self.enabled = not self.enabled
        if self.enabled:
            self.play_click()
        return self.enabled

    def play_wav(self, *candidates: str):
        if not self.enabled or not SOUND_SUPPORT:
            return
        for filename in candidates:
            fp = os.path.join(self.sounds_dir, filename)
            if os.path.isfile(fp):
                try:
                    winsound.PlaySound(fp, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
                    return
                except Exception:
                    pass

    def play_click(self):
        self.play_wav("click_1.wav", "click_2.wav", "tab_1.wav")

    def play_action(self):
        self.play_wav("confirm_1.wav", "tab_1.wav", "click_1.wav")

    def play_error(self):
        self.play_wav("error_1.wav", "error_2.wav", "cancel_1.wav")

    def play_success(self):
        self.play_wav("notify_1.wav", "confirm_1.wav", "usb_in.wav")

    def play_welcome(self):
        if not self.enabled:
            return
        self.play_wav("notify_1.wav", "confirm_1.wav", "tab_1.wav")


def apply_window_icon(w, base_dir: str):
    icon_path = os.path.join(base_dir, "icon.ico")
    if not os.path.exists(icon_path) and getattr(sys, "frozen", False):
        icon_path = os.path.join(getattr(sys, "_MEIPASS", ""), "icon.ico")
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
                h_sm = u32.LoadImageW(None, icon_path, 1, 16, 16, 0x00000010)
                if h_sm and hwnd:
                    u32.SendMessageW(hwnd, 0x0080, 0, h_sm)
                h_lg = u32.LoadImageW(None, icon_path, 1, 32, 32, 0x00000010)
                if h_lg and hwnd:
                    u32.SendMessageW(hwnd, 0x0080, 1, h_lg)
                # Dark titlebar on Win 10/11 (skip on Windows 8/8.1 legacy edition)
                if _USE_WIN10_DWM:
                    is_dark = ctypes.c_int(1)
                    for attr_id in (20, 19):
                        try:
                            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr_id, ctypes.byref(is_dark), 4)
                        except Exception:
                            pass
            except Exception:
                pass


def create_shortcut(target_path: str, shortcut_path: str, icon_path: str | None = None):
    working_dir = os.path.dirname(target_path)
    icon_prop = (
        f'oLink.IconLocation = "{icon_path},0"'
        if icon_path and os.path.exists(icon_path)
        else f'oLink.IconLocation = "{target_path},0"'
    )
    vbs_script = (
        'Set oWS = WScript.CreateObject("WScript.Shell")\n'
        f'sLinkFile = "{shortcut_path}"\n'
        'Set oLink = oWS.CreateShortcut(sLinkFile)\n'
        f'oLink.TargetPath = "{target_path}"\n'
        f'oLink.WorkingDirectory = "{working_dir}"\n'
        'oLink.Description = "PS2Manager V1.11 - OPL & PS2 Library Suite"\n'
        f'{icon_prop}\n'
        'oLink.Save\n'
    )
    temp_vbs = os.path.join(os.environ.get("TEMP", "C:\\Temp"), f"ps2m_sc_{int(time.time() * 1000)}.vbs")
    try:
        with open(temp_vbs, "w", encoding="utf-8") as f:
            f.write(vbs_script)
        subprocess.run(["cscript.exe", "//Nologo", temp_vbs], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        pass
    finally:
        if os.path.exists(temp_vbs):
            try:
                os.remove(temp_vbs)
            except Exception:
                pass


def register_uninstall(install_dir: str, version: str, display_icon: str):
    if sys.platform != "win32":
        return
    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\PS2Manager"
        try:
            reg_key = winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, key_path, 0, winreg.KEY_WRITE)
        except Exception:
            reg_key = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_WRITE)

        uninstaller_bat = os.path.join(install_dir, "uninstall.bat")
        winreg.SetValueEx(reg_key, "DisplayName", 0, winreg.REG_SZ, f"PS2Manager {version}")
        winreg.SetValueEx(reg_key, "DisplayVersion", 0, winreg.REG_SZ, version)
        winreg.SetValueEx(reg_key, "Publisher", 0, winreg.REG_SZ, "jujubs_4002")
        winreg.SetValueEx(reg_key, "InstallLocation", 0, winreg.REG_SZ, install_dir)
        winreg.SetValueEx(reg_key, "DisplayIcon", 0, winreg.REG_SZ, display_icon)
        winreg.SetValueEx(reg_key, "UninstallString", 0, winreg.REG_SZ, f'"{uninstaller_bat}"')
        winreg.SetValueEx(reg_key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(reg_key, "NoRepair", 0, winreg.REG_DWORD, 1)
        winreg.CloseKey(reg_key)

        uninstaller_content = (
            '@echo off\n'
            'title PS2Manager V1.11 Uninstaller\n'
            'color 0C\n'
            'echo ========================================================\n'
            'echo               PS2MANAGER V1.11 UNINSTALLER\n'
            'echo ========================================================\n'
            'echo.\n'
            'echo Are you sure you want to uninstall PS2Manager?\n'
            'choice /C YN /M "Press Y for YES or N for NO"\n'
            'if errorlevel 2 exit\n'
            'taskkill /F /IM PS2Manager.exe >nul 2>&1\n'
            'timeout /t 1 /nobreak >nul\n'
            'reg delete "HKLM\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\PS2Manager" /f >nul 2>&1\n'
            'reg delete "HKLM\\Software\\Wow6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\PS2Manager" /f >nul 2>&1\n'
            'reg delete "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\PS2Manager" /f >nul 2>&1\n'
            'del /f /q "%PUBLIC%\\Desktop\\PS2Manager.lnk" >nul 2>&1\n'
            'del /f /q "%USERPROFILE%\\Desktop\\PS2Manager.lnk" >nul 2>&1\n'
            'rmdir /s /q "%ProgramData%\\Microsoft\\Windows\\Start Menu\\Programs\\PS2Manager" >nul 2>&1\n'
            'echo PS2Manager has been uninstalled.\n'
            'pause\n'
            f'(goto) 2>nul & rmdir /s /q "{install_dir}"\n'
        )
        with open(uninstaller_bat, "w", encoding="utf-8") as f:
            f.write(uninstaller_content)
    except Exception:
        pass


class InstallerApp(ctk.CTk):
    def __init__(self):
        ctk.set_appearance_mode("dark")
        super().__init__()
        try:
            self.withdraw()
        except Exception:
            pass

        self.COLORS = {
            "bg_window": "#0D1017",
            "bg_sidebar": "#090B10",
            "card": "#141821",
            "card_sub": "#1B202C",
            "border": "#222836",
            "accent": "#2563EB",
            "accent_hover": "#3B82F6",
            "text_main": "#F3F4F6",
            "text_muted": "#8B93A6",
            "success": "#10B981",
            "warning": "#F59E0B",
            "danger": "#EF4444",
        }

        if getattr(sys, "frozen", False):
            self.base_path = sys._MEIPASS
        else:
            self.base_path = os.path.dirname(os.path.abspath(__file__))

        self.audio = InstallerSoundEngine(self.base_path)
        self.lang = detect_system_language()

        self.title(self.t("app_title"))
        self.geometry("880x590")
        self.resizable(False, False)
        self.configure(fg_color=self.COLORS["bg_window"])

        self.update_idletasks()
        x = max(0, (self.winfo_screenwidth() // 2) - 440)
        y = max(0, (self.winfo_screenheight() // 2) - 295)
        self.geometry(f"880x590+{x}+{y}")

        apply_window_icon(self, self.base_path)
        self.after(100, lambda: apply_window_icon(self, self.base_path))

        self.install_dir = os.path.join(
            os.environ.get(_PF_ENV, os.environ.get("ProgramFiles", "C:\\Program Files")),
            "PS2Manager",
        )
        self.target_exe = os.path.join(self.install_dir, "PS2Manager.exe")

        self.new_version = self.extract_version(os.path.join(self.base_path, "version.txt"))
        self.old_version = self.extract_version(os.path.join(self.install_dir, "version.txt"))
        self.mode = self._compute_mode()

        # Wizard state across 6 steps
        self.var_terms = ctk.BooleanVar(value=False)
        self.var_comp_7z = ctk.BooleanVar(value=os.path.isdir(os.path.join(self.base_path, "tools")))
        self.var_comp_sounds = ctk.BooleanVar(value=os.path.isdir(os.path.join(self.base_path, "sounds")))
        self.var_comp_pcsx2 = ctk.BooleanVar(value=os.path.isdir(os.path.join(self.base_path, "pcsx2")))
        self.var_desktop = ctk.BooleanVar(value=True)
        self.var_startmenu = ctk.BooleanVar(value=True)
        self.var_keep_data = ctk.BooleanVar(value=True)
        self.var_clean_patch = ctk.BooleanVar(value=True)
        self.var_launch = ctk.BooleanVar(value=True)
        self.var_install_path = ctk.StringVar(value=self.install_dir)

        self.current_step = 1
        self._installed_components_summary: list[str] = []
        self.setup_layout()
        self.show_step(1)
        _sync_installer_layout(self)
        try:
            self.deiconify()
            self.lift()
        except Exception:
            pass
        self.after(200, self.audio.play_welcome)

    def _compute_mode(self) -> str:
        if self.old_version == "None":
            return "INSTALL"
        cmp = self.compare_versions(self.new_version, self.old_version)
        if cmp > 0:
            return "UPDATE"
        if cmp < 0:
            return "DOWNGRADE"
        return "REINSTALL"

    def t(self, key: str) -> str:
        lang_dict = TRANSLATIONS.get(self.lang, TRANSLATIONS["EN"])
        return lang_dict.get(key, TRANSLATIONS["EN"].get(key, key))

    def extract_version(self, filepath: str) -> str:
        if not os.path.exists(filepath):
            return "None"
        try:
            with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            match = re.search(r"StringStruct\s*\(\s*'ProductVersion'\s*,\s*'([^']+)'\s*\)", content)
            if match:
                clean = match.group(1).replace("V", "").replace("v", "")
                return f"V{clean}"
            clean = content.strip().upper()
            if 0 < len(clean) < 15:
                return clean if clean.startswith("V") else ("V" + clean)
            return APP_TARGET_VERSION
        except Exception:
            return APP_TARGET_VERSION

    @staticmethod
    def compare_versions(v1: str, v2: str) -> int:
        if v1 == "None" or v2 == "None":
            return 0
        p1 = [int(n) for n in re.findall(r"\d+", v1)] + [0, 0, 0, 0]
        p2 = [int(n) for n in re.findall(r"\d+", v2)] + [0, 0, 0, 0]
        if p1[:4] > p2[:4]:
            return 1
        if p1[:4] < p2[:4]:
            return -1
        return 0

    @staticmethod
    def _path_size_bytes(path: str) -> int:
        if not os.path.exists(path):
            return 0
        if os.path.isfile(path):
            try:
                return os.path.getsize(path)
            except Exception:
                return 0
        total = 0
        for r, _, files in os.walk(path):
            for fn in files:
                try:
                    total += os.path.getsize(os.path.join(r, fn))
                except Exception:
                    pass
        return total

    def get_selected_payload_items(self) -> list[dict]:
        items = [
            {"name": "PS2Manager.exe", "is_dir": False},
            {"name": "scripts", "is_dir": True},
            {"name": "DO NOT DELETE DATA.JSON.txt", "is_dir": False},
            {"name": "version.txt", "is_dir": False},
            {"name": "icon.ico", "is_dir": False, "optional": True},
        ]
        if self.var_comp_7z.get():
            items.append({"name": "tools", "is_dir": True})
        if self.var_comp_sounds.get():
            items.append({"name": "sounds", "is_dir": True})
        if self.var_comp_pcsx2.get():
            items.append({"name": "pcsx2", "is_dir": True})
        return items

    def estimate_required_mb(self) -> int:
        total = 0
        for it in self.get_selected_payload_items():
            total += self._path_size_bytes(os.path.join(self.base_path, it["name"]))
        if total < 20 * 1024 * 1024:
            # Running from source without compiled .exe -> show realistic compiled estimate
            return 85 + (40 if self.var_comp_pcsx2.get() else 0) + (15 if self.var_comp_sounds.get() else 0)
        return max(30, int(total / (1024 * 1024)) + 15)

    @staticmethod
    def get_disk_free_mb(path: str) -> int:
        try:
            drive = os.path.splitdrive(os.path.abspath(path))[0] or "C:"
            _, _, free = shutil.disk_usage(drive + "\\")
            return free // (1024 * 1024)
        except Exception:
            return 999999

    def setup_layout(self):
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        self.sidebar = ctk.CTkFrame(self, width=242, corner_radius=0, fg_color=self.COLORS["bg_sidebar"], border_width=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)

        brand_frm = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        brand_frm.pack(fill="x", padx=22, pady=(24, 16))

        title_box = ctk.CTkFrame(brand_frm, fg_color="transparent")
        title_box.pack(anchor="w")
        badge_box = ctk.CTkFrame(title_box, fg_color=self.COLORS["accent"], corner_radius=5)
        badge_box.pack(side="left", padx=(0, 8))
        ctk.CTkLabel(badge_box, text="PS2", font=("Segoe UI Semibold", 13), text_color="#FFFFFF").pack(padx=7, pady=2)
        ctk.CTkLabel(title_box, text="Manager", font=("Segoe UI Semibold", 18), text_color=self.COLORS["text_main"]).pack(side="left")

        ver_badge = ctk.CTkFrame(brand_frm, fg_color=self.COLORS["card"], corner_radius=5, border_width=1, border_color=self.COLORS["border"])
        ver_badge.pack(anchor="w", pady=(8, 0))
        ctk.CTkLabel(ver_badge, text=f"Installer {self.new_version}", font=("Consolas", 10, "bold"), text_color=self.COLORS["accent"]).pack(padx=8, pady=2)

        ctk.CTkLabel(brand_frm, text=EDITION_LABEL, font=("Consolas", 9), text_color=self.COLORS["text_muted"]).pack(anchor="w", pady=(6, 0))

        ctk.CTkFrame(self.sidebar, height=1, fg_color=self.COLORS["border"]).pack(fill="x", padx=20, pady=(4, 14))

        self.steps_container = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        self.steps_container.pack(fill="x", padx=20)

        self.step_labels = []
        step_names = [
            ("1", "step1"),
            ("2", "step2"),
            ("3", "step3"),
            ("4", "step4"),
            ("5", "step5"),
            ("6", "step6"),
        ]
        for num, key in step_names:
            row = ctk.CTkFrame(self.steps_container, fg_color="transparent")
            row.pack(fill="x", pady=5)
            dot = ctk.CTkLabel(
                row, text=num, width=22, height=22, corner_radius=5,
                fg_color=self.COLORS["card"], font=("Consolas", 10, "bold"),
                text_color=self.COLORS["text_muted"],
            )
            dot.pack(side="left", padx=(0, 10))
            lbl = ctk.CTkLabel(row, text=self.t(key), font=("Segoe UI", 11.5), text_color=self.COLORS["text_muted"])
            lbl.pack(side="left")
            self.step_labels.append({"dot": dot, "lbl": lbl, "key": key})

        footer_frm = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        footer_frm.pack(side="bottom", fill="x", padx=20, pady=18)

        self.btn_sound = ctk.CTkButton(
            footer_frm,
            text=self.t("sound_on") if self.audio.enabled else self.t("sound_off"),
            font=("Segoe UI", 11), height=28, corner_radius=5,
            fg_color=self.COLORS["card"], hover_color=self.COLORS["card_sub"],
            border_width=1, border_color=self.COLORS["border"],
            text_color=self.COLORS["text_main"], command=self.toggle_sound,
        )
        self.btn_sound.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(footer_frm, text="© 2026 jujubs_4002", font=("Segoe UI", 9), text_color=self.COLORS["text_muted"]).pack()

        self.main_container = ctk.CTkFrame(self, fg_color="transparent")
        self.main_container.grid(row=0, column=1, sticky="nsew", padx=26, pady=20)
        self.main_container.grid_rowconfigure(1, weight=1)
        self.main_container.grid_columnconfigure(0, weight=1)

        top_bar = ctk.CTkFrame(self.main_container, fg_color="transparent")
        top_bar.grid(row=0, column=0, sticky="ew", pady=(0, 10))

        self.lbl_step_counter = ctk.CTkLabel(top_bar, text=self.t("step_counter").format(cur=1), font=("Consolas", 10, "bold"), text_color=self.COLORS["text_muted"])
        self.lbl_step_counter.pack(side="left")

        self.cmb_lang = ctk.CTkComboBox(
            top_bar,
            values=["English", "Português (BR)", "Español"],
            width=145, height=28, corner_radius=5, font=("Segoe UI", 11),
            command=self.on_language_change,
            fg_color=self.COLORS["card"], border_color=self.COLORS["border"], button_color=self.COLORS["card_sub"],
        )
        self.cmb_lang.pack(side="right")
        self.cmb_lang.set({"EN": "English", "PT_BR": "Português (BR)", "ES": "Español"}.get(self.lang, "English"))

        self.content_frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.content_frame.grid(row=1, column=0, sticky="nsew")

    def toggle_sound(self):
        enabled = self.audio.toggle()
        self.btn_sound.configure(text=self.t("sound_on") if enabled else self.t("sound_off"))

    def on_language_change(self, choice: str):
        self.audio.play_click()
        self.lang = {"English": "EN", "Português (BR)": "PT_BR", "Español": "ES"}.get(choice, "EN")
        self.title(self.t("app_title"))
        self.btn_sound.configure(text=self.t("sound_on") if self.audio.enabled else self.t("sound_off"))
        for s in self.step_labels:
            s["lbl"].configure(text=self.t(s["key"]))
        if self.current_step != 5:
            self.show_step(self.current_step)

    def update_sidebar_indicators(self, active_step: int):
        self.lbl_step_counter.configure(text=self.t("step_counter").format(cur=active_step))
        for idx, s in enumerate(self.step_labels, start=1):
            if idx == active_step:
                s["dot"].configure(fg_color=self.COLORS["accent"], text_color="#FFFFFF", text=str(idx))
                s["lbl"].configure(text_color=self.COLORS["text_main"], font=("Segoe UI Semibold", 11.5))
            elif idx < active_step:
                s["dot"].configure(fg_color=self.COLORS["success"], text_color="#FFFFFF", text="✓")
                s["lbl"].configure(text_color=self.COLORS["text_muted"], font=("Segoe UI", 11.5))
            else:
                s["dot"].configure(fg_color=self.COLORS["card"], text_color=self.COLORS["text_muted"], text=str(idx))
                s["lbl"].configure(text_color=self.COLORS["text_muted"], font=("Segoe UI", 11.5))

    def show_step(self, step_num: int):
        self.current_step = step_num
        self.update_sidebar_indicators(step_num)
        with _freeze_redraw(self):
            for w in self.content_frame.winfo_children():
                w.destroy()
            if step_num == 1:
                self.render_step_1_welcome()
            elif step_num == 2:
                self.render_step_2_terms()
            elif step_num == 3:
                self.render_step_3_components()
            elif step_num == 4:
                self.render_step_4_destination()
            elif step_num == 5:
                self.render_step_5_installing()
            elif step_num == 6:
                self.render_step_6_finished()
            _sync_installer_layout(self.content_frame)

    # --- STEP 1: WELCOME ---
    def render_step_1_welcome(self):
        ctk.CTkLabel(self.content_frame, text=self.t("welcome_title"), font=("Segoe UI Semibold", 21), text_color=self.COLORS["text_main"]).pack(anchor="w")
        ctk.CTkLabel(
            self.content_frame, text=self.t("welcome_desc"), font=("Segoe UI", 12),
            text_color=self.COLORS["text_muted"], wraplength=560, justify="left",
        ).pack(anchor="w", pady=(6, 18))

        card = ctk.CTkFrame(self.content_frame, fg_color=self.COLORS["card"], corner_radius=8, border_width=1, border_color=self.COLORS["border"])
        card.pack(fill="x", pady=(0, 16))

        badge_map = {
            "INSTALL": (self.t("badge_install"), self.COLORS["accent"]),
            "UPDATE": (self.t("badge_update"), self.COLORS["success"]),
            "DOWNGRADE": (self.t("badge_downgrade"), self.COLORS["warning"]),
            "REINSTALL": (self.t("badge_reinstall"), "#6366F1"),
        }
        b_txt, b_col = badge_map.get(self.mode, (self.t("badge_install"), self.COLORS["accent"]))
        hdr = ctk.CTkFrame(card, fg_color="transparent")
        hdr.pack(fill="x", padx=16, pady=(14, 10))
        b = ctk.CTkFrame(hdr, fg_color=b_col, corner_radius=4)
        b.pack(side="left")
        ctk.CTkLabel(b, text=b_txt, font=("Segoe UI Semibold", 10), text_color="#FFFFFF").pack(padx=9, pady=2)

        def _row(k_lbl, v_lbl, v_col):
            r = ctk.CTkFrame(card, fg_color="transparent")
            r.pack(fill="x", padx=16, pady=3)
            ctk.CTkLabel(r, text=k_lbl, font=("Segoe UI", 11), text_color=self.COLORS["text_muted"]).pack(side="left")
            ctk.CTkLabel(r, text=v_lbl, font=("Consolas", 11, "bold"), text_color=v_col).pack(side="right")

        old_val = self.old_version if self.old_version != "None" else self.t("info_none")
        _row(self.t("info_current"), old_val, self.COLORS["text_main"])
        _row(self.t("info_target"), self.new_version, self.COLORS["accent"])
        _row(self.t("info_edition"), EDITION_LABEL, self.COLORS["text_main"])
        _row(self.t("info_system"), _detect_os_summary(), self.COLORS["success"])
        ctk.CTkFrame(card, height=10, fg_color="transparent").pack()

        nav = ctk.CTkFrame(self.content_frame, fg_color="transparent")
        nav.pack(side="bottom", fill="x")
        ctk.CTkButton(
            nav, text=self.t("btn_next"), font=("Segoe UI Semibold", 12), height=38, width=140, corner_radius=6,
            fg_color=self.COLORS["accent"], hover_color=self.COLORS["accent_hover"],
            command=self._step1_next,
        ).pack(side="right")

    def _step1_next(self):
        self.audio.play_click()
        if self.mode == "DOWNGRADE":
            self.audio.play_error()
            if not messagebox.askyesno(self.t("badge_downgrade"), self.t("warn_downgrade").format(old=self.old_version, new=self.new_version)):
                return
        self.show_step(2)

    # --- STEP 2: HIGHLIGHTS & TERMS ---
    def render_step_2_terms(self):
        ctk.CTkLabel(self.content_frame, text=self.t("terms_title"), font=("Segoe UI Semibold", 19), text_color=self.COLORS["text_main"]).pack(anchor="w")
        ctk.CTkLabel(self.content_frame, text=self.t("terms_desc"), font=("Segoe UI", 11.5), text_color=self.COLORS["text_muted"]).pack(anchor="w", pady=(4, 12))

        txt = ctk.CTkTextbox(
            self.content_frame, font=("Segoe UI", 11.5), fg_color=self.COLORS["card"],
            text_color=self.COLORS["text_main"], border_width=1, border_color=self.COLORS["border"],
            corner_radius=6, wrap="word",
        )
        txt.pack(fill="both", expand=True, pady=(0, 12))
        txt.insert("1.0", TERMS_BY_LANG.get(self.lang, TERMS_BY_LANG["EN"]))
        txt.configure(state="disabled")

        self.lbl_terms_err = ctk.CTkLabel(self.content_frame, text="", font=("Segoe UI", 10.5, "bold"), text_color=self.COLORS["danger"])
        self.lbl_terms_err.pack(anchor="w")

        ctk.CTkCheckBox(
            self.content_frame, text=self.t("terms_accept"), variable=self.var_terms,
            font=("Segoe UI Semibold", 12), corner_radius=4,
            fg_color=self.COLORS["accent"], hover_color=self.COLORS["accent_hover"],
            command=lambda: (self.audio.play_click(), self.lbl_terms_err.configure(text="")),
        ).pack(anchor="w", pady=(2, 14))

        nav = ctk.CTkFrame(self.content_frame, fg_color="transparent")
        nav.pack(side="bottom", fill="x")
        ctk.CTkButton(
            nav, text=self.t("btn_back"), font=("Segoe UI", 12), height=36, width=110, corner_radius=6,
            fg_color=self.COLORS["card"], hover_color=self.COLORS["card_sub"],
            border_width=1, border_color=self.COLORS["border"],
            command=lambda: (self.audio.play_click(), self.show_step(1)),
        ).pack(side="left")
        ctk.CTkButton(
            nav, text=self.t("btn_next"), font=("Segoe UI Semibold", 12), height=36, width=140, corner_radius=6,
            fg_color=self.COLORS["accent"], hover_color=self.COLORS["accent_hover"],
            command=self._step2_next,
        ).pack(side="right")

    def _step2_next(self):
        if not self.var_terms.get():
            self.audio.play_error()
            self.lbl_terms_err.configure(text=self.t("terms_warn"))
            return
        self.audio.play_click()
        self.show_step(3)

    # --- STEP 3: COMPONENTS & SHORTCUTS ---
    def render_step_3_components(self):
        ctk.CTkLabel(self.content_frame, text=self.t("comp_title"), font=("Segoe UI Semibold", 19), text_color=self.COLORS["text_main"]).pack(anchor="w")
        ctk.CTkLabel(self.content_frame, text=self.t("comp_desc"), font=("Segoe UI", 11.5), text_color=self.COLORS["text_muted"]).pack(anchor="w", pady=(4, 12))

        scroll = ctk.CTkScrollableFrame(self.content_frame, fg_color="transparent")
        scroll.pack(fill="both", expand=True, pady=(0, 12))

        def _comp_card(title, desc, var, locked=False, available=True):
            c = ctk.CTkFrame(scroll, fg_color=self.COLORS["card"], corner_radius=6, border_width=1, border_color=self.COLORS["border"])
            c.pack(fill="x", pady=4)
            chk = ctk.CTkCheckBox(
                c, text=title, variable=var, font=("Segoe UI Semibold", 12),
                fg_color=self.COLORS["accent"], hover_color=self.COLORS["accent_hover"],
                state="disabled" if (locked or not available) else "normal",
                command=self.audio.play_click,
            )
            chk.pack(anchor="w", padx=14, pady=(10, 2))
            extra = "" if available else self.t("not_included")
            ctk.CTkLabel(c, text=desc + extra, font=("Segoe UI", 10.5), text_color=self.COLORS["text_muted"], wraplength=500, justify="left").pack(anchor="w", padx=42, pady=(0, 10))

        core_var = ctk.BooleanVar(value=True)
        _comp_card(self.t("comp_core"), self.t("comp_core_desc"), core_var, locked=True)
        _comp_card(self.t("comp_7z"), self.t("comp_7z_desc"), self.var_comp_7z, available=os.path.isdir(os.path.join(self.base_path, "tools")))
        _comp_card(self.t("comp_sounds"), self.t("comp_sounds_desc"), self.var_comp_sounds, available=os.path.isdir(os.path.join(self.base_path, "sounds")))
        _comp_card(self.t("comp_pcsx2"), self.t("comp_pcsx2_desc"), self.var_comp_pcsx2, available=os.path.isdir(os.path.join(self.base_path, "pcsx2")))

        sc_card = ctk.CTkFrame(scroll, fg_color=self.COLORS["card"], corner_radius=6, border_width=1, border_color=self.COLORS["border"])
        sc_card.pack(fill="x", pady=(8, 4))
        ctk.CTkCheckBox(sc_card, text=self.t("chk_desktop"), variable=self.var_desktop, font=("Segoe UI", 11.5), command=self.audio.play_click).pack(anchor="w", padx=14, pady=(10, 5))
        ctk.CTkCheckBox(sc_card, text=self.t("chk_start"), variable=self.var_startmenu, font=("Segoe UI", 11.5), command=self.audio.play_click).pack(anchor="w", padx=14, pady=(2, 10))

        nav = ctk.CTkFrame(self.content_frame, fg_color="transparent")
        nav.pack(side="bottom", fill="x")
        ctk.CTkButton(
            nav, text=self.t("btn_back"), font=("Segoe UI", 12), height=36, width=110, corner_radius=6,
            fg_color=self.COLORS["card"], hover_color=self.COLORS["card_sub"],
            border_width=1, border_color=self.COLORS["border"],
            command=lambda: (self.audio.play_click(), self.show_step(2)),
        ).pack(side="left")
        ctk.CTkButton(
            nav, text=self.t("btn_next"), font=("Segoe UI Semibold", 12), height=36, width=140, corner_radius=6,
            fg_color=self.COLORS["accent"], hover_color=self.COLORS["accent_hover"],
            command=lambda: (self.audio.play_click(), self.show_step(4)),
        ).pack(side="right")

    # --- STEP 4: DESTINATION, USERDATA & SUMMARY ---
    def render_step_4_destination(self):
        ctk.CTkLabel(self.content_frame, text=self.t("dest_title"), font=("Segoe UI Semibold", 19), text_color=self.COLORS["text_main"]).pack(anchor="w")
        ctk.CTkLabel(self.content_frame, text=self.t("dest_desc"), font=("Segoe UI", 11.5), text_color=self.COLORS["text_muted"]).pack(anchor="w", pady=(4, 12))

        card_dest = ctk.CTkFrame(self.content_frame, fg_color=self.COLORS["card"], corner_radius=8, border_width=1, border_color=self.COLORS["border"])
        card_dest.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(card_dest, text=self.t("dest_label"), font=("Segoe UI Semibold", 11), text_color=self.COLORS["text_main"]).pack(anchor="w", padx=16, pady=(12, 6))
        path_row = ctk.CTkFrame(card_dest, fg_color="transparent")
        path_row.pack(fill="x", padx=16, pady=(0, 10))
        self.ent_path = ctk.CTkEntry(
            path_row, textvariable=self.var_install_path, font=("Consolas", 11), height=34, corner_radius=6,
            fg_color=self.COLORS["bg_window"], border_color=self.COLORS["border"], text_color=self.COLORS["text_main"],
        )
        self.ent_path.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(
            path_row, text=self.t("browse"), font=("Segoe UI Semibold", 11), width=95, height=34, corner_radius=6,
            fg_color=self.COLORS["card_sub"], hover_color=self.COLORS["border"], command=self.on_browse_path,
        ).pack(side="right")

        req_mb = self.estimate_required_mb()
        free_mb = self.get_disk_free_mb(self.var_install_path.get())
        space_row = ctk.CTkFrame(card_dest, fg_color="transparent")
        space_row.pack(fill="x", padx=16, pady=(0, 12))
        ctk.CTkLabel(space_row, text=f"{self.t('space_req')} ~{req_mb} MB", font=("Consolas", 10.5), text_color=self.COLORS["text_muted"]).pack(side="left", padx=(0, 20))
        self.lbl_space_free = ctk.CTkLabel(
            space_row, text=f"{self.t('space_free')} {free_mb / 1024.0:.1f} GB",
            font=("Consolas", 10.5, "bold"),
            text_color=self.COLORS["success"] if free_mb > (req_mb + 100) else self.COLORS["danger"],
        )
        self.lbl_space_free.pack(side="left")

        card_data = ctk.CTkFrame(self.content_frame, fg_color=self.COLORS["card"], corner_radius=8, border_width=1, border_color=self.COLORS["border"])
        card_data.pack(fill="x", pady=(0, 10))
        ctk.CTkCheckBox(card_data, text=self.t("chk_keep_data"), variable=self.var_keep_data, font=("Segoe UI", 11.5), command=self.audio.play_click).pack(anchor="w", padx=16, pady=(12, 6))
        ctk.CTkCheckBox(card_data, text=self.t("chk_clean_patch"), variable=self.var_clean_patch, font=("Segoe UI", 11.5), command=self.audio.play_click).pack(anchor="w", padx=16, pady=(2, 12))

        comps = ["Core V1.11"]
        if self.var_comp_7z.get():
            comps.append("7-Zip")
        if self.var_comp_sounds.get():
            comps.append(self.t("comp_sounds_short"))
        if self.var_comp_pcsx2.get():
            comps.append("PCSX2")
        self._installed_components_summary = comps

        card_sum = ctk.CTkFrame(self.content_frame, fg_color=self.COLORS["card_sub"], corner_radius=6, border_width=1, border_color=self.COLORS["border"])
        card_sum.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(
            card_sum,
            text=f"{self.t('summary_box')}: {', '.join(comps)}  |  {self.t('shortcuts_lbl')}: Desktop={self.t('yes_word') if self.var_desktop.get() else self.t('no_word')}, Menu={self.t('yes_word') if self.var_startmenu.get() else self.t('no_word')}",
            font=("Consolas", 10), text_color=self.COLORS["text_main"], anchor="w", wraplength=540, justify="left",
        ).pack(fill="x", padx=14, pady=10)

        nav = ctk.CTkFrame(self.content_frame, fg_color="transparent")
        nav.pack(side="bottom", fill="x")
        ctk.CTkButton(
            nav, text=self.t("btn_back"), font=("Segoe UI", 12), height=36, width=110, corner_radius=6,
            fg_color=self.COLORS["card"], hover_color=self.COLORS["card_sub"],
            border_width=1, border_color=self.COLORS["border"],
            command=lambda: (self.audio.play_click(), self.show_step(3)),
        ).pack(side="left")

        btn_map = {
            "INSTALL": (self.t("btn_install"), self.COLORS["accent"]),
            "UPDATE": (self.t("btn_update"), self.COLORS["success"]),
            "DOWNGRADE": (self.t("btn_downgrade"), self.COLORS["warning"]),
            "REINSTALL": (self.t("btn_reinstall"), "#6366F1"),
        }
        act_txt, act_col = btn_map.get(self.mode, (self.t("btn_install"), self.COLORS["accent"]))
        ctk.CTkButton(
            nav, text=act_txt, font=("Segoe UI Semibold", 12), height=38, width=185, corner_radius=6,
            fg_color=act_col, hover_color=self.COLORS["accent_hover"],
            command=self.on_start_install_click,
        ).pack(side="right")

    def on_browse_path(self):
        self.audio.play_click()
        chosen = filedialog.askdirectory(initialdir=self.var_install_path.get(), title=self.t("select_folder"))
        if chosen:
            self.var_install_path.set(chosen)
            free_mb = self.get_disk_free_mb(chosen)
            req_mb = self.estimate_required_mb()
            self.lbl_space_free.configure(
                text=f"{self.t('space_free')} {free_mb / 1024.0:.1f} GB",
                text_color=self.COLORS["success"] if free_mb > (req_mb + 100) else self.COLORS["danger"],
            )

    def on_start_install_click(self):
        chosen_path = self.var_install_path.get().strip()
        if not chosen_path:
            self.audio.play_error()
            return
        norm_path = os.path.normpath(os.path.abspath(chosen_path))
        base_low = os.path.basename(norm_path).lower()
        looks_like_ps2m = (
            "ps2manager" in base_low
            or os.path.exists(os.path.join(norm_path, "PS2Manager.exe"))
            or os.path.exists(os.path.join(norm_path, "ps2manager.py"))
            or os.path.exists(os.path.join(norm_path, "DO NOT DELETE DATA.JSON.txt"))
        )
        if not looks_like_ps2m:
            norm_path = os.path.join(norm_path, "PS2Manager")
            self.var_install_path.set(norm_path)

        req_mb = self.estimate_required_mb()
        free_mb = self.get_disk_free_mb(norm_path)
        if free_mb < req_mb:
            self.audio.play_error()
            messagebox.showerror(self.t("err_title"), self.t("warn_space").format(req=req_mb, free=free_mb))
            return

        self.install_dir = norm_path
        self.target_exe = os.path.join(self.install_dir, "PS2Manager.exe")
        self.audio.play_action()
        self.show_step(5)

    # --- STEP 5: INSTALLING ---
    def render_step_5_installing(self):
        ctk.CTkLabel(self.content_frame, text=self.t("installing_title"), font=("Segoe UI Semibold", 19), text_color=self.COLORS["text_main"]).pack(anchor="w")
        ctk.CTkLabel(self.content_frame, text=self.t("installing_desc"), font=("Segoe UI", 11.5), text_color=self.COLORS["text_muted"]).pack(anchor="w", pady=(4, 14))

        prog_card = ctk.CTkFrame(self.content_frame, fg_color=self.COLORS["card"], corner_radius=8, border_width=1, border_color=self.COLORS["border"])
        prog_card.pack(fill="x", pady=(0, 12))

        top_row = ctk.CTkFrame(prog_card, fg_color="transparent")
        top_row.pack(fill="x", padx=16, pady=(14, 6))
        self.lbl_step_status = ctk.CTkLabel(top_row, text=self.t("status_ready"), font=("Segoe UI Semibold", 12), text_color=self.COLORS["text_main"])
        self.lbl_step_status.pack(side="left")
        self.lbl_percent = ctk.CTkLabel(top_row, text="0%", font=("Consolas", 14, "bold"), text_color=self.COLORS["accent"])
        self.lbl_percent.pack(side="right")

        self.progress_bar = ctk.CTkProgressBar(prog_card, height=8, corner_radius=4, fg_color=self.COLORS["bg_window"], progress_color=self.COLORS["accent"])
        self.progress_bar.pack(fill="x", padx=16, pady=(0, 10))
        self.progress_bar.set(0)

        self.lbl_byte_counter = ctk.CTkLabel(prog_card, text="", font=("Consolas", 10), text_color=self.COLORS["text_muted"])
        self.lbl_byte_counter.pack(anchor="w", padx=16, pady=(0, 10))

        ctk.CTkLabel(self.content_frame, text=self.t("op_log_lbl"), font=("Segoe UI Semibold", 11), text_color=self.COLORS["text_muted"]).pack(anchor="w", pady=(2, 4))
        self.txt_log = ctk.CTkTextbox(
            self.content_frame, font=("Consolas", 10), fg_color=self.COLORS["bg_window"],
            text_color=self.COLORS["text_muted"], border_width=1, border_color=self.COLORS["border"], corner_radius=6,
        )
        self.txt_log.pack(fill="both", expand=True)

        if "--test" not in sys.argv:
            threading.Thread(target=self.run_installation_thread, daemon=True).start()

    def update_install_progress(self, text: str, prog: float, byte_info: str = ""):
        ts = time.strftime("%H:%M:%S")

        def _apply():
            if not self.winfo_exists():
                return
            try:
                self.lbl_step_status.configure(text=text[:72])
                self.lbl_percent.configure(text=f"{int(min(max(prog, 0.0), 1.0) * 100)}%")
                self.progress_bar.set(min(max(prog, 0.0), 1.0))
                if byte_info:
                    self.lbl_byte_counter.configure(text=byte_info)
                self.txt_log.insert("end", f"[{ts}] {text}\n")
                self.txt_log.see("end")
            except Exception:
                pass

        self.after(0, _apply)

    @staticmethod
    def _force_remove_tree(path: str):
        def _on_rm_error(func, p, _exc_info):
            try:
                os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
                func(p)
            except Exception:
                pass

        for _ in range(4):
            if not os.path.exists(path):
                return
            try:
                if os.path.isdir(path) and not os.path.islink(path):
                    shutil.rmtree(path, onerror=_on_rm_error)
                else:
                    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
                    os.remove(path)
            except Exception:
                pass
            if not os.path.exists(path):
                return
            time.sleep(0.25)

    def _clean_install_dir_preserving_userdata(self) -> tuple[str | None, list[tuple[str, str]]]:
        preserved: list[tuple[str, str]] = []
        if not os.path.exists(self.install_dir):
            return None, preserved

        protected_root_files = {"data.json", "userdata.ps2mg", "config.json", "settings.json", "session_detailed.log"}
        protected_root_dirs = {"userdata", "user_data", "saves", "games", "isos", "downloads", "backups", "art", "cht"}
        protected_pcsx2_dirs = {"bios", "memcards", "sstates", "savestates", "inis", "cheats", "cheats_ws", "snaps", "textures", "covers", "cache"}
        staging_dir = os.path.normpath(self.install_dir) + f".__ps2m_userdata_tmp_{os.getpid()}"

        def _stage_item(rel_path: str):
            src = os.path.join(self.install_dir, rel_path)
            if not os.path.exists(src):
                return
            os.makedirs(staging_dir, exist_ok=True)
            dst = os.path.join(staging_dir, rel_path)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            try:
                shutil.move(src, dst)
                preserved.append((rel_path, dst))
            except Exception:
                try:
                    if os.path.isdir(src):
                        shutil.copytree(src, dst, dirs_exist_ok=True)
                    else:
                        shutil.copy2(src, dst)
                    preserved.append((rel_path, dst))
                except Exception:
                    pass

        if self.var_keep_data.get():
            try:
                for entry in os.listdir(self.install_dir):
                    low = entry.lower()
                    full = os.path.join(self.install_dir, entry)
                    if os.path.isdir(full) and low in protected_root_dirs:
                        _stage_item(entry)
                    elif os.path.isfile(full) and (low in protected_root_files or low.endswith(".ps2mg") or low.startswith("custom_bg.")):
                        _stage_item(entry)
            except Exception:
                pass
            pcsx2_dir = os.path.join(self.install_dir, "pcsx2")
            if os.path.isdir(pcsx2_dir):
                try:
                    for sub in os.listdir(pcsx2_dir):
                        if sub.lower() in protected_pcsx2_dirs:
                            _stage_item(os.path.join("pcsx2", sub))
                except Exception:
                    pass

        try:
            for entry in os.listdir(self.install_dir):
                self._force_remove_tree(os.path.join(self.install_dir, entry))
        except Exception:
            pass
        self._force_remove_tree(self.install_dir)
        time.sleep(0.2)
        return (staging_dir if preserved else None), preserved

    def _restore_preserved_userdata(self, staging_dir: str | None, preserved: list[tuple[str, str]]):
        if not staging_dir or not preserved:
            return
        for rel_path, staged_path in preserved:
            if not os.path.exists(staged_path):
                continue
            dst = os.path.join(self.install_dir, rel_path)
            try:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                if os.path.isdir(staged_path):
                    if os.path.exists(dst):
                        shutil.copytree(staged_path, dst, dirs_exist_ok=True)
                        self._force_remove_tree(staged_path)
                    else:
                        shutil.move(staged_path, dst)
                else:
                    shutil.move(staged_path, dst)
            except Exception:
                pass
        self._force_remove_tree(staging_dir)

    def _clear_stale_live_patch(self):
        app_data_dir = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PS2Manager")
        for sub in ("live_patch", "live_patch_backup"):
            lp = os.path.join(app_data_dir, sub)
            if os.path.isdir(lp):
                self._force_remove_tree(lp)

    def run_installation_thread(self):
        staging_dir = None
        preserved_items: list[tuple[str, str]] = []
        try:
            self.update_install_progress(self.t("status_closing"), 0.03)
            for proc_name in ("PS2Manager.exe", "pcsx2.exe", "pcsx2-qt.exe"):
                try:
                    subprocess.run(
                        ["taskkill", "/F", "/IM", proc_name],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                except Exception:
                    pass
            time.sleep(0.4)

            if os.path.exists(self.install_dir):
                self.update_install_progress(self.t("status_clean"), 0.06)
                staging_dir, preserved_items = self._clean_install_dir_preserving_userdata()
                if preserved_items:
                    self.update_install_progress(f"Dados preservados: {len(preserved_items)} item(ns)", 0.07)

            os.makedirs(self.install_dir, exist_ok=True)
            self.update_install_progress(self.t("status_calc"), 0.09)

            payload_items = self.get_selected_payload_items()
            valid_payloads = [it for it in payload_items if os.path.exists(os.path.join(self.base_path, it["name"]))]
            total_size = sum(self._path_size_bytes(os.path.join(self.base_path, it["name"])) for it in valid_payloads)
            if total_size <= 0:
                total_size = 1

            copied_size = 0
            total_mb = total_size / (1024 * 1024)
            for item in valid_payloads:
                src = os.path.join(self.base_path, item["name"])
                dst = os.path.join(self.install_dir, item["name"])
                if item["is_dir"]:
                    os.makedirs(dst, exist_ok=True)
                    for r, _, files in os.walk(src):
                        if "__pycache__" in r.split(os.sep):
                            continue
                        for fn in files:
                            if fn.lower() == "sys_test.py":
                                continue
                            sf = os.path.join(r, fn)
                            rel = os.path.relpath(r, src)
                            td = os.path.join(dst, rel)
                            os.makedirs(td, exist_ok=True)
                            df = os.path.join(td, fn)
                            with open(sf, "rb") as fs, open(df, "wb") as fd:
                                while True:
                                    buf = fs.read(1024 * 1024)
                                    if not buf:
                                        break
                                    fd.write(buf)
                                    copied_size += len(buf)
                            prog = 0.09 + (copied_size / float(total_size)) * 0.77
                            self.update_install_progress(
                                f"{self.t('status_extracting')}: {item['name']}/{fn}",
                                prog, f"{copied_size / (1024 * 1024):.1f} MB / {total_mb:.1f} MB",
                            )
                else:
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    with open(src, "rb") as fs, open(dst, "wb") as fd:
                        while True:
                            buf = fs.read(1024 * 1024)
                            if not buf:
                                break
                            fd.write(buf)
                            copied_size += len(buf)
                            prog = 0.09 + (copied_size / float(total_size)) * 0.77
                            self.update_install_progress(
                                f"{self.t('status_extracting')}: {item['name']}",
                                prog, f"{copied_size / (1024 * 1024):.1f} MB / {total_mb:.1f} MB",
                            )

            if preserved_items:
                self.update_install_progress(self.t("status_restore"), 0.88)
                self._restore_preserved_userdata(staging_dir, preserved_items)
                staging_dir = None
                preserved_items = []

            if self.var_clean_patch.get():
                self._clear_stale_live_patch()

            if self.var_keep_data.get():
                self.update_install_progress(self.t("status_appdata"), 0.90)
                self.patch_appdata_ps2mg()

            self.update_install_progress(self.t("status_shortcuts"), 0.94)
            icon_dst = os.path.join(self.install_dir, "icon.ico")
            icon_for_sc = icon_dst if os.path.exists(icon_dst) else self.target_exe
            if self.var_desktop.get():
                desktop = os.path.join(os.environ.get("PUBLIC", "C:\\Users\\Public"), "Desktop")
                if not os.path.exists(desktop):
                    desktop = os.path.join(os.environ.get("USERPROFILE", "C:\\"), "Desktop")
                create_shortcut(self.target_exe, os.path.join(desktop, "PS2Manager.lnk"), icon_for_sc)
            if self.var_startmenu.get():
                sm = os.path.join(
                    os.environ.get("ProgramData", "C:\\ProgramData"),
                    "Microsoft", "Windows", "Start Menu", "Programs", "PS2Manager",
                )
                os.makedirs(sm, exist_ok=True)
                create_shortcut(self.target_exe, os.path.join(sm, "PS2Manager.lnk"), icon_for_sc)

            self.update_install_progress(self.t("status_registry"), 0.97)
            register_uninstall(self.install_dir, self.new_version, icon_for_sc)
            time.sleep(0.3)

            self.update_install_progress(self.t("status_success"), 1.0)
            self.audio.play_success()
            time.sleep(0.4)
            self.after(0, lambda: self.show_step(6))
        except Exception as e:
            if staging_dir and preserved_items:
                try:
                    os.makedirs(self.install_dir, exist_ok=True)
                    self._restore_preserved_userdata(staging_dir, preserved_items)
                except Exception:
                    pass
            self.audio.play_error()
            self.update_install_progress(f"ERRO: {e}", 1.0)
            self.after(0, lambda err=str(e): messagebox.showerror(self.t("err_title"), err))

    def patch_appdata_ps2mg(self):
        app_data_dir = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PS2Manager")
        ps2mg_path = os.path.join(app_data_dir, "userdata.ps2mg")
        if not os.path.exists(ps2mg_path):
            return
        salt = b"ps2mg_master_key_2026_x!z"
        try:
            with zipfile.ZipFile(ps2mg_path, "r") as zf:
                json_data = zf.read("data.json")
            payload = json_data + self.new_version.encode("utf-8")
            checksum = hashlib.sha256(payload).hexdigest()
            signature = hashlib.sha256(payload + salt).hexdigest()
            temp_path = ps2mg_path + ".tmp"
            with zipfile.ZipFile(temp_path, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("data.json", json_data)
                zf.writestr("checksum.sha256", checksum)
                zf.writestr("signature.sig", signature)
                zf.writestr("version.txt", self.new_version)
            os.replace(temp_path, ps2mg_path)
        except Exception:
            pass

    # --- STEP 6: FINISHED ---
    def render_step_6_finished(self):
        card_done = ctk.CTkFrame(self.content_frame, fg_color=self.COLORS["card"], corner_radius=8, border_width=1, border_color=self.COLORS["border"])
        card_done.pack(fill="both", expand=True, pady=(6, 14))

        ctk.CTkLabel(
            card_done, text="OK", font=("Consolas", 20, "bold"), width=62, height=62,
            corner_radius=8, fg_color=self.COLORS["success"], text_color="#FFFFFF",
        ).pack(pady=(22, 12))

        ctk.CTkLabel(card_done, text=self.t("finish_title"), font=("Segoe UI Semibold", 20), text_color=self.COLORS["text_main"]).pack()
        ctk.CTkLabel(card_done, text=self.t("finish_desc"), font=("Segoe UI", 12), text_color=self.COLORS["text_muted"], wraplength=480, justify="center").pack(pady=(4, 14))

        summary_frm = ctk.CTkFrame(card_done, fg_color=self.COLORS["card_sub"], corner_radius=6)
        summary_frm.pack(fill="x", padx=24, pady=(0, 14))

        for k_lbl, v_lbl, v_col in (
            (self.t("finish_path"), self.install_dir, self.COLORS["text_main"]),
            (self.t("finish_ver"), f"{self.new_version} ({EDITION_LABEL})", self.COLORS["accent"]),
            (self.t("finish_comps"), ", ".join(self._installed_components_summary) or "Core V1.11", self.COLORS["success"]),
        ):
            r = ctk.CTkFrame(summary_frm, fg_color="transparent")
            r.pack(fill="x", padx=14, pady=4)
            ctk.CTkLabel(r, text=k_lbl, font=("Segoe UI", 10.5), text_color=self.COLORS["text_muted"]).pack(side="left")
            ctk.CTkLabel(r, text=v_lbl, font=("Consolas", 10.5, "bold"), text_color=v_col).pack(side="right")

        ctk.CTkCheckBox(
            card_done, text=self.t("chk_launch"), variable=self.var_launch,
            font=("Segoe UI Semibold", 12), corner_radius=4,
            fg_color=self.COLORS["accent"], hover_color=self.COLORS["accent_hover"],
            command=self.audio.play_click,
        ).pack(pady=(4, 10))

        nav = ctk.CTkFrame(self.content_frame, fg_color="transparent")
        nav.pack(side="bottom", fill="x")
        ctk.CTkButton(
            nav, text=self.t("btn_open_dir"), font=("Segoe UI", 11.5), height=38, width=175, corner_radius=6,
            fg_color=self.COLORS["card"], hover_color=self.COLORS["card_sub"],
            border_width=1, border_color=self.COLORS["border"],
            command=self._open_installed_dir,
        ).pack(side="left")
        ctk.CTkButton(
            nav, text=self.t("btn_finish"), font=("Segoe UI Semibold", 12), height=38, width=155, corner_radius=6,
            fg_color=self.COLORS["success"], hover_color="#059669",
            command=self.on_finish_click,
        ).pack(side="right")

    def _open_installed_dir(self):
        self.audio.play_click()
        try:
            if os.path.isdir(self.install_dir):
                os.startfile(self.install_dir)
        except Exception:
            pass

    def on_finish_click(self):
        self.audio.play_click()
        if self.var_launch.get() and os.path.exists(self.target_exe):
            try:
                subprocess.Popen([self.target_exe], cwd=self.install_dir)
            except Exception:
                pass
        self.destroy()


if __name__ == "__main__":
    app = InstallerApp()
    app.mainloop()
