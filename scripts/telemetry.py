from __future__ import annotations

import ctypes
import json
import os
import platform
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

try:
    import winreg
except Exception:
    winreg = None

try:
    import psutil
except Exception:
    psutil = None

from scripts.core_backend import (
    APP_VERSION, cfg, db, get_python_arch, get_system_arch, is_legacy_windows
)

FIREBASE_DB_URL = "https://ps2manager-dev-default-rtdb.firebaseio.com"


def _fmt_dt(ts: float | None = None) -> str:
    return time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(ts if ts is not None else time.time()))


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
        elif maj == 6 and min_ == 0:
            name = "Windows Vista"
        else:
            name = f"Windows {maj}.{min_}"
        return f"{name} (Build {bld})"
    except Exception:
        return f"Windows {platform.release()}"


def _detect_cpu_name() -> str:
    name = ""
    if winreg is not None:
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            ) as k:
                val, _ = winreg.QueryValueEx(k, "ProcessorNameString")
                name = str(val or "").strip()
        except Exception:
            pass
    if not name:
        name = (platform.processor() or "Unknown CPU").strip()
    name = " ".join(name.split())
    try:
        if psutil is not None:
            phys = psutil.cpu_count(logical=False) or 0
            logi = psutil.cpu_count(logical=True) or 0
            if phys and logi:
                return f"{name} ({phys}C/{logi}T)"
            if logi:
                return f"{name} ({logi}T)"
    except Exception:
        pass
    return name


def _detect_gpu_name() -> str:
    gpus = []
    if winreg is not None:
        base_key = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        for idx in range(8):
            sub = f"{base_key}\\{idx:04d}"
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub) as k:
                    desc, _ = winreg.QueryValueEx(k, "DriverDesc")
                    s = str(desc or "").strip()
                    if s and s not in gpus:
                        gpus.append(s)
            except Exception:
                continue
    if gpus:
        return " / ".join(gpus[:2])
    return "Unknown GPU"


def _detect_ram_str() -> str:
    try:
        if psutil is not None:
            gb = psutil.virtual_memory().total / (1024.0 ** 3)
            return f"{gb:.1f} GB"
    except Exception:
        pass
    return "Unknown"


def _detect_screen_res() -> str:
    if sys.platform == "win32":
        try:
            u32 = ctypes.windll.user32
            w = int(u32.GetSystemMetrics(0))
            h = int(u32.GetSystemMetrics(1))
            if w > 0 and h > 0:
                return f"{w}x{h}"
        except Exception:
            pass
    return "Unknown"


