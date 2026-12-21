from __future__ import annotations

import glob
import os
import platform
import plistlib
import re
import shlex
import shutil
import stat
import struct
import subprocess
import sys
import time

import psutil

PLATFORM_KEY = "macos"
DEFAULT_APA_PLACEHOLDER = "/dev/rdisk2"
PCSX2_FILETYPES = [("PCSX2 Application", "*.app"), ("All Files", "*")]


def get_app_data_dir() -> str:
    d = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "PS2Manager")
    os.makedirs(d, exist_ok=True)
    return d


def get_desktop_dir() -> str:
    d = os.path.join(os.path.expanduser("~"), "Desktop")
    os.makedirs(d, exist_ok=True)
    return d


def get_os_display_name() -> str:
    try:
        p1 = subprocess.run(["sw_vers", "-productName"], capture_output=True, text=True, timeout=3)
        p2 = subprocess.run(["sw_vers", "-productVersion"], capture_output=True, text=True, timeout=3)
        if p1.returncode == 0 and p2.returncode == 0:
            return f"{p1.stdout.strip()} {p2.stdout.strip()}".strip()
    except Exception:
        pass
    ver = platform.mac_ver()[0] if hasattr(platform, "mac_ver") else ""
    return f"macOS {ver}".strip() if ver else f"macOS {platform.release()}"


def get_cpu_name() -> str:
    name = ""
    try:
        r = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True, timeout=3)
        if r.returncode == 0 and r.stdout.strip():
            name = r.stdout.strip()
    except Exception:
        pass
    if not name:
        name = (platform.processor() or platform.machine() or "Apple CPU").strip()
    name = " ".join(name.split())
    try:
        phys = psutil.cpu_count(logical=False) or 0
        logi = psutil.cpu_count(logical=True) or 0
        if phys and logi:
            return f"{name} ({phys}C/{logi}T)"
        if logi:
            return f"{name} ({logi}T)"
    except Exception:
        pass
    return name


