from __future__ import annotations

import asyncio
import os
import re
import sys
import time
from collections import deque

import aiohttp
import discord
from discord.ext import commands

# spotify_utils.py nằm cạnh main.py, không phải trong cogs/
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.append(_ROOT)
import spotify_utils  # noqa: E402

try:
    import yt_dlp
except ImportError:  # báo rõ ràng nếu chưa cài thư viện
    yt_dlp = None

IDLE_DISCONNECT_AFTER = 120  # giây không có gì phát -> tự rời kênh
MUSIC_DIR = os.path.join(_ROOT, "music")
AUDIO_CACHE_DIR = os.path.join(_ROOT, ".audio_cache")
AUDIO_EXTS = (".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac", ".opus", ".webm", ".mp4", ".mkv", ".mov", ".m4v")

def _discover_cookie_files() -> list[str]:
    files = []
    for name in sorted(os.listdir(_ROOT)):
        if name.lower().startswith("cookies") and name.lower().endswith(".txt"):
            p = os.path.join(_ROOT, name)
            if os.path.isfile(p):
                files.append(p)
    cookies_dir = os.path.join(_ROOT, "cookies")
    if os.path.isdir(cookies_dir):
        for name in sorted(os.listdir(cookies_dir)):
            if name.lower().endswith(".txt"):
                p = os.path.join(cookies_dir, name)
                if os.path.isfile(p):
                    files.append(p)
    return files


def _find_js_runtimes() -> dict:
    import shutil
    runtimes = {}
    try:
        import deno
        p = deno.find_deno_bin()
        if p:
            runtimes["deno"] = {"path": p}
    except Exception:
        p = shutil.which("deno")
        if p:
            runtimes["deno"] = {"path": p}
    node_p = shutil.which("node")
    if node_p:
        runtimes["node"] = {"path": node_p}
    return runtimes


def _build_ytdl_opts(cookie_file: str | None = None) -> dict:
    opts = {
        "format": "bestaudio*/best/b",
        "noplaylist": False,
        "default_search": "ytsearch",
        "quiet": True,
        "no_warnings": True,
        "nocheckcertificate": True,
        "source_address": "0.0.0.0",
        "remote_components": ["ejs:github"],
    }
    js_rt = _find_js_runtimes()
    if js_rt:
        opts["js_runtimes"] = js_rt
    if cookie_file and os.path.exists(cookie_file):
        opts["cookiefile"] = cookie_file
    else:
        opts["extractor_args"] = {"youtube": {"player_client": ["android_vr", "tv", "web"]}}
    return opts
FFMPEG_BEFORE = "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"
FFMPEG_OPTS = "-vn"


def fmt_duration(seconds):
    if not seconds:
        return "??:??"
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


_LRC_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:\.(\d{1,3}))?\](.*)")


def parse_lrc(synced_text: str) -> list[tuple[float, str]]:
    lines: list[tuple[float, str]] = []
    for raw in synced_text.splitlines():
        m = _LRC_RE.match(raw.strip())
        if not m:
            continue
        mins = int(m.group(1))
        secs = int(m.group(2))
        frac = m.group(3) or "0"
        ms = int(frac.ljust(3, "0")[:3]) / 1000.0
        ts = mins * 60 + secs + ms
        text = m.group(4).strip() or "♪"
        lines.append((ts, text))
    lines.sort(key=lambda x: x[0])
    return lines


class Track:
    def __init__(self, info: dict, requester: discord.Member, is_local: bool = False, lazy_query: str | None = None, temp_path: str | None = None):
        self.title = info.get("title", lazy_query or "Không rõ tên")
        self.url = info.get("url")              # link stream trực tiếp cho ffmpeg hoặc đường dẫn file
        self.webpage_url = info.get("webpage_url", info.get("original_url", ""))
        self.duration = info.get("duration")
        self.thumbnail = info.get("thumbnail")
        self.requester = requester
        self.is_local = is_local
        self.lazy_query = lazy_query
        self.http_headers = info.get("http_headers") or {}
        self.temp_path = temp_path
        self.is_cache_temp = bool(temp_path)

    def source(self, volume: float):
        if self.is_local:
            audio = discord.FFmpegPCMAudio(self.url, options=FFMPEG_OPTS)
        else:
            before = FFMPEG_BEFORE
            ua = self.http_headers.get("User-Agent")
            if ua:
                safe_ua = ua.replace('"', "")
                before += f' -user_agent "{safe_ua}"'
            hdr_lines = []
            for k, v in self.http_headers.items():
                if k.lower() in ("referer", "origin", "cookie"):
                    hdr_lines.append(f"{k}: {v}")
            if hdr_lines:
                joined = "\r\n".join(hdr_lines).replace('"', "") + "\r\n"
                before += f' -headers "{joined}"'
            audio = discord.FFmpegPCMAudio(self.url, before_options=before, options=FFMPEG_OPTS)
        return discord.PCMVolumeTransformer(audio, volume=volume)


