from __future__ import annotations

import ast
import base64
import ctypes
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import uuid
import zipfile
import tkinter as tk
import customtkinter as ctk

from scripts.core_backend import (
    APP_BUILTIN_PATCH_LEVEL, APP_DATA_DIR, APP_VERSION, BASE_DIR, LIVE_PATCH_DIR, cfg, format_size,
    is_normal_operational_error, is_stale_tk_error, prepare_modal_window, reveal_modal_window,
    safe_widget_call, sound_fx, sys_logger, t
)
from scripts.patch_ops import (
    execute_patch_operations,
    patch_clear_folder,
    patch_copy_file,
    patch_copy_folder,
    patch_create_file,
    patch_create_folder,
    patch_delete_file,
    patch_delete_folder,
    patch_move,
    run_pending_preboot_stage,
    stage_preboot_operations,
)
from scripts.telemetry import _detect_windows_name, telemetry
from scripts.ui_pages import NotificationPopup, apply_window_icon

PATCH_CACHE_DIR = os.path.join(APP_DATA_DIR, "patches")

# Session-only declined patch IDs (intentionally NOT saved to disk so prompt returns on every relaunch)
_SESSION_DECLINED_PATCH_IDS: set[int] = set()
_SESSION_DECLINED_LOCK = threading.Lock()

# Single-flight lock to prevent duplicate simultaneous patch downloads corrupting .part files
_PATCH_DL_LOCK = threading.Lock()
_PATCH_DL_ACTIVE = False

# Live server-side pending patch tracker (persists even if declined for session so UI & admin panel stay accurate)
_PENDING_PATCH_LOCK = threading.Lock()
_LATEST_PENDING_PATCH_META: dict | None = None


def _update_pending_patch_tracker(pending_meta: dict | None, notify_telemetry: bool = False):
    global _LATEST_PENDING_PATCH_META
    new_pv = int(pending_meta.get("patch_version", 0) or 0) if isinstance(pending_meta, dict) else 0
    new_pid = int(pending_meta.get("id", 0) or 0) if isinstance(pending_meta, dict) else 0
    changed = False
    with _PENDING_PATCH_LOCK:
        prev_pv = int(cfg.data.get("last_pending_patch_version", 0) or 0)
        prev_pid = int(cfg.data.get("last_pending_patch_id", 0) or 0)
        _LATEST_PENDING_PATCH_META = dict(pending_meta) if isinstance(pending_meta, dict) else None
        if prev_pv != new_pv or prev_pid != new_pid:
            cfg.data["last_pending_patch_version"] = new_pv
            cfg.data["last_pending_patch_id"] = new_pid
            cfg.save()
            changed = True
    if changed and notify_telemetry:
        try:
            telemetry.trigger_patch_sync()
        except Exception:
            pass


def get_downloaded_patch_versions(ver_key: str = "") -> list[int]:
    vk = ver_key or version_to_key(APP_VERSION)
    found: set[int] = set()
    try:
        dl_map = cfg.data.get("downloaded_patch_versions")
        if isinstance(dl_map, dict):
            for cand in ([vk] + candidate_version_keys(APP_VERSION)):
                arr = dl_map.get(cand)
                if isinstance(arr, list):
                    for x in arr:
                        if isinstance(x, (int, float)) or (isinstance(x, str) and x.isdigit()):
                            iv = int(x)
                            if iv > 0:
                                found.add(iv)
    except Exception:
        pass
    try:
        cur_pv = get_installed_patch_version(vk)
        if cur_pv > 0:
            found.add(cur_pv)
        last_dl = int(cfg.data.get("last_downloaded_patch_version", 0) or 0)
        if last_dl > 0:
            found.add(last_dl)
    except Exception:
        pass
    return sorted(found)


def get_patch_status_summary() -> dict:
    vk = version_to_key(APP_VERSION)
    cur_pv = get_installed_patch_version(vk)
    downloaded = get_downloaded_patch_versions(vk)
    last_dl = max(downloaded) if downloaded else int(cfg.data.get("last_downloaded_patch_version", 0) or 0)
    with _PENDING_PATCH_LOCK:
        pm = dict(_LATEST_PENDING_PATCH_META) if isinstance(_LATEST_PENDING_PATCH_META, dict) else None
    if pm and is_patch_already_installed(pm, vk):
        pm = None
    pend_pv = int(pm.get("patch_version", 0) or 0) if pm else int(cfg.data.get("last_pending_patch_version", 0) or 0)
    pend_id = int(pm.get("id", 0) or 0) if pm else int(cfg.data.get("last_pending_patch_id", 0) or 0)
    if pend_pv > 0 and cur_pv >= pend_pv:
        pend_pv = 0
        pend_id = 0
        pm = None
    return {
        "current": cur_pv,
        "downloaded": downloaded,
        "last_downloaded": last_dl,
        "pending": pend_pv,
        "pending_id": pend_id,
        "pending_meta": pm,
    }


def _record_patch_downloaded(patch_meta: dict, manifest_pv: int = 0):
    vk = version_to_key(APP_VERSION)
    pid = int(patch_meta.get("id", 0) or 0)
    pv = max(int(patch_meta.get("patch_version", 0) or 0), int(manifest_pv or 0))
    dl_map = cfg.data.get("downloaded_patch_versions")
    if not isinstance(dl_map, dict):
        dl_map = {}
    cur_list = [int(x) for x in (dl_map.get(vk) or []) if isinstance(x, (int, float)) or str(x).isdigit()]
    if pv > 0 and pv not in cur_list:
        cur_list.append(pv)
    cur_list = sorted({x for x in cur_list if x > 0})
    dl_map[vk] = cur_list
    cfg.data["downloaded_patch_versions"] = dl_map
    if pv > 0:
        cfg.data["last_downloaded_patch_version"] = pv

    hist = cfg.data.get("patch_download_history")
    if not isinstance(hist, list):
        hist = []
    hist.insert(0, {
        "patch_id": pid,
        "patch_version": pv,
        "filename": str(patch_meta.get("filename", "") or ""),
        "app_version": APP_VERSION,
        "downloaded_at": time.strftime("%d/%m/%Y %H:%M:%S", time.localtime()),
        "applied": False,
    })
    cfg.data["patch_download_history"] = hist[:25]
    cfg.save()
    try:
        telemetry.trigger_patch_sync()
    except Exception:
        pass


def mark_patch_declined_for_session(patch_id: int):
    with _SESSION_DECLINED_LOCK:
        _SESSION_DECLINED_PATCH_IDS.add(int(patch_id))


def is_patch_declined_for_session(patch_id: int) -> bool:
    with _SESSION_DECLINED_LOCK:
        return int(patch_id) in _SESSION_DECLINED_PATCH_IDS


def candidate_version_keys(ver: str = APP_VERSION) -> list[str]:
    full = version_to_key(ver)
    norm = normalize_version(ver)
    m = re.match(r"^(\d+(?:\.\d+)*)", norm)
    base_num = version_to_key(m.group(1)) if m else ""
    out: list[str] = []
    for k in (full, base_num):
        if k and k not in out:
            out.append(k)
    return out

ALL_TAB_KEYS = (
    "dash", "games", "iso_dl", "install", "archive_install", "usb", "opl_cfg", "art", "mc",
    "test", "iso", "patcher", "pops", "burn", "rip_disc", "disk_ops",
    "cheats", "apps", "apa", "settings"
)


def normalize_version(ver: str) -> str:
    return str(ver or "").strip().lower().lstrip("v")


def version_to_key(ver: str) -> str:
    norm = normalize_version(ver)
    if not norm:
        return ""
    return re.sub(r"[^a-z0-9_-]", "_", norm)


def _apply_sse_put(root: dict, path: str, data) -> dict:
    parts = [p for p in str(path or "/").split("/") if p]
    if not parts:
        return data if isinstance(data, dict) else {}
    cur = root
    for seg in parts[:-1]:
        nxt = cur.get(seg)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[seg] = nxt
        cur = nxt
    leaf = parts[-1]
    if data is None:
        cur.pop(leaf, None)
    else:
        cur[leaf] = data
    return root


def _apply_sse_patch(root: dict, path: str, data) -> dict:
    if not isinstance(data, dict):
        return root
    parts = [p for p in str(path or "/").split("/") if p]
    cur = root
    for seg in parts:
        nxt = cur.get(seg)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[seg] = nxt
        cur = nxt
    for k, v in data.items():
        if v is None:
            cur.pop(k, None)
        else:
            cur[k] = v
    return root


def _notice_matches_pc(obj: dict | None) -> bool:
    if not isinstance(obj, dict):
        return False
    plat = str(obj.get("p", obj.get("platform", "")) or "").strip().lower()
    return plat in ("", "all", "both", "pc", "windows")


def _extract_valid_notice(obj: dict | None, scope_tag: str) -> dict | None:
    if not isinstance(obj, dict):
        return None
    if not _notice_matches_pc(obj):
        return None
    try:
        nid = int(obj.get("id", 0) or 0)
    except Exception:
        return None
    if nid <= 0:
        return None
    kind = str(obj.get("k", "") or "").strip().lower()
    if kind not in ("new", "update", "warn", "warnuu"):
        return None
    plat = str(obj.get("p", obj.get("platform", "all")) or "all").strip().lower()
    if kind == "update":
        ver = str(obj.get("v", "") or "").strip()[:40]
        if not ver:
            return None
        if normalize_version(ver) == normalize_version(APP_VERSION):
            return None
        return {"id": nid, "k": "update", "m": "", "v": ver, "p": plat, "_scope": scope_tag}
    msg = str(obj.get("m", "") or "").strip()[:1200]
    if not msg:
        return None
    return {"id": nid, "k": kind, "m": msg, "v": "", "p": plat, "_scope": scope_tag}


def _extract_valid_patch(obj: dict | None) -> dict | None:
    if not isinstance(obj, dict):
        return None
    plat = str(obj.get("p", obj.get("platform", "")) or "").strip().lower()
    if plat and plat not in ("all", "both", "universal", "pc", "windows"):
        return None
    try:
        pid = int(obj.get("id", 0) or 0)
    except Exception:
        return None
    if pid <= 0:
        return None
    chunks = int(obj.get("chunks", 0) or 0)
    chunk_base = str(obj.get("chunk_base", "") or "").strip().strip("/")
    direct_url = str(obj.get("url", "") or "").strip()
    if not ((chunks > 0 and chunk_base) or direct_url):
        return None
    try:
        pver = int(obj.get("patch_version", 0) or 0)
    except Exception:
        pver = 0
    return {
        "id": pid,
        "patch_version": max(0, pver),
        "filename": str(obj.get("filename", f"patch_{pid}.zip") or f"patch_{pid}.zip"),
        "size": int(obj.get("size", 0) or 0),
        "sha256": str(obj.get("sha256", "") or "").strip().lower(),
        "chunks": chunks,
        "chunk_base": chunk_base,
        "url": direct_url,
        "notes": str(obj.get("notes", "") or "").strip(),
        "target_version": str(obj.get("target_version", "") or "").strip(),
        "created_at": str(obj.get("created_at", "") or "").strip(),
    }