def get_gpu_name() -> str:
    try:
        r = subprocess.run(["system_profiler", "SPDisplaysDataType", "-json"], capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.strip():
            import json
            data = json.loads(r.stdout)
            gpus = []
            for item in data.get("SPDisplaysDataType", []):
                mdl = item.get("sppci_model") or item.get("_name")
                if mdl and mdl not in gpus:
                    gpus.append(str(mdl))
            if gpus:
                return " / ".join(gpus[:2])
    except Exception:
        pass
    return "Apple Graphics"


def get_screen_resolution() -> str:
    try:
        r = subprocess.run(["system_profiler", "SPDisplaysDataType"], capture_output=True, text=True, timeout=5)
        if r.returncode == 0:
            m = re.search(r"Resolution:\s*(\d+)\s*x\s*(\d+)", r.stdout)
            if m:
                return f"{m.group(1)}x{m.group(2)}"
    except Exception:
        pass
    return "Unknown"


def open_file_manager(path: str) -> bool:
    if not path or not os.path.exists(path):
        return False
    try:
        subprocess.Popen(["open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


def show_native_alert(title: str, message: str, is_yesno: bool = False) -> bool:
    osa = shutil.which("osascript")
    if not osa:
        return False
    esc_m = str(message).replace("\\", "\\\\").replace('"', '\\"')[:600]
    esc_t = str(title).replace("\\", "\\\\").replace('"', '\\"')[:120]
    try:
        if is_yesno:
            script = f'display dialog "{esc_m}" with title "{esc_t}" buttons {{"Não", "Sim"}} default button "Sim" with icon caution'
            r = subprocess.run([osa, "-e", script], capture_output=True, text=True, timeout=60)
            return r.returncode == 0 and "Sim" in (r.stdout or "")
        script = f'display dialog "{esc_m}" with title "{esc_t}" buttons {{"OK"}} default button "OK" with icon caution'
        subprocess.run([osa, "-e", script], capture_output=True, text=True, timeout=60)
        return True
    except Exception:
        return False


def play_fallback_sound(filepath: str) -> bool:
    if not filepath or not os.path.isfile(filepath):
        return False
    af = shutil.which("afplay")
    if af:
        try:
            subprocess.Popen([af, filepath], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except Exception:
            pass
    return False


def is_pid_alive(pid: int) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:
        return False


def send_to_trash(path: str) -> bool:
    abs_p = os.path.abspath(path)
    if not os.path.exists(abs_p):
        return True
    try:
        trash_dir = os.path.expanduser("~/.Trash")
        os.makedirs(trash_dir, exist_ok=True)
        base = os.path.basename(abs_p.rstrip(os.sep)) or "item"
        dst = os.path.join(trash_dir, base)
        idx = 1
        while os.path.exists(dst):
            dst = os.path.join(trash_dir, f"{base}_{idx}")
            idx += 1
        shutil.move(abs_p, dst)
        return True
    except Exception:
        return False


def _fmt_size_local(b: int) -> str:
    v = float(max(0, b))
    for u in ("B", "KB", "MB", "GB", "TB"):
        if v < 1024.0:
            return f"{v:.1f} {u}"
        v /= 1024.0
    return f"{v:.1f} PB"


def _normalize_fs_label(fstype: str) -> str:
    low = str(fstype or "").strip().lower()
    if low in ("msdos", "ms-dos", "fat32", "vfat", "fat16", "fat"):
        return "FAT32"
    if "exfat" in low:
        return "EXFAT"
    if "ntfs" in low:
        return "NTFS"
    if "apfs" in low:
        return "APFS"
    if "hfs" in low:
        return "HFS+"
    return (fstype or "UNKNOWN").upper()


def _parse_diskutil_external_plist(plist_bytes: bytes, info_loader=None) -> list[dict]:
    drives = []
    try:
        pl = plistlib.loads(plist_bytes)
    except Exception:
        return drives

    for disk in pl.get("AllDisksAndPartitions", []):
        parts = disk.get("Partitions") or [disk]
        for part in parts:
            mp = str(part.get("MountPoint") or "").strip()
            dev_id = str(part.get("DeviceIdentifier") or "").strip()
            if not mp or mp == "/" or not os.path.isdir(mp):
                continue
            fs_raw = str(part.get("Content") or "")
            if callable(info_loader) and dev_id:
                try:
                    info_pl = info_loader(dev_id)
                    if isinstance(info_pl, dict):
                        fs_raw = str(info_pl.get("FilesystemType") or info_pl.get("FilesystemName") or fs_raw)
                except Exception:
                    pass
            norm_fs = _normalize_fs_label(fs_raw)
            try:
                u = shutil.disk_usage(mp)
                pct = round((u.used / float(u.total)) * 100.0, 1) if u.total > 0 else 0.0
                drives.append({
                    "device": f"/dev/{dev_id}" if dev_id else mp,
                    "disk_id": dev_id,
                    "mountpoint": mp,
                    "fstype": norm_fs,
                    "total": u.total,
                    "used": u.used,
                    "free": u.free,
                    "total_str": _fmt_size_local(u.total),
                    "used_str": _fmt_size_local(u.used),
                    "free_str": _fmt_size_local(u.free),
                    "percent": pct,
                })
            except Exception:
                continue
    return drives


def _diskutil_info(target: str) -> dict:
    du = shutil.which("diskutil")
    if not du:
        return {}
    try:
        r = subprocess.run([du, "info", "-plist", target], capture_output=True, timeout=5)
        if r.returncode == 0 and r.stdout:
            return plistlib.loads(r.stdout)
    except Exception:
        pass
    return {}


def list_removable_drives() -> list[dict]:
    du = shutil.which("diskutil")
    if du:
        try:
            r = subprocess.run([du, "list", "-plist", "external", "physical"], capture_output=True, timeout=5)
            if r.returncode == 0 and r.stdout:
                found = _parse_diskutil_external_plist(r.stdout, info_loader=_diskutil_info)
                if found:
                    return found
        except Exception:
            pass

    # Fallback via /Volumes scan + psutil
    drives = []
    for p in psutil.disk_partitions(all=False):
        mp = p.mountpoint or ""
        if not mp.startswith("/Volumes/") or mp in ("/Volumes/Macintosh HD", "/Volumes/Recovery", "/Volumes/Preboot", "/Volumes/VM"):
            continue
        try:
            u = psutil.disk_usage(mp)
            drives.append({
                "device": p.device,
                "mountpoint": mp,
                "fstype": _normalize_fs_label(p.fstype),
                "total": u.total,
                "used": u.used,
                "free": u.free,
                "total_str": _fmt_size_local(u.total),
                "used_str": _fmt_size_local(u.used),
                "free_str": _fmt_size_local(u.free),
                "percent": u.percent,
            })
        except Exception:
            continue
    return drives


def detect_fs_type(path: str) -> str:
    if not path:
        return "UNKNOWN"
    abs_p = os.path.abspath(path)
    info = _diskutil_info(abs_p)
    if info:
        fs = info.get("FilesystemType") or info.get("FilesystemName")
        if fs:
            return _normalize_fs_label(str(fs))
    best_mp = ""
    best_fs = "UNKNOWN"
    for p in psutil.disk_partitions(all=False):
        if p.mountpoint and abs_p.startswith(p.mountpoint) and len(p.mountpoint) >= len(best_mp):
            best_mp = p.mountpoint
            best_fs = _normalize_fs_label(p.fstype)
    return best_fs


def list_physical_drives() -> list[str]:
    drives = []
    du = shutil.which("diskutil")
    if du:
        try:
            r = subprocess.run([du, "list", "-plist"], capture_output=True, timeout=5)
            if r.returncode == 0 and r.stdout:
                pl = plistlib.loads(r.stdout)
                for wd in pl.get("WholeDisks", []):
                    info = _diskutil_info(wd)
                    if info.get("VirtualOrPhysical") == "Virtual":
                        continue
                    sz = int(info.get("TotalSize", 0) or 0)
                    mdl = str(info.get("MediaName") or info.get("IORegistryEntryName") or "Disk").strip()
                    drives.append(f"/dev/r{wd} ({_fmt_size_local(sz)}) - {mdl}")
        except Exception:
            pass
    return drives


def clean_apa_device_path(source: str) -> str:
    s = str(source or "").strip()
    if " " in s and s.startswith("/dev/"):
        return s.split(" ")[0].strip()
    return s


def get_raw_device_size(clean_src: str) -> int:
    if clean_src.startswith("/dev/"):
        disk_id = os.path.basename(clean_src).lstrip("r")
        info = _diskutil_info(disk_id)
        if info and int(info.get("TotalSize", 0) or 0) > 0:
            return int(info["TotalSize"])
        return 80 * 1024 * 1024 * 1024
    return os.path.getsize(clean_src) if os.path.exists(clean_src) else 0


def format_removable_drive(drive_dict: dict, target_fs: str, label: str = "PS2USB") -> str:
    du = shutil.which("diskutil")
    if not du:
        raise RuntimeError("Utilitário 'diskutil' do macOS não encontrado.")
    mp = str(drive_dict.get("mountpoint") or "")
    disk_id = str(drive_dict.get("disk_id") or drive_dict.get("device") or mp)
    if disk_id.startswith("/dev/"):
        disk_id = os.path.basename(disk_id)
    fs_up = str(target_fs or "FAT32").upper()
    mac_fs = "ExFAT" if fs_up == "EXFAT" else "MS-DOS"
    clean_lbl = re.sub(r"[^A-Za-z0-9_]", "", label or "PS2USB")[:11] or "PS2USB"
    res = subprocess.run([du, "eraseVolume", mac_fs, clean_lbl, disk_id], capture_output=True, text=True, timeout=180)
    if res.returncode != 0:
        raise RuntimeError(f"diskutil falhou ao formatar {disk_id}: {(res.stderr or res.stdout).strip()[:240]}")
    new_mp = os.path.join("/Volumes", clean_lbl)
    return new_mp if os.path.isdir(new_mp) else mp


def list_optical_drives() -> list[str]:
    found = []
    dr = shutil.which("drutil")
    if dr:
        try:
            r = subprocess.run([dr, "list"], capture_output=True, text=True, timeout=5)
            if r.returncode == 0:
                for line in r.stdout.splitlines():
                    if re.match(r"^\s*\d+\s+", line):
                        found.append(line.strip())
        except Exception:
            pass
    return found


def burn_dvd_iso(iso_path: str, drive_id: str, speed_str: str = "") -> None:
    hdi = shutil.which("hdiutil")
    if not hdi:
        raise RuntimeError("Utilitário 'hdiutil' do macOS não encontrado.")
    cmd = [hdi, "burn", os.path.abspath(iso_path), "-noverifyburn"]
    spd = "".join(ch for ch in str(speed_str or "") if ch.isdigit())
    if spd:
        cmd.extend(["-speed", spd])
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"hdiutil burn falhou: {(res.stderr or res.stdout).strip()[:240]}")


def find_fast_extractor() -> tuple[str, str]:
    for cand in (
        shutil.which("7zz"),
        shutil.which("7z"),
        "/opt/homebrew/bin/7zz",
        "/opt/homebrew/bin/7z",
        "/usr/local/bin/7z",
    ):
        if cand and os.path.isfile(cand):
            return "7z", cand
    # macOS /usr/bin/tar is libarchive bsdtar (handles zip, tar, 7z, gz, xz natively!)
    for cand in (shutil.which("bsdtar"), "/usr/bin/tar", shutil.which("tar")):
        if cand and os.path.isfile(cand):
            return "tar", cand
    return "python", ""


def extract_iso_os_fallback(abs_iso: str, dst: str, cb_prog) -> bool:
    eng, exe = find_fast_extractor()
    if eng == "7z" and exe:
        r = subprocess.run([exe, "x", abs_iso, f"-o{dst}", "-y"], capture_output=True, text=True)
        if r.returncode == 0:
            cb_prog(1.0)
            return True
    hdi = shutil.which("hdiutil")
    if hdi:
        mount_pt = ""
        try:
            r = subprocess.run([hdi, "attach", "-nobrowse", "-readonly", "-plist", abs_iso], capture_output=True, timeout=30)
            if r.returncode == 0 and r.stdout:
                pl = plistlib.loads(r.stdout)
                for ent in pl.get("system-entities", []):
                    if ent.get("mount-point"):
                        mount_pt = ent["mount-point"]
                        break
            if mount_pt and os.path.isdir(mount_pt):
                files_list = [os.path.join(rt, fn) for rt, _, fns in os.walk(mount_pt) for fn in fns]
                total = sum(os.path.getsize(f) for f in files_list) or 1
                copied = 0
                for sf in files_list:
                    rel = os.path.relpath(sf, mount_pt)
                    df = os.path.join(dst, rel)
                    os.makedirs(os.path.dirname(df), exist_ok=True)
                    shutil.copy2(sf, df)
                    copied += os.path.getsize(sf)
                    cb_prog(copied / float(total))
                cb_prog(1.0)
                return True
        except Exception:
            pass
        finally:
            if mount_pt:
                try:
                    subprocess.run([hdi, "detach", mount_pt], capture_output=True, timeout=15)
                except Exception:
                    pass
    return False


def get_pcsx2_docs_dir() -> str:
    return os.path.join(os.path.expanduser("~"), "Library", "Application Support", "PCSX2")


def find_pcsx2_launch_cmd(custom_path: str = "", base_dir: str = "") -> list[str] | None:
    def _resolve_app(p: str) -> list[str] | None:
        if p.endswith(".app") and os.path.isdir(p):
            macos_dir = os.path.join(p, "Contents", "MacOS")
            if os.path.isdir(macos_dir):
                for fn in sorted(os.listdir(macos_dir)):
                    cand = os.path.join(macos_dir, fn)
                    if os.path.isfile(cand) and os.access(cand, os.X_OK):
                        return [cand]
            return ["open", "-a", p, "--args"]
        if os.path.isfile(p):
            return [p]
        return None

    cp = str(custom_path or "").strip()
    if cp and os.path.exists(cp):
        cmd = _resolve_app(cp)
        if cmd:
            return cmd
    for pattern in ("/Applications/PCSX2*.app", os.path.expanduser("~/Applications/PCSX2*.app")):
        for hit in sorted(glob.glob(pattern)):
            cmd = _resolve_app(hit)
            if cmd:
                return cmd
    exe = shutil.which("pcsx2-qt") or shutil.which("pcsx2")
    if exe:
        return [exe]
    return None


def get_file_fragments(filepath: str) -> int:
    if not filepath or not os.path.isfile(filepath):
        return 0
    return 1


def preallocate_contiguous_copy(src_path: str, tmp_path: str, chunk_sz: int, cb_prog) -> None:
    total_size = os.path.getsize(src_path)
    copied = 0
    with open(src_path, "rb") as f_in, open(tmp_path, "wb") as f_out:
        # macOS F_PREALLOCATE (42) with F_ALLOCATECONTIG (0x02) + F_ALLOCATEALL (0x04)
        try:
            import fcntl
            F_PREALLOCATE = 42
            store = struct.pack("IIqqq", 0x02 | 0x04, 0, 0, total_size, 0)
            fcntl.fcntl(f_out.fileno(), F_PREALLOCATE, store)
        except Exception:
            pass
        while True:
            buf = f_in.read(chunk_sz)
            if not buf:
                break
            f_out.write(buf)
            copied += len(buf)
            if total_size > 0 and cb_prog:
                cb_prog(min(copied / float(total_size), 0.98))
        f_out.flush()
        os.fsync(f_out.fileno())


def relaunch_self(patch_cache_dir: str, work_dir: str, clean_env: dict, is_frozen: bool, extra_args: list[str]) -> None:
    cur_pid = os.getpid()
    os.makedirs(patch_cache_dir, exist_ok=True)
    sh_path = os.path.join(patch_cache_dir, f"relaunch_ps2m_{cur_pid}.sh")
    if is_frozen:
        cmd_parts = [os.path.abspath(sys.executable)] + extra_args
    else:
        cmd_parts = [os.path.abspath(sys.executable), os.path.abspath(sys.argv[0])] + extra_args
    quoted_cmd = " ".join(shlex.quote(x) for x in cmd_parts)
    sh_body = (
        "#!/bin/sh\n"
        "unset _MEIPASS _MEIPASS2 _PYI_APPLICATION_HOME_DIR _PYI_ARCHIVE_FILE _PYI_PARENT_PROCESS_LEVEL TCL_LIBRARY TK_LIBRARY\n"
        "tries=0\n"
        f"while kill -0 {cur_pid} 2>/dev/null; do\n"
        "  tries=$((tries + 1))\n"
        "  [ $tries -ge 20 ] && break\n"
        "  sleep 0.25\n"
        "done\n"
        "sleep 0.3\n"
        f"cd {shlex.quote(work_dir)} || exit 1\n"
        f"nohup {quoted_cmd} >/dev/null 2>&1 &\n"
        'rm -f "$0"\n'
    )
    with open(sh_path, "w", encoding="utf-8", newline="\n") as sf:
        sf.write(sh_body)
    os.chmod(sh_path, stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)
    subprocess.Popen(["/bin/sh", sh_path], env=clean_env, cwd=patch_cache_dir, start_new_session=True, close_fds=True)
