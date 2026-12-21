from __future__ import annotations

import ctypes
import json
import os
import shutil
import sys
import time


_PROTECTED_ROOT_NAMES = frozenset({
    "", ".", "..", "windows", "system32", "program files", "program files (x86)",
    "users", "etc", "usr", "bin", "sbin", "var", "system", "library", "applications"
})


def send_to_recycle_bin(path: str) -> bool:
    """
    Moves a file or folder safely to the OS Recycle Bin / Trash:
    - Windows: native Win32 SHFileOperationW (FO_DELETE + FOF_ALLOWUNDO), x86 & x64 safe.
    - macOS: moves into ~/.Trash with collision-safe timestamp suffix.
    - Linux: moves into $XDG_DATA_HOME/Trash/files (freedesktop Trash spec).
    """
    abs_p = os.path.abspath(path)
    if not os.path.lexists(abs_p):
        return True
    if sys.platform == "win32":
        try:
            from ctypes import wintypes

            class _SHFILEOPSTRUCTW(ctypes.Structure):
                if ctypes.sizeof(ctypes.c_void_p) == 4:
                    _pack_ = 1
                _fields_ = [
                    ("hwnd", wintypes.HWND),
                    ("wFunc", wintypes.UINT),
                    ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR),
                    ("fFlags", ctypes.c_uint16),
                    ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p),
                    ("lpszProgressTitle", wintypes.LPCWSTR),
                ]

            op = _SHFILEOPSTRUCTW()
            op.hwnd = None
            op.wFunc = 3  # FO_DELETE
            op.pFrom = abs_p + "\0\0"
            op.pTo = None
            op.fFlags = 0x0040 | 0x0010 | 0x0004 | 0x0400
            op.fAnyOperationsAborted = False
            op.hNameMappings = None
            op.lpszProgressTitle = None
            rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
            return (rc == 0) and (not op.fAnyOperationsAborted) and (not os.path.lexists(abs_p))
        except Exception:
            return False

    try:
        if sys.platform == "darwin":
            trash_dir = os.path.expanduser("~/.Trash")
        else:
            xdg_data = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
            trash_dir = os.path.join(xdg_data, "Trash", "files")
        os.makedirs(trash_dir, exist_ok=True)
        base = os.path.basename(abs_p)
        dst = os.path.join(trash_dir, base)
        if os.path.lexists(dst):
            dst = os.path.join(trash_dir, f"{base}_{int(time.time())}")
        shutil.move(abs_p, dst)
        return not os.path.lexists(abs_p)
    except Exception:
        return False


def _norm_rel(rel_path: str) -> str:
    s = str(rel_path or "").strip().replace("\\", "/").lstrip("/")
    if not s:
        return ""
    parts = [p for p in s.split("/") if p and p != "."]
    if any(p == ".." for p in parts):
        raise ValueError(f"Caminho relativo inválido no patch: {rel_path}")
    return "/".join(parts)


def _safe_join(root_dir: str, rel_path: str) -> str:
    root_abs = os.path.abspath(root_dir)
    rel = _norm_rel(rel_path)
    if not rel:
        raise ValueError("Caminho de destino vazio não é permitido em operações de patch.")
    target = os.path.abspath(os.path.join(root_abs, *rel.split("/")))
    if target == root_abs or not target.startswith(root_abs + os.sep):
        raise ValueError(f"Operação fora do diretório permitido bloqueada: {rel_path}")
    if os.path.basename(target).lower() in _PROTECTED_ROOT_NAMES:
        raise ValueError(f"Alvo protegido bloqueado: {rel_path}")
    return target


def _resolve_root(scope: str, base_dir: str, live_patch_dir: str, app_data_dir: str) -> str:
    sc = str(scope or "base").strip().lower()
    if sc in ("live_patch", "patch", "live"):
        return os.path.abspath(live_patch_dir)
    if sc in ("appdata", "app_data", "data"):
        return os.path.abspath(app_data_dir)
    return os.path.abspath(base_dir)


def _resolve_patch_source(patch_dir: str, src_rel: str) -> str:
    """Locates a source file/folder inside patch_dir, checking root, pc/, and patch_assets/."""
    rel = _norm_rel(src_rel)
    if not rel:
        raise ValueError("Caminho de origem vazio no patch.")
    candidates = [
        _safe_join(patch_dir, rel),
        _safe_join(patch_dir, f"pc/{rel}"),
        _safe_join(patch_dir, f"patch_assets/{rel}"),
    ]
    for cand in candidates:
        if os.path.exists(cand):
            return cand
    return candidates[0]


