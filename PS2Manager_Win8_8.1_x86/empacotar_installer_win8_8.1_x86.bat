@echo off
title Empacotador Instalador PS2Manager V1.11 - Windows 8 / 8.1 Legacy (32-bit x86)
color 0A
echo ================================================================
echo   EMPACOTANDO INSTALADOR V1.11 - Windows 8 / 8.1 Legacy (32-bit x86)
echo ================================================================
echo.

if not exist "PS2Manager.exe" (
    if exist "dist\PS2Manager.exe" (
        copy /Y "dist\PS2Manager.exe" "PS2Manager.exe" >nul
    ) else (
        echo [ERRO] Compile primeiro o PS2Manager.exe usando empacotar_win8_8.1_x86.bat!
        pause
        exit /b 1
    )
)

set "PYCMD=py -3-32"
%PYCMD% -c "import sys" >nul 2>&1 || set "PYCMD=py"

%PYCMD% -m PyInstaller ^
  --noconfirm ^
  --onefile ^
  --windowed ^
  --uac-admin ^
  --icon "icon.ico" ^
  --version-file "version_info.txt" ^
  --add-data "PS2Manager.exe;." ^
  --add-data "pcsx2;pcsx2" ^
  --add-data "sounds;sounds" ^
  --add-data "tools;tools" ^
  --add-data "scripts;scripts" ^
  --add-data "DO NOT DELETE DATA.JSON.txt;." ^
  --add-data "version.txt;." ^
  --add-data "icon.ico;." ^
  --copy-metadata customtkinter ^
  --hidden-import scripts.platform_profile ^
  --name "Installer_PS2Manager_Win8_8.1_x86" ^
  custom_installer.py

echo.
echo ================================================================
echo   INSTALADOR GERADO: dist\Installer_PS2Manager_Win8_8.1_x86.exe
echo ================================================================
pause
