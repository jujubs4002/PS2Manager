from __future__ import annotations

import os
import sys
import time
import re
import threading
import shutil
import psutil
import subprocess
import ctypes
import struct
import tarfile
import tempfile
import unicodedata
import zipfile
import zlib
import urllib.request
import urllib.error

from scripts.core_backend import (
    sys_logger, APP_DATA_DIR, BASE_DIR, MEIPASS_DIR, get_res_path,
    cfg, t, format_size, TransferLockManager, TransferStateManager,
    GameAnalyzer, db, sound_fx, UserOperationalError,
    LZ4_SUPPORT, PYCDLIB_SUPPORT, WIN32COM_SUPPORT, SOUND_SUPPORT, PYGAME_SUPPORT
)
try:
    from scripts.platform_profile import IO_CHUNK_SIZE as _IO_CHUNK
except Exception:
    _IO_CHUNK = 4 * 1024 * 1024

if LZ4_SUPPORT:
    import lz4.block
if PYCDLIB_SUPPORT:
    import pycdlib
if WIN32COM_SUPPORT:
    import win32com.client


def _throttle_prog(cb, min_step=0.008, min_interval=0.05):
    state = [-1.0, 0.0]

    def _wrapped(val):
        if not cb:
            return
        now = time.monotonic()
        if val >= 0.999 or val <= 0.001 or abs(val - state[0]) >= min_step or (now - state[1]) >= min_interval:
            state[0] = val
            state[1] = now
            cb(val)

    return _wrapped


class APAManager:
    _phys_cache = (0.0, [])

    @staticmethod
    def _clean_device_path(source):
        s = source.strip()
        if " " in s and s.startswith("\\\\.\\"):
            return s.split(" ")[0].strip()
        if s.upper().startswith("PHYSICALDRIVE"):
            return "\\\\.\\" + s.split(" ")[0].strip()
        return s

    @staticmethod
    def list_physical_drives():
        now = time.monotonic()
        if APAManager._phys_cache[1] and (now - APAManager._phys_cache[0]) < 5.0:
            return list(APAManager._phys_cache[1])
        drives = []
        if sys.platform == "win32":
            try:
                k32 = ctypes.WinDLL("kernel32", use_last_error=True)
                k32.CreateFileW.restype = ctypes.c_void_p
                k32.CreateFileW.argtypes = [
                    ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
                    ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p
                ]
                k32.DeviceIoControl.restype = ctypes.c_int
                k32.DeviceIoControl.argtypes = [
                    ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                    ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_ulong), ctypes.c_void_p
                ]
                k32.CloseHandle.restype = ctypes.c_int
                k32.CloseHandle.argtypes = [ctypes.c_void_p]

                for idx in range(16):
                    dev = f"\\\\.\\PhysicalDrive{idx}"
                    h = k32.CreateFileW(dev, 0, 3, None, 3, 0, None)
                    if not h or h in (-1, 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF):
                        continue
                    try:
                        model = "Disk Drive"
                        q = ctypes.create_string_buffer(12)
                        out = ctypes.create_string_buffer(512)
                        ret = ctypes.c_ulong(0)
                        if k32.DeviceIoControl(ctypes.c_void_p(h), 0x002D1400, q, 12, out, 512, ctypes.byref(ret), None) and ret.value >= 32:
                            raw = out.raw[:ret.value]
                            v_off, p_off = struct.unpack_from("<II", raw, 12)
                            parts_m = []
                            for off in (v_off, p_off):
                                if 0 < off < len(raw):
                                    end = raw.find(b"\x00", off)
                                    s = raw[off:(end if end != -1 else len(raw))].decode("ascii", "ignore").strip()
                                    if s:
                                        parts_m.append(s)
                            if parts_m:
                                model = " ".join(parts_m)
                        sz_buf = ctypes.create_string_buffer(8)
                        if k32.DeviceIoControl(ctypes.c_void_p(h), 0x0007405C, None, 0, sz_buf, 8, ctypes.byref(ret), None) and ret.value >= 8:
                            sz_val = struct.unpack("<Q", sz_buf.raw)[0]
                            drives.append(f"{dev} ({format_size(sz_val)}) - {model}")
                        else:
                            drives.append(f"{dev} - {model}")
                    finally:
                        k32.CloseHandle(ctypes.c_void_p(h))
                if drives:
                    APAManager._phys_cache = (now, drives)
                    return list(drives)
            except Exception:
                pass
        try:
            ps_cmd = 'powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Get-CimInstance Win32_DiskDrive | ForEach-Object { \\\"$($_.DeviceID)|$($_.Size)|$($_.Model)\\\" } } catch { Get-WmiObject Win32_DiskDrive | ForEach-Object { \\\"$($_.DeviceID)|$($_.Size)|$($_.Model)\\\" } }"'
            res = subprocess.run(ps_cmd, shell=True, capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
            if res.returncode == 0 and res.stdout.strip():
                for line in res.stdout.strip().split('\n'):
                    parts = line.strip().split('|')
                    if len(parts) >= 3:
                        dev_id, sz, model = parts[0], parts[1], parts[2]
                        try:
                            drives.append(f"{dev_id} ({format_size(int(sz))}) - {model}")
                        except Exception:
                            drives.append(f"{dev_id} - {model}")
                if drives:
                    APAManager._phys_cache = (now, drives)
                    return drives
        except Exception:
            pass

        try:
            out = subprocess.check_output(
                'wmic diskdrive get Name, Size, Model /value',
                shell=True, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW
            ).decode(errors='ignore')
            current = {}
            for line in out.strip().split('\n'):
                line = line.strip()
                if not line:
                    if 'Name' in current and 'Size' in current and 'Model' in current:
                        try:
                            drives.append(f"{current['Name']} ({format_size(int(current['Size']))}) - {current['Model']}")
                        except Exception:
                            pass
                    current = {}
                else:
                    parts = line.split('=', 1)
                    if len(parts) == 2:
                        current[parts[0]] = parts[1]
            if current and 'Name' in current and 'Size' in current:
                drives.append(f"{current['Name']} ({format_size(int(current['Size']))}) - {current.get('Model', '')}")
        except Exception:
            pass
        return drives

    @staticmethod
    def create_fake_vhd():
        desktop = os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "Desktop")
        os.makedirs(desktop, exist_ok=True)
        filepath = os.path.join(desktop, "PS2_APA_Sample.img")
        try:
            with open(filepath, 'wb') as f:
                f.truncate(512 * 1024 * 1024)

                def write_apa(offset, part_id, ptype, next_sec=0, prev_sec=0, length_sectors=262144):
                    start_sec = offset // 512
                    hdr = bytearray(1024)
                    hdr[4:8] = b'APA\x00'
                    struct.pack_into('<II', hdr, 8, next_sec, prev_sec)
                    pid_b = part_id.encode('ascii', 'ignore')[:32].ljust(32, b'\x00')
                    hdr[16:48] = pid_b
                    struct.pack_into('<IIHH', hdr, 64, start_sec, length_sectors, ptype, 0)
                    # Compute real APA checksum (sum of 32-bit words from offset 4..1024)
                    csum = sum(struct.unpack_from('<255I', hdr, 4)) & 0xFFFFFFFF
                    struct.pack_into('<I', hdr, 0, csum)
                    f.seek(offset)
                    f.write(hdr)

                sec_opl = 134217728 // 512
                sec_gow = 268435456 // 512
                write_apa(0, "__mbr", 0x0001, next_sec=sec_opl, prev_sec=sec_gow)
                write_apa(134217728, "+OPL", 0x0100, next_sec=sec_gow, prev_sec=0)
                f.seek(134217728 + 1024)
                f.write(b"DIR: ART\nDIR: APPS\nDIR: CFG\nFILE: ART/SLUS_209.46_COV.png\n")
                write_apa(268435456, "PP.HDL.God_of_War_II", 0x1337, next_sec=0, prev_sec=sec_opl)
            return filepath
        except Exception:
            return None

    @staticmethod
    def read_apa_partitions(drive_path):
        clean_path = APAManager._clean_device_path(drive_path)
        partitions = []
        seen_sectors = set()
        try:
            with open(clean_path, 'rb') as f:
                def _parse_header(hdr: bytes, sec: int):
                    if not hdr or len(hdr) < 76 or hdr[4:8] not in (b'APA\x00', b'APA ', b'APA\x01'):
                        return None
                    part_id = hdr[16:48].split(b'\x00', 1)[0].decode('utf-8', 'ignore').strip()
                    next_sec, _prev_sec = struct.unpack_from('<II', hdr, 8)
                    real_start, real_len, real_type = struct.unpack_from('<IIH', hdr, 64)
                    # Support both genuine PS2 APA headers (start/length/type at 64..74)
                    # and older legacy PS2_APA_Sample.img mocks (length at 8..12, type at 60..64)
                    if real_len > 0 and real_start == sec:
                        length_sectors = real_len
                        part_type = real_type
                        next_ptr = next_sec
                    else:
                        length_sectors = real_len if real_len > 0 else next_sec
                        part_type = real_type if real_type else struct.unpack_from('<I', hdr, 60)[0]
                        next_ptr = 0
                    real_size_bytes = (length_sectors * 512) if length_sectors > 0 else 134217728
                    return {
                        "id": part_id,
                        "name": part_id or f"PART_{sec}",
                        "offset": sec * 512,
                        "start": sec,
                        "type": part_type,
                        "size_bytes": real_size_bytes,
                        "size_str": format_size(real_size_bytes),
                        "is_game": part_id.startswith("PP.HDL.") or part_type == 0x1337,
                        "_next": next_ptr,
                    }

                # 1) Try genuine APA linked-list walk starting at sector 0
                cur_sec = 0
                linked_ok = False
                for _ in range(4096):
                    if cur_sec in seen_sectors:
                        break
                    seen_sectors.add(cur_sec)
                    try:
                        f.seek(cur_sec * 512)
                        hdr = f.read(1024)
                    except OSError:
                        break
                    entry = _parse_header(hdr, cur_sec)
                    if not entry:
                        break
                    nxt = entry.pop("_next", 0)
                    partitions.append(entry)
                    if nxt > 0 and nxt not in seen_sectors:
                        linked_ok = True
                        cur_sec = nxt
                    else:
                        break

                # 2) Fallback stride scan at 128 MB boundaries (for legacy mock images or broken links)
                if not linked_ok:
                    for i in range(0, 4096):
                        sec = (i * 134217728) // 512
                        if sec in seen_sectors:
                            continue
                        try:
                            f.seek(sec * 512)
                            hdr = f.read(1024)
                        except OSError:
                            break
                        if not hdr or len(hdr) < 64:
                            break
                        entry = _parse_header(hdr, sec)
                        if entry:
                            seen_sectors.add(sec)
                            entry.pop("_next", None)
                            partitions.append(entry)
        except Exception:
            pass
        return partitions

    read_apa_header = read_apa_partitions

    @staticmethod
    def get_raw_size(source):
        clean_src = APAManager._clean_device_path(source)
        if clean_src.startswith("\\\\.\\"):
            if sys.platform == "win32":
                try:
                    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
                    k32.CreateFileW.restype = ctypes.c_void_p
                    k32.CreateFileW.argtypes = [
                        ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
                        ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p
                    ]
                    k32.DeviceIoControl.restype = ctypes.c_int
                    k32.DeviceIoControl.argtypes = [
                        ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                        ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_ulong), ctypes.c_void_p
                    ]
                    k32.CloseHandle.restype = ctypes.c_int
                    k32.CloseHandle.argtypes = [ctypes.c_void_p]
                    h = k32.CreateFileW(clean_src, 0, 3, None, 3, 0, None)
                    if h and h not in (-1, 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF):
                        try:
                            ret = ctypes.c_ulong(0)
                            sz_buf = ctypes.create_string_buffer(8)
                            if k32.DeviceIoControl(ctypes.c_void_p(h), 0x0007405C, None, 0, sz_buf, 8, ctypes.byref(ret), None) and ret.value >= 8:
                                sz_val = struct.unpack("<Q", sz_buf.raw)[0]
                                if sz_val > 0:
                                    return int(sz_val)
                        finally:
                            k32.CloseHandle(ctypes.c_void_p(h))
                except Exception:
                    pass
            try:
                ps_cmd = f'powershell -NoProfile -ExecutionPolicy Bypass -Command "(Get-WmiObject Win32_DiskDrive | Where-Object {{ $_.DeviceID -eq \'{clean_src}\' }}).Size"'
                res = subprocess.run(ps_cmd, shell=True, capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
                if res.returncode == 0 and res.stdout.strip().isdigit():
                    return int(res.stdout.strip())
            except Exception:
                pass
            return 80 * 1024 * 1024 * 1024
        return os.path.getsize(clean_src) if os.path.exists(clean_src) else 0

    @staticmethod
    def backup_raw(source, dest, cb_prog, cb_done, cb_err):
        def run():
            clean_src = APAManager._clean_device_path(source)
            TransferLockManager.acquire("Backup APA Raw")
            try:
                if clean_src.startswith("\\\\.\\"):
                    try:
                        open(clean_src, 'rb').close()
                    except PermissionError:
                        return cb_err(UserOperationalError("Permissão negada! Execute o PS2Manager como Administrador para acessar discos físicos."))
                total_size = APAManager.get_raw_size(clean_src)
                copied = 0
                with open(clean_src, 'rb') as f_src, open(dest, 'wb') as f_dst:
                    while True:
                        buf = f_src.read(_IO_CHUNK)
                        if not buf:
                            break
                        f_dst.write(buf)
                        copied += len(buf)
                        if total_size > 0:
                            cb_prog(min(copied / total_size, 1.0))
                cb_prog(1.0)
                cb_done(True)
            except Exception as e:
                if dest and os.path.exists(dest):
                    try:
                        os.remove(dest)
                    except Exception:
                        pass
                cb_err(e)
            finally:
                TransferLockManager.release()
        threading.Thread(target=run, daemon=True).start()

    @staticmethod
    def extract_contents(source, dest_folder, cb_prog, cb_done, cb_err):
        def run():
            clean_src = APAManager._clean_device_path(source)
            TransferLockManager.acquire("Extração de Jogos APA")
            try:
                if clean_src.startswith("\\\\.\\"):
                    try:
                        open(clean_src, 'rb').close()
                    except PermissionError:
                        return cb_err(UserOperationalError("Permissão negada! Execute o PS2Manager como Administrador para acessar discos físicos."))
                cb_prog(0.05)
                parts = APAManager.read_apa_partitions(clean_src)
                if not parts:
                    return cb_err(UserOperationalError("Nenhuma assinatura APA de PS2 foi detectada nesta imagem ou disco."))
                game_parts = [p for p in parts if p['is_game']]
                if not game_parts:
                    return cb_err(UserOperationalError("Nenhum jogo HDL (PP.HDL.*) foi encontrado nesta imagem ou disco."))
                total_games = len(game_parts)
                with open(clean_src, 'rb') as f_src:
                    for i, p in enumerate(game_parts):
                        clean_title = p['id'].replace("PP.HDL.", "")
                        out_path = os.path.join(dest_folder, f"{clean_title}.iso")
                        data_offset = p['offset'] + (4 * 1024 * 1024)
                        target_size = max(2048, p.get('size_bytes', 134217728) - (4 * 1024 * 1024))
                        f_src.seek(data_offset)
                        with open(out_path, 'wb') as f_out:
                            read_bytes = 0
                            while read_bytes < target_size:
                                buf = f_src.read(min(_IO_CHUNK, target_size - read_bytes))
                                if not buf:
                                    break
                                f_out.write(buf)
                                read_bytes += len(buf)
                                prog = (i / total_games) + ((read_bytes / target_size) / total_games)
                                cb_prog(min(prog, 0.99))
                cb_prog(1.0)
                cb_done(True)
            except Exception as e:
                cb_err(str(e))
            finally:
                TransferLockManager.release()
        threading.Thread(target=run, daemon=True).start()


class ArtScraperWorker:
    @staticmethod
    def format_opl_id(game_id):
        clean = game_id.replace('-', '').replace('_', '').replace('.', '').upper()
        if len(clean) == 9:
            return f"{clean[:4]}_{clean[4:7]}.{clean[7:]}"
        return game_id

    @staticmethod
    def get_repo_id(game_id):
        clean = game_id.replace('-', '').replace('_', '').replace('.', '').upper()
        if len(clean) == 9:
            return f"{clean[:4]}-{clean[4:]}"
        return game_id

    @staticmethod
    def scan_for_ids(mountpoint):
        ids = set()
        for folder in [os.path.join(mountpoint, "DVD"), os.path.join(mountpoint, "CD")]:
            if os.path.exists(folder):
                for f in os.listdir(folder):
                    if f.lower().endswith(('.iso', '.zso')):
                        game_id = GameAnalyzer.extract_game_id(os.path.join(folder, f))
                        if game_id != "Unknown":
                            ids.add(game_id)
        ul_path = os.path.join(mountpoint, "ul.cfg")
        if os.path.exists(ul_path):
            try:
                with open(ul_path, 'rb') as f:
                    while True:
                        entry = f.read(64)
                        if not entry or len(entry) < 64:
                            break
                        game_id_raw = entry[32:47].decode('ascii', 'ignore').strip('\x00')
                        if game_id_raw.startswith("ul."):
                            ids.add(game_id_raw[3:])
            except Exception:
                pass
        return sorted(ids)

    @staticmethod
    def download_single_art(mountpoint, game_id):
        try:
            art_folder = os.path.join(mountpoint, "ART")
            os.makedirs(art_folder, exist_ok=True)
            opl_id = ArtScraperWorker.format_opl_id(game_id)
            target_file = os.path.join(art_folder, f"{opl_id}_COV.jpg")
            if os.path.exists(target_file):
                return True
            url = f"https://raw.githubusercontent.com/xlenore/ps2-covers/main/covers/default/{ArtScraperWorker.get_repo_id(game_id)}.jpg"
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=6) as response, open(target_file, 'wb') as out_file:
                out_file.write(response.read())
            return True
        except Exception:
            return False


