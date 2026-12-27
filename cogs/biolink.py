"""
Quán Trà Bio Studio v3 — Bio-link cá nhân:
  • Lưu JSON riêng từng user tại: json/bios/<slug>.json
  • Đếm tổng lượt xem (`views`) & mắt xem duy nhất (`unique_views`, hash IP+UA)
  • Hiện thẻ **Discord Presence** trực tiếp (status, custom status, activity) từ bot
  • Logo thương hiệu SVG (Discord, TikTok, Facebook, Spotify, YouTube, GitHub, Instagram, X)
  • Bảng màu gốc Quán Trà: Tea Dark (#131715), Gold (#c7a474), Celadon (#6e9e82)
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import time
from typing import Dict, List, Optional, Tuple

import discord
from discord.ext import commands

BIOS_DIR = os.path.join("json", "bios")
LEGACY_FILE = os.path.join("json", "biolinks.json")
BASE_URL = "https://tailscale-termux.tail34c42f.ts.net"
SLUG_RE = re.compile(r"^[a-z0-9_-]{2,28}$")
RESERVED_SLUGS = {"admin", "api", "auth", "bio", "bio-studio", "setup", "server", "invite", "dashboard", "s", "i", "p", "u"}

COLOR_PRESETS = {
    "celadon": "#6e9e82",
    "tea": "#6e9e82",
    "gold": "#c7a474",
    "rose": "#d9899c",
    "blue": "#6ea0d9",
    "mint": "#76c7a8",
    "white": "#e8eee9",
}

STATUS_META = {
    "online": ("#23a55a", "Trực tuyến"),
    "idle": ("#f0b232", "Chờ"),
    "dnd": ("#f23f43", "Đừng làm phiền"),
    "offline": ("#80848e", "Ngoại tuyến"),
}

BRAND_SVGS = {
    "discord": (
        "Discord",
        "#5865F2",
        '<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">'
        '<path d="M20.3 4.4A19.6 19.6 0 0 0 15.4 3a13.2 13.2 0 0 0-.6 1.3 18.2 18.2 0 0 0-5.6 0A12.6 12.6 0 0 0 8.6 3a19.5 19.5 0 0 0-4.9 1.5C.6 9.1-.2 13.7.2 18.2A19.8 19.8 0 0 0 6.2 21.2a14 14 0 0 0 1.3-2.1 12.7 12.7 0 0 1-2-1c.2-.1.3-.3.5-.4a14 14 0 0 0 12 0c.2.1.3.3.5.4a12.7 12.7 0 0 1-2 1 14 14 0 0 0 1.3 2.1 19.7 19.7 0 0 0 6-3c.5-5.2-.8-9.7-3.5-13.8ZM8 15.4c-1.2 0-2.1-1.1-2.1-2.4s.9-2.4 2.1-2.4 2.1 1.1 2.1 2.4-.9 2.4-2.1 2.4Zm8 0c-1.2 0-2.1-1.1-2.1-2.4s.9-2.4 2.1-2.4 2.1 1.1 2.1 2.4-.9 2.4-2.1 2.4Z"/>'
        "</svg>",
    ),
    "tiktok": (
        "TikTok",
        "#ffffff",
        '<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">'
        '<path d="M19.5 7.2a4.8 4.8 0 0 1-3.4-1.4 4.8 4.8 0 0 1-1.4-3.3h-3.4v13a2.9 2.9 0 1 1-2.9-2.9c.3 0 .6 0 .9.1V9.2a6.4 6.4 0 0 0-.9-.1A6.3 6.3 0 1 0 14.7 15.4V8.8a8.1 8.1 0 0 0 4.8 1.6V7.2Z"/>'
        "</svg>",
    ),
    "facebook": (
        "Facebook",
        "#1877F2",
        '<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">'
        '<path d="M22 12a10 10 0 1 0-11.6 9.9v-7H7.9V12h2.5V9.8c0-2.5 1.5-3.9 3.8-3.9 1.1 0 2.2.2 2.2.2v2.4h-1.2c-1.2 0-1.6.8-1.6 1.6V12h2.8l-.4 2.9h-2.4v7A10 10 0 0 0 22 12Z"/>'
        "</svg>",
    ),
    "spotify": (
        "Spotify",
        "#1DB954",
        '<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">'
        '<path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm4.6 14.4a.75.75 0 0 1-1 .25c-2.8-1.7-6.3-2.1-10.5-1.1a.75.75 0 1 1-.3-1.46c4.5-1 8.4-.6 11.5 1.3a.75.75 0 0 1 .3 1Zm1.2-2.7a.9.9 0 0 1-1.25.3c-3.2-2-8-2.5-11.8-1.4a.9.9 0 0 1-.5-1.7c4.3-1.3 9.7-.7 13.3 1.5.4.3.55.85.25 1.3Zm.1-2.8c-3.8-2.3-10.1-2.5-13.7-1.4a1.05 1.05 0 1 1-.6-2c4.2-1.3 11.1-1 15.5 1.6a1.05 1.05 0 1 1-1.1 1.8Z"/>'
        "</svg>",
    ),
    "youtube": (
        "YouTube",
        "#FF0033",
        '<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">'
        '<path d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.6 12 3.6 12 3.6s-7.5 0-9.4.5A3 3 0 0 0 .5 6.2 31 31 0 0 0 0 12a31 31 0 0 0 .5 5.8 3 3 0 0 0 2.1 2.1c1.9.5 9.4.5 9.4.5s7.5 0 9.4-.5a3 3 0 0 0 2.1-2.1A31 31 0 0 0 24 12a31 31 0 0 0-.5-5.8ZM9.6 15.6V8.4l6.3 3.6-6.3 3.6Z"/>'
        "</svg>",
    ),
    "github": (
        "GitHub",
        "#e6edf3",
        '<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">'
        '<path d="M12 .5a12 12 0 0 0-3.8 23.4c.6.1.8-.3.8-.6v-2.2c-3.3.7-4-1.6-4-1.6-.6-1.4-1.3-1.8-1.3-1.8-1.1-.7.1-.7.1-.7 1.2.1 1.8 1.2 1.8 1.2 1.1 1.8 2.8 1.3 3.5 1 .1-.8.4-1.3.8-1.6-2.7-.3-5.5-1.3-5.5-5.9 0-1.3.5-2.4 1.2-3.2-.1-.3-.5-1.5.1-3.2 0 0 1-.3 3.3 1.2a11.5 11.5 0 0 1 6 0c2.3-1.5 3.3-1.2 3.3-1.2.6 1.7.2 2.9.1 3.2.8.8 1.2 1.9 1.2 3.2 0 4.6-2.8 5.6-5.5 5.9.4.4.8 1.1.8 2.2v3.3c0 .3.2.7.8.6A12 12 0 0 0 12 .5Z"/>'
        "</svg>",
    ),
    "instagram": (
        "Instagram",
        "#E4405F",
        '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
        '<rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r="1" fill="currentColor" stroke="none"/>'
        "</svg>",
    ),
    "x": (
        "X",
        "#e6e6e6",
        '<svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor">'
        '<path d="M18.9 2H22l-6.8 7.8L23 22h-6.2l-4.9-6.4L6.3 22H3.2l7.3-8.4L1 2h6.4l4.4 5.8L18.9 2Zm-1.1 18h1.7L6.3 3.9H4.5L17.8 20Z"/>'
        "</svg>",
    ),
    "link": (
        "Link",
        "#c7a474",
        '<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>'
        "</svg>",
    ),
}


def _slug_path(slug: str) -> str:
    safe = re.sub(r"[^a-z0-9_-]", "", slug.lower()) or "unknown"
    return os.path.join(BIOS_DIR, f"{safe}.json")


def _ensure_migrated() -> None:
    """Tự tách json/biolinks.json cũ sang json/bios/<slug>.json (mỗi user 1 file)."""
    os.makedirs(BIOS_DIR, exist_ok=True)
    if not os.path.isfile(LEGACY_FILE):
        return
    try:
        with open(LEGACY_FILE, "r", encoding="utf-8") as f:
            old = json.load(f)
        profiles = old.get("profiles", {}) if isinstance(old, dict) else {}
        for slug, prof in profiles.items():
            fp = _slug_path(slug)
            if not os.path.isfile(fp):
                with open(fp, "w", encoding="utf-8") as out:
                    json.dump(prof, out, ensure_ascii=False, indent=2)
    except Exception:
        pass


def load_bio(slug: str) -> Optional[dict]:
    _ensure_migrated()
    fp = _slug_path(slug)
    if not os.path.isfile(fp):
        return None
    try:
        with open(fp, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else None
    except Exception:
        return None


def save_bio(slug: str, prof: dict) -> None:
    os.makedirs(BIOS_DIR, exist_ok=True)
    with open(_slug_path(slug), "w", encoding="utf-8") as f:
        json.dump(prof, f, ensure_ascii=False, indent=2)


def delete_bio(slug: str) -> bool:
    fp = _slug_path(slug)
    if os.path.isfile(fp):
        os.remove(fp)
        return True
    return False


def list_all_bios() -> Dict[str, dict]:
    _ensure_migrated()
    out: Dict[str, dict] = {}
    if not os.path.isdir(BIOS_DIR):
        return out
    for fn in os.listdir(BIOS_DIR):
        if not fn.endswith(".json"):
            continue
        slug = fn[:-5]
        prof = load_bio(slug)
        if prof:
            out[slug] = prof
    return out


# Tương thích ngược cho route cũ
def load_bios() -> Dict[str, dict]:
    profiles = list_all_bios()
    by_user = {str(p["owner_id"]): s for s, p in profiles.items() if p.get("owner_id")}
    return {"profiles": profiles, "by_user": by_user}


def save_bios(data: Dict[str, dict]) -> None:
    for slug, prof in (data.get("profiles") or {}).items():
        save_bio(slug, prof)


def record_view(slug: str, prof: dict, ip: str = "", ua: str = "") -> dict:
    """Đếm tổng lượt xem & từng mắt xem duy nhất (lưu hash IP+UA trong file JSON của user)."""
    prof["views"] = int(prof.get("views") or 0) + 1
    viewers: List[str] = list(prof.get("viewers") or [])
    if ip or ua:
        vid = hashlib.sha256(f"{ip}|{ua}|{slug}".encode("utf-8", errors="ignore")).hexdigest()[:12]
        if vid not in viewers:
            viewers.append(vid)
            if len(viewers) > 2000:
                viewers = viewers[-2000:]
    prof["viewers"] = viewers
    prof["unique_views"] = len(viewers) if viewers else int(prof.get("unique_views") or prof["views"])
    prof["last_view_at"] = int(time.time())
    save_bio(slug, prof)
    return prof


def get_discord_presence(bot: Optional[commands.Bot], prof: dict) -> Optional[dict]:
    """Lấy trạng thái trực tiếp (online/idle/dnd/offline + activity) từ bot Discord."""
    if bot is None:
        return None
    owner_id = prof.get("owner_id")
    username = str(prof.get("username") or "").lower()
    member: Optional[discord.Member] = None

    for g in bot.guilds:
        if owner_id:
            try:
                m = g.get_member(int(owner_id))
            except (TypeError, ValueError):
                m = None
            if m:
                member = m
                break
        if username:
            for m in g.members:
                if m.name.lower() == username:
                    member = m
                    break
        if member:
            break

    if not member:
        return None

    status_key = str(member.status or "offline").lower()
    dot_color, status_label = STATUS_META.get(status_key, STATUS_META["offline"])

    act_title = ""
    act_detail = ""
    act_state = ""
    act_img = ""

    for act in member.activities:
        if isinstance(act, discord.CustomActivity):
            if act.name and not act_title:
                act_state = act.name
            continue
        if isinstance(act, discord.Spotify):
            act_title = f"Listening to {act.title}"
            act_detail = act.artist or ""
            act_state = act.album or ""
            act_img = act.album_cover_url or ""
            break
        if isinstance(act, discord.Activity):
            kind = act.type.name.capitalize() if act.type else "Playing"
            act_title = f"{kind} {act.name or ''}".strip()
            act_detail = act.details or ""
            act_state = act.state or ""
            act_img = getattr(act, "large_image_url", None) or ""
            break
        if isinstance(act, discord.Game):
            act_title = f"Playing {act.name}"
            break
        if isinstance(act, discord.Streaming):
            act_title = f"Streaming {act.name or act.game or ''}".strip()
            act_detail = act.platform or ""
            break

    return {
        "display_name": member.display_name,
        "username": member.name,
        "avatar": member.display_avatar.url,
        "status": status_key,
        "status_color": dot_color,
        "status_label": status_label,
        "act_title": act_title,
        "act_detail": act_detail,
        "act_state": act_state,
        "act_img": act_img,
    }


def _norm_color(raw: str) -> str:
    s = raw.strip().lower()
    if s in COLOR_PRESETS:
        return COLOR_PRESETS[s]
    s = s.lstrip("#")
    if re.fullmatch(r"[0-9a-f]{6}", s):
        return "#" + s
    return "#6e9e82"


def _detect_brand(title: str, url: str) -> Tuple[str, str, str]:
    key = (url + " " + title).lower()
    rules = [
        (("discord.gg", "discord.com", "discord"), "discord"),
        (("tiktok.com", "tiktok"), "tiktok"),
        (("facebook.com", "fb.com", "facebook", "fb"), "facebook"),
        (("spotify.com", "spotify"), "spotify"),
        (("youtube.com", "youtu.be", "youtube"), "youtube"),
        (("github.com", "github"), "github"),
        (("instagram.com", "instagram", "ig"), "instagram"),
        (("x.com", "twitter.com"), "x"),
    ]
    for tokens, brand in rules:
        if any(t in key for t in tokens):
            return BRAND_SVGS[brand]
    return BRAND_SVGS["link"]


def render_bio_html(slug: str, p: dict, presence: Optional[dict] = None) -> str:
    name = html.escape(str(p.get("name") or slug))
    username = html.escape(str(p.get("username") or slug))
    desc_raw = str(p.get("desc") or "Chào mừng đến với trang bio tại Quán Trà.")
    desc_esc = html.escape(desc_raw)
    avatar = html.escape(str(p.get("avatar") or (presence or {}).get("avatar") or ""))
    bg = html.escape(str(p.get("bg") or ""))
    accent = html.escape(_norm_color(str(p.get("color") or "#6e9e82")))
    fx = str(p.get("fx") or "particles").lower()
    enter_on = bool(p.get("enter", False))
    music_url = html.escape(str(p.get("music_url") or ""))
    music_title = html.escape(str(p.get("music_title") or "Nhạc nền"))
    views = int(p.get("views") or 0)
    unique_views = int(p.get("unique_views") or views)
    links = p.get("links") or []

    og_img = bg or avatar
    bg_css = (
        f"background-image: linear-gradient(rgba(13,17,15,0.68), rgba(13,17,15,0.84)), url('{bg}');"
        "background-size: cover; background-position: center; background-attachment: fixed;"
        if bg else ""
    )

    presence_html = ""
    if presence:
        p_avt = html.escape(str(presence.get("avatar") or avatar))
        p_name = html.escape(str(presence.get("username") or username))
        p_color = html.escape(str(presence.get("status_color") or "#80848e"))
        p_label = html.escape(str(presence.get("status_label") or "Ngoại tuyến"))
        p_title = html.escape(str(presence.get("act_title") or ""))
        p_detail = html.escape(str(presence.get("act_detail") or ""))
        p_state = html.escape(str(presence.get("act_state") or ""))
        p_img = html.escape(str(presence.get("act_img") or ""))
        sub_line = " · ".join(x for x in (p_detail, p_state) if x)
        presence_html = (
            '<div class="presence">'
            f'<div class="p-avt-wrap"><img class="p-avt" src="{p_avt}" alt=""><span class="p-dot" style="background:{p_color}"></span></div>'
            '<div class="p-info">'
            f'<div class="p-top"><strong>{p_name}</strong><span class="p-stat" style="color:{p_color}">{p_label}</span></div>'
            f'{f"<div class=p-act>{p_title}</div>" if p_title else ""}'
            f'{f"<div class=p-sub>{sub_line}</div>" if sub_line else ""}'
            '</div>'
            f'{f"<img class=p-art src={p_img} alt=>" if p_img else ""}'
            '</div>'
        )

    social_icons_html = ""
    links_html = ""
    for lk in links[:16]:
        l_title_raw = str(lk.get("title") or "Link")
        l_url_raw = str(lk.get("url") or "#")
        l_title = html.escape(l_title_raw)
        l_url = html.escape(l_url_raw)
        brand_label, brand_color, svg = _detect_brand(l_title_raw, l_url_raw)
        social_icons_html += (
            f'<a class="soc-icon" href="{l_url}" target="_blank" rel="noopener noreferrer" '
            f'title="{l_title}" style="--bc:{brand_color};">{svg}</a>'
        )
        links_html += (
            f'<a class="link-card" href="{l_url}" target="_blank" rel="noopener noreferrer" style="--bc:{brand_color};">'
            f'<span class="link-left"><span class="link-ico">{svg}</span>'
            f'<span class="link-title">{l_title}</span></span>'
            f'<span class="link-tag">{html.escape(brand_label)}</span></a>'
        )
    if not links_html:
        links_html = '<div class="empty-links">Chưa có link — thêm bằng <code>t!bio link add</code> hoặc <code>/bio-studio</code>.</div>'

    enter_html = '<div id="enter" onclick="enterPage()"><div class="enter-text">[ chạm để mở ]</div></div>' if enter_on else ""
    audio_html = (
        f'<div class="player"><audio id="bgm" loop preload="metadata" src="{music_url}"></audio>'
        f'<button class="play-btn" id="playBtn" onclick="toggleAudio()">▶</button>'
        f'<div class="track"><div class="track-name">{music_title}</div>'
        f'<div class="bar"><span id="barFill"></span></div></div></div>'
        if music_url else ""
    )

    desc_js = json.dumps(desc_raw)
    fx_js = json.dumps(fx)

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{name} · Quán Trà Bio</title>
<meta property="og:title" content="{name} (@{username})">
<meta property="og:description" content="{desc_esc[:180]}">
{"<meta property='og:image' content='" + og_img + "'>" if og_img else ""}
<meta name="theme-color" content="{accent}">
<style>
  :root {{
    --bg: #131715;
    --card: rgba(19, 25, 22, 0.74);
    --text: #eef3ef;
    --muted: #9eb0a5;
    --accent: {accent};
    --gold: #c7a474;
    --border: rgba(199, 164, 116, 0.22);
  }}
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0; padding: 0; min-height: 100vh;
    background: radial-gradient(900px 520px at 15% -10%, rgba(110,158,130,0.18), transparent 60%),
                radial-gradient(760px 460px at 90% 10%, rgba(199,164,116,0.12), transparent 60%),
                var(--bg);
    {bg_css}
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    display: grid; place-items: center; overflow-x: hidden;
  }}
  canvas#fx {{ position: fixed; inset: 0; pointer-events: none; z-index: 0; }}
  #enter {{
    position: fixed; inset: 0; z-index: 50;
    background: rgba(10, 14, 12, 0.94); backdrop-filter: blur(12px);
    display: grid; place-items: center; cursor: pointer; transition: opacity .35s ease;
  }}
  #enter.hide {{ opacity: 0; pointer-events: none; }}
  .enter-text {{ font-size: 1.05rem; letter-spacing: .12em; color: var(--accent); font-weight: 600; }}
  .wrap {{ position: relative; z-index: 2; width: min(92vw, 440px); padding: 20px 0; }}
  .card {{
    background: var(--card); backdrop-filter: blur(18px);
    border: 1px solid var(--border); border-radius: 22px; padding: 28px 22px;
    box-shadow: 0 22px 60px rgba(0,0,0,0.45);
    text-align: center; transition: transform .18s ease;
  }}
  .avatar {{
    width: 96px; height: 96px; border-radius: 999px; object-fit: cover;
    border: 2px solid var(--accent); box-shadow: 0 0 26px color-mix(in srgb, var(--accent) 42%, transparent);
    background: #1b2420;
  }}
  h1 {{ margin: 14px 0 4px; font-size: 1.48rem; letter-spacing: -0.02em; }}
  .handle {{
    display: inline-block; font-size: .82rem; color: var(--gold);
    background: rgba(199,164,116,0.12); padding: 4px 10px; border-radius: 999px;
    cursor: pointer; border: 1px solid rgba(199,164,116,0.22);
  }}
  .bio {{ margin: 14px 0 12px; min-height: 22px; font-size: .92rem; color: #dbe6df; line-height: 1.5; }}
  .cursor {{ color: var(--accent); animation: blink 1s infinite; }}
  @keyframes blink {{ 50% {{ opacity: 0; }} }}
  .presence {{
    display: flex; align-items: center; gap: 11px; text-align: left;
    background: rgba(0,0,0,0.32); border: 1px solid rgba(255,255,255,0.09);
    border-radius: 14px; padding: 10px 12px; margin: 4px 0 14px;
  }}
  .p-avt-wrap {{ position: relative; width: 44px; height: 44px; flex-shrink: 0; }}
  .p-avt {{ width: 44px; height: 44px; border-radius: 999px; object-fit: cover; }}
  .p-dot {{
    position: absolute; right: -1px; bottom: -1px; width: 13px; height: 13px;
    border-radius: 999px; border: 2px solid #131715;
  }}
  .p-info {{ flex: 1; min-width: 0; }}
  .p-top {{ display: flex; align-items: center; gap: 8px; font-size: .86rem; }}
  .p-stat {{ font-size: .72rem; font-weight: 600; }}
  .p-act {{ font-size: .78rem; color: #dbe6df; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: 1px; }}
  .p-sub {{ font-size: .72rem; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .p-art {{ width: 42px; height: 42px; border-radius: 8px; object-fit: cover; flex-shrink: 0; }}
  .soc-row {{ display: flex; justify-content: center; flex-wrap: wrap; gap: 10px; margin: 4px 0 14px; }}
  .soc-icon {{
    width: 40px; height: 40px; border-radius: 999px;
    display: grid; place-items: center; text-decoration: none;
    background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.10);
    color: var(--bc, #fff); transition: transform .15s ease, box-shadow .15s ease, border-color .15s ease;
  }}
  .soc-icon:hover {{
    transform: translateY(-2px) scale(1.06);
    border-color: var(--bc, var(--accent));
    box-shadow: 0 0 16px color-mix(in srgb, var(--bc, #fff) 45%, transparent);
  }}
  .links {{ display: grid; gap: 10px; margin-top: 6px; }}
  .link-card {{
    display: flex; align-items: center; justify-content: space-between;
    padding: 11px 14px; border-radius: 13px; text-decoration: none;
    background: rgba(255,255,255,0.045); border: 1px solid rgba(255,255,255,0.09);
    color: var(--text); font-weight: 600; font-size: .92rem;
    transition: transform .15s ease, border-color .15s ease, background .15s ease;
  }}
  .link-card:hover {{ transform: translateY(-2px); border-color: var(--bc, var(--accent)); background: rgba(255,255,255,0.08); }}
  .link-left {{ display: flex; align-items: center; gap: 11px; min-width: 0; }}
  .link-ico {{
    width: 30px; height: 30px; border-radius: 9px; display: grid; place-items: center; flex-shrink: 0;
    background: rgba(255,255,255,0.06); color: var(--bc, var(--accent));
  }}
  .link-title {{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .link-tag {{ font-size: .72rem; color: var(--muted); font-family: ui-monospace, monospace; }}
  .empty-links {{ font-size: .82rem; color: var(--muted); padding: 10px 0; }}
  .player {{
    margin-top: 16px; display: flex; align-items: center; gap: 10px;
    background: rgba(0,0,0,0.28); border: 1px solid rgba(255,255,255,0.08);
    border-radius: 14px; padding: 10px 12px; text-align: left;
  }}
  .play-btn {{ width: 36px; height: 36px; border-radius: 999px; border: 0; background: var(--accent); color: #0e1411; font-weight: 700; cursor: pointer; flex-shrink: 0; }}
  .track {{ flex: 1; min-width: 0; }}
  .track-name {{ font-size: .82rem; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .bar {{ height: 4px; background: rgba(255,255,255,0.12); border-radius: 999px; margin-top: 6px; overflow: hidden; }}
  .bar span {{ display: block; height: 100%; width: 0%; background: var(--accent); }}
  .meta {{ margin-top: 18px; display: flex; justify-content: center; flex-wrap: wrap; gap: 12px; font-size: .76rem; color: var(--muted); }}
  .foot {{ margin-top: 12px; text-align: center; font-size: .72rem; color: rgba(158,176,165,0.7); }}
  .foot a {{ color: var(--gold); text-decoration: none; }}
</style>
</head>
<body>
<canvas id="fx"></canvas>
{enter_html}
<div class="wrap">
  <div class="card" id="card">
    {"<img class='avatar' src='" + avatar + "' alt='avatar'>" if avatar else "<div class='avatar' style='margin:0 auto;display:grid;place-items:center;font-size:2rem;'>🍵</div>"}
    <h1>{name}</h1>
    <div class="handle" onclick="copyHandle('@{username}')" title="Bấm để sao chép">@{username}</div>
    <div class="bio"><span id="typed"></span><span class="cursor">|</span></div>
    {presence_html}
    {f'<div class="soc-row">{social_icons_html}</div>' if social_icons_html else ''}
    <div class="links">{links_html}</div>
    {audio_html}
    <div class="meta">
      <span title="Tổng lượt mở">👁 {views:,} lượt xem</span>
      <span title="Số mắt xem duy nhất">👤 {unique_views:,} người xem</span>
      <span>/{html.escape(slug)}</span>
    </div>
  </div>
  <div class="foot">Tạo bởi <a href="/bio-studio">Quán Trà Bio Studio</a></div>
</div>
<script>
const bioText = {desc_js}, fxMode = {fx_js};
let idx = 0;
(function typeLoop(){{
  const el = document.getElementById("typed");
  if (el && idx <= bioText.length) {{ el.textContent = bioText.slice(0, idx++); setTimeout(typeLoop, 32); }}
}})();
function copyHandle(t) {{ if (navigator.clipboard) navigator.clipboard.writeText(t).catch(()=>{{}}); }}
function enterPage() {{
  const e = document.getElementById("enter"); if (e) e.classList.add("hide");
  const a = document.getElementById("bgm"); if (a) a.play().then(()=>updateBtn(true)).catch(()=>{{}});
}}
function updateBtn(on) {{ const b = document.getElementById("playBtn"); if (b) b.textContent = on ? "❚❚" : "▶"; }}
function toggleAudio() {{
  const a = document.getElementById("bgm"); if (!a) return;
  if (a.paused) a.play().then(()=>updateBtn(true)).catch(()=>{{}}); else {{ a.pause(); updateBtn(false); }}
}}
const bgm = document.getElementById("bgm");
if (bgm) bgm.addEventListener("timeupdate", ()=>{{
  const f = document.getElementById("barFill");
  if (f) f.style.width = (bgm.duration ? (bgm.currentTime/bgm.duration)*100 : 0) + "%";
}});
const card = document.getElementById("card");
document.addEventListener("mousemove", (e)=>{{
  if (window.innerWidth < 700 || !card) return;
  card.style.transform = `perspective(900px) rotateX(${{((e.clientY/innerHeight)-0.5)*-6}}deg) rotateY(${{((e.clientX/innerWidth)-0.5)*6}}deg)`;
}});
if (fxMode !== "none") {{
  const cv = document.getElementById("fx"), ctx = cv.getContext("2d");
  const resize = ()=>{{ cv.width = innerWidth; cv.height = innerHeight; }};
  resize(); addEventListener("resize", resize);
  const ps = Array.from({{length: fxMode==="rain"?75:40}}, ()=>({{
    x: Math.random()*innerWidth, y: Math.random()*innerHeight,
    r: fxMode==="snow"?1.5+Math.random()*2.5:1+Math.random()*1.8,
    vy: fxMode==="rain"?6+Math.random()*4:0.4+Math.random()*1.2,
    vx: fxMode==="rain"?-0.6:(Math.random()-0.5)*0.5
  }}));
  (function loop(){{
    ctx.clearRect(0,0,cv.width,cv.height);
    ctx.fillStyle = fxMode==="snow"?"rgba(255,255,255,0.65)":"rgba(199,164,116,0.45)";
    for (const p of ps) {{
      ctx.beginPath();
      if (fxMode==="rain") ctx.fillRect(p.x,p.y,1.3,12);
      else {{ ctx.arc(p.x,p.y,p.r,0,Math.PI*2); ctx.fill(); }}
      p.x += p.vx; p.y += p.vy;
      if (p.y>cv.height){{ p.y=-10; p.x=Math.random()*cv.width; }}
      if (p.x<0) p.x=cv.width; if (p.x>cv.width) p.x=0;
    }}
    requestAnimationFrame(loop);
  }})();
}}
</script>
</body>
</html>"""