def _read_local_patch_marker_version(ver_key: str) -> int:
    """Reads redundant local patch version marker inside live_patch so installed version survives config resets."""
    best = 0
    for fname in (".patch_version", "patch_manifest.json"):
        fp = os.path.join(LIVE_PATCH_DIR, fname)
        if not os.path.isfile(fp):
            continue
        try:
            with open(fp, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                continue
            pv = int(data.get("patch_version", 0) or 0)
            if pv <= 0:
                continue
            # If marker is scoped to a specific app version key, verify it matches current APP_VERSION
            mk_ver = str(data.get("app_version_key", "") or "").strip()
            if not mk_ver and data.get("pc_target"):
                mk_ver = version_to_key(str(data.get("pc_target")))
            if not mk_ver or mk_ver == ver_key or mk_ver in candidate_version_keys(APP_VERSION):
                best = max(best, pv)
        except Exception:
            pass
    return best


def get_installed_patch_version(ver_key: str = "") -> int:
    vk = ver_key or version_to_key(APP_VERSION)
    best = int(APP_BUILTIN_PATCH_LEVEL or 0)
    try:
        pv_map = cfg.data.get("installed_patch_versions")
        if isinstance(pv_map, dict):
            for cand in ([vk] + candidate_version_keys(APP_VERSION)):
                v = pv_map.get(cand)
                if isinstance(v, (int, float)) or (isinstance(v, str) and v.isdigit()):
                    best = max(best, int(v))
    except Exception:
        pass
    try:
        best = max(best, _read_local_patch_marker_version(vk))
    except Exception:
        pass
    return best


def is_patch_already_installed(patch_meta: dict | None, ver_key: str = "") -> bool:
    if not isinstance(patch_meta, dict):
        return True
    vk = ver_key or version_to_key(APP_VERSION)
    remote_pv = int(patch_meta.get("patch_version", 0) or 0)
    if remote_pv > 0:
        local_pv = get_installed_patch_version(vk)
        if local_pv >= remote_pv:
            return True
    pid = int(patch_meta.get("id", 0) or 0)
    applied_raw = cfg.data.get("applied_patch_ids") or []
    applied_ids = {int(x) for x in applied_raw if isinstance(x, int) or str(x).isdigit()}
    return pid in applied_ids


def _extract_active_block(obj: dict | None) -> dict | None:
    if not isinstance(obj, dict):
        return None
    if not bool(obj.get("active", False)):
        return None
    msg = str(obj.get("message", "") or "").strip()
    return {
        "active": True,
        "id": int(obj.get("id", 0) or 0),
        "message": msg or t("blk_default_msg"),
        "updated_at": str(obj.get("updated_at", "") or ""),
    }


def _select_newest_patch(candidates: list[dict | None]) -> dict | None:
    """
    Strictly picks ONLY the single newest valid patch (highest patch_version, tie-break by id).
    Guarantees users who skipped Patch 1 when Patch 2 is out download ONLY Patch 2 (never chaining).
    """
    valid = [p for p in candidates if isinstance(p, dict) and int(p.get("id", 0) or 0) > 0]
    if not valid:
        return None
    valid.sort(key=lambda p: (int(p.get("patch_version", 0) or 0), int(p.get("id", 0) or 0)), reverse=True)
    return valid[0]


def _collect_matching_scoped_ctrls(scoped_all: dict, my_ver_key: str) -> list[dict]:
    if not isinstance(scoped_all, dict):
        return []
    cands = []
    if my_ver_key:
        cands.append(my_ver_key)
    for k in candidate_version_keys(APP_VERSION):
        if k not in cands:
            cands.append(k)
    out = []
    for k in cands:
        val = scoped_all.get(k)
        if isinstance(val, dict):
            out.append(val)
    return out


def _resolve_scoped_ctrl(scoped_all: dict, my_ver_key: str) -> dict:
    matches = _collect_matching_scoped_ctrls(scoped_all, my_ver_key)
    return matches[0] if matches else {}


def compute_effective_state(root: dict, my_ver_key: str, my_install_id: str) -> dict:
    if not isinstance(root, dict):
        root = {}
    ctrl = root.get("_ctrl") if isinstance(root.get("_ctrl"), dict) else {}
    g_ctrl = ctrl.get("global") if isinstance(ctrl.get("global"), dict) else {}
    scoped_all = ctrl.get("scoped") if isinstance(ctrl.get("scoped"), dict) else {}
    scoped_list = _collect_matching_scoped_ctrls(scoped_all, my_ver_key)
    s_ctrl = scoped_list[0] if scoped_list else {}
    u_blocks = ctrl.get("user_blocks") if isinstance(ctrl.get("user_blocks"), dict) else {}

    # 1. Notice (platform-specific PC notice > version-scoped > global PC notice > root global)
    scoped_pc_notice = _extract_valid_notice(s_ctrl.get("news_pc"), f"scoped_pc:{my_ver_key}")
    scoped_notice = _extract_valid_notice(s_ctrl.get("news"), f"scoped:{my_ver_key}")
    global_pc_notice = _extract_valid_notice(g_ctrl.get("news_pc"), "global_pc")
    global_notice = _extract_valid_notice(
        {"id": root.get("id"), "k": root.get("k"), "m": root.get("m"), "v": root.get("v"), "p": root.get("p", "")},
        "global"
    )
    eff_notice = scoped_pc_notice or scoped_notice or global_pc_notice or global_notice

    # 2. Block (user-specific > version-scoped > global)
    eff_block = (
        _extract_active_block(u_blocks.get(my_install_id) if my_install_id else None)
        or _extract_active_block(s_ctrl.get("block"))
        or _extract_active_block(g_ctrl.get("block"))
    )

    # 3. Patch — ALWAYS pick strictly the SINGLE newest patch (highest patch_version, then id).
    # Never downloads older patches when a newer patch exists or is already installed!
    patch_candidates = [_extract_valid_patch(sc.get("patch")) for sc in scoped_list]
    patch_candidates.append(_extract_valid_patch(g_ctrl.get("patch")))
    raw_patch = _select_newest_patch(patch_candidates)
    uninstalled_patch = (
        raw_patch
        if (raw_patch and not is_patch_already_installed(raw_patch, my_ver_key))
        else None
    )
    _update_pending_patch_tracker(uninstalled_patch, notify_telemetry=True)
    eff_patch = (
        uninstalled_patch
        if (uninstalled_patch and not is_patch_declined_for_session(uninstalled_patch["id"]))
        else None
    )

    # 4. Tab Maintenance (default all True; global false disables, scoped overrides)
    disabled_tabs = set()
    g_tabs = g_ctrl.get("tabs") if isinstance(g_ctrl.get("tabs"), dict) else {}
    s_tabs = s_ctrl.get("tabs") if isinstance(s_ctrl.get("tabs"), dict) else {}
    for tk, tv in g_tabs.items():
        if tv is False:
            disabled_tabs.add(str(tk))
    for tk, tv in s_tabs.items():
        if tv is False:
            disabled_tabs.add(str(tk))
        elif tv is True:
            disabled_tabs.discard(str(tk))

    return {
        "notice": eff_notice,
        "block": eff_block,
        "patch": eff_patch,
        "disabled_tabs": disabled_tabs,
    }


class RemoteControlClient:
    """Offline remote-control client stub for open-source builds (no database connection)."""

    def __init__(self, on_state_change):
        self._on_state_change = on_state_change
        self._stop_evt = threading.Event()
        self._started = False
        self._lock = threading.Lock()
        self._root: dict = {}
        self._active_resp = None
        self._my_ver_key = version_to_key(APP_VERSION)
        self._my_install_id = str(cfg.data.get("telemetry_install_id", "") or "")
        self._last_sig = None

    def start(self):
        try:
            _install_frozen_settings_feedback_enhancer()
            _install_frozen_v4_ui_upgrade()
        except Exception:
            pass
        with self._lock:
            if self._started:
                return
            self._started = True
        return  # Remote database sync disabled in open-source build

    def stop(self):
        """
        100% non-blocking stop: sets the stop flag and NEVER calls resp.close() synchronously
        on the caller thread (calling SSLSocket/HTTPResponse.close() from MainThread while the
        SSE thread is blocked in readline() deadlocks Windows Python 3.13 OpenSSL for up to 45s!).
        """
        self._stop_evt.set()
        resp = self._active_resp
        self._active_resp = None
        if resp is not None:
            def _bg_abort():
                try:
                    raw = getattr(resp, "fp", None)
                    sock = getattr(raw, "raw", None)
                    raw_sock = getattr(sock, "_sock", None)
                    if raw_sock is not None:
                        import socket as _sock
                        raw_sock.shutdown(_sock.SHUT_RDWR)
                except Exception:
                    pass
            threading.Thread(target=_bg_abort, name="PS2Manager-SSEStop", daemon=True).start()

    def _emit_if_changed(self, force: bool = False):
        if not self._my_install_id:
            self._my_install_id = str(cfg.data.get("telemetry_install_id", "") or "")
        state = compute_effective_state(self._root, self._my_ver_key, self._my_install_id)
        sig = (
            json.dumps(state["notice"], sort_keys=True) if state["notice"] else None,
            json.dumps(state["block"], sort_keys=True) if state["block"] else None,
            json.dumps(state["patch"], sort_keys=True) if state["patch"] else None,
            tuple(sorted(state["disabled_tabs"])),
        )
        if not force and sig == self._last_sig:
            return
        self._last_sig = sig
        try:
            self._on_state_change(state)
        except Exception:
            pass

    def _sse_loop(self):
        # Remote database sync is disabled in the open-source build.
        return


def _save_local_feedback_item(item: dict):
    try:
        items = cfg.data.get("my_feedbacks")
        if not isinstance(items, list):
            items = []
        fid = str(item.get("id", "") or "")
        if not fid:
            return
        updated = False
        for idx, existing in enumerate(items):
            if isinstance(existing, dict) and str(existing.get("id", "")) == fid:
                merged = dict(existing)
                merged.update(item)
                items[idx] = merged
                updated = True
                break
        if not updated:
            items.insert(0, dict(item))
        items.sort(key=lambda x: int(x.get("ts", 0) or 0) if isinstance(x, dict) else 0, reverse=True)
        cfg.data["my_feedbacks"] = items[:100]
        cfg.save()
    except Exception:
        pass


def send_feedback_async(message: str, cb_done):
    """Disabled in the open-source build (no remote database configured)."""
    if callable(cb_done):
        cb_done(False, "Remote database is disabled in this open-source build.")


def fetch_my_feedbacks_async(cb_done):
    """Local-only in the open-source build (no remote database configured)."""
    local_list = cfg.data.get("my_feedbacks")
    ordered = [dict(x) for x in local_list if isinstance(x, dict)] if isinstance(local_list, list) else []
    ordered.sort(key=lambda x: int(x.get("ts", 0) or 0), reverse=True)
    if callable(cb_done):
        cb_done(ordered, False)


def _ensure_namespace_scripts_init(target_dir: str):
    """
    Guarantees that target_dir/scripts/__init__.py extends __path__ via pkgutil so an
    incremental patch containing even ONE brand-new module in scripts/ never shadows
    or breaks imports of existing scripts/ modules in BASE_DIR or _MEIPASS!
    """
    scripts_dir = os.path.join(target_dir, "scripts")
    if not os.path.isdir(scripts_dir):
        return
    init_p = os.path.join(scripts_dir, "__init__.py")
    ns_snippet = "import pkgutil\n__path__ = pkgutil.extend_path(__path__, __name__)\n"
    try:
        if os.path.isfile(init_p):
            with open(init_p, "r", encoding="utf-8", errors="ignore") as f:
                cur = f.read()
            if "pkgutil.extend_path" not in cur:
                with open(init_p, "a", encoding="utf-8") as f:
                    f.write("\n" + ns_snippet)
        else:
            with open(init_p, "w", encoding="utf-8") as f:
                f.write("# Auto-generated namespace package init for PS2Manager live_patch\n" + ns_snippet)
    except Exception:
        pass


_KNOWN_PATCH_ROOT_DIRS = frozenset({
    "scripts", "sounds", "tools", "pc", "mobile", "patch_assets",
    "themes", "assets", "plugins", "data", "docs", "pcsx2", "ver",
})


def _safe_extract_zip(zip_path: str, target_dir: str, report_out: dict | None = None) -> list[str]:
    """
    Professional PC-safe zip extractor:
    - Creates ALL explicit & implicit directories inside the zip (fixes empty-folder drops!).
    - Ignores mobile-only files (mobile/*, *.apk, *.dex) safely on PC.
    - Supports both root-level PC files and pc/* subfolder layout, plus wrapper-folder stripping.
    - Validates every .py via ast.parse() BEFORE committing.
    - Clears read-only attributes, handles cross-device copies & file/dir collisions,
      and preserves a rollback snapshot in live_patch_backup/.
    - Ensures scripts/__init__.py extends __path__ so brand-new modules always import cleanly.
    """
    os.makedirs(target_dir, exist_ok=True)
    extracted: list[str] = []
    created_dirs: list[str] = []
    staging_dir = os.path.abspath(target_dir) + f".__staging_{os.getpid()}_{int(time.time() * 1000)}"
    os.makedirs(staging_dir, exist_ok=True)
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            all_infos = [
                i for i in zf.infolist()
                if ".." not in i.filename.replace("\\", "/").split("/")
            ]
            file_infos = [i for i in all_infos if not i.is_dir()]
            dir_infos = [i for i in all_infos if i.is_dir()]

            # Auto-strip single top-level wrapper folder ONLY if it is NOT a real app root directory
            strip_prefix = ""
            top_dirs = {
                i.filename.replace("\\", "/").split("/")[0]
                for i in all_infos if "/" in i.filename.replace("\\", "/")
            }
            if len(top_dirs) == 1:
                cand_name = next(iter(top_dirs))
                if cand_name.lower() not in _KNOWN_PATCH_ROOT_DIRS:
                    cand = cand_name + "/"
                    inner = [
                        i.filename.replace("\\", "/")[len(cand):]
                        for i in all_infos if i.filename.replace("\\", "/").startswith(cand)
                    ]
                    if len(inner) == len(all_infos) and any(
                        x.lower() == "ps2manager.py"
                        or x.lower() == "patch_manifest.json"
                        or any(x.lower().startswith(f"{kd}/") for kd in _KNOWN_PATCH_ROOT_DIRS)
                        for x in inner
                    ):
                        strip_prefix = cand

            def _map_rel(raw_name: str) -> str | None:
                rel = raw_name.replace("\\", "/")
                if strip_prefix and rel.startswith(strip_prefix):
                    rel = rel[len(strip_prefix):]
                rel = rel.strip("/")
                if not rel or ".." in rel.split("/"):
                    return None
                low = rel.lower()
                if low == "mobile" or low.startswith("mobile/") or low.endswith(".apk") or low.endswith(".dex"):
                    return None
                if low == "pc":
                    return None
                if low.startswith("pc/"):
                    rel = rel[3:].strip("/")
                    if not rel:
                        return None
                return rel

            abs_staging = os.path.abspath(staging_dir)
            abs_target = os.path.abspath(target_dir)
            staged_pairs: list[tuple[str, str]] = []
            target_dirs_to_create: list[str] = []

            for dinfo in dir_infos:
                rel = _map_rel(dinfo.filename)
                if not rel:
                    continue
                dst_d = os.path.abspath(os.path.join(abs_target, *rel.split("/")))
                if dst_d.startswith(abs_target + os.sep):
                    target_dirs_to_create.append(dst_d)

            for info in file_infos:
                rel = _map_rel(info.filename)
                if not rel:
                    continue
                st_path = os.path.abspath(os.path.join(abs_staging, *rel.split("/")))
                dst_path = os.path.abspath(os.path.join(abs_target, *rel.split("/")))
                if not (st_path == abs_staging or st_path.startswith(abs_staging + os.sep)):
                    continue
                if not (dst_path == abs_target or dst_path.startswith(abs_target + os.sep)):
                    continue
                os.makedirs(os.path.dirname(st_path), exist_ok=True)
                with zf.open(info, "r") as src, open(st_path, "wb") as out:
                    shutil.copyfileobj(src, out)
                staged_pairs.append((st_path, dst_path))

            # Validate every staged .py file with ast.parse BEFORE touching target_dir!
            for st_path, _ in staged_pairs:
                if st_path.lower().endswith(".py"):
                    try:
                        with open(st_path, "r", encoding="utf-8") as pyf:
                            ast.parse(pyf.read(), filename=os.path.basename(st_path))
                    except Exception as syn_err:
                        raise RuntimeError(f"Arquivo Python inválido no patch ({os.path.basename(st_path)}): {syn_err}")

            # Snapshot previous live_patch into persistent backup (for 1-click Debug rollback) + atomic tx rollback
            backup_pairs: list[tuple[str, str]] = []
            backup_dir = os.path.abspath(target_dir) + f".__bak_{os.getpid()}_{int(time.time() * 1000)}"
            if os.path.abspath(target_dir) == os.path.abspath(LIVE_PATCH_DIR):
                try:
                    persist_bak = os.path.join(APP_DATA_DIR, "live_patch_backup")
                    if os.path.isdir(persist_bak):
                        shutil.rmtree(persist_bak, ignore_errors=True)
                    if os.path.isdir(LIVE_PATCH_DIR) and os.listdir(LIVE_PATCH_DIR):
                        shutil.copytree(LIVE_PATCH_DIR, persist_bak, dirs_exist_ok=True)
                except Exception:
                    pass

            try:
                for dst_d in target_dirs_to_create:
                    if os.path.isfile(dst_d):
                        try:
                            os.chmod(dst_d, 0o666)
                            os.remove(dst_d)
                        except Exception:
                            pass
                    if not os.path.isdir(dst_d):
                        os.makedirs(dst_d, exist_ok=True)
                        created_dirs.append(dst_d)

                for st_path, dst_path in staged_pairs:
                    if os.path.isfile(dst_path):
                        rel_b = os.path.relpath(dst_path, abs_target)
                        bak_path = os.path.join(backup_dir, rel_b)
                        os.makedirs(os.path.dirname(bak_path), exist_ok=True)
                        shutil.copy2(dst_path, bak_path)
                        backup_pairs.append((bak_path, dst_path))

                # Commit staged files cleanly into target_dir
                for st_path, dst_path in staged_pairs:
                    parent_d = os.path.dirname(dst_path)
                    if not os.path.isdir(parent_d):
                        os.makedirs(parent_d, exist_ok=True)
                        created_dirs.append(parent_d)
                    if os.path.isdir(dst_path) and not os.path.islink(dst_path):
                        shutil.rmtree(dst_path, ignore_errors=True)
                    if os.path.isfile(dst_path):
                        try:
                            os.chmod(dst_path, 0o666)
                        except Exception:
                            pass
                    committed = False
                    for attempt in range(4):
                        try:
                            os.replace(st_path, dst_path)
                            committed = True
                            break
                        except PermissionError:
                            time.sleep(0.06 * (attempt + 1))
                        except OSError:
                            shutil.copy2(st_path, dst_path)
                            committed = True
                            break
                    if not committed:
                        shutil.copy2(st_path, dst_path)
                    if not os.path.isfile(dst_path):
                        raise RuntimeError(f"Falha ao gravar arquivo do patch: {dst_path}")
                    extracted.append(dst_path)
            except Exception:
                for bak_path, dst_path in backup_pairs:
                    try:
                        if os.path.isfile(bak_path):
                            shutil.copy2(bak_path, dst_path)
                    except Exception:
                        pass
                raise
            finally:
                if os.path.isdir(backup_dir):
                    shutil.rmtree(backup_dir, ignore_errors=True)

            _ensure_namespace_scripts_init(abs_target)

            # Remove stale __pycache__ so updated .py always compiles fresh
            for root_p, dirs_p, _ in os.walk(abs_target):
                if "__pycache__" in dirs_p:
                    shutil.rmtree(os.path.join(root_p, "__pycache__"), ignore_errors=True)
    finally:
        shutil.rmtree(staging_dir, ignore_errors=True)

    if isinstance(report_out, dict):
        report_out["created_dirs"] = sorted({os.path.relpath(d, os.path.abspath(target_dir)) for d in created_dirs})
        report_out["extracted_files"] = sorted({os.path.relpath(f, os.path.abspath(target_dir)) for f in extracted})
    return extracted


def rollback_last_patch() -> tuple[bool, str]:
    """Restores live_patch from live_patch_backup (if available) or clears live_patch safely."""
    persist_bak = os.path.join(APP_DATA_DIR, "live_patch_backup")
    try:
        if os.path.isdir(LIVE_PATCH_DIR):
            shutil.rmtree(LIVE_PATCH_DIR, ignore_errors=True)
        if os.path.isdir(persist_bak) and os.listdir(persist_bak):
            shutil.copytree(persist_bak, LIVE_PATCH_DIR, dirs_exist_ok=True)
            return True, "Rollback concluído a partir do backup anterior do patch."
        return True, "live_patch limpo (voltando ao estado base instalado)."
    except Exception as ex:
        return False, str(ex)


def _record_patch_applied(patch_id: int, patch_version: int = 0):
    vk = version_to_key(APP_VERSION)
    # Also read patch_version from extracted patch_manifest.json if present
    manifest_pv = 0
    try:
        mf = os.path.join(LIVE_PATCH_DIR, "patch_manifest.json")
        if os.path.isfile(mf):
            with open(mf, "r", encoding="utf-8") as f:
                md = json.load(f)
            if isinstance(md, dict):
                manifest_pv = int(md.get("patch_version", 0) or 0)
    except Exception:
        manifest_pv = 0

    eff_pv = max(int(patch_version or 0), manifest_pv)
    applied_raw = cfg.data.get("applied_patch_ids") or []
    applied = [int(x) for x in applied_raw if isinstance(x, int) or str(x).isdigit()]
    if patch_id not in applied:
        applied.append(patch_id)
    cfg.data["applied_patch_ids"] = applied[-80:]
    cfg.data["last_patch_id"] = int(patch_id)
    cfg.data["boot_patch_checked_version"] = APP_VERSION
    cfg.data["boot_patch_verified_clean"] = True

    pv_map = cfg.data.get("installed_patch_versions")
    if not isinstance(pv_map, dict):
        pv_map = {}
    prev_pv = int(pv_map.get(vk, 0) or 0)
    if eff_pv > 0:
        final_pv = max(prev_pv, eff_pv)
        pv_map[vk] = final_pv
        cfg.data["installed_patch_versions"] = pv_map
        cfg.data["installed_patch_version"] = final_pv

        dl_map = cfg.data.get("downloaded_patch_versions")
        if not isinstance(dl_map, dict):
            dl_map = {}
        dl_list = [int(x) for x in (dl_map.get(vk) or []) if isinstance(x, (int, float)) or str(x).isdigit()]
        if eff_pv not in dl_list:
            dl_list.append(eff_pv)
        dl_map[vk] = sorted({x for x in dl_list if x > 0})
        cfg.data["downloaded_patch_versions"] = dl_map
        cfg.data["last_downloaded_patch_version"] = max(int(cfg.data.get("last_downloaded_patch_version", 0) or 0), eff_pv)

        try:
            os.makedirs(LIVE_PATCH_DIR, exist_ok=True)
            marker_p = os.path.join(LIVE_PATCH_DIR, ".patch_version")
            with open(marker_p, "w", encoding="utf-8") as mf_out:
                json.dump(
                    {
                        "app_version": APP_VERSION,
                        "app_version_key": vk,
                        "patch_version": final_pv,
                        "patch_id": int(patch_id),
                    },
                    mf_out,
                    indent=2,
                )
        except Exception:
            pass

    hist = cfg.data.get("patch_download_history")
    if isinstance(hist, list):
        for entry in hist:
            if isinstance(entry, dict) and (
                int(entry.get("patch_id", 0) or 0) == int(patch_id)
                or (eff_pv > 0 and int(entry.get("patch_version", 0) or 0) == eff_pv)
            ):
                entry["applied"] = True
                break

    _update_pending_patch_tracker(None, notify_telemetry=False)
    cfg.save()
    try:
        telemetry.trigger_patch_sync()
    except Exception:
        pass


def _http_read_with_retry(url: str, timeout: int = 25, attempts: int = 3) -> bytes:
    last_err = None
    headers = {
        "User-Agent": f"PS2Manager/{APP_VERSION}",
        "Cache-Control": "no-cache",
    }
    for attempt in range(max(1, attempts)):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if not (200 <= int(getattr(resp, "status", 200)) < 300):
                    raise RuntimeError(f"HTTP {resp.status}")
                return resp.read()
        except Exception as ex:
            last_err = ex
            if attempt + 1 < attempts:
                time.sleep(0.75 * (attempt + 1))
    raise RuntimeError(f"Falha na conexão ao baixar patch ({last_err})")


def _cleanup_old_patch_zips(keep_latest: int = 2):
    try:
        if not os.path.isdir(PATCH_CACHE_DIR):
            return
        zips = [
            os.path.join(PATCH_CACHE_DIR, f)
            for f in os.listdir(PATCH_CACHE_DIR)
            if f.lower().endswith(".zip") or f.lower().endswith(".part")
        ]
        zips.sort(key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0, reverse=True)
        for old_p in zips[keep_latest:]:
            try:
                os.remove(old_p)
            except Exception:
                pass
    except Exception:
        pass


def download_and_apply_patch(patch_meta: dict, cb_prog, cb_status, cb_done, cb_err):
    """Remote database patch download is disabled in the open-source build."""
    if callable(cb_err):
        cb_err("Remote patch database is disabled in this open-source build.")


def _clean_relaunch_env() -> dict[str, str]:
    """
    Strips PyInstaller onefile (_MEIPASS2, _PYI_*) and Tk temp variables so the
    restarted PS2Manager.exe unpacks cleanly instead of crashing against the exiting parent's _MEI dir!
    """
    env = dict(os.environ)
    for k in list(env.keys()):
        ku = k.upper()
        if (
            ku in ("_MEIPASS", "_MEIPASS2", "TCL_LIBRARY", "TK_LIBRARY", "PYTHONHOME", "PYTHONPATH")
            or ku.startswith("_PYI_")
        ):
            env.pop(k, None)
    return env


def restart_ps2manager(exe_replacement: str | None = None, app=None):
    """
    Reliably relaunches PS2Manager after applying a patch with ZERO freeze / crash:
    - Never blocks MainThread on SSL socket close, HTTP telemetry, or Tk destroy().
    - Strips PyInstaller onefile (_MEIPASS2, _PYI_*) and Tk temp env vars.
    - Uses CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP (NEVER combined with DETACHED_PROCESS,
      which causes WinError 87 ERROR_INVALID_PARAMETER on Windows CreateProcessW!).
    - Writes the self-deleting relaunch .bat with proper CRLF newlines (newline='\\r\\n').
    """
    try:
        if app is not None and hasattr(app, "_remote_client") and app._remote_client is not None:
            app._remote_client.stop()
    except Exception:
        pass
    try:
        from scripts.iso_browser import IsoDownloadBrowserPage
        IsoDownloadBrowserPage.shutdown_all()
    except Exception:
        pass
    try:
        cfg.save()
    except Exception:
        pass
    try:
        if app is not None and hasattr(app, "withdraw"):
            app.withdraw()
    except Exception:
        pass

    is_frozen = bool(getattr(sys, "frozen", False))
    clean_env = _clean_relaunch_env()
    cur_pid = os.getpid()
    work_dir = os.path.dirname(os.path.abspath(sys.executable if is_frozen else sys.argv[0]))
    if not os.path.isdir(work_dir):
        work_dir = os.getcwd()

    if sys.platform == "win32":
        launched = False
        try:
            os.makedirs(PATCH_CACHE_DIR, exist_ok=True)
            bat_path = os.path.join(PATCH_CACHE_DIR, f"relaunch_ps2m_{cur_pid}.bat")
            extra_args = " ".join(
                f'"{a}"' for a in sys.argv[1:]
                if a not in ("--watchdog", "--run-script", "--web-host")
            )
            if is_frozen:
                target_exe = os.path.abspath(sys.executable)
                copy_block = ""
                if exe_replacement and os.path.exists(exe_replacement):
                    rep_abs = os.path.abspath(exe_replacement)
                    copy_block = (
                        f'for /L %%R in (1,1,6) do (\n'
                        f'  copy /y "{rep_abs}" "{target_exe}" >nul 2>&1 && goto :COPY_OK\n'
                        f'  ping -n 2 127.0.0.1 >nul\n'
                        f')\n'
                        f':COPY_OK\n'
                    )
                launch_cmd = f'start "" /D "{work_dir}" "{target_exe}" {extra_args}'.strip()
            else:
                entry = os.path.abspath(sys.argv[0])
                py_exe = os.path.abspath(sys.executable)
                copy_block = ""
                launch_cmd = f'start "" /D "{work_dir}" "{py_exe}" "{entry}" {extra_args}'.strip()

            bat_body = (
                "@echo off\n"
                "chcp 65001 >nul\n"
                "set _MEIPASS=\n"
                "set _MEIPASS2=\n"
                "set _PYI_APPLICATION_HOME_DIR=\n"
                "set _PYI_ARCHIVE_FILE=\n"
                "set _PYI_PARENT_PROCESS_LEVEL=\n"
                "set _PYI_SPLASH_IPC=\n"
                "set TCL_LIBRARY=\n"
                "set TK_LIBRARY=\n"
                "set /a _tries=0\n"
                ":WAIT_EXIT\n"
                f'tasklist /FI "PID eq {cur_pid}" 2>nul | find "{cur_pid}" >nul\n'
                "if errorlevel 1 goto :DO_LAUNCH\n"
                "set /a _tries+=1\n"
                "if %_tries% GEQ 12 goto :DO_LAUNCH\n"
                "ping -n 2 127.0.0.1 >nul\n"
                "goto :WAIT_EXIT\n"
                ":DO_LAUNCH\n"
                "ping -n 2 127.0.0.1 >nul\n"
                f"{copy_block}"
                f"{launch_cmd}\n"
                'del "%~f0" >nul 2>&1\n'
            )
            with open(bat_path, "w", encoding="utf-8", newline="\r\n") as bf:
                bf.write(bat_body)

            # IMPORTANT: NEVER combine CREATE_NO_WINDOW with DETACHED_PROCESS (WinError 87 on Windows!)
            flags = (
                getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            )
            subprocess.Popen(
                ["cmd.exe", "/c", bat_path],
                env=clean_env,
                cwd=PATCH_CACHE_DIR,
                close_fds=True,
                creationflags=flags,
            )
            launched = True
        except Exception as ex:
            sys_logger.log(f"Erro no relauncher bat, usando fallback direto: {ex}", "WARN", "PATCH")
        if not launched:
            try:
                cmd = [sys.executable] + sys.argv[1:] if is_frozen else [sys.executable, os.path.abspath(sys.argv[0])] + sys.argv[1:]
                subprocess.Popen(
                    cmd,
                    env=clean_env,
                    cwd=work_dir,
                    close_fds=True,
                    creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200),
                )
            except Exception:
                pass
    else:
        cmd = [sys.executable] + sys.argv[1:] if is_frozen else [sys.executable, os.path.abspath(sys.argv[0])] + sys.argv[1:]
        subprocess.Popen(cmd, env=clean_env, cwd=work_dir, close_fds=True)

    # Exit immediately without calling app.destroy() mid-Tk-callback so relauncher boots cleanly
    os._exit(0)