class BinConverter:
    @staticmethod
    def convert(bin_path, iso_path, progress_cb, done_cb, err_cb, ps1_mode=True):
        def run():
            TransferLockManager.acquire("Conversão BIN para ISO")
            try:
                if not bin_path or not os.path.isfile(bin_path):
                    raise UserOperationalError("Arquivo .BIN de origem não encontrado.")
                total_size = os.path.getsize(bin_path)
                if total_size < 2352 * 16:
                    raise UserOperationalError("O arquivo selecionado é pequeno demais ou inválido para ser um .BIN.")
                # Detecta modo 1 (offset 16) vs modo 2 XA/PS1/PS2 CD (offset 24) pelo cabeçalho ISO9660 CD001 no setor 16
                sector_size = 2352
                data_offset = 24 if ps1_mode else 16
                try:
                    with open(bin_path, 'rb') as probe:
                        probe.seek(16 * 2352)
                        sec16 = probe.read(64)
                        if len(sec16) >= 32:
                            if sec16[16:22] == b'\x01CD001':
                                data_offset = 16
                            elif sec16[24:30] == b'\x01CD001':
                                data_offset = 24
                except Exception:
                    pass

                data_size = 2048
                processed = 0
                with open(bin_path, 'rb') as f_in, open(iso_path, 'wb') as f_out:
                    while True:
                        sector = f_in.read(sector_size)
                        if not sector or len(sector) < data_offset + data_size:
                            break
                        f_out.write(sector[data_offset:data_offset + data_size])
                        processed += len(sector)
                        if processed % (sector_size * 2000) == 0 and total_size > 0:
                            progress_cb(min(processed / total_size, 0.99))
                progress_cb(1.0)
                done_cb(iso_path)
            except Exception as e:
                if iso_path and os.path.exists(iso_path):
                    try:
                        os.remove(iso_path)
                    except Exception:
                        pass
                err_cb(e)
            finally:
                TransferLockManager.release()
        threading.Thread(target=run, daemon=True).start()


