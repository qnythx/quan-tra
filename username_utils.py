"""Hàm hỗ trợ cho cogs/username.py (không phụ thuộc discord nên dễ test)."""
import itertools
import json
import os
import random
import re
import string
import time

CHARS = string.ascii_lowercase + string.digits + "_."
LETTERS = string.ascii_lowercase  # bộ ký tự "chỉ chữ" (không số, không _ .)
SEMI = string.ascii_lowercase + string.digits  # "semi": chữ+số, không có _ .
VALID_RE = re.compile(r"^[a-z0-9_.]{2,32}$")
PATTERN_RE = re.compile(r"^[a-z0-9_.?]{2,32}$")

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "json", "username_data.json")


def is_valid_name(name: str) -> bool:
    return bool(VALID_RE.match(name)) and ".." not in name


def parse_names(text: str, limit: int | None = None) -> list[str]:
    """Tách danh sách tên từ văn bản (cách nhau bởi dòng/dấu cách/dấu phẩy), bỏ trùng."""
    seen: dict[str, None] = {}
    for tok in re.split(r"[\s,;]+", text.lower()):
        tok = tok.strip()
        if tok and tok not in seen:
            seen[tok] = None
    names = list(seen)
    return names[:limit] if limit else names


def random_names(count: int, length: int = 4, charset: str = CHARS):
    """Sinh `count` tên ngẫu nhiên hợp lệ, không trùng, lấy ký tự từ `charset`."""
    seen: set[str] = set()
    while len(seen) < count:
        n = "".join(random.choices(charset, k=length))
        if n in seen or not is_valid_name(n):
            continue
        seen.add(n)
        yield n


def expand_pattern(pattern: str, limit: int = 2000) -> list[str]:
    """Mở rộng mẫu có dấu `?` (đại diện 1 ký tự bất kỳ). VD: `a??b`.
    Trả về tối đa `limit` tên hợp lệ, đã xáo trộn."""
    pattern = pattern.lower()
    if not PATTERN_RE.match(pattern):
        raise ValueError("pattern không hợp lệ")

    slots = [i for i, c in enumerate(pattern) if c == "?"]
    if not slots:
        return [pattern] if is_valid_name(pattern) else []

    def build(combo) -> str:
        chars = list(pattern)
        for i, c in zip(slots, combo):
            chars[i] = c
        return "".join(chars)

    total = len(CHARS) ** len(slots)
    if total <= limit * 4:
        names = [build(c) for c in itertools.product(CHARS, repeat=len(slots))]
        names = [n for n in names if is_valid_name(n)]
        random.shuffle(names)
        return names[:limit]

    names: set[str] = set()
    attempts = 0
    while len(names) < limit and attempts < limit * 20:
        attempts += 1
        n = build(random.choices(CHARS, k=len(slots)))
        if is_valid_name(n):
            names.add(n)
    return list(names)


class NameCache:
    """Nhớ kết quả đã check để không gọi Discord lại, và lưu danh sách tên trống đã tìm được."""

    TAKEN_TTL = 7 * 86400  # tên đã có người dùng: nhớ 7 ngày
    FREE_TTL = 600         # tên trống: chỉ nhớ 10 phút (có thể bị người khác lấy mất)
    SAVE_EVERY = 20

    def __init__(self, path: str = DATA_FILE):
        self.path = path
        self.cache: dict[str, tuple[bool, float]] = {}
        self.found: dict[str, float] = {}
        self.checked = 0
        self._dirty = 0
        self.load()

    def _ttl(self, free: bool) -> int:
        return self.FREE_TTL if free else self.TAKEN_TTL

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        now = time.time()
        for name, entry in (data.get("cache") or {}).items():
            try:
                free, ts = bool(entry[0]), float(entry[1])
            except (TypeError, ValueError, IndexError):
                continue
            if now - ts < self._ttl(free):
                self.cache[name] = (free, ts)
        for name, ts in (data.get("found") or {}).items():
            try:
                self.found[name] = float(ts)
            except (TypeError, ValueError):
                continue
        try:
            self.checked = int(data.get("checked", 0))
        except (TypeError, ValueError):
            self.checked = 0

    def save(self):
        data = {
            "cache": {n: [free, ts] for n, (free, ts) in self.cache.items()},
            "found": self.found,
            "checked": self.checked,
        }
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, self.path)
            self._dirty = 0
        except OSError as e:
            print(f"[username] không lưu được dữ liệu: {e}")

    def lookup(self, name: str):
        """True/False nếu còn trong cache, None nếu chưa có hoặc đã hết hạn."""
        entry = self.cache.get(name)
        if not entry:
            return None
        free, ts = entry
        if time.time() - ts < self._ttl(free):
            return free
        del self.cache[name]
        return None

    def store(self, name: str, free: bool):
        now = time.time()
        self.cache[name] = (free, now)
        self.checked += 1
        if free:
            self.found[name] = now
        else:
            self.found.pop(name, None)
        self._dirty += 1
        if self._dirty >= self.SAVE_EVERY:
            self.save()

    def clear_cache(self):
        self.cache.clear()
        self.save()


async def setup(bot):
    """Không làm gì. Để file này nằm trong cogs/ mà main.py nạp nhầm cũng không báo lỗi."""
    return None
