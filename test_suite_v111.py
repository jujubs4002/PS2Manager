from __future__ import annotations

import ast
import hashlib
import importlib
import json
import os
import pathlib
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile

BASE = pathlib.Path(r"C:\Users\67TUFF\Downloads\PS2Manager")

EDITIONS = [
    ("PS2Manager_Win10_11_x64", "win10_11_x64", False, False, 8 * 1024 * 1024, True),
    ("PS2Manager_Win10_11_x86", "win10_11_x86", True, False, 2 * 1024 * 1024, True),
    ("PS2Manager_Win8_8.1_x64", "win8_8.1_x64", False, True, 4 * 1024 * 1024, False),
    ("PS2Manager_Win8_8.1_x86", "win8_8.1_x86", True, True, 2 * 1024 * 1024, False),
    ("PS2Manager_Linux", "linux", False, False, 8 * 1024 * 1024, False),
    ("PS2Manager_macOS", "macos", False, False, 8 * 1024 * 1024, False),
]


def run_child_python(code: str, cwd: pathlib.Path, extra_env: dict | None = None, timeout: int = 90, python_exe: str | None = None) -> tuple[int, str, str]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PS2M_NO_TELEMETRY"] = "1"
    if extra_env:
        env.update(extra_env)
    out_f = tempfile.NamedTemporaryFile(mode="w+", encoding="utf-8", delete=False)
    err_f = tempfile.NamedTemporaryFile(mode="w+", encoding="utf-8", delete=False)
    out_p, err_p = out_f.name, err_f.name
    try:
        proc = subprocess.run(
            [python_exe or sys.executable, "-u", "-c", code],
            cwd=str(cwd),
            env=env,
            stdout=out_f,
            stderr=err_f,
            timeout=timeout,
        )
        out_f.close()
        err_f.close()
        out_txt = pathlib.Path(out_p).read_text(encoding="utf-8", errors="replace")
        err_txt = pathlib.Path(err_p).read_text(encoding="utf-8", errors="replace")
        return proc.returncode, out_txt, err_txt
    finally:
        for f in (out_f, err_f):
            try:
                f.close()
            except Exception:
                pass
        for p in (out_p, err_p):
            try:
                os.remove(p)
            except Exception:
                pass


def suite_1_static_and_structural():
    print("=== SUITE 1: Static, Version, Profile, Translation & Zero-WinAPI Audit ===")
    win_pat = re.compile(
        r"windll|WinDLL|winsound|winreg|win32com|os\.startfile|CREATE_NO_WINDOW|diskpart|wmic|isoburn|taskkill|cmd\.exe|APPDATA|\\\\\.\\|PhysicalDrive(?!Ripper)|GetDriveType|GetVolumeInformation|FSCTL_GET_RETRIEVAL|DeviceIoControl|SHFileOperation|SetCurrentProcessExplicitAppUserModelID|DwmSetWindowAttribute|SendMessageW|cscript|pcsx2-qt\.exe|7z\.exe|MessageBoxW|wintypes",
        re.I,
    )
    for folder, exp_id, exp_32, exp_leg, exp_chunk, exp_dwm in EDITIONS:
        d = BASE / folder
        assert d.is_dir(), f"Missing edition folder: {d}"
        assert not (d / "sys_test.py").exists(), f"sys_test.py must NOT exist in {folder}"
        ver_txt = (d / "version.txt").read_text(encoding="utf-8").strip()
        assert ver_txt == "V1.11", f"Expected V1.11 in {folder}/version.txt, got {ver_txt!r}"

        py_files = list(d.glob("*.py")) + list((d / "scripts").glob("*.py"))
        for p in py_files:
            ast.parse(p.read_text(encoding="utf-8"), filename=str(p))

        # Check platform_profile values in isolated child
        rc, out, err = run_child_python(
            "import json; from scripts import platform_profile as pp; "
            "print(json.dumps([pp.PLATFORM_ID, pp.IS_32BIT, pp.LEGACY_WIN_COMPAT, pp.IO_CHUNK_SIZE, pp.USE_WIN10_DWM_EFFECTS]))",
            cwd=d,
        )
        assert rc == 0, f"Profile load failed for {folder}: {err}"
        got = json.loads(out.strip().splitlines()[-1])
        assert got == [exp_id, exp_32, exp_leg, exp_chunk, exp_dwm], f"Profile mismatch in {folder}: {got}"

        # Check translation keys exist
        rc, out, err = run_child_python(
            "import pathlib, re\n"
            "from scripts.core_backend import TRANSLATIONS\n"
            "missing = set()\n"
            "pat = re.compile(r'\\bt\\([\"\\']([a-z0-9_]+)[\"\\']\\)')\n"
            "for p in [pathlib.Path('ps2manager.py')] + list(pathlib.Path('scripts').glob('*.py')):\n"
            "    for m in pat.finditer(p.read_text(encoding='utf-8')):\n"
            "        k = m.group(1)\n"
            "        if k not in TRANSLATIONS:\n"
            "            missing.add((p.name, k))\n"
            "print(len(missing), sorted(missing))\n",
            cwd=d,
        )
        assert rc == 0, f"Translation check crashed in {folder}: {err}"
        first_tok = out.strip().splitlines()[-1].split(" ", 1)[0]
        assert first_tok == "0", f"Missing translation keys in {folder}: {out}"

        # Strict Zero-Windows-API audit for Linux and macOS
        if folder in ("PS2Manager_Linux", "PS2Manager_macOS"):
            assert (d / "icon.png").is_file(), f"Missing icon.png in {folder}"
            assert not (d / "tools").exists(), f"Windows tools/ should not be in {folder}"
            leaks = []
            for p in py_files:
                for ln, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                    s = line.strip()
                    if s.startswith("#") or "app_data" in s or "WIN32COM_SUPPORT" in s:
                        continue
                    if win_pat.search(s):
                        leaks.append((p.name, ln, s[:90]))
            assert not leaks, f"Windows API leaks in {folder}: {leaks}"
        print(f"  [PASS] {folder}: {len(py_files)} files, V1.11, profile OK, translations OK")


