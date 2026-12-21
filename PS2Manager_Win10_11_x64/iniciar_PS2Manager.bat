@echo off
title PS2Manager V1.11 - Windows 10 / 11 (64-bit) (Modo Codigo-Fonte)
cd /d "%~dp0"
python ps2manager.py
if errorlevel 1 pause
