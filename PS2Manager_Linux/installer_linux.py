from __future__ import annotations

import os
import shutil
import customtkinter as ctk
from tkinter import filedialog, messagebox


TEXTS = {
    "EN": {
        "title": "PS2Manager V1.11 — Linux Installer",
        "sub": "Installs PS2Manager V1.11 natively and creates a .desktop application menu shortcut.",
        "dir": "Installation Directory:",
        "browse": "Browse...",
        "menu": "Create Application Menu entry (~/.local/share/applications/ps2manager.desktop)",
        "desk": "Create Desktop shortcut (~/Desktop/PS2Manager.desktop)",
        "ready": "Ready to install.",
        "btn": "Install PS2Manager V1.11",
        "copying": "Copying files...",
        "done": "Installed successfully at",
        "done_msg": "Installation completed at:",
        "err": "Error",
    },
    "PT_BR": {
        "title": "PS2Manager V1.11 — Instalador Linux",
        "sub": "Instala o PS2Manager V1.11 nativamente e cria atalho .desktop no menu de aplicativos.",
        "dir": "Diretório de Instalação:",
        "browse": "Procurar...",
        "menu": "Criar entrada no Menu de Aplicativos (~/.local/share/applications/ps2manager.desktop)",
        "desk": "Criar atalho na Área de Trabalho (~/Desktop/PS2Manager.desktop)",
        "ready": "Pronto para instalar.",
        "btn": "Instalar PS2Manager V1.11",
        "copying": "Copiando arquivos...",
        "done": "Instalado com sucesso em",
        "done_msg": "Instalação concluída em:",
        "err": "Erro",
    },
    "ES": {
        "title": "PS2Manager V1.11 — Instalador Linux",
        "sub": "Instala PS2Manager V1.11 de forma nativa y crea un acceso .desktop en el menú.",
        "dir": "Directorio de Instalación:",
        "browse": "Explorar...",
        "menu": "Crear entrada en el Menú (~/.local/share/applications/ps2manager.desktop)",
        "desk": "Crear acceso en el Escritorio (~/Desktop/PS2Manager.desktop)",
        "ready": "Listo para instalar.",
        "btn": "Instalar PS2Manager V1.11",
        "copying": "Copiando archivos...",
        "done": "Instalado correctamente en",
        "done_msg": "Instalación completada en:",
        "err": "Error",
    },
}