class BioLinkCog(commands.Cog, name="BioLink"):
    """Quán Trà Bio Studio v3 — JSON riêng từng user, Discord Presence & đếm từng mắt xem."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        _ensure_migrated()

    def _get_user_bio(self, user_id: int) -> Tuple[Optional[str], Optional[dict]]:
        for slug, prof in list_all_bios().items():
            if int(prof.get("owner_id") or 0) == user_id:
                return slug, prof
        return None, None

    @commands.group(name="bio", aliases=["biolink"], invoke_without_command=True)
    async def bio_group(self, ctx: commands.Context):
        slug, prof = self._get_user_bio(ctx.author.id)
        if prof:
            return await self.bio_view(ctx)
        await ctx.send(
            f"Tạo trang bio: `t!bio create <tên>`\nStudio web: {BASE_URL}/bio-studio"
        )

    @bio_group.command(name="create")
    async def bio_create(self, ctx: commands.Context, slug: str):
        slug = slug.strip().lower()
        if not SLUG_RE.fullmatch(slug) or slug in RESERVED_SLUGS:
            return await ctx.send("Tên link chỉ gồm `a-z`, `0-9`, `-`, `_` (2–28 ký tự).")
        existing_slug, _ = self._get_user_bio(ctx.author.id)
        if existing_slug:
            return await ctx.send(f"Bạn đã có bio: {BASE_URL}/u/{existing_slug} (dùng `t!bio del` để xóa).")
        if load_bio(slug):
            return await ctx.send(f"Tên `{slug}` đã có người dùng.")
        prof = {
            "owner_id": ctx.author.id,
            "name": ctx.author.display_name,
            "username": ctx.author.name,
            "avatar": ctx.author.display_avatar.url,
            "desc": "Chào mừng đến với trang bio tại Quán Trà.",
            "color": "#6e9e82",
            "bg": "",
            "fx": "particles",
            "enter": False,
            "music_url": "",
            "music_title": "",
            "links": [],
            "views": 0,
            "unique_views": 0,
            "viewers": [],
            "created_at": int(time.time()),
        }
        save_bio(slug, prof)
        await ctx.send(f"Đã tạo `json/bios/{slug}.json` → {BASE_URL}/u/{slug}")

    @bio_group.command(name="view", aliases=["url", "linkme"])
    async def bio_view(self, ctx: commands.Context):
        slug, prof = self._get_user_bio(ctx.author.id)
        if not prof:
            return await ctx.send("Bạn chưa tạo bio. Gõ `t!bio create <tên>` để tạo.")
        em = discord.Embed(
            title=f"🍵 Bio của {prof.get('name', slug)}",
            description=(
                f"**Link:** {BASE_URL}/u/{slug}\n"
                f"**Studio:** {BASE_URL}/bio-studio\n"
                f"**Lượt xem:** {prof.get('views', 0)} · **Người xem:** {prof.get('unique_views', 0)}\n"
                f"**Số link:** {len(prof.get('links', []))}"
            ),
            color=0x6E9E82,
        )
        await ctx.send(embed=em)

    @bio_group.command(name="name")
    async def bio_name(self, ctx: commands.Context, *, name: str):
        slug, prof = self._get_user_bio(ctx.author.id)
        if not prof:
            return await ctx.send("Chưa có bio.")
        prof["name"] = name.strip()[:48]
        save_bio(slug, prof)
        await ctx.send(f"Đã đổi tên thành **{prof['name']}**.")

    @bio_group.command(name="desc", aliases=["about"])
    async def bio_desc(self, ctx: commands.Context, *, text: str):
        slug, prof = self._get_user_bio(ctx.author.id)
        if not prof:
            return await ctx.send("Chưa có bio.")
        prof["desc"] = text.strip()[:220]
        save_bio(slug, prof)
        await ctx.send("Đã cập nhật mô tả bio.")

    @bio_group.command(name="color")
    async def bio_color(self, ctx: commands.Context, color: str):
        slug, prof = self._get_user_bio(ctx.author.id)
        if not prof:
            return await ctx.send("Chưa có bio.")
        prof["color"] = _norm_color(color)
        save_bio(slug, prof)
        await ctx.send(f"Đã đổi màu nhấn thành `{prof['color']}`.")

    @bio_group.command(name="bg", aliases=["wallpaper", "banner"])
    async def bio_bg(self, ctx: commands.Context, url: str = ""):
        slug, prof = self._get_user_bio(ctx.author.id)
        if not prof:
            return await ctx.send("Chưa có bio.")
        if url and not url.startswith(("http://", "https://")):
            return await ctx.send("URL phải bắt đầu bằng `https://`.")
        prof["bg"] = url.strip()
        save_bio(slug, prof)
        await ctx.send("Đã cập nhật hình nền." if url else "Đã gỡ hình nền.")

    @bio_group.command(name="avatar", aliases=["avt"])
    async def bio_avatar(self, ctx: commands.Context, url: str = ""):
        slug, prof = self._get_user_bio(ctx.author.id)
        if not prof:
            return await ctx.send("Chưa có bio.")
        prof["avatar"] = url.strip() if url.startswith(("http://", "https://")) else ctx.author.display_avatar.url
        save_bio(slug, prof)
        await ctx.send("Đã cập nhật avatar.")

    @bio_group.command(name="music")
    async def bio_music(self, ctx: commands.Context, url: str = "", *, title: str = "Nhạc nền"):
        slug, prof = self._get_user_bio(ctx.author.id)
        if not prof:
            return await ctx.send("Chưa có bio.")
        if url and not url.startswith(("http://", "https://")):
            return await ctx.send("URL phải bắt đầu bằng `https://`.")
        prof["music_url"] = url.strip()
        prof["music_title"] = title.strip()[:60] if url else ""
        save_bio(slug, prof)
        await ctx.send(f"Đã gắn nhạc nền **{prof['music_title']}**." if url else "Đã tắt nhạc nền.")

    @bio_group.command(name="fx")
    async def bio_fx(self, ctx: commands.Context, mode: str):
        slug, prof = self._get_user_bio(ctx.author.id)
        if not prof:
            return await ctx.send("Chưa có bio.")
        mode = mode.strip().lower()
        if mode not in ("none", "snow", "particles", "rain"):
            return await ctx.send("Chọn: `none`, `snow`, `particles`, `rain`.")
        prof["fx"] = mode
        save_bio(slug, prof)
        await ctx.send(f"Đã đổi hiệu ứng nền sang `{mode}`.")

    @bio_group.command(name="enter")
    async def bio_enter(self, ctx: commands.Context, state: str):
        slug, prof = self._get_user_bio(ctx.author.id)
        if not prof:
            return await ctx.send("Chưa có bio.")
        on = state.strip().lower() in ("on", "true", "1", "bat", "bật")
        prof["enter"] = on
        save_bio(slug, prof)
        await ctx.send(f"Đã {'bật' if on else 'tắt'} màn hình `[ chạm để mở ]`.")

    @bio_group.group(name="link", invoke_without_command=True)
    async def bio_link(self, ctx: commands.Context):
        slug, prof = self._get_user_bio(ctx.author.id)
        if not prof:
            return await ctx.send("Chưa có bio.")
        links = prof.get("links", [])
        if not links:
            return await ctx.send("Chưa có link nào.")
        await ctx.send("\n".join(f"`{i+1}.` **{l['title']}** — {l['url']}" for i, l in enumerate(links)))

    @bio_link.command(name="add")
    async def bio_link_add(self, ctx: commands.Context, title: str, url: str):
        slug, prof = self._get_user_bio(ctx.author.id)
        if not prof:
            return await ctx.send("Chưa có bio.")
        if not url.startswith(("http://", "https://")):
            return await ctx.send("URL phải bắt đầu bằng `https://`.")
        links = prof.setdefault("links", [])
        if len(links) >= 16:
            return await ctx.send("Tối đa 16 link.")
        links.append({"title": title.strip()[:40], "url": url.strip()})
        save_bio(slug, prof)
        await ctx.send(f"Đã thêm link **{title}** (#{len(links)}).")

    @bio_link.command(name="del", aliases=["rm", "remove"])
    async def bio_link_del(self, ctx: commands.Context, index: int):
        slug, prof = self._get_user_bio(ctx.author.id)
        if not prof:
            return await ctx.send("Chưa có bio.")
        links = prof.get("links", [])
        if not (1 <= index <= len(links)):
            return await ctx.send("Số thứ tự không hợp lệ.")
        removed = links.pop(index - 1)
        save_bio(slug, prof)
        await ctx.send(f"Đã xóa link **{removed['title']}**.")

    @bio_link.command(name="clear", aliases=["reset"])
    async def bio_link_clear(self, ctx: commands.Context):
        slug, prof = self._get_user_bio(ctx.author.id)
        if not prof:
            return await ctx.send("Chưa có bio.")
        prof["links"] = []
        save_bio(slug, prof)
        await ctx.send("Đã xóa toàn bộ link.")

    @bio_group.command(name="del", aliases=["delete"])
    async def bio_del(self, ctx: commands.Context):
        slug, _ = self._get_user_bio(ctx.author.id)
        if not slug:
            return await ctx.send("Bạn chưa có trang bio.")
        delete_bio(slug)
        await ctx.send(f"Đã xóa `json/bios/{slug}.json`.")


async def setup(bot: commands.Bot):
    await bot.add_cog(BioLinkCog(bot))