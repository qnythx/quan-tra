import asyncio
import email
import html
import io
import imaplib
import json
import os
import re
import smtplib
from email.header import decode_header
from email.message import EmailMessage, Message
from email.utils import parseaddr, parsedate_to_datetime
from typing import Optional

import discord
from discord.ext import commands, tasks


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ENV_PATH = ".env"
INBOX_CONFIG_FILE = "json/mail_inbox_config.json"
ACCOUNTS_FILE = "json/mail_accounts.json"
REPLY_CACHE_FILE = "json/mail_reply_cache.json"

CATEGORY_META = {
    "primary": ("📩 Chính (Primary)", discord.Color.green()),
    "social": ("👥 Mạng xã hội (Social)", discord.Color.blue()),
    "updates": ("🔔 Thông báo / OTP (Updates)", discord.Color.gold()),
    "promo": ("🏷️ Quảng cáo (Promotions)", discord.Color.purple()),
    "trash": ("🗑️ Rác / Spam (Trash)", discord.Color.red()),
}

AUTO_CHANNEL_SPECS = [
    ("panel", "mail-panel"),
    ("primary", "mail-chính"),
    ("social", "mail-social"),
    ("updates", "mail-thông-báo"),
    ("promo", "mail-quảng-cáo"),
    ("trash", "mail-rác"),
]

SOCIAL_DOMAINS = (
    "facebookmail.com", "facebook.com", "instagram.com", "tiktok.com",
    "youtube.com", "discord.com", "discordapp.com", "twitter.com", "x.com",
    "reddit.com", "redditmail.com", "linkedin.com", "threads.net", "twitch.tv",
    "pinterest.com", "snapchat.com", "zalo.me",
)

UPDATES_KEYWORDS = (
    "otp", "verify", "verification", "xác minh", "mã xác nhận", "security alert",
    "cảnh báo bảo mật", "đăng nhập", "password", "mật khẩu", "invoice", "hóa đơn",
    "receipt", "biên lai", "github", "gitlab", "google account", "order", "đơn hàng",
)

PROMO_KEYWORDS = (
    "sale", "giảm giá", "khuyến mãi", "voucher", "mã giảm", "coupon", "ưu đãi",
    "flash sale", "deal", "special offer", "limited time", "black friday", "promo",
)

TRASH_KEYWORDS = (
    "you won", "trúng thưởng", "claim your prize", "casino", "betting", "crypto giveaway",
    "free money", "viagra", "lottery", "xổ số", "vay tiền nhanh", "lãi suất 0%",
)


def _get_env_account() -> Optional[dict]:
    email_addr = (os.getenv("SMTP_EMAIL") or "").strip()
    password = (os.getenv("SMTP_PASSWORD") or "").replace(" ", "").strip()
    if not email_addr or not password:
        return None
    smtp_host = (os.getenv("SMTP_HOST") or "smtp.gmail.com").strip() or "smtp.gmail.com"
    imap_host = (os.getenv("IMAP_HOST") or "imap.gmail.com").strip() or "imap.gmail.com"
    try:
        smtp_port = int((os.getenv("SMTP_PORT") or "465").strip())
    except ValueError:
        smtp_port = 465
    try:
        imap_port = int((os.getenv("IMAP_PORT") or "993").strip())
    except ValueError:
        imap_port = 993
    return {
        "email": email_addr,
        "password": password,
        "smtp_host": smtp_host,
        "smtp_port": smtp_port,
        "imap_host": imap_host,
        "imap_port": imap_port,
        "last_inbox_uid": 0,
        "last_spam_uid": 0,
    }


def _load_accounts_data() -> dict:
    data = {"default_email": None, "signature": "", "accounts": []}
    if os.path.exists(ACCOUNTS_FILE):
        try:
            with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                data["default_email"] = raw.get("default_email")
                data["signature"] = raw.get("signature") or ""
                if isinstance(raw.get("accounts"), list):
                    data["accounts"] = raw["accounts"]
        except Exception:
            pass

    # Tự động đồng bộ tài khoản từ .env nếu chưa có trong mail_accounts.json
    env_acc = _get_env_account()
    if env_acc:
        existing_emails = {a.get("email", "").lower() for a in data["accounts"]}
        if env_acc["email"].lower() not in existing_emails:
            data["accounts"].insert(0, env_acc)
            if not data["default_email"]:
                data["default_email"] = env_acc["email"]
            _save_accounts_data(data)

    if data["accounts"] and not data["default_email"]:
        data["default_email"] = data["accounts"][0]["email"]
    return data


