"""Quản lý tập trung toàn bộ file .json trong thư mục json/ (tự tạo & tự di chuyển file cũ)."""

from __future__ import annotations

import json
import os
import shutil
from typing import Any

JSON_DIR = "json"


def ensure_json_dir() -> str:
    os.makedirs(JSON_DIR, exist_ok=True)
    return JSON_DIR


def json_path(filename: str) -> str:
    """Trả về đường dẫn json/<filename>, tự di chuyển từ thư mục gốc nếu còn file cũ."""
    ensure_json_dir()
    base = os.path.basename(filename)
    target = os.path.join(JSON_DIR, base)
    if not os.path.exists(target) and os.path.exists(base) and os.path.isfile(base):
        try:
            shutil.move(base, target)
        except Exception:
            try:
                shutil.copy2(base, target)
            except Exception:
                return base
    return target


def migrate_all_root_json(ignore: set[str] | None = None) -> list[str]:
    """Tự động di chuyển tất cả file .json ở thư mục gốc vào json/ (không ghi đè file đã có)."""
    ensure_json_dir()
    skip = {x.lower() for x in (ignore or set())}
    moved: list[str] = []
    for name in os.listdir("."):
        if not name.lower().endswith(".json") or name.lower() in skip:
            continue
        if not os.path.isfile(name):
            continue
        dest = os.path.join(JSON_DIR, name)
        if os.path.exists(dest):
            continue
        try:
            shutil.move(name, dest)
            moved.append(name)
        except Exception:
            pass
    return moved


def load_json(filename: str, default: Any = None) -> Any:
    path = json_path(filename)
    if not os.path.exists(path):
        return {} if default is None else default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {} if default is None else default


def save_json(filename: str, data: Any, indent: int = 2) -> bool:
    path = json_path(filename)
    try:
        if shutil.disk_usage(".").free < 65536:
            return False
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=indent)
        os.replace(tmp, path)
        return True
    except Exception:
        return False
