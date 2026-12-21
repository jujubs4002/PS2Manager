from __future__ import annotations

import platform
import struct
import sys

PLATFORM_ID = "win8_8.1_x86"
EDITION_NAME = "Windows 8 / 8.1 Legacy (32-bit x86)"
TARGET_OS = "windows"
TARGET_ARCH = "x86"
IS_32BIT = True
LEGACY_WIN_COMPAT = True

IO_CHUNK_SIZE = 2 * 1024 * 1024
USE_WIN10_DWM_EFFECTS = False
PREFER_BUNDLED_7Z = True
PREFER_PURE_PY_ISO_BROWSER = True
SNOW_PARTICLE_COUNT = 18
DEFAULT_PROGRAM_FILES_ENV = "ProgramFiles(x86)"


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
