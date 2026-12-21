from __future__ import annotations

import glob
import json
import os
import platform
import re
import shlex
import shutil
import stat
import struct
import subprocess
import sys
import time
import urllib.parse

import psutil

PLATFORM_KEY = "linux"
DEFAULT_APA_PLACEHOLDER = "/dev/sdb"
PCSX2_FILETYPES = [("PCSX2 / AppImage / Executable", "*")]


def get_app_data_dir() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    d = os.path.join(base, "PS2Manager")
    os.makedirs(d, exist_ok=True)
    return d


def get_desktop_dir() -> str:
    xdg = os.environ.get("XDG_DESKTOP_DIR")
    if xdg and os.path.isdir(xdg):
        return xdg
    for cand in (
        os.path.join(os.path.expanduser("~"), "Desktop"),
        os.path.join(os.path.expanduser("~"), "Área de Trabalho"),
    ):
        if os.path.isdir(cand):
            return cand
    d = os.path.join(os.path.expanduser("~"), "Desktop")
    os.makedirs(d, exist_ok=True)
    return d


def get_os_display_name() -> str:
    try:
        if os.path.isfile("/etc/os-release"):
            kv = {}
            with open("/etc/os-release", "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if "=" in line:
                        k, v = line.strip().split("=", 1)
                        kv[k] = v.strip().strip('"')
            if kv.get("PRETTY_NAME"):
                return kv["PRETTY_NAME"]
            if kv.get("NAME"):
                return f"{kv['NAME']} {kv.get('VERSION_ID', '')}".strip()
    except Exception:
        pass
    return f"Linux {platform.release()}"


def get_cpu_name() -> str:
    name = ""
    try:
        if os.path.isfile("/proc/cpuinfo"):
            with open("/proc/cpuinfo", "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if line.lower().startswith(("model name", "hardware", "processor model")):
                        parts = line.split(":", 1)
                        if len(parts) == 2 and parts[1].strip():
                            name = parts[1].strip()
                            break
    except Exception:
        pass
    if not name:
        name = (platform.processor() or platform.machine() or "Linux CPU").strip()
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
        lspci = shutil.which("lspci")
        if lspci:
            res = subprocess.run([lspci], capture_output=True, text=True, timeout=4)
            if res.returncode == 0:
                gpus = []
                for line in res.stdout.splitlines():
                    low = line.lower()
                    if "vga compatible controller" in low or "3d controller" in low or "display controller" in low:
                        desc = line.split(":", 2)[-1].strip()
                        if desc and desc not in gpus:
                            gpus.append(desc)
                if gpus:
                    return " / ".join(gpus[:2])
    except Exception:
        pass
    return "Linux Graphics"


def get_screen_resolution() -> str:
    try:
        xr = shutil.which("xrandr")
        if xr and os.environ.get("DISPLAY"):
            res = subprocess.run([xr, "--current"], capture_output=True, text=True, timeout=3)
            if res.returncode == 0:
                m = re.search(r"current\s+(\d+)\s*x\s*(\d+)", res.stdout)
                if m:
                    return f"{m.group(1)}x{m.group(2)}"
    except Exception:
        pass
    return "Unknown"


def open_file_manager(path: str) -> bool:
    if not path or not os.path.exists(path):
        return False
    for cmd in ("xdg-open", "gio", "nautilus", "dolphin", "thunar"):
        exe = shutil.which(cmd)
        if exe:
            try:
                args = [exe, "open", path] if cmd == "gio" else [exe, path]
                subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True
            except Exception:
                continue
    return False


def show_native_alert(title: str, message: str, is_yesno: bool = False) -> bool:
    zen = shutil.which("zenity")
    if zen:
        try:
            flag = "--question" if is_yesno else "--warning"
            r = subprocess.run([zen, flag, f"--title={title}", f"--text={message}"], timeout=60)
            return r.returncode == 0
        except Exception:
            pass
    kd = shutil.which("kdialog")
    if kd:
        try:
            flag = "--yesno" if is_yesno else "--sorry"
            r = subprocess.run([kd, flag, message, "--title", title], timeout=60)
            return r.returncode == 0
        except Exception:
            pass
    ns = shutil.which("notify-send")
    if ns and not is_yesno:
        try:
            subprocess.Popen([ns, title, message], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
    return False


def play_fallback_sound(filepath: str) -> bool:
    if not filepath or not os.path.isfile(filepath):
        return False
    for player in ("paplay", "pw-play", "aplay"):
        exe = shutil.which(player)
        if exe:
            try:
                subprocess.Popen([exe, filepath], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True
            except Exception:
                continue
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
    """Moves file/dir to FreeDesktop Trash (~/.local/share/Trash) with .trashinfo metadata."""
    abs_p = os.path.abspath(path)
    if not os.path.exists(abs_p):
        return True
    try:
        xdg_data = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
        trash_files = os.path.join(xdg_data, "Trash", "files")
        trash_info = os.path.join(xdg_data, "Trash", "info")
        os.makedirs(trash_files, exist_ok=True)
        os.makedirs(trash_info, exist_ok=True)
        base = os.path.basename(abs_p.rstrip(os.sep)) or "item"
        dst_name = base
        idx = 1
        while os.path.exists(os.path.join(trash_files, dst_name)):
            dst_name = f"{base}.{idx}"
            idx += 1
        dst_file = os.path.join(trash_files, dst_name)
        info_file = os.path.join(trash_info, dst_name + ".trashinfo")
        shutil.move(abs_p, dst_file)
        del_dt = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
        with open(info_file, "w", encoding="utf-8") as inf:
            inf.write(f"[Trash Info]\nPath={urllib.parse.quote(abs_p)}\nDeletionDate={del_dt}\n")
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
    if low in ("vfat", "msdos", "fat32", "fat", "fat16"):
        return "FAT32"
    if low in ("exfat", "fuseblk"):
        return "EXFAT" if low == "exfat" else "NTFS"
    if low in ("ntfs", "ntfs3", "ntfs-3g"):
        return "NTFS"
    return (fstype or "UNKNOWN").upper()


def _parse_lsblk_drives(lsblk_json_text: str) -> list[dict]:
    drives = []
    seen_mp = set()
    try:
        parsed = json.loads(lsblk_json_text)
    except Exception:
        return drives

    def _walk(nodes, parent_rm=False, parent_tran=""):
        for n in nodes or []:
            rm = bool(n.get("rm") in (True, 1, "1", "true")) or parent_rm
            hotplug = bool(n.get("hotplug") in (True, 1, "1", "true"))
            tran = str(n.get("tran") or parent_tran or "").lower()
            mp = str(n.get("mountpoint") or "").strip()
            mps = n.get("mountpoints") or ([mp] if mp else [])
            fstype = str(n.get("fstype") or "").strip()
            dev_path = str(n.get("path") or (f"/dev/{n.get('name')}" if n.get("name") else ""))

            for m in mps:
                if not m or m in seen_mp:
                    continue
                if m in ("/", "/boot", "/boot/efi", "/home", "/var", "/tmp") or m.startswith(("/snap/", "/sys", "/proc", "/run/lock")):
                    continue
                is_user_media = m.startswith(("/media/", "/run/media/", "/mnt/"))
                if not (rm or hotplug or tran == "usb" or is_user_media):
                    continue
                norm_fs = _normalize_fs_label(fstype)
                if norm_fs not in ("FAT32", "EXFAT", "NTFS", "EXT4", "EXT3", "BTRFS"):
                    continue
                try:
                    usage = shutil.disk_usage(m)
                    pct = round((usage.used / float(usage.total)) * 100.0, 1) if usage.total > 0 else 0.0
                    seen_mp.add(m)
                    drives.append({
                        "device": dev_path or m,
                        "mountpoint": m,
                        "fstype": norm_fs,
                        "total": usage.total,
                        "used": usage.used,
                        "free": usage.free,
                        "total_str": _fmt_size_local(usage.total),
                        "used_str": _fmt_size_local(usage.used),
                        "free_str": _fmt_size_local(usage.free),
                        "percent": pct,
                        "label": str(n.get("label") or ""),
                    })
                except Exception:
                    continue
            _walk(n.get("children"), parent_rm=(rm or hotplug), parent_tran=tran)

    _walk(parsed.get("blockdevices", []))
    return drives


def list_removable_drives() -> list[dict]:
    lsblk = shutil.which("lsblk")
    if lsblk:
        try:
            r = subprocess.run(
                [lsblk, "-J", "-b", "-o", "NAME,PATH,MOUNTPOINT,FSTYPE,SIZE,RM,HOTPLUG,TRAN,TYPE,LABEL"],
                capture_output=True, text=True, timeout=5,
            )
            if r.returncode == 0 and r.stdout.strip():
                found = _parse_lsblk_drives(r.stdout)
                if found:
                    return found
        except Exception:
            pass

    # Fallback via psutil.disk_partitions for removable/media mountpoints
    drives = []
    for p in psutil.disk_partitions(all=False):
        mp = p.mountpoint or ""
        if not mp or mp in ("/", "/boot", "/boot/efi", "/home") or mp.startswith(("/snap/", "/var/", "/sys", "/proc")):
            continue
        if not mp.startswith(("/media/", "/run/media/", "/mnt/")):
            continue
        norm_fs = _normalize_fs_label(p.fstype)
        try:
            u = psutil.disk_usage(mp)
            drives.append({
                "device": p.device,
                "mountpoint": mp,
                "fstype": norm_fs,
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
    fm = shutil.which("findmnt")
    if fm:
        try:
            r = subprocess.run([fm, "-n", "-o", "FSTYPE", "-T", abs_p], capture_output=True, text=True, timeout=4)
            if r.returncode == 0 and r.stdout.strip():
                return _normalize_fs_label(r.stdout.strip())
        except Exception:
            pass
    best_mp = ""
    best_fs = "UNKNOWN"
    for p in psutil.disk_partitions(all=False):
        if p.mountpoint and abs_p.startswith(p.mountpoint) and len(p.mountpoint) >= len(best_mp):
            best_mp = p.mountpoint
            best_fs = _normalize_fs_label(p.fstype)
    return best_fs


def list_physical_drives() -> list[str]:
    drives = []
    lsblk = shutil.which("lsblk")
    if lsblk:
        try:
            r = subprocess.run(
                [lsblk, "-d", "-n", "-b", "-o", "PATH,SIZE,MODEL,TRAN"],
                capture_output=True, text=True, timeout=5,
            )
            if r.returncode == 0:
                for line in r.stdout.splitlines():
                    parts = line.strip().split(None, 2)
                    if len(parts) >= 2 and parts[0].startswith("/dev/"):
                        dev = parts[0]
                        if any(dev.startswith(x) for x in ("/dev/loop", "/dev/zram", "/dev/sr")):
                            continue
                        try:
                            sz_s = _fmt_size_local(int(parts[1]))
                        except Exception:
                            sz_s = parts[1]
                        mdl = parts[2].strip() if len(parts) >= 3 else "Disk"
                        drives.append(f"{dev} ({sz_s}) - {mdl}")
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
        try:
            import fcntl
            BLKGETSIZE64 = 0x80081272
            with open(clean_src, "rb") as f:
                buf = fcntl.ioctl(f.fileno(), BLKGETSIZE64, b"\x00" * 8)
                sz = struct.unpack("<Q", buf)[0]
                if sz > 0:
                    return int(sz)
        except Exception:
            pass
        try:
            bname = os.path.basename(clean_src)
            sys_sz = f"/sys/block/{bname}/size"
            if os.path.isfile(sys_sz):
                return int(open(sys_sz).read().strip()) * 512
        except Exception:
            pass
        bd = shutil.which("blockdev")
        if bd:
            try:
                r = subprocess.run([bd, "--getsize64", clean_src], capture_output=True, text=True, timeout=4)
                if r.returncode == 0 and r.stdout.strip().isdigit():
                    return int(r.stdout.strip())
            except Exception:
                pass
        return 80 * 1024 * 1024 * 1024
    return os.path.getsize(clean_src) if os.path.exists(clean_src) else 0


def format_removable_drive(drive_dict: dict, target_fs: str, label: str = "PS2USB") -> str:
    """Formats a Linux USB partition using pkexec + mkfs.vfat/mkfs.exfat and remounts it."""
    mp = str(drive_dict.get("mountpoint") or "")
    dev = str(drive_dict.get("device") or "")
    if not dev.startswith("/dev/") and mp:
        fm = shutil.which("findmnt")
        if fm:
            r = subprocess.run([fm, "-n", "-o", "SOURCE", "-T", mp], capture_output=True, text=True, timeout=4)
            if r.returncode == 0 and r.stdout.strip().startswith("/dev/"):
                dev = r.stdout.strip()
    if not dev.startswith("/dev/"):
        raise RuntimeError(f"Dispositivo de bloco Linux não identificado para {mp or dev}.")

    fs_up = str(target_fs or "FAT32").upper()
    if fs_up == "EXFAT":
        mkfs_exe = shutil.which("mkfs.exfat") or shutil.which("mkexfatfs")
        if not mkfs_exe:
            raise RuntimeError("Utilitário 'mkfs.exfat' não encontrado. Instale o pacote 'exfatprogs'.")
        mkfs_cmd = [mkfs_exe, "-n", label[:11], dev]
    else:
        mkfs_exe = shutil.which("mkfs.vfat") or shutil.which("mkdosfs")
        if not mkfs_exe:
            raise RuntimeError("Utilitário 'mkfs.vfat' não encontrado. Instale o pacote 'dosfstools'.")
        mkfs_cmd = [mkfs_exe, "-F", "32", "-n", label[:11], dev]

    elev = [shutil.which("pkexec")] if (os.geteuid() != 0 and shutil.which("pkexec")) else []
    shell_script = f"umount {shlex.quote(dev)} 2>/dev/null || true; " + " ".join(shlex.quote(a) for a in mkfs_cmd)
    cmd = elev + ["/bin/sh", "-c", shell_script]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if res.returncode != 0:
        raise RuntimeError(f"Falha ao formatar {dev} em {fs_up}: {(res.stderr or res.stdout).strip()[:240]}")

    udisks = shutil.which("udisksctl")
    if udisks:
        m_res = subprocess.run([udisks, "mount", "-b", dev], capture_output=True, text=True, timeout=20)
        if m_res.returncode == 0:
            m = re.search(r"at\s+(.+?)\.?$", m_res.stdout.strip())
            if m and os.path.isdir(m.group(1).strip()):
                return m.group(1).strip()
    return mp


def list_optical_drives() -> list[str]:
    found = sorted(glob.glob("/dev/sr[0-9]*"))
    if not found:
        for cand in ("/dev/cdrom", "/dev/dvd"):
            if os.path.exists(cand):
                found.append(cand)
    return found


def burn_dvd_iso(iso_path: str, drive_id: str, speed_str: str = "") -> None:
    dev = str(drive_id or "/dev/sr0").split(" ")[0].strip()
    if not os.path.exists(dev):
        raise RuntimeError(f"Drive óptico não encontrado: {dev}")
    spd = "".join(ch for ch in str(speed_str or "") if ch.isdigit())
    growisofs = shutil.which("growisofs")
    if growisofs:
        cmd = [growisofs, "-dvd-compat"]
        if spd:
            cmd.append(f"-speed={spd}")
        cmd.extend(["-Z", f"{dev}={os.path.abspath(iso_path)}"])
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"growisofs falhou: {(res.stderr or res.stdout).strip()[:240]}")
        return
    xorriso = shutil.which("xorriso")
    if xorriso:
        cmd = [xorriso, "-as", "cdrecord", f"dev={dev}", "blank=as_needed", "-v", os.path.abspath(iso_path)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"xorriso falhou: {(res.stderr or res.stdout).strip()[:240]}")
        return
    wodim = shutil.which("wodim") or shutil.which("cdrecord")
    if wodim:
        cmd = [wodim, f"dev={dev}", os.path.abspath(iso_path)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"wodim falhou: {(res.stderr or res.stdout).strip()[:240]}")
        return
    raise RuntimeError("Nenhum gravador de DVD Linux encontrado. Instale 'dvd+rw-tools' (growisofs) ou 'xorriso'.")


def find_fast_extractor() -> tuple[str, str]:
    for cand in ("7zz", "7z", "7za"):
        exe = shutil.which(cand)
        if exe and os.path.isfile(exe):
            return "7z", exe
    for cand in ("bsdtar", "tar"):
        exe = shutil.which(cand)
        if exe and os.path.isfile(exe):
            return "tar", exe
    return "python", ""


def extract_iso_os_fallback(abs_iso: str, dst: str, cb_prog) -> bool:
    eng, exe = find_fast_extractor()
    if eng == "7z" and exe:
        r = subprocess.run([exe, "x", abs_iso, f"-o{dst}", "-y"], capture_output=True, text=True)
        if r.returncode == 0:
            cb_prog(1.0)
            return True
    if eng == "tar" and exe:
        r = subprocess.run([exe, "-xf", abs_iso, "-C", dst], capture_output=True, text=True)
        if r.returncode == 0:
            cb_prog(1.0)
            return True
    return False


def get_pcsx2_docs_dir() -> str:
    flatpak_cfg = os.path.expanduser("~/.var/app/net.pcsx2.PCSX2/config/PCSX2")
    if os.path.isdir(flatpak_cfg):
        return flatpak_cfg
    xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(xdg, "PCSX2")


def find_pcsx2_launch_cmd(custom_path: str = "", base_dir: str = "") -> list[str] | None:
    cp = str(custom_path or "").strip()
    if cp and os.path.exists(cp):
        if os.path.isfile(cp):
            return [cp]
        if os.path.isdir(cp):
            for e in ("pcsx2-qt", "pcsx2", "PCSX2.AppImage"):
                cand = os.path.join(cp, e)
                if os.path.isfile(cand):
                    return [cand]
    if base_dir:
        for e in ("pcsx2-qt", "pcsx2", "PCSX2.AppImage"):
            cand = os.path.join(base_dir, "pcsx2", e)
            if os.path.isfile(cand):
                return [cand]
    for bin_name in ("pcsx2-qt", "pcsx2"):
        exe = shutil.which(bin_name)
        if exe:
            return [exe]
    flatpak = shutil.which("flatpak")
    if flatpak:
        try:
            r = subprocess.run([flatpak, "info", "net.pcsx2.PCSX2"], capture_output=True, timeout=3)
            if r.returncode == 0:
                return [flatpak, "run", "net.pcsx2.PCSX2"]
        except Exception:
            pass
    for pattern in ("~/Applications/PCSX2*.AppImage", "~/.local/bin/PCSX2*.AppImage", "~/Downloads/PCSX2*.AppImage"):
        hits = sorted(glob.glob(os.path.expanduser(pattern)))
        if hits:
            return [hits[-1]]
    return None


def get_file_fragments(filepath: str) -> int:
    if not filepath or not os.path.isfile(filepath):
        return 0
    if os.path.getsize(filepath) == 0:
        return 1
    ff = shutil.which("filefrag") or ("/usr/sbin/filefrag" if os.path.isfile("/usr/sbin/filefrag") else "")
    if ff:
        try:
            r = subprocess.run([ff, "-v", filepath], capture_output=True, text=True, timeout=10)
            if r.returncode == 0:
                m = re.search(r"(\d+)\s+extents?\s+found", r.stdout)
                if m:
                    return max(1, int(m.group(1)))
        except Exception:
            pass
    return 1


def preallocate_contiguous_copy(src_path: str, tmp_path: str, chunk_sz: int, cb_prog) -> None:
    total_size = os.path.getsize(src_path)
    copied = 0
    with open(src_path, "rb") as f_in, open(tmp_path, "wb") as f_out:
        if hasattr(os, "posix_fallocate") and total_size > 0:
            try:
                os.posix_fallocate(f_out.fileno(), 0, total_size)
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