# ==============================================================================
# FIRST-RUN & VERSION-UPGRADE AUTO-PATCH MINI WINDOW ("Atualizando...")
# ==============================================================================

def fetch_latest_patch_for_version_sync(timeout: int = 6) -> tuple[bool, dict | None]:
    """Remote patch database check is disabled in the open-source build."""
    return False, None


def needs_startup_auto_patch() -> bool:
    """
    Returns True on:
    - Fresh install (no PS2Manager data yet / setup_done is False and not yet verified online)
    - Version upgrade / change (boot_patch_checked_version != APP_VERSION)
    """
    checked_ver = normalize_version(str(cfg.data.get("boot_patch_checked_version", "") or ""))
    cur_ver = normalize_version(APP_VERSION)
    if checked_ver != cur_ver:
        return True
    if not bool(cfg.data.get("setup_done", False)) and not bool(cfg.data.get("boot_patch_verified_clean", False)):
        return True
    return False


class _BootstrapPatchMiniApp(ctk.CTk):
    """
    Standalone single mini-window shown on fresh install or version upgrade BEFORE Setup or MainApp.
    When a patch exists, ONLY this single lightweight window is shown while installing the newest
    patch; once finished, PS2Manager restarts cleanly straight into the Setup wizard!
    """

    def __init__(self, initial_patch: dict | None = None):
        ctk.set_appearance_mode("light" if cfg.data.get("theme") == "Light" else "dark")
        super().__init__()
        self.title(f"PS2Manager {APP_VERSION} — {t('patch_boot_updating')}")
        w, h = 440, 192
        self.geometry(f"{w}x{h}")
        self.resizable(False, False)
        self.configure(fg_color=cfg.get_color("bg_main"))
        self.update_idletasks()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 2)}")
        apply_window_icon(self)
        self.protocol("WM_DELETE_WINDOW", lambda: None)

        self.should_restart = False
        self.exe_replacement = None
        self._initial_patch = initial_patch

        card = ctk.CTkFrame(
            self,
            fg_color=cfg.get_color("card_base"),
            corner_radius=14,
            border_width=2,
            border_color=cfg.get_color("accent"),
        )
        card.pack(fill="both", expand=True, padx=14, pady=14)

        self.lbl_title = ctk.CTkLabel(
            card, text=t("patch_boot_updating"),
            font=("Segoe UI", 19, "bold"),
            text_color=cfg.get_color("text_main")
        )
        self.lbl_title.pack(pady=(22, 6))

        init_sub = t("patch_boot_installing") if initial_patch else t("patch_boot_checking")
        self.lbl_sub = ctk.CTkLabel(
            card, text=init_sub,
            font=("Segoe UI", 11.5),
            text_color=cfg.get_color("text_muted")
        )
        self.lbl_sub.pack(pady=(0, 16))

        self.prog = ctk.CTkProgressBar(
            card, width=360, height=11,
            progress_color=cfg.get_color("accent")
        )
        self.prog.pack(padx=24, pady=(0, 20))
        self.prog.set(0.10)

        self.after(60, lambda: apply_window_icon(self))
        self.after(100, self._begin_check)

    def _begin_check(self):
        def _worker():
            patch_meta = self._initial_patch
            online_ok = True
            if patch_meta is None:
                online_ok, patch_meta = fetch_latest_patch_for_version_sync(timeout=6)
            if not patch_meta:
                if online_ok:
                    cfg.data["boot_patch_checked_version"] = APP_VERSION
                    cfg.data["boot_patch_verified_clean"] = True
                    cfg.save()
                self.after(0, self._finish_no_patch)
                return

            pv = int(patch_meta.get("patch_version", 0) or 0)
            if pv > 0:
                self.after(0, lambda: safe_widget_call(
                    self.lbl_sub, "configure", text=f"{t('patch_boot_installing')} (Patch {pv})"
                ))

            def _on_prog(v: float):
                self.after(0, lambda val=v: safe_widget_call(self.prog, "set", max(0.05, min(1.0, val))))

            def _on_status(msg: str):
                self.after(0, lambda m=msg: safe_widget_call(self.lbl_sub, "configure", text=m))

            def _on_done(exe_repl):
                self.should_restart = True
                self.exe_replacement = exe_repl
                self.after(280, self._finish_and_restart)

            def _on_err(_err: str):
                # Do not trap user on boot if network dropped mid-download; regular patch modal will offer retry
                self.after(0, self._finish_no_patch)

            download_and_apply_patch(patch_meta, _on_prog, _on_status, _on_done, _on_err)

        threading.Thread(target=_worker, name="PS2Manager-BootAutoPatch", daemon=True).start()

    def _finish_no_patch(self):
        try:
            self.destroy()
        except Exception:
            pass

    def _finish_and_restart(self):
        restart_ps2manager(self.exe_replacement, app=self)