def _make_writable(path: str):
    try:
        if os.path.lexists(path):
            os.chmod(path, 0o777 if os.path.isdir(path) else 0o666)
    except Exception:
        pass


def _force_remove_file(path: str, recycle_bin: bool = True) -> bool:
    if not os.path.lexists(path):
        return False
    if recycle_bin and send_to_recycle_bin(path):
        return True
    for attempt in range(4):
        try:
            _make_writable(path)
            if recycle_bin and send_to_recycle_bin(path):
                return True
            os.remove(path)
            return True
        except PermissionError:
            time.sleep(0.06 * (attempt + 1))
        except Exception:
            break
    return not os.path.lexists(path)


def _on_rmtree_err(func, path, _exc_info):
    try:
        _make_writable(path)
        func(path)
    except Exception:
        pass


def _robust_copy_file(src_file: str, dst_file: str) -> bool:
    os.makedirs(os.path.dirname(dst_file), exist_ok=True)
    if os.path.isdir(dst_file) and not os.path.islink(dst_file):
        shutil.rmtree(dst_file, onerror=_on_rmtree_err)
    for attempt in range(4):
        try:
            if os.path.exists(dst_file):
                _make_writable(dst_file)
            shutil.copy2(src_file, dst_file)
            return os.path.isfile(dst_file)
        except PermissionError:
            time.sleep(0.06 * (attempt + 1))
        except OSError:
            time.sleep(0.06 * (attempt + 1))
    return False


def patch_delete_file(rel_path: str, root_dir: str, recycle_bin: bool = True) -> dict:
    target = _safe_join(root_dir, rel_path)
    existed = os.path.isfile(target) or os.path.islink(target)
    removed = _force_remove_file(target, recycle_bin=recycle_bin) if existed else False
    return {
        "op": "delete_file",
        "path": target,
        "ok": (not os.path.lexists(target)),
        "removed": removed,
        "recycled": recycle_bin,
    }


def patch_clear_folder(rel_path: str, root_dir: str, recycle_bin: bool = True) -> dict:
    target = _safe_join(root_dir, rel_path)
    removed_count = 0
    if os.path.isdir(target):
        for entry in list(os.listdir(target)):
            full = os.path.join(target, entry)
            try:
                if recycle_bin and send_to_recycle_bin(full):
                    removed_count += 1
                    continue
                if os.path.isdir(full) and not os.path.islink(full):
                    shutil.rmtree(full, onerror=_on_rmtree_err)
                else:
                    _force_remove_file(full, recycle_bin=recycle_bin)
                removed_count += 1
            except Exception:
                pass
    else:
        os.makedirs(target, exist_ok=True)
    return {
        "op": "clear_folder",
        "path": target,
        "ok": os.path.isdir(target),
        "removed_items": removed_count,
        "recycled": recycle_bin,
    }


def patch_delete_folder(rel_path: str, root_dir: str, recycle_bin: bool = True) -> dict:
    target = _safe_join(root_dir, rel_path)
    existed = os.path.isdir(target)
    if existed:
        if recycle_bin and send_to_recycle_bin(target):
            return {"op": "delete_folder", "path": target, "ok": True, "existed": True, "recycled": True}
        for attempt in range(3):
            try:
                if recycle_bin and send_to_recycle_bin(target):
                    break
                shutil.rmtree(target, onerror=_on_rmtree_err)
            except Exception:
                pass
            if not os.path.exists(target):
                break
            time.sleep(0.08 * (attempt + 1))
    return {
        "op": "delete_folder",
        "path": target,
        "ok": (not os.path.exists(target)),
        "existed": existed,
        "recycled": recycle_bin,
    }


def patch_create_folder(rel_path: str, root_dir: str) -> dict:
    target = _safe_join(root_dir, rel_path)
    if os.path.isfile(target):
        _force_remove_file(target, recycle_bin=False)
    os.makedirs(target, exist_ok=True)
    return {"op": "create_folder", "path": target, "ok": os.path.isdir(target)}


def patch_create_file(
    rel_path: str,
    root_dir: str,
    content: str = "",
    encoding: str = "utf-8",
    overwrite: bool = True,
) -> dict:
    target = _safe_join(root_dir, rel_path)
    if os.path.exists(target) and not overwrite:
        return {"op": "create_file", "path": target, "ok": True, "skipped": True}
    os.makedirs(os.path.dirname(target), exist_ok=True)
    _make_writable(target)
    with open(target, "w", encoding=encoding) as f:
        f.write(str(content or ""))
    return {"op": "create_file", "path": target, "ok": os.path.isfile(target)}


