@echo off
title PS2Manager V1.11 - Windows 8 / 8.1 Legacy (32-bit x86) (Modo Codigo-Fonte)
cd /d "%~dp0"
python ps2manager.py
if errorlevel 1 pause
