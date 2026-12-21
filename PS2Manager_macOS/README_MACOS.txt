PS2Manager V1.11 — Edição Nativa macOS
================================================================
Port nativo completo para macOS (Apple Silicon M1/M2/M3/M4 e Intel).
ZERO APIs do Windows! Utiliza nativamente:
  • Drives USB: diskutil list -plist external physical + /Volumes
  • Formatação FAT32/exFAT: diskutil eraseVolume MS-DOS / ExFAT
  • Pré-alocação contígua USB: fcntl F_PREALLOCATE + fsync
  • Extrator: 7zz/7z (Homebrew) ou /usr/bin/tar (bsdtar nativo do macOS) + hdiutil attach
  • DVD Burner: hdiutil burn
  • PCSX2: /Applications/PCSX2*.app e ~/Applications/PCSX2*.app
  • Som fallback: afplay nativo + pygame-ce
  • Dados do Usuário: ~/Library/Application Support/PS2Manager

INSTALAÇÃO DE DEPENDÊNCIAS (macOS com Homebrew):
  brew install python-tk p7zip
  pip3 install -r requirements_macos.txt

EXECUTAR SEM COMPILAR:
  chmod +x run_macos.sh
  ./run_macos.sh

GERAR APP BUNDLE (.app) APÓS TESTES:
  chmod +x build_macos.sh
  ./build_macos.sh