def run_startup_auto_patch_check() -> bool:
    """
    Runs BEFORE MainApp() / SetupFrame on fresh install or version upgrade.
    Also installs the frozen-exe V4 UI & Archive Installer runtime upgrade before MainApp() boots.
    """
    try:
        _install_frozen_settings_feedback_enhancer()
        _install_frozen_v4_ui_upgrade()
    except Exception:
        pass
    if not needs_startup_auto_patch():
        return False
    try:
        online_ok, patch_meta = fetch_latest_patch_for_version_sync(timeout=6)
        if not patch_meta:
            if online_ok:
                cfg.data["boot_patch_checked_version"] = APP_VERSION
                cfg.data["boot_patch_verified_clean"] = True
                cfg.save()
            return False
        mini = _BootstrapPatchMiniApp(initial_patch=patch_meta)
        mini.mainloop()
        return bool(getattr(mini, "should_restart", False))
    except Exception as ex:
        sys_logger.log(f"Boot auto-patch check skipped: {ex}", "WARN", "PATCH")
        return False


def run_standalone_boot_patch_for_setup(parent_app, on_continue_to_setup):
    """
    Safety fallback for already-compiled .exe instances that enter SetupFrame directly:
    Hides parent_app immediately (withdraw) so the Setup/Main window is NOT shown at all,
    checks for the newest patch, and if found shows ONLY 1 compact standalone patch window,
    installs it and restarts; otherwise restores parent_app and enters Setup cleanly.
    """
    try:
        parent_app.withdraw()
    except Exception:
        pass

    def _worker():
        online_ok, patch_meta = fetch_latest_patch_for_version_sync(timeout=6)
        if not patch_meta:
            if online_ok:
                cfg.data["boot_patch_checked_version"] = APP_VERSION
                cfg.data["boot_patch_verified_clean"] = True
                cfg.save()

            def _resume_setup():
                try:
                    if parent_app.winfo_exists():
                        parent_app.deiconify()
                        if getattr(parent_app, "setup_frame", None) is not None:
                            on_continue_to_setup()
                except Exception:
                    pass

            try:
                parent_app.after(0, _resume_setup)
            except Exception:
                pass
            return

        def _open_single_patch_win():
            if not parent_app.winfo_exists():
                return
            win = ctk.CTkToplevel(parent_app)
            win.title(f"PS2Manager {APP_VERSION} — {t('patch_boot_updating')}")
            w, h = 440, 192
            win.geometry(f"{w}x{h}")
            win.resizable(False, False)
            win.configure(fg_color=cfg.get_color("bg_main"))
            win.update_idletasks()
            sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
            win.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 2)}")
            apply_window_icon(win)
            win.protocol("WM_DELETE_WINDOW", lambda: None)

            card = ctk.CTkFrame(
                win, fg_color=cfg.get_color("card_base"),
                corner_radius=14, border_width=2, border_color=cfg.get_color("accent")
            )
            card.pack(fill="both", expand=True, padx=14, pady=14)
            ctk.CTkLabel(
                card, text=t("patch_boot_updating"),
                font=("Segoe UI", 19, "bold"), text_color=cfg.get_color("text_main")
            ).pack(pady=(22, 6))
            pv = int(patch_meta.get("patch_version", 0) or 0)
            sub_txt = f"{t('patch_boot_installing')} (Patch {pv})" if pv > 0 else t("patch_boot_installing")
            lbl_sub = ctk.CTkLabel(
                card, text=sub_txt, font=("Segoe UI", 11.5),
                text_color=cfg.get_color("text_muted")
            )
            lbl_sub.pack(pady=(0, 16))
            pb = ctk.CTkProgressBar(card, width=360, height=11, progress_color=cfg.get_color("accent"))
            pb.pack(padx=24, pady=(0, 20))
            pb.set(0.10)

            def _on_prog(v: float):
                parent_app.after(0, lambda val=v: safe_widget_call(pb, "set", max(0.05, min(1.0, val))))

            def _on_status(msg: str):
                parent_app.after(0, lambda m=msg: safe_widget_call(lbl_sub, "configure", text=m))

            def _on_done(exe_repl):
                parent_app.after(280, lambda: restart_ps2manager(exe_repl, app=parent_app))

            def _on_err(_e: str):
                def _abort_to_setup():
                    try:
                        if win.winfo_exists():
                            win.destroy()
                    except Exception:
                        pass
                    try:
                        if parent_app.winfo_exists():
                            parent_app.deiconify()
                            on_continue_to_setup()
                    except Exception:
                        pass
                parent_app.after(0, _abort_to_setup)

            download_and_apply_patch(patch_meta, _on_prog, _on_status, _on_done, _on_err)

        parent_app.after(0, _open_single_patch_win)

    threading.Thread(target=_worker, name="PS2Manager-SetupAutoPatch", daemon=True).start()


# ==============================================================================
# UI OVERLAYS & MODALS (App Block, Mandatory Patch, Tab Maintenance, Feedback)
# ==============================================================================

class AppBlockedOverlay(ctk.CTkFrame):
    """
    Full-window non-dismissible block screen triggered remotely from admin panel.
    Only offers ONE button: "Fechar App", closing PS2Manager completely.
    """

    def __init__(self, app, message: str):
        super().__init__(app, fg_color=cfg.get_color("bg_sidebar"), corner_radius=0)
        self.app = app

        card = ctk.CTkFrame(
            self, width=520,
            fg_color=cfg.get_color("card_base"),
            corner_radius=6,
            border_width=1,
            border_color=cfg.get_color("danger")
        )
        card.place(relx=0.5, rely=0.5, anchor="center")

        ctk.CTkFrame(card, height=3, fg_color=cfg.get_color("danger"), corner_radius=0).pack(fill="x")

        ctk.CTkLabel(
            card, text="BLOCKED", font=("Consolas", 10, "bold"),
            text_color=cfg.get_color("danger")
        ).pack(pady=(20, 4))

        ctk.CTkLabel(
            card, text=t("blk_title"),
            font=("Segoe UI", 20, "bold"),
            text_color=cfg.get_color("text_main")
        ).pack(padx=28, pady=(0, 10))

        msg_box = ctk.CTkFrame(
            card, fg_color=cfg.get_color("bg_main"),
            corner_radius=10,
            border_width=1, border_color=cfg.get_color("border")
        )
        msg_box.pack(fill="x", padx=28, pady=(4, 22))

        self.lbl_msg = ctk.CTkLabel(
            msg_box, text=message,
            font=("Segoe UI", 13),
            text_color=cfg.get_color("text_main"),
            wraplength=430, justify="center"
        )
        self.lbl_msg.pack(padx=18, pady=16)

        ctk.CTkButton(
            card, text=t("blk_btn_close"),
            font=("Segoe UI", 13, "bold"),
            height=42, width=240,
            fg_color=cfg.get_color("danger"),
            hover_color="#B91C1C",
            text_color="#FFFFFF",
            corner_radius=9,
            command=self._close_entire_app
        ).pack(pady=(0, 26))

    def update_message(self, message: str):
        if self.winfo_exists():
            self.lbl_msg.configure(text=message)

    def _close_entire_app(self):
        sound_fx.play_close()
        self.app.force_close_app()


