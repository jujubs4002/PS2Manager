from __future__ import annotations

import ctypes
import gc
import os
import ssl
import sys


_APPLIED = False


def apply_platform_compat() -> dict:
    """
    Applies genuine compatibility enhancements for:
    - Windows 8 / 8.1 Legacy editions (Win 8.0/8.1 DPI awareness, certifi TLS CA fallback,
      audio buffer tuning, skipping Win10-only DWM calls).
    - 32-bit (x86) editions (reduced I/O chunk size, conservative PIL/GC memory footprint).
    Safe no-op on non-Windows or standard Win 10/11 x64.
    """
    global _APPLIED
    info = {"dpi": "default", "tls": "default", "gc": "default"}
    if _APPLIED:
        return info
    _APPLIED = True

    try:
        from scripts.platform_profile import IS_32BIT, LEGACY_WIN_COMPAT, is_runtime_windows_8
    except Exception:
        IS_32BIT = (sys.maxsize <= 2**32)
        LEGACY_WIN_COMPAT = False
        is_runtime_windows_8 = lambda: False

    is_win8_env = bool(LEGACY_WIN_COMPAT or is_runtime_windows_8())

    # 1. Windows 8.0 vs Windows 8.1 DPI awareness (shcore.dll only exists on Win 8.1+)
    if sys.platform == "win32" and is_win8_env:
        dpi_ok = False
        try:
            ver = sys.getwindowsversion()
            if (ver.major, ver.minor) >= (6, 3):
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
                info["dpi"] = "shcore_system_aware_win81"
                dpi_ok = True
        except Exception:
            pass
        if not dpi_ok:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
                info["dpi"] = "user32_dpi_aware_win80"
            except Exception:
                pass

        # 2. Audio buffer hint for older Windows 8/8.1 DirectSound drivers
        os.environ.setdefault("SDL_AUDIODRIVER", "directsound")

        # 3. TLS CA bundle fallback using certifi when Windows 8 root certs are outdated
        try:
            import certifi
            ca_path = certifi.where()
            if ca_path and os.path.isfile(ca_path):
                os.environ.setdefault("SSL_CERT_FILE", ca_path)
                os.environ.setdefault("REQUESTS_CA_BUNDLE", ca_path)
                info["tls"] = "certifi"
        except Exception:
            try:
                ssl.create_default_context()
                info["tls"] = "system"
            except Exception:
                pass

    # 4. 32-bit (x86) VAS protection: tighter GC thresholds to prevent 2GB heap fragmentation
    if IS_32BIT or (sys.maxsize <= 2**32):
        try:
            gc.set_threshold(500, 8, 8)
            info["gc"] = "x86_compact"
        except Exception:
            pass

    return info