def suite_2_windows_live_gui():
    print("\n=== SUITE 2: Live GUI + CTk Layout + Christmas Snow + Modals + Setup (Win10/11 x64) ===")
    tmp_app = tempfile.mkdtemp(prefix="ps2m_test_win_")
    try:
        code = r'''
import os, sys, time, traceback
import customtkinter as ctk
import ps2manager as pm
from scripts.core_backend import cfg, APP_VERSION
from scripts.ui_beta_menu import open_beta_options_modal
from scripts.ui_debug_menu import open_debug_modal
from scripts.ui_modals import ChangelogTimelineModal, GameDetailsModal
from scripts.remote_control import FeedbackModal, NormalErrorDialog

try:
    assert APP_VERSION == "V1.11", f"Bad APP_VERSION: {APP_VERSION}"
    assert cfg.data.get("language") == "EN", f"Default language MUST be EN, got {cfg.data.get('language')!r}"
    assert cfg.is_christmas_mode() is True, "Christmas mode must default to True!"
    assert cfg.is_beta_studio_ui() is False, "Beta Studio UI must default to False!"
    # Simulate startup boot-patch already checked (as run_startup_auto_patch_check() does before MainApp)
    cfg.data["boot_patch_checked_version"] = APP_VERSION
    cfg.data["boot_patch_verified_clean"] = True
    cfg.save()

    app = pm.MainApp()
    app.deiconify()
    app.update()

    # 1. Test clean 3-step SetupFrame
    assert app.setup_frame is not None, "SetupFrame should appear on fresh AppData!"
    for step_idx in (0, 1, 2):
        app.setup_frame.show_step(step_idx)
        app.update()
    app.setup_frame.finish()
    app.update()
    assert app.setup_frame is None, "SetupFrame did not close after finish()"

    # 2. Verify Christmas Snow Controller active (transparent click-through Canvas overlay on Windows) & falls downward
    app._snow_ctrl.sync()
    app.update()
    # Dismiss any live remote overlay that arrived asynchronously before stepping snow
    for _ov_attr in ("_news_overlay", "_patch_overlay", "_block_overlay"):
        _ov = getattr(app, _ov_attr, None)
        if _ov is not None and _ov.winfo_exists():
            _ov.destroy()
            setattr(app, _ov_attr, None)
    app.update()
    assert app._snow_ctrl._running is True, "Snow controller should be running in Christmas mode!"
    assert len(app._snow_ctrl._flakes) == 28, f"Expected 28 snowflakes, got {len(app._snow_ctrl._flakes)}"
    assert app._snow_ctrl._use_overlay is True and app._snow_ctrl._ov is not None, "Expected transparent click-through snow overlay on Windows!"
    y_before = [f["y"] for f in app._snow_ctrl._flakes]
    app._snow_ctrl._step()
    y_after = [f["y"] for f in app._snow_ctrl._flakes]
    assert any(b > a for a, b in zip(y_before, y_after)), "Snowflakes did not move downward!"

    # 3. Verify ALL 19 non-WebView tabs in Classic V4 UI (no half-cut 200px tabs, no overlap!)
    ALL_TABS = [
        "dash", "games", "install", "archive_install", "usb", "opl_cfg", "art",
        "mc", "pops", "patcher", "iso", "rip_disc", "burn", "disk_ops", "apa",
        "cheats", "apps", "test", "settings",
    ]
    for k in ALL_TABS:
        app.show(k, play_snd=False)
        app.update()
        assert app.cur_key == k, f"Expected cur_key={k!r}, got {app.cur_key!r} (in_pages={k in app.pages})"
        assert app.cur.winfo_width() > 300, f"Classic tab {k} clipped width={app.cur.winfo_width()}"
        mapped_pages = [ch for ch in app.content.winfo_children() if ch.winfo_ismapped()]
        assert len(mapped_pages) == 1, f"Classic tab {k} has {len(mapped_pages)} overlapping mapped children!"

    # Check IsoStudioPage 5th sub-tab (Batch ISO <-> ZSO)
    app.show("iso", play_snd=False)
    app.update()
    iso_pg = app.pages["iso"]
    assert len(iso_pg.modes) == 5, f"Expected 5 sub-tabs in IsoStudioPage, got {len(iso_pg.modes)}"
    iso_pg.on_mode_change(iso_pg.modes[4])
    app.update()
    assert iso_pg.card_batch.winfo_ismapped(), "Batch ISO<->ZSO sub-tab did not map!"

    # 4. Test Modals (Beta, Debug 4 tabs, Changelog step -1/+1, GameDetails, Feedback, NormalError)
    bm = open_beta_options_modal(app)
    app.update()
    assert bm.winfo_exists() and bm.state() != "withdrawn"
    bm.destroy()

    dm = open_debug_modal(app)
    app.update()
    assert dm.winfo_exists() and dm.state() != "withdrawn"
    for tn in dm.tab_names:
        dm._switch_tab(tn)
        app.update()
    dm.destroy()

    cm = ChangelogTimelineModal(app)
    app.update()
    assert cm.cur_idx == 11 and cm.RELEASES[11]["ver"] == "v1.11"
    cm.step(-1)
    cm.step(1)
    app.update()
    cm.destroy()

    gd = GameDetailsModal(app, {"name": "God of War II", "id": "SCUS-97481", "format": "ISO", "media_type": "DVD", "size_str": "4.2 GB", "region": "USA", "path": "C:/test.iso"})
    app.update()
    assert gd.winfo_exists() and gd.state() != "withdrawn", "GameDetailsModal stayed withdrawn!"
    gd.destroy()

    fb = FeedbackModal(app)
    app.update()
    fb._switch_tab("hist")
    app.update()
    fb.destroy()

    ne = NormalErrorDialog(app, "Teste", "Mensagem operacional normal")
    app.update()
    assert ne.winfo_exists() and ne.state() != "withdrawn"
    ne._close()

    # 5. Toggle Light theme + Beta Studio UI ON and verify NO '[ ]' brackets + all tabs render cleanly!
    cfg.data["beta_studio_ui"] = True
    cfg.data["christmas_mode"] = False
    cfg.data["theme"] = "Light"
    cfg.save()
    app.refresh_all_ui()
    app.update()
    assert app._studio_beta_active is True
    assert app._snow_ctrl._running is False and len(app._snow_ctrl._flakes) == 0, "Snow did not stop when Christmas mode disabled!"
    assert app._snow_ctrl._ov is None, "Snow overlay Toplevel was not destroyed when stopped!"

    for k, btn in app.btns.items():
        txt = str(btn.cget("text") or "")
        assert "[" not in txt and "]" not in txt, f"Found forbidden bracket in Studio sidebar button {k}: {txt!r}"

    for k in ALL_TABS:
        app.show(k, play_snd=False)
        app.update()
        assert app.cur.winfo_width() > 300, f"Studio tab {k} clipped width={app.cur.winfo_width()}"
        mapped_pages = [ch for ch in app.content.winfo_children() if ch.winfo_ismapped()]
        assert len(mapped_pages) == 1, f"Studio tab {k} overlap: {len(mapped_pages)}"

    print("LIVE_GUI_OK", flush=True)
    os._exit(0)
except BaseException:
    traceback.print_exc()
    os._exit(2)
'''
        rc, out, err = run_child_python(code, cwd=BASE / "PS2Manager_Win10_11_x64", extra_env={"APPDATA": tmp_app}, timeout=120)
        assert rc == 0 and "LIVE_GUI_OK" in out, f"Live GUI failed (rc={rc}):\nSTDOUT:\n{out}\nSTDERR:\n{err}"
        print("  [PASS] Setup 3-steps, Christmas Snow ON/OFF, 19 Classic tabs, 19 Studio tabs (0 brackets!), 6 Modals & Batch ZSO UI")
    finally:
        shutil.rmtree(tmp_app, ignore_errors=True)