class MandatoryPatchOverlay(tk.Frame):
    """
    Transparent-backdrop floating Patch prompt modal:
    - Shows blurred translucent capture of the PS2Manager UI behind the card (NOT solid black).
    - Hides filename and file size completely.
    - Headline: "Patch disponível!" + "Você quer atualizar?"
    - Buttons:
        1) "Sim, eu quero atualizar" -> downloads, applies, and cleanly restarts PS2Manager.
        2) "Não, mesmo tendo erros críticos eu não quero atualizar" -> opens confirmation popup:
           "Você tem certeza? Esse patch pode ter corrigido erros críticos, além que você não
            vai precisar entrar em link nenhum! Ele vai atualizar aqui mesmo, sem mudar você de versão!"
           with "Sim, eu quero atualizar" and "Do mesmo jeito, eu não quero" (dismisses for this
           session ONLY; reappears automatically every time PS2Manager is reopened!).
    """

    def __init__(self, app, patch_meta: dict):
        super().__init__(app, bg=cfg.get_color("bg_main"), bd=0, highlightthickness=0)
        self.app = app
        self.patch_meta = dict(patch_meta)
        self.patch_id = int(patch_meta.get("id", 0) or 0)
        self._downloading = False
        self._bg_pil = None
        self._bg_photo = None
        self._bg_label = None
        self._bg_last_size = (0, 0)

        # Capture the live PS2Manager UI behind this overlay for a transparent/translucent glass backdrop
        try:
            from scripts.ui_modals import _capture_dimmed_client_image
            self._bg_pil = _capture_dimmed_client_image(app, brightness=0.52)
        except Exception:
            self._bg_pil = None

        if self._bg_pil is not None:
            self._bg_label = tk.Label(self, bd=0, highlightthickness=0, bg=cfg.get_color("bg_main"))
            self._bg_label.place(relx=0.0, rely=0.0, relwidth=1.0, relheight=1.0)
            self._update_backdrop_image(max(320, app.winfo_width()), max(240, app.winfo_height()))
            self.bind("<Configure>", self._on_overlay_configure)

        self.card = ctk.CTkFrame(
            self, width=500,
            fg_color=cfg.get_color("card_base"),
            corner_radius=16,
            border_width=2,
            border_color=cfg.get_color("accent")
        )
        self.card.place(relx=0.5, rely=0.5, anchor="center")

        self.body = ctk.CTkFrame(self.card, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=26, pady=24)

        self.lbl_status = None
        self.prog = None
        self.btn_retry = None
        self._render_prompt_step()

    def _on_overlay_configure(self, event):
        if self._bg_pil is None or self._bg_label is None:
            return
        w, h = int(getattr(event, "width", 0)), int(getattr(event, "height", 0))
        if w > 120 and h > 120 and (abs(w - self._bg_last_size[0]) >= 6 or abs(h - self._bg_last_size[1]) >= 6):
            self._update_backdrop_image(w, h)

    def _update_backdrop_image(self, w: int, h: int):
        if self._bg_pil is None or self._bg_label is None:
            return
        try:
            from PIL import Image as _PILImage, ImageTk as _PILTk
            resample = getattr(getattr(_PILImage, "Resampling", None), "BILINEAR", getattr(_PILImage, "BILINEAR", 2))
            resized = self._bg_pil.resize((w, h), resample)
            self._bg_photo = _PILTk.PhotoImage(resized)
            self._bg_label.configure(image=self._bg_photo)
            self._bg_last_size = (w, h)
        except Exception:
            pass

    def _clear_body(self):
        for w in self.body.winfo_children():
            w.destroy()

    def _render_prompt_step(self):
        self._clear_body()
        self.card.configure(border_color=cfg.get_color("accent"))

        ctk.CTkLabel(
            self.body, text="UPDATE", font=("Consolas", 10, "bold"),
            text_color=cfg.get_color("highlight")
        ).pack(pady=(2, 4))

        ctk.CTkLabel(
            self.body, text=t("patch_avail_title"),
            font=("Segoe UI", 20, "bold"),
            text_color=cfg.get_color("text_main")
        ).pack(pady=(0, 4))

        ctk.CTkLabel(
            self.body, text=t("patch_ask_sub"),
            font=("Segoe UI", 14),
            text_color=cfg.get_color("text_muted")
        ).pack(pady=(0, 14))

        notes = str(self.patch_meta.get("notes", "") or "").strip()
        if notes:
            n_box = ctk.CTkFrame(
                self.body, fg_color=cfg.get_color("bg_main"),
                corner_radius=10, border_width=1, border_color=cfg.get_color("border")
            )
            n_box.pack(fill="x", pady=(0, 16))
            ctk.CTkLabel(
                n_box, text=notes,
                font=("Segoe UI", 12),
                text_color=cfg.get_color("text_main"),
                wraplength=410, justify="center"
            ).pack(padx=14, pady=10)

        ctk.CTkButton(
            self.body, text=t("patch_btn_yes"),
            font=("Segoe UI", 13, "bold"),
            height=44, width=420,
            fg_color=cfg.get_color("accent"),
            hover_color=cfg.get_hover("accent_hover", "accent"),
            text_color="#FFFFFF",
            corner_radius=10,
            command=self._start_download
        ).pack(fill="x", pady=(0, 10))

        ctk.CTkButton(
            self.body, text=t("patch_btn_no_crit"),
            font=("Segoe UI", 11.5),
            height=40, width=420,
            fg_color=cfg.get_color("bg_main"),
            hover_color=cfg.get_hover("card_hover", "bg_main"),
            border_width=1,
            border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_muted"),
            corner_radius=10,
            command=self._show_confirm_decline_step
        ).pack(fill="x")

    def _show_confirm_decline_step(self):
        if self._downloading:
            return
        sound_fx.play_warning()
        self._clear_body()
        self.card.configure(border_color=cfg.get_color("warning"))

        ctk.CTkLabel(
            self.body, text="WARNING", font=("Consolas", 10, "bold"),
            text_color=cfg.get_color("warning")
        ).pack(pady=(2, 8))

        ctk.CTkLabel(
            self.body, text=t("patch_confirm_body"),
            font=("Segoe UI", 13, "bold"),
            text_color=cfg.get_color("text_main"),
            wraplength=430, justify="center"
        ).pack(pady=(0, 18))

        ctk.CTkButton(
            self.body, text=t("patch_btn_yes"),
            font=("Segoe UI", 13, "bold"),
            height=44, width=420,
            fg_color=cfg.get_color("success"),
            hover_color="#059669",
            text_color="#FFFFFF",
            corner_radius=10,
            command=self._start_download
        ).pack(fill="x", pady=(0, 10))

        ctk.CTkButton(
            self.body, text=t("patch_btn_still_no"),
            font=("Segoe UI", 12),
            height=38, width=420,
            fg_color=cfg.get_color("bg_main"),
            hover_color=cfg.get_hover("card_hover", "bg_main"),
            border_width=1,
            border_color=cfg.get_color("danger"),
            text_color=cfg.get_color("danger"),
            corner_radius=10,
            command=self._confirm_decline_for_session
        ).pack(fill="x")

    def _confirm_decline_for_session(self):
        if self._downloading:
            return
        sound_fx.play_click()
        mark_patch_declined_for_session(self.patch_id)
        try:
            if getattr(self.app, "_patch_overlay", None) is self:
                self.app._patch_overlay = None
        except Exception:
            pass
        try:
            if not (getattr(self.app, "_block_overlay", None) and self.app._block_overlay.winfo_exists()):
                from scripts.iso_browser import IsoDownloadBrowserPage
                IsoDownloadBrowserPage.set_all_modal_hidden(False)
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass

    @property
    def is_downloading(self) -> bool:
        return self._downloading

    def _render_downloading_step(self):
        self._clear_body()
        self.card.configure(border_color=cfg.get_color("accent"))

        ctk.CTkLabel(
            self.body, text="PATCH", font=("Consolas", 10, "bold"),
            text_color=cfg.get_color("highlight")
        ).pack(pady=(4, 6))

        ctk.CTkLabel(
            self.body, text=t("patch_boot_updating"),
            font=("Segoe UI", 20, "bold"),
            text_color=cfg.get_color("text_main")
        ).pack(pady=(0, 6))

        self.lbl_status = ctk.CTkLabel(
            self.body, text=t("patch_downloading"),
            font=("Segoe UI", 12),
            text_color=cfg.get_color("highlight"),
            wraplength=420, justify="center"
        )
        self.lbl_status.pack(pady=(0, 14))

        self.prog = ctk.CTkProgressBar(
            self.body, width=410, height=10,
            progress_color=cfg.get_color("accent")
        )
        self.prog.pack(fill="x", pady=(0, 14))
        self.prog.set(0.03)

        self.btn_retry = ctk.CTkButton(
            self.body, text=t("patch_btn_yes"),
            font=("Segoe UI", 12, "bold"),
            height=40,
            fg_color=cfg.get_color("accent"),
            hover_color=cfg.get_hover("accent_hover", "accent"),
            text_color="#FFFFFF",
            corner_radius=9,
            command=self._start_download
        )
        self.btn_later = ctk.CTkButton(
            self.body, text=t("patch_btn_later"),
            font=("Segoe UI", 11.5),
            height=36,
            fg_color=cfg.get_color("bg_main"),
            hover_color=cfg.get_hover("card_hover", "bg_main"),
            border_width=1,
            border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_muted"),
            corner_radius=9,
            command=self._confirm_decline_for_session
        )

    def _start_download(self):
        if self._downloading:
            return
        self._downloading = True
        sound_fx.play_click()
        self._render_downloading_step()

        def _on_prog(v: float):
            def _ui():
                if self.winfo_exists() and self.prog is not None and self.prog.winfo_exists():
                    self.prog.set(max(0.0, min(1.0, v)))
            try:
                self.app.after(0, _ui)
            except Exception:
                pass

        def _on_status(msg: str):
            def _ui():
                if self.winfo_exists() and self.lbl_status is not None and self.lbl_status.winfo_exists():
                    self.lbl_status.configure(text=msg, text_color=cfg.get_color("highlight"))
            try:
                self.app.after(0, _ui)
            except Exception:
                pass

        def _on_done(exe_repl):
            def _finish():
                sound_fx.play_success()
                self.app.after(400, lambda: restart_ps2manager(exe_repl, app=self.app))
            try:
                self.app.after(0, _finish)
            except Exception:
                restart_ps2manager(exe_repl, app=self.app)

        def _on_err(err_msg: str):
            def _fail():
                self._downloading = False
                sound_fx.play_error()
                if self.winfo_exists():
                    if self.lbl_status is not None and self.lbl_status.winfo_exists():
                        self.lbl_status.configure(
                            text=f"{t('error')}: {err_msg}",
                            text_color=cfg.get_color("danger")
                        )
                    if self.btn_retry is not None and self.btn_retry.winfo_exists():
                        self.btn_retry.pack(fill="x", pady=(4, 6))
                    if getattr(self, "btn_later", None) is not None and self.btn_later.winfo_exists():
                        self.btn_later.pack(fill="x", pady=(0, 4))
            try:
                self.app.after(0, _fail)
            except Exception:
                pass

        download_and_apply_patch(self.patch_meta, _on_prog, _on_status, _on_done, _on_err)


class TabMaintenanceView(ctk.CTkFrame):
    """
    Displayed inside the content pane when a tab has been remotely disabled in admin panel.
    Shows: "Em manutenção, será corrigido em breve"
    """

    def __init__(self, master):
        super().__init__(master, fg_color="transparent")
        card = ctk.CTkFrame(
            self, width=480,
            fg_color=cfg.get_color("card_base"),
            corner_radius=14,
            border_width=cfg.get_border_width(),
            border_color=cfg.get_color("warning")
        )
        card.place(relx=0.5, rely=0.5, anchor="center")

        ctk.CTkLabel(
            card, text="MAINTENANCE", font=("Consolas", 10, "bold"),
            text_color=cfg.get_color("warning")
        ).pack(pady=(26, 8))

        self.lbl_msg = ctk.CTkLabel(
            card, text=t("tab_maint_msg"),
            font=("Segoe UI", 18, "bold"),
            text_color=cfg.get_color("text_main"),
            wraplength=420, justify="center"
        )
        self.lbl_msg.pack(padx=30, pady=(0, 10))

        self.lbl_tab = ctk.CTkLabel(
            card, text="",
            font=("Consolas", 11),
            text_color=cfg.get_color("text_muted")
        )
        self.lbl_tab.pack(padx=30, pady=(0, 26))

    def set_tab_label(self, tab_title: str):
        self.lbl_msg.configure(text=t("tab_maint_msg"))
        self.lbl_tab.configure(text=tab_title)


