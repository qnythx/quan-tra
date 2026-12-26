#!/usr/bin/env python3
"""
Rà soát & đồng bộ toàn bộ file *.json ở thư mục gốc vào json/ + cập nhật đường dẫn trong cogs/ và file .py gốc.

Cách dùng (chạy trong /storage/emulated/0/quantra):
    python3 migrate_json.py           # Chỉ KIỂM TRA (dry-run, không sửa gì)
    python3 migrate_json.py --apply   # Backup + chép vào json/ + cập nhật code + py_compile
    python3 migrate_json.py --cleanup # Chuyển *.json cũ ở gốc vào thư mục backup (chỉ chạy SAU khi test bot OK)
"""
import argparse
import os
import py_compile
import re
import shutil
import time
from datetime import datetime

JSON_DIR = "json"
BACKUP_PREFIX = "backup_json_sync_"

# Chỉ các file hằng số đường dẫn dạng VAR = "xxx.json"
CONST_RE = re.compile(
    r'^([ \t]*[A-Z][A-Z0-9_]*[ \t]*=[ \t]*)(["\'])([A-Za-z0-9_-]+\.json)\2',
    re.MULTILINE,
)

# Dạng os.path.join(..., "xxx.json") chưa có "json" ngay trước tên file
JOIN_RE = re.compile(
    r'(os\.path\.join\([^\n]*?,\s*)(["\'])([A-Za-z0-9_-]+\.json)\2(\s*\))'
)

SKIP_PY = {"migrate_json.py", "split_dashboard.py", "quantra_mcp.py"}


