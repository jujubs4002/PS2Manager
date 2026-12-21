from __future__ import annotations

import os
import shutil
import customtkinter as ctk
from tkinter import filedialog, messagebox


TEXTS = {
    "EN": {
        "title": "PS2Manager V1.11 — macOS Installer",
        "sub": "Installs PS2Manager V1.11 natively for Apple Silicon and Intel macOS.",
        "dir": "Installation Folder:",
        "browse": "Browse...",
        "ready": "Ready to install.",
        "btn": "Install PS2Manager V1.11",
        "copying": "Copying files...",
        "done": "Installed successfully at",
        "done_msg": "Installation completed! Double-click PS2Manager.command inside:",
        "err": "Error",
    },
    "PT_BR": {
        "title": "PS2Manager V1.11 — Instalador macOS",
        "sub": "Instala o PS2Manager V1.11 nativamente para Apple Silicon e Intel macOS.",
        "dir": "Pasta de Instalação:",
        "browse": "Procurar...",
        "ready": "Pronto para instalar.",
        "btn": "Instalar PS2Manager V1.11",
        "copying": "Copiando arquivos...",
        "done": "Instalado com sucesso em",
        "done_msg": "Instalação concluída! Dê clique duplo em PS2Manager.command dentro de:",
        "err": "Erro",
    },
    "ES": {
        "title": "PS2Manager V1.11 — Instalador macOS",
        "sub": "Instala PS2Manager V1.11 nativamente para Apple Silicon e Intel macOS.",
        "dir": "Carpeta de Instalación:",
        "browse": "Explorar...",
        "ready": "Listo para instalar.",
        "btn": "Instalar PS2Manager V1.11",
        "copying": "Copiando archivos...",
        "done": "Instalado correctamente en",
        "done_msg": "¡Instalación completada! Haz doble clic en PS2Manager.command dentro de:",
        "err": "Error",
    },
}


class MacOSInstallerApp(ctk.CTk):
    """Native macOS V1.11 GUI Installer (English default, installs into ~/Applications/PS2Manager)."""

    def __init__(self):
        ctk.set_appearance_mode("dark")
        super().__init__()
        self.lang = "EN"
        self.geometry("700x450")
        self.resizable(False, False)
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        self.var_dir = ctk.StringVar(value=os.path.expanduser("~/Applications/PS2Manager"))
        self._build_ui()

    def t(self, k: str) -> str:
        return TEXTS.get(self.lang, TEXTS["EN"]).get(k, k)

    def _build_ui(self):
        for w in self.winfo_children():
            w.destroy()
        self.title(self.t("title"))

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=24, pady=(20, 4))
        ctk.CTkLabel(top, text=self.t("title"), font=("Helvetica Neue", 17, "bold")).pack(side="left")
        cmb = ctk.CTkComboBox(
            top, values=["English", "Português (BR)", "Español"], width=140, height=28,
            command=self._on_lang,
        )
        cmb.pack(side="right")
        cmb.set({"EN": "English", "PT_BR": "Português (BR)", "ES": "Español"}.get(self.lang, "English"))

        ctk.CTkLabel(self, text=self.t("sub"), font=("Helvetica Neue", 11), text_color="#9CA3AF").pack(anchor="w", padx=24, pady=(0, 14))

        card = ctk.CTkFrame(self, fg_color="#141821", border_width=1, border_color="#252D3D")
        card.pack(fill="both", expand=True, padx=24, pady=(0, 14))

        ctk.CTkLabel(card, text=self.t("dir"), font=("Helvetica Neue", 11, "bold")).pack(anchor="w", padx=16, pady=(16, 4))
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(0, 12))
        ctk.CTkEntry(row, textvariable=self.var_dir, height=34).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(row, text=self.t("browse"), width=95, height=34, command=self._browse).pack(side="left")

        self.lbl_st = ctk.CTkLabel(card, text=self.t("ready"), font=("Menlo", 10), text_color="#60A5FA")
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
            self.prog.set(0.3)
            self.update_idletasks()
            os.makedirs(dst, exist_ok=True)
            same_dir = (os.path.abspath(self.base_dir) == dst)
            if not same_dir:
                for name in ("ps2manager.py", "version.txt", "icon.png", "run_macos.sh", "PS2Manager.command", "requirements_macos.txt", "README_MACOS.txt", "scripts", "sounds"):
                    s = os.path.join(self.base_dir, name)
                    d = os.path.join(dst, name)
                    if os.path.isdir(s):
                        shutil.copytree(s, d, dirs_exist_ok=True)
                    elif os.path.isfile(s):
                        shutil.copy2(s, d)
            for script_n in ("run_macos.sh", "PS2Manager.command"):
                p = os.path.join(dst, script_n)
                if os.path.isfile(p):
                    os.chmod(p, 0o755)
            self.prog.set(1.0)
            self.lbl_st.configure(text=f"{self.t('done')} {dst}!")
            messagebox.showinfo("PS2Manager V1.11", f"{self.t('done_msg')}\n{dst}")
        except Exception as ex:
            messagebox.showerror(self.t("err"), str(ex))


if __name__ == "__main__":
    MacOSInstallerApp().mainloop()
