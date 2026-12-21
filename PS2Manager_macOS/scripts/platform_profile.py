from __future__ import annotations

import platform
import struct

PLATFORM_ID = "macos"
EDITION_NAME = "macOS Nativo (Apple Silicon / Intel)"
TARGET_OS = "macos"
TARGET_ARCH = "universal"
IS_32BIT = False
LEGACY_WIN_COMPAT = False

IO_CHUNK_SIZE = 8 * 1024 * 1024
USE_WIN10_DWM_EFFECTS = False
PREFER_BUNDLED_7Z = False
PREFER_PURE_PY_ISO_BROWSER = True
SNOW_PARTICLE_COUNT = 22
DEFAULT_PROGRAM_FILES_ENV = "HOME"


def runtime_arch_bits() -> int:
    return struct.calcsize("P") * 8


def is_runtime_windows_8() -> bool:
    return False


def get_platform_summary() -> str:
    return (
        f"Edição: {EDITION_NAME} [{PLATFORM_ID}] | "
        f"Runtime: {platform.system()} {platform.release()} ({platform.machine()}, {runtime_arch_bits()}-bit) | "
        f"Chunk I/O: {IO_CHUNK_SIZE // (1024 * 1024)} MB"
    )
