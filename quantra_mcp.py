"""
Quán Trà Workspace — Remote MCP Server cho bot Discord Quán Trà.

Chạy trên Termux (song song với bot):
    pip install fastmcp
    python quantra_mcp.py

Sau đó mở tunnel để gắn vào Custom Connector (Thêm trình kết nối tùy chỉnh):
    cloudflared tunnel --url http://127.0.0.1:8083 --http-host-header 127.0.0.1:8083
URL gắn vào app AI:
    https://<ten-tunnel>.trycloudflare.com/mcp
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
from pathlib import Path
from typing import Any
import urllib.error
import urllib.request

from fastmcp import FastMCP

# ---------- Cấu hình an toàn ----------
BOT_ROOT = Path(os.getenv("QUANTRA_ROOT", os.getcwd())).resolve()
MCP_HOST = os.getenv("QUANTRA_MCP_HOST", "127.0.0.1")
MCP_PORT = int(os.getenv("QUANTRA_MCP_PORT", "8083"))

SENSITIVE_NAMES = {
    ".env",
    "cookies.txt",
    "github_config.json",
    "oauth_config.json",
    "dashboard_config.json",
    "bot_api_config.json",
    "mail_accounts.json",
    "mcp_config.json",
    "phone_battery.json",
}
SENSITIVE_EXTS = {".key", ".pem", ".sqlite", ".db"}
SKIP_DIRS = {".git", "__pycache__", ".pip_tmp", ".audio_cache", "node_modules"}


def _is_sensitive(path: Path) -> bool:
    name = path.name.lower()
    if name in SENSITIVE_NAMES:
        return True
    if name.startswith(".env") or name.startswith("cookies"):
        return True
    if path.suffix.lower() in SENSITIVE_EXTS:
        return True
    return False


def _safe_path(rel_path: str) -> Path:
    target = (BOT_ROOT / rel_path.lstrip("/\\")).resolve()
    if target != BOT_ROOT and BOT_ROOT not in target.parents:
        raise ValueError("Đường dẫn nằm ngoài thư mục bot.")
    if _is_sensitive(target):
        raise PermissionError(f"Đã khóa truy cập file nhạy cảm: {target.name}")
    return target


def _find_json_file(filename: str) -> Path:
    clean = os.path.basename(filename.strip())
    if not clean.endswith(".json"):
        clean += ".json"
    if clean.lower() in SENSITIVE_NAMES:
        raise PermissionError(f"Đã khóa truy cập file nhạy cảm: {clean}")
    for candidate in (BOT_ROOT / "json" / clean, BOT_ROOT / clean):
        if candidate.is_file():
            return candidate
    return BOT_ROOT / "json" / clean


def _port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.25)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _split_key_path(key_path: str) -> list[str]:
    parts = [p.strip() for p in key_path.split(".") if p.strip()]
    if not parts:
        raise ValueError("key_path không được để trống.")
    return parts


# ---------- Khởi tạo MCP Server ----------
from mcp.server.transport_security import TransportSecuritySettings
mcp = FastMCP(
    "Quán Trà Workspace",
    instructions=(
        "QUY TẮC BẮT BUỘC: "
        "Chỉ sửa đúng phần/key/đoạn code mà người dùng yêu cầu. "
        "Ưu tiên dùng patch_file (sửa đúng đoạn code) và set_json_value (sửa đúng 1 key JSON). "
        "Không tự ý sửa thêm file, dòng code hoặc giá trị khác ngoài yêu cầu — "
        "nếu thấy cần sửa thêm thì PHẢI hỏi và chờ người dùng đồng ý trước khi gọi tool ghi."
    ),
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


@mcp.tool()
def server_status() -> dict:
    """Xem trạng thái thư mục bot, dung lượng đĩa và các cổng dịch vụ (8081 Dashboard, 8082 VS Code)."""
    du = shutil.disk_usage(BOT_ROOT)
    cogs_dir = BOT_ROOT / "cogs"
    cog_count = len(list(cogs_dir.glob("*.py"))) if cogs_dir.is_dir() else 0
    return {
        "bot_root": str(BOT_ROOT),
        "cogs_count": cog_count,
        "disk_free_mb": round(du.free / (1024 * 1024), 1),
        "disk_total_mb": round(du.total / (1024 * 1024), 1),
        "dashboard_8081_running": _port_open(8081),
        "vscode_8082_running": _port_open(8082),
        "mcp_8083_running": True,
    }


@mcp.tool()
def list_files(subdir: str = "") -> list[str]:
    """Liệt kê file/thư mục trong dự án Quán Trà (tự ẩn file nhạy cảm)."""
    base = _safe_path(subdir) if subdir.strip() else BOT_ROOT
    if not base.exists():
        return []
    out: list[str] = []
    for item in sorted(base.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if item.name in SKIP_DIRS or _is_sensitive(item):
            continue
        rel = str(item.relative_to(BOT_ROOT))
        out.append(rel + ("/" if item.is_dir() else ""))
    return out[:200]


@mcp.tool()
def read_file(rel_path: str, max_chars: int = 8000) -> str:
    """Đọc nội dung file code/text an toàn trong dự án Quán Trà."""
    target = _safe_path(rel_path)
    if not target.is_file():
        return f"Không tìm thấy file: {rel_path}"
    text = target.read_text(encoding="utf-8", errors="replace")
    if len(text) > max_chars:
        return text[:max_chars] + f"\n\n... [Đã cắt bớt — tổng {len(text)} ký tự]"
    return text


@mcp.tool()
def create_file(rel_path: str, content: str) -> str:
    """Tạo file MỚI (code hoặc JSON). Từ chối ghi đè nếu file đã tồn tại."""
    target = _safe_path(rel_path)
    if target.exists():
        return f"Từ chối tạo: file '{target.relative_to(BOT_ROOT)}' đã tồn tại. Dùng patch_file hoặc hỏi người dùng trước."
    if target.suffix.lower() == ".json":
        try:
            json.loads(content)
        except json.JSONDecodeError as e:
            return f"JSON không hợp lệ, chưa tạo file: {e}"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return f"Đã tạo file mới {target.relative_to(BOT_ROOT)} ({len(content)} ký tự)."


@mcp.tool()
def patch_file(rel_path: str, old_text: str, new_text: str) -> str:
    """Sửa ĐÚNG 1 đoạn code/text cụ thể trong file (an toàn hơn ghi đè toàn bộ file)."""
    target = _safe_path(rel_path)
    if not target.is_file():
        return f"Không tìm thấy file: {rel_path}"
    if not old_text:
        return "old_text không được để trống."
    content = target.read_text(encoding="utf-8", errors="replace")
    count = content.count(old_text)
    if count == 0:
        return "Không tìm thấy đoạn old_text khớp chính xác trong file — chưa sửa gì."
    if count > 1:
        return f"Đoạn old_text xuất hiện {count} lần — hãy cung cấp thêm ngữ cảnh để chỉ khớp 1 chỗ duy nhất."
    updated = content.replace(old_text, new_text, 1)
    if target.suffix.lower() == ".json":
        try:
            json.loads(updated)
        except json.JSONDecodeError as e:
            return f"Kết quả sau khi sửa không phải JSON hợp lệ — đã hủy: {e}"
    target.write_text(updated, encoding="utf-8")
    return f"Đã sửa đúng 1 đoạn trong {target.relative_to(BOT_ROOT)}."


@mcp.tool()
def write_file(rel_path: str, content: str) -> str:
    """Tạo hoặc ghi đè toàn bộ file (chỉ dùng khi người dùng đồng ý ghi đè nguyên file)."""
    target = _safe_path(rel_path)
    if target.suffix.lower() == ".json":
        try:
            json.loads(content)
        except json.JSONDecodeError as e:
            return f"JSON không hợp lệ, chưa ghi file: {e}"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return f"Đã lưu {target.relative_to(BOT_ROOT)} ({len(content)} ký tự)."


@mcp.tool()
def search_code(keyword: str, subdir: str = "cogs") -> list[str]:
    """Tìm từ khóa trong các file .py / .js / .html / .json không nhạy cảm."""
    kw = keyword.strip().lower()
    if not kw:
        return []
    base = _safe_path(subdir) if subdir.strip() else BOT_ROOT
    hits: list[str] = []
    for fp in sorted(base.rglob("*")):
        if not fp.is_file() or _is_sensitive(fp):
            continue
        if any(part in SKIP_DIRS for part in fp.parts):
            continue
        if fp.suffix.lower() not in {".py", ".js", ".html", ".css", ".json", ".md"}:
            continue
        try:
            for i, line in enumerate(fp.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if kw in line.lower():
                    hits.append(f"{fp.relative_to(BOT_ROOT)}:{i}: {line.strip()[:140]}")
                    if len(hits) >= 40:
                        return hits
        except Exception:
            continue
    return hits


@mcp.tool()
def list_json_files() -> list[str]:
    """Liệt kê tất cả file JSON cấu hình an toàn (ở cả thư mục gốc và json/)."""
    found: set[str] = set()
    for d in (BOT_ROOT / "json", BOT_ROOT):
        if not d.is_dir():
            continue
        for fp in d.glob("*.json"):
            if not _is_sensitive(fp):
                found.add(str(fp.relative_to(BOT_ROOT)))
    return sorted(found)


@mcp.tool()
def read_json(name: str) -> dict | list | str:
    """Đọc dữ liệu từ file JSON an toàn (tự tìm trong json/ hoặc thư mục gốc)."""
    fp = _find_json_file(name)
    if not fp.is_file():
        return f"Không tìm thấy {name}"
    return json.loads(fp.read_text(encoding="utf-8"))


@mcp.tool()
def set_json_value(name: str, key_path: str, value: Any) -> str:
    """Sửa hoặc thêm ĐÚNG 1 giá trị trong file JSON theo đường dẫn key dạng 'a.b.c'."""
    fp = _find_json_file(name)
    parts = _split_key_path(key_path)
    data = json.loads(fp.read_text(encoding="utf-8")) if fp.is_file() else {}
    if not isinstance(data, dict):
        return f"File {fp.relative_to(BOT_ROOT)} không phải JSON object (dict) ở cấp gốc."
    cur: dict[str, Any] = data
    for k in parts[:-1]:
        nxt = cur.get(k)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[k] = nxt
        cur = nxt
    old_val = cur.get(parts[-1], "<chưa có>")
    cur[parts[-1]] = value
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return f"Đã cập nhật {fp.relative_to(BOT_ROOT)} [{key_path}]: {old_val!r} -> {value!r}"


@mcp.tool()
def delete_json_key(name: str, key_path: str) -> str:
    """Xóa ĐÚNG 1 key trong file JSON theo đường dẫn dạng 'a.b.c'."""
    fp = _find_json_file(name)
    if not fp.is_file():
        return f"Không tìm thấy {name}."
    parts = _split_key_path(key_path)
    data = json.loads(fp.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return f"File {fp.relative_to(BOT_ROOT)} không phải JSON object (dict)."
    cur: dict[str, Any] = data
    for k in parts[:-1]:
        nxt = cur.get(k)
        if not isinstance(nxt, dict):
            return f"Không tìm thấy đường dẫn '{key_path}' trong {fp.relative_to(BOT_ROOT)}."
        cur = nxt
    if parts[-1] not in cur:
        return f"Không tìm thấy key '{key_path}' trong {fp.relative_to(BOT_ROOT)}."
    removed = cur.pop(parts[-1])
    fp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return f"Đã xóa key '{key_path}' (giá trị cũ: {removed!r}) trong {fp.relative_to(BOT_ROOT)}."


@mcp.tool()
def set_autoresponder_rule(guild_id: str, trigger: str, reply: str, mode: str = "contains") -> str:
    """Thêm hoặc sửa luật AutoResponder đúng format dict {'reply': ..., 'mode': ...}."""
    trig = trigger.strip().lower()
    if not trig or not reply.strip():
        return "Thiếu từ khóa hoặc nội dung trả lời."
    m = "exact" if mode.strip().lower() == "exact" else "contains"
    fp = _find_json_file("autoresponder.json")
    data = json.loads(fp.read_text(encoding="utf-8")) if fp.is_file() else {}
    g = data.setdefault(str(guild_id), {"enabled": True, "rules": {}})
    g.setdefault("rules", {})[trig] = {"reply": reply.strip(), "mode": m}
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return f"Đã lưu luật '{trig}' ({m}) cho guild {guild_id} vào {fp.relative_to(BOT_ROOT)}."


@mcp.tool()
def delete_autoresponder_rule(guild_id: str, trigger: str) -> str:
    """Xóa một luật AutoResponder của guild."""
    trig = trigger.strip().lower()
    fp = _find_json_file("autoresponder.json")
    if not fp.is_file():
        return "Không tìm thấy autoresponder.json."
    data = json.loads(fp.read_text(encoding="utf-8"))
    rules = (data.get(str(guild_id)) or {}).get("rules") or {}
    if trig not in rules:
        return f"Không tìm thấy từ khóa '{trig}' trong guild {guild_id}."
    rules.pop(trig, None)
    fp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return f"Đã xóa luật '{trig}' của guild {guild_id}."


@mcp.tool()
def run_safe_command(cmd: str) -> str:
    """Chạy lệnh kiểm tra nhanh trong thư mục bot (timeout 15s, chặn lệnh phá hoại)."""
    blocked = ("rm -rf /", "mkfs", "dd if=", ":(){", "shutdown", "reboot")
    low = cmd.lower()
    if any(b in low for b in blocked):
        return "Lệnh bị chặn vì lý do an toàn."
    try:
        res = subprocess.run(
            cmd,
            shell=True,
            cwd=str(BOT_ROOT),
            capture_output=True,
            text=True,
            timeout=15,
        )
        out = (res.stdout + res.stderr).strip()
        return f"[exit {res.returncode}]\n{out[:4000]}" if out else f"[exit {res.returncode}] (không có output)"
    except subprocess.TimeoutExpired:
        return "Lệnh quá 15 giây (timeout)."
    except Exception as e:
        return f"Lỗi: {e}"


def _read_dash_token() -> str:
    """Đọc token nội bộ của Dashboard (KHÔNG trả về cho AI)."""
    env_tok = os.getenv("BOT_DASH_TOKEN", "").strip()
    if env_tok:
        return env_tok
    for fp in (BOT_ROOT / "json" / "dashboard_config.json", BOT_ROOT / "dashboard_config.json"):
        if fp.is_file():
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
                tok = str(data.get("token", "")).strip()
                if tok:
                    return tok
            except Exception:
                continue
    return ""


@mcp.tool()
def reload_cog(cog: str) -> str:
    """Reload một cog trên bot Discord (ví dụ 'autoresponder', 'welcome', 'cogs.ticket', hoặc 'all') qua API nội bộ cổng 8081."""
    name = cog.strip()
    if not name:
        return "Thiếu tên cog (ví dụ: 'autoresponder' hoặc 'all')."
    token = _read_dash_token()
    if not token:
        return "Không tìm thấy token nội bộ trong json/dashboard_config.json (hoặc BOT_DASH_TOKEN)."
    payload = json.dumps({"cog": name}).encode("utf-8")
    req = urllib.request.Request(
        "http://127.0.0.1:8081/dash/api/reload",
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Dash-Token": token,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        return f"Lỗi reload (HTTP {e.code}): {raw[:500]}"
    except Exception as e:
        return f"Không gọi được Dashboard 8081: {e}"
    if not body.get("ok"):
        return f"Reload thất bại: {body.get('error', body)}"
    if name.lower() == "all":
        ok_n = len(body.get("reloaded", []))
        fail = body.get("failed", [])
        msg = f"Đã reload {ok_n} cog."
        if fail:
            msg += " Lỗi: " + "; ".join(fail[:10])
        return msg
    return f"Đã reload/nạp thành công: {body.get('extension', name)}"


if __name__ == "__main__":
    print(f"[Quán Trà Workspace] BOT_ROOT={BOT_ROOT}")
    print(f"[Quán Trà Workspace] Đang chạy tại http://{MCP_HOST}:{MCP_PORT}/mcp")
    mcp.run(transport="streamable-http", host=MCP_HOST, port=MCP_PORT)