class USBUtilWorker:
    _OPL_CRC_TABLE = None

    @classmethod
    def opl_usbutil_crc32(cls, name_bytes: bytes) -> int:
        """
        Bit-exact Open PS2 Loader / USBUtil (iso2opl.c) CRC32 for ul.cfg filenames.
        Uses inverted table crctab[255 - i] with polynomial 0x04C11DB7 and includes
        the trailing NUL terminator byte just like OPL's USBA_crc32().
        """
        if cls._OPL_CRC_TABLE is None:
            tbl = [0] * 256
            for i in range(256):
                c = (i << 24) & 0xFFFFFFFF
                for _ in range(8):
                    if c & 0x80000000:
                        c = (c << 1) & 0xFFFFFFFF
                    else:
                        c = ((c << 1) ^ 0x04C11DB7) & 0xFFFFFFFF
                tbl[255 - i] = c
            cls._OPL_CRC_TABLE = tbl
        tbl = cls._OPL_CRC_TABLE
        crc = 0
        for b in (name_bytes + b'\x00'):
            crc = tbl[(b ^ ((crc >> 24) & 0xFF)) & 0xFF] ^ ((crc << 8) & 0xFFFFFF00)
        return crc & 0xFFFFFFFF

    @staticmethod
    def _sanitize_opl_ascii_name(name: str) -> str:
        norm = unicodedata.normalize("NFKD", str(name or ""))
        ascii_only = norm.encode("ascii", "ignore").decode("ascii", "ignore")
        cleaned = re.sub(r'[^A-Za-z0-9 _\-\.]', '', ascii_only).strip()[:32]
        return cleaned or "PS2_Game"

    @staticmethod
    def _split_sync(iso_path, dst_dir, game_name, cb_prog, cancel_flag_ref=None):
        if not iso_path or not os.path.isfile(iso_path) or not dst_dir or not os.path.isdir(dst_dir):
            raise UserOperationalError("Caminho de origem (.ISO) ou pasta de destino inválido.")
        total_size = os.path.getsize(iso_path)
        if total_size < 2048:
            raise UserOperationalError("O arquivo ISO selecionado está vazio ou corrompido.")
        try:
            free_b = shutil.disk_usage(dst_dir).free
            if free_b < total_size + (8 * 1024 * 1024):
                raise UserOperationalError(
                    f"Espaço livre insuficiente no pendrive de destino "
                    f"(Necessário: {format_size(total_size)}, Livre: {format_size(free_b)})."
                )
        except UserOperationalError:
            raise
        except Exception:
            pass

        game_id = GameAnalyzer.extract_game_id(iso_path)
        if game_id == "Unknown" or len(game_id) < 8:
            clean_id = "SLUS_200.00"
        else:
            clean_id = ArtScraperWorker.format_opl_id(game_id)

        # IMPORTANT: Normalize to pure ASCII BEFORE computing real OPL CRC32 so filename matches ul.cfg in OPL!
        safe_name = USBUtilWorker._sanitize_opl_ascii_name(game_name)
        name_bytes = safe_name.encode('ascii', 'ignore')
        crc = USBUtilWorker.opl_usbutil_crc32(name_bytes)
        chunk_size = 1073741824  # 1 GB
        num_parts = max(1, (total_size + chunk_size - 1) // chunk_size)
        media_type = 0x14 if total_size >= 700 * 1024 * 1024 else 0x12
        cb_t = _throttle_prog(cb_prog)
        written_parts: list[str] = []
        try:
            with open(iso_path, 'rb') as f_in:
                for i in range(num_parts):
                    if cancel_flag_ref and cancel_flag_ref():
                        raise UserOperationalError("Operação cancelada pelo usuário.")
                    part_path = os.path.join(dst_dir, f"ul.{crc:08X}.{clean_id}.{i:02d}")
                    written_parts.append(part_path)
                    with open(part_path, 'wb') as f_out:
                        bytes_to_write = min(chunk_size, total_size - (i * chunk_size))
                        written = 0
                        while written < bytes_to_write:
                            if cancel_flag_ref and cancel_flag_ref():
                                raise UserOperationalError("Operação cancelada pelo usuário.")
                            buf = f_in.read(min(_IO_CHUNK, bytes_to_write - written))
                            if not buf:
                                break
                            f_out.write(buf)
                            written += len(buf)
                            if total_size > 0:
                                cb_t((i * chunk_size + written) / total_size)
        except Exception:
            for p in written_parts:
                try:
                    if os.path.exists(p):
                        os.remove(p)
                except Exception:
                    pass
            raise

        cfg_path = os.path.join(dst_dir, "ul.cfg")
        id_bytes = f"ul.{clean_id}".encode('ascii', 'ignore')
        entry = struct.pack(
            '<32s 15s B B 15x',
            name_bytes,
            id_bytes,
            num_parts,
            media_type
        )
        if len(entry) < 64:
            entry = entry.ljust(64, b'\x00')
        else:
            entry = entry[:64]

        # Deduplicate existing ul.cfg entry for the same game ID + title
        existing_entries = bytearray()
        if os.path.isfile(cfg_path):
            try:
                with open(cfg_path, 'rb') as fr:
                    raw_cfg = fr.read()
                for off in range(0, len(raw_cfg) - (len(raw_cfg) % 64), 64):
                    rec = raw_cfg[off:off + 64]
                    rec_name = rec[:32].split(b'\x00')[0]
                    rec_id = rec[32:47].split(b'\x00')[0]
                    if rec_name == name_bytes and rec_id == id_bytes:
                        continue
                    existing_entries.extend(rec)
            except Exception:
                existing_entries = bytearray()
        existing_entries.extend(entry)
        with open(cfg_path, 'wb') as f_cfg:
            f_cfg.write(existing_entries)

    @staticmethod
    def split_and_generate(iso_path, dst_dir, game_name, cb_prog, cb_done, cb_err, cancel_flag_ref=None):
        def run():
            TransferLockManager.acquire("Divisão USBUtil (FAT32)")
            try:
                USBUtilWorker._split_sync(iso_path, dst_dir, game_name, cb_prog, cancel_flag_ref)
                cb_prog(1.0)
                cb_done(True)
            except Exception as e:
                cb_err(e)
            finally:
                TransferLockManager.release()
        threading.Thread(target=run, daemon=True).start()


class RealIsoTool:
    @staticmethod
    def extract(src, dst, cb_prog, cb_done, cb_err):
        def run():
            TransferLockManager.acquire("Extração de ISO")
            try:
                os.makedirs(dst, exist_ok=True)
                abs_iso = os.path.abspath(src)

                if PYCDLIB_SUPPORT:
                    try:
                        iso = pycdlib.PyCdlib()
                        iso.open(abs_iso)
                        entries = []

                        def walk_iso(iso_dir):
                            for child in iso.list_children(iso_path=iso_dir):
                                if child is None or child.is_dot() or child.is_dotdot():
                                    continue
                                ident = child.file_identifier().decode('latin1', errors='ignore')
                                child_iso_path = (iso_dir.rstrip('/') + '/' + ident) if iso_dir != '/' else ('/' + ident)
                                clean_rel = ident.split(';')[0]
                                if child.is_dir():
                                    os.makedirs(os.path.join(dst, child_iso_path.lstrip('/').replace(';1', '')), exist_ok=True)
                                    walk_iso(child_iso_path)
                                else:
                                    rel_out = os.path.join(
                                        *[p.split(';')[0] for p in child_iso_path.lstrip('/').split('/')]
                                    ) if '/' in child_iso_path.lstrip('/') else clean_rel
                                    entries.append((child_iso_path, os.path.join(dst, rel_out)))

                        walk_iso('/')
                        total = len(entries) or 1
                        for idx, (i_path, out_file) in enumerate(entries):
                            os.makedirs(os.path.dirname(out_file), exist_ok=True)
                            with open(out_file, 'wb') as fo:
                                iso.get_file_from_iso_fp(fo, iso_path=i_path)
                            cb_prog((idx + 1) / total)
                        iso.close()
                        cb_prog(1.0)
                        return cb_done(True)
                    except Exception:
                        pass

                eng_type, eng_exe = ArchiveInstallWorker.find_fast_extractor()
                if eng_type == "7z" and eng_exe and os.path.isfile(eng_exe):
                    res = subprocess.run(
                        [eng_exe, "x", abs_iso, f"-o{dst}", "-y"],
                        capture_output=True, text=True,
                        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
                    )
                    if res.returncode == 0:
                        cb_prog(1.0)
                        return cb_done(True)

                ps_escaped = abs_iso.replace("'", "''")
                ps_mount = (
                    f"$img = Mount-DiskImage -ImagePath '{ps_escaped}' -PassThru; "
                    f"$vol = $img | Get-Volume; if ($vol) {{ Write-Output $vol.DriveLetter }} else {{ Write-Output '' }}"
                )
                result = subprocess.run(
                    ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_mount],
                    capture_output=True, text=True,
                    creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
                )
                drive_letter = result.stdout.strip()
                if not drive_letter:
                    raise UserOperationalError("Não foi possível montar ou extrair a estrutura desta imagem ISO.")
                try:
                    source_dir = f"{drive_letter}:\\"
                    files_list = []
                    for r, _, files in os.walk(source_dir):
                        for file in files:
                            files_list.append(os.path.join(r, file))
                    total_size = sum(os.path.getsize(f) for f in files_list) or 1
                    copied = 0
                    for s_path in files_list:
                        rel = os.path.relpath(s_path, source_dir)
                        d_path = os.path.join(dst, rel)
                        os.makedirs(os.path.dirname(d_path), exist_ok=True)
                        with open(s_path, 'rb') as fsrc, open(d_path, 'wb') as fdst:
                            while True:
                                buf = fsrc.read(_IO_CHUNK)
                                if not buf:
                                    break
                                fdst.write(buf)
                                copied += len(buf)
                                cb_prog(copied / total_size)
                finally:
                    try:
                        subprocess.run(
                            ["powershell", "-NoProfile", "-Command", f"Dismount-DiskImage -ImagePath '{ps_escaped}'"],
                            capture_output=True,
                            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
                        )
                    except Exception:
                        pass
                cb_prog(1.0)
                cb_done(True)
            except Exception as e:
                cb_err(str(e))
            finally:
                TransferLockManager.release()
        threading.Thread(target=run, daemon=True).start()

    @staticmethod
    def repack(src_dir, dst_iso, cb_prog, cb_done, cb_err):
        def run():
            TransferLockManager.acquire("Reempacotamento de Pasta para ISO")
            try:
                if not os.path.exists(src_dir):
                    raise Exception("Source folder does not exist.")
                if not PYCDLIB_SUPPORT:
                    raise Exception("pycdlib library is not available.")
                iso = pycdlib.PyCdlib()
                iso.new(interchange_level=3, vol_ident="PS2_GAME")
                cb_prog(0.1)
                files_to_add = []
                for root, _, files in os.walk(src_dir):
                    for f in files:
                        full_path = os.path.join(root, f)
                        rel_path = os.path.relpath(full_path, src_dir).replace('\\', '/').upper()
                        # Sanitiza caracteres para ISO9660
                        rel_parts = [re.sub(r'[^A-Z0-9_.]', '_', p) for p in rel_path.split('/')]
                        files_to_add.append((full_path, "/" + "/".join(rel_parts)))
                # Ordena colocando SYSTEM.CNF primeiro (boa prática de boot do PS2)
                files_to_add.sort(key=lambda x: (0 if x[1] == "/SYSTEM.CNF" else 1, x[1]))
                total = len(files_to_add) or 1
                added_dirs = set()
                for idx, (local_file, iso_entry) in enumerate(files_to_add):
                    iso_parts = iso_entry.strip('/').split('/')
                    current_dir = ""
                    for part in iso_parts[:-1]:
                        current_dir = (current_dir + "/" + part) if current_dir else ("/" + part)
                        if current_dir not in added_dirs:
                            try:
                                iso.add_directory(iso_path=current_dir)
                                added_dirs.add(current_dir)
                            except Exception:
                                pass
                    final_iso_name = iso_entry if ";" in iso_entry else (iso_entry + ";1")
                    iso.add_file(local_file, iso_path=final_iso_name)
                    cb_prog(0.1 + (0.55 * ((idx + 1) / total)))
                cb_prog(0.75)
                iso.write(dst_iso)
                iso.close()
                cb_prog(1.0)
                cb_done(True)
            except Exception as e:
                cb_err(str(e))
            finally:
                TransferLockManager.release()
        threading.Thread(target=run, daemon=True).start()

    @staticmethod
    def compress_zso(src, dst, level_str, cb_prog, cb_done, cb_err):
        def run():
            if not LZ4_SUPPORT:
                return cb_err(UserOperationalError("Módulo LZ4 não disponível nesta instalação."))
            TransferLockManager.acquire("Compressão ZSO")
            try:
                if not src or not os.path.isfile(src):
                    raise UserOperationalError("Arquivo ISO de origem não encontrado.")
                sector_size = 2048
                iso_size = os.path.getsize(src)
                if iso_size < 65536:
                    raise UserOperationalError("O arquivo selecionado é pequeno demais ou inválido para compressão ZSO.")
                total_blocks = (iso_size + sector_size - 1) // sector_size
                fast_mode = "Fast" in level_str
                with open(src, 'rb') as f_in, open(dst, 'wb') as f_out:
                    f_out.write(b'\x00' * 24)
                    f_out.write(b'\x00' * ((total_blocks + 1) * 4))
                    indices, write_pos = [], 24 + ((total_blocks + 1) * 4)
                    for i in range(total_blocks):
                        block_data = f_in.read(sector_size)
                        if not block_data:
                            break
                        if len(block_data) < sector_size:
                            block_data = block_data.ljust(sector_size, b'\x00')
                        pad = ((write_pos + 3) & ~3) - write_pos
                        if pad > 0:
                            f_out.write(b'\x00' * pad)
                            write_pos += pad
                        idx_val = write_pos >> 2
                        compressed = lz4.block.compress(
                            block_data, store_size=False,
                            mode='fast' if fast_mode else 'high_compression'
                        )
                        if len(compressed) >= len(block_data):
                            idx_val |= 0x80000000
                            f_out.write(block_data)
                            write_pos += len(block_data)
                        else:
                            f_out.write(compressed)
                            write_pos += len(compressed)
                        indices.append(idx_val)
                        if i % 1000 == 0 and total_blocks > 0:
                            cb_prog(i / total_blocks)
                    pad = ((write_pos + 3) & ~3) - write_pos
                    if pad > 0:
                        f_out.write(b'\x00' * pad)
                        write_pos += pad
                    indices.append(write_pos >> 2)
                    f_out.seek(24)
                    f_out.write(struct.pack(f'<{len(indices)}I', *indices))
                    f_out.seek(0)
                    f_out.write(struct.pack('<4s I Q I B B H', b'ZISO', 24, iso_size, sector_size, 1, 2, 0))
                cb_prog(1.0)
                cb_done(True)
            except Exception as e:
                if dst and os.path.exists(dst):
                    try:
                        os.remove(dst)
                    except Exception:
                        pass
                cb_err(e)
            finally:
                TransferLockManager.release()
        threading.Thread(target=run, daemon=True).start()

    @staticmethod
    def _compress_zso_sync(src, dst, level_str, cb_prog, cancel_ref=None):
        if not LZ4_SUPPORT:
            raise UserOperationalError("Módulo LZ4 não disponível nesta instalação.")
        if not src or not os.path.isfile(src):
            raise UserOperationalError("Arquivo ISO de origem não encontrado.")
        sector_size = 2048
        iso_size = os.path.getsize(src)
        if iso_size < 65536:
            raise UserOperationalError("O arquivo selecionado é pequeno demais ou inválido para compressão ZSO.")
        total_blocks = (iso_size + sector_size - 1) // sector_size
        fast_mode = "Fast" in str(level_str or "Fast")
        cb_t = _throttle_prog(cb_prog)
        try:
            with open(src, 'rb') as f_in, open(dst, 'wb') as f_out:
                f_out.write(b'\x00' * 24)
                f_out.write(b'\x00' * ((total_blocks + 1) * 4))
                indices, write_pos = [], 24 + ((total_blocks + 1) * 4)
                for i in range(total_blocks):
                    if cancel_ref and cancel_ref():
                        raise UserOperationalError("Operação cancelada pelo usuário.")
                    block_data = f_in.read(sector_size)
                    if not block_data:
                        break
                    if len(block_data) < sector_size:
                        block_data = block_data.ljust(sector_size, b'\x00')
                    pad = ((write_pos + 3) & ~3) - write_pos
                    if pad > 0:
                        f_out.write(b'\x00' * pad)
                        write_pos += pad
                    idx_val = write_pos >> 2
                    compressed = lz4.block.compress(
                        block_data, store_size=False,
                        mode='fast' if fast_mode else 'high_compression'
                    )
                    if len(compressed) >= len(block_data):
                        idx_val |= 0x80000000
                        f_out.write(block_data)
                        write_pos += len(block_data)
                    else:
                        f_out.write(compressed)
                        write_pos += len(compressed)
                    indices.append(idx_val)
                    if i % 512 == 0 and total_blocks > 0:
                        cb_t(i / total_blocks)
                pad = ((write_pos + 3) & ~3) - write_pos
                if pad > 0:
                    f_out.write(b'\x00' * pad)
                    write_pos += pad
                indices.append(write_pos >> 2)
                f_out.seek(24)
                f_out.write(struct.pack(f'<{len(indices)}I', *indices))
                f_out.seek(0)
                f_out.write(struct.pack('<4s I Q I B B H', b'ZISO', 24, iso_size, sector_size, 1, 2, 0))
            cb_t(1.0)
            return os.path.getsize(dst)
        except Exception:
            if dst and os.path.exists(dst):
                try:
                    os.remove(dst)
                except Exception:
                    pass
            raise

    @staticmethod
    def _decompress_zso_sync(src, dst, cb_prog, cancel_ref=None):
        if not LZ4_SUPPORT:
            raise UserOperationalError("Módulo LZ4 não disponível nesta instalação.")
        if not src or not os.path.isfile(src):
            raise UserOperationalError("Arquivo ZSO de origem não encontrado.")
        cb_t = _throttle_prog(cb_prog)
        try:
            with open(src, 'rb') as f_in:
                hdr = f_in.read(24)
                if len(hdr) < 24 or hdr[:4] != b'ZISO':
                    raise UserOperationalError("Cabeçalho ZISO inválido (este arquivo não é um .ZSO válido).")
                _magic, hdr_sz, total_bytes, block_size, _ver, align, _rsv = struct.unpack('<4s I Q I B B H', hdr)
                if block_size <= 0 or total_bytes <= 0:
                    raise UserOperationalError("Cabeçalho ZSO corrompido.")
                total_blocks = (total_bytes + block_size - 1) // block_size
                f_in.seek(hdr_sz)
                raw_idx = f_in.read((total_blocks + 1) * 4)
                if len(raw_idx) < (total_blocks + 1) * 4:
                    raise UserOperationalError("Tabela de índices ZSO truncada.")
                indices = struct.unpack(f'<{total_blocks + 1}I', raw_idx)
                written = 0
                with open(dst, 'wb') as f_out:
                    for i in range(total_blocks):
                        if cancel_ref and cancel_ref():
                            raise UserOperationalError("Operação cancelada pelo usuário.")
                        idx_cur = indices[i]
                        idx_nxt = indices[i + 1]
                        is_raw = bool(idx_cur & 0x80000000)
                        pos = (idx_cur & 0x7FFFFFFF) << align
                        nxt_pos = (idx_nxt & 0x7FFFFFFF) << align
                        read_len = max(0, nxt_pos - pos)
                        f_in.seek(pos)
                        chunk = f_in.read(read_len)
                        if is_raw:
                            block = chunk[:block_size]
                        else:
                            # Use explicit compressed flag bit & exact alignment trim (0..(1<<align)-1 bytes)
                            # NEVER rstrip(b'\x00') because real LZ4 literal payloads can end with 0x00!
                            block = None
                            max_pad = max(1, 1 << align)
                            for trim in range(min(max_pad, len(chunk))):
                                cand = chunk if trim == 0 else chunk[:-trim]
                                try:
                                    dec = lz4.block.decompress(cand, uncompressed_size=block_size)
                                    if len(dec) == block_size:
                                        block = dec
                                        break
                                except Exception:
                                    continue
                            if block is None:
                                raise UserOperationalError(f"Falha ao descomprimir bloco ZSO #{i} (arquivo corrompido).")
                        rem = total_bytes - written
                        if len(block) > rem:
                            block = block[:rem]
                        f_out.write(block)
                        written += len(block)
                        if i % 512 == 0 and total_blocks > 0:
                            cb_t(i / total_blocks)
            cb_t(1.0)
            return os.path.getsize(dst)
        except Exception:
            if dst and os.path.exists(dst):
                try:
                    os.remove(dst)
                except Exception:
                    pass
            raise

    @staticmethod
    def decompress_zso(src, dst, cb_prog, cb_done, cb_err):
        def run():
            TransferLockManager.acquire("Descompressão ZSO para ISO")
            try:
                RealIsoTool._decompress_zso_sync(src, dst, cb_prog)
                cb_prog(1.0)
                cb_done(True)
            except Exception as e:
                cb_err(e)
            finally:
                TransferLockManager.release()
        threading.Thread(target=run, daemon=True).start()

    @staticmethod
    def estimate_zso_output_size(src_path: str, to_zso: bool = True, fast_mode: bool = True) -> int:
        """
        Estimates output file size before conversion:
        - ZSO -> ISO: reads exact uncompressed_size directly from the 24-byte ZISO header.
        - ISO -> ZSO: samples 64 evenly distributed 2048B sectors with real LZ4 compression.
        """
        if not src_path or not os.path.isfile(src_path):
            return 0
        src_sz = os.path.getsize(src_path)
        if not to_zso:
            try:
                with open(src_path, 'rb') as f:
                    hdr = f.read(24)
                if len(hdr) == 24 and hdr[:4] == b'ZISO':
                    return int(struct.unpack('<4s I Q I B B H', hdr)[2])
            except Exception:
                pass
            return int(src_sz * 1.35)
        if not LZ4_SUPPORT or src_sz < 65536:
            return int(src_sz * 0.78)
        try:
            sector = 2048
            total_blocks = src_sz // sector
            samples = min(64, max(8, total_blocks))
            step = max(1, total_blocks // samples)
            raw_sum = 0
            comp_sum = 0
            mode = 'fast' if fast_mode else 'high_compression'
            with open(src_path, 'rb') as f:
                for k in range(samples):
                    blk_idx = min(total_blocks - 1, k * step)
                    f.seek(blk_idx * sector)
                    b = f.read(sector)
                    if len(b) < sector:
                        continue
                    c = lz4.block.compress(b, store_size=False, mode=mode)
                    raw_sum += sector
                    comp_sum += min(sector, len(c))
            if raw_sum > 0:
                ratio = comp_sum / float(raw_sum)
                overhead = 24 + ((total_blocks + 1) * 4)
                return min(src_sz, int(src_sz * ratio) + overhead)
        except Exception:
            pass
        return int(src_sz * 0.78)


class BatchIsoZsoWorker:
    """Batch ISO <-> ZSO converter with real space savings tracking & cancellation."""

    def __init__(
        self,
        items: list[dict],
        out_dir: str,
        to_zso: bool = True,
        level_str: str = "Fast",
        delete_originals: bool = False,
        cb_item_prog=None,
        cb_total_prog=None,
        cb_status=None,
        cb_done=None,
        cb_err=None,
    ):
        self.items = list(items or [])
        self.out_dir = str(out_dir or "").strip()
        self.to_zso = bool(to_zso)
        self.level_str = str(level_str or "Fast")
        self.delete_originals = bool(delete_originals)
        self.cb_item_prog = cb_item_prog
        self.cb_total_prog = cb_total_prog
        self.cb_status = cb_status
        self.cb_done = cb_done
        self.cb_err = cb_err
        self.cancel_flag = False

    def cancel(self):
        self.cancel_flag = True

    def start(self):
        def run():
            TransferLockManager.acquire("Conversão em Lote ISO/ZSO")
            try:
                if not self.items:
                    raise UserOperationalError("Adicione arquivos .ISO ou .ZSO à fila primeiro.")
                if not LZ4_SUPPORT:
                    raise UserOperationalError("Módulo LZ4 não disponível nesta instalação.")
                if self.out_dir:
                    os.makedirs(self.out_dir, exist_ok=True)

                total_in = 0
                total_out = 0
                converted = 0
                total_n = len(self.items)

                for idx, it in enumerate(self.items):
                    if self.cancel_flag:
                        raise UserOperationalError("Conversão em lote cancelada pelo usuário.")
                    src = it.get("path", "")
                    if not src or not os.path.isfile(src):
                        continue
                    in_sz = os.path.getsize(src)
                    base = os.path.splitext(os.path.basename(src))[0]
                    target_dir = self.out_dir if self.out_dir else os.path.dirname(src)
                    ext_out = ".zso" if self.to_zso else ".iso"
                    dst = os.path.join(target_dir, base + ext_out)
                    if os.path.normcase(os.path.abspath(dst)) == os.path.normcase(os.path.abspath(src)):
                        dst = os.path.join(target_dir, f"{base}_converted{ext_out}")

                    if callable(self.cb_status):
                        self.cb_status(f"[{idx + 1}/{total_n}] {'Comprimindo' if self.to_zso else 'Descomprimindo'}: {os.path.basename(src)}...")

                    def _prog(v, i=idx):
                        if callable(self.cb_item_prog):
                            self.cb_item_prog(v)
                        if callable(self.cb_total_prog):
                            self.cb_total_prog((i + v) / float(max(1, total_n)))

                    if self.to_zso:
                        out_sz = RealIsoTool._compress_zso_sync(
                            src, dst, self.level_str, _prog, cancel_ref=lambda: self.cancel_flag
                        )
                    else:
                        out_sz = RealIsoTool._decompress_zso_sync(
                            src, dst, _prog, cancel_ref=lambda: self.cancel_flag
                        )
                    total_in += in_sz
                    total_out += out_sz
                    converted += 1
                    if self.delete_originals and os.path.isfile(dst) and os.path.getsize(dst) > 0:
                        try:
                            os.remove(src)
                        except Exception:
                            pass

                if callable(self.cb_item_prog):
                    self.cb_item_prog(1.0)
                if callable(self.cb_total_prog):
                    self.cb_total_prog(1.0)
                if callable(self.cb_done):
                    self.cb_done({
                        "count": converted,
                        "total_in": total_in,
                        "total_out": total_out,
                        "saved_bytes": total_in - total_out,
                    })
            except Exception as ex:
                if callable(self.cb_err):
                    self.cb_err(ex)
            finally:
                TransferLockManager.release()

        threading.Thread(target=run, name="PS2Manager-BatchIsoZso", daemon=True).start()


class DriveManager:
    OPL_FOLDERS = ['DVD', 'CD', 'ART', 'CFG', 'VMC', 'CHT', 'APPS', 'THM', 'POPS']
    _drv_cache = (0.0, [])

    @staticmethod
    def get_drives(force=False):
        now = time.monotonic()
        if not force and (now - DriveManager._drv_cache[0]) < 1.2:
            return list(DriveManager._drv_cache[1])
        drives = []
        for p in psutil.disk_partitions(all=False):
            if p.fstype.lower() in ['fat32', 'exfat', 'ntfs', 'fat', 'fat16']:
                if p.device.upper().startswith('C:'):
                    continue
                try:
                    usage = psutil.disk_usage(p.mountpoint)
                    drives.append({
                        "device": p.device,
                        "mountpoint": p.mountpoint,
                        "fstype": p.fstype.upper(),
                        "total": usage.total,
                        "used": usage.used,
                        "free": usage.free,
                        "total_str": format_size(usage.total),
                        "used_str": format_size(usage.used),
                        "free_str": format_size(usage.free),
                        "percent": usage.percent
                    })
                except Exception:
                    continue
        DriveManager._drv_cache = (now, drives)
        return list(drives)

    @staticmethod
    def analyze_opl_structure(mountpoint):
        core_folders = ['DVD', 'CD', 'ART', 'CFG', 'VMC', 'CHT', 'APPS', 'POPS']
        struct_info = {d: os.path.isdir(os.path.join(mountpoint, d)) for d in core_folders}
        return {
            "folders": struct_info,
            "status": "VALID" if all(struct_info.values()) else ("PARTIAL" if any(struct_info.values()) else "EMPTY")
        }

    @staticmethod
    def create_opl_structure(mountpoint):
        created = []
        for f in DriveManager.OPL_FOLDERS:
            target = os.path.join(mountpoint, f)
            if not os.path.exists(target):
                os.makedirs(target, exist_ok=True)
                created.append(f)
        return created


class PhysicalDriveRipper:
    @staticmethod
    def get_optical_drives():
        drives = []
        try:
            bitmask = ctypes.windll.kernel32.GetLogicalDrives()
            for letter in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ':
                if bitmask & 1 and ctypes.windll.kernel32.GetDriveTypeW(f"{letter}:\\") == 5:
                    drives.append(f"{letter}:\\")
                bitmask >>= 1
        except Exception:
            pass
        return drives

    @staticmethod
    def rip_drive(drive_letter, output_target, force_iso, cb_prog, cb_done, cb_err):
        def run():
            TransferLockManager.acquire("Ripar Disco Óptico")
            try:
                drive_path = f"\\\\.\\{drive_letter[0]}:"
                if output_target.lower().endswith(".iso"):
                    output_file = output_target
                    os.makedirs(os.path.dirname(os.path.abspath(output_file)), exist_ok=True)
                else:
                    os.makedirs(output_target, exist_ok=True)
                    output_file = os.path.join(output_target, f"PS2_DISC_{int(time.time())}.iso")
                try:
                    total_size = psutil.disk_usage(drive_letter).total
                except Exception:
                    total_size = 4 * 1024 * 1024 * 1024
                copied = 0
                with open(drive_path, 'rb') as f_in, open(output_file, 'wb') as f_out:
                    while True:
                        chunk = f_in.read(2 * 1024 * 1024)
                        if not chunk:
                            break
                        f_out.write(chunk)
                        copied += len(chunk)
                        if total_size > 0:
                            cb_prog(min(copied / total_size, 1.0))
                cb_prog(1.0)
                cb_done(output_file)
            except Exception as e:
                cb_err(str(e))
            finally:
                TransferLockManager.release()
        threading.Thread(target=run, daemon=True).start()

    @staticmethod
    def rip_to_iso(drive_letter, output_target, cb_prog, cb_done, cb_err):
        return PhysicalDriveRipper.rip_drive(drive_letter, output_target, True, cb_prog, cb_done, cb_err)

    @staticmethod
    def analyze_disc(drive_letter):
        info = {"game_id": "Unknown", "region": "Unknown", "size_str": "Unknown", "status": "No Disc / Unreadable"}
        try:
            info["size_str"] = format_size(psutil.disk_usage(drive_letter).total)
            info["status"] = "Readable Disc"
            cnf_path = os.path.join(drive_letter, "SYSTEM.CNF")
            if os.path.exists(cnf_path):
                with open(cnf_path, "r", encoding="utf-8", errors="ignore") as f:
                    m = re.search(r'BOOT2\s*=\s*cdrom0:\\(.*?);', f.read(), re.IGNORECASE)
                    if m:
                        info["game_id"] = m.group(1).replace('_', '-').replace('.', '').upper()
                        info["region"] = GameAnalyzer.REGION_MAP.get(info["game_id"][:4], "Unknown")
                        info["status"] = "Valid PS2 Disc"
        except Exception:
            pass
        return info


class DvdBurnerWorker:
    @staticmethod
    def list_burners():
        burners = []
        if WIN32COM_SUPPORT:
            try:
                disc_master = win32com.client.Dispatch("IMAPI2.MsftDiscMaster2")
                for i in range(disc_master.Count):
                    rec_id = disc_master.Item(i)
                    rec = win32com.client.Dispatch("IMAPI2.MsftDiscRecorder2")
                    rec.InitializeDiscRecorder(rec_id)
                    mps = rec.VolumeMountPoints
                    mp_str = mps[0] if len(mps) > 0 else f"Drive_{i}"
                    name = f"{rec.VendorId.strip()} {rec.ProductId.strip()}".strip()
                    burners.append({"id": mp_str, "mount": mp_str, "name": f"{mp_str} ({name or 'DVD-RW'})"})
            except Exception:
                pass
        if not burners:
            for d in PhysicalDriveRipper.get_optical_drives():
                burners.append({"id": d, "mount": d, "name": f"{d} (Optical Drive)"})
        return burners

    @staticmethod
    def burn(iso_path, drive_id, speed_str, cb_prog, cb_done, cb_err):
        def run():
            TransferLockManager.acquire(t("tab_burn"))
            try:
                if not os.path.isfile(iso_path):
                    raise UserOperationalError(t("burn_err_select_iso"))
                drive_letter = drive_id[0] if drive_id else ""
                if not drive_letter or not os.path.exists(f"{drive_letter}:\\"):
                    raise UserOperationalError(t("burn_err_nomedia"))

                cb_prog(0.1)
                cmd = ["isoburn.exe", "/Q", f"{drive_letter}:", os.path.abspath(iso_path)]
                try:
                    proc = subprocess.Popen(cmd)
                except FileNotFoundError:
                    raise UserOperationalError("Gravador de disco do Windows (isoburn.exe) não encontrado neste sistema.")
                proc.wait()
                if proc.returncode == 0:
                    cb_prog(1.0)
                    cb_done(True)
                else:
                    raise UserOperationalError(t("burn_err_title"))
            except Exception as e:
                cb_err(e)
            finally:
                TransferLockManager.release()
        threading.Thread(target=run, daemon=True).start()


class SingleInstallWorker:
    @staticmethod
    def install(iso_path, target_drive, game_name, auto_cover, cb_prog, cb_done, cb_err):
        def run():
            dest_file = ""
            temp_converted_iso = ""
            TransferLockManager.acquire("Instalação de Jogo no Pendrive")
            try:
                if not iso_path or not os.path.isfile(iso_path):
                    raise UserOperationalError("Arquivo ISO/ZSO do jogo não encontrado.")
                mp = target_drive.get('mountpoint', target_drive.get('device', ''))
                if not mp or not os.path.exists(mp):
                    raise UserOperationalError("Unidade USB de destino não está acessível.")

                ext = os.path.splitext(iso_path)[1].lower()
                src_path = iso_path
                cb_t = _throttle_prog(cb_prog)

                # Properly convert raw 2352-byte CD .BIN files to standard 2048-byte .ISO before installing
                if ext == ".bin":
                    tmp_base = ArchiveInstallWorker.get_staging_base()
                    temp_converted_iso = os.path.join(tmp_base, f"ps2m_binconv_{os.getpid()}_{int(time.time()*1000)}.iso")
                    conv_ev = threading.Event()
                    conv_err = []
                    BinConverter.convert(
                        iso_path,
                        temp_converted_iso,
                        progress_cb=lambda v: cb_t(0.02 + 0.28 * v),
                        done_cb=lambda _p: conv_ev.set(),
                        err_cb=lambda e: (conv_err.append(e), conv_ev.set()),
                        ps1_mode=True,
                    )
                    conv_ev.wait()
                    if conv_err or not os.path.isfile(temp_converted_iso):
                        raise UserOperationalError(
                            f"Falha ao converter imagem CD .BIN para .ISO: {conv_err[0] if conv_err else 'erro'}"
                        )
                    src_path = temp_converted_iso
                    ext = ".iso"
                elif ext not in ('.iso', '.zso'):
                    ext = '.iso'

                size = os.path.getsize(src_path)
                if size < 2048:
                    raise UserOperationalError("O arquivo do jogo selecionado está vazio ou corrompido.")
                try:
                    free_b = shutil.disk_usage(mp).free
                    if free_b < size + (8 * 1024 * 1024):
                        raise UserOperationalError(
                            f"Espaço insuficiente no pendrive {mp} "
                            f"(Necessário: {format_size(size)}, Livre: {format_size(free_b)})."
                        )
                except UserOperationalError:
                    raise
                except Exception:
                    pass

                DriveManager.create_opl_structure(mp)
                fs = target_drive.get('fstype', 'FAT32').upper()
                game_id = GameAnalyzer.extract_game_id(src_path)
                opl_id = ArtScraperWorker.format_opl_id(game_id) if game_id != "Unknown" else ""
                clean_name = USBUtilWorker._sanitize_opl_ascii_name(game_name)

                if fs == "FAT32" and size > 4294967295 and ext == '.zso':
                    raise UserOperationalError(
                        "Este arquivo .ZSO é maior que 4 GB e não cabe em pendrives FAT32 (formato ZSO não pode ser dividido em ul.cfg). "
                        "Formate o pendrive em exFAT ou use a imagem .ISO."
                    )

                base_p = 0.30 if temp_converted_iso else 0.05
                span_p = 0.90 - base_p
                cb_t(base_p)
                if fs == "FAT32" and size > 4294967295 and ext == '.iso':
                    USBUtilWorker._split_sync(
                        src_path, mp, clean_name,
                        cb_prog=lambda v: cb_t(base_p + span_p * v)
                    )
                else:
                    target_folder = os.path.join(mp, "CD" if size < (700 * 1024 * 1024) else "DVD")
                    os.makedirs(target_folder, exist_ok=True)
                    final_filename = f"{opl_id}.{clean_name}{ext}" if opl_id else f"{clean_name}{ext}"
                    dest_file = os.path.join(target_folder, final_filename)
                    copied = 0
                    with open(src_path, 'rb') as f_src, open(dest_file, 'wb') as f_dst:
                        while True:
                            buf = f_src.read(_IO_CHUNK)
                            if not buf:
                                break
                            f_dst.write(buf)
                            copied += len(buf)
                            if size > 0:
                                cb_t(base_p + (span_p * (copied / size)))

                if auto_cover and game_id != "Unknown":
                    ArtScraperWorker.download_single_art(mp, game_id)

                cb_prog(1.0)
                cb_done(True)
            except Exception as e:
                if dest_file and os.path.exists(dest_file):
                    try:
                        os.remove(dest_file)
                    except Exception:
                        pass
                cb_err(e)
            finally:
                if temp_converted_iso and os.path.exists(temp_converted_iso):
                    try:
                        os.remove(temp_converted_iso)
                    except Exception:
                        pass
                TransferLockManager.release()
        threading.Thread(target=run, daemon=True).start()


class BatchInstallWorker:
    def __init__(self, items, target_drive, auto_cover, cb_item_prog, cb_total_prog, cb_log, cb_done):
        self.items = items
        self.target_drive = target_drive
        self.auto_cover = auto_cover
        self.cb_item_prog = cb_item_prog
        self.cb_total_prog = cb_total_prog
        self.cb_log = cb_log
        self.cb_done = cb_done
        self.cancel_flag = False

    def cancel(self):
        self.cancel_flag = True

    def start(self):
        def run():
            TransferLockManager.acquire("Fila de Instalação em Lote")
            try:
                total_items = len(self.items)
                if total_items == 0:
                    self.cb_done(True)
                    return
                for idx, item in enumerate(self.items):
                    if self.cancel_flag:
                        self.cb_log("Batch cancelled by user.")
                        break
                    iso_path = item.get('path', '')
                    title = item.get('name', os.path.splitext(os.path.basename(iso_path))[0])
                    self.cb_log(f"[{idx+1}/{total_items}] Installing: {title}...")

                    done_event = threading.Event()
                    item_error = []

                    def on_done(s):
                        done_event.set()

                    def on_err(e):
                        item_error.append(e)
                        done_event.set()

                    SingleInstallWorker.install(
                        iso_path, self.target_drive, title, self.auto_cover,
                        cb_prog=lambda v, i=idx: [
                            self.cb_item_prog(v),
                            self.cb_total_prog((i + v) / total_items)
                        ],
                        cb_done=on_done,
                        cb_err=on_err
                    )
                    done_event.wait()
                    if item_error:
                        self.cb_log(f"-> ERROR on {title}: {item_error[0]}")
                    else:
                        self.cb_log(f"-> SUCCESS: {title} installed.")
                    self.cb_total_prog((idx + 1) / total_items)

                self.cb_total_prog(1.0)
                self.cb_done(True)
            except Exception as e:
                self.cb_log(f"Fatal error in batch: {e}")
                self.cb_done(False)
            finally:
                TransferLockManager.release()
        threading.Thread(target=run, daemon=True).start()


class PCSX2Integration:
    @staticmethod
    def get_pcsx2_docs_dir():
        return os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "Documents", "PCSX2")

    @staticmethod
    def test_iso(iso_path, err_cb):
        def run():
            try:
                clean_iso_path = os.path.normpath(os.path.abspath(iso_path))
                if not os.path.exists(clean_iso_path):
                    return err_cb("Game ISO file not found.")
                docs_path = PCSX2Integration.get_pcsx2_docs_dir()
                etc_src = get_res_path(os.path.join("pcsx2", "ETC", "PCSX2"))
                if not os.path.exists(os.path.join(docs_path, "bios")) and os.path.exists(etc_src):
                    shutil.copytree(etc_src, docs_path, dirs_exist_ok=True)
                base_pcsx2 = get_res_path("pcsx2")
                exe_path = None
                custom_p = str(cfg.data.get("custom_pcsx2_path", "") or "").strip()
                if custom_p and os.path.exists(custom_p):
                    if os.path.isfile(custom_p):
                        exe_path = custom_p
                        base_pcsx2 = os.path.dirname(custom_p)
                    elif os.path.isdir(custom_p):
                        cand = next(
                            (os.path.join(custom_p, e) for e in ["pcsx2-qt.exe", "pcsx2-qtx64.exe", "pcsx2.exe"]
                             if os.path.exists(os.path.join(custom_p, e))),
                            None
                        )
                        if cand:
                            exe_path = cand
                            base_pcsx2 = custom_p
                if not exe_path:
                    exe_path = next(
                        (os.path.join(base_pcsx2, e) for e in ["pcsx2-qt.exe", "pcsx2-qtx64.exe", "pcsx2.exe"]
                         if os.path.exists(os.path.join(base_pcsx2, e))),
                        None
                    )
                if not exe_path:
                    msg_nf = t("emu_err_notfound")
                    if msg_nf == "emu_err_notfound":
                        msg_nf = "Executável do PCSX2 não encontrado na pasta 'pcsx2'."
                    return err_cb(UserOperationalError(msg_nf))
                subprocess.Popen([exe_path, clean_iso_path], cwd=base_pcsx2)
            except Exception as e:
                err_cb(e)
        threading.Thread(target=run, daemon=True).start()