class MyFeedbacksPanel(ctk.CTkFrame):
    """
    Embedded panel inside Settings showing every feedback sent by this user
    and whether the developer replied to it (with the full reply bubble).
    """

    def __init__(self, master, app, compact: bool = True):
        super().__init__(
            master,
            fg_color=cfg.get_color("bg_main"),
            corner_radius=cfg.get_radius("chip"),
            border_width=cfg.get_border_width(),
            border_color=cfg.get_color("border"),
        )
        self.app = app
        self._loading = False
        self._compact = compact

        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", padx=12, pady=(10, 6))

        ctk.CTkLabel(
            hdr, text=t("fb_my_title"),
            font=("Segoe UI", 11.5, "bold"),
            text_color=cfg.get_color("text_main")
        ).pack(side="left")

        self.btn_refresh = ctk.CTkButton(
            hdr, text=t("fb_refresh"), width=74, height=24,
            font=("Segoe UI", 10, "bold"),
            fg_color=cfg.get_color("chip_bg"),
            hover_color=cfg.get_hover("card_hover", "chip_bg"),
            border_width=cfg.get_border_width(),
            border_color=cfg.get_color("border"),
            corner_radius=6,
            command=self.refresh_async
        )
        self.btn_refresh.pack(side="right")

        self.lbl_state = ctk.CTkLabel(
            self, text="", font=("Segoe UI", 10),
            text_color=cfg.get_color("text_muted")
        )
        self.lbl_state.pack(anchor="w", padx=12, pady=(0, 4))

        scroll_h = 175 if compact else 260
        self.list_scroll = ctk.CTkScrollableFrame(
            self, height=scroll_h,
            fg_color="transparent"
        )
        self.list_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 10))

        self._render_items(cfg.data.get("my_feedbacks") or [])
        self.after(120, self.refresh_async)

    def _render_items(self, items: list):
        if not self.winfo_exists() or not self.list_scroll.winfo_exists():
            return
        for w in self.list_scroll.winfo_children():
            try:
                w.destroy()
            except Exception:
                pass

        valid = [it for it in (items or []) if isinstance(it, dict) and str(it.get("message", "")).strip()]
        if not valid:
            ctk.CTkLabel(
                self.list_scroll, text=t("fb_my_empty"),
                font=("Segoe UI", 11),
                text_color=cfg.get_color("text_muted"),
                justify="center"
            ).pack(pady=24, padx=10)
            return

        for fb in valid:
            reply_txt = str(fb.get("reply", "") or "").strip()
            has_reply = bool(reply_txt)
            date_s = str(fb.get("date_str", "") or "").strip()[:16]
            reply_date = str(fb.get("reply_date", "") or "").strip()[:16]
            msg_txt = str(fb.get("message", "") or "").strip()

            card = ctk.CTkFrame(
                self.list_scroll,
                fg_color=cfg.get_color("card_base"),
                corner_radius=8,
                border_width=1,
                border_color=cfg.get_color("success") if has_reply else cfg.get_color("border"),
            )
            card.pack(fill="x", padx=2, pady=4)

            top = ctk.CTkFrame(card, fg_color="transparent")
            top.pack(fill="x", padx=10, pady=(8, 4))

            badge_col = cfg.get_color("success") if has_reply else cfg.get_color("warning")
            badge_txt = t("fb_status_replied") if has_reply else t("fb_status_wait")
            ctk.CTkLabel(
                top, text=badge_txt,
                font=("Segoe UI", 10, "bold"),
                text_color=badge_col
            ).pack(side="left")

            if date_s:
                ctk.CTkLabel(
                    top, text=date_s,
                    font=("Consolas", 9.5),
                    text_color=cfg.get_color("text_muted")
                ).pack(side="right")

            wrap_w = 340 if self._compact else 410
            ctk.CTkLabel(
                card, text=msg_txt,
                font=("Segoe UI", 11),
                text_color=cfg.get_color("text_main"),
                wraplength=wrap_w, justify="left", anchor="w"
            ).pack(fill="x", padx=10, pady=(0, 8))

            if has_reply:
                rep_box = ctk.CTkFrame(
                    card,
                    fg_color=cfg.get_color("bg_main"),
                    corner_radius=7,
                    border_width=1,
                    border_color=cfg.get_color("accent"),
                )
                rep_box.pack(fill="x", padx=10, pady=(0, 9))

                rep_hdr = ctk.CTkFrame(rep_box, fg_color="transparent")
                rep_hdr.pack(fill="x", padx=9, pady=(6, 2))
                ctk.CTkLabel(
                    rep_hdr, text=t("fb_dev_reply"),
                    font=("Segoe UI", 10, "bold"),
                    text_color=cfg.get_color("highlight")
                ).pack(side="left")
                if reply_date:
                    ctk.CTkLabel(
                        rep_hdr, text=reply_date,
                        font=("Consolas", 9),
                        text_color=cfg.get_color("text_muted")
                    ).pack(side="right")

                ctk.CTkLabel(
                    rep_box, text=reply_txt,
                    font=("Segoe UI", 11),
                    text_color=cfg.get_color("text_main"),
                    wraplength=wrap_w - 22, justify="left", anchor="w"
                ).pack(fill="x", padx=9, pady=(0, 7))

    def refresh_async(self):
        if self._loading or not self.winfo_exists():
            return
        self._loading = True
        safe_widget_call(self.lbl_state, "configure", text=t("fb_my_loading"))
        safe_widget_call(self.btn_refresh, "configure", state="disabled")

        def _done(items, online_ok: bool):
            def _ui():
                self._loading = False
                if not self.winfo_exists():
                    return
                safe_widget_call(self.btn_refresh, "configure", state="normal")
                replied_cnt = sum(1 for x in items if str(x.get("reply", "") or "").strip())
                if items:
                    safe_widget_call(
                        self.lbl_state, "configure",
                        text=f"{len(items)} enviado(s) • {replied_cnt} respondido(s)"
                    )
                else:
                    safe_widget_call(self.lbl_state, "configure", text="")
                self._render_items(items)
            try:
                if self.app and self.app.winfo_exists():
                    self.app.after(0, _ui)
            except Exception:
                self._loading = False

        fetch_my_feedbacks_async(_done)


class FeedbackModal(ctk.CTkToplevel):
    """
    Dialog launched from Settings -> 'Enviar Feedback'.
    Includes TWO tabs: 'Enviar Novo' and 'Meus Feedbacks' (showing all sent feedbacks + Dev replies).
    """

    def __init__(self, app, on_sent=None):
        super().__init__(app)
        prepare_modal_window(self)
        self.app = app
        self._on_sent = on_sent
        self.title(t("fb_title"))
        self.resizable(False, False)
        self.configure(fg_color=cfg.get_color("bg_main"))
        self.transient(app)
        apply_window_icon(self)
        self.after(60, lambda: apply_window_icon(self))

        card = ctk.CTkFrame(
            self, fg_color=cfg.get_color("card_base"),
            corner_radius=12,
            border_width=cfg.get_border_width(),
            border_color=cfg.get_color("border")
        )
        card.pack(fill="both", expand=True, padx=16, pady=16)

        hdr = ctk.CTkFrame(card, fg_color="transparent")
        hdr.pack(fill="x", padx=18, pady=(14, 8))
        ctk.CTkLabel(
            hdr, text=t("fb_title"),
            font=("Segoe UI", 16, "bold"),
            text_color=cfg.get_color("text_main")
        ).pack(side="left")

        tab_bar = ctk.CTkFrame(card, fg_color=cfg.get_color("bg_main"), corner_radius=8)
        tab_bar.pack(fill="x", padx=18, pady=(0, 10))
        tab_bar.grid_columnconfigure((0, 1), weight=1)

        self.btn_tab_send = ctk.CTkButton(
            tab_bar, text=t("fb_tab_send"), height=30,
            font=("Segoe UI", 11, "bold"), corner_radius=7,
            command=lambda: self._switch_tab("send")
        )
        self.btn_tab_send.grid(row=0, column=0, sticky="ew", padx=3, pady=3)

        self.btn_tab_hist = ctk.CTkButton(
            tab_bar, text=t("fb_tab_history"), height=30,
            font=("Segoe UI", 11, "bold"), corner_radius=7,
            command=lambda: self._switch_tab("hist")
        )
        self.btn_tab_hist.grid(row=0, column=1, sticky="ew", padx=3, pady=3)

        self.body = ctk.CTkFrame(card, fg_color="transparent")
        self.body.pack(fill="both", expand=True)

        # Tab 1: Send new feedback
        self.send_frame = ctk.CTkFrame(self.body, fg_color="transparent")
        ctk.CTkLabel(
            self.send_frame, text=t("fb_sub"),
            font=("Segoe UI", 11),
            text_color=cfg.get_color("text_muted"),
            wraplength=460, justify="left"
        ).pack(anchor="w", padx=18, pady=(0, 8))

        self.txt = ctk.CTkTextbox(
            self.send_frame, height=175,
            font=("Segoe UI", 12),
            fg_color=cfg.get_color("bg_main"),
            text_color=cfg.get_color("text_main"),
            border_width=1,
            border_color=cfg.get_color("border"),
            corner_radius=8
        )
        self.txt.pack(fill="both", expand=True, padx=18, pady=(0, 8))

        self.lbl_err = ctk.CTkLabel(
            self.send_frame, text="", font=("Segoe UI", 10, "bold"),
            text_color=cfg.get_color("danger")
        )
        self.lbl_err.pack(anchor="w", padx=18, pady=(0, 4))

        btn_row = ctk.CTkFrame(self.send_frame, fg_color="transparent")
        btn_row.pack(fill="x", padx=18, pady=(0, 14))

        ctk.CTkButton(
            btn_row, text=t("btn_cancel"), width=110, height=36,
            fg_color=cfg.get_color("chip_bg"),
            hover_color=cfg.get_hover("card_hover", "chip_bg"),
            border_width=cfg.get_border_width(), border_color=cfg.get_color("border"),
            corner_radius=8, command=self.destroy
        ).pack(side="left")

        self.btn_send = ctk.CTkButton(
            btn_row, text=t("fb_send_btn"), height=36,
            font=("Segoe UI", 12, "bold"),
            fg_color=cfg.get_color("accent"),
            hover_color=cfg.get_hover("accent_hover", "accent"),
            text_color="#FFFFFF",
            corner_radius=8, command=self._submit
        )
        self.btn_send.pack(side="right", fill="x", expand=True, padx=(10, 0))

        # Tab 2: History & Dev Replies
        self.hist_frame = ctk.CTkFrame(self.body, fg_color="transparent")
        self.my_fb_panel = MyFeedbacksPanel(self.hist_frame, app, compact=False)
        self.my_fb_panel.pack(fill="both", expand=True, padx=18, pady=(0, 14))

        self._switch_tab("send")
        reveal_modal_window(self, app, 540, 440, grab=True)
        self.txt.focus_set()

    def _switch_tab(self, which: str):
        if which == "send":
            self.hist_frame.pack_forget()
            self.send_frame.pack(fill="both", expand=True)
            self.btn_tab_send.configure(fg_color=cfg.get_color("accent"), text_color="#FFFFFF")
            self.btn_tab_hist.configure(fg_color="transparent", text_color=cfg.get_color("text_muted"))
        else:
            self.send_frame.pack_forget()
            self.hist_frame.pack(fill="both", expand=True)
            self.btn_tab_hist.configure(fg_color=cfg.get_color("accent"), text_color="#FFFFFF")
            self.btn_tab_send.configure(fg_color="transparent", text_color=cfg.get_color("text_muted"))
            self.my_fb_panel.refresh_async()

    def _submit(self):
        msg = self.txt.get("1.0", "end").strip()
        if not msg:
            sound_fx.play_warning()
            self.lbl_err.configure(text=t("fb_empty_err"))
            return
        sound_fx.play_click()
        self.btn_send.configure(state="disabled", text=t("fb_sending"))
        self.lbl_err.configure(text="")

        def _done(ok: bool, err: str):
            def _ui():
                if not self.winfo_exists():
                    return
                if ok:
                    sound_fx.play_success()
                    try:
                        if callable(self._on_sent):
                            self._on_sent()
                    except Exception:
                        pass
                    self.destroy()
                    NotificationPopup(self.app, t("fb_sent_ok"), "success")
                else:
                    sound_fx.play_error()
                    self.btn_send.configure(state="normal", text=t("fb_send_btn"))
                    self.lbl_err.configure(text=f"{t('fb_send_err')} ({err})")
            self.app.after(0, _ui)

        send_feedback_async(msg, _done)


# ==============================================================================
# NORMAL / OPERATIONAL ERROR DIALOG ("O programa respondeu com isso:" + Fechar)
# ==============================================================================

_NORM_ERR_LOCK = threading.Lock()
_NORM_ERR_OPEN = False


