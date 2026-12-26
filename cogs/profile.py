from __future__ import annotations

import asyncio
import io
import json
import os
import shutil
from typing import Union

import discord
from discord.ext import commands, tasks

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = None


STATS_FILE = "json/music_stats.json"
TICK_SECONDS = 30

# Bảng màu riêng của Quán Trà: Slate Đêm + Xanh Ngọc + Vàng Hổ Phách
BG_TOP = (15, 22, 30)
BG_BOT = (24, 38, 46)
PANEL_COLOR = (18, 26, 35, 195)
PANEL_BORDER = (58, 86, 102, 160)
MINT_COLOR = (72, 219, 178)
AMBER_COLOR = (245, 176, 65)
BADGE_OTHER = (42, 56, 68)
TEXT_COLOR = (240, 246, 248)
SUB_COLOR = (158, 178, 188)

FONT_BOLD = [
    "/system/fonts/Roboto-Bold.ttf",
    "/system/fonts/NotoSans-Bold.ttf",
    "/data/data/com.termux/files/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]
FONT_REG = [
    "/system/fonts/Roboto-Regular.ttf",
    "/system/fonts/NotoSans-Regular.ttf",
    "/system/fonts/DroidSans.ttf",
    "/data/data/com.termux/files/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "C:/Windows/Fonts/arial.ttf",
]


def _load_font(candidates: list[str], size: int):
    for p in candidates:
        try:
            return ImageFont.truetype(p, size)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


def _fmt_time(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds}s"
    mins = seconds // 60
    hours, rem_m = divmod(mins, 60)
    days, rem_h = divmod(hours, 24)
    if days:
        return f"{days}d {rem_h}h"
    if hours:
        return f"{hours}h {rem_m}m"
    return f"{mins}m"


def _fmt_coin(n: int) -> str:
    if abs(n) < 1_000_000:
        return f"{n:,}"
    for val, suf in ((1e15, "Qa"), (1e12, "T"), (1e9, "B"), (1e6, "M")):
        if abs(n) >= val:
            if abs(n) >= 1e18:
                return f"{n:.2e}"
            return f"{n / val:.1f}{suf}"
    return str(n)


def _cut(text: str, max_len: int = 28) -> str:
    return text if len(text) <= max_len else text[: max_len - 1] + "…"


def render_profile_card(
    avatar_bytes: bytes | None,
    display_name: str,
    username: str,
    user_id: int,
    total_seconds: int,
    top_guilds: list[tuple[str, int]],
    top_friends: list[tuple[str, int]],
    top_tracks: list[tuple[str, int]],
    is_premium: bool = False,
    coins: int = 0,
    warns: int = 0,
    wordchain_pts: int = 0,
    meta_line: str = "",
) -> bytes:
    W, H = 960, 680
    base = Image.new("RGBA", (W, H))
    bdraw = ImageDraw.Draw(base)

    # Gradient nền Slate Đêm -> Xanh Than
    for y in range(H):
        t = y / (H - 1)
        r = int(BG_TOP[0] + (BG_BOT[0] - BG_TOP[0]) * t)
        g = int(BG_TOP[1] + (BG_BOT[1] - BG_TOP[1]) * t)
        b = int(BG_TOP[2] + (BG_BOT[2] - BG_TOP[2]) * t)
        bdraw.line([(0, y), (W, y)], fill=(r, g, b, 255))

    # Họa tiết ánh sáng & sóng âm tối giản
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    gdraw.ellipse([-80, -80, 320, 320], fill=(72, 219, 178, 22))
    gdraw.ellipse([660, 360, 1060, 760], fill=(245, 176, 65, 18))
    for i, bh in enumerate((26, 46, 70, 52, 84, 40, 62, 30)):
        bx = 740 + i * 20
        gdraw.rounded_rectangle([bx, 130 - bh // 2, bx + 10, 130 + bh // 2], radius=5, fill=(72, 219, 178, 35))
    base = Image.alpha_composite(base, glow)

    f_badge = _load_font(FONT_BOLD, 14)
    f_name = _load_font(FONT_BOLD, 34)
    f_sub = _load_font(FONT_REG, 18)
    f_pill = _load_font(FONT_BOLD, 16)
    f_sec = _load_font(FONT_BOLD, 17)
    f_rank = _load_font(FONT_BOLD, 15)
    f_time = _load_font(FONT_BOLD, 18)
    f_label = _load_font(FONT_REG, 18)

    # Khung trên + 3 khung nội dung kiểu kính mờ có viền mảnh
    panels = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(panels)
    pdraw.rounded_rectangle([30, 24, W - 30, 214], radius=18, fill=PANEL_COLOR, outline=PANEL_BORDER, width=2)
    pdraw.rounded_rectangle([30, 232, 468, 440], radius=16, fill=PANEL_COLOR, outline=PANEL_BORDER, width=2)
    pdraw.rounded_rectangle([492, 232, W - 30, 440], radius=16, fill=PANEL_COLOR, outline=PANEL_BORDER, width=2)
    pdraw.rounded_rectangle([30, 458, W - 30, H - 24], radius=16, fill=PANEL_COLOR, outline=PANEL_BORDER, width=2)
    base = Image.alpha_composite(base, panels)
    draw = ImageDraw.Draw(base)

    # Avatar tròn viền kép Xanh Ngọc + Hổ Phách
    av_x, av_y, av_size = 54, 42, 116
    draw.ellipse([av_x - 5, av_y - 5, av_x + av_size + 5, av_y + av_size + 5], fill=MINT_COLOR + (255,))
    draw.ellipse([av_x - 2, av_y - 2, av_x + av_size + 2, av_y + av_size + 2], fill=BG_TOP + (255,))
    if avatar_bytes:
        try:
            av = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA").resize((av_size, av_size), Image.LANCZOS)
            mask = Image.new("L", (av_size, av_size), 0)
            ImageDraw.Draw(mask).ellipse([0, 0, av_size, av_size], fill=255)
            base.paste(av, (av_x, av_y), mask)
        except Exception:
            draw.ellipse([av_x, av_y, av_x + av_size, av_y + av_size], fill=(42, 56, 68, 255))
    else:
        draw.ellipse([av_x, av_y, av_x + av_size, av_y + av_size], fill=(42, 56, 68, 255))

    # Thông tin user + badge tổng thời gian nghe
    draw.text((196, 46), _cut(display_name, 22), font=f_name, fill=TEXT_COLOR)
    draw.text((196, 92), f"@{username}  |  ID: {user_id}", font=f_sub, fill=SUB_COLOR)

    pills = [
        (f"AUDIO: {_fmt_time(total_seconds)}", (32, 68, 66, 255), MINT_COLOR),
        (f"COIN: {_fmt_coin(coins)}", (48, 38, 24, 255), AMBER_COLOR),
        (f"NOI TU: {wordchain_pts}", (36, 48, 72, 255), (130, 185, 255)),
        (f"WARNS: {warns}", (68, 32, 38, 255) if warns > 0 else (40, 48, 58, 255), (255, 130, 130) if warns > 0 else SUB_COLOR),
    ]
    px = 196
    for p_txt, p_bg, p_fg in pills:
        pw = draw.textlength(p_txt, font=f_pill) + 24
        draw.rounded_rectangle([px, 124, px + pw, 154], radius=14, fill=p_bg, outline=p_fg + (200,), width=1)
        draw.text((px + 12, 130), p_txt, font=f_pill, fill=p_fg)
        px += pw + 10

    if meta_line:
        draw.text((196, 168), _cut(meta_line, 64), font=f_sub, fill=SUB_COLOR)

    # Nhãn thương hiệu Quán Trà góc phải header
    brand = "VIP PREMIUM  |  QUAN TRA" if is_premium else "QUAN TRA  |  PROFILE"
    bw = draw.textlength(brand, font=f_badge) + 24
    draw.rounded_rectangle([W - 50 - bw, 42, W - 50, 70], radius=14, fill=(48, 38, 24, 255), outline=AMBER_COLOR + (220,), width=1)
    draw.text((W - 50 - bw + 12, 48), brand, font=f_badge, fill=AMBER_COLOR)

    # Tiêu đề 3 khung
    draw.text((50, 250), "TOP 3 SERVERS", font=f_sec, fill=MINT_COLOR)
    draw.text((512, 250), "TOP 3 FRIENDS", font=f_sec, fill=AMBER_COLOR)
    draw.text((50, 476), "TOP 3 TRACKS", font=f_sec, fill=MINT_COLOR)

    def _draw_rows(x: int, box_right: int, y_start: int, items: list[tuple[str, int]], max_chars: int, empty_msg: str, accent):
        if not items:
            draw.text((x, y_start + 10), empty_msg, font=f_label, fill=SUB_COLOR)
            return
        y = y_start
        for idx, (label, secs) in enumerate(items[:3], start=1):
            draw.rounded_rectangle([x, y, box_right - 20, y + 38], radius=10, fill=(28, 38, 48, 220))
            badge_col = accent if idx == 1 else BADGE_OTHER
            txt_col = (15, 22, 30) if idx == 1 else TEXT_COLOR
            draw.rounded_rectangle([x + 8, y + 6, x + 34, y + 32], radius=7, fill=badge_col + (255,))
            rw = draw.textlength(str(idx), font=f_rank)
            draw.text((x + 21 - rw / 2, y + 10), str(idx), font=f_rank, fill=txt_col)

            draw.text((x + 46, y + 9), _cut(label, max_chars), font=f_label, fill=TEXT_COLOR)
            t_str = _fmt_time(secs)
            tw = draw.textlength(t_str, font=f_time)
            draw.text((box_right - 32 - tw, y + 9), t_str, font=f_time, fill=AMBER_COLOR if idx == 1 else SUB_COLOR)
            y += 48

    _draw_rows(50, 468, 284, top_guilds, 19, "Chua co du lieu server", MINT_COLOR)
    _draw_rows(512, W - 30, 284, top_friends, 19, "Chua nghe cung ai", AMBER_COLOR)
    _draw_rows(50, W - 30, 510, top_tracks, 56, "Chua co du lieu bai hat", MINT_COLOR)

    out = io.BytesIO()
    base.convert("RGB").save(out, format="PNG")
    return out.getvalue()


class ProfileCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        cache = getattr(bot, "_music_stats_cache", None)
        if isinstance(cache, dict):
            self.users = cache.setdefault("users", {})
            self.guild_names = cache.setdefault("guild_names", {})
            self.user_names = cache.setdefault("user_names", {})
        else:
            self.users: dict[str, dict] = {}
            self.guild_names: dict[str, str] = {}
            self.user_names: dict[str, str] = {}
            self._load_stats()
            bot._music_stats_cache = {
                "users": self.users,
                "guild_names": self.guild_names,
                "user_names": self.user_names,
            }
        self.track_listening.start()

    def cog_unload(self):
        self.track_listening.cancel()
        self.bot._music_stats_cache = {
            "users": self.users,
            "guild_names": self.guild_names,
            "user_names": self.user_names,
        }
        self._save_stats()

    def _load_stats(self):
        if os.path.exists(STATS_FILE):
            try:
                with open(STATS_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.users = data.get("users", {})
                self.guild_names = data.get("guild_names", {})
                self.user_names = data.get("user_names", {})
            except Exception as e:
                print(f"[profile] loi tai {STATS_FILE}: {e}")

    def _save_stats(self):
        try:
            if shutil.disk_usage(".").free < 65536:
                return  # ổ đĩa đang đầy, giữ dữ liệu an toàn trong RAM cache
            tmp_file = STATS_FILE + ".tmp"
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "users": self.users,
                        "guild_names": self.guild_names,
                        "user_names": self.user_names,
                    },
                    f,
                    indent=2,
                    ensure_ascii=False,
                )
            os.replace(tmp_file, STATS_FILE)
        except Exception:
            pass

    @tasks.loop(seconds=TICK_SECONDS)
    async def track_listening(self):
        changed = False
        music_cog = self.bot.get_cog("MusicCog")
        for guild in self.bot.guilds:
            vc = guild.voice_client
            if not vc or not vc.is_connected() or not vc.is_playing() or not vc.channel:
                continue
            humans = [m for m in vc.channel.members if not m.bot]
            if not humans:
                continue

            track_title = None
            if music_cog:
                player = music_cog.players.get(guild.id)
                if player and player.current and player.current.title:
                    track_title = player.current.title

            gid = str(guild.id)
            self.guild_names[gid] = guild.name
            for m in humans:
                uid = str(m.id)
                self.user_names[uid] = m.display_name
                rec = self.users.setdefault(uid, {"guilds": {}, "friends": {}, "tracks": {}})
                rec.setdefault("guilds", {})
                rec.setdefault("friends", {})
                rec.setdefault("tracks", {})

                rec["guilds"][gid] = rec["guilds"].get(gid, 0) + TICK_SECONDS
                if track_title:
                    rec["tracks"][track_title] = rec["tracks"].get(track_title, 0) + TICK_SECONDS
                for other in humans:
                    if other.id != m.id:
                        oid = str(other.id)
                        rec["friends"][oid] = rec["friends"].get(oid, 0) + TICK_SECONDS
            changed = True

        if changed:
            self._save_stats()

    @track_listening.before_loop
    async def before_track_listening(self):
        await self.bot.wait_until_ready()

    @commands.hybrid_command(name="profile", aliases=["pfcard", "musicprofile"])
    async def profile(self, ctx, *, member: Union[discord.Member, discord.User] = None):
        """Hiển thị thẻ ảnh Profile nghe nhạc của Quán Trà"""
        if Image is None:
            return await ctx.send("❌ Chưa cài `Pillow`. Chạy `pip install Pillow`.")

        target = member or ctx.author
        rec = self.users.get(str(target.id), {})

        total_seconds = sum(rec.get("guilds", {}).values())

        raw_guilds = sorted(rec.get("guilds", {}).items(), key=lambda x: x[1], reverse=True)[:3]
        top_guilds = []
        for gid, secs in raw_guilds:
            g_obj = self.bot.get_guild(int(gid))
            g_name = g_obj.name if g_obj else self.guild_names.get(gid, f"Server {gid}")
            top_guilds.append((g_name, secs))

        raw_friends = sorted(rec.get("friends", {}).items(), key=lambda x: x[1], reverse=True)[:3]
        top_friends = []
        for fid, secs in raw_friends:
            u_obj = self.bot.get_user(int(fid))
            f_name = u_obj.display_name if u_obj else self.user_names.get(fid, f"User {fid}")
            top_friends.append((f_name, secs))

        top_tracks = sorted(rec.get("tracks", {}).items(), key=lambda x: x[1], reverse=True)[:3]

        avatar_bytes = None
        try:
            avatar_bytes = await target.display_avatar.with_size(256).read()
        except Exception:
            pass

        coins = int(getattr(self.bot, "economy", {}).get(target.id, 100))
        warns = len(getattr(self.bot, "warns", {}).get(target.id, []))
        wc_cache = getattr(self.bot, "_wordchain_cache", {})
        wc_pts = int(wc_cache.get(str(ctx.guild.id), {}).get("scores", {}).get(str(target.id), 0)) if ctx.guild else 0
        created_s = target.created_at.strftime("%d/%m/%Y")
        joined_s = target.joined_at.strftime("%d/%m/%Y") if getattr(target, "joined_at", None) else "--"
        top_role = target.top_role.name if getattr(target, "top_role", None) and target.top_role.name != "@everyone" else "Member"
        meta_line = f"Created: {created_s}  |  Joined: {joined_s}  |  Role: {top_role}"
        is_prem = bool(self.bot.get_cog("BotAdminCog") and self.bot.get_cog("BotAdminCog").is_premium(target.id))

        loop = asyncio.get_running_loop()
        png_bytes = await loop.run_in_executor(
            None,
            render_profile_card,
            avatar_bytes,
            target.display_name,
            target.name,
            target.id,
            total_seconds,
            top_guilds,
            top_friends,
            top_tracks,
            is_prem,
            coins,
            warns,
            wc_pts,
            meta_line,
        )
        await ctx.send(file=discord.File(io.BytesIO(png_bytes), filename=f"profile_{target.id}.png"))


async def setup(bot):
    await bot.add_cog(ProfileCog(bot))
