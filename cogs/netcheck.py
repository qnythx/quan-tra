"""Kiểm tra HTTP status, chuỗi redirect link rút gọn và IP/DNS."""
from __future__ import annotations

import asyncio
import ipaddress
import socket
import urllib.parse

import aiohttp
import discord
from discord.ext import commands

DARK = 0x2B2D31
BLOCKED_DOMAINS = {"link4m.com", "link4m.org", "link4m.co", "yeumoney.com", "ouo.io", "ouo.press"}


def _is_private_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
    except ValueError:
        return True


def _resolve_host(host: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, None)
        ips = sorted({x[4][0] for x in infos})
        return ips
    except Exception:
        return []


class NetCheckCog(commands.Cog, name="NetCheck"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="net", aliases=["checklink", "dns"])
    async def net(self, ctx: commands.Context, target: str) -> None:
        """Kiểm tra HTTP status, chuỗi redirect link rút gọn và IP/DNS."""
        raw = target.strip()
        if not raw.startswith(("http://", "https://")):
            url = "https://" + raw
        else:
            url = raw

        parsed = urllib.parse.urlparse(url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in ("http", "https") or not host:
            return await ctx.reply("URL hoặc domain không hợp lệ.", mention_author=False)
        if host == "localhost" or host.endswith(".local"):
            return await ctx.reply("Không kiểm tra địa chỉ nội bộ.", mention_author=False)

        ips = await asyncio.to_thread(_resolve_host, host)
        if not ips:
            return await ctx.reply(f"Không phân giải được DNS cho `{host}`.", mention_author=False)
        if any(_is_private_ip(ip) for ip in ips):
            return await ctx.reply("Đã chặn địa chỉ IP nội bộ.", mention_author=False)

        lines = [
            f"Host: `{host}`",
            f"IP: " + ", ".join(f"`{ip}`" for ip in ips[:4]),
        ]

        if any(host == d or host.endswith("." + d) for d in BLOCKED_DOMAINS):
            lines.append("Lưu ý: trang vượt link (CAPTCHA/JS) không lần đích thật bằng HTTP thường được.")
            embed = discord.Embed(title="Kiểm tra mạng", description="\n".join(lines), color=DARK)
            return await ctx.reply(embed=embed, mention_author=False)

        hops = []
        status_txt = "không kết nối được"
        cur = url
        try:
            async with aiohttp.ClientSession(headers={"User-Agent": "Mozilla/5.0"}) as s:
                for _ in range(6):
                    async with s.get(cur, allow_redirects=False, timeout=8) as r:
                        status_txt = f"HTTP `{r.status}`"
                        loc = r.headers.get("Location")
                        if r.status in (301, 302, 303, 307, 308) and loc:
                            nxt = urllib.parse.urljoin(cur, loc)
                            hops.append(f"`{r.status}` → `{nxt[:180]}`")
                            nxt_host = (urllib.parse.urlparse(nxt).hostname or "").lower()
                            nxt_ips = await asyncio.to_thread(_resolve_host, nxt_host) if nxt_host else []
                            if any(_is_private_ip(ip) for ip in nxt_ips):
                                hops.append("*(dừng: redirect sang IP nội bộ)*")
                                break
                            cur = nxt
                        else:
                            break
        except Exception as e:
            status_txt = f"Lỗi: `{str(e)[:120]}`"

        lines.append(f"Trạng thái: **{status_txt}**")
        if hops:
            lines.append("Chuỗi redirect:\n" + "\n".join(hops))
            lines.append(f"Đích cuối: `{cur[:300]}`")
        else:
            lines.append("Không có redirect.")

        embed = discord.Embed(title="Kiểm tra mạng", description="\n".join(lines)[:4000], color=DARK)
        await ctx.reply(embed=embed, mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(NetCheckCog(bot))
