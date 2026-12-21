from __future__ import annotations

import ctypes
import json
import mmap
import os
import socket
import struct
import sys
import threading
import time
import urllib.parse

ROMSFUN_HOME = "https://romsfun.com/roms/playstation-2/"
ROMSFUN_PREFIX = "https://romsfun.com"
_ARCHIVE_EXTS = (".zip", ".7z", ".rar", ".iso", ".zso", ".chd", ".bin", ".cue", ".gz", ".xz")

SHM_HEADER_FMT = "<IIII"  # seq, width, height, byte_len
SHM_HEADER_SIZE = 16
SHM_TOTAL_BYTES = 16 * 1024 * 1024  # 16 MB (supports up to ~2500x1600 RGBX)


def is_allowed_romsfun_url(url: str) -> bool:
    u = str(url or "").strip()
    if not u:
        return False
    low = u.lower()
    return (
        low == ROMSFUN_PREFIX
        or low.startswith(ROMSFUN_PREFIX + "/")
        or low.startswith(ROMSFUN_PREFIX + "?")
        or low == "https://www.romsfun.com"
        or low.startswith("https://www.romsfun.com/")
        or low.startswith("https://www.romsfun.com?")
    )


def _is_download_file_url(url: str) -> bool:
    u = str(url or "").strip().lower()
    if not u.startswith(("http://", "https://")):
        return False
    parsed = urllib.parse.urlparse(u)
    host = (parsed.hostname or "").lower()
    path = parsed.path or ""
    if any(path.endswith(ext) for ext in _ARCHIVE_EXTS):
        return True
    if host.endswith(".romsfun.com") or host == "romsfun.com":
        return True
    return False


def _unique_download_name(dl_dir: str, raw_fname: str, active_names: set[str]) -> str:
    clean = "".join("_" if ch in '<>:"/\\|?*' else ch for ch in os.path.basename(raw_fname or "")).strip().strip(".")
    if not clean:
        clean = f"ps2_game_{int(time.time())}.zip"
    cand = clean
    stem, ext = os.path.splitext(clean)
    idx = 2
    while cand.lower() in active_names or os.path.exists(os.path.join(dl_dir, cand)):
        cand = f"{stem} ({idx}){ext}"
        idx += 1
        if idx > 999:
            cand = f"{stem}_{int(time.time())}{ext}"
            break
    return cand


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0 or sys.platform != "win32":
        return True
    try:
        k32 = ctypes.windll.kernel32
        k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        k32.OpenProcess.restype = ctypes.c_void_p
        k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
        k32.GetExitCodeProcess.restype = ctypes.c_int
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        k32.CloseHandle.restype = ctypes.c_int
        h = k32.OpenProcess(0x1000, False, int(pid))
        if not h:
            return False
        code = ctypes.c_ulong(0)
        ok = k32.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
        k32.CloseHandle(ctypes.c_void_p(h))
        return bool(ok and code.value == 259)
    except Exception:
        return True


