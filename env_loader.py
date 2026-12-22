import os


def load_env(path: str = ".env", override: bool = False) -> int:
    """Nạp biến môi trường từ file .env (không cần cài python-dotenv). Trả về số biến đã nạp."""
    if not os.path.exists(path):
        return 0
    count = 0
    try:
        with open(path, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                if line.startswith("export "):
                    line = line[7:].strip()
                key, val = line.split("=", 1)
                key = key.strip()
                val = val.strip()
                if len(val) >= 2 and ((val[0] == val[-1] == '"') or (val[0] == val[-1] == "'")):
                    val = val[1:-1]
                if key and (override or key not in os.environ):
                    os.environ[key] = val
                    count += 1
    except Exception as e:
        print(f"[env] loi doc {path}: {e}")
    return count


def set_env_var(key: str, value: str, path: str = ".env") -> None:
    """Cập nhật hoặc thêm mới 1 biến vào file .env và os.environ."""
    key = key.strip()
    lines: list[str] = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()

    safe_val = value.replace('"', '\\"')
    new_line = f'{key}="{safe_val}"'
    replaced = False
    out_lines: list[str] = []
    for raw in lines:
        stripped = raw.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k = stripped.split("=", 1)[0].strip()
            if k.startswith("export "):
                k = k[7:].strip()
            if k == key:
                out_lines.append(new_line)
                replaced = True
                continue
        out_lines.append(raw)

    if not replaced:
        out_lines.append(new_line)

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out_lines) + "\n")

    os.environ[key] = value