class NormalErrorDialog(ctk.CTkToplevel):
    """
    Clean non-critical error dialog shown for normal operational/validation errors
    (e.g. invalid PS1 CUE/BIN/VCD file, disk full, missing file, cancelled transfer).
    Header: "O programa respondeu com isso:" + exact message + ONLY ONE button: "Fechar".
    """

    def __init__(self, app, source: str, message: str):
        super().__init__(app)
        prepare_modal_window(self)
        self.app = app
        self.title(t("norm_err_title"))
        self.resizable(False, False)
        self.configure(fg_color=cfg.get_color("bg_main"))
        try:
            self.transient(app)
        except Exception:
            pass
        apply_window_icon(self)
        self.protocol("WM_DELETE_WINDOW", self._close)

        card = ctk.CTkFrame(
            self,
            fg_color=cfg.get_color("card_base"),
            corner_radius=12,
            border_width=2,
            border_color=cfg.get_color("warning"),
        )
        card.pack(fill="both", expand=True, padx=16, pady=16)

        hdr = ctk.CTkFrame(card, fg_color="transparent")
        hdr.pack(fill="x", padx=20, pady=(16, 4))
        ctk.CTkFrame(hdr, width=4, height=20, fg_color=cfg.get_color("warning"), corner_radius=2).pack(side="left", padx=(0, 10))
        ctk.CTkLabel(
            hdr, text=t("norm_err_title"),
            font=("Segoe UI", 15, "bold"),
            text_color=cfg.get_color("text_main"),
            wraplength=400, justify="left"
        ).pack(side="left", fill="x", expand=True)

        if source:
            ctk.CTkLabel(
                card, text=source,
                font=("Consolas", 10),
                text_color=cfg.get_color("text_muted")
            ).pack(anchor="w", padx=20, pady=(0, 6))

        msg_box = ctk.CTkTextbox(
            card, height=110,
            font=("Segoe UI", 12),
            fg_color=cfg.get_color("bg_main"),
            text_color=cfg.get_color("text_main"),
            border_width=1,
            border_color=cfg.get_color("border"),
            corner_radius=8
        )
        msg_box.pack(fill="both", expand=True, padx=20, pady=(0, 12))
        msg_box.insert("1.0", str(message or "").strip()[:2000])
        msg_box.configure(state="disabled")

        ctk.CTkButton(
            card, text=t("btn_close"), height=38,
            font=("Segoe UI", 12.5, "bold"),
            fg_color=cfg.get_color("accent"),
            hover_color=cfg.get_hover("accent_hover", "accent"),
            text_color="#FFFFFF",
            corner_radius=8,
            command=self._close
        ).pack(fill="x", padx=20, pady=(0, 16))

        reveal_modal_window(self, app, 480, 280, grab=True)
        self.after(80, lambda: apply_window_icon(self))

    def _close(self):
        global _NORM_ERR_OPEN
        sound_fx.play_click()
        with _NORM_ERR_LOCK:
            _NORM_ERR_OPEN = False
        try:
            self.grab_release()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass


def show_normal_error(app, source: str, error_obj):
    """
    Displays a normal operational error popup:
    "O programa respondeu com isso:" + error text + ONLY "Fechar" button.
    Never triggers crash reporting or admin panel crash upload!
    """
    global _NORM_ERR_OPEN
    msg = str(error_obj or "").strip()
    if not msg:
        msg = "Operação não pôde ser concluída."
    sys_logger.log(f"[{source}] {msg}", "WARN", component="OP_ERR")

    with _NORM_ERR_LOCK:
        if _NORM_ERR_OPEN:
            return
        _NORM_ERR_OPEN = True

    def _open():
        global _NORM_ERR_OPEN
        try:
            if app is not None and hasattr(app, "winfo_exists") and app.winfo_exists():
                sound_fx.play_warning()
                NormalErrorDialog(app, source, msg)
                return
        except Exception:
            pass
        try:
            if sys.platform == "win32":
                ctypes.windll.user32.MessageBoxW(
                    0, f"{t('norm_err_title')}\n\n{msg[:800]}", source or "PS2Manager", 0x30 | 0x40000
                )
        except Exception:
            pass
        finally:
            with _NORM_ERR_LOCK:
                _NORM_ERR_OPEN = False

    if app is not None and hasattr(app, "after"):
        try:
            app.after(0, _open)
        except Exception:
            _open()
    else:
        _open()


def handle_operation_error(app, source: str, error_obj, tb_text: str = ""):
    """
    Smart router for all tool/page worker errors:
    - Operational/validation/file/media errors -> NormalErrorDialog ("O programa respondeu com isso:" + Fechar)
    - Real unexpected bugs -> CriticalErrorReportDialog ("Deseja enviar esse erro para conserto?")
    """
    if is_stale_tk_error(error_obj):
        sys_logger.log(f"Ignored stale widget TclError from {source}: {error_obj}", "WARN", "UI_GUARD")
        return
    if is_normal_operational_error(error_obj, source):
        show_normal_error(app, source, error_obj)
        return
    report_critical_error(app, source, error_obj, tb_text=tb_text, is_fatal=False)


# ==============================================================================
# CRITICAL ERROR REPORTER ("Deseja enviar esse erro para conserto?")
# ==============================================================================

_CRASH_MODAL_LOCK = threading.Lock()
_CRASH_MODAL_OPEN = False
_LAST_CRASH_SIG = ("", 0.0)


def send_crash_report_sync(
    source: str,
    summary: str,
    full_log: str,
    error_type: str = "critical_function",
    active_tab: str = "",
    timeout: int = 10,
) -> tuple[bool, str]:
    """Remote crash upload database is disabled in the open-source build."""
    return False, "Remote database is disabled in this open-source build."


def send_crash_report_async(
    source: str,
    summary: str,
    full_log: str,
    error_type: str = "critical_function",
    active_tab: str = "",
    cb_done=None,
):
    def _w():
        ok, err = send_crash_report_sync(source, summary, full_log, error_type, active_tab)
        if cb_done:
            cb_done(ok, err)

    threading.Thread(target=_w, name="PS2Manager-CrashUpload", daemon=True).start()


class CriticalErrorReportDialog(ctk.CTkToplevel):
    """
    Modal shown ONLY on critical program crashes or critical function failures.
    Asks: "Deseja enviar esse erro para conserto?" with Sim / Não buttons.
    """

    def __init__(self, app, source: str, summary: str, full_log: str, is_fatal: bool = False):
        super().__init__(app)
        prepare_modal_window(self)
        self.app = app
        self.source = source
        self.summary = summary
        self.full_log = full_log
        self.is_fatal = is_fatal
        self._sending = False

        self.title(t("crash_prompt_title"))
        self.resizable(False, False)
        self.configure(fg_color=cfg.get_color("bg_main"))
        try:
            self.transient(app)
        except Exception:
            pass
        apply_window_icon(self)
        self.protocol("WM_DELETE_WINDOW", self._on_no)

        card = ctk.CTkFrame(
            self,
            fg_color=cfg.get_color("card_base"),
            corner_radius=12,
            border_width=2,
            border_color=cfg.get_color("danger"),
        )
        card.pack(fill="both", expand=True, padx=16, pady=16)

        hdr = ctk.CTkFrame(card, fg_color="transparent")
        hdr.pack(fill="x", padx=20, pady=(18, 6))
        ctk.CTkFrame(hdr, width=4, height=22, fg_color=cfg.get_color("danger"), corner_radius=2).pack(side="left", padx=(0, 10))
        ctk.CTkLabel(
            hdr, text=t("crash_prompt_q"),
            font=("Segoe UI", 16, "bold"),
            text_color=cfg.get_color("text_main"),
            wraplength=420, justify="left"
        ).pack(side="left", fill="x", expand=True)

        ctk.CTkLabel(
            card, text=t("crash_prompt_sub"),
            font=("Segoe UI", 11),
            text_color=cfg.get_color("text_muted"),
            wraplength=445, justify="left"
        ).pack(anchor="w", padx=20, pady=(0, 10))

        err_box = ctk.CTkTextbox(
            card, height=96,
            font=("Consolas", 10),
            fg_color=cfg.get_color("bg_main"),
            text_color=cfg.get_color("danger"),
            border_width=1,
            border_color=cfg.get_color("border"),
            corner_radius=8
        )
        err_box.pack(fill="both", expand=True, padx=20, pady=(0, 8))
        preview_txt = f"[{source}]\n{summary}"
        err_box.insert("1.0", preview_txt[:900])
        err_box.configure(state="disabled")

        self.lbl_status = ctk.CTkLabel(
            card, text="", font=("Segoe UI", 10, "bold"),
            text_color=cfg.get_color("highlight")
        )
        self.lbl_status.pack(anchor="w", padx=20, pady=(0, 6))

        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.pack(fill="x", padx=20, pady=(0, 16))
        btn_row.grid_columnconfigure((0, 1), weight=1)

        self.btn_no = ctk.CTkButton(
            btn_row, text=t("btn_no"), height=38,
            font=("Segoe UI", 12, "bold"),
            fg_color=cfg.get_color("chip_bg"),
            hover_color=cfg.get_hover("card_hover", "chip_bg"),
            border_width=cfg.get_border_width(),
            border_color=cfg.get_color("border"),
            text_color=cfg.get_color("text_main"),
            corner_radius=8, command=self._on_no
        )
        self.btn_no.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.btn_yes = ctk.CTkButton(
            btn_row, text=t("btn_yes"), height=38,
            font=("Segoe UI", 12, "bold"),
            fg_color=cfg.get_color("danger"),
            hover_color="#B91C1C",
            text_color="#FFFFFF",
            corner_radius=8, command=self._on_yes
        )
        self.btn_yes.grid(row=0, column=1, sticky="ew", padx=(6, 0))

        reveal_modal_window(self, app, 520, 330, grab=True)
        self.after(90, lambda: apply_window_icon(self))

    def _release_lock_and_close(self):
        global _CRASH_MODAL_OPEN
        with _CRASH_MODAL_LOCK:
            _CRASH_MODAL_OPEN = False
        try:
            self.grab_release()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass

    def _on_no(self):
        if self._sending:
            return
        sound_fx.play_click()
        self._release_lock_and_close()

    def _on_yes(self):
        if self._sending:
            return
        self._sending = True
        sound_fx.play_click()
        self.btn_yes.configure(state="disabled", text=t("crash_sending"))
        self.btn_no.configure(state="disabled")
        self.lbl_status.configure(text=t("crash_sending"), text_color=cfg.get_color("highlight"))
        self.update_idletasks()

        err_type = "app_crash" if self.is_fatal else "critical_function"

        def _done(ok: bool, err: str):
            def _ui():
                if not self.winfo_exists():
                    self._release_lock_and_close()
                    return
                if ok:
                    sound_fx.play_success()
                    self._release_lock_and_close()
                    if not self.is_fatal and self.app and self.app.winfo_exists():
                        NotificationPopup(self.app, t("crash_sent_ok"), "success")
                else:
                    self._sending = False
                    sound_fx.play_error()
                    self.btn_yes.configure(state="normal", text=t("btn_yes"))
                    self.btn_no.configure(state="normal")
                    self.lbl_status.configure(
                        text=f"{t('crash_sent_err')} ({err})",
                        text_color=cfg.get_color("danger")
                    )
            try:
                if self.winfo_exists():
                    self.after(0, _ui)
                else:
                    self._release_lock_and_close()
            except Exception:
                self._release_lock_and_close()

        send_crash_report_async(
            self.source, self.summary, self.full_log,
            error_type=err_type, active_tab=sys_logger.active_tab, cb_done=_done
        )


def report_critical_error(
    app,
    source: str,
    error_obj,
    tb_text: str = "",
    is_fatal: bool = False,
):
    """
    Logs a detailed critical error block (------ERRO AQUI------- ... ------FIM DO ERRO-------)
    and prompts the user: 'Deseja enviar esse erro para conserto?' (Sim / Não).
    """
    global _CRASH_MODAL_OPEN, _LAST_CRASH_SIG

    # Ignore harmless destroyed-widget TclErrors (e.g. background progress tick during UI rebuild/shutdown)
    if not is_fatal and (
        is_stale_tk_error(error_obj)
        or ("tclerror" in str(source or "").lower() and is_stale_tk_error(tb_text))
    ):
        sys_logger.log(f"Ignored stale widget TclError from {source}: {error_obj}", "WARN", "UI_GUARD")
        return

    # Operational / validation / file / media errors MUST NOT trigger the critical crash prompt!
    # Show clean "O programa respondeu com isso:" modal with ONLY a "Fechar" button instead.
    if not is_fatal and is_normal_operational_error(error_obj, source):
        show_normal_error(app, source, error_obj)
        return

    summary = str(error_obj or "Erro crítico inesperado").strip()
    if not tb_text and isinstance(error_obj, BaseException):
        tb_text = "".join(traceback.format_exception(type(error_obj), error_obj, error_obj.__traceback__))

    full_log = sys_logger.build_critical_report_log(source, summary, tb_text)

    now = time.monotonic()
    sig_key = f"{source}:{summary[:120]}"
    with _CRASH_MODAL_LOCK:
        if not is_fatal:
            if _CRASH_MODAL_OPEN:
                return
            if _LAST_CRASH_SIG[0] == sig_key and (now - _LAST_CRASH_SIG[1]) < 4.0:
                return
        _LAST_CRASH_SIG = (sig_key, now)
        _CRASH_MODAL_OPEN = True

    def _open_dialog():
        try:
            if app is not None and hasattr(app, "winfo_exists") and app.winfo_exists():
                sound_fx.play_critical_error()
                dlg = CriticalErrorReportDialog(app, source, summary, full_log, is_fatal=is_fatal)
                if is_fatal:
                    app.wait_window(dlg)
                return
        except Exception:
            pass

        # Fallback when CTk window isn't available (e.g. fatal startup crash)
        global _CRASH_MODAL_OPEN
        try:
            if sys.platform == "win32":
                # MB_YESNO (0x04) | MB_ICONERROR (0x10) | MB_TOPMOST (0x40000)
                body = f"{t('crash_prompt_q')}\n\n[{source}]\n{summary[:400]}"
                res = ctypes.windll.user32.MessageBoxW(0, body, t("crash_prompt_title"), 0x04 | 0x10 | 0x40000)
                if res == 6:  # IDYES
                    send_crash_report_sync(
                        source, summary, full_log,
                        error_type="app_crash" if is_fatal else "critical_function",
                        active_tab=sys_logger.active_tab,
                    )
        except Exception:
            pass
        finally:
            with _CRASH_MODAL_LOCK:
                _CRASH_MODAL_OPEN = False

    if is_fatal:
        _open_dialog()
    elif app is not None and hasattr(app, "after"):
        try:
            app.after(0, _open_dialog)
        except Exception:
            _open_dialog()
    else:
        _open_dialog()


