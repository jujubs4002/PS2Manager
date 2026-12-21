from __future__ import annotations

import platform
import sys
import uuid

from scripts.core_backend import cfg

DATABASE_ENABLED = False


def _detect_windows_name() -> str:
    if sys.platform != "win32":
        return f"{platform.system()} {platform.release()}"
    try:
        v = sys.getwindowsversion()
        maj, min_, bld = v.major, v.minor, v.build
        if maj == 10:
            name = "Windows 11" if bld >= 22000 else "Windows 10"
        elif maj == 6 and min_ == 3:
            name = "Windows 8.1"
        elif maj == 6 and min_ == 2:
            name = "Windows 8"
        elif maj == 6 and min_ == 1:
            name = "Windows 7"
        else:
            name = f"Windows {maj}.{min_}"
        return f"{name} (Build {bld})"
    except Exception:
        return f"Windows {platform.release()}"


class TelemetryManager:
    """Offline no-op stub for open-source builds (no database or network telemetry)."""

    def __init__(self):
        self._started = False

    def ensure_identity(self):
        if not cfg.data.get("telemetry_install_id"):
            cfg.data["telemetry_install_id"] = "local_" + uuid.uuid4().hex[:12]

    def get_mode(self) -> str:
        return "off"

    def set_mode(self, mode: str, flush: bool = False):
        cfg.data["telemetry_mode"] = "off"
        cfg.save()

    def is_enabled(self) -> bool:
        return False

    def start(self):
        self._started = True

    def stop(self):
        self._started = False

    def shutdown(self):
        self._started = False

    def on_tab_change(self, tab_key: str):
        pass

    def on_feature(self, feat_key: str):
        pass

    def record_feature(self, feat_key: str):
        pass

    def trigger_patch_sync(self):
        pass

    def flush_now(self, online: bool = True, timeout: float = 5.0):
        pass

    def get_install_id(self) -> str:
        self.ensure_identity()
        return str(cfg.data.get("telemetry_install_id", "local"))


telemetry = TelemetryManager()
