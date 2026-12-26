"""Cài đặt riêng cho từng server và ngôn ngữ riêng cho từng người dùng.
Không phụ thuộc discord nên dễ test độc lập."""
import json
import os

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "json", "guild_settings.json")

DEFAULT_PREFIX = "t!"
DEFAULT_LANGUAGE = "vi"
VALID_LANGUAGES = {"vi": "Tiếng Việt (vi-vn)", "en": "English (en)"}

MIN_PREFIX_LEN = 1
MAX_PREFIX_LEN = 5


def normalize_language(lang: str) -> str | None:
    k = (lang or "").strip().lower()
    if k in ("vi", "vi-vn", "vn", "vietnamese", "tieng viet"):
        return "vi"
    if k in ("en", "en-us", "en-gb", "english", "tieng anh"):
        return "en"
    return None


def is_valid_prefix(prefix: str) -> bool:
    return bool(prefix) and MIN_PREFIX_LEN <= len(prefix) <= MAX_PREFIX_LEN and " " not in prefix


class GuildSettings:
    def __init__(self, path: str = DATA_FILE):
        self.path = path
        self.data: dict[int, dict] = {}
        self.user_languages: dict[int, str] = {}
        self.load()

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            self.user_languages = {
                int(k): v for k, v in raw.get("_user_languages", {}).items()
            }
            self.data = {
                int(k): v for k, v in raw.items() if k != "_user_languages"
            }
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            self.data = {}
            self.user_languages = {}

    def save(self):
        try:
            payload = {str(k): v for k, v in self.data.items()}
            if self.user_languages:
                payload["_user_languages"] = {str(k): v for k, v in self.user_languages.items()}
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
        except OSError as e:
            print(f"[guild_settings] không lưu được cấu hình: {e}")

    def get_prefixes(self, guild_id: "int | None") -> list[str]:
        if guild_id is None:
            return [DEFAULT_PREFIX]
        g = self.data.get(guild_id, {})
        plist = g.get("prefixes")
        if isinstance(plist, list) and plist:
            return sorted({str(p) for p in plist if p}, key=len, reverse=True)
        single = g.get("prefix", DEFAULT_PREFIX)
        return [single]

    def get_prefix(self, guild_id: "int | None") -> str:
        return self.get_prefixes(guild_id)[0]

    def set_prefix(self, guild_id: int, prefix: str):
        g = self.data.setdefault(guild_id, {})
        g["prefix"] = prefix
        g["prefixes"] = [prefix]
        self.save()

    def add_prefix(self, guild_id: int, prefix: str) -> list[str]:
        g = self.data.setdefault(guild_id, {})
        plist = list(self.get_prefixes(guild_id))
        if prefix not in plist:
            plist.append(prefix)
        g["prefixes"] = plist
        g["prefix"] = plist[0]
        self.save()
        return self.get_prefixes(guild_id)

    def remove_prefix(self, guild_id: int, prefix: str) -> tuple[bool, list[str]]:
        plist = list(self.get_prefixes(guild_id))
        if prefix not in plist or len(plist) <= 1:
            return False, plist
        plist.remove(prefix)
        g = self.data.setdefault(guild_id, {})
        g["prefixes"] = plist
        g["prefix"] = plist[0]
        self.save()
        return True, self.get_prefixes(guild_id)

    def get_language(self, guild_id: "int | None") -> str:
        if guild_id is None:
            return DEFAULT_LANGUAGE
        return self.data.get(guild_id, {}).get("language", DEFAULT_LANGUAGE)

    def set_language(self, guild_id: int, lang: str):
        self.data.setdefault(guild_id, {})["language"] = lang
        self.save()

    def get_user_language(self, user_id: "int | None", guild_id: "int | None" = None) -> str:
        if user_id is not None and user_id in self.user_languages:
            return self.user_languages[user_id]
        return self.get_language(guild_id)

    def set_user_language(self, user_id: int, lang: str):
        self.user_languages[user_id] = lang
        self.save()

    def reset(self, guild_id: int) -> bool:
        """Xóa toàn bộ cài đặt tùy chỉnh của 1 server, trả về True nếu có gì để xóa."""
        if guild_id in self.data:
            del self.data[guild_id]
            self.save()
            return True
        return False