class PatchStatusPanel(ctk.CTkFrame):
    """
    Embedded panel inside Settings displaying:
    - Current active patch version (or Original/Base)
    - Downloaded patches history list
    - Pending patch available on server (with 1-click install button if pending)
    """

    def __init__(self, master, app):
        super().__init__(
            master,
            fg_color=cfg.get_color("bg_main"),
            corner_radius=cfg.get_radius("chip"),
            border_width=cfg.get_border_width(),
            border_color=cfg.get_color("border"),
        )
        self.app = app
        self._checking = False
        self._pending_meta = None

        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", padx=12, pady=(10, 6))
        ctk.CTkLabel(
            hdr, text=t("patch_st_title"),
            font=("Segoe UI", 11.5, "bold"),
            text_color=cfg.get_color("highlight"),
        ).pack(side="left")

        self.btn_check = ctk.CTkButton(
            hdr, text=t("fb_refresh"), width=74, height=24,
            font=("Segoe UI", 10, "bold"),
            fg_color=cfg.get_color("chip_bg"),
            hover_color=cfg.get_hover("card_hover", "chip_bg"),
            border_width=cfg.get_border_width(),
            border_color=cfg.get_color("border"),
            corner_radius=6,
            command=self.refresh_async,
        )
        self.btn_check.pack(side="right")

        def _make_row(label_text: str):
            r = ctk.CTkFrame(self, fg_color="transparent")
            r.pack(fill="x", padx=12, pady=2)
            ctk.CTkLabel(
                r, text=label_text, font=("Segoe UI", 10.5, "bold"),
                text_color=cfg.get_color("text_muted"), anchor="w",
            ).pack(side="left")
            val_lbl = ctk.CTkLabel(
                r, text="-", font=("Consolas", 10.5, "bold"),
                text_color=cfg.get_color("text_main"), anchor="e",
            )
            val_lbl.pack(side="right")
            return val_lbl

        self.lbl_current = _make_row(t("patch_st_current"))
        self.lbl_downloaded = _make_row(t("patch_st_downloaded"))
        self.lbl_pending = _make_row(t("patch_st_pending"))

        self.btn_install_pending = ctk.CTkButton(
            self, text=t("patch_st_install_now"), height=30,
            font=("Segoe UI", 11, "bold"),
            fg_color=cfg.get_color("accent"),
            hover_color=cfg.get_hover("accent_hover", "accent"),
            text_color="#FFFFFF",
            corner_radius=cfg.get_radius("button"),
            command=self._install_pending,
        )
        self._bottom_spacer = ctk.CTkFrame(self, height=8, fg_color="transparent")
        self._bottom_spacer.pack(fill="x")

        self.render_local()
        self.after(200, self.refresh_async)

    def render_local(self):
        if not self.winfo_exists():
            return
        st = get_patch_status_summary()
        cur_pv = int(st.get("current", 0) or 0)
        dl_list = st.get("downloaded") or []
        pend_pv = int(st.get("pending", 0) or 0)
        self._pending_meta = st.get("pending_meta")

        cur_txt = f"Patch {cur_pv}" if cur_pv > 0 else t("patch_st_base")
        dl_txt = ", ".join(f"P{v}" for v in dl_list) if dl_list else t("patch_st_none")
        if pend_pv > 0:
            pend_txt = f"Patch {pend_pv}"
            pend_col = cfg.get_color("warning")
        else:
            pend_txt = t("patch_st_uptodate")
            pend_col = cfg.get_color("success")

        safe_widget_call(self.lbl_current, "configure", text=cur_txt, text_color=cfg.get_color("success") if cur_pv > 0 else cfg.get_color("text_main"))
        safe_widget_call(self.lbl_downloaded, "configure", text=dl_txt, text_color=cfg.get_color("highlight") if dl_list else cfg.get_color("text_muted"))
        safe_widget_call(self.lbl_pending, "configure", text=pend_txt, text_color=pend_col)

        try:
            if pend_pv > 0 and isinstance(self._pending_meta, dict):
                self.btn_install_pending.configure(text=f"{t('patch_st_install_now')} (Patch {pend_pv})")
                if not self.btn_install_pending.winfo_ismapped():
                    self.btn_install_pending.pack(before=self._bottom_spacer, fill="x", padx=12, pady=(6, 2))
            else:
                if self.btn_install_pending.winfo_ismapped():
                    self.btn_install_pending.pack_forget()
        except Exception:
            pass

    def _install_pending(self):
        pm = self._pending_meta
        if not isinstance(pm, dict):
            return
        sound_fx.play_click()
        try:
            with _SESSION_DECLINED_LOCK:
                _SESSION_DECLINED_PATCH_IDS.discard(int(pm.get("id", 0) or 0))
            if self.app and self.app.winfo_exists():
                ov = getattr(self.app, "_patch_overlay", None)
                if ov is not None and ov.winfo_exists() and ov.is_downloading:
                    ov.lift()
                    return
                if ov is not None and ov.winfo_exists():
                    ov.destroy()
                self.app._patch_overlay = MandatoryPatchOverlay(self.app, pm)
                self.app._patch_overlay.place(relx=0.0, rely=0.0, relwidth=1.0, relheight=1.0)
                self.app._patch_overlay.lift()
        except Exception:
            pass

    def refresh_async(self):
        if self._checking or not self.winfo_exists():
            return
        self._checking = True
        safe_widget_call(self.btn_check, "configure", state="disabled")

        def _worker():
            try:
                fetch_latest_patch_for_version_sync(timeout=6)
            except Exception:
                pass
            def _ui():
                self._checking = False
                if not self.winfo_exists():
                    return
                safe_widget_call(self.btn_check, "configure", state="normal")
                self.render_local()
            try:
                if self.app and self.app.winfo_exists():
                    self.app.after(0, _ui)
            except Exception:
                self._checking = False

        threading.Thread(target=_worker, name="PS2Manager-PatchStatusCheck", daemon=True).start()


def _install_frozen_settings_feedback_enhancer():
    """
    Enhances SettingsPage inside already-compiled PS2Manager.exe instances (via live_patch)
    so the 'Meus Feedbacks & Respostas' panel appears directly inside Settings even without
    recompiling PS2Manager.exe!
    """
    main_mod = sys.modules.get("__main__")
    if main_mod is None:
        return
    sp_cls = getattr(main_mod, "SettingsPage", None)
    if sp_cls is None or getattr(sp_cls, "_has_native_fb_panel", False) or getattr(sp_cls, "_ps2m_fb_patched", False):
        return

    orig_init = sp_cls.__init__
    orig_open_fb = getattr(sp_cls, "open_feedback", None)
    orig_refresh = getattr(sp_cls, "refresh", None)

    def _find_fb_container(widget):
        try:
            for ch in widget.winfo_children():
                if isinstance(ch, ctk.CTkButton):
                    try:
                        if str(ch.cget("text") or "").strip() == t("fb_btn"):
                            return widget, ch
                    except Exception:
                        pass
                found = _find_fb_container(ch)
                if found[0] is not None:
                    return found
        except Exception:
            pass
        return None, None

    def _patched_init(self, master, app):
        orig_init(self, master, app)
        try:
            parent_frm, fb_btn = _find_fb_container(self)
            if parent_frm is not None and not hasattr(self, "my_fb_panel"):
                self.my_fb_panel = MyFeedbacksPanel(parent_frm, app, compact=True)
                try:
                    self.my_fb_panel.pack(after=fb_btn, fill="x", padx=14, pady=(6, 10))
                except Exception:
                    self.my_fb_panel.pack(fill="x", padx=14, pady=(6, 10))
        except Exception:
            pass

    def _patched_open_fb(self):
        sound_fx.play_click()
        def _on_sent():
            try:
                p = getattr(self, "my_fb_panel", None)
                if p is not None and p.winfo_exists():
                    p.refresh_async()
            except Exception:
                pass
        FeedbackModal(self.app, on_sent=_on_sent)

    def _patched_refresh(self):
        if callable(orig_refresh):
            try:
                orig_refresh(self)
            except Exception:
                pass
        try:
            p = getattr(self, "my_fb_panel", None)
            if p is not None and p.winfo_exists():
                p.refresh_async()
        except Exception:
            pass

    sp_cls.__init__ = _patched_init
    if orig_open_fb is not None:
        sp_cls.open_feedback = _patched_open_fb
    sp_cls.refresh = _patched_refresh
    sp_cls._ps2m_fb_patched = True


def _install_frozen_v4_ui_upgrade():
    """
    Upgrades already-compiled frozen PS2Manager.exe instances (via live_patch) BEFORE
    MainApp() instantiates so they receive the full V4 non-AI workstation UI,
    grouped scrollable sidebar, Archive Installer tab (.ZIP/.7z/.RAR), multi-variant
    PS2 startup sound, and removal of the discontinued VER rollback button.
    """
    main_mod = sys.modules.get("__main__")
    if main_mod is None:
        return

    # 1. Strip discontinued VER rollback button inside frozen SettingsPage
    sp_cls = getattr(main_mod, "SettingsPage", None)
    if sp_cls is not None and not getattr(sp_cls, "_ps2m_v4_nover", False):
        orig_sp_init = sp_cls.__init__

        def _strip_ver_btn(widget):
            try:
                ver_txt = t("ver_btn")
                for ch in list(widget.winfo_children()):
                    if isinstance(ch, ctk.CTkButton):
                        try:
                            bt = str(ch.cget("text") or "").strip()
                            if bt == ver_txt or "/VER" in bt:
                                ch.destroy()
                                continue
                        except Exception:
                            pass
                    _strip_ver_btn(ch)
            except Exception:
                pass

        def _sp_init_v4(self, master, app):
            orig_sp_init(self, master, app)
            _strip_ver_btn(self)
            try:
                if not hasattr(self, "open_beta_options"):
                    from scripts.ui_beta_menu import open_beta_options_modal
                    self.open_beta_options = lambda: (sound_fx.play_click(), open_beta_options_modal(self.app))
                    # Inject Beta Options button into frozen SettingsPage right column
                    for ch in self.winfo_children():
                        if isinstance(ch, ctk.CTkScrollableFrame):
                            # Look for right-hand scroll column containing roadmap/feedback buttons
                            if any(
                                isinstance(gc, ctk.CTkButton) and str(gc.cget("text") or "").strip() == t("fb_btn")
                                for gc in ch.winfo_children()
                            ):
                                ctk.CTkButton(
                                    ch, text=t("beta_open_btn"), font=("Segoe UI Semibold", 11),
                                    fg_color=cfg.get_color("accent"), hover_color=cfg.get_hover("accent_hover", "accent"),
                                    text_color="#FFFFFF", height=34, corner_radius=cfg.get_radius("button"),
                                    command=self.open_beta_options,
                                ).pack(fill="x", padx=14, pady=(4, 6))
                                break
            except Exception:
                pass

        sp_cls.__init__ = _sp_init_v4
        sp_cls._ps2m_v4_nover = True

    # 2. Upgrade frozen MainApp shell to V4 native workstation UI + Studio Beta UI + Archive Installer tab
    app_cls = getattr(main_mod, "MainApp", None)
    if app_cls is None or getattr(app_cls, "_PS2M_V4_NATIVE", False) or getattr(app_cls, "_ps2m_v4_upgraded", False):
        return

    try:
        from scripts.ui_v4_shell import (
            build_v4_main_ui_inner,
            v4_show_tab,
            v4_update_sidebar_status,
        )
        from scripts.ui_studio_beta import (
            build_studio_beta_shell,
            studio_show_tab,
            studio_update_status,
            toggle_studio_command_palette,
        )
    except Exception:
        return

    orig_init = app_cls.__init__
    orig_busy = getattr(app_cls, "is_tab_busy", None)

    def _v4_init(self):
        orig_init(self)
        try:
            self.bind_all("<Control-k>", lambda _e: toggle_studio_command_palette(self) if (getattr(self, "_studio_beta_active", False) or cfg.beta_keyboard_shortcuts()) else None)
            self.after(140, sound_fx.play_startup)
        except Exception:
            pass

    def _v4_build_inner(self, old_cur_key):
        if cfg.is_beta_studio_ui():
            build_studio_beta_shell(self, old_cur_key)
        else:
            build_v4_main_ui_inner(
                self,
                old_cur_key,
                {
                    "GamesPage": getattr(main_mod, "GamesPage"),
                    "UnifiedInstallPage": getattr(main_mod, "UnifiedInstallPage"),
                    "SettingsPage": getattr(main_mod, "SettingsPage"),
                },
            )

    def _v4_show_dispatch(self, k, play_snd=True):
        if getattr(self, "_studio_beta_active", False):
            studio_show_tab(self, k, play_snd=play_snd)
        else:
            v4_show_tab(self, k, play_snd=play_snd)

    def _v4_status_dispatch(self, usb_count: int):
        if getattr(self, "_studio_beta_active", False):
            studio_update_status(self, usb_count)
        else:
            v4_update_sidebar_status(self, usb_count)

    def _v4_is_tab_busy(self, tab_key: str) -> bool:
        if tab_key == "archive_install" and getattr(self, "active_transfers", 0) > 0:
            return True
        if callable(orig_busy):
            return bool(orig_busy(self, tab_key))
        return False

    app_cls.__init__ = _v4_init
    app_cls._build_main_ui_inner = _v4_build_inner
    app_cls.show = _v4_show_dispatch
    app_cls._update_sidebar_status = _v4_status_dispatch
    app_cls.enter_more_tools = lambda self, play_snd=True: None
    app_cls.exit_more_tools = lambda self: self.show("dash", play_snd=False)
    app_cls.is_tab_busy = _v4_is_tab_busy
    app_cls._ps2m_v4_upgraded = True