def run_web_host_process(ipc_port: int, shm_name: str, parent_pid: int = 0):
    """
    100% offscreen Chromium (QWebEngineView with WA_DontShowOnScreen) renderer.
    Supports PySide6 (Win 10/11 x64, Linux, macOS) and PyQt5 + PyQtWebEngine (Win 10/11 x86, Win 8/8.1).
    NEVER creates a visible desktop window and NEVER uses Win32 SetParent.
    Streams RGBX frames directly via shared memory into PS2Manager's pure tk.Canvas.
    Supports multiple simultaneous downloads cleanly.
    """
    sock = socket.create_connection(("127.0.0.1", int(ipc_port)), timeout=10.0)
    send_lock = threading.Lock()

    def send_evt(payload: dict):
        try:
            raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            with send_lock:
                sock.sendall(raw)
        except Exception:
            pass

    send_evt({"evt": "booting"})

    shm = mmap.mmap(-1, SHM_TOTAL_BYTES, tagname=shm_name)

    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"
    os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "0"
    os.environ["QTWEBENGINE_DISABLE_SANDBOX"] = "1"
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu-sandbox --autoplay-policy=no-user-gesture-required"

    qt_api = "pyside6"
    try:
        from PySide6.QtCore import Qt, QUrl, QTimer, Signal, QObject, QPoint, QPointF
        from PySide6.QtGui import QImage, QMouseEvent, QWheelEvent, QKeyEvent
        from PySide6.QtWidgets import QApplication
        from PySide6.QtWebEngineWidgets import QWebEngineView
        from PySide6.QtWebEngineCore import (
            QWebEnginePage, QWebEngineProfile, QWebEngineSettings, QWebEngineDownloadRequest
        )
        _Signal = Signal
        _DL_COMPLETED = QWebEngineDownloadRequest.DownloadState.DownloadCompleted
        _DL_CANCELLED = (
            QWebEngineDownloadRequest.DownloadState.DownloadCancelled,
            QWebEngineDownloadRequest.DownloadState.DownloadInterrupted,
        )
        _NAV_LINK = QWebEnginePage.NavigationType.NavigationTypeLinkClicked
        _NAV_REDIRECT = QWebEnginePage.NavigationType.NavigationTypeRedirect
        _ATTR_DONT_SHOW = Qt.WidgetAttribute.WA_DontShowOnScreen
        _NO_CTX_MENU = Qt.ContextMenuPolicy.NoContextMenu
        _FMT_RGBX = QImage.Format.Format_RGBX8888
        _BTN_LEFT = Qt.MouseButton.LeftButton
        _BTN_RIGHT = Qt.MouseButton.RightButton
        _BTN_NONE = Qt.MouseButton.NoButton
        _MOD_NONE = Qt.KeyboardModifier.NoModifier
        _MOD_CTRL = Qt.KeyboardModifier.ControlModifier
        _EV_PRESS = QMouseEvent.Type.MouseButtonPress
        _EV_RELEASE = QMouseEvent.Type.MouseButtonRelease
        _EV_MOVE = QMouseEvent.Type.MouseMove
        _EV_KEY_PRESS = QKeyEvent.Type.KeyPress
        _EV_KEY_RELEASE = QKeyEvent.Type.KeyRelease
        _SET_JS = QWebEngineSettings.WebAttribute.JavascriptEnabled
        _SET_LS = QWebEngineSettings.WebAttribute.LocalStorageEnabled
        _SET_WIN = QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows
        _SET_FS = QWebEngineSettings.WebAttribute.FullScreenSupportEnabled
        _KEY = Qt.Key
    except ImportError:
        qt_api = "pyqt5"
        from PyQt5.QtCore import Qt, QUrl, QTimer, pyqtSignal, QObject, QPoint, QPointF
        from PyQt5.QtGui import QImage, QMouseEvent, QWheelEvent, QKeyEvent
        from PyQt5.QtWidgets import QApplication
        from PyQt5.QtWebEngineWidgets import (
            QWebEngineView, QWebEnginePage, QWebEngineProfile, QWebEngineSettings, QWebEngineDownloadItem
        )
        _Signal = pyqtSignal
        _DL_COMPLETED = QWebEngineDownloadItem.DownloadCompleted
        _DL_CANCELLED = (
            QWebEngineDownloadItem.DownloadCancelled,
            QWebEngineDownloadItem.DownloadInterrupted,
        )
        _NAV_LINK = QWebEnginePage.NavigationTypeLinkClicked
        _NAV_REDIRECT = QWebEnginePage.NavigationTypeRedirect
        _ATTR_DONT_SHOW = Qt.WA_DontShowOnScreen
        _NO_CTX_MENU = Qt.NoContextMenu
        _FMT_RGBX = QImage.Format_RGBX8888
        _BTN_LEFT = Qt.LeftButton
        _BTN_RIGHT = Qt.RightButton
        _BTN_NONE = Qt.NoButton
        _MOD_NONE = Qt.NoModifier
        _MOD_CTRL = Qt.ControlModifier
        _EV_PRESS = QMouseEvent.MouseButtonPress
        _EV_RELEASE = QMouseEvent.MouseButtonRelease
        _EV_MOVE = QMouseEvent.MouseMove
        _EV_KEY_PRESS = QKeyEvent.KeyPress
        _EV_KEY_RELEASE = QKeyEvent.KeyRelease
        _SET_JS = QWebEngineSettings.JavascriptEnabled
        _SET_LS = QWebEngineSettings.LocalStorageEnabled
        _SET_WIN = QWebEngineSettings.JavascriptCanOpenWindows
        _SET_FS = QWebEngineSettings.FullScreenSupportEnabled
        _KEY = Qt

    TK_KEY_TO_QT = {
        "BackSpace": _KEY.Key_Backspace,
        "Return": _KEY.Key_Return,
        "KP_Enter": _KEY.Key_Enter,
        "Tab": _KEY.Key_Tab,
        "Escape": _KEY.Key_Escape,
        "Delete": _KEY.Key_Delete,
        "Left": _KEY.Key_Left,
        "Right": _KEY.Key_Right,
        "Up": _KEY.Key_Up,
        "Down": _KEY.Key_Down,
        "Home": _KEY.Key_Home,
        "End": _KEY.Key_End,
        "Prior": _KEY.Key_PageUp,
        "Next": _KEY.Key_PageDown,
        "space": _KEY.Key_Space,
    }

    class _CmdBridge(QObject):
        cmd_received = _Signal(dict)
        ipc_closed = _Signal()

    app = QApplication([sys.argv[0]])
    bridge = _CmdBridge()

    app_data = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PS2Manager")
    profile_dir = os.path.join(app_data, "qt_romsfun_profile")
    os.makedirs(profile_dir, exist_ok=True)
    profile = QWebEngineProfile("ps2manager_romsfun", app)
    profile.setPersistentStoragePath(profile_dir)
    profile.setCachePath(os.path.join(profile_dir, "cache"))
    profile.setHttpUserAgent(
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )

    dl_dir = os.path.join(os.path.expanduser("~"), "Downloads")
    os.makedirs(dl_dir, exist_ok=True)
    active_dls: dict[int, object] = {}
    active_dl_names: dict[int, str] = {}
    dl_seq = [0]

    def _on_download_requested(dl):
        dl_seq[0] += 1
        dl_id = dl_seq[0]
        if hasattr(dl, "downloadFileName"):
            raw_fname = dl.downloadFileName()
        elif hasattr(dl, "suggestedFileName"):
            raw_fname = dl.suggestedFileName()
        else:
            raw_fname = os.path.basename(dl.path() or "")

        busy_names = {v.lower() for v in active_dl_names.values()}
        fname = _unique_download_name(dl_dir, raw_fname or f"ps2_game_{dl_id}.zip", busy_names)
        full_path = os.path.join(dl_dir, fname)

        if hasattr(dl, "setDownloadDirectory") and hasattr(dl, "setDownloadFileName"):
            dl.setDownloadDirectory(dl_dir)
            dl.setDownloadFileName(fname)
        elif hasattr(dl, "setPath"):
            dl.setPath(full_path)

        dl.accept()
        active_dls[dl_id] = dl
        active_dl_names[dl_id] = fname

        tot_init = int(dl.totalBytes()) if hasattr(dl, "totalBytes") else 0
        send_evt({"evt": "dl_start", "id": dl_id, "name": fname, "total": tot_init})

        last_push = [0.0]

        def _push_prog(recv_b: int, tot_b: int):
            now = time.monotonic()
            if (now - last_push[0]) < 0.18:
                return
            last_push[0] = now
            send_evt({
                "evt": "dl_prog",
                "id": dl_id,
                "name": fname,
                "recv": int(recv_b),
                "total": int(tot_b),
            })

        def _on_state(state):
            if state == _DL_COMPLETED:
                active_dls.pop(dl_id, None)
                active_dl_names.pop(dl_id, None)
                send_evt({"evt": "dl_done", "id": dl_id, "name": fname, "state": "completed", "path": full_path})
            elif state in _DL_CANCELLED:
                active_dls.pop(dl_id, None)
                active_dl_names.pop(dl_id, None)
                send_evt({"evt": "dl_done", "id": dl_id, "name": fname, "state": "cancelled", "path": full_path})

        if qt_api == "pyside6" and hasattr(dl, "receivedBytesChanged"):
            dl.receivedBytesChanged.connect(lambda: _push_prog(dl.receivedBytes(), dl.totalBytes()))
        elif hasattr(dl, "downloadProgress"):
            dl.downloadProgress.connect(lambda r, t_b: _push_prog(r, t_b))
        dl.stateChanged.connect(_on_state)

    profile.downloadRequested.connect(_on_download_requested)

    class _PopupInterceptorPage(QWebEnginePage):
        def __init__(self, prof, main_view):
            super().__init__(prof, main_view)
            self._main_view = main_view

        def acceptNavigationRequest(self, url, nav_type, isMainFrame):
            u = url.toString()
            if isMainFrame and u:
                if is_allowed_romsfun_url(u) or _is_download_file_url(u):
                    self._main_view.setUrl(url)
            self.deleteLater()
            return False

    class _RestrictedPage(QWebEnginePage):
        def __init__(self, prof, view_ref):
            super().__init__(prof, view_ref)
            self._view_ref = view_ref

        def acceptNavigationRequest(self, url, nav_type, isMainFrame):
            u = url.toString()
            if not isMainFrame or not u or u in ("about:blank", "about:srcdoc") or u.startswith("data:"):
                return True
            if is_allowed_romsfun_url(u):
                return True
            if nav_type in (_NAV_LINK, _NAV_REDIRECT) and _is_download_file_url(u):
                return True
            send_evt({"evt": "blocked", "url": u})
            return False

        def createWindow(self, _win_type):
            return _PopupInterceptorPage(profile, self._view_ref)

    view = QWebEngineView()
    view.setAttribute(_ATTR_DONT_SHOW, True)
    page = _RestrictedPage(profile, view)
    view.setPage(page)
    view.setContextMenuPolicy(_NO_CTX_MENU)

    settings = page.settings()
    settings.setAttribute(_SET_JS, True)
    settings.setAttribute(_SET_LS, True)
    settings.setAttribute(_SET_WIN, False)
    settings.setAttribute(_SET_FS, False)

    state = {
        "active": True,
        "seq": 0,
        "boost_until": time.monotonic() + 5.0,
        "last_grab": 0.0,
    }

    def boost(sec: float = 1.6):
        state["boost_until"] = max(state["boost_until"], time.monotonic() + sec)

    def grab_frame():
        if not state["active"]:
            return
        now = time.monotonic()
        min_interval = 0.05 if now < state["boost_until"] else 0.28
        if (now - state["last_grab"]) < min_interval:
            return
        state["last_grab"] = now
        try:
            pm = view.grab()
            if pm.isNull():
                return
            img = pm.toImage()
            if img.format() != _FMT_RGBX:
                img = img.convertToFormat(_FMT_RGBX)
            w, h = img.width(), img.height()
            byte_len = w * h * 4
            if w <= 0 or h <= 0 or (SHM_HEADER_SIZE + byte_len) > SHM_TOTAL_BYTES:
                return
            ptr = img.constBits()
            if qt_api == "pyqt5":
                ptr.setsize(byte_len)
                raw = ptr.asstring(byte_len)
            else:
                raw = bytes(ptr[:byte_len])
            next_seq = state["seq"] + 1
            shm.seek(SHM_HEADER_SIZE)
            shm.write(raw)
            shm.seek(0)
            shm.write(struct.pack(SHM_HEADER_FMT, next_seq, w, h, byte_len))
            state["seq"] = next_seq
        except Exception:
            pass

    def _on_url_changed(qurl: QUrl):
        u = qurl.toString()
        if not u or u == "about:blank" or u.startswith("data:"):
            return
        if is_allowed_romsfun_url(u):
            boost(2.0)
            send_evt({"evt": "url", "url": u})
        elif not _is_download_file_url(u):
            view.stop()
            view.setUrl(QUrl("about:blank"))
            send_evt({"evt": "blocked", "url": u})

    view.urlChanged.connect(_on_url_changed)
    view.loadStarted.connect(lambda: (boost(3.5), send_evt({"evt": "loading", "busy": True})))
    view.loadProgress.connect(lambda p: (boost(2.0), send_evt({"evt": "load_prog", "val": int(p)})))
    view.loadFinished.connect(lambda ok: (boost(2.0), send_evt({"evt": "loading", "busy": False, "ok": bool(ok)})))
    view.renderProcessTerminated.connect(lambda _s, _c: QTimer.singleShot(600, view.reload))

    view.resize(820, 500)
    view.show()

    grab_timer = QTimer(view)
    grab_timer.setInterval(45)
    grab_timer.timeout.connect(grab_frame)
    grab_timer.start()

    send_evt({"evt": "ready"})
    view.setUrl(QUrl(ROMSFUN_HOME))

    def _mouse_btn(b: int):
        if b == 1:
            return _BTN_LEFT
        if b == 3:
            return _BTN_RIGHT
        return _BTN_NONE

    def _on_cmd(msg: dict):
        cmd = msg.get("cmd", "")
        target = view.focusProxy() or view
        if cmd == "navigate":
            u = str(msg.get("url") or ROMSFUN_HOME)
            if u == "about:blank" or is_allowed_romsfun_url(u):
                boost(3.5)
                view.setUrl(QUrl(u))
            else:
                send_evt({"evt": "blocked", "url": u})
        elif cmd == "back":
            boost(2.5)
            view.back()
        elif cmd == "forward":
            boost(2.5)
            view.forward()
        elif cmd == "reload":
            boost(3.0)
            view.reload()
        elif cmd == "stop_blank":
            view.stop()
            view.setUrl(QUrl("about:blank"))
        elif cmd == "resize":
            w = max(120, min(2200, int(msg.get("w", 800))))
            h = max(120, min(1400, int(msg.get("h", 500))))
            if w != view.width() or h != view.height():
                view.resize(w, h)
                boost(1.5)
                QTimer.singleShot(25, grab_frame)
        elif cmd == "active":
            state["active"] = bool(msg.get("on", True))
            if state["active"]:
                boost(1.8)
                QTimer.singleShot(15, grab_frame)
        elif cmd == "mouse":
            act = msg.get("act", "")
            x = float(msg.get("x", 0))
            y = float(msg.get("y", 0))
            pt = QPointF(x, y)
            btn = _mouse_btn(int(msg.get("btn", 0)))
            btns = _BTN_LEFT if msg.get("lbtn") else _BTN_NONE
            if act == "press":
                ev = QMouseEvent(_EV_PRESS, pt, pt, btn, btn, _MOD_NONE)
                QApplication.sendEvent(target, ev)
                boost(2.0)
            elif act == "release":
                ev = QMouseEvent(_EV_RELEASE, pt, pt, btn, _BTN_NONE, _MOD_NONE)
                QApplication.sendEvent(target, ev)
                boost(2.0)
            elif act == "move":
                ev = QMouseEvent(_EV_MOVE, pt, pt, _BTN_NONE, btns, _MOD_NONE)
                QApplication.sendEvent(target, ev)
                boost(0.8)
        elif cmd == "wheel":
            x = float(msg.get("x", 0))
            y = float(msg.get("y", 0))
            delta = int(msg.get("delta", 0))
            pt = QPointF(x, y)
            if qt_api == "pyside6":
                wev = QWheelEvent(
                    pt, pt,
                    QPoint(0, delta), QPoint(0, delta),
                    _BTN_NONE, _MOD_NONE,
                    Qt.ScrollPhase.NoScrollPhase, False
                )
            else:
                wev = QWheelEvent(
                    pt, pt,
                    QPoint(0, delta), QPoint(0, delta),
                    delta, Qt.Vertical, _BTN_NONE, _MOD_NONE
                )
            QApplication.sendEvent(target, wev)
            boost(1.5)
        elif cmd == "key":
            ks = str(msg.get("keysym", ""))
            ch = str(msg.get("char", ""))
            ctrl = bool(msg.get("ctrl", False))
            mods = _MOD_CTRL if ctrl else _MOD_NONE
            qkey = TK_KEY_TO_QT.get(ks, 0)
            if qkey == 0 and len(ks) == 1:
                qkey = ord(ks.upper())
            txt = "" if ctrl else ch
            if qkey or txt:
                kp = QKeyEvent(_EV_KEY_PRESS, qkey, mods, txt)
                kr = QKeyEvent(_EV_KEY_RELEASE, qkey, mods, txt)
                QApplication.sendEvent(target, kp)
                QApplication.sendEvent(target, kr)
                boost(1.8)
        elif cmd == "text":
            txt = str(msg.get("val", ""))
            for ch in txt:
                kp = QKeyEvent(_EV_KEY_PRESS, 0, _MOD_NONE, ch)
                kr = QKeyEvent(_EV_KEY_RELEASE, 0, _MOD_NONE, ch)
                QApplication.sendEvent(target, kp)
                QApplication.sendEvent(target, kr)
            boost(1.8)
        elif cmd == "dl_cancel":
            did = int(msg.get("id", 0))
            dl_obj = active_dls.get(did)
            if dl_obj is not None:
                try:
                    dl_obj.cancel()
                except Exception:
                    pass
        elif cmd == "quit":
            for d_obj in list(active_dls.values()):
                try:
                    d_obj.cancel()
                except Exception:
                    pass
            app.quit()

    bridge.cmd_received.connect(_on_cmd)
    bridge.ipc_closed.connect(app.quit)

    if parent_pid > 0:
        alive_timer = QTimer(view)
        alive_timer.setInterval(1200)
        alive_timer.timeout.connect(lambda: app.quit() if not _is_pid_alive(parent_pid) else None)
        alive_timer.start()

    def _reader_thread():
        buf = b""
        try:
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        obj = json.loads(line.decode("utf-8", errors="replace"))
                        bridge.cmd_received.emit(obj)
                    except Exception:
                        pass
        except Exception:
            pass
        bridge.ipc_closed.emit()

    threading.Thread(target=_reader_thread, daemon=True).start()
    if hasattr(app, "exec"):
        app.exec()
    else:
        app.exec_()
    try:
        shm.close()
    except Exception:
        pass
    try:
        sock.close()
    except Exception:
        pass