class LinuxInstallerApp(ctk.CTk):
    """Native Linux V1.11 GUI Installer (English default, installs into ~/.local/share/PS2Manager)."""

    def __init__(self):
        ctk.set_appearance_mode("dark")
        super().__init__()
        self.lang = "EN"
        self.geometry("700x490")
        self.resizable(False, False)
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        self.var_dir = ctk.StringVar(value=os.path.expanduser("~/.local/share/PS2Manager"))
        self.var_desktop = ctk.BooleanVar(value=True)
        self.var_menu = ctk.BooleanVar(value=True)
        self._build_ui()

    def t(self, k: str) -> str:
        return TEXTS.get(self.lang, TEXTS["EN"]).get(k, k)

    def _build_ui(self):
        for w in self.winfo_children():
            w.destroy()
        self.title(self.t("title"))

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=24, pady=(20, 4))
        ctk.CTkLabel(top, text=self.t("title"), font=("DejaVu Sans", 17, "bold")).pack(side="left")
        cmb = ctk.CTkComboBox(
            top, values=["English", "Português (BR)", "Español"], width=140, height=28,
            command=self._on_lang,
        )
        cmb.pack(side="right")
        cmb.set({"EN": "English", "PT_BR": "Português (BR)", "ES": "Español"}.get(self.lang, "English"))

        ctk.CTkLabel(self, text=self.t("sub"), font=("DejaVu Sans", 11), text_color="#9CA3AF").pack(anchor="w", padx=24, pady=(0, 14))

        card = ctk.CTkFrame(self, fg_color="#141821", border_width=1, border_color="#252D3D")
        card.pack(fill="both", expand=True, padx=24, pady=(0, 14))

        ctk.CTkLabel(card, text=self.t("dir"), font=("DejaVu Sans", 11, "bold")).pack(anchor="w", padx=16, pady=(14, 4))
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(0, 10))
        ctk.CTkEntry(row, textvariable=self.var_dir, height=34).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(row, text=self.t("browse"), width=95, height=34, command=self._browse).pack(side="left")

        ctk.CTkCheckBox(card, text=self.t("menu"), variable=self.var_menu).pack(anchor="w", padx=16, pady=6)
        ctk.CTkCheckBox(card, text=self.t("desk"), variable=self.var_desktop).pack(anchor="w", padx=16, pady=6)

        self.lbl_st = ctk.CTkLabel(card, text=self.t("ready"), font=("Monospace", 10), text_color="#60A5FA")
        self.lbl_st.pack(anchor="w", padx=16, pady=(16, 4))
        self.prog = ctk.CTkProgressBar(card)
        self.prog.pack(fill="x", padx=16, pady=(0, 14))
        self.prog.set(0)

        ctk.CTkButton(self, text=self.t("btn"), height=40, fg_color="#2563EB", text_color="#FFFFFF", command=self._install).pack(fill="x", padx=24, pady=(0, 20))

    def _on_lang(self, choice: str):
        self.lang = {"English": "EN", "Português (BR)": "PT_BR", "Español": "ES"}.get(choice, "EN")
        self._build_ui()

    def _browse(self):
        d = filedialog.askdirectory(initialdir=self.var_dir.get())
        if d:
            self.var_dir.set(d)

    def _install(self):
        dst = os.path.abspath(os.path.expanduser(self.var_dir.get().strip()))
        if not dst:
            return
        try:
            self.lbl_st.configure(text=self.t("copying"))
            self.prog.set(0.25)
            self.update_idletasks()
            os.makedirs(dst, exist_ok=True)
            same_dir = (os.path.abspath(self.base_dir) == dst)
            if not same_dir:
                for name in ("ps2manager.py", "version.txt", "icon.png", "run_linux.sh", "requirements_linux.txt", "README_LINUX.txt", "scripts", "sounds"):
                    s = os.path.join(self.base_dir, name)
                    d = os.path.join(dst, name)
                    if os.path.isdir(s):
                        shutil.copytree(s, d, dirs_exist_ok=True)
                    elif os.path.isfile(s):
                        shutil.copy2(s, d)
            run_sh = os.path.join(dst, "run_linux.sh")
            if os.path.isfile(run_sh):
                os.chmod(run_sh, 0o755)
            self.prog.set(0.75)

            desktop_entry = (
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=PS2Manager V1.11\n"
                "Comment=PlayStation 2 OPL, ISO/ZSO & Library Suite\n"
                f"Exec={run_sh}\n"
                f"Icon={os.path.join(dst, 'icon.png')}\n"
                "Terminal=false\n"
                "Categories=Game;Utility;\n"
            )
            if self.var_menu.get():
                apps = os.path.expanduser("~/.local/share/applications")
                os.makedirs(apps, exist_ok=True)
                with open(os.path.join(apps, "ps2manager.desktop"), "w", encoding="utf-8") as f:
                    f.write(desktop_entry)
            if self.var_desktop.get():
                desk = os.path.expanduser("~/Desktop")
                if os.path.isdir(desk):
                    dp = os.path.join(desk, "PS2Manager.desktop")
                    with open(dp, "w", encoding="utf-8") as f:
                        f.write(desktop_entry)
                    os.chmod(dp, 0o755)

            self.prog.set(1.0)
            self.lbl_st.configure(text=f"{self.t('done')} {dst}!")
            messagebox.showinfo("PS2Manager V1.11", f"{self.t('done_msg')}\n{dst}")
        except Exception as ex:
            messagebox.showerror(self.t("err"), str(ex))


if __name__ == "__main__":
    LinuxInstallerApp().mainloop()
