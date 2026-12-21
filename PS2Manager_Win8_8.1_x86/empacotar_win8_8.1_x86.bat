@echo off
title Empacotador PS2Manager V1.11 - Windows 8 / 8.1 Legacy (32-bit x86)
color 0B
echo ================================================================
echo   EMPACOTANDO PS2MANAGER V1.11 - Windows 8 / 8.1 Legacy (32-bit x86)
echo ================================================================
echo.

set "PYCMD=py -3-32"
%PYCMD% -c "import struct, sys; b=struct.calcsize('P')*8; print('Python:', sys.version.split()[0], str(b)+'-bit'); sys.exit(0 if b==32 else 2)" >nul 2>&1
if errorlevel 1 (
    echo [AVISO] 'py -3-32' nao encontrado ou nao e 32-bit.
    echo Tentando 'py' padrao...
    set "PYCMD=py"
    py -c "import struct, sys; b=struct.calcsize('P')*8; print('Python atual:', sys.version.split()[0], str(b)+'-bit'); sys.exit(0 if b==32 else 2)"
    if errorlevel 2 (
        echo.
        echo [ERRO] Esta edicao exige Python 32-bit para gerar o executavel x86!
        echo Instale o Python 32-bit (ex: Python 3.8 32-bit para Win 8/8.1 ou 3.12+ 32-bit para Win 10/11).
        pause
        exit /b 1
    )
)

%PYCMD% -m PyInstaller ^
  --noconfirm ^
  --onefile ^
  --windowed ^
  --icon "icon.ico" ^
  --version-file "version_info.txt" ^
  --add-data "icon.ico;." ^
  --add-data "version.txt;." ^
  --add-data "sounds;sounds" ^
  --add-data "scripts;scripts" ^
  --add-data "tools;tools" ^
  --copy-metadata customtkinter ^
  --hidden-import pygame ^
  --hidden-import customtkinter ^
  --hidden-import psutil ^
  --hidden-import PIL ^
  --hidden-import PIL.Image ^
  --hidden-import PIL.ImageDraw ^
  --hidden-import PIL.ImageFont ^
  --hidden-import PIL.ImageFilter ^
  --hidden-import PIL.ImageTk ^
  --hidden-import PIL.ImageEnhance ^
  --hidden-import PIL._tkinter_finder ^
  --hidden-import requests ^
  --hidden-import lz4 ^
  --hidden-import lz4.block ^
  --hidden-import pycdlib ^
  --hidden-import scripts.core_backend ^
  --hidden-import scripts.patch_ops ^
  --hidden-import scripts.tool_workers ^
  --hidden-import scripts.v108_workers ^
  --hidden-import scripts.ui_pages ^
  --hidden-import scripts.ui_modals ^
  --hidden-import scripts.ui_v4_shell ^
  --hidden-import scripts.ui_beta_menu ^
  --hidden-import scripts.ui_studio_beta ^
  --hidden-import scripts.ui_studio_pages ^
  --hidden-import scripts.ui_debug_menu ^
  --hidden-import scripts.christmas_snow ^
  --hidden-import scripts.platform_profile ^
  --hidden-import scripts.win8_compat ^
  --hidden-import scripts.telemetry ^
  --hidden-import scripts.iso_browser ^
  --hidden-import scripts.web_host ^
  --hidden-import scripts.remote_control ^
  --name "PS2Manager" ps2manager.py

echo.
echo ================================================================
echo   CONCLUIDO! dist\PS2Manager.exe (Windows 8 / 8.1 Legacy (32-bit x86))
echo ================================================================
pause