def patch_write_json(rel_path: str, root_dir: str, data, merge: bool = False) -> dict:
    target = _safe_join(root_dir, rel_path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    final_data = data
    if merge and os.path.isfile(target) and isinstance(data, dict):
        try:
            with open(target, "r", encoding="utf-8") as fr:
                cur = json.load(fr)
            if isinstance(cur, dict):
                cur.update(data)
                final_data = cur
        except Exception:
            pass
    _make_writable(target)
    with open(target, "w", encoding="utf-8") as fw:
        json.dump(final_data, fw, indent=2, ensure_ascii=False)
    return {"op": "merge_json" if merge else "write_json", "path": target, "ok": os.path.isfile(target)}


def patch_copy_file(src_rel: str, dst_rel: str, root_dir: str, patch_dir: str) -> dict:
    src_path = _resolve_patch_source(patch_dir, src_rel)
    dst_path = _safe_join(root_dir, dst_rel)
    if not os.path.isfile(src_path):
        return {"op": "copy_file", "path": dst_path, "ok": False, "error": f"Origem ausente: {src_rel}"}
    ok = _robust_copy_file(src_path, dst_path)
    return {
        "op": "copy_file",
        "path": dst_path,
        "ok": ok,
        "error": "" if ok else "Permissão negada ao copiar arquivo",
    }


def patch_copy_folder(
    src_rel: str,
    dst_rel: str,
    root_dir: str,
    patch_dir: str,
    clear_dest: bool = False,
) -> dict:
    src_path = _resolve_patch_source(patch_dir, src_rel)
    dst_path = _safe_join(root_dir, dst_rel)
    if not os.path.isdir(src_path):
        return {"op": "copy_folder", "path": dst_path, "ok": False, "error": f"Pasta origem ausente: {src_rel}"}
    if clear_dest:
        patch_clear_folder(dst_rel, root_dir)
    os.makedirs(dst_path, exist_ok=True)
    copied = 0
    dirs_created = 0
    failed = []
    for cur_root, subdirs, files in os.walk(src_path):
        rel_sub = os.path.relpath(cur_root, src_path)
        out_dir = dst_path if rel_sub == "." else os.path.join(dst_path, rel_sub)
        os.makedirs(out_dir, exist_ok=True)
        for sd in subdirs:
            sd_out = os.path.join(out_dir, sd)
            if not os.path.isdir(sd_out):
                os.makedirs(sd_out, exist_ok=True)
                dirs_created += 1
        for fn in files:
            s_file = os.path.join(cur_root, fn)
            d_file = os.path.join(out_dir, fn)
            if _robust_copy_file(s_file, d_file):
                copied += 1
            else:
                failed.append(fn)
    return {
        "op": "copy_folder",
        "path": dst_path,
        "ok": len(failed) == 0,
        "copied": copied,
        "dirs_created": dirs_created,
        "failed": failed,
    }


def patch_move(src_rel: str, dst_rel: str, root_dir: str) -> dict:
    src_path = _safe_join(root_dir, src_rel)
    dst_path = _safe_join(root_dir, dst_rel)
    if not os.path.exists(src_path):
        return {"op": "move", "path": dst_path, "ok": False, "error": "Origem inexistente"}
    os.makedirs(os.path.dirname(dst_path), exist_ok=True)
    if os.path.exists(dst_path):
        _make_writable(dst_path)
    shutil.move(src_path, dst_path)
    return {"op": "move", "path": dst_path, "ok": os.path.exists(dst_path)}


def execute_patch_operations(
    operations: list,
    base_dir: str,
    live_patch_dir: str,
    app_data_dir: str,
    fallback_to_live_patch: bool = True,
) -> list[dict]:
    """
    Executes declarative patch filesystem operations safely with full directory creation,
    read-only attribute clearing, live_patch fallback on read-only Program Files, and JSON helpers.
    Supported ops:
      delete_file, clear_folder, delete_folder, create_folder, ensure_dirs,
      create_file, write_json, merge_json, copy_file, copy_folder, move, verify_files.
    """
    results: list[dict] = []
    if isinstance(operations, dict):
        operations = operations.get("operations") or []
    if not isinstance(operations, list):
        return results

    for raw_item in operations:
        if not isinstance(raw_item, dict):
            continue
        item = dict(raw_item)
        if "path" not in item and "target" in item:
            item["path"] = item["target"]
        if "paths" not in item:
            if "targets" in item:
                item["paths"] = item["targets"]
            elif "target" in item and isinstance(item["target"], (list, str)):
                item["paths"] = [item["target"]] if isinstance(item["target"], str) else item["target"]
        op = str(item.get("op") or item.get("action") or "").strip().lower()
        scope = str(item.get("scope", "base") or "base").strip().lower()
        root_dir = _resolve_root(scope, base_dir, live_patch_dir, app_data_dir)
        mirror_live = bool(item.get("mirror_live", False))
        use_recycle = bool(item.get("recycle_bin", True))
        try:
            if op == "delete_file":
                res = patch_delete_file(item.get("path", ""), root_dir, recycle_bin=use_recycle)
            elif op == "clear_folder":
                res = patch_clear_folder(item.get("path", ""), root_dir, recycle_bin=use_recycle)
                if mirror_live and os.path.abspath(root_dir) != os.path.abspath(live_patch_dir):
                    try:
                        patch_clear_folder(item.get("path", ""), live_patch_dir, recycle_bin=False)
                    except Exception:
                        pass
            elif op == "delete_folder":
                res = patch_delete_folder(item.get("path", ""), root_dir, recycle_bin=use_recycle)
                if mirror_live and os.path.abspath(root_dir) != os.path.abspath(live_patch_dir):
                    try:
                        patch_delete_folder(item.get("path", ""), live_patch_dir, recycle_bin=False)
                    except Exception:
                        pass
            elif op == "create_folder":
                res = patch_create_folder(item.get("path", ""), root_dir)
                if mirror_live and os.path.abspath(root_dir) != os.path.abspath(live_patch_dir):
                    try:
                        patch_create_folder(item.get("path", ""), live_patch_dir)
                    except Exception:
                        pass
            elif op == "ensure_dirs":
                paths = item.get("paths") or []
                created = []
                for p_rel in paths:
                    r_sub = patch_create_folder(p_rel, root_dir)
                    if r_sub.get("ok"):
                        created.append(p_rel)
                    if mirror_live and os.path.abspath(root_dir) != os.path.abspath(live_patch_dir):
                        try:
                            patch_create_folder(p_rel, live_patch_dir)
                        except Exception:
                            pass
                res = {"op": "ensure_dirs", "ok": len(created) == len(paths), "created": created}
            elif op == "create_file":
                res = patch_create_file(
                    item.get("path", ""),
                    root_dir,
                    content=item.get("content", ""),
                    encoding=str(item.get("encoding", "utf-8") or "utf-8"),
                    overwrite=bool(item.get("overwrite", True)),
                )
                if mirror_live and os.path.abspath(root_dir) != os.path.abspath(live_patch_dir):
                    try:
                        patch_create_file(
                            item.get("path", ""), live_patch_dir,
                            content=item.get("content", ""),
                            encoding=str(item.get("encoding", "utf-8") or "utf-8"),
                            overwrite=bool(item.get("overwrite", True)),
                        )
                    except Exception:
                        pass
            elif op in ("write_json", "merge_json"):
                res = patch_write_json(
                    item.get("path", ""), root_dir, item.get("data", {}), merge=(op == "merge_json")
                )
            elif op == "copy_file":
                res = patch_copy_file(item.get("src", ""), item.get("dst", ""), root_dir, live_patch_dir)
                if (mirror_live or (fallback_to_live_patch and not res.get("ok"))) and os.path.abspath(root_dir) != os.path.abspath(live_patch_dir):
                    try:
                        r2 = patch_copy_file(item.get("src", ""), item.get("dst", ""), live_patch_dir, live_patch_dir)
                        if not res.get("ok") and r2.get("ok"):
                            res = r2
                    except Exception:
                        pass
            elif op == "copy_folder":
                clear_d = bool(item.get("clear_dest", False))
                res = patch_copy_folder(item.get("src", ""), item.get("dst", ""), root_dir, live_patch_dir, clear_dest=clear_d)
                if (mirror_live or (fallback_to_live_patch and not res.get("ok"))) and os.path.abspath(root_dir) != os.path.abspath(live_patch_dir):
                    try:
                        r2 = patch_copy_folder(item.get("src", ""), item.get("dst", ""), live_patch_dir, live_patch_dir, clear_dest=clear_d)
                        if not res.get("ok") and r2.get("ok"):
                            res = r2
                    except Exception:
                        pass
            elif op == "move":
                res = patch_move(item.get("src", ""), item.get("dst", ""), root_dir)
            elif op == "verify_files":
                paths = item.get("paths") or []
                missing = [
                    p_rel for p_rel in paths
                    if not os.path.exists(_safe_join(root_dir, p_rel))
                    and not os.path.exists(_safe_join(live_patch_dir, p_rel))
                ]
                res = {"op": "verify_files", "ok": len(missing) == 0, "missing": missing}
            else:
                res = {"op": op, "ok": False, "error": f"Operação desconhecida: {op}"}
        except Exception as ex:
            res = {"op": op, "ok": False, "error": str(ex)}
            if fallback_to_live_patch and scope == "base" and op in (
                "copy_file", "copy_folder", "create_folder", "create_file", "write_json", "merge_json"
            ):
                try:
                    if op == "copy_file":
                        res = patch_copy_file(item.get("src", ""), item.get("dst", ""), live_patch_dir, live_patch_dir)
                    elif op == "copy_folder":
                        res = patch_copy_folder(
                            item.get("src", ""), item.get("dst", ""), live_patch_dir, live_patch_dir,
                            clear_dest=bool(item.get("clear_dest", False)),
                        )
                    elif op == "create_folder":
                        res = patch_create_folder(item.get("path", ""), live_patch_dir)
                    elif op == "create_file":
                        res = patch_create_file(item.get("path", ""), live_patch_dir, content=item.get("content", ""))
                    elif op in ("write_json", "merge_json"):
                        res = patch_write_json(item.get("path", ""), live_patch_dir, item.get("data", {}), merge=(op == "merge_json"))
                except Exception:
                    pass
        results.append(res)
    return results


def _completed_preboot_file(app_data_dir: str) -> str:
    return os.path.join(app_data_dir, "completed_preboot_ops.json")


def _load_completed_preboot_ids(app_data_dir: str) -> set[str]:
    p = _completed_preboot_file(app_data_dir)
    if not os.path.isfile(p):
        return set()
    try:
        with open(p, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, list):
            return {str(x) for x in raw if x}
    except Exception:
        pass
    return set()


def _mark_preboot_completed(app_data_dir: str, preboot_id: str):
    if not preboot_id:
        return
    ids = _load_completed_preboot_ids(app_data_dir)
    ids.add(str(preboot_id))
    p = _completed_preboot_file(app_data_dir)
    try:
        os.makedirs(app_data_dir, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(sorted(ids), f, indent=2)
    except Exception:
        pass


def stage_preboot_operations(
    operations: list,
    live_patch_dir: str,
    preboot_id: str = "",
    patch_version: int = 0,
) -> str:
    os.makedirs(live_patch_dir, exist_ok=True)
    out_path = os.path.join(live_patch_dir, "pending_preboot_ops.json")
    payload = {
        "preboot_id": str(preboot_id or f"patch_v{int(patch_version or 0)}_{int(time.time())}"),
        "patch_version": int(patch_version or 0),
        "created_at": int(time.time()),
        "operations": list(operations or []),
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    return out_path


def run_pending_preboot_stage(base_dir: str, live_patch_dir: str, app_data_dir: str) -> list[dict]:
    all_results: list[dict] = []
    if not os.path.isdir(live_patch_dir):
        return all_results

    completed = _load_completed_preboot_ids(app_data_dir)
    pending_path = os.path.join(live_patch_dir, "pending_preboot_ops.json")

    if os.path.isfile(pending_path):
        try:
            with open(pending_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                pb_id = str(data.get("preboot_id", "") or "").strip()
                ops = data.get("operations") or []
                if ops and (not pb_id or pb_id not in completed):
                    all_results.extend(execute_patch_operations(ops, base_dir, live_patch_dir, app_data_dir))
                    if pb_id:
                        _mark_preboot_completed(app_data_dir, pb_id)
                        completed.add(pb_id)
        except Exception:
            pass
        finally:
            _force_remove_file(pending_path, recycle_bin=False)

    manifest_path = os.path.join(live_patch_dir, "patch_manifest.json")
    if os.path.isfile(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                mf = json.load(f)
            if isinstance(mf, dict):
                pb_ops = mf.get("preboot_operations") or []
                pb_id = str(
                    mf.get("preboot_id")
                    or f"manifest_pv{int(mf.get('patch_version', 0) or 0)}"
                ).strip()
                if pb_ops and pb_id and pb_id not in completed:
                    all_results.extend(execute_patch_operations(pb_ops, base_dir, live_patch_dir, app_data_dir))
                    _mark_preboot_completed(app_data_dir, pb_id)
        except Exception:
            pass

    if all_results:
        try:
            rep_p = os.path.join(live_patch_dir, "last_preboot_report.json")
            with open(rep_p, "w", encoding="utf-8") as rf:
                json.dump({"ts": int(time.time()), "results": all_results}, rf, indent=2, ensure_ascii=False)
        except Exception:
            pass

    return all_results
