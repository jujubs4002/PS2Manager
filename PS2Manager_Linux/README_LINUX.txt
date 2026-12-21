PS2Manager V1.11 — Edição Nativa Linux
================================================================
Port nativo completo para Linux (Ubuntu, Debian, Fedora, Arch, Mint, WSL2/WSLg).
ZERO APIs do Windows! Utiliza nativamente:
  • Drives USB: lsblk + psutil (/media, /run/media, /mnt)
  • Formatação FAT32/exFAT: pkexec + mkfs.vfat / mkfs.exfat + udisksctl
  • Desfragmentação USB: filefrag -v + posix_fallocate
  • Extrator: 7zz / 7z / bsdtar / tar / zipfile
  • DVD Burner: growisofs / xorriso / wodim
  • PCSX2: pcsx2-qt, pcsx2, AppImage ou Flatpak (net.pcsx2.PCSX2)
  • Dados do Usuário: ~/.config/PS2Manager

INSTALAÇÃO DE DEPENDÊNCIAS (Debian/Ubuntu/WSL2):
  sudo apt update
  sudo apt install -y python3 python3-pip python3-tk p7zip-full dosfstools exfatprogs e2fsprogs
  pip3 install -r requirements_linux.txt

EXECUTAR SEM COMPILAR:
  chmod +x run_linux.sh
  ./run_linux.sh

INSTALADOR GRÁFICO LINUX:
  python3 installer_linux.py
