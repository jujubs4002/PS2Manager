#!/usr/bin/env bash
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"
echo "=========================================================="
echo "  EMPACOTANDO PS2MANAGER V1.11 - macOS (.app)"
echo "=========================================================="
python3 -m PyInstaller \
  --noconfirm \
  --windowed \
  --add-data "icon.png:." \
  --add-data "version.txt:." \
  --add-data "sounds:sounds" \
  --add-data "scripts:scripts" \
  --copy-metadata customtkinter \
  --hidden-import pygame \
  --hidden-import customtkinter \
  --hidden-import psutil \
  --hidden-import PIL \
  --hidden-import PIL.Image \
  --hidden-import PIL.ImageDraw \
  --hidden-import PIL.ImageFont \
  --hidden-import PIL.ImageFilter \
  --hidden-import PIL.ImageTk \
  --hidden-import PIL.ImageEnhance \
  --hidden-import PIL._tkinter_finder \
  --hidden-import requests \
  --hidden-import lz4 \
  --hidden-import lz4.block \
  --hidden-import pycdlib \
  --hidden-import scripts.platform_os \
  --hidden-import scripts.platform_profile \
  --hidden-import scripts.christmas_snow \
  --hidden-import scripts.ui_debug_menu \
  --hidden-import scripts.ui_beta_menu \
  --hidden-import scripts.ui_studio_beta \
  --hidden-import scripts.ui_studio_pages \
  --osx-bundle-identifier "com.jujubs4002.ps2manager" \
  --name "PS2Manager" ps2manager.py
echo "CONCLUIDO: dist/PS2Manager.app"