class TelemetryManager:
    """
    Lightweight, privacy-respecting Firebase Realtime Database telemetry client.
    Modes:
      - 'full'    : default; tabs accessed, time per tab, open duration, first open & hardware profile
      - 'minimal' : sub-option; ONLY tabs accessed, time per tab & time open in PS2Manager
      - 'off'     : completely disabled; zero requests sent
    Never collects IP addresses or geographic location.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._started = False
        self._stop_evt = threading.Event()
        self._session_start = time.monotonic()
        self._last_tick = self._session_start
        self._current_tab = "dash"
        self._tab_enter_ts = self._session_start
        self._hw_cache = None
        self._force_put_once = False
        self._ensure_identity()

    def _ensure_identity(self):
        changed = False
        if not cfg.data.get("telemetry_install_id"):
            cfg.data["telemetry_install_id"] = "pc_" + uuid.uuid4().hex[:14]
            changed = True
        if not cfg.data.get("telemetry_first_open"):
            now = time.time()
            cfg.data["telemetry_first_open"] = _fmt_dt(now)
            cfg.data["telemetry_first_open_ts"] = int(now * 1000)
            changed = True
        if cfg.data.get("telemetry_mode") not in ("full", "minimal", "off"):
            cfg.data["telemetry_mode"] = "full"
            changed = True
        if not isinstance(cfg.data.get("telemetry_tabs_time"), dict):
            cfg.data["telemetry_tabs_time"] = {}
            changed = True
        if not isinstance(cfg.data.get("telemetry_tabs_count"), dict):
            cfg.data["telemetry_tabs_count"] = {}
            changed = True
        if not isinstance(cfg.data.get("telemetry_total_open_sec"), (int, float)):
            cfg.data["telemetry_total_open_sec"] = 0
            changed = True
        cfg.data["telemetry_sessions"] = int(cfg.data.get("telemetry_sessions", 0) or 0) + 1
        changed = True
        if changed:
            cfg.save()

    def get_mode(self) -> str:
        m = str(cfg.data.get("telemetry_mode", "full") or "full").lower()
        return m if m in ("full", "minimal", "off") else "full"

    def set_mode(self, mode: str):
        if mode not in ("full", "minimal", "off"):
            return
        with self._lock:
            prev = self.get_mode()
            cfg.data["telemetry_mode"] = mode
            cfg.save()
            if mode == "minimal":
                # Overwrite node on next flush so previously collected hardware specs are stripped
                self._force_put_once = True
        if mode in ("full", "minimal"):
            threading.Thread(target=self.flush_now, kwargs={"online": True}, daemon=True).start()
        elif prev != "off":
            threading.Thread(target=self._mark_offline_quiet, daemon=True).start()

    def start(self):
        with self._lock:
            if self._started:
                return
            self._started = True
        threading.Thread(target=self._worker_loop, name="PS2Manager-Telemetry", daemon=True).start()

    def on_tab_change(self, tab_key: str):
        if not tab_key:
            return
        now = time.monotonic()
        with self._lock:
            self._accumulate_locked(now)
            self._current_tab = str(tab_key)
            self._tab_enter_ts = now
            counts = cfg.data.get("telemetry_tabs_count")
            if not isinstance(counts, dict):
                counts = {}
                cfg.data["telemetry_tabs_count"] = counts
            counts[tab_key] = int(counts.get(tab_key, 0) or 0) + 1

    def _accumulate_locked(self, now: float):
        dt_total = max(0.0, now - self._last_tick)
        if dt_total > 0.0:
            cfg.data["telemetry_total_open_sec"] = round(
                float(cfg.data.get("telemetry_total_open_sec", 0) or 0) + dt_total, 1
            )
            self._last_tick = now

        dt_tab = max(0.0, now - self._tab_enter_ts)
        if self._current_tab and dt_tab > 0.0:
            t_map = cfg.data.get("telemetry_tabs_time")
            if not isinstance(t_map, dict):
                t_map = {}
                cfg.data["telemetry_tabs_time"] = t_map
            cur_v = float(t_map.get(self._current_tab, 0) or 0)
            t_map[self._current_tab] = round(cur_v + dt_tab, 1)
            self._tab_enter_ts = now

    def _collect_hw_info(self) -> dict:
        if self._hw_cache is None:
            self._hw_cache = {
                "os_name": _detect_windows_name(),
                "os_arch": f"{get_system_arch()} (py:{get_python_arch()})",
                "cpu": _detect_cpu_name(),
                "ram": _detect_ram_str(),
                "gpu": _detect_gpu_name(),
                "screen_res": _detect_screen_res(),
                "is_legacy_win": bool(is_legacy_windows()),
            }
        hw = dict(self._hw_cache)
        hw["language"] = cfg.data.get("language", "PT_BR")
        hw["theme"] = cfg.data.get("theme", "Midnight Neon")
        hw["ps2_model"] = cfg.data.get("ps2_model", "SCPH-9000x")
        hw["ps2_type"] = cfg.data.get("ps2_type", "SLIM")
        hw["potato_mode"] = bool(cfg.data.get("laptop_mode", False))
        hw["library_count"] = len(getattr(db, "library", []) or [])
        return hw

    def _http_json(self, url: str, method: str = "GET", payload=None, headers: dict | None = None, timeout: float = 5.0):
        hdrs = {
            "User-Agent": f"PS2Manager/{APP_VERSION}",
            "Accept": "application/json",
        }
        data_bytes = None
        if payload is not None:
            data_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            hdrs["Content-Type"] = "application/json; charset=utf-8"
        if headers:
            hdrs.update(headers)
        req = urllib.request.Request(url, data=data_bytes, headers=hdrs, method=method)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            etag = resp.headers.get("ETag")
            parsed = json.loads(raw) if raw and raw.strip() else None
            return resp.status, parsed, etag

    def _ensure_user_number(self) -> int:
        existing = int(cfg.data.get("telemetry_user_num", 0) or 0)
        if existing > 0:
            return existing

        counter_url = f"{FIREBASE_DB_URL}/users/_counter.json"
        for _ in range(5):
            try:
                _, cur_val, etag = self._http_json(
                    counter_url, method="GET",
                    headers={"X-Firebase-ETag": "true"}, timeout=5.0
                )
                cur_num = int(cur_val) if isinstance(cur_val, (int, float)) else 0
                next_num = cur_num + 1
                put_hdrs = {"if-match": etag} if etag else {}
                try:
                    self._http_json(counter_url, method="PUT", payload=next_num, headers=put_hdrs, timeout=5.0)
                    with self._lock:
                        cfg.data["telemetry_user_num"] = next_num
                        cfg.save()
                    return next_num
                except urllib.error.HTTPError as he:
                    if he.code == 412:
                        # Another user incremented simultaneously; retry cleanly
                        time.sleep(0.15)
                        continue
                    # Fallback plain PUT if proxy rejects ETag header
                    self._http_json(counter_url, method="PUT", payload=next_num, timeout=5.0)
                    with self._lock:
                        cfg.data["telemetry_user_num"] = next_num
                        cfg.save()
                    return next_num
            except Exception:
                return 0
        return 0

    def _build_payload(self, online: bool) -> dict | None:
        mode = self.get_mode()
        if mode == "off":
            return None

        now_mono = time.monotonic()
        now_wall = time.time()
        with self._lock:
            self._accumulate_locked(now_mono)
            install_id = str(cfg.data.get("telemetry_install_id"))
            user_num = int(cfg.data.get("telemetry_user_num", 0) or 0)
            first_open = str(cfg.data.get("telemetry_first_open", _fmt_dt(now_wall)))
            first_open_ts = int(cfg.data.get("telemetry_first_open_ts", int(now_wall * 1000)) or int(now_wall * 1000))
            total_open_sec = int(round(float(cfg.data.get("telemetry_total_open_sec", 0) or 0)))
            session_open_sec = int(round(max(0.0, now_mono - self._session_start)))
            sessions_count = int(cfg.data.get("telemetry_sessions", 1) or 1)
            tabs_count = {str(k): int(v) for k, v in (cfg.data.get("telemetry_tabs_count") or {}).items()}
            tabs_time = {str(k): int(round(float(v))) for k, v in (cfg.data.get("telemetry_tabs_time") or {}).items()}
            cur_tab = self._current_tab
            cfg.save()

        base = {
            "install_id": install_id,
            "number": user_num,
            "platform": "pc",
            "app_version": APP_VERSION,
            "mode": mode,
            "online": bool(online),
            "first_open": first_open,
            "first_open_ts": first_open_ts,
            "last_seen": _fmt_dt(now_wall),
            "last_seen_ts": int(now_wall * 1000),
            "total_open_sec": total_open_sec,
            "session_open_sec": session_open_sec,
            "sessions_count": sessions_count,
            "current_tab": cur_tab,
            "tabs_count": tabs_count,
            "tabs_time": tabs_time,
        }

        if mode == "full":
            base["hardware"] = self._collect_hw_info()
        return base

    def flush_now(self, online: bool = True, timeout: float = 5.0):
        mode = self.get_mode()
        if mode == "off":
            return
        try:
            num = self._ensure_user_number()
            payload = self._build_payload(online=online)
            if not payload:
                return
            if num > 0:
                payload["number"] = num
            install_id = payload["install_id"]
            user_url = f"{FIREBASE_DB_URL}/users/{install_id}.json"
            with self._lock:
                use_put = self._force_put_once
                self._force_put_once = False
            method = "PUT" if (use_put or mode == "minimal") else "PATCH"
            self._http_json(user_url, method=method, payload=payload, timeout=timeout)
        except Exception:
            pass

    def _mark_offline_quiet(self):
        try:
            install_id = cfg.data.get("telemetry_install_id")
            if not install_id:
                return
            user_url = f"{FIREBASE_DB_URL}/users/{install_id}.json"
            self._http_json(user_url, method="PATCH", payload={"online": False}, timeout=2.0)
        except Exception:
            pass

    def shutdown(self):
        self._stop_evt.set()
        if self.get_mode() != "off":
            self.flush_now(online=False, timeout=1.8)
        else:
            with self._lock:
                self._accumulate_locked(time.monotonic())
                cfg.save()

    def _worker_loop(self):
        # Small initial delay so UI renders first without contention
        if self._stop_evt.wait(2.5):
            return
        if self.get_mode() != "off":
            self.flush_now(online=True, timeout=5.0)
        while not self._stop_evt.is_set():
            interval = 45.0 if cfg.is_potato() else 25.0
            if self._stop_evt.wait(interval):
                break
            if self.get_mode() != "off":
                self.flush_now(online=True, timeout=5.0)


telemetry = TelemetryManager()