def _save_accounts_data(data: dict) -> None:
    with open(ACCOUNTS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def _get_signature() -> str:
    return (_load_accounts_data().get("signature") or "").strip()


def _set_signature(sig: str) -> None:
    data = _load_accounts_data()
    data["signature"] = sig.strip()
    _save_accounts_data(data)


def _append_signature(body: str) -> str:
    sig = _get_signature()
    clean_body = body.rstrip()
    if not sig:
        return clean_body
    return f"{clean_body}\n\n{sig}" if clean_body else sig


def _upsert_account(email_addr: str, password: str, smtp_host: str = "smtp.gmail.com", smtp_port: int = 465) -> dict:
    data = _load_accounts_data()
    clean_email = email_addr.strip()
    clean_pw = password.replace(" ", "").strip()
    imap_host = "imap.gmail.com" if "gmail" in smtp_host else smtp_host.replace("smtp.", "imap.", 1)

    for acc in data["accounts"]:
        if acc.get("email", "").lower() == clean_email.lower():
            acc["password"] = clean_pw
            acc["smtp_host"] = smtp_host
            acc["smtp_port"] = smtp_port
            acc["imap_host"] = imap_host
            acc["imap_port"] = 993
            if not data.get("default_email"):
                data["default_email"] = clean_email
            _save_accounts_data(data)
            return acc

    new_acc = {
        "email": clean_email,
        "password": clean_pw,
        "smtp_host": smtp_host,
        "smtp_port": smtp_port,
        "imap_host": imap_host,
        "imap_port": 993,
        "last_inbox_uid": 0,
        "last_spam_uid": 0,
    }
    data["accounts"].append(new_acc)
    if not data.get("default_email"):
        data["default_email"] = clean_email
    _save_accounts_data(data)
    return new_acc


def _remove_account(email_addr: str) -> bool:
    data = _load_accounts_data()
    before = len(data["accounts"])
    data["accounts"] = [a for a in data["accounts"] if a.get("email", "").lower() != email_addr.lower()]
    if len(data["accounts"]) == before:
        return False
    if (data.get("default_email") or "").lower() == email_addr.lower():
        data["default_email"] = data["accounts"][0]["email"] if data["accounts"] else None
    _save_accounts_data(data)
    return True


def _get_account(email_addr: Optional[str] = None) -> Optional[dict]:
    data = _load_accounts_data()
    accounts = data.get("accounts") or []
    if not accounts:
        return None
    target = (email_addr or data.get("default_email") or "").lower()
    for acc in accounts:
        if acc.get("email", "").lower() == target:
            return acc
    return accounts[0]


def _load_inbox_config() -> dict:
    default = {
        "enabled": False,
        "default_channel_id": None,
        "routes": {},
    }
    if not os.path.exists(INBOX_CONFIG_FILE):
        return default
    try:
        with open(INBOX_CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            default.update(data)
    except Exception:
        pass
    return default


def _save_inbox_config(cfg: dict) -> None:
    with open(INBOX_CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def _save_reply_cache(discord_msg_id: int, meta: dict) -> None:
    cache: dict = {}
    if os.path.exists(REPLY_CACHE_FILE):
        try:
            with open(REPLY_CACHE_FILE, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                cache = raw
        except Exception:
            pass
    cache[str(discord_msg_id)] = meta
    if len(cache) > 500:
        keys = list(cache.keys())[-500:]
        cache = {k: cache[k] for k in keys}
    try:
        with open(REPLY_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def _get_reply_cache(discord_msg_id: int) -> Optional[dict]:
    if not os.path.exists(REPLY_CACHE_FILE):
        return None
    try:
        with open(REPLY_CACHE_FILE, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            return raw.get(str(discord_msg_id))
    except Exception:
        pass
    return None


def _decode_mime_words(raw: Optional[str]) -> str:
    if not raw:
        return ""
    parts = []
    for chunk, charset in decode_header(raw):
        if isinstance(chunk, bytes):
            try:
                parts.append(chunk.decode(charset or "utf-8", errors="replace"))
            except Exception:
                parts.append(chunk.decode("utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return "".join(parts).strip()


def _strip_html(raw_html: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", raw_html)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(p|div|li|tr|h[1-6])>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _extract_body_and_attachments(msg: Message) -> tuple[str, list[tuple[str, int]]]:
    plain_parts: list[str] = []
    html_parts: list[str] = []
    attachments: list[tuple[str, int]] = []

    if msg.is_multipart():
        for part in msg.walk():
            disp = str(part.get("Content-Disposition") or "").lower()
            ctype = (part.get_content_type() or "").lower()
            filename = _decode_mime_words(part.get_filename())
            payload = part.get_payload(decode=True)
            if filename or "attachment" in disp:
                attachments.append((filename or "file", len(payload) if payload else 0))
                continue
            if payload is None:
                continue
            charset = part.get_content_charset() or "utf-8"
            try:
                text = payload.decode(charset, errors="replace")
            except Exception:
                text = payload.decode("utf-8", errors="replace")
            if ctype == "text/plain":
                plain_parts.append(text.strip())
            elif ctype == "text/html":
                html_parts.append(text.strip())
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            try:
                text = payload.decode(charset, errors="replace")
            except Exception:
                text = payload.decode("utf-8", errors="replace")
            if (msg.get_content_type() or "").lower() == "text/html":
                html_parts.append(text.strip())
            else:
                plain_parts.append(text.strip())

    body = "\n".join(p for p in plain_parts if p).strip()
    if not body and html_parts:
        body = _strip_html("\n".join(html_parts))
    return body, attachments


def _classify_email(
    folder: str,
    gm_labels: str,
    from_addr: str,
    subject: str,
    body: str,
    has_unsubscribe: bool,
) -> str:
    fl = folder.lower()
    lbl = gm_labels.lower()
    if "spam" in fl or "trash" in fl or "\\spam" in lbl or "\\trash" in lbl:
        return "trash"

    haystack = f"{subject}\n{body[:800]}".lower()
    if any(k in haystack for k in TRASH_KEYWORDS):
        return "trash"

    if "social" in lbl or any(dom in from_addr.lower() for dom in SOCIAL_DOMAINS):
        return "social"

    if "updates" in lbl or any(k in haystack for k in UPDATES_KEYWORDS):
        return "updates"

    if "promotions" in lbl or (has_unsubscribe and any(k in haystack for k in PROMO_KEYWORDS)) or any(k in subject.lower() for k in PROMO_KEYWORDS):
        return "promo"

    if has_unsubscribe:
        return "promo"

    return "primary"


def _fetch_folder_new_emails(
    mail: imaplib.IMAP4_SSL,
    account_email: str,
    folder: str,
    last_uid: int,
    initial_limit: int = 3,
    max_per_poll: int = 10,
) -> tuple[list[dict], int]:
    status, _ = mail.select(f'"{folder}"', readonly=True)
    if status != "OK":
        return [], last_uid

    search_crit = f"UID {last_uid + 1}:*" if last_uid > 0 else "ALL"
    status, data = mail.uid("search", None, search_crit)
    if status != "OK" or not data or not data[0]:
        return [], last_uid

    uids = [int(x) for x in data[0].split() if x.isdigit()]
    if last_uid > 0:
        uids = [u for u in uids if u > last_uid]
    if not uids:
        return [], last_uid

    if last_uid == 0 and len(uids) > initial_limit:
        uids = uids[-initial_limit:]
    elif len(uids) > max_per_poll:
        uids = uids[-max_per_poll:]

    results: list[dict] = []
    newest_uid = last_uid
    for uid in uids:
        newest_uid = max(newest_uid, uid)
        st, msg_data = mail.uid("fetch", str(uid), "(RFC822 X-GM-LABELS)")
        if st != "OK" or not msg_data:
            continue

        raw_bytes = None
        gm_labels = ""
        for item in msg_data:
            if isinstance(item, tuple):
                header_meta = item[0].decode("utf-8", errors="ignore") if isinstance(item[0], bytes) else str(item[0])
                if "X-GM-LABELS" in header_meta:
                    gm_labels = header_meta
                raw_bytes = item[1]
        if not raw_bytes:
            continue

        msg = email.message_from_bytes(raw_bytes)
        from_str = _decode_mime_words(msg.get("From")) or "(Không rõ)"
        to_str = _decode_mime_words(msg.get("To")) or account_email
        subject = _decode_mime_words(msg.get("Subject")) or "(Không có tiêu đề)"
        message_id = (msg.get("Message-ID") or "").strip()
        date_raw = msg.get("Date")
        ts = None
        if date_raw:
            try:
                dt = parsedate_to_datetime(date_raw)
                if dt:
                    ts = int(dt.timestamp())
            except Exception:
                ts = None

        body, attachments = _extract_body_and_attachments(msg)
        has_unsub = bool(msg.get("List-Unsubscribe"))
        category = _classify_email(folder, gm_labels, from_str, subject, body, has_unsub)

        results.append(
            {
                "uid": uid,
                "account_email": account_email,
                "folder": folder,
                "category": category,
                "from": from_str,
                "from_email": parseaddr(from_str)[1],
                "to": to_str,
                "subject": subject,
                "message_id": message_id,
                "timestamp": ts,
                "body": body,
                "attachments": attachments,
            }
        )

    return results, newest_uid


def _poll_account_imap_sync(acc: dict) -> tuple[list[dict], int, int]:
    email_addr = acc["email"]
    password = acc["password"]
    imap_host = acc.get("imap_host") or "imap.gmail.com"
    imap_port = int(acc.get("imap_port") or 993)
    last_inbox_uid = int(acc.get("last_inbox_uid") or 0)
    last_spam_uid = int(acc.get("last_spam_uid") or 0)

    with imaplib.IMAP4_SSL(imap_host, imap_port) as mail:
        mail.login(email_addr, password)
        inbox_items, new_inbox_uid = _fetch_folder_new_emails(mail, email_addr, "INBOX", last_inbox_uid)

        spam_items: list[dict] = []
        new_spam_uid = last_spam_uid
        for spam_folder in ("[Gmail]/Spam", "Spam", "Junk"):
            items, cand_uid = _fetch_folder_new_emails(mail, email_addr, spam_folder, last_spam_uid, initial_limit=1)
            if cand_uid != last_spam_uid or items:
                spam_items = items
                new_spam_uid = cand_uid
                break

    return inbox_items + spam_items, new_inbox_uid, new_spam_uid


def _markdown_to_html(text: str) -> str:
    escaped = html.escape(text)
    escaped = re.sub(
        r"\[([^\]]+)\]\((?:&lt;|<)?((?:https?://|mailto:)[^\s&>\)]+)(?:&gt;|>)?\)",
        r'<a href="\2" style="color:#6d7cff;text-decoration:underline;">\1</a>',
        escaped,
    )
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"__(.+?)__", r"<u>\1</u>", escaped)
    escaped = re.sub(r"(?<!\*)\*([^*\n]+?)\*(?!\*)", r"<em>\1</em>", escaped)
    lines = []
    for ln in escaped.splitlines():
        s = ln.strip()
        if s and (set(s) <= {"─", "-", "—", "_"}) and len(s) >= 4:
            lines.append('<hr style="border:none;border-top:2px solid #b5bac1;margin:6px 0;max-width:260px;">')
        else:
            lines.append(ln)
    body_html = "<br>\n".join(lines)
    return f'<div style="font-family:Arial,sans-serif;font-size:14px;line-height:1.45;">{body_html}</div>'


def _send_email_sync(
    to_email: str,
    subject: str,
    body: str,
    attachments: Optional[list[tuple[str, bytes]]] = None,
    from_account: Optional[str] = None,
    in_reply_to: Optional[str] = None,
) -> str:
    acc = _get_account(from_account)
    if not acc:
        raise ValueError("Chưa có tài khoản Gmail nào. Bấm nút **➕ Thêm Email** trên panel trước.")

    smtp_email = acc["email"]
    smtp_password = acc["password"]
    smtp_host = acc.get("smtp_host") or "smtp.gmail.com"
    smtp_port = int(acc.get("smtp_port") or 465)

    final_body = _append_signature(body)

    msg = EmailMessage()
    msg["From"] = smtp_email
    msg["To"] = to_email
    msg["Subject"] = subject
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    msg.set_content(final_body)
    msg.add_alternative(_markdown_to_html(final_body), subtype="html")

    for filename, data in attachments or []:
        msg.add_attachment(
            data,
            maintype="application",
            subtype="octet-stream",
            filename=filename,
        )

    if smtp_port == 465:
        with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=20) as server:
            server.login(smtp_email, smtp_password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(smtp_email, smtp_password)
            server.send_message(msg)
    return smtp_email


def _test_account_sync(acc: dict) -> str:
    smtp_email = acc["email"]
    smtp_password = acc["password"]
    smtp_host = acc.get("smtp_host") or "smtp.gmail.com"
    smtp_port = int(acc.get("smtp_port") or 465)
    if smtp_port == 465:
        with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=15) as server:
            server.login(smtp_email, smtp_password)
    else:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(smtp_email, smtp_password)
    return f"{smtp_email} ({smtp_host}:{smtp_port})"


def _build_incoming_email_embed(item: dict) -> discord.Embed:
    cat = item["category"]
    cat_label, color = CATEGORY_META.get(cat, ("📩 Email", discord.Color.blurple()))
    body = (item.get("body") or "").strip()
    if len(body) > 3900:
        body = body[:3880] + "\n... *(đã đính kèm file đầy đủ bên dưới)*"
    if not body:
        body = "*(Không có nội dung văn bản)*"

    embed = discord.Embed(
        title=item["subject"][:256],
        description=body,
        color=color,
    )
    embed.set_author(name=cat_label)
    embed.add_field(name="👤 Người gửi", value=item["from"][:1024], inline=False)
    embed.add_field(name="📥 Tài khoản nhận", value=f"`{item['account_email']}`", inline=True)
    embed.add_field(name="📂 Thư mục", value=f"`{item['folder']}`", inline=True)
    if item.get("timestamp"):
        ts = item["timestamp"]
        embed.add_field(name="🕒 Thời gian", value=f"<t:{ts}:F> (<t:{ts}:R>)", inline=False)

    atts = item.get("attachments") or []
    if atts:
        att_lines = [f"• `{name}` ({round(size / 1024, 1)} KB)" for name, size in atts[:8]]
        if len(atts) > 8:
            att_lines.append(f"• ... và {len(atts) - 8} file khác")
        embed.add_field(name=f"📎 Đính kèm ({len(atts)})", value="\n".join(att_lines)[:1024], inline=False)

    embed.set_footer(text=f"Mail: {item['account_email']} | UID: {item['uid']} | Loại: {cat}")
    return embed


def _build_panel_embed(bot: commands.Bot) -> discord.Embed:
    acc_data = _load_accounts_data()
    accounts = acc_data.get("accounts") or []
    default_email = acc_data.get("default_email")
    sig = (acc_data.get("signature") or "").strip()
    cfg = _load_inbox_config()

    if accounts:
        acc_lines = []
        for idx, acc in enumerate(accounts, start=1):
            em = acc["email"]
            tag = " *(mặc định gửi)*" if default_email and em.lower() == default_email.lower() else ""
            acc_lines.append(f"`{idx}.` `{em}`{tag}")
        acc_text = "\n".join(acc_lines)
    else:
        acc_text = "🔴 Chưa có email nào — bấm **➕ Thêm Email** để thêm."

    sig_preview = f"🟢 Đang bật:\n```{sig[:180]}```" if sig else "⚪ Chưa cài (bấm **✍️ Chữ ký** để thêm)"

    ch_id = cfg.get("default_channel_id")
    if cfg.get("enabled") and ch_id:
        inbox_text = f"🟢 Đang bật → <#{ch_id}> (quét tất cả email mỗi 60s)"
    elif ch_id:
        inbox_text = f"🟡 Đang tạm tắt (kênh mặc định: <#{ch_id}>)"
    else:
        inbox_text = "⚪ Chưa đặt kênh nhận (bấm **⚡ Auto Setup Kênh**)"

    routes = cfg.get("routes") or {}
    route_lines = []
    for k, (label, _) in CATEGORY_META.items():
        val = routes.get(k)
        if val == "off":
            route_lines.append(f"• {label}: **Tắt**")
        elif val:
            route_lines.append(f"• {label}: <#{val}>")
    routes_str = "\n".join(route_lines) if route_lines else "Tất cả gửi về kênh nhận mặc định"

    embed = discord.Embed(
        title="📧 Bảng Điều Khiển Multi-Email (Gửi, Nhận & Reply)",
        description=(
            f"**Danh sách Email ({len(accounts)}):**\n{acc_text}\n\n"
            f"**✍️ Chữ ký tự động:** {sig_preview}\n"
            f"**Nhận mail tự động:** {inbox_text}\n"
            f"**Chia kênh theo loại:**\n{routes_str}"
        ),
        color=discord.Color.green() if accounts else discord.Color.orange(),
    )
    if bot.user and bot.user.display_avatar:
        embed.set_thumbnail(url=bot.user.display_avatar.url)
    embed.set_footer(text="Quán Trà Mail Panel • Hỗ trợ nhiều email, chữ ký tự động & nút Reply")
    return embed


def _is_bot_owner_user(bot: Optional[commands.Bot], user_id: int) -> bool:
    if bot is None:
        return False
    if bot.owner_id is not None and user_id == bot.owner_id:
        return True
    if bot.owner_ids is not None and user_id in bot.owner_ids:
        return True
    return False


class SignatureModal(discord.ui.Modal, title="Cài Chữ Ký Email Tự Động"):
    sig_input = discord.ui.TextInput(
        label="Chữ ký (để trống để tắt)",
        style=discord.TextStyle.paragraph,
        placeholder="----\nHL information\nDiscord: ...",
        required=False,
        max_length=1000,
    )

    def __init__(self, current_sig: str = "", panel_message: Optional[discord.Message] = None):
        super().__init__()
        self.panel_message = panel_message
        if current_sig:
            self.sig_input.default = current_sig[:1000]

    async def on_submit(self, interaction: discord.Interaction):
        new_sig = self.sig_input.value.strip()
        _set_signature(new_sig)
        if self.panel_message is not None and isinstance(interaction.client, commands.Bot):
            try:
                await self.panel_message.edit(embed=_build_panel_embed(interaction.client))
            except Exception:
                pass
        if new_sig:
            await interaction.response.send_message(
                f"✅ Đã lưu chữ ký tự động (sẽ tự chèn cuối mỗi email gửi/reply):\n```{new_sig[:500]}```",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message("🔕 Đã tắt chữ ký email tự động.", ephemeral=True)


class MailSetupModal(discord.ui.Modal, title="Thêm / Cập nhật Email (SMTP/IMAP)"):
    smtp_email = discord.ui.TextInput(
        label="Địa chỉ Gmail",
        placeholder="your_email@gmail.com",
        required=True,
        max_length=120,
    )
    smtp_password = discord.ui.TextInput(
        label="App Password (16 ký tự)",
        placeholder="abcdefghijklmnop",
        required=True,
        max_length=64,
    )

    def __init__(self, panel_message: Optional[discord.Message] = None):
        super().__init__()
        self.panel_message = panel_message

    async def on_submit(self, interaction: discord.Interaction):
        email_addr = self.smtp_email.value.strip()
        if not EMAIL_RE.match(email_addr):
            return await interaction.response.send_message("❌ Email không hợp lệ.", ephemeral=True)

        await interaction.response.defer(ephemeral=True)
        try:
            acc = _upsert_account(email_addr, self.smtp_password.value)
            info = await asyncio.to_thread(_test_account_sync, acc)
            if self.panel_message is not None and isinstance(interaction.client, commands.Bot):
                try:
                    await self.panel_message.edit(embed=_build_panel_embed(interaction.client))
                except Exception:
                    pass
            await interaction.followup.send(
                f"✅ Đã lưu & kết nối thành công: `{info}`.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(
                f"⚠️ Đã lưu nhưng kiểm tra đăng nhập lỗi: `{e}`",
                ephemeral=True,
            )


class SendMailModal(discord.ui.Modal, title="Gửi Email Mới"):
    to_email = discord.ui.TextInput(
        label="Email người nhận",
        placeholder="example@gmail.com",
        required=True,
        max_length=120,
    )
    subject = discord.ui.TextInput(
        label="Tiêu đề",
        placeholder="Nhập tiêu đề email...",
        required=True,
        max_length=200,
    )
    body = discord.ui.TextInput(
        label="Nội dung (chữ ký tự động gắn ở cuối)",
        style=discord.TextStyle.paragraph,
        placeholder="Nhập nội dung email...",
        required=True,
        max_length=4000,
    )

    def __init__(self, from_account: Optional[str] = None):
        super().__init__()
        self.from_account = from_account

    async def on_submit(self, interaction: discord.Interaction):
        to_addr = self.to_email.value.strip()
        if not EMAIL_RE.match(to_addr):
            return await interaction.response.send_message("❌ Email người nhận không hợp lệ.", ephemeral=True)

        await interaction.response.defer(ephemeral=True)
        try:
            used_sender = await asyncio.to_thread(
                _send_email_sync,
                to_addr,
                self.subject.value.strip(),
                self.body.value,
                None,
                self.from_account,
                None,
            )
            await interaction.followup.send(
                f"✅ Đã gửi từ `{used_sender}` tới `{to_addr}` — **{self.subject.value.strip()}**.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"❌ Gửi email thất bại: `{e}`", ephemeral=True)


class ReplyMailModal(discord.ui.Modal, title="Trả Lời Email"):
    body = discord.ui.TextInput(
        label="Nội dung trả lời (chữ ký tự động gắn cuối)",
        style=discord.TextStyle.paragraph,
        placeholder="Nhập nội dung phản hồi...",
        required=True,
        max_length=4000,
    )

    def __init__(
        self,
        to_addr: str,
        orig_subject: str,
        from_account: Optional[str],
        in_reply_to: Optional[str] = None,
    ):
        super().__init__()
        self.to_addr = to_addr
        self.orig_subject = orig_subject
        self.from_account = from_account
        self.in_reply_to = in_reply_to

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        subj = self.orig_subject if self.orig_subject.lower().startswith("re:") else f"Re: {self.orig_subject}"
        try:
            used_sender = await asyncio.to_thread(
                _send_email_sync,
                self.to_addr,
                subj,
                self.body.value,
                None,
                self.from_account,
                self.in_reply_to,
            )
            await interaction.followup.send(
                f"✅ Đã reply từ `{used_sender}` tới `{self.to_addr}` (**{subj}**).",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"❌ Trả lời email thất bại: `{e}`", ephemeral=True)


class IncomingMailView(discord.ui.View):
    def __init__(self, bot: Optional[commands.Bot] = None):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="↩️ Trả lời Mail", style=discord.ButtonStyle.primary, custom_id="sendmail:reply_incoming")
    async def reply_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        bot = self.bot or (interaction.client if isinstance(interaction.client, commands.Bot) else None)
        if not _is_bot_owner_user(bot, interaction.user.id):
            return await interaction.response.send_message("❌ Chỉ Owner bot mới dùng được.", ephemeral=True)

        cache = _get_reply_cache(interaction.message.id) if interaction.message else None
        to_addr = cache.get("from_email") if cache else None
        orig_subject = cache.get("subject") if cache else None
        from_acc = cache.get("account_email") if cache else None
        in_reply_to = cache.get("message_id") if cache else None

        if (not to_addr or not orig_subject) and interaction.message and interaction.message.embeds:
            emb = interaction.message.embeds[0]
            orig_subject = orig_subject or emb.title or "(Không có tiêu đề)"
            for fld in emb.fields:
                if "Người gửi" in fld.name and not to_addr:
                    to_addr = parseaddr(fld.value)[1]
                elif "Tài khoản nhận" in fld.name and not from_acc:
                    from_acc = fld.value.strip("` ")

        if not to_addr or not EMAIL_RE.match(to_addr):
            return await interaction.response.send_message("❌ Không tìm thấy địa chỉ email người gửi để trả lời.", ephemeral=True)

        await interaction.response.send_modal(
            ReplyMailModal(
                to_addr=to_addr,
                orig_subject=orig_subject or "(Không có tiêu đề)",
                from_account=from_acc,
                in_reply_to=in_reply_to,
            )
        )


class SelectAccountView(discord.ui.View):
    def __init__(self, action: str, accounts: list[dict], panel_message: Optional[discord.Message]):
        super().__init__(timeout=60)
        self.action = action
        self.panel_message = panel_message

        options = [
            discord.SelectOption(label=acc["email"][:100], value=acc["email"][:100])
            for acc in accounts[:25]
        ]
        placeholder = "Chọn email để gửi mặc định..." if action == "default" else "Chọn email muốn xóa..."
        select = discord.ui.Select(placeholder=placeholder, min_values=1, max_values=1, options=options)
        select.callback = self._on_select
        self.add_item(select)

    async def _on_select(self, interaction: discord.Interaction):
        chosen = interaction.data["values"][0]
        if self.action == "default":
            data = _load_accounts_data()
            data["default_email"] = chosen
            _save_accounts_data(data)
            msg_txt = f"✅ Đã đặt `{chosen}` làm email gửi mặc định."
        else:
            ok = _remove_account(chosen)
            msg_txt = f"🗑️ Đã xóa `{chosen}` khỏi panel." if ok else "❌ Không tìm thấy email này."

        if self.panel_message is not None and isinstance(interaction.client, commands.Bot):
            try:
                await self.panel_message.edit(embed=_build_panel_embed(interaction.client))
            except Exception:
                pass
        await interaction.response.edit_message(content=msg_txt, view=None)


class MailPanelView(discord.ui.View):
    def __init__(self, bot: Optional[commands.Bot] = None):
        super().__init__(timeout=None)
        self.bot = bot

    def _check_owner(self, interaction: discord.Interaction) -> bool:
        bot = self.bot or (interaction.client if isinstance(interaction.client, commands.Bot) else None)
        return _is_bot_owner_user(bot, interaction.user.id)

    @discord.ui.button(label="✉️ Soạn & Gửi Mail", style=discord.ButtonStyle.primary, custom_id="sendmail:compose", row=0)
    async def compose_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self._check_owner(interaction):
            return await interaction.response.send_message("❌ Chỉ Owner bot mới dùng được.", ephemeral=True)
        if not _load_accounts_data().get("accounts"):
            return await interaction.response.send_message(
                "❌ Chưa có email nào. Bấm nút **➕ Thêm Email** trước nhé.",
                ephemeral=True,
            )
        await interaction.response.send_modal(SendMailModal())

    @discord.ui.button(label="➕ Thêm Email", style=discord.ButtonStyle.success, custom_id="sendmail:setup", row=0)
    async def setup_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self._check_owner(interaction):
            return await interaction.response.send_message("❌ Chỉ Owner bot mới dùng được.", ephemeral=True)
        await interaction.response.send_modal(MailSetupModal(panel_message=interaction.message))

    @discord.ui.button(label="🔀 Đổi Mail gửi", style=discord.ButtonStyle.secondary, custom_id="sendmail:switch", row=0)
    async def switch_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self._check_owner(interaction):
            return await interaction.response.send_message("❌ Chỉ Owner bot mới dùng được.", ephemeral=True)
        accounts = _load_accounts_data().get("accounts") or []
        if not accounts:
            return await interaction.response.send_message("❌ Chưa có email nào trong panel.", ephemeral=True)
        await interaction.response.send_message(
            "Chọn email mặc định khi bấm **Soạn & Gửi Mail**:",
            view=SelectAccountView("default", accounts, interaction.message),
            ephemeral=True,
        )

    @discord.ui.button(label="🗑️ Xóa Email", style=discord.ButtonStyle.danger, custom_id="sendmail:remove", row=0)
    async def remove_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self._check_owner(interaction):
            return await interaction.response.send_message("❌ Chỉ Owner bot mới dùng được.", ephemeral=True)
        accounts = _load_accounts_data().get("accounts") or []
        if not accounts:
            return await interaction.response.send_message("❌ Chưa có email nào để xóa.", ephemeral=True)
        await interaction.response.send_message(
            "Chọn email muốn gỡ khỏi panel:",
            view=SelectAccountView("remove", accounts, interaction.message),
            ephemeral=True,
        )

    @discord.ui.button(label="✍️ Chữ ký", style=discord.ButtonStyle.secondary, custom_id="sendmail:signature", row=1)
    async def signature_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self._check_owner(interaction):
            return await interaction.response.send_message("❌ Chỉ Owner bot mới dùng được.", ephemeral=True)
        await interaction.response.send_modal(
            SignatureModal(current_sig=_get_signature(), panel_message=interaction.message)
        )

    @discord.ui.button(label="📥 Quét Mail mới", style=discord.ButtonStyle.secondary, custom_id="sendmail:scan", row=1)
    async def scan_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self._check_owner(interaction):
            return await interaction.response.send_message("❌ Chỉ Owner bot mới dùng được.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        cog = interaction.client.get_cog("SendMailCog") if isinstance(interaction.client, commands.Bot) else None
        if not isinstance(cog, SendMailCog):
            return await interaction.followup.send("❌ Cog chưa sẵn sàng.", ephemeral=True)
        try:
            count = await cog._poll_and_dispatch(force_channel=interaction.channel)
            await interaction.followup.send(f"✅ Đã quét xong tất cả email: **{count}** thư mới.", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ Quét mail lỗi: `{e}`", ephemeral=True)

    @discord.ui.button(label="🔄 Kiểm tra kết nối", style=discord.ButtonStyle.secondary, custom_id="sendmail:check", row=1)
    async def check_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self._check_owner(interaction):
            return await interaction.response.send_message("❌ Chỉ Owner bot mới dùng được.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        accounts = _load_accounts_data().get("accounts") or []
        if not accounts:
            return await interaction.followup.send("❌ Chưa có email nào trong panel.", ephemeral=True)
        lines = []
        for acc in accounts:
            try:
                info = await asyncio.to_thread(_test_account_sync, acc)
                lines.append(f"✅ `{info}`")
            except Exception as e:
                lines.append(f"❌ `{acc['email']}`: `{e}`")
        if interaction.message and isinstance(interaction.client, commands.Bot):
            try:
                await interaction.message.edit(embed=_build_panel_embed(interaction.client))
            except Exception:
                pass
        await interaction.followup.send("\n".join(lines), ephemeral=True)

    @discord.ui.button(label="⚡ Auto Setup Kênh", style=discord.ButtonStyle.secondary, custom_id="sendmail:autosetup", row=1)
    async def autosetup_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self._check_owner(interaction):
            return await interaction.response.send_message("❌ Chỉ Owner bot mới dùng được.", ephemeral=True)
        if not interaction.guild:
            return await interaction.response.send_message("❌ Chỉ dùng được trong server.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        cog = interaction.client.get_cog("SendMailCog") if isinstance(interaction.client, commands.Bot) else None
        if not isinstance(cog, SendMailCog):
            return await interaction.followup.send("❌ Cog chưa sẵn sàng.", ephemeral=True)
        res = await cog._auto_setup_guild(interaction.guild, interaction.user)
        if interaction.message and isinstance(interaction.client, commands.Bot):
            try:
                await interaction.message.edit(embed=_build_panel_embed(interaction.client))
            except Exception:
                pass
        await interaction.followup.send(res, ephemeral=True)


class OpenMailSetupView(discord.ui.View):
    def __init__(self, author_id: int):
        super().__init__(timeout=120)
        self.author_id = author_id

    @discord.ui.button(label="➕ Thêm Gmail & App Password", style=discord.ButtonStyle.success)
    async def open_setup(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.author_id:
            return await interaction.response.send_message("❌ Chỉ Owner bot mới dùng được.", ephemeral=True)
        await interaction.response.send_modal(MailSetupModal())


class OpenMailFormView(discord.ui.View):
    def __init__(self, author_id: int):
        super().__init__(timeout=120)
        self.author_id = author_id

    @discord.ui.button(label="✉️ Mở form gửi Mail", style=discord.ButtonStyle.primary)
    async def open_modal(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.author_id:
            return await interaction.response.send_message("❌ Chỉ Owner bot mới dùng được.", ephemeral=True)
        await interaction.response.send_modal(SendMailModal())


class SendMailCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._poll_lock = asyncio.Lock()
        self.poll_inbox_task.start()

    def cog_unload(self):
        self.poll_inbox_task.cancel()

    def _is_bot_owner(self, user_id: int) -> bool:
        return _is_bot_owner_user(self.bot, user_id)

    async def _auto_setup_guild(self, guild: discord.Guild, author: discord.abc.User) -> str:
        perms = guild.me.guild_permissions
        if not (perms.administrator or perms.manage_channels):
            return "❌ Bot cần quyền **Manage Channels** (hoặc **Administrator**) để tự tạo danh mục & kênh."

        cat_name = "📧 HỘP THƯ BOT"
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, embed_links=True, read_message_history=True),
        }
        author_member = guild.get_member(author.id)
        if author_member:
            overwrites[author_member] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)

        category = discord.utils.find(lambda c: c.name == cat_name, guild.categories)
        created_cat = False
        if category is None:
            category = await guild.create_category(cat_name, overwrites=overwrites, reason="Auto setup Mail Bot")
            created_cat = True

        existing_by_name = {ch.name.casefold(): ch for ch in category.text_channels}
        channels_map: dict[str, discord.TextChannel] = {}
        created_chs = 0
        for key, ch_name in AUTO_CHANNEL_SPECS:
            ch = existing_by_name.get(ch_name.casefold())
            if ch is None:
                ch = await guild.create_text_channel(ch_name, category=category, overwrites=overwrites, reason="Auto setup Mail Bot")
                created_chs += 1
                await asyncio.sleep(0.25)
            channels_map[key] = ch

        cfg = _load_inbox_config()
        cfg["enabled"] = True
        cfg["default_channel_id"] = channels_map["primary"].id
        cfg["routes"] = {
            "primary": channels_map["primary"].id,
            "social": channels_map["social"].id,
            "updates": channels_map["updates"].id,
            "promo": channels_map["promo"].id,
            "trash": channels_map["trash"].id,
        }
        _save_inbox_config(cfg)

        try:
            await channels_map["panel"].send(embed=_build_panel_embed(self.bot), view=MailPanelView(self.bot))
        except Exception:
            pass

        return (
            f"✅ Đã auto setup xong hộp thư riêng tư trong **{cat_name}** "
            f"({'tạo mới danh mục, ' if created_cat else ''}tạo **{created_chs}** kênh mới):\n"
            f"• Bảng điều khiển: {channels_map['panel'].mention}\n"
            f"• Chính: {channels_map['primary'].mention} | Social: {channels_map['social'].mention}\n"
            f"• Thông báo: {channels_map['updates'].mention} | Quảng cáo: {channels_map['promo'].mention} | Rác: {channels_map['trash'].mention}"
        )

    async def _resolve_target_channel(self, cfg: dict, category: str, fallback: Optional[discord.abc.Messageable] = None):
        routes = cfg.get("routes") or {}
        route_val = routes.get(category)
        if route_val == "off":
            return None
        target_id = route_val or cfg.get("default_channel_id")
        if target_id:
            ch = self.bot.get_channel(int(target_id))
            if ch is not None:
                return ch
        return fallback

    async def _poll_and_dispatch(self, force_channel: Optional[discord.abc.Messageable] = None) -> int:
        async with self._poll_lock:
            cfg = _load_inbox_config()
            if force_channel is None and (not cfg.get("enabled") or not cfg.get("default_channel_id")):
                return 0

            acc_data = _load_accounts_data()
            accounts = acc_data.get("accounts") or []
            if not accounts:
                if force_channel is not None:
                    raise ValueError("Chưa cấu hình email nào. Bấm **➕ Thêm Email** trên panel trước.")
                return 0

            sent_count = 0
            changed = False
            for acc in accounts:
                try:
                    items, new_inbox_uid, new_spam_uid = await asyncio.to_thread(_poll_account_imap_sync, acc)
                except Exception:
                    continue

                for item in items:
                    target = await self._resolve_target_channel(cfg, item["category"], fallback=force_channel)
                    if target is None:
                        continue
                    try:
                        extra_files = []
                        full_body = (item.get("body") or "").strip()
                        if len(full_body) > 3900:
                            extra_files.append(
                                discord.File(
                                    io.BytesIO(full_body.encode("utf-8")),
                                    filename=f"email_{item['uid']}.txt",
                                )
                            )
                        sent_msg = await target.send(
                            embed=_build_incoming_email_embed(item),
                            files=extra_files,
                            view=IncomingMailView(self.bot),
                        )
                        _save_reply_cache(
                            sent_msg.id,
                            {
                                "account_email": item["account_email"],
                                "from_email": item.get("from_email") or "",
                                "subject": item["subject"],
                                "message_id": item.get("message_id") or "",
                            },
                        )
                        sent_count += 1
                        await asyncio.sleep(0.3)
                    except Exception:
                        pass

                if new_inbox_uid != acc.get("last_inbox_uid") or new_spam_uid != acc.get("last_spam_uid"):
                    acc["last_inbox_uid"] = new_inbox_uid
                    acc["last_spam_uid"] = new_spam_uid
                    changed = True

            if changed:
                _save_accounts_data(acc_data)

            return sent_count

    @tasks.loop(seconds=60)
    async def poll_inbox_task(self):
        try:
            await self._poll_and_dispatch()
        except Exception:
            pass

    @poll_inbox_task.before_loop
    async def before_poll_inbox(self):
        await self.bot.wait_until_ready()

    async def cog_check(self, ctx: commands.Context) -> bool:
        return ctx.author.id == 1278867909229285448 or await ctx.bot.is_owner(ctx.author)

    @commands.command(name="mailsig", aliases=["signature", "chuky"])
    async def mailsig(self, ctx, *, sig: Optional[str] = None):
        """(Owner bot) Cài chữ ký tự động chèn cuối mỗi email. Dùng: t!mailsig [nội_dung | off]"""
        if not self._is_bot_owner(ctx.author.id):
            return
        if sig is None:
            cur = _get_signature()
            return await ctx.send(
                f"✍️ Chữ ký hiện tại:\n```{cur}```" if cur else "⚪ Chưa cài chữ ký. Dùng `t!mailsig <nội_dung>` hoặc bấm **✍️ Chữ ký** trên `t!mailpanel`."
            )
        if sig.strip().lower() in ("off", "none", "clear", "xoa"):
            _set_signature("")
            return await ctx.send("🔕 Đã tắt chữ ký email tự động.")
        _set_signature(sig)
        await ctx.send(f"✅ Đã lưu chữ ký email tự động:\n```{sig.strip()[:1000]}```")

    @commands.command(name="mailauto", aliases=["automail", "setupmail"])
    @commands.guild_only()
    async def mailauto(self, ctx):
        """(Owner bot) Tự động tạo danh mục riêng tư, 6 kênh mail (panel + 5 loại) và bật nhận mail"""
        if not self._is_bot_owner(ctx.author.id):
            return
        msg = await ctx.send("⏳ Đang tự động tạo danh mục và các kênh Mail riêng tư...")
        res = await self._auto_setup_guild(ctx.guild, ctx.author)
        await msg.edit(content=res)

    @commands.command(name="mailpanel", aliases=["panelmail", "emailpanel"])
    async def mailpanel(self, ctx):
        """(Owner bot) Gửi bảng điều khiển multi-email cố định"""
        if not self._is_bot_owner(ctx.author.id):
            return
        await ctx.send(embed=_build_panel_embed(self.bot), view=MailPanelView(self.bot))

    @commands.command(name="mailinbox", aliases=["setinbox", "inboxchannel"])
    async def mailinbox(self, ctx, target: Optional[str] = None):
        """(Owner bot) Đặt kênh nhận báo cáo email tự động. Dùng: t!mailinbox [#kênh | off | on]"""
        if not self._is_bot_owner(ctx.author.id):
            return
        cfg = _load_inbox_config()

        if target and target.strip().lower() == "off":
            cfg["enabled"] = False
            _save_inbox_config(cfg)
            return await ctx.send("🛑 Đã tắt tự động nhận & báo cáo email.")

        if target and target.strip().lower() == "on":
            if not cfg.get("default_channel_id"):
                cfg["default_channel_id"] = ctx.channel.id
            cfg["enabled"] = True
            _save_inbox_config(cfg)
            return await ctx.send(f"🟢 Đã bật báo cáo email vào <#{cfg['default_channel_id']}>.")

        channel = ctx.message.channel_mentions[0] if ctx.message.channel_mentions else ctx.channel
        cfg["default_channel_id"] = channel.id
        cfg["enabled"] = True
        _save_inbox_config(cfg)
        await ctx.send(
            f"✅ Đã bật báo cáo email tự động vào {channel.mention} (quét mỗi 60 giây)."
        )

    @commands.command(name="mailroute", aliases=["routeemail"])
    async def mailroute(self, ctx, category: str, target: Optional[str] = None):
        """(Owner bot) Chia kênh riêng cho từng loại email: primary, social, updates, promo, trash"""
        if not self._is_bot_owner(ctx.author.id):
            return
        cat = category.strip().lower()
        if cat not in CATEGORY_META:
            return await ctx.send("❌ Loại hợp lệ: `primary`, `social`, `updates`, `promo`, `trash`.")

        cfg = _load_inbox_config()
        routes = cfg.setdefault("routes", {})

        if target and target.strip().lower() == "off":
            routes[cat] = "off"
            _save_inbox_config(cfg)
            return await ctx.send(f"🔕 Đã tắt báo cáo loại **{CATEGORY_META[cat][0]}**.")

        if target and target.strip().lower() in ("default", "reset"):
            routes.pop(cat, None)
            _save_inbox_config(cfg)
            return await ctx.send(f"↩️ Loại **{CATEGORY_META[cat][0]}** sẽ gửi về kênh mặc định.")

        channel = ctx.message.channel_mentions[0] if ctx.message.channel_mentions else ctx.channel
        routes[cat] = channel.id
        _save_inbox_config(cfg)
        await ctx.send(f"✅ Loại **{CATEGORY_META[cat][0]}** sẽ được gửi vào {channel.mention}.")

    @commands.command(name="mailscan", aliases=["scanmail", "fetchmail"])
    async def mailscan(self, ctx):
        """(Owner bot) Quét email mới ngay lập tức trên tất cả tài khoản"""
        if not self._is_bot_owner(ctx.author.id):
            return
        msg = await ctx.send("⏳ Đang kiểm tra tất cả hộp thư...")
        try:
            count = await self._poll_and_dispatch(force_channel=ctx.channel)
            await msg.edit(content=f"✅ Đã quét xong: **{count}** email mới.")
        except Exception as e:
            await msg.edit(content=f"❌ Lỗi quét email: `{e}`")

    @commands.command(name="mailsetup", aliases=["setmail", "smtpsetup"])
    async def mailsetup(self, ctx):
        """(Owner bot) Thêm hoặc cập nhật Gmail & App Password ngay trên Discord"""
        if not self._is_bot_owner(ctx.author.id):
            return
        await ctx.send(
            "Bấm nút bên dưới để thêm **Gmail** và **App Password** vào bảng điều khiển:",
            view=OpenMailSetupView(ctx.author.id),
        )

    @commands.command(name="sendmail", aliases=["mail", "email"])
    async def sendmail(self, ctx, to_email: Optional[str] = None, *, content: Optional[str] = None):
        """(Owner bot) Gửi email. Dùng: t!sendmail [email] [tiêu đề | nội dung]"""
        if not self._is_bot_owner(ctx.author.id):
            return

        if not _load_accounts_data().get("accounts"):
            return await ctx.send(
                "❌ Chưa có tài khoản Gmail nào. Bấm nút bên dưới để thêm:",
                view=OpenMailSetupView(ctx.author.id),
            )

        if not to_email:
            return await ctx.send(
                "Bấm nút bên dưới để nhập email, hoặc gõ `t!mailpanel` để mở bảng điều khiển:",
                view=OpenMailFormView(ctx.author.id),
            )

        to_addr = to_email.strip()
        if not EMAIL_RE.match(to_addr):
            return await ctx.send("❌ Email người nhận không hợp lệ.")

        if not content:
            return await ctx.send("❌ Thiếu nội dung. Dùng: `t!sendmail email@gmail.com Tiêu đề | Nội dung`")

        if "|" in content:
            subject, body = content.split("|", 1)
            subject = subject.strip() or "(Không có tiêu đề)"
            body = body.strip()
        else:
            subject = f"Tin nhắn từ {self.bot.user.name}"
            body = content.strip()

        attachments: list[tuple[str, bytes]] = []
        for att in ctx.message.attachments:
            if att.size > 20 * 1024 * 1024:
                return await ctx.send(f"❌ File `{att.filename}` vượt quá 20MB.")
            attachments.append((att.filename, await att.read()))

        msg = await ctx.send(f"⏳ Đang gửi email tới `{to_addr}`...")
        try:
            used_sender = await asyncio.to_thread(_send_email_sync, to_addr, subject, body, attachments)
            att_note = f" (kèm **{len(attachments)}** file)" if attachments else ""
            await msg.edit(content=f"✅ Đã gửi từ `{used_sender}` tới `{to_addr}` — **{subject}**{att_note}.")
        except Exception as e:
            await msg.edit(content=f"❌ Gửi email thất bại: `{e}`")

    @commands.command(name="mailcheck", aliases=["checkmail"])
    async def mailcheck(self, ctx):
        """(Owner bot) Kiểm tra kết nối tất cả tài khoản email đã thêm"""
        if not self._is_bot_owner(ctx.author.id):
            return
        accounts = _load_accounts_data().get("accounts") or []
        if not accounts:
            return await ctx.send("❌ Chưa có email nào được cấu hình.")
        lines = []
        for acc in accounts:
            try:
                info = await asyncio.to_thread(_test_account_sync, acc)
                lines.append(f"✅ `{info}`")
            except Exception as e:
                lines.append(f"❌ `{acc['email']}`: `{e}`")
        await ctx.send("\n".join(lines))


async def setup(bot):
    bot.add_view(MailPanelView(bot))
    bot.add_view(IncomingMailView(bot))
    await bot.add_cog(SendMailCog(bot))