class MusicControlView(discord.ui.View):
    def __init__(self, player: "GuildPlayer"):
        super().__init__(timeout=None)
        self.player = player

    async def _check_vc(self, interaction: discord.Interaction) -> bool:
        vc = self.player.voice
        if not vc or not vc.channel:
            await interaction.response.send_message("❌ Bot không ở trong kênh thoại.", ephemeral=True)
            return False
        user = interaction.user
        is_owner = (
            (self.player.cog.bot.owner_id is not None and user.id == self.player.cog.bot.owner_id)
            or (self.player.cog.bot.owner_ids is not None and user.id in self.player.cog.bot.owner_ids)
        )
        if not is_owner and (not isinstance(user, discord.Member) or not user.voice or user.voice.channel != vc.channel):
            await interaction.response.send_message(
                f"❌ Bạn cần vào cùng kênh **{vc.channel.name}** để điều khiển.", ephemeral=True
            )
            return False
        return True

    @discord.ui.button(emoji="⏯️", style=discord.ButtonStyle.secondary)
    async def btn_pause_resume(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._check_vc(interaction):
            return
        vc = self.player.voice
        if vc.is_playing():
            await interaction.response.send_message("⏸️ Đã tạm dừng.", ephemeral=True)
            self.player.mark_paused()
            vc.pause()
        elif vc.is_paused():
            await interaction.response.send_message("▶️ Tiếp tục phát.", ephemeral=True)
            self.player.mark_resumed()
            vc.resume()
        else:
            await interaction.response.send_message("Hiện không có bài nào đang phát.", ephemeral=True)

    @discord.ui.button(emoji="⏭️", style=discord.ButtonStyle.primary)
    async def btn_skip(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._check_vc(interaction):
            return
        vc = self.player.voice
        if vc.is_playing() or vc.is_paused() or self.player.current is not None:
            await interaction.response.send_message("⏭️ Đã bỏ qua bài hiện tại.", ephemeral=True)
            if vc.is_playing() or vc.is_paused():
                self.player.manual_skip = True
                vc.stop()
        else:
            await interaction.response.send_message("Không có bài nào để bỏ qua.", ephemeral=True)

    @discord.ui.button(emoji="🔁", style=discord.ButtonStyle.secondary)
    async def btn_loop(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._check_vc(interaction):
            return
        if not self.player.loop_one and not self.player.loop_queue:
            self.player.loop_one = True
            self.player.loop_queue = False
            msg = "🔂 Đã bật lặp lại **1 bài** hiện tại."
        elif self.player.loop_one:
            self.player.loop_one = False
            self.player.loop_queue = True
            msg = "🔁 Đã bật lặp lại **cả hàng chờ / folder**."
        else:
            self.player.loop_one = False
            self.player.loop_queue = False
            msg = "➡️ Đã tắt lặp lại."
        await interaction.response.send_message(msg, ephemeral=True)

    @discord.ui.button(emoji="🔀", style=discord.ButtonStyle.secondary)
    async def btn_shuffle(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._check_vc(interaction):
            return
        if len(self.player.queue) < 2:
            return await interaction.response.send_message("❌ Hàng chờ cần ít nhất 2 bài để xáo trộn.", ephemeral=True)
        import random
        items = list(self.player.queue)
        random.shuffle(items)
        self.player.queue = deque(items)
        await interaction.response.send_message("🔀 Đã xáo trộn hàng chờ.", ephemeral=True)

    @discord.ui.button(emoji="⏹️", style=discord.ButtonStyle.danger)
    async def btn_stop(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._check_vc(interaction):
            return
        self.player.queue.clear()
        self.player.loop_one = False
        self.player.loop_queue = False
        self.player.current = None
        self.player.cancel_idle()
        self.player.cancel_lyrics()
        if self.player.voice:
            await self.player.voice.disconnect(force=True)
        self.player.cog.players.pop(self.player.guild.id, None)
        await interaction.response.send_message("⏹️ Đã dừng nhạc và rời kênh thoại.", ephemeral=True)

    @discord.ui.button(emoji="📜", style=discord.ButtonStyle.secondary)
    async def btn_queue(self, interaction: discord.Interaction, button: discord.ui.Button):
        lines = []
        if self.player.current:
            lines.append(f"**Đang phát:** {self.player.current.title} `[{fmt_duration(self.player.current.duration)}]`")
        if self.player.queue:
            for i, t in enumerate(list(self.player.queue)[:10], start=1):
                lines.append(f"`{i}.` {t.title} `[{fmt_duration(t.duration)}]`")
            if len(self.player.queue) > 10:
                lines.append(f"... và {len(self.player.queue) - 10} bài khác")
        text = "\n".join(lines) if lines else "Hàng chờ đang trống."
        await interaction.response.send_message(text[:2000], ephemeral=True)

    @discord.ui.button(emoji="🎤", label="Lyric", style=discord.ButtonStyle.success)
    async def btn_live_lyric(self, interaction: discord.Interaction, button: discord.ui.Button):
        track = self.player.current
        if not track:
            return await interaction.response.send_message("❌ Hiện không có bài nào đang phát.", ephemeral=True)
        await interaction.response.defer()
        data = await self.player.cog._fetch_lrclib(track.title, track.duration)
        if not data:
            return await interaction.followup.send(f"❌ Không tìm thấy lời bài hát cho `{self.player.cog._clean_song_query(track.title)}`.", ephemeral=True)

        title = f"🎤 {data['track']}" + (f" — {data['artist']}" if data["artist"] else "")
        synced = data.get("synced") or ""
        parsed = parse_lrc(synced) if synced else []
        if not parsed:
            plain = data.get("plain") or "Không có nội dung lời bài hát."
            embed = discord.Embed(
                title=title[:256],
                description=plain[:3950] + ("\n..." if len(plain) > 3950 else ""),
                color=discord.Color.blurple(),
            )
            embed.set_footer(text="Bài này chưa có timestamp đồng bộ theo nhạc.")
            return await interaction.followup.send(embed=embed)

        self.player.cancel_lyrics()
        pos = self.player.elapsed_seconds()
        embed = self.player._build_lyric_embed(title, parsed, pos, track.duration)
        msg = await interaction.followup.send(embed=embed, wait=True)
        self.player.lyrics_task = asyncio.create_task(self.player._run_live_lyrics(msg, track, parsed, title))


class GuildPlayer:
    """Trạng thái phát nhạc riêng cho từng server."""

    def __init__(self, cog: "MusicCog", guild: discord.Guild):
        self.cog = cog
        self.guild = guild
        self.queue: deque[Track] = deque()
        self.current: Track | None = None
        self.text_channel: discord.abc.Messageable | None = None
        self.volume = 0.5
        self.loop_one = False
        self.loop_queue = False
        self.skip_votes: set[int] = set()
        self.idle_task: asyncio.Task | None = None
        self.lock = asyncio.Lock()
        self.play_started_at: float = 0.0
        self.paused_at: float = 0.0
        self.total_paused: float = 0.0
        self.lyrics_task: asyncio.Task | None = None
        self.manual_skip: bool = False
        self.fast_fail_streak: int = 0

    @property
    def voice(self) -> discord.VoiceClient | None:
        return self.guild.voice_client

    def cancel_idle(self):
        if self.idle_task and not self.idle_task.done():
            self.idle_task.cancel()
        self.idle_task = None

    def cancel_lyrics(self):
        if self.lyrics_task and not self.lyrics_task.done():
            self.lyrics_task.cancel()
        self.lyrics_task = None

    def mark_paused(self):
        if self.paused_at <= 0.0:
            self.paused_at = time.monotonic()

    def mark_resumed(self):
        if self.paused_at > 0.0:
            self.total_paused += time.monotonic() - self.paused_at
            self.paused_at = 0.0

    def elapsed_seconds(self) -> float:
        if self.play_started_at <= 0.0:
            return 0.0
        now = self.paused_at if self.paused_at > 0.0 else time.monotonic()
        return max(0.0, now - self.play_started_at - self.total_paused)

    @staticmethod
    def _build_lyric_embed(title: str, parsed: list[tuple[float, str]], pos: float, duration) -> discord.Embed:
        idx = -1
        for i, (ts, _) in enumerate(parsed):
            if ts <= pos + 0.3:
                idx = i
            else:
                break
        if idx < 0:
            start, end = 0, min(len(parsed), 7)
        else:
            start = max(0, idx - 2)
            end = min(len(parsed), idx + 5)

        out = []
        for i in range(start, end):
            line = parsed[i][1]
            if i == idx:
                out.append(f"▶️ **{line}**")
            else:
                out.append(line)

        embed = discord.Embed(
            title=title[:256],
            description="\n".join(out) if out else "♪",
            color=discord.Color.green(),
        )
        total_str = fmt_duration(duration)
        embed.set_footer(text=f"⏱️ {fmt_duration(pos)} / {total_str} • Tự động đồng bộ theo nhạc")
        return embed

    async def _run_live_lyrics(self, msg: discord.Message, track: Track, parsed: list[tuple[float, str]], title: str):
        last_idx = -2
        try:
            while self.current is track and self.voice and self.voice.is_connected():
                if self.voice.is_paused():
                    await asyncio.sleep(1.5)
                    continue
                pos = self.elapsed_seconds()
                idx = -1
                for i, (ts, _) in enumerate(parsed):
                    if ts <= pos + 0.3:
                        idx = i
                    else:
                        break
                if idx != last_idx:
                    last_idx = idx
                    embed = self._build_lyric_embed(title, parsed, pos, track.duration)
                    try:
                        await msg.edit(embed=embed)
                    except discord.HTTPException:
                        break
                next_ts = parsed[idx + 1][0] if idx + 1 < len(parsed) else (pos + 5.0)
                wait_sec = max(1.2, min(4.0, next_ts - pos))
                await asyncio.sleep(wait_sec)
        except asyncio.CancelledError:
            pass
        finally:
            try:
                embed = msg.embeds[0] if msg.embeds else discord.Embed(title=title[:256])
                embed.color = discord.Color.dark_grey()
                embed.set_footer(text="✅ Đã kết thúc phần đồng bộ lời bài hát.")
                await msg.edit(embed=embed)
            except Exception:
                pass

    def schedule_idle_disconnect(self):
        self.cancel_idle()
        if self.cog.is_247(self.guild.id):
            return
        self.idle_task = asyncio.create_task(self._idle_disconnect())

    async def _idle_disconnect(self):
        try:
            await asyncio.sleep(IDLE_DISCONNECT_AFTER)
            if self.voice and not self.voice.is_playing() and not self.voice.is_paused():
                await self._announce("👋 Không có gì để phát, mình rời kênh thoại.")
                await self.voice.disconnect(force=True)
                self.cog.players.pop(self.guild.id, None)
        except asyncio.CancelledError:
            pass

    async def _announce(self, text: str):
        if self.text_channel:
            try:
                await self.text_channel.send(text)
            except discord.HTTPException:
                pass

    def start_next(self, error: Exception | None = None):
        """Callback của VoiceClient.play(), chạy trên thread khác nên phải đẩy coroutine qua loop chính."""
        if error:
            print(f"[music] loi phat nhac: {error}")
        fut = asyncio.run_coroutine_threadsafe(self._play_next(error), self.cog.bot.loop)
        try:
            fut.result()
        except Exception as e:  # noqa: BLE001
            print(f"[music] loi callback: {e!r}")

    async def _play_next(self, error: Exception | None):
        async with self.lock:
            self.skip_votes.clear()
            elapsed = (time.monotonic() - self.play_started_at) if self.play_started_at else 999.0
            failed_fast = (self.current is not None) and (not self.manual_skip) and (elapsed < 3.0)
            self.manual_skip = False

            will_loop_one = self.loop_one and self.current is not None and not error and not failed_fast
            will_loop_queue = (not will_loop_one) and self.loop_queue and self.current is not None and not error and not failed_fast
            will_loop = will_loop_one or will_loop_queue

            if not will_loop and self.current and self.current.temp_path and os.path.exists(self.current.temp_path):
                try:
                    os.remove(self.current.temp_path)
                except Exception:
                    pass
                self.current.temp_path = None

            if error or failed_fast:
                self.fast_fail_streak += 1
                if self.fast_fail_streak >= 3:
                    self.loop_one = False
                    self.loop_queue = False
                    self.queue.clear()
                    self.current = None
                    await self._announce("⚠️ Nguồn phát liên tục bị lỗi 403/hết hạn, đã tự dừng để tránh spam.")
                    self.schedule_idle_disconnect()
                    return
                await self._announce(f"⚠️ Lỗi khi phát **{self.current.title if self.current else '?'}**, bỏ qua.")
            else:
                self.fast_fail_streak = 0

            if will_loop_one:
                if self.current.is_cache_temp and (not self.current.url or not os.path.exists(self.current.url)):
                    self.current.is_local = False
                    self.current.url = None
                elif not self.current.is_local:
                    self.current.url = None  # ép lấy link stream mới tránh hết hạn khi lặp lại
                self.queue.appendleft(self.current)
            elif will_loop_queue:
                if self.current.is_cache_temp and (not self.current.url or not os.path.exists(self.current.url)):
                    self.current.is_local = False
                    self.current.url = None
                elif not self.current.is_local:
                    self.current.url = None
                self.queue.append(self.current)

            if not self.queue:
                self.current = None
                self.schedule_idle_disconnect()
                return

            self.cancel_idle()
            while self.queue:
                cand = self.queue.popleft()
                if not cand.is_local:
                    q = cand.lazy_query or cand.webpage_url or cand.url or cand.title
                    try:
                        if cand.lazy_query or not cand.url or "googlevideo.com" in (cand.url or ""):
                            info, temp_path = await self.cog._extract_or_download(q)
                            cand = Track(info, cand.requester, is_local=bool(temp_path), temp_path=temp_path)
                    except Exception as e:
                        print(f"[music] bo qua '{q}': {e}")
                        continue
                if cand.url:
                    self.current = cand
                    break
            else:
                self.current = None
                self.schedule_idle_disconnect()
                return

            if not self.voice or not self.voice.is_connected():
                return
            try:
                self.cancel_lyrics()
                self.paused_at = 0.0
                self.total_paused = 0.0
                self.play_started_at = time.monotonic()
                self.voice.play(self.current.source(self.volume), after=self.start_next)
            except discord.ClientException as e:
                await self._announce(f"❌ Không phát được: {e}")
                asyncio.create_task(self._play_next(None))
                return
            if self.text_channel:
                try:
                    t = self.current
                    desc = f"[{t.title}]({t.webpage_url})" if t.webpage_url else f"**{t.title}**"
                    embed = discord.Embed(title="🎶 Đang phát", description=desc, color=discord.Color.blurple())
                    embed.add_field(name="Thời lượng", value=fmt_duration(t.duration), inline=True)
                    embed.add_field(name="Yêu cầu bởi", value=t.requester.mention, inline=True)
                    if t.thumbnail:
                        embed.set_thumbnail(url=t.thumbnail)
                    await self.text_channel.send(embed=embed, view=MusicControlView(self))
                except discord.HTTPException:
                    pass

    async def enqueue(self, track: Track):
        self.queue.append(track)
        if (
            self.voice
            and self.voice.is_connected()
            and not self.voice.is_playing()
            and not self.voice.is_paused()
            and not self.lock.locked()
        ):
            await self._play_next(None)

    async def enqueue_many(self, tracks: list[Track]):
        self.queue.extend(tracks)
        if (
            self.voice
            and self.voice.is_connected()
            and not self.voice.is_playing()
            and not self.voice.is_paused()
            and not self.lock.locked()
        ):
            await self._play_next(None)


class MusicCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.players: dict[int, GuildPlayer] = {}
        self.always_on_guilds: set[int] = set()
        self.cookie_files = _discover_cookie_files()
        self.cookie_index = 0
        self._init_ytdl()
        self._http: aiohttp.ClientSession | None = None
        self.spotify: spotify_utils.SpotifyClient | None = None

    async def cog_load(self):
        self._http = aiohttp.ClientSession()
        self.spotify = spotify_utils.SpotifyClient(self._http)

    async def cog_check(self, ctx):
        if self.ytdl is None:
            await ctx.send(
                "❌ Chưa cài `yt-dlp`. Chạy `pip install yt-dlp PyNaCl` trên máy chạy bot rồi khởi động lại."
            )
            return False
        return True

    def _is_owner(self, ctx) -> bool:
        if self.bot.owner_id is not None and ctx.author.id == self.bot.owner_id:
            return True
        if self.bot.owner_ids is not None and ctx.author.id in self.bot.owner_ids:
            return True
        return False

    def is_247(self, guild_id: int) -> bool:
        return guild_id in self.always_on_guilds

    def get_player(self, guild: discord.Guild) -> GuildPlayer:
        if guild.id not in self.players:
            self.players[guild.id] = GuildPlayer(self, guild)
        return self.players[guild.id]

    async def cog_unload(self):
        if self._http:
            await self._http.close()
        for p in self.players.values():
            p.cancel_idle()
            if p.voice:
                await p.voice.disconnect(force=True)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        # Tự rời kênh nếu bot bị bỏ lại một mình
        if member.bot:
            return
        vc = member.guild.voice_client
        if not vc or not vc.channel:
            return
        humans = [m for m in vc.channel.members if not m.bot]
        if not humans and not self.is_247(member.guild.id):
            player = self.players.get(member.guild.id)
            if player:
                player.schedule_idle_disconnect()

    def _init_ytdl(self):
        if not yt_dlp:
            self.ytdl = None
            self.ytdl_flat = None
            return
        cookie = self.cookie_files[self.cookie_index] if self.cookie_files else None
        opts = _build_ytdl_opts(cookie)
        self.ytdl = yt_dlp.YoutubeDL(opts)
        self.ytdl_flat = yt_dlp.YoutubeDL({**opts, "extract_flat": "in_playlist"})

    def _rotate_cookie(self) -> bool:
        if len(self.cookie_files) <= 1:
            return False
        self.cookie_index = (self.cookie_index + 1) % len(self.cookie_files)
        self._init_ytdl()
        print(f"[music] da chuyen sang cookie: {os.path.basename(self.cookie_files[self.cookie_index])}")
        return True

    async def _yt_oembed_title(self, url: str) -> str | None:
        if not self._http:
            return None
        try:
            async with self._http.get("https://www.youtube.com/oembed", params={"url": url, "format": "json"}, timeout=aiohttp.ClientTimeout(total=6)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data.get("title")
        except Exception:
            pass
        return None

    async def _extract_or_download(self, query: str) -> tuple[dict, str | None]:
        info = await self._extract(query)
        webpage = info.get("webpage_url") or ""
        duration = info.get("duration") or 0
        # Với YouTube (<= 15 phút), tải file tạm về .audio_cache để ffmpeg không bị lỗi 403/lag
        if ("youtube.com" in webpage or "youtu.be" in webpage or "googlevideo.com" in (info.get("url") or "")) and (not duration or duration <= 900):
            try:
                os.makedirs(AUDIO_CACHE_DIR, exist_ok=True)
                cookie = self.cookie_files[self.cookie_index] if self.cookie_files else None
                dl_opts = _build_ytdl_opts(cookie)
                dl_opts["outtmpl"] = os.path.join(AUDIO_CACHE_DIR, f"%(id)s_{int(time.time() * 1000)}.%(ext)s")
                target_url = webpage or query
                loop = asyncio.get_running_loop()
                def _do_dl():
                    with yt_dlp.YoutubeDL(dl_opts) as ydl:
                        d_info = ydl.extract_info(target_url, download=True)
                        if "entries" in d_info:
                            d_info = [e for e in d_info["entries"] if e][0]
                        return d_info, ydl.prepare_filename(d_info)
                d_info, fname = await loop.run_in_executor(None, _do_dl)
                if fname and os.path.exists(fname):
                    d_info["url"] = fname
                    return d_info, fname
            except Exception as e:
                print(f"[music] tai tam that bai, thu stream truc tiep: {e}")
        return info, None

    async def _extract(self, query: str) -> dict:
        # Hỗ trợ link file âm thanh trực tiếp (.mp3, .wav, .ogg, .m4a, ...)
        clean_path = query.split("?", 1)[0].lower()
        if query.startswith(("http://", "https://")) and clean_path.endswith(AUDIO_EXTS):
            name = os.path.basename(clean_path) or "Audio Link"
            return {"title": name, "url": query, "webpage_url": query}

        loop = asyncio.get_running_loop()
        attempts = max(1, len(self.cookie_files))
        last_err = None
        info = None
        for attempt in range(attempts):
            try:
                info = await loop.run_in_executor(None, lambda: self.ytdl.extract_info(query, download=False))
                break
            except Exception as e:
                last_err = e
                err_l = str(e).lower()
                is_auth_err = any(k in err_l for k in ("not a bot", "sign in", "cookies", "403", "requested format is not available"))
                if is_auth_err and attempt + 1 < attempts and self._rotate_cookie():
                    continue
                if is_auth_err:
                    if not query.startswith(("http://", "https://", "scsearch:")):
                        info = await loop.run_in_executor(None, lambda: self.ytdl.extract_info(f"scsearch:{query}", download=False))
                        break
                    elif "youtube.com" in query or "youtu.be" in query:
                        title = await self._yt_oembed_title(query)
                        if title:
                            info = await loop.run_in_executor(None, lambda: self.ytdl.extract_info(f"scsearch:{title}", download=False))
                            break
                raise last_err
        if "entries" in info:  # kết quả tìm kiếm -> lấy video đầu tiên
            entries = [e for e in info["entries"] if e]
            if not entries:
                raise ValueError("Không tìm thấy kết quả nào.")
            info = entries[0]
        return info

    async def _ensure_voice(self, ctx) -> discord.VoiceClient | None:
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.send("❌ Bạn cần vào một kênh thoại trước.")
            return None
        channel = ctx.author.voice.channel
        if ctx.voice_client is None:
            try:
                return await channel.connect(self_deaf=True)
            except asyncio.TimeoutError:
                await ctx.send("❌ Kết nối kênh thoại thất bại (hết thời gian chờ).")
                return None
            except discord.ClientException as e:
                await ctx.send(f"❌ Không vào được kênh thoại: {e}")
                return None
        if ctx.voice_client.channel != channel:
            player = self.players.get(ctx.guild.id)
            is_busy = (
                ctx.voice_client.is_playing()
                or ctx.voice_client.is_paused()
                or (player is not None and (player.current is not None or len(player.queue) > 0))
            )
            if is_busy:
                await ctx.send(
                    f"😎 Từ chối kéo qua phòng khác — **because I'm popular**! "
                    f"Đợi mình phát hết nhạc ở **{ctx.voice_client.channel.name}** đã nhé."
                )
                return None
            await ctx.voice_client.move_to(channel)
        if ctx.guild.me.voice and not ctx.guild.me.voice.self_deaf:
            await ctx.guild.change_voice_state(channel=channel, self_deaf=True)
        return ctx.voice_client

    @commands.hybrid_command(name="join", aliases=["j"])
    async def join(self, ctx):
        """Cho bot vào kênh thoại bạn đang ở"""
        vc = await self._ensure_voice(ctx)
        if vc:
            await ctx.send(f"✅ Đã vào kênh **{vc.channel.name}**.")

    @commands.hybrid_command(name="play", aliases=["p"])
    async def play(self, ctx, *, query: str):
        """Phát nhạc từ tên bài hát, link YouTube hoặc link Spotify. VD: play nghe gì đây"""
        vc = await self._ensure_voice(ctx)
        if not vc:
            return
        player = self.get_player(ctx.guild)
        player.text_channel = ctx.channel

        if not query.startswith(("http://", "https://")):
            folder_path = self._find_folder(query)
            if folder_path:
                return await self._queue_folder(ctx, player, folder_path)

        if spotify_utils.parse_url(query):
            return await self._play_spotify(ctx, player, query)

        msg = await ctx.send(f"🔎 Đang tìm `{query}`...")
        await self._queue_one(ctx, player, query, msg)

    async def _queue_one(self, ctx, player: "GuildPlayer", query: str, msg):
        """Tìm 1 bài hoặc cả playlist (YouTube/SoundCloud) và thêm vào hàng chờ theo đúng thứ tự."""
        clean_path = query.split("?", 1)[0].lower()
        if query.startswith(("http://", "https://")) and not clean_path.endswith(AUDIO_EXTS) and self.ytdl_flat:
            try:
                loop = asyncio.get_running_loop()
                flat_info = await loop.run_in_executor(None, lambda: self.ytdl_flat.extract_info(query, download=False))
                if flat_info and "entries" in flat_info:
                    entries = [e for e in flat_info["entries"] if e]
                    if len(entries) > 1 or flat_info.get("_type") == "playlist":
                        pl_title = flat_info.get("title") or "Playlist"
                        item_queries = []
                        for e in entries:
                            u = e.get("webpage_url") or e.get("url")
                            if u and not u.startswith(("http://", "https://")) and e.get("id"):
                                u = f"https://www.youtube.com/watch?v={e['id']}"
                            item_queries.append(u or e.get("title"))
                        item_queries = [q for q in item_queries if q]
                        if not item_queries:
                            await msg.edit(content="❌ Playlist trống hoặc không đọc được.")
                            return False

                        tracks = [
                            Track({"title": iq, "webpage_url": iq if iq.startswith("http") else ""}, ctx.author, lazy_query=iq)
                            for iq in item_queries
                        ]
                        await player.enqueue_many(tracks)
                        await msg.edit(content=f"📜 Playlist **{pl_title}**: đã nạp **{len(item_queries)}** bài vào hàng chờ.")
                        return True
            except Exception:
                pass  # fallback về xử lý 1 bài bên dưới

        try:
            info = await self._extract(query)
        except Exception as e:  # noqa: BLE001
            await msg.edit(content=f"❌ Không tìm/phát được `{query}`.\nLý do: `{type(e).__name__}: {e}`")
            return False
        track = Track(info, ctx.author)
        if not track.url:
            await msg.edit(content=f"❌ Không lấy được link phát cho `{query}` (có thể bị chặn khu vực).")
            return False
        await player.enqueue(track)
        pos = len(player.queue) if player.current else 0
        if pos:
            await msg.edit(
                content=f"➕ Đã thêm vào hàng chờ (#{pos}): **{track.title}** `[{fmt_duration(track.duration)}]`"
            )
        else:
            await msg.delete()  # sẽ có tin "Đang phát" riêng từ _play_next
        return True

    async def _play_spotify(self, ctx, player: "GuildPlayer", url: str):
        """Link Spotify: lấy tên bài qua API Spotify rồi tìm & phát bài tương ứng trên YouTube
        (Spotify không cho phát trực tiếp âm thanh qua bot)."""
        kind, _ = spotify_utils.parse_url(url)
        msg = await ctx.send("🔎 Đang lấy thông tin từ Spotify...")
        try:
            queries = await self.spotify.resolve(url)
        except spotify_utils.SpotifyConfigError:
            return await msg.edit(
                content=(
                    "❌ Bot chưa được cấu hình để đọc link Spotify.\n"
                    "Cần đặt biến môi trường `SPOTIFY_CLIENT_ID` và `SPOTIFY_CLIENT_SECRET` "
                    "(lấy miễn phí tại https://developer.spotify.com/dashboard), rồi khởi động lại bot."
                )
            )
        except spotify_utils.SpotifyAPIError as e:
            return await msg.edit(content=f"❌ Không đọc được link Spotify.\nLý do: `{e}`")

        if not queries:
            return await msg.edit(content="❌ Không tìm thấy bài hát nào trong link này.")

        if kind == "track":
            return await self._queue_one(ctx, player, queries[0], msg)

        label = "album" if kind == "album" else "playlist"
        note = f" (giới hạn {spotify_utils.MAX_ITEMS} bài đầu)" if len(queries) >= spotify_utils.MAX_ITEMS else ""
        await msg.edit(content=f"🎧 Tìm thấy {len(queries)} bài trong {label} Spotify{note}, đang thêm vào hàng chờ...")

        tracks = [Track({"title": q, "webpage_url": ""}, ctx.author, lazy_query=q) for q in queries]
        await player.enqueue_many(tracks)
        await msg.edit(content=f"🎧 Đã nạp **{len(queries)}** bài từ {label} Spotify vào hàng chờ.")

    @commands.hybrid_command(name="skip", aliases=["s", "next"])
    async def skip(self, ctx):
        """Bỏ qua bài đang phát. Nếu có >2 người trong kênh thì cần quá nửa vote."""
        vc = ctx.voice_client
        if not vc or not (vc.is_playing() or vc.is_paused()):
            return await ctx.send("❌ Hiện không phát bài nào.")
        player = self.get_player(ctx.guild)
        humans = [m for m in vc.channel.members if not m.bot]

        if len(humans) <= 2 or ctx.author.id == player.current.requester.id:
            player.manual_skip = True
            vc.stop()
            return await ctx.send("⏭️ Đã bỏ qua.")

        player.skip_votes.add(ctx.author.id)
        need = len(humans) // 2 + 1
        if len(player.skip_votes) >= need:
            player.manual_skip = True
            vc.stop()
            await ctx.send("⏭️ Đủ vote, đã bỏ qua.")
        else:
            await ctx.send(f"🗳️ Vote skip: {len(player.skip_votes)}/{need}")

    @commands.hybrid_command(name="pause")
    async def pause(self, ctx):
        """Tạm dừng bài đang phát"""
        vc = ctx.voice_client
        if not vc or not vc.is_playing():
            return await ctx.send("❌ Hiện không phát bài nào.")
        player = self.players.get(ctx.guild.id)
        if player:
            player.mark_paused()
        vc.pause()
        await ctx.send("⏸️ Đã tạm dừng.")

    @commands.hybrid_command(name="resume", aliases=["unpause"])
    async def resume(self, ctx):
        """Tiếp tục phát"""
        vc = ctx.voice_client
        if not vc or not vc.is_paused():
            return await ctx.send("❌ Không có bài nào đang tạm dừng.")
        player = self.players.get(ctx.guild.id)
        if player:
            player.mark_resumed()
        vc.resume()
        await ctx.send("▶️ Tiếp tục phát.")

    @commands.hybrid_command(name="stop")
    async def stop(self, ctx):
        """Dừng hẳn, xóa hàng chờ và cho bot rời kênh"""
        vc = ctx.voice_client
        if not vc:
            return await ctx.send("❌ Bot không ở trong kênh thoại nào.")
        player = self.get_player(ctx.guild)
        player.queue.clear()
        player.loop_one = False
        player.loop_queue = False
        player.current = None
        player.cancel_idle()
        vc.stop()
        await vc.disconnect(force=True)
        self.players.pop(ctx.guild.id, None)
        await ctx.send("⏹️ Đã dừng và rời kênh thoại.")

    @commands.hybrid_command(name="leave", aliases=["dc", "disconnect"])
    async def leave(self, ctx):
        """Cho bot rời kênh thoại (giữ nguyên là lệnh riêng, không xóa hàng chờ)"""
        vc = ctx.voice_client
        if not vc:
            return await ctx.send("❌ Bot không ở trong kênh thoại nào.")
        await vc.disconnect(force=True)
        player = self.players.get(ctx.guild.id)
        if player:
            player.cancel_idle()
        await ctx.send("👋 Đã rời kênh thoại.")

    @commands.hybrid_command(name="queue", aliases=["q"])
    async def queue_cmd(self, ctx):
        """Xem hàng chờ phát nhạc"""
        player = self.players.get(ctx.guild.id)
        if not player or (not player.current and not player.queue):
            return await ctx.send("Hàng chờ đang trống.")
        embed = discord.Embed(title="🎶 Hàng Chờ Phát Nhạc", color=discord.Color.blurple())
        if player.current:
            embed.add_field(
                name="Đang phát",
                value=f"**{player.current.title}** `[{fmt_duration(player.current.duration)}]` — yêu cầu bởi {player.current.requester.mention}",
                inline=False,
            )
        if player.queue:
            lines = [
                f"{i}. **{t.title}** `[{fmt_duration(t.duration)}]` — {t.requester.mention}"
                for i, t in enumerate(list(player.queue)[:10], start=1)
            ]
            extra = len(player.queue) - 10
            if extra > 0:
                lines.append(f"... và {extra} bài khác")
            embed.add_field(name="Tiếp theo", value="\n".join(lines), inline=False)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="nowplaying", aliases=["np"])
    async def nowplaying(self, ctx):
        """Xem bài đang phát"""
        player = self.players.get(ctx.guild.id)
        if not player or not player.current:
            return await ctx.send("Hiện không phát bài nào.")
        t = player.current
        desc = f"[{t.title}]({t.webpage_url})" if t.webpage_url else f"**{t.title}**"
        embed = discord.Embed(title="🎵 Đang phát", description=desc, color=discord.Color.green())
        embed.add_field(name="Thời lượng", value=fmt_duration(t.duration))
        embed.add_field(name="Yêu cầu bởi", value=t.requester.mention)
        if t.thumbnail:
            embed.set_thumbnail(url=t.thumbnail)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="volume", aliases=["vol"])
    async def volume(self, ctx, percent: int = None):
        """Xem hoặc chỉnh âm lượng (0-150). VD: volume 80"""
        player = self.get_player(ctx.guild)
        if percent is None:
            return await ctx.send(f"🔊 Âm lượng hiện tại: **{int(player.volume * 100)}%**")
        percent = max(0, min(150, percent))
        player.volume = percent / 100
        if ctx.voice_client and ctx.voice_client.source:
            ctx.voice_client.source.volume = player.volume
        await ctx.send(f"🔊 Đã chỉnh âm lượng: **{percent}%**")

    @commands.hybrid_command(name="loop")
    async def loop(self, ctx, mode: str = None):
        """Bật/tắt lặp lại (1 bài hoặc cả hàng chờ/folder). VD: t!loop, t!loop all, t!loop off"""
        player = self.get_player(ctx.guild)
        if mode is None:
            if not player.loop_one and not player.loop_queue:
                player.loop_one = True
                player.loop_queue = False
                return await ctx.send("🔂 Đã bật lặp lại **1 bài** hiện tại. (Gõ `t!loop` lần nữa hoặc `t!loop folder` để lặp cả folder/hàng chờ)")
            if player.loop_one:
                player.loop_one = False
                player.loop_queue = True
                return await ctx.send("🔁 Đã bật lặp lại **cả hàng chờ / folder**.")
            player.loop_one = False
            player.loop_queue = False
            return await ctx.send("➡️ Đã tắt lặp lại.")

        m = mode.strip().lower()
        if m in ("one", "1", "track", "song", "bai"):
            player.loop_one = True
            player.loop_queue = False
            await ctx.send("🔂 Đã bật lặp lại **1 bài** hiện tại.")
        elif m in ("all", "queue", "folder", "playlist", "q", "hangcho"):
            player.loop_one = False
            player.loop_queue = True
            await ctx.send("🔁 Đã bật lặp lại **cả hàng chờ / folder**.")
        elif m in ("off", "none", "tat", "0", "stop"):
            player.loop_one = False
            player.loop_queue = False
            await ctx.send("➡️ Đã tắt lặp lại.")
        else:
            await ctx.send("❌ Chế độ không hợp lệ. Dùng: `t!loop` (xoay vòng), `t!loop 1`, `t!loop folder` (hoặc `all`), `t!loop off`.")

    @commands.hybrid_command(name="shuffle")
    async def shuffle(self, ctx):
        """Xáo trộn thứ tự hàng chờ"""
        import random

        player = self.players.get(ctx.guild.id)
        if not player or len(player.queue) < 2:
            return await ctx.send("❌ Hàng chờ cần ít nhất 2 bài để xáo trộn.")
        items = list(player.queue)
        random.shuffle(items)
        player.queue = deque(items)
        await ctx.send("🔀 Đã xáo trộn hàng chờ.")

    @commands.command(name="24/7", aliases=["247", "stay"])
    async def stay_247(self, ctx):
        """Bật/tắt chế độ 24/7 giữ kênh thoại (chỉ Owner)"""
        admin_cog = self.bot.get_cog("BotAdminCog")
        is_prem = bool(admin_cog and admin_cog.is_premium(ctx.author.id))
        if not self._is_owner(ctx) and not is_prem:
            return await ctx.send("👑 Tính năng **24/7** dành riêng cho **Owner** hoặc thành viên **Bot Premium** (`t!premiuminfo`).")

        gid = ctx.guild.id
        if gid in self.always_on_guilds:
            self.always_on_guilds.remove(gid)
            player = self.players.get(gid)
            if player and player.voice and not player.voice.is_playing() and not player.voice.is_paused():
                player.schedule_idle_disconnect()
            return await ctx.send("⏹️ Đã tắt chế độ **24/7**.")

        self.always_on_guilds.add(gid)
        player = self.get_player(ctx.guild)
        player.cancel_idle()
        if ctx.voice_client is None and ctx.author.voice and ctx.author.voice.channel:
            await self._ensure_voice(ctx)
        await ctx.send("♾️ Đã bật chế độ **24/7** — bot sẽ giữ kênh thoại kể cả khi không phát nhạc hoặc mọi người rời đi.")

    def _find_folder(self, folder_name: str) -> str | None:
        safe = os.path.basename(folder_name.strip().strip("/\\"))
        if not safe or safe in (".", ".."):
            return None
        for base in (MUSIC_DIR, _ROOT):
            candidate = os.path.join(base, safe)
            if os.path.isdir(candidate):
                return candidate
        return None

    @commands.hybrid_command(name="folders", aliases=["listfolders"])
    async def list_folders(self, ctx):
        """Liệt kê các thư mục nhạc có sẵn trong music/"""
        os.makedirs(MUSIC_DIR, exist_ok=True)
        found = []
        for entry in sorted(os.listdir(MUSIC_DIR)):
            full = os.path.join(MUSIC_DIR, entry)
            if os.path.isdir(full):
                cnt = sum(1 for f in os.listdir(full) if f.lower().endswith(AUDIO_EXTS))
                found.append(f"📁 **{entry}** ({cnt} bài)")
        if not found:
            return await ctx.send("📂 Thư mục `music/` đang trống. Tạo thư mục con (VD: `music/phonk/`) và bỏ file `.mp3`/`.wav` vào rồi dùng `t!playfolder phonk`.")
        await ctx.send("**Danh sách thư mục nhạc (`music/`):**\n" + "\n".join(found))

    @commands.hybrid_command(name="playfolder", aliases=["pf", "folder"])
    async def playfolder(self, ctx, *, folder_name: str):
        """Phát tất cả nhạc trong một thư mục (VD: playfolder hi hoặc playfolder hi loop)"""
        vc = await self._ensure_voice(ctx)
        if not vc:
            return

        want_loop = False
        raw_name = folder_name.strip()
        folder_path = self._find_folder(raw_name)
        if not folder_path:
            parts = raw_name.split()
            if len(parts) >= 2 and parts[-1].lower() in ("loop", "-loop", "--loop"):
                candidate = " ".join(parts[:-1])
                folder_path = self._find_folder(candidate)
                if folder_path:
                    want_loop = True
            elif len(parts) >= 2 and parts[0].lower() in ("loop", "-loop", "--loop"):
                candidate = " ".join(parts[1:])
                folder_path = self._find_folder(candidate)
                if folder_path:
                    want_loop = True

        if not folder_path:
            return await ctx.send(f"❌ Không tìm thấy thư mục `{folder_name}` trong `music/`. Dùng `t!folders` để xem danh sách.")

        player = self.get_player(ctx.guild)
        player.text_channel = ctx.channel
        if want_loop:
            player.loop_one = False
            player.loop_queue = True
        await self._queue_folder(ctx, player, folder_path)
        if want_loop:
            await ctx.send(f"🔁 Đã bật lặp lại cả folder `{os.path.basename(folder_path)}`.")

    async def _queue_folder(self, ctx, player: "GuildPlayer", folder_path: str):
        files = sorted(
            f for f in os.listdir(folder_path)
            if os.path.isfile(os.path.join(folder_path, f)) and f.lower().endswith(AUDIO_EXTS)
        )
        if not files:
            return await ctx.send(f"❌ Thư mục `{os.path.basename(folder_path)}` không có file nhạc hợp lệ.")

        tracks = [
            Track(
                {"title": os.path.splitext(fname)[0], "url": os.path.join(folder_path, fname), "webpage_url": ""},
                ctx.author,
                is_local=True,
            )
            for fname in files
        ]
        await player.enqueue_many(tracks)

        await ctx.send(f"📁 Đã thêm **{len(files)}** bài từ playlist `{os.path.basename(folder_path)}` vào hàng chờ.")

    async def _fetch_lrclib(self, query: str, duration: float | None = None) -> dict | None:
        clean_q = self._clean_song_query(query)
        try:
            async with self._http.get(
                "https://lrclib.net/api/search",
                params={"q": clean_q},
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                if resp.status != 200:
                    return None
                items = await resp.json()
        except Exception:
            return None

        best_synced = None
        best_plain = None
        for item in items:
            synced = (item.get("syncedLyrics") or "").strip()
            plain = (item.get("plainLyrics") or "").strip()
            if synced and best_synced is None:
                best_synced = item
                if duration and item.get("duration") and abs(float(item["duration"]) - float(duration)) <= 15:
                    break
            elif synced and duration and item.get("duration") and abs(float(item["duration"]) - float(duration)) <= 15:
                best_synced = item
                break
            if plain and best_plain is None:
                best_plain = item

        chosen = best_synced or best_plain
        if not chosen:
            return None
        return {
            "track": chosen.get("trackName") or clean_q,
            "artist": chosen.get("artistName") or "",
            "synced": (chosen.get("syncedLyrics") or "").strip(),
            "plain": (chosen.get("plainLyrics") or "").strip(),
        }

    @staticmethod
    def _clean_song_query(raw: str) -> str:
        s = re.sub(r"\([^)]*(official|lyric|audio|video|mv|slowed|reverb|speed up|remix)[^)]*\)", "", raw, flags=re.I)
        s = re.sub(r"\[[^\]]*\]", "", s)
        s = re.sub(r"\s+", " ", s).strip(" -–|")
        return s or raw

    @commands.hybrid_command(name="lyric", aliases=["lyrics", "loi"])
    async def lyric(self, ctx, *, query: str = None):
        """Tìm lời bài hát (bỏ trống để tìm bài đang phát)"""
        if not query:
            player = self.players.get(ctx.guild.id)
            if not player or not player.current:
                return await ctx.send("❌ Nhập tên bài hát hoặc phát nhạc trước. VD: `t!lyric đầu đường xó chợ`")
            query = player.current.title

        clean_q = self._clean_song_query(query)
        msg = await ctx.send(f"🔎 Đang tìm lời bài hát cho `{clean_q}`...")

        track_name = clean_q
        artist_name = ""
        lyrics_text = None

        try:
            async with self._http.get(
                "https://lrclib.net/api/search",
                params={"q": clean_q},
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                if resp.status == 200:
                    items = await resp.json()
                    for item in items:
                        plain = (item.get("plainLyrics") or "").strip()
                        synced = (item.get("syncedLyrics") or "").strip()
                        if plain:
                            lyrics_text = plain
                        elif synced:
                            lyrics_text = re.sub(r"\[\d{2}:\d{2}\.\d{2,3}\]\s*", "", synced)
                        if lyrics_text:
                            track_name = item.get("trackName") or clean_q
                            artist_name = item.get("artistName") or ""
                            break
        except Exception as e:
            return await msg.edit(content=f"❌ Lỗi khi tìm lời bài hát: `{e}`")

        if not lyrics_text:
            return await msg.edit(content=f"❌ Không tìm thấy lời bài hát cho `{clean_q}`.")

        title = f"🎤 {track_name}" + (f" — {artist_name}" if artist_name else "")
        if len(lyrics_text) <= 4000:
            embed = discord.Embed(title=title[:256], description=lyrics_text, color=discord.Color.blurple())
            await msg.edit(content=None, embed=embed)
        else:
            embed = discord.Embed(title=title[:256], description=lyrics_text[:3950] + "\n...", color=discord.Color.blurple())
            await msg.edit(content=None, embed=embed)


async def setup(bot):
    await bot.add_cog(MusicCog(bot))