def suite_3_engines_batch_zso_and_patch():
    print("\n=== SUITE 3: Batch ISO <-> ZSO (SHA-256) & Patch Engine V2 Unit Tests ===")
    tmp_app = tempfile.mkdtemp(prefix="ps2m_test_eng_")
    try:
        code = r'''
import hashlib, json, os, sys, tempfile, threading, zipfile
from scripts.tool_workers import RealIsoTool, BatchIsoZsoWorker, ArchiveInstallWorker
from scripts.remote_control import _safe_extract_zip, rollback_last_patch
from scripts.patch_ops import execute_patch_operations
from scripts.core_backend import LIVE_PATCH_DIR

work = tempfile.mkdtemp(prefix="ps2m_work_")

# --- 3A: Batch ISO -> ZSO -> ISO bit-exact SHA-256 + Space Estimator ---
iso1 = os.path.join(work, "game1.iso")
iso2 = os.path.join(work, "game2.iso")
raw1 = (b"BOOT2 = cdrom0:\\SLUS_200.62;1\r\n" + b"\x00" * 2018) + (b"A" * 2048) * 511 + os.urandom(2048 * 64)
raw2 = (b"BOOT2 = cdrom0:\\SCUS_974.81;1\r\n" + b"\x00" * 2018) + (b"\x00" * 2048) * 600 + (b"PS2!" * 512) * 100
open(iso1, "wb").write(raw1)
open(iso2, "wb").write(raw2)
sha1_orig = hashlib.sha256(raw1).hexdigest()
sha2_orig = hashlib.sha256(raw2).hexdigest()

est1 = RealIsoTool.estimate_zso_output_size(iso1, to_zso=True, fast_mode=True)
assert est1 < len(raw1), f"Estimator failed: {est1} >= {len(raw1)}"

out_zso_dir = os.path.join(work, "zso_out")
done_ev = threading.Event()
res_box = {}
BatchIsoZsoWorker(
    [{"path": iso1}, {"path": iso2}], out_zso_dir, to_zso=True, level_str="Fast", delete_originals=False,
    cb_done=lambda r: (res_box.update(r), done_ev.set()),
    cb_err=lambda e: (res_box.update({"err": str(e)}), done_ev.set()),
).start()
assert done_ev.wait(30) and "err" not in res_box, f"Batch to_zso failed: {res_box}"
assert res_box["count"] == 2 and res_box["saved_bytes"] > 0

zso1 = os.path.join(out_zso_dir, "game1.zso")
zso2 = os.path.join(out_zso_dir, "game2.zso")
assert open(zso1, "rb").read(4) == b"ZISO"
assert RealIsoTool.estimate_zso_output_size(zso1, to_zso=False) == len(raw1)

out_iso_dir = os.path.join(work, "iso_back")
done_ev2 = threading.Event()
res_box2 = {}
BatchIsoZsoWorker(
    [{"path": zso1}, {"path": zso2}], out_iso_dir, to_zso=False, level_str="Fast", delete_originals=False,
    cb_done=lambda r: (res_box2.update(r), done_ev2.set()),
    cb_err=lambda e: (res_box2.update({"err": str(e)}), done_ev2.set()),
).start()
assert done_ev2.wait(30) and "err" not in res_box2, f"Batch to_iso failed: {res_box2}"
assert hashlib.sha256(open(os.path.join(out_iso_dir, "game1.iso"), "rb").read()).hexdigest() == sha1_orig
assert hashlib.sha256(open(os.path.join(out_iso_dir, "game2.iso"), "rb").read()).hexdigest() == sha2_orig

# --- 3B: Patch Engine V2 (empty folders + nested files + brand-new scripts/*.py + AST rejection + manifest ops) ---
patch_zip = os.path.join(work, "test_patch.zip")
manifest = {
    "patch_version": 9,
    "pc_target": "1.11",
    "operations": [
        {"op": "ensure_dirs", "target": "custom_dir/sub_a", "scope": "live_patch"},
        {"op": "write_json", "target": "custom_dir/info.json", "scope": "live_patch", "data": {"ok": True}},
        {"op": "merge_json", "target": "custom_dir/info.json", "scope": "live_patch", "data": {"v": 111}},
        {"op": "verify_files", "scope": "live_patch", "targets": ["custom_dir/info.json", "scripts/brand_new_mod.py"]},
    ],
}
with zipfile.ZipFile(patch_zip, "w") as zf:
    zf.writestr("empty_dir/sub_empty/", "")
    zf.writestr("assets/deep/readme.txt", "hello v1.11")
    zf.writestr("scripts/brand_new_mod.py", "MAGIC_VALUE = 111\n")
    zf.writestr("patch_manifest.json", json.dumps(manifest))

rep = {}
extracted = _safe_extract_zip(patch_zip, LIVE_PATCH_DIR, report_out=rep)
assert os.path.isdir(os.path.join(LIVE_PATCH_DIR, "empty_dir", "sub_empty")), "Empty folder was NOT created!"
assert os.path.isfile(os.path.join(LIVE_PATCH_DIR, "assets", "deep", "readme.txt"))
assert os.path.isfile(os.path.join(LIVE_PATCH_DIR, "scripts", "brand_new_mod.py"))
init_txt = open(os.path.join(LIVE_PATCH_DIR, "scripts", "__init__.py"), encoding="utf-8").read()
assert "pkgutil.extend_path" in init_txt, "Namespace pkgutil init missing!"

op_res = execute_patch_operations(manifest["operations"], work, LIVE_PATCH_DIR, work)
assert op_res and all(r["ok"] for r in op_res), f"Manifest op failed: {op_res}"
merged = json.load(open(os.path.join(LIVE_PATCH_DIR, "custom_dir", "info.json")))
assert merged == {"ok": True, "v": 111}

# Reject corrupt Python syntax BEFORE modifying target!
bad_zip = os.path.join(work, "bad_patch.zip")
with zipfile.ZipFile(bad_zip, "w") as zf:
    zf.writestr("scripts/broken.py", "def oops(:\n  pass\n")
failed_as_expected = False
try:
    _safe_extract_zip(bad_zip, LIVE_PATCH_DIR)
except RuntimeError:
    failed_as_expected = True
assert failed_as_expected, "Corrupt .py patch was NOT rejected!"
assert not os.path.exists(os.path.join(LIVE_PATCH_DIR, "scripts", "broken.py"))

ok_rb, msg_rb = rollback_last_patch()
assert ok_rb, f"Rollback failed: {msg_rb}"

# --- 3C: Check Win32 PE bitness helper on tools/7z.exe ---
assert ArchiveInstallWorker._is_win_exe_compatible(os.path.join("tools", "7z.exe")) is True

print("ENGINES_OK")
'''
        rc, out, err = run_child_python(code, cwd=BASE / "PS2Manager_Win10_11_x64", extra_env={"APPDATA": tmp_app}, timeout=90)
        assert rc == 0 and "ENGINES_OK" in out, f"Engine tests failed (rc={rc}):\nSTDOUT:\n{out}\nSTDERR:\n{err}"
        print("  [PASS] Batch ISO<->ZSO SHA-256 bit-exact + Estimator + Patch Engine V2 (dirs/files/AST/ops/rollback)")
    finally:
        shutil.rmtree(tmp_app, ignore_errors=True)