class MigrationWorker:
    def __init__(self, drive, target_fs, callbacks, resume_data=None):
        self.drive = drive
        self.target_fs = target_fs
        self.cb_log = callbacks['log']
        self.cb_prog_total = callbacks['prog_total']
        self.cb_prog_step = callbacks['prog_step']
        self.cb_done = callbacks['done']
        self.tmp_dir = os.path.join(APP_DATA_DIR, "jogos.tmp")
        self.cancel_flag = False
        self.resume_data = resume_data

    def _copy_dir_with_progress(self, src_dir, dst_dir):
        os.makedirs(dst_dir, exist_ok=True)
        resume_target = self.resume_data.get("file") if isinstance(self.resume_data, dict) else None
        for r, _, f in os.walk(src_dir):
            for file in f:
                s_path = os.path.join(r, file)
                d_path = os.path.join(dst_dir, os.path.relpath(s_path, src_dir))
                os.makedirs(os.path.dirname(d_path), exist_ok=True)
                size = os.path.getsize(s_path)
                offset = 0
                if resume_target:
                    if os.path.normcase(os.path.abspath(s_path)) == os.path.normcase(os.path.abspath(resume_target)):
                        offset = min(size, max(0, int(self.resume_data.get("copied", 0) or 0)))
                        resume_target = None
                        self.resume_data = None
                    elif os.path.isfile(d_path) and os.path.getsize(d_path) == size:
                        continue
                copied = offset
                cb_t = _throttle_prog(self.cb_prog_step)
                last_save_ts = 0.0
                with open(s_path, 'rb') as fsrc, open(d_path, 'r+b' if (offset > 0 and os.path.exists(d_path)) else 'wb') as fdst:
                    fsrc.seek(offset)
                    if offset > 0:
                        fdst.seek(offset)
                    while True:
                        if self.cancel_flag:
                            raise Exception("Cancelled by user.")
                        buf = fsrc.read(_IO_CHUNK)
                        if not buf:
                            break
                        fdst.write(buf)
                        copied += len(buf)
                        cb_t(copied / size if size > 0 else 1)
                        now_s = time.monotonic()
                        if (now_s - last_save_ts) >= 1.0 or copied >= size:
                            last_save_ts = now_s
                            TransferStateManager.save("migration", self.drive['mountpoint'], self.target_fs, s_path, copied, size)

    def run(self):
        TransferLockManager.acquire("Migração e Formatação de Unidade")
        try:
            self.cb_prog_total(0.0)
            can_resume = bool(self.resume_data and os.path.isdir(self.tmp_dir))
            if not can_resume:
                self.resume_data = None
                self.cb_log("Checking Windows temporary disk space for backup...")
                src_total = 0
                for r, _, files in os.walk(self.drive['mountpoint']):
                    for fn in files:
                        try:
                            src_total += os.path.getsize(os.path.join(r, fn))
                        except Exception:
                            pass
                try:
                    tmp_parent = os.path.dirname(os.path.abspath(self.tmp_dir))
                    free_tmp = shutil.disk_usage(tmp_parent).free
                    if free_tmp < src_total + (64 * 1024 * 1024):
                        raise UserOperationalError(
                            f"Espaço insuficiente no disco do Windows para backup temporário "
                            f"(Necessário: {format_size(src_total)}, Livre: {format_size(free_tmp)})."
                        )
                except UserOperationalError:
                    raise
                except Exception:
                    pass
                self.cb_log("Backing up drive data...")
                self.cb_prog_total(0.1)
                if os.path.exists(self.tmp_dir):
                    shutil.rmtree(self.tmp_dir)
                self._copy_dir_with_progress(self.drive['mountpoint'], self.tmp_dir)
                self.cb_log(f"Formatting partition as {self.target_fs} via DiskPart...")
                self.cb_prog_total(0.45)
                script_path = os.path.join(os.environ.get("TEMP", APP_DATA_DIR), f"dp_{int(time.time())}.txt")
                vol_letter = self.drive['device'].replace(':', '').replace('\\', '')
                with open(script_path, "w") as f:
                    f.write(f"select volume {vol_letter}\nformat fs={self.target_fs} label=PS2USB quick\n")
                dp_res = subprocess.run(
                    f'diskpart /s "{script_path}"', shell=True, capture_output=True, text=True,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
                if os.path.exists(script_path):
                    os.remove(script_path)
                if dp_res.returncode != 0:
                    raise UserOperationalError(
                        "DiskPart falhou ao formatar a unidade. Execute o PS2Manager como Administrador e verifique se nenhum programa está usando o pendrive."
                    )
            self.cb_log("Restoring files & OPL folders to target drive...")
            self.cb_prog_total(0.55)
            self._copy_dir_with_progress(self.tmp_dir, self.drive['mountpoint'])
            DriveManager.create_opl_structure(self.drive['mountpoint'])
            self.cb_prog_total(0.95)
            if os.path.exists(self.tmp_dir):
                shutil.rmtree(self.tmp_dir)
            TransferStateManager.clear()
            self.cb_prog_total(1.0)
            self.cb_prog_step(1.0)
            self.cb_log("Migration completed successfully!")
            self.cb_done(True)
        except Exception as e:
            self.cb_log(f"ERROR: {str(e)}")
            self.cb_done(False)
        finally:
            TransferLockManager.release()


class CloneWorker:
    def __init__(self, src_drive, dst_drive, format_dst, format_src, callbacks, resume_data=None):
        self.src = src_drive
        self.dst = dst_drive
        self.f_dst = format_dst
        self.f_src = format_src
        self.cb_log = callbacks['log']
        self.cb_prog_total = callbacks['prog_total']
        self.cb_done = callbacks.get('done', lambda s: None)
        self.cancel_flag = False
        self.resume_data = resume_data

    def _diskpart_format(self, drive, fs, label):
        script_path = os.path.join(os.environ.get("TEMP", APP_DATA_DIR), f"dp_clone_{int(time.time())}.txt")
        vol_letter = drive.replace(':', '').replace('\\', '')
        with open(script_path, "w") as f:
            f.write(f"select volume {vol_letter}\nformat fs={fs} label={label} quick\n")
        dp_res = subprocess.run(
            f'diskpart /s "{script_path}"', shell=True, capture_output=True, text=True,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        if os.path.exists(script_path):
            os.remove(script_path)
        if dp_res.returncode != 0:
            raise UserOperationalError(
                f"DiskPart falhou ao formatar a unidade {vol_letter}:. Execute o PS2Manager como Administrador."
            )

    def run(self):
        TransferLockManager.acquire("Clonagem de Pendrive")
        try:
            self.cb_prog_total(0.0)
            if self.f_dst and not self.resume_data:
                self.cb_log("Formatting destination drive...")
                self._diskpart_format(self.dst['device'], self.src.get('fstype', 'FAT32'), "PS2USB")
            all_files = []
            for r, dirs, files in os.walk(self.src['mountpoint']):
                for d in dirs:
                    os.makedirs(os.path.join(self.dst['mountpoint'], os.path.relpath(os.path.join(r, d), self.src['mountpoint'])), exist_ok=True)
                for f in files:
                    all_files.append(os.path.join(r, f))
            total_bytes = sum(os.path.getsize(p) for p in all_files) or 1
            try:
                dst_free = shutil.disk_usage(self.dst['mountpoint']).free
                if dst_free < total_bytes + (16 * 1024 * 1024):
                    raise UserOperationalError(
                        f"Espaço insuficiente na unidade de destino ({self.dst['mountpoint']}) "
                        f"(Necessário: {format_size(total_bytes)}, Livre: {format_size(dst_free)})."
                    )
            except UserOperationalError:
                raise
            except Exception:
                pass
            done_bytes = 0
            for s_file in all_files:
                rel = os.path.relpath(s_file, self.src['mountpoint'])
                d_file = os.path.join(self.dst['mountpoint'], rel)
                os.makedirs(os.path.dirname(d_file), exist_ok=True)
                self.cb_log(f"Copying {rel}...")
                size = os.path.getsize(s_file)
                with open(s_file, 'rb') as fsrc, open(d_file, 'wb') as fdst:
                    while True:
                        if self.cancel_flag:
                            raise Exception("Cancelled by user.")
                        buf = fsrc.read(_IO_CHUNK)
                        if not buf:
                            break
                        fdst.write(buf)
                        done_bytes += len(buf)
                        self.cb_prog_total(min(done_bytes / total_bytes, 0.99))
            if self.f_src:
                self._diskpart_format(self.src['device'], "FAT32", "EMPTY_USB")
            TransferStateManager.clear()
            self.cb_prog_total(1.0)
            self.cb_log("Clone finished successfully!")
            self.cb_done(True)
        except Exception as e:
            self.cb_log(f"ERROR: {str(e)}")
            self.cb_done(False)
        finally:
            TransferLockManager.release()


class OplAppsManager:
    @staticmethod
    def install_app(app_name, elf_path, usb_mountpoint):
        try:
            if not app_name or not elf_path or not os.path.exists(elf_path):
                return "Invalid ELF file or app title."
            if not usb_mountpoint or not os.path.exists(usb_mountpoint):
                return "Target USB drive not accessible."
            apps_dir = os.path.join(usb_mountpoint, "APPS")
            safe_name = "".join(c for c in app_name if c.isalnum() or c in (' ', '_', '-')).strip()
            target_dir = os.path.join(apps_dir, safe_name)
            os.makedirs(target_dir, exist_ok=True)
            shutil.copy2(elf_path, os.path.join(target_dir, "boot.elf"))
            with open(os.path.join(target_dir, "title.cfg"), "w", encoding="utf-8") as f:
                f.write(f"title={app_name}\nboot=boot.elf\n")
            return True
        except Exception as e:
            return str(e)


class ArchiveInstallWorker:
    """
    High-speed integrated archive extractor + PS2 OPL game installer.
    Supports .zip, .7z, .rar (RAR4/RAR5), .tar, .gz, .tgz, .bz2, .xz, .cab, .lzma, etc.
    Enforces mandatory dual disk-space verification:
      1) Pre-extraction: predicts uncompressed size & checks BOTH Windows staging drive
         and destination Pendrive/HDD free space BEFORE unpacking.
      2) Post-extraction: measures exact real extracted game file sizes & re-verifies
         destination Pendrive/HDD free space (plus FAT32 >4GB split) BEFORE transferring.
    """

    SUPPORTED_EXTS = (
        ".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".bz2", ".tbz2",
        ".xz", ".txz", ".cab", ".lzma", ".zst", ".001", ".r00",
    )
    GAME_EXTS = (".iso", ".zso", ".bin")
    FAT32_LIMIT = 4294967295
    WIN_MARGIN_BYTES = 64 * 1024 * 1024
    DST_MARGIN_BYTES = 16 * 1024 * 1024

    def __init__(
        self,
        archive_path: str,
        dest_path: str,
        custom_name: str = "",
        auto_split_fat32: bool = True,
        auto_cover: bool = True,
        cb_prog=None,
        cb_status=None,
        cb_space=None,
        cb_log=None,
        cb_done=None,
        cb_err=None,
    ):
        self.archive_path = str(archive_path or "").strip()
        self.dest_path = str(dest_path or "").strip()
        self.custom_name = str(custom_name or "").strip()
        self.auto_split_fat32 = bool(auto_split_fat32)
        self.auto_cover = bool(auto_cover)
        self.cb_prog = cb_prog
        self.cb_status = cb_status
        self.cb_space = cb_space
        self.cb_log = cb_log
        self.cb_done = cb_done
        self.cb_err = cb_err
        self.cancel_flag = False
        self._active_proc = None

    def cancel(self):
        self.cancel_flag = True
        proc = self._active_proc
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass

    @staticmethod
    def _no_win_flag() -> int:
        return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if sys.platform == "win32" else 0

    @staticmethod
    def _is_win_exe_compatible(exe_path: str) -> bool:
        """Prevents WinError 216 when a 64-bit bundled helper runs on a 32-bit Windows OS."""
        if sys.platform != "win32" or not exe_path or not os.path.isfile(exe_path):
            return bool(exe_path and os.path.isfile(exe_path))
        os_is_64 = (
            struct.calcsize("P") * 8 == 64
            or "64" in str(os.environ.get("PROCESSOR_ARCHITEW6432", ""))
            or "64" in str(os.environ.get("PROCESSOR_ARCHITECTURE", ""))
        )
        if os_is_64:
            return True
        try:
            with open(exe_path, "rb") as f:
                if f.read(2) != b"MZ":
                    return True
                f.seek(0x3C)
                pe_off = struct.unpack("<I", f.read(4))[0]
                f.seek(pe_off + 4)
                mach = struct.unpack("<H", f.read(2))[0]
                return mach != 0x8664  # Reject AMD64 binary on pure 32-bit OS
        except Exception:
            return True

    @staticmethod
    def find_fast_extractor() -> tuple[str, str]:
        """Returns (engine_type, executable_path): '7z', 'tar', or 'python'."""
        # 1. Bundled fast integrated 7z engine inside PS2Manager tools/
        for cand in (
            get_res_path(os.path.join("tools", "7z_x86.exe")),
            os.path.join(BASE_DIR, "tools", "7z_x86.exe"),
            get_res_path(os.path.join("tools", "7z.exe")),
            os.path.join(BASE_DIR, "tools", "7z.exe"),
        ):
            if cand and os.path.isfile(cand) and ArchiveInstallWorker._is_win_exe_compatible(cand):
                return "7z", cand

        # 2. System 7-Zip binaries
        for cand in (
            shutil.which("7zz"),
            shutil.which("7z"),
            shutil.which("7za"),
            r"C:\Program Files\7-Zip\7z.exe",
            r"C:\Program Files (x86)\7-Zip\7z.exe",
            r"C:\WINDOWS\system32\7z.exe",
        ):
            if cand and os.path.isfile(cand) and ArchiveInstallWorker._is_win_exe_compatible(cand):
                return "7z", cand

        # 3. Native Windows bsdtar / libarchive (Win10/11; usually absent on Win8/8.1)
        for cand in (shutil.which("tar"), r"C:\WINDOWS\system32\tar.exe"):
            if cand and os.path.isfile(cand) and ArchiveInstallWorker._is_win_exe_compatible(cand):
                return "tar", cand

        return "python", ""

    @staticmethod
    def get_staging_base() -> str:
        """Selects the Windows temp directory on the drive with the most available space."""
        candidates = []
        for d in (
            tempfile.gettempdir(),
            os.path.join(APP_DATA_DIR, "extract_tmp"),
            os.path.join(BASE_DIR, "extract_tmp"),
        ):
            if not d:
                continue
            try:
                probe = d if os.path.exists(d) else os.path.dirname(os.path.abspath(d))
                if os.path.exists(probe):
                    free_b = shutil.disk_usage(probe).free
                    candidates.append((free_b, d))
            except Exception:
                pass
        if candidates:
            candidates.sort(key=lambda x: x[0], reverse=True)
            best = candidates[0][1]
            os.makedirs(best, exist_ok=True)
            return best
        fallback = os.path.join(APP_DATA_DIR, "extract_tmp")
        os.makedirs(fallback, exist_ok=True)
        return fallback

    @staticmethod
    def detect_fs_type(path: str) -> str:
        if not path:
            return "UNKNOWN"
        abs_p = os.path.abspath(path)
        for d in DriveManager.get_drives():
            mp = d.get("mountpoint", "")
            if mp and os.path.normcase(abs_p).startswith(os.path.normcase(mp)):
                return str(d.get("fstype", "UNKNOWN") or "UNKNOWN").upper()
        if sys.platform == "win32":
            try:
                drive = os.path.splitdrive(abs_p)[0]
                if drive:
                    root = drive + "\\"
                    fs_buf = ctypes.create_unicode_buffer(64)
                    vol_buf = ctypes.create_unicode_buffer(64)
                    if ctypes.windll.kernel32.GetVolumeInformationW(
                        root, vol_buf, 64, None, None, None, fs_buf, 64
                    ):
                        return (fs_buf.value or "UNKNOWN").upper()
            except Exception:
                pass
        return "UNKNOWN"

    @classmethod
    def _inspect_entries_7z(cls, seven_z: str, archive_path: str) -> tuple[int, list[dict]]:
        cmd = [seven_z, "l", "-slt", "-ba", "-p-", archive_path]
        r = subprocess.run(
            cmd, capture_output=True, text=True, errors="replace",
            creationflags=cls._no_win_flag(), timeout=60
        )
        if r.returncode != 0:
            err_txt = (r.stderr or r.stdout or "").strip()
            low = err_txt.lower()
            if "wrong password" in low or "encrypted" in low or "password" in low:
                raise UserOperationalError("Este arquivo compactado está protegido por senha (criptografado).")
            if "cannot open" in low or "is not archive" in low or "headers error" in low:
                raise UserOperationalError("Não foi possível abrir o arquivo compactado (formato inválido ou corrompido).")
            raise UserOperationalError(f"Falha ao inspecionar o arquivo compactado: {err_txt[:220] or 'erro desconhecido'}")

        entries = []
        cur = {}
        for line in r.stdout.splitlines():
            s = line.strip()
            if not s:
                if cur.get("path"):
                    entries.append(cur)
                cur = {}
                continue
            if " = " in s:
                k, v = s.split(" = ", 1)
                kl = k.strip().lower()
                if kl == "path":
                    cur["path"] = v.strip()
                elif kl == "size":
                    try:
                        cur["size"] = int(v.strip())
                    except Exception:
                        cur["size"] = 0
                elif kl == "folder":
                    cur["is_dir"] = (v.strip() == "+")
                elif kl == "encrypted":
                    if v.strip() == "+":
                        raise UserOperationalError("Este arquivo compactado está protegido por senha (criptografado).")
        if cur.get("path"):
            entries.append(cur)

        files = [e for e in entries if not e.get("is_dir", False)]
        total_u = sum(max(0, int(e.get("size", 0) or 0)) for e in files)
        return total_u, files

    @classmethod
    def _inspect_entries_zip(cls, archive_path: str) -> tuple[int, list[dict]]:
        with zipfile.ZipFile(archive_path, "r") as zf:
            files = []
            for info in zf.infolist():
                if info.is_dir():
                    continue
                if info.flag_bits & 0x1:
                    raise UserOperationalError("Este arquivo .ZIP está protegido por senha (criptografado).")
                files.append({"path": info.filename, "size": int(info.file_size or 0)})
        total_u = sum(max(0, int(e.get("size", 0) or 0)) for e in files)
        return total_u, files

    @classmethod
    def _inspect_entries_tar(cls, archive_path: str) -> tuple[int, list[dict]]:
        files = []
        with tarfile.open(archive_path, "r:*") as tf:
            for m in tf.getmembers():
                if m.isfile():
                    files.append({"path": m.name, "size": int(m.size or 0)})
        total_u = sum(max(0, int(e.get("size", 0) or 0)) for e in files)
        return total_u, files

    @classmethod
    def inspect_archive(cls, archive_path: str, dest_path: str = "") -> dict:
        """
        Inspects the archive BEFORE extraction to predict uncompressed size, detect
        contained PS2 game images, and measure free space on Windows + Destination drive.
        """
        if not archive_path or not os.path.isfile(archive_path):
            raise UserOperationalError("Selecione um arquivo compactado válido (.zip, .7z, .rar, etc.).")

        comp_size = os.path.getsize(archive_path)
        if comp_size < 16:
            raise UserOperationalError("O arquivo compactado está vazio ou corrompido.")

        engine, exe_path = cls.find_fast_extractor()
        ext = os.path.splitext(archive_path)[1].lower()
        entries: list[dict] = []
        total_uncomp = 0
        estimated_mode = "header"

        if ext == ".zip":
            try:
                total_uncomp, entries = cls._inspect_entries_zip(archive_path)
            except UserOperationalError:
                raise
            except Exception:
                if engine == "7z":
                    total_uncomp, entries = cls._inspect_entries_7z(exe_path, archive_path)
                else:
                    raise UserOperationalError("Arquivo .ZIP inválido ou corrompido.")
        elif engine == "7z":
            total_uncomp, entries = cls._inspect_entries_7z(exe_path, archive_path)
        elif ext in (".tar", ".gz", ".tgz", ".bz2", ".tbz2", ".xz", ".txz"):
            try:
                total_uncomp, entries = cls._inspect_entries_tar(archive_path)
            except Exception:
                estimated_mode = "heuristic"
                total_uncomp = int(comp_size * 1.45)
        elif engine == "tar":
            r = subprocess.run(
                [exe_path, "-tvf", archive_path],
                capture_output=True, text=True, errors="replace",
                creationflags=cls._no_win_flag(), timeout=60
            )
            if r.returncode == 0 and r.stdout.strip():
                for line in r.stdout.splitlines():
                    parts = line.split()
                    if len(parts) >= 9 and not parts[0].startswith("d"):
                        try:
                            sz = int(parts[4])
                        except Exception:
                            sz = 0
                        name = " ".join(parts[8:])
                        entries.append({"path": name, "size": sz})
                total_uncomp = sum(e["size"] for e in entries)
            else:
                estimated_mode = "heuristic"
                total_uncomp = int(comp_size * 1.40)
        else:
            raise UserOperationalError(
                f"Formato '{ext}' não suportado sem o extrator integrado 7z.exe."
            )

        if total_uncomp <= 0:
            estimated_mode = "heuristic"
            total_uncomp = max(int(comp_size * 1.40), comp_size + (32 * 1024 * 1024))

        game_entries = [
            e for e in entries
            if os.path.splitext(e.get("path", ""))[1].lower() in cls.GAME_EXTS
        ]
        predicted_game_bytes = sum(max(0, int(e.get("size", 0) or 0)) for e in game_entries)
        if predicted_game_bytes <= 0:
            predicted_game_bytes = total_uncomp

        staging_base = cls.get_staging_base()
        win_free = shutil.disk_usage(staging_base).free
        win_drive = os.path.splitdrive(os.path.abspath(staging_base))[0] or staging_base

        dst_free = 0
        dst_fs = "UNKNOWN"
        dst_ok = True
        if dest_path and os.path.exists(dest_path):
            dst_free = shutil.disk_usage(dest_path).free
            dst_fs = cls.detect_fs_type(dest_path)
            dst_ok = dst_free >= (predicted_game_bytes + cls.DST_MARGIN_BYTES)

        win_ok = win_free >= (total_uncomp + cls.WIN_MARGIN_BYTES)
        engine_label = (
            "7-Zip Integrado (Multi-Thread)" if engine == "7z"
            else ("Windows bsdtar (libarchive)" if engine == "tar" else "Python Zip Engine")
        )

        return {
            "archive_path": archive_path,
            "compressed_bytes": comp_size,
            "predicted_extract_bytes": total_uncomp,
            "predicted_game_bytes": predicted_game_bytes,
            "estimated_mode": estimated_mode,
            "entries_count": len(entries),
            "game_entries": game_entries,
            "staging_base": staging_base,
            "win_drive": win_drive,
            "win_free_bytes": win_free,
            "win_ok": win_ok,
            "dst_free_bytes": dst_free,
            "dst_fs": dst_fs,
            "dst_ok": dst_ok,
            "engine": engine,
            "engine_label": engine_label,
            "exe_path": exe_path,
        }

    def _emit_status(self, msg: str):
        if callable(self.cb_status):
            self.cb_status(msg)
        if callable(self.cb_log):
            self.cb_log(msg)

    def _emit_space(self, data: dict):
        if callable(self.cb_space):
            self.cb_space(data)

    def _extract_with_7z(self, exe_path: str, stage_dir: str, cb_t):
        cmd = [exe_path, "x", "-y", "-aoa", "-mmt=on", "-bsp1", "-p-", f"-o{stage_dir}", self.archive_path]
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=self._no_win_flag(),
        )
        self._active_proc = proc
        stderr_chunks: list[bytes] = []

        def _drain_stderr():
            try:
                if proc.stderr:
                    total_err = 0
                    while True:
                        chunk = proc.stderr.read(4096)
                        if not chunk:
                            break
                        if total_err < 32768:
                            stderr_chunks.append(chunk)
                            total_err += len(chunk)
            except Exception:
                pass

        err_t = threading.Thread(target=_drain_stderr, daemon=True)
        err_t.start()
        buf = bytearray()
        pct_re = re.compile(r"(\d{1,3})%")
        try:
            while True:
                if self.cancel_flag:
                    try:
                        proc.terminate()
                        proc.wait(timeout=2)
                    except Exception:
                        try:
                            proc.kill()
                        except Exception:
                            pass
                    raise UserOperationalError("Operação cancelada pelo usuário.")
                ch = proc.stdout.read(1) if proc.stdout else b""
                if not ch:
                    if proc.poll() is not None:
                        break
                    time.sleep(0.02)
                    continue
                if ch in (b"\r", b"\n"):
                    line = buf.decode("utf-8", errors="ignore").strip()
                    buf.clear()
                    m = pct_re.search(line)
                    if m:
                        pct = max(0, min(100, int(m.group(1))))
                        cb_t(0.05 + 0.45 * (pct / 100.0))
                else:
                    if len(buf) < 512:
                        buf.extend(ch)
            rc = proc.wait()
            err_t.join(timeout=2.0)
            stderr_txt = b"".join(stderr_chunks).decode("utf-8", errors="ignore").strip()
        finally:
            self._active_proc = None

        if self.cancel_flag:
            raise UserOperationalError("Operação cancelada pelo usuário.")
        if rc != 0:
            low = stderr_txt.lower()
            if "wrong password" in low or "encrypted" in low:
                raise UserOperationalError("Arquivo compactado protegido por senha (não suportado).")
            if "no space" in low or "disk full" in low or "not enough space" in low:
                raise UserOperationalError("Espaço insuficiente no disco do Windows durante a descompactação.")
            raise UserOperationalError(f"Erro ao descompactar arquivo (código {rc}): {stderr_txt[:220]}")

    def _extract_with_tar(self, exe_path: str, stage_dir: str, cb_t):
        cmd = [exe_path, "-xf", self.archive_path, "-C", stage_dir]
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=self._no_win_flag(),
        )
        self._active_proc = proc
        stderr_chunks: list[bytes] = []

        def _drain_stderr():
            try:
                if proc.stderr:
                    total_err = 0
                    while True:
                        chunk = proc.stderr.read(4096)
                        if not chunk:
                            break
                        if total_err < 32768:
                            stderr_chunks.append(chunk)
                            total_err += len(chunk)
            except Exception:
                pass

        err_t = threading.Thread(target=_drain_stderr, daemon=True)
        err_t.start()
        fake_p = 0.08
        try:
            while proc.poll() is None:
                if self.cancel_flag:
                    try:
                        proc.terminate()
                        proc.wait(timeout=2)
                    except Exception:
                        try:
                            proc.kill()
                        except Exception:
                            pass
                    raise UserOperationalError("Operação cancelada pelo usuário.")
                fake_p = min(0.47, fake_p + 0.006)
                cb_t(fake_p)
                time.sleep(0.15)
            rc = proc.returncode
            err_t.join(timeout=2.0)
            stderr_txt = b"".join(stderr_chunks).decode("utf-8", errors="ignore").strip()
        finally:
            self._active_proc = None

        if self.cancel_flag:
            raise UserOperationalError("Operação cancelada pelo usuário.")
        if rc != 0:
            raise UserOperationalError(f"Falha ao descompactar via bsdtar: {stderr_txt[:220]}")

    def _extract_with_zipfile(self, stage_dir: str, total_est: int, cb_t):
        written = 0
        denom = max(1, int(total_est or 1))
        abs_stage = os.path.abspath(stage_dir)
        with zipfile.ZipFile(self.archive_path, "r") as zf:
            for info in zf.infolist():
                if self.cancel_flag:
                    raise UserOperationalError("Operação cancelada pelo usuário.")
                if info.is_dir():
                    continue
                rel = info.filename.replace("\\", "/").lstrip("/")
                if not rel or ".." in rel.split("/"):
                    continue
                out_p = os.path.abspath(os.path.join(abs_stage, *rel.split("/")))
                if not out_p.startswith(abs_stage + os.sep):
                    continue
                os.makedirs(os.path.dirname(out_p), exist_ok=True)
                with zf.open(info, "r") as src, open(out_p, "wb") as dst:
                    while True:
                        if self.cancel_flag:
                            raise UserOperationalError("Operação cancelada pelo usuário.")
                        chunk = src.read(_IO_CHUNK)
                        if not chunk:
                            break
                        dst.write(chunk)
                        written += len(chunk)
                        cb_t(0.05 + 0.45 * min(1.0, written / float(denom)))

    def _collect_extracted_games(self, stage_dir: str) -> list[str]:
        isos = []
        bins = []
        for r, _, files in os.walk(stage_dir):
            for fn in sorted(files):
                low = fn.lower()
                fp = os.path.join(r, fn)
                if low.endswith((".iso", ".zso")):
                    if os.path.getsize(fp) >= 2048:
                        isos.append(fp)
                elif low.endswith(".bin"):
                    if os.path.getsize(fp) >= 1024 * 1024:
                        bins.append(fp)
        return isos if isos else bins

    def start(self):
        def run():
            stage_dir = ""
            created_dest_files: list[str] = []
            TransferLockManager.acquire("Extração e Instalação de Arquivo Compactado")
            try:
                if not self.archive_path or not os.path.isfile(self.archive_path):
                    raise UserOperationalError("Selecione um arquivo compactado válido (.zip, .7z, .rar, etc.).")
                if not self.dest_path or not os.path.exists(self.dest_path):
                    raise UserOperationalError("Selecione um pendrive, HD ou pasta de destino acessível.")

                cb_t = _throttle_prog(self.cb_prog)
                cb_t(0.02)

                # --- STAGE 1: PRE-EXTRACTION INSPECTION & DUAL SPACE CHECK ---
                self._emit_status("1/4 Analisando arquivo compactado e espaço livre (Windows + Destino)...")
                info = self.inspect_archive(self.archive_path, self.dest_path)
                self._emit_space({
                    "phase": "pre",
                    "predicted_bytes": info["predicted_extract_bytes"],
                    "predicted_game_bytes": info["predicted_game_bytes"],
                    "win_free": info["win_free_bytes"],
                    "win_drive": info["win_drive"],
                    "win_ok": info["win_ok"],
                    "dst_free": info["dst_free_bytes"],
                    "dst_fs": info["dst_fs"],
                    "dst_ok": info["dst_ok"],
                    "real_bytes": None,
                    "engine_label": info["engine_label"],
                })

                if not info["win_ok"]:
                    raise UserOperationalError(
                        f"Espaço insuficiente no Windows ({info['win_drive']}) para descompactar!\n"
                        f"Necessário (~com margem): {format_size(info['predicted_extract_bytes'] + self.WIN_MARGIN_BYTES)}\n"
                        f"Disponível no Windows: {format_size(info['win_free_bytes'])}"
                    )
                if not info["dst_ok"]:
                    raise UserOperationalError(
                        f"Espaço insuficiente no destino ({self.dest_path}) antes da descompactação!\n"
                        f"Tamanho provável do jogo: {format_size(info['predicted_game_bytes'])}\n"
                        f"Disponível no pendrive/HD: {format_size(info['dst_free_bytes'])}"
                    )

                # --- STAGE 2: HIGH-SPEED EXTRACTION TO WINDOWS STAGING ---
                stage_dir = os.path.join(
                    info["staging_base"],
                    f"ps2m_ext_{os.getpid()}_{int(time.time() * 1000)}"
                )
                os.makedirs(stage_dir, exist_ok=True)
                self._emit_status(f"2/4 Descompactando com {info['engine_label']}...")

                engine = info["engine"]
                exe_path = info["exe_path"]
                ext = os.path.splitext(self.archive_path)[1].lower()
                if engine == "7z":
                    self._extract_with_7z(exe_path, stage_dir, cb_t)
                elif ext == ".zip":
                    self._extract_with_zipfile(stage_dir, info["predicted_extract_bytes"], cb_t)
                elif engine == "tar":
                    self._extract_with_tar(exe_path, stage_dir, cb_t)
                else:
                    raise UserOperationalError(f"Sem extrator disponível para o formato '{ext}'.")

                cb_t(0.50)

                # --- STAGE 3: POST-EXTRACTION REAL SIZE & SPACE RE-VERIFICATION ---
                self._emit_status("3/4 Re-verificando tamanho real descompactado e espaço no destino...")
                games = self._collect_extracted_games(stage_dir)
                if not games:
                    raise UserOperationalError(
                        "Nenhum arquivo de jogo PS2 (.iso, .zso ou .bin) foi encontrado após descompactar este arquivo."
                    )

                real_total_bytes = sum(os.path.getsize(g) for g in games)
                fresh_win_free = shutil.disk_usage(info["staging_base"]).free
                fresh_dst_free = shutil.disk_usage(self.dest_path).free
                dst_fs = self.detect_fs_type(self.dest_path)
                post_dst_ok = fresh_dst_free >= (real_total_bytes + self.DST_MARGIN_BYTES)

                self._emit_space({
                    "phase": "post",
                    "predicted_bytes": info["predicted_extract_bytes"],
                    "predicted_game_bytes": info["predicted_game_bytes"],
                    "real_bytes": real_total_bytes,
                    "win_free": fresh_win_free,
                    "win_drive": info["win_drive"],
                    "win_ok": True,
                    "dst_free": fresh_dst_free,
                    "dst_fs": dst_fs,
                    "dst_ok": post_dst_ok,
                    "engine_label": info["engine_label"],
                    "games_found": len(games),
                })

                if not post_dst_ok:
                    raise UserOperationalError(
                        f"Espaço insuficiente no destino ({self.dest_path}) após descompactar!\n"
                        f"Tamanho real extraído: {format_size(real_total_bytes)}\n"
                        f"Disponível no pendrive/HD: {format_size(fresh_dst_free)}"
                    )

                for g_path in games:
                    g_sz = os.path.getsize(g_path)
                    g_ext = os.path.splitext(g_path)[1].lower()
                    if dst_fs == "FAT32" and g_sz > self.FAT32_LIMIT:
                        if g_ext == ".zso":
                            raise UserOperationalError(
                                "O jogo .ZSO extraído tem mais de 4 GB e não cabe em unidade FAT32 "
                                "(arquivos ZSO não podem ser divididos em ul.cfg). Use exFAT ou formato .ISO."
                            )
                        if not self.auto_split_fat32:
                            raise UserOperationalError(
                                f"O jogo extraído ({format_size(g_sz)}) excede o limite de 4 GB do FAT32. "
                                "Ative a opção 'Dividir automaticamente > 4 GB (USBUtil)' ou use exFAT."
                            )

                # --- STAGE 4: FAST TRANSFER TO DESTINATION PENDRIVE / HDD ---
                DriveManager.create_opl_structure(self.dest_path)
                installed_outputs: list[str] = []
                total_to_copy = max(1, real_total_bytes)
                copied_global = 0
                t0 = time.monotonic()

                for idx, g_path in enumerate(games):
                    if self.cancel_flag:
                        raise UserOperationalError("Operação cancelada pelo usuário.")

                    src_file = g_path
                    g_ext = os.path.splitext(g_path)[1].lower()
                    if g_ext == ".bin":
                        # Auto-convert raw 2352-byte PS2 CD .BIN -> standard 2048-byte .ISO inside staging
                        iso_conv = os.path.splitext(g_path)[0] + ".iso"
                        self._emit_status(f"4/4 Convertendo CD .BIN para .ISO ({os.path.basename(g_path)})...")
                        conv_err = []
                        conv_ev = threading.Event()
                        BinConverter.convert(
                            g_path, iso_conv,
                            progress_cb=lambda _v: None,
                            done_cb=lambda _ok: conv_ev.set(),
                            err_cb=lambda e: (conv_err.append(e), conv_ev.set()),
                            ps1_mode=True,
                        )
                        conv_ev.wait()
                        if conv_err or not os.path.isfile(iso_conv):
                            raise UserOperationalError(f"Falha ao converter .BIN para .ISO: {conv_err[0] if conv_err else 'erro'}")
                        src_file = iso_conv
                        g_ext = ".iso"

                    g_size = os.path.getsize(src_file)
                    game_id = GameAnalyzer.extract_game_id(src_file)
                    opl_id = ArtScraperWorker.format_opl_id(game_id) if game_id != "Unknown" else ""
                    if self.custom_name and len(games) == 1:
                        raw_title = self.custom_name
                    else:
                        raw_title = GameAnalyzer.clean_display_title(os.path.basename(src_file))
                    clean_name = USBUtilWorker._sanitize_opl_ascii_name(raw_title)

                    if dst_fs == "FAT32" and g_size > self.FAT32_LIMIT and g_ext == ".iso":
                        self._emit_status(
                            f"4/4 Dividindo (>4 GB FAT32) e enviando [{idx + 1}/{len(games)}]: {clean_name}..."
                        )
                        base_copied = copied_global
                        USBUtilWorker._split_sync(
                            src_file,
                            self.dest_path,
                            clean_name,
                            cb_prog=lambda v, bc=base_copied, gs=g_size: cb_t(
                                0.52 + 0.45 * min(1.0, (bc + gs * v) / float(total_to_copy))
                            ),
                        )
                        copied_global += g_size
                        installed_outputs.append(f"{clean_name} (ul.cfg)")
                    else:
                        sub_dir = "CD" if g_size < (700 * 1024 * 1024) else "DVD"
                        target_folder = os.path.join(self.dest_path, sub_dir)
                        os.makedirs(target_folder, exist_ok=True)
                        final_name = f"{opl_id}.{clean_name}{g_ext}" if opl_id else f"{clean_name}{g_ext}"
                        dst_file = os.path.join(target_folder, final_name)
                        created_dest_files.append(dst_file)
                        self._emit_status(
                            f"4/4 Enviando para {sub_dir}/ [{idx + 1}/{len(games)}]: {final_name}..."
                        )
                        last_spd_ts = time.monotonic()
                        with open(src_file, "rb") as fsrc, open(dst_file, "wb") as fdst:
                            while True:
                                if self.cancel_flag:
                                    raise UserOperationalError("Operação cancelada pelo usuário.")
                                buf = fsrc.read(_IO_CHUNK)
                                if not buf:
                                    break
                                fdst.write(buf)
                                copied_global += len(buf)
                                frac = min(1.0, copied_global / float(total_to_copy))
                                cb_t(0.52 + 0.45 * frac)
                                now_m = time.monotonic()
                                if (now_m - last_spd_ts) >= 0.8:
                                    last_spd_ts = now_m
                                    mbps = (copied_global / (1024 * 1024)) / max(0.1, now_m - t0)
                                    if callable(self.cb_status):
                                        self.cb_status(
                                            f"4/4 Enviando {final_name} — {int(frac * 100)}% ({mbps:.1f} MB/s)"
                                        )
                        installed_outputs.append(dst_file)

                    if self.auto_cover and game_id != "Unknown":
                        try:
                            ArtScraperWorker.download_single_art(self.dest_path, game_id)
                        except Exception:
                            pass

                cb_t(1.0)
                self._emit_status(t("arch_done"))
                if callable(self.cb_done):
                    self.cb_done({
                        "installed": installed_outputs,
                        "real_bytes": real_total_bytes,
                        "count": len(installed_outputs),
                    })
            except Exception as ex:
                if self.cancel_flag:
                    for fp in created_dest_files:
                        try:
                            if os.path.isfile(fp):
                                os.remove(fp)
                        except Exception:
                            pass
                if callable(self.cb_err):
                    self.cb_err(ex)
            finally:
                if stage_dir and os.path.isdir(stage_dir):
                    shutil.rmtree(stage_dir, ignore_errors=True)
                TransferLockManager.release()

        threading.Thread(target=run, name="PS2Manager-ArchiveInstall", daemon=True).start()


UsbDetector = DriveManager
DriveManager.get_removable_drives = staticmethod(DriveManager.get_drives)
AppManager = OplAppsManager
OplAppsManager.install_elf = staticmethod(lambda mp, title, elf: OplAppsManager.install_app(title, elf, mp))