def fmt_dt(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def list_target_py_files() -> list:
    out = []
    for name in sorted(os.listdir(".")):
        if name.endswith(".py") and os.path.isfile(name) and name not in SKIP_PY:
            out.append(name)
    for d in ("cogs",):
        if os.path.isdir(d):
            for name in sorted(os.listdir(d)):
                if name.endswith(".py") and not name.endswith(".bak"):
                    fp = os.path.join(d, name)
                    if os.path.isfile(fp):
                        out.append(fp)
    return out


def list_root_json_files() -> list:
    return sorted(
        f for f in os.listdir(".")
        if f.endswith(".json") and os.path.isfile(f)
    )


def plan_json_moves(root_jsons: list) -> list:
    """Trả về danh sách (fname, action, note)."""
    plan = []
    for f in root_jsons:
        dst = os.path.join(JSON_DIR, f)
        rs = os.path.getsize(f)
        rm = os.path.getmtime(f)
        if not os.path.isfile(dst):
            plan.append((f, "COPY", f"Chưa có trong json/ ({rs} B, {fmt_dt(rm)})"))
        else:
            ds = os.path.getsize(dst)
            dm = os.path.getmtime(dst)
            if rm > dm and rs >= 2:
                plan.append((f, "OVERWRITE", f"Bản gốc MỚI hơn ({rs} B {fmt_dt(rm)} > json/ {ds} B {fmt_dt(dm)})"))
            else:
                plan.append((f, "KEEP_JSON", f"Giữ json/ ({ds} B {fmt_dt(dm)} >= gốc {rs} B {fmt_dt(rm)})"))
    return plan


def transform_py(src: str, known_jsons: set) -> tuple:
    """Trả về (new_src, changes_list)."""
    changes = []

    def _repl_const(m):
        prefix, q, fname = m.group(1), m.group(2), m.group(3)
        if fname not in known_jsons:
            return m.group(0)
        new_val = f'{prefix}{q}json/{fname}{q}'
        changes.append((m.group(0).strip(), new_val.strip()))
        return new_val

    def _repl_join(m):
        head, q, fname, tail = m.group(1), m.group(2), m.group(3), m.group(4)
        if fname not in known_jsons:
            return m.group(0)
        # Bỏ qua nếu đã có "json" ngay trước tên file
        if re.search(r'["\']json["\']\s*,\s*$', head):
            return m.group(0)
        new_val = f'{head}{q}json{q}, {q}{fname}{q}{tail}'
        changes.append((m.group(0).strip(), new_val.strip()))
        return new_val

    out = CONST_RE.sub(_repl_const, src)
    out = JOIN_RE.sub(_repl_join, out)
    return out, changes


def ensure_json_dir_helper(src: str, filepath: str) -> str:
    """Đảm bảo nếu code ghi json/... mà thư mục json/ chưa có thì tự tạo (chỉ khi file chưa có os.makedirs('json'))."""
    # Vì thư mục json/ luôn tồn tại trên Termux sau migrate nên không chèn code thừa gây lỗi.
    return src


def latest_backup_dir() -> str:
    dirs = sorted(
        d for d in os.listdir(".")
        if d.startswith(BACKUP_PREFIX) and os.path.isdir(d)
    )
    return dirs[-1] if dirs else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="Thực hiện backup + copy + cập nhật cogs")
    ap.add_argument("--cleanup", action="store_true", help="Chuyển *.json gốc đã có trong json/ vào backup")
    args = ap.parse_args()

    os.makedirs(JSON_DIR, exist_ok=True)
    root_jsons = list_root_json_files()
    all_jsons = set(root_jsons) | {
        f for f in os.listdir(JSON_DIR)
        if f.endswith(".json") and os.path.isfile(os.path.join(JSON_DIR, f))
    }

    if args.cleanup:
        bdir = latest_backup_dir() or (BACKUP_PREFIX + datetime.now().strftime("%Y%m%d_%H%M%S"))
        old_dir = os.path.join(bdir, "old_root_json")
        os.makedirs(old_dir, exist_ok=True)
        moved = 0
        skipped = []
        for f in root_jsons:
            dst = os.path.join(JSON_DIR, f)
            if os.path.isfile(dst):
                shutil.move(f, os.path.join(old_dir, f))
                moved += 1
            else:
                skipped.append(f)
        print(f"CLEANUP OK: Đã chuyển {moved} file *.json gốc vào {old_dir}/")
        if skipped:
            print(f"Giữ lại (chưa có trong json/): {skipped}")
        return

    print(f"=== 1. KIỂM TRA FILE JSON Ở GỐC ({len(root_jsons)} file) ===")
    jplan = plan_json_moves(root_jsons)
    for f, act, note in jplan:
        print(f"  [{act:9}] {f:28} -> {note}")

    print("\n=== 2. KIỂM TRA ĐƯỜNG DẪN TRONG CODE (.py) ===")
    py_files = list_target_py_files()
    py_plans = []
    for fp in py_files:
        src = open(fp, "r", encoding="utf-8", errors="replace").read()
        new_src, changes = transform_py(src, all_jsons)
        if changes:
            py_plans.append((fp, src, new_src, changes))
            print(f"  * {fp}:")
            for old, new in changes:
                print(f"      - {old}")
                print(f"      + {new}")

    if not py_plans:
        print("  (Không còn file .py nào trỏ thẳng *.json ở thư mục gốc.)")

    if not args.apply:
        print("\n[DRY-RUN] Chưa sửa bất kỳ file nào.")
        print("Nếu thấy hợp lý, chạy:  python3 migrate_json.py --apply")
        return

    bdir = BACKUP_PREFIX + datetime.now().strftime("%Y%m%d_%H%M%S")
    os.makedirs(os.path.join(bdir, "root_json"), exist_ok=True)
    os.makedirs(os.path.join(bdir, "json_dir"), exist_ok=True)
    os.makedirs(os.path.join(bdir, "py"), exist_ok=True)

    # Backup JSON
    for f in root_jsons:
        shutil.copy2(f, os.path.join(bdir, "root_json", f))
        dst = os.path.join(JSON_DIR, f)
        if os.path.isfile(dst):
            shutil.copy2(dst, os.path.join(bdir, "json_dir", f))

    # Thực hiện đồng bộ vào json/
    copied = 0
    for f, act, _ in jplan:
        if act in ("COPY", "OVERWRITE"):
            shutil.copy2(f, os.path.join(JSON_DIR, f))
            copied += 1

    # Backup & cập nhật .py + kiểm tra cú pháp
    updated = 0
    failed = []
    for fp, src, new_src, _ in py_plans:
        b_py = os.path.join(bdir, "py", fp.replace(os.sep, "__"))
        shutil.copy2(fp, b_py)
        with open(fp, "w", encoding="utf-8") as f:
            f.write(ensure_json_dir_helper(new_src, fp))
        try:
            py_compile.compile(fp, doraise=True)
            updated += 1
        except Exception as e:
            # Rollback file lỗi
            shutil.copy2(b_py, fp)
            failed.append((fp, str(e)))

    print(f"\n=== HOÀN TẤT --apply ===")
    print(f"Backup tại : {bdir}/")
    print(f"JSON đồng bộ: {copied}/{len(jplan)} file đã copy/cập nhật vào json/")
    print(f"Code đã sửa : {updated} file (.py) — py_compile OK")
    if failed:
        print("FILE LỖI (đã rollback):")
        for fp, err in failed:
            print(f"  - {fp}: {err}")
    print("\nBước tiếp:")
    print("  1) Khởi động lại bot (hoặc reload các cog) và kiểm tra mọi lệnh chạy ổn.")
    print("  2) Khi chắc chắn OK, dọn bản gốc cũ bằng:  python3 migrate_json.py --cleanup")


if __name__ == "__main__":
    main()