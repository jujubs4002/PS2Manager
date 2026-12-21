from __future__ import annotations

import platform
import struct
import sys

PLATFORM_ID = "win10_11_x64"
EDITION_NAME = "Windows 10 / 11 (64-bit)"
TARGET_OS = "windows"
TARGET_ARCH = "x64"
IS_32BIT = False
LEGACY_WIN_COMPAT = False

IO_CHUNK_SIZE = 8 * 1024 * 1024
USE_WIN10_DWM_EFFECTS = True
PREFER_BUNDLED_7Z = True
PREFER_PURE_PY_ISO_BROWSER = False
SNOW_PARTICLE_COUNT = 28
DEFAULT_PROGRAM_FILES_ENV = "ProgramFiles"


def runtime_arch_bits() -> int:
    return struct.calcsize("P") * 8


def is_runtime_windows_8() -> bool:
    if sys.platform != "win32":
        return False
    try:
        v = sys.getwindowsversion()
        return v.major == 6 and v.minor in (2, 3)
    except Exception:
        return False


def get_platform_summary() -> str:
    return (
        f"Edição: {EDITION_NAME} [{PLATFORM_ID}] | "
        f"Runtime: {platform.system()} {platform.release()} ({runtime_arch_bits()}-bit) | "
        f"Chunk I/O: {IO_CHUNK_SIZE // (1024 * 1024)} MB"
    )