def suite_4_installer_gui():
    print("\n=== SUITE 4: Upgraded 6-Step Windows Installer Live GUI Test ===")
    code = r'''
import sys
sys.argv = ["custom_installer.py", "--no-uac", "--test"]
import custom_installer as ci
app = ci.InstallerApp()
app.update()
assert app.lang == "EN", f"Installer default language MUST be EN, got {app.lang!r}"
assert app.new_version == "V1.11"
assert len(app.step_labels) == 6, f"Expected 6 installer steps, got {len(app.step_labels)}"
# Step 2 guard: cannot advance without accepting terms
app.show_step(2)
app.update()
app._step2_next()
assert app.current_step == 2, "Installer advanced past Step 2 without accepting terms!"
app.var_terms.set(True)
app._step2_next()
app.update()
assert app.current_step == 3
for st in (4, 5, 6):
    app.show_step(st)
    app.update()
    assert app.current_step == st
app.destroy()
print("INSTALLER_6STEP_OK")
'''
    rc, out, err = run_child_python(code, cwd=BASE / "PS2Manager_Win10_11_x64", timeout=60)
    assert rc == 0 and "INSTALLER_6STEP_OK" in out, f"Installer test failed (rc={rc}):\n{out}\n{err}"
    print("  [PASS] 6-step custom_installer.py GUI + Terms guard + Components + Summary + Finish")


