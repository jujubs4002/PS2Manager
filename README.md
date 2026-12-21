# PS2Manager

### All-in-One PlayStation 2 Toolkit for Windows, Linux, macOS, and Android

**PS2Manager** is a PlayStation 2 utility suite developed in Python (desktop) and Kotlin (Android), designed to bring multiple management tools together in one place.

The project simplifies common tasks involving PlayStation 2 games, disc images, USB storage devices, Open PS2 Loader (OPL), PlayStation 1 compatibility, homebrew applications, and related tools.

Instead of downloading, configuring, and switching between several separate utilities, PS2Manager provides a centralized environment where these operations can be accessed through a single application.

**Current Desktop version:** V1.11  
**Current Android version:** 0.3 Beta  
**Platforms:** Windows 10/11 (64-bit & 32-bit), Windows 8/8.1 (64-bit & 32-bit), Linux, macOS, and Android  
**Languages:** Python (Desktop), Kotlin (Android)  
**Default UI language:** English (switchable between 6 languages)  
**Project status:** Active development

---

## Table of Contents

- [Overview](#overview)
- [Features](#features)
  - [ISO Management](#iso-management)
  - [ISO Download & Integrated Browser](#iso-download--integrated-browser)
  - [USB Manager](#usb-manager)
  - [USB Formatting and Migration](#usb-formatting-and-migration)
  - [ZSO Compression & Batch Converter](#zso-compression--batch-converter)
  - [ISO Modding and Patching](#iso-modding-and-patching)
  - [OPL Configuration Editor](#opl-configuration-editor)
  - [OPL Artwork Manager](#opl-artwork-manager)
  - [PlayStation 1 Tools](#playstation-1-tools)
  - [Memory Card Converter](#memory-card-converter)
  - [DVD Burning](#dvd-burning)
  - [Interface, Setup & Additional Utilities](#interface-setup--additional-utilities)
- [Version 1.11 (Desktop)](#version-111-desktop)
- [Android 0.3 Beta](#android-03-beta)
- [Development History](#development-history)
- [Compatibility & Editions](#compatibility--editions)
- [Getting Started](#getting-started)
- [Known Issues](#known-issues)
- [Development](#development)
- [Project Goals](#project-goals)
- [Contributing](#contributing)
- [License](#license)

---

## Overview

PS2Manager was created to make PlayStation 2 management easier and more accessible.

Working with PS2 games often involves multiple independent programs. Managing ISO files, preparing USB storage, editing OPL configurations, handling memory cards, converting PlayStation 1 games, and organizing artwork can require different applications and workflows.

PS2Manager brings many of these operations together.

The application is intended for:

- PlayStation 2 owners.
- Open PS2 Loader (OPL) users.
- Users managing PS2 games through USB storage.
- PlayStation 1 compatibility enthusiasts.
- Homebrew users.
- Users working with ISO, ZSO, BIN, CUE, VCD, and other disc image formats.
- Anyone who wants a centralized collection of PS2-related utilities.

PS2Manager is not intended to replace OPL, PCSX2, or other existing PlayStation 2 software. It is a complementary toolkit designed to make managing the files and configurations associated with these applications easier.

---

# Features

## ISO Management

PS2Manager includes tools for working with PlayStation 2 disc images:

- ISO and ZSO file management.
- Preparing game images for USB storage.
- Organizing files into OPL-compatible directories.
- Batch processing support for selected operations.
- ISO extraction, repacking, modding, and patching tools.

Some advanced ISO operations are still under development and may not behave as expected in every situation.

## ISO Download & Integrated Browser

The **Download ISOs** tab provides an embedded Chromium-based browser (`QtWebEngine` on desktop, `WebView` on Android) directly inside PS2Manager, restricted to supported ROM pages.

- Full integrated browsing with Back, Forward, Reload, and Home controls.
- **Multiple simultaneous downloads:** download several files at once, each with its own progress bar, stats, and individual cancel button (`✕`).
- Automatic unique filename handling so concurrent downloads never overwrite each other.

Users are responsible for ensuring that any downloaded game files are legally obtained.

## USB Manager

PS2Manager includes USB management functionality for users preparing storage devices for PlayStation 2 use, organizing games into OPL directories, inspecting drives, and managing contents.

## USB Formatting and Migration

Storage-related utilities include:

- USB formatting (FAT32 / exFAT).
- Drive cloning.
- Format and migration operations.
- Storage preparation for PS2-related workflows.

**Important:** Formatting and migration operations can erase existing files. Always verify the selected drive and its contents before performing these operations.

## ZSO Compression & Batch Converter

PS2Manager supports ISO ⇄ ZSO conversion with selectable compression modes:

- **Fast:** prioritizes conversion speed (larger output file).
- **Ultra:** prioritizes compression efficiency (smaller output file, takes longer).
- **Batch ISO ⇄ ZSO Converter (added in V1.11):** convert multiple games in one queue with an estimated space-savings preview before starting.

## ISO Modding and Patching

Introduced features include:

- Applying xdelta patches to ISO files.
- Removing region-lock restrictions.
- 16:9 widescreen and PAL-to-NTSC patching.
- Modifying game images directly through the application.

These features are still experimental and may contain bugs or compatibility issues. Not every game or patch is guaranteed to work.

## OPL Configuration Editor

Tools for working with Open PS2 Loader configuration files without manually editing text files:

- OPL CFG editing.
- Widescreen configuration.
- GSM configuration.
- Per-game settings management.

## OPL Artwork Manager

Artwork management with scraping functionality (Art Scraper 2.0):

- Automatic artwork retrieval.
- Game cover management.
- Artwork organization for OPL libraries.

## PlayStation 1 Tools

Utilities for PlayStation 1 compatibility on PlayStation 2:

- BIN/CUE handling.
- BIN/CUE to VCD conversion.
- Moving converted VCD files to the Downloads directory.

VCD conversion does not install POPStarter automatically. Users must configure their own compatible environment.

## Memory Card Converter

Memory card conversion workflows to transfer saves between physical consoles and emulators:

- PCSX2 to PSU/MAX.
- PSU/MAX to PCSX2.
- Real PlayStation 2 memory cards to PCSX2-compatible formats.
- Virtual memory card conversion.

Conversion results may depend on the source format and original memory card structure.

## DVD Burning

DVD burning support as part of the disc management tools, alongside the ISO-to-USB installation workflow. Hardware compatibility and burning results may vary.

## Interface, Setup & Additional Utilities

- **Universal English default:** starts in English regardless of OS locale, keyboard, or region, with live switching to 6 languages.
- **Streamlined 3-step Setup:** simple first-run configuration (Language → Console & Preferences → Ready).
- **Christmas Mode:** falling snow overlay enabled by default (can be turned off in Settings).
- **Beta Options & Optional Studio UI:** disabled by default in Settings, letting users test the redesigned interface and experimental options.
- **Debug Menu:** available in Settings for selective userdata reset, patch inspection/rollback, session logs, and system diagnostics.
- **Additional tools:** PCSX2 integration, OPL homebrew/ELF support, CD/DVD image handling, and archive extraction (`7z`, `.rar`, `.zip`).

---

# Version 1.11 (Desktop)

V1.11 is a major stability, usability, and multi-platform release.

### What's New

- **Restored Chromium "Download ISOs" browser + multiple simultaneous downloads:** desktop editions now bundle real `QtWebEngine` (`PySide6` on Windows 10/11 64-bit, `PyQt5` on 32-bit and Windows 8/8.1) with independent download rows, progress tracking, and per-file cancellation.
- **Batch ISO ⇄ ZSO converter** with estimated space savings before converting.
- **Multi-platform editions:** dedicated builds/ports for Windows 10/11 (64-bit & 32-bit), Windows 8/8.1 (64-bit & 32-bit), Linux, and macOS.
- **Christmas Mode** enabled by default (click-through falling snow, toggleable in Settings).
- **Beta Options menu & optional Studio interface** (disabled by default in Settings).
- **Debug menu** in Settings (selective userdata wipe, diagnostics, logs, patch rollback).
- **Refreshed 3-step Setup** and updated **6-step Windows Installer** (preserves AppData and PCSX2 data when upgrading).
- **English as the universal default language** across all editions and installers.
- **Removed `sys_test`** (no longer used).

### Fixes & Improvements

- Fixed CustomTkinter tab-switching clipping, lingering widgets from previous tabs, modal white flashes, and Light theme rendering issues.
- Upgraded local patch engine (V2) with directory creation, syntax validation before applying, and rollback support.
- General bug fixes and stability improvements across Windows, Linux, and macOS.

---

# Android 0.3 Beta

The Android companion app is versioned separately from desktop releases.

- Current version: **0.3 Beta**
- Streamlined 3-step Setup wizard.
- Multiple simultaneous downloads inside the **Download ISOs** WebView browser.
- Universal English default language.
- Christmas Mode and optional Beta UI settings.

---

# Development History

### Early Development
- Initial PS1 and PS2 disc image management, USB management, OPL utilities, PCSX2 workflows, and settings.

### Version 1.05
- Additional storage and management functionality.

### Version 1.06
- ZSO compression (`Fast` and `Ultra` modes), experimental ISO modding, xdelta patch support, region-lock removal, and bug fixes.

### Version 1.07
- ISO-to-USB installation, OPL CD/DVD folder organization, cover artwork handling, transfer speed (MB/s), ETA, batch queue, and DVD burning.

### Version 1.08
- Interface improvements, USB fragmentation/OPL black-screen optimization, OPL CFG editor (Widescreen & GSM), PS1 BIN/CUE to VCD conversion, 16:9 and PAL-to-NTSC patching, Art Scraper 2.0, and Memory Card conversion.

### Version 1.09
- Complete interface rebuild, ISO Download tab, and integrated mini browser.

### Version 1.11 (Desktop) / 0.3 Beta (Android)
- Multi-platform expansion (Windows 10/11 x64 & x86, Windows 8/8.1 x64 & x86, Linux, macOS).
- Restored Chromium `QtWebEngine` Download ISOs browser with multiple simultaneous downloads (Desktop & Android).
- Batch ISO ⇄ ZSO converter with space-savings estimator.
- Streamlined 3-step Setup, 6-step Windows installer, Christmas Mode, Debug menu, optional Beta Studio UI, English universal default, CustomTkinter rendering fixes, and Patch Engine V2.

---

# Compatibility & Editions

| Platform | Edition | Packaging |
| :--- | :--- | :--- |
| Windows 10 / 11 (64-bit) | `Win10_11_x64` | Standalone `.exe` + 6-step Installer `.exe` |
| Windows 10 / 11 (32-bit) | `Win10_11_x86` | Standalone `.exe` + 6-step Installer `.exe` |
| Windows 8 / 8.1 (64-bit) | `Win8_8.1_x64` | Standalone `.exe` + 6-step Installer `.exe` |
| Windows 8 / 8.1 (32-bit) | `Win8_8.1_x86` | Standalone `.exe` + 6-step Installer `.exe` |
| Linux (native, no Windows APIs) | `Linux` | `.tar.gz` and `.zip` (source + launcher scripts) |
| macOS (native, no Windows APIs) | `macOS` | `.zip` (source + `PS2Manager.command`) |
| Android | `0.3 Beta` | `.apk` (versioned separately from PC) |

Linux and macOS editions are distributed as source archives so users can install dependencies and launch them natively.

---

# Getting Started

### Windows
1. Download the executable or installer matching your Windows version and architecture (64-bit or 32-bit) from the GitHub Releases page.
2. Run the installer (or launch the standalone `.exe`).
3. Complete the short 3-step Setup wizard and pick a tool.

### Linux
1. Extract the `.tar.gz` or `.zip` package.
2. Install system packages (`python3`, `python3-tk`, `p7zip-full`, `dosfstools`, `exfatprogs`, `e2fsprogs`) and run `pip3 install -r requirements_linux.txt`.
3. Run `chmod +x run_linux.sh && ./run_linux.sh` (or `python3 installer_linux.py`).

### macOS
1. Extract the `.zip` package.
2. Install dependencies (`brew install python-tk p7zip` and `pip3 install -r requirements_macos.txt`).
3. Run `chmod +x run_macos.sh && ./run_macos.sh` (or open `PS2Manager.command`).

### Android
1. Install the `0.3 Beta` APK on your Android device.
2. Grant storage permissions when prompted.
3. Complete the 3-step Setup wizard.

---

# Known Issues

PS2Manager is still actively developed. Some features may contain bugs or unexpected behavior:

- Some features (especially ISO modding/patching) are still experimental.
- Certain ISO or save-card conversions may have compatibility limitations depending on the source file.
- Linux and macOS editions rely on native system tools and may behave differently across distributions/OS versions.
- Hardware-dependent operations (USB formatting, DVD burning) can vary across systems.

Bug reports and user feedback are welcome to help improve future releases.

---

# Development

- **Desktop:** Python, CustomTkinter, Pillow, psutil, lz4, pycdlib, pygame/pygame-ce, BeautifulSoup4, `QtWebEngine` (`PySide6` / `PyQt5`).
- **Android:** Kotlin (Android SDK).
- **Open-source copy note:** Any private remote database/telemetry integration is removed from the open-source distribution.

Development focuses on stability, bug fixes, UI polish, format compatibility, and multi-platform support.

---

# Project Goals

The long-term goal of PS2Manager is to provide a practical collection of PlayStation 2 utilities in one place—reducing the need to juggle separate tools for everyday game, storage, configuration, and artwork management.

---

# Contributing

Feedback, bug reports, and suggestions are welcome.

If you encounter an issue:

1. Make sure you are using the latest available version.
2. Mention your platform/edition and architecture.
3. Describe what you were trying to do and what happened.
4. Include any relevant error messages and steps to reproduce.

---

# License

Please refer to the repository's LICENSE file for licensing information.

---

*PS2Manager — A collection of tools for the PlayStation 2 community.*
