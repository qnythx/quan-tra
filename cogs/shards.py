"""Cog xem thông tin shard & độ trễ từng shard cho bot Quán Trà."""

import discord
from discord.ext import commands


class ShardsCog(commands.Cog, name="Shards"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="shards", aliases=["shard", "shardinfo"])
    async def shards_cmd(self, ctx: commands.Context):
        """Xem trạng thái shard, ping từng shard và số server mỗi shard."""
        is_sharded = isinstance(self.bot, commands.AutoShardedBot)
        avg_ms = round(self.bot.latency * 1000) if self.bot.latency else 0
        total_guilds = len(self.bot.guilds)

        if not is_sharded:
            embed = discord.Embed(
                title="🧩 Trạng thái Sharding",
                description=(
                    f"Bot hiện đang chạy chế độ **1 kết nối (`commands.Bot`)** — chưa bật `AutoShardedBot`.\n\n"
                    f"• **Độ trễ:** `{avg_ms} ms`\n"
                    f"• **Số server:** `{total_guilds}` *(Discord chỉ bắt buộc sharding từ 2.500 server)*\n"
                    f"• **Để bật sharding:** đổi `commands.Bot(...)` sang `commands.AutoShardedBot(..., shard_count=2)` trong file chạy chính rồi restart bot."
                ),
                color=discord.Color.orange(),
            )
            embed.set_footer(text=f"Yêu cầu bởi {ctx.author.display_name}")
            return await ctx.send(embed=embed)

        # Đếm số server theo từng shard
        guild_counts: dict[int, int] = {}
        for g in self.bot.guilds:
            sid = g.shard_id if g.shard_id is not None else 0
            guild_counts[sid] = guild_counts.get(sid, 0) + 1

        cur_shard = ctx.guild.shard_id if ctx.guild and ctx.guild.shard_id is not None else None
        latencies = dict(self.bot.latencies) if getattr(self.bot, "latencies", None) else {}
        shard_ids = sorted(set(latencies.keys()) | set(guild_counts.keys()))

        lines = []
        for sid in shard_ids:
            lat = latencies.get(sid, 0.0)
            ms = round(lat * 1000)
            dot = "🟢" if ms < 150 else ("🟡" if ms < 350 else "🔴")
            mark = " *(server này)*" if cur_shard == sid else ""
            lines.append(f"{dot} **Shard #{sid}**{mark} — `{ms} ms` • `{guild_counts.get(sid, 0)}` server")

        embed = discord.Embed(
            title=f"🧩 Trạng thái Sharding ({len(shard_ids)} shard)",
            description="\n".join(lines) if lines else "Chưa có dữ liệu shard.",
            color=discord.Color.green(),
        )
        embed.add_field(name="Ping trung bình", value=f"`{avg_ms} ms`", inline=True)
        embed.add_field(name="Tổng server", value=f"`{total_guilds}`", inline=True)
        embed.set_footer(text=f"AutoShardedBot • Yêu cầu bởi {ctx.author.display_name}")
        await ctx.send(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(ShardsCog(bot))