def suite_5_linux_macos_and_win8_verification():
    print("\n=== SUITE 5: Native Linux, macOS & Win8/x86 Runtime + Live GUI Verification ===")
    # 5A: Linux OS parsers + Trash + Relaunch .sh + Live Tkinter GUI Boot!
    tmp_lin = tempfile.mkdtemp(prefix="ps2m_test_linux_")
    try:
        code_linux = r'''
import json, os, tempfile
from scripts import platform_os as pos
from scripts import platform_profile as pp
import ps2manager as pm
import installer_linux as il

assert pp.PLATFORM_ID == "linux" and pos.PLATFORM_KEY == "linux"
# Mock realistic lsblk JSON (USB FAT32 + exFAT HDD + root ext4 filtered out)
fake_mp = tempfile.mkdtemp(prefix="ps2m_usb_")
lsblk_sample = json.dumps({
    "blockdevices": [
        {"name": "nvme0n1", "path": "/dev/nvme0n1", "rm": False, "hotplug": False, "tran": "nvme", "children": [
            {"name": "nvme0n1p2", "path": "/dev/nvme0n1p2", "mountpoint": "/", "fstype": "ext4", "rm": False}
        ]},
        {"name": "sdb", "path": "/dev/sdb", "rm": True, "hotplug": True, "tran": "usb", "children": [
            {"name": "sdb1", "path": "/dev/sdb1", "mountpoint": fake_mp, "fstype": "vfat", "rm": True, "label": "PS2USB"}
        ]},
    ]
})
parsed = pos._parse_lsblk_drives(lsblk_sample)
assert len(parsed) == 1 and parsed[0]["fstype"] == "FAT32" and parsed[0]["mountpoint"] == fake_mp

# Test FreeDesktop Trash creation (.trashinfo)
victim = os.path.join(fake_mp, "old_file.txt")
open(victim, "w").write("bye")
assert pos.send_to_trash(victim) is True and not os.path.exists(victim)
assert os.path.isfile(os.path.join(os.environ["XDG_DATA_HOME"], "Trash", "info", "old_file.txt.trashinfo"))

# Test contiguous copy
src_f = os.path.join(fake_mp, "src.bin")
dst_f = os.path.join(fake_mp, "dst.bin")
open(src_f, "wb").write(b"LINUXPS2" * 1024)
pos.preallocate_contiguous_copy(src_f, dst_f, 4096, None)
assert open(dst_f, "rb").read() == open(src_f, "rb").read()

# Live GUI boot of Linux MainApp (Classic + Studio + Christmas Snow + Debug!)
from scripts.core_backend import cfg, APP_VERSION
assert cfg.data.get("language") == "EN", f"Linux default language must be EN, got {cfg.data.get('language')!r}"
cfg.data["boot_patch_checked_version"] = APP_VERSION
cfg.data["boot_patch_verified_clean"] = True
cfg.save()
app = pm.MainApp()
app.deiconify()
app.update()
if app.setup_frame:
    app.setup_frame.finish()
    app.update()
for tab in ("dash", "games", "install", "iso", "usb", "settings"):
    app.show(tab, play_snd=False)
    app.update()
    assert app.cur.winfo_width() > 300
app.destroy()

inst = il.LinuxInstallerApp()
inst.update()
assert inst.lang == "EN", f"LinuxInstallerApp default lang must be EN, got {inst.lang!r}"
print("LINUX_NATIVE_OK", flush=True)
os._exit(0)
'''
        env_lin = {"XDG_CONFIG_HOME": os.path.join(tmp_lin, "cfg"), "XDG_DATA_HOME": os.path.join(tmp_lin, "share")}
        rc, out, err = run_child_python(code_linux, cwd=BASE / "PS2Manager_Linux", extra_env=env_lin, timeout=90)
        assert rc == 0 and "LINUX_NATIVE_OK" in out, f"Linux port test failed:\n{out}\n{err}"
        print("  [PASS] PS2Manager_Linux: lsblk parser, FreeDesktop Trash, posix copy, Live GUI + installer_linux.py")
    finally:
        shutil.rmtree(tmp_lin, ignore_errors=True)

    # 5B: macOS OS parsers (diskutil plist) + Trash + Live Tkinter GUI Boot!
    tmp_mac = tempfile.mkdtemp(prefix="ps2m_test_macos_")
    try:
        code_mac = r'''
import os, plistlib, tempfile
from scripts import platform_os as pos
from scripts import platform_profile as pp
import ps2manager as pm
import installer_macos as im

assert pp.PLATFORM_ID == "macos" and pos.PLATFORM_KEY == "macos"
fake_vol = tempfile.mkdtemp(prefix="ps2m_macvol_")
fake_plist = plistlib.dumps({
    "AllDisksAndPartitions": [
        {
            "DeviceIdentifier": "disk2",
            "Partitions": [
                {"DeviceIdentifier": "disk2s1", "MountPoint": fake_vol, "Content": "Windows_FAT_32"}
            ]
        }
    ]
})
parsed = pos._parse_diskutil_external_plist(fake_plist, info_loader=lambda _id: {"FilesystemType": "msdos"})
assert len(parsed) == 1 and parsed[0]["fstype"] == "FAT32" and parsed[0]["disk_id"] == "disk2s1"

# Live GUI boot of macOS MainApp + installer_macos.py
from scripts.core_backend import cfg, APP_VERSION
assert cfg.data.get("language") == "EN", f"macOS default language must be EN, got {cfg.data.get('language')!r}"
cfg.data["boot_patch_checked_version"] = APP_VERSION
cfg.data["boot_patch_verified_clean"] = True
cfg.save()
app = pm.MainApp()
app.deiconify()
app.update()
if app.setup_frame:
    app.setup_frame.finish()
    app.update()
for tab in ("dash", "games", "install", "iso", "usb", "settings"):
    app.show(tab, play_snd=False)
    app.update()
    assert app.cur.winfo_width() > 300
app.destroy()

inst = im.MacOSInstallerApp()
inst.update()
assert inst.lang == "EN", f"MacOSInstallerApp default lang must be EN, got {inst.lang!r}"
print("MACOS_NATIVE_OK", flush=True)
os._exit(0)
'''
        env_mac = {"HOME": tmp_mac, "USERPROFILE": tmp_mac}
        rc, out, err = run_child_python(code_mac, cwd=BASE / "PS2Manager_macOS", extra_env=env_mac, timeout=90)
        assert rc == 0 and "MACOS_NATIVE_OK" in out, f"macOS port test failed:\n{out}\n{err}"
        print("  [PASS] PS2Manager_macOS: diskutil plist parser, Live GUI + installer_macos.py")
    finally:
        shutil.rmtree(tmp_mac, ignore_errors=True)

    # 5C: Win 8/8.1 Legacy (x64 & x86) + Win 10/11 x86 runtime checks + Real Chromium QtWebEngine live frame test
    for ed in ("PS2Manager_Win10_11_x86", "PS2Manager_Win8_8.1_x64", "PS2Manager_Win8_8.1_x86"):
        tmp_w = tempfile.mkdtemp(prefix=f"ps2m_test_{ed}_")
        try:
            code_w = r'''
import os
import ps2manager as pm
from scripts import platform_profile as pp, win8_compat as w8
from scripts.iso_browser import _has_qt_webengine
assert _has_qt_webengine() is True, "Windows edition MUST have real Chromium QtWebEngine enabled!"
from scripts.core_backend import cfg, APP_VERSION
cfg.data["boot_patch_checked_version"] = APP_VERSION
cfg.data["boot_patch_verified_clean"] = True
cfg.save()
info = w8.apply_platform_compat()
app = pm.MainApp()
app.deiconify()
app.update()
if app.setup_frame:
    app.setup_frame.finish()
    app.update()
app.show("dash", play_snd=False)
app.show("settings", play_snd=False)
app.update()
print("WIN_EDITION_OK", pp.PLATFORM_ID, flush=True)
os._exit(0)
'''
            rc, out, err = run_child_python(code_w, cwd=BASE / ed, extra_env={"APPDATA": tmp_w}, timeout=90)
            assert rc == 0 and "WIN_EDITION_OK" in out, f"{ed} test failed:\n{out}\n{err}"
            print(f"  [PASS] {ed}: Win8/x86 compat layer + QtWebEngine enabled + Live GUI boot OK")
        finally:
            shutil.rmtree(tmp_w, ignore_errors=True)

    # 5D: Live Chromium web_host.py offscreen frame streaming test (PySide6 on Py3.14 AND PyQt5 on Py3.8-32)
    web_test_code = r'''
import json, mmap, os, socket, struct, subprocess, sys, tempfile, time
from scripts.web_host import SHM_HEADER_FMT, SHM_TOTAL_BYTES

srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
srv.bind(("127.0.0.1", 0))
port = srv.getsockname()[1]
srv.listen(1)
srv.settimeout(25.0)
shm_name = f"ps2m_test_shm_{os.getpid()}_{int(time.time()*1000)}"
shm = mmap.mmap(-1, SHM_TOTAL_BYTES, tagname=shm_name)
shm.seek(0)
shm.write(b"\x00" * 16)

env = os.environ.copy()
env["PS2M_NO_TELEMETRY"] = "1"
proc = subprocess.Popen(
    [sys.executable, "ps2manager.py", "--web-host", str(port), shm_name, str(os.getpid())],
    env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
)
try:
    conn, _ = srv.accept()
    conn.settimeout(20.0)
    buf = b""
    got_ready = False
    t0 = time.time()
    while time.time() - t0 < 20.0:
        chunk = conn.recv(4096)
        if not chunk:
            break
        buf += chunk
        if b'"ready"' in buf:
            got_ready = True
            break
    assert got_ready, f"web_host did not send ready event! buf={buf!r}"
    # Exercise resize, mouse, wheel, and key commands to catch any Qt6/Qt5 event signature bugs!
    for msg in (
        {"cmd": "resize", "w": 640, "h": 400},
        {"cmd": "mouse", "act": "move", "x": 100, "y": 100, "btn": 0, "lbtn": False},
        {"cmd": "mouse", "act": "press", "x": 100, "y": 100, "btn": 1, "lbtn": True},
        {"cmd": "mouse", "act": "release", "x": 100, "y": 100, "btn": 1, "lbtn": False},
        {"cmd": "wheel", "x": 100, "y": 100, "delta": -120},
        {"cmd": "key", "keysym": "a", "char": "a", "ctrl": False},
    ):
        conn.sendall((json.dumps(msg) + "\n").encode("utf-8"))
    seq = w = h = blen = 0
    t1 = time.time()
    while time.time() - t1 < 12.0:
        shm.seek(0)
        seq, w, h, blen = struct.unpack(SHM_HEADER_FMT, shm.read(16))
        if seq >= 1 and w >= 120 and h >= 120 and blen == w * h * 4:
            break
        time.sleep(0.15)
    assert seq >= 1 and w >= 120 and h >= 120, f"web_host failed to render RGBX frames! seq={seq} w={w} h={h}"
    conn.sendall(b'{"cmd":"quit"}\n')
    conn.close()
    proc.wait(timeout=8)
    print(f"WEBHOST_FRAME_OK seq={seq} {w}x{h}", flush=True)
finally:
    try:
        proc.kill()
    except Exception:
        pass
    try:
        shm.close()
    except Exception:
        pass
    try:
        srv.close()
    except Exception:
        pass
'''
    for label, py_path, ed_folder in (
        ("PySide6 (Py3.14 x64)", r"C:\Users\67TUFF\AppData\Local\Programs\Python\Python314\python.exe", "PS2Manager_Win10_11_x64"),
        ("PyQt5 (Py3.8 x86)", r"C:\Users\67TUFF\AppData\Local\Programs\Python\Python38-32\python.exe", "PS2Manager_Win8_8.1_x86"),
    ):
        if os.path.isfile(py_path):
            tmp_wh = tempfile.mkdtemp(prefix="ps2m_test_wh_")
            try:
                rc, out, err = run_child_python(web_test_code, cwd=BASE / ed_folder, extra_env={"APPDATA": tmp_wh}, timeout=60, python_exe=py_path)
                assert rc == 0 and "WEBHOST_FRAME_OK" in out, f"Live Chromium web_host failed on {label}:\nOUT:\n{out}\nERR:\n{err}"
                print(f"  [PASS] Live Chromium web_host.py ({label}): {out.strip().splitlines()[-1]}")
            finally:
                shutil.rmtree(tmp_wh, ignore_errors=True)


if __name__ == "__main__":
    suite_1_static_and_structural()
    suite_2_windows_live_gui()
    suite_3_engines_batch_zso_and_patch()
    suite_4_installer_gui()
    suite_5_linux_macos_and_win8_verification()
    print("\n========================================================")
    print("  ALL 5 TEST SUITES PASSED ACROSS ALL 6 V1.11 EDITIONS!")
    print("========================================================")
