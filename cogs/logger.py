from __future__ import annotations

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448


class LoggerCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.history_channel_id = 1557413451469422612

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        """Bất kỳ ai DM riêng cho bot (không phải owner) -> báo ngay cho owner biết."""
        if message.author.bot or message.guild is not None or message.author.id == OWNER_ID:
            return

        content = message.content.strip() or "*(không có nội dung chữ — có thể là ảnh/file đính kèm)*"
        embed = discord.Embed(
            title="📥 Có người nhắn DM riêng cho bot",
            description=content[:1500],
            color=discord.Color.purple(),
        )
        embed.add_field(name="Người gửi", value=f"{message.author} (`{message.author.id}`)", inline=False)
        if message.attachments:
            embed.add_field(name="Đính kèm", value=f"{len(message.attachments)} file", inline=False)
        embed.timestamp = message.created_at

        try:
            owner = self.bot.get_user(OWNER_ID) or await self.bot.fetch_user(OWNER_ID)
            await owner.send(embed=embed)
        except (discord.Forbidden, discord.HTTPException) as e:
            print(f"[logger] không gửi được thông báo DM cho owner: {e}")

    @commands.Cog.listener()
    async def on_command_completion(self, ctx):
        """Tự động ghi lại lịch sử command và gửi vào kênh history"""
        guild_name = ctx.guild.name if ctx.guild else "Direct Message (DM)"
        invite_url = "Khong co (DM)"

        if ctx.guild:
            try:
                invite = await ctx.channel.create_invite(max_age=300, max_uses=5, reason="Lich su lenh")
                invite_url = invite.url
            except Exception:
                invite_url = "Khong the tao invite (Thieu quyen)"

        timestamp = int(ctx.message.created_at.timestamp())

        log_entry = {
            "command": ctx.command.name,
            "prefix": ctx.prefix,
            "user_id": ctx.author.id,
            "user_name": f"{ctx.author.name}",
            "guild_id": ctx.guild.id if ctx.guild else None,
            "guild_name": guild_name,
            "invite_url": invite_url,
            "timestamp": timestamp
        }

        self.bot.command_history.append(log_entry)
        self.bot.save_data()

        try:
            hist_channel = self.bot.get_channel(self.history_channel_id) or await self.bot.fetch_channel(self.history_channel_id)
            if hist_channel:
                embed = discord.Embed(
                    title="Nhat Ky Su Dung Lenh",
                    color=discord.Color.gold()
                )
                embed.add_field(name="Lenh", value=f"`{ctx.prefix}{ctx.command.name}`", inline=True)
                embed.add_field(name="Nguoi dung", value=f"<@{ctx.author.id}> (`{ctx.author.id}`)", inline=True)
                embed.add_field(name="Server", value=guild_name, inline=False)
                embed.add_field(name="Invite", value=invite_url, inline=True)
                embed.add_field(name="Thoi gian", value=f"<t:{timestamp}:F> (<t:{timestamp}:R>)", inline=True)
                embed.set_footer(text=f"Tong nhat ky: {len(self.bot.command_history)}")
                await hist_channel.send(embed=embed)
        except Exception as e:
            print(f"Lỗi khi gửi log vào kênh history: {e}")

    @commands.command(aliases=["hist", "logs"])
    async def history(self, ctx):
        """Xem 10 lịch sử sử dụng lệnh gần nhất (Chỉ Owner)"""
        if ctx.author.id != OWNER_ID:
            return await ctx.send("Loi: Chi co Owner bot moi duoc phep xem lich su lenh!")

        if not self.bot.command_history:
            return await ctx.send("Hien tai chua co lich su lenh nao duoc luu.")

        embed = discord.Embed(
            title="Lich Su Su Dung Lenh (10 Lenh Gan Nhat)",
            color=discord.Color.gold()
        )

        recent_logs = self.bot.command_history[-10:]
        recent_logs.reverse()

        for idx, log in enumerate(recent_logs, 1):
            field_value = (
                f"**User:** <@{log['user_id']}> (`{log['user_id']}`)\n"
                f"**Server:** {log['guild_name']}\n"
                f"**Invite:** {log['invite_url']}\n"
                f"**Thoi gian:** <t:{log['timestamp']}:R>"
            )
            embed.add_field(
                name=f"{idx}. Lenh: `{log.get('prefix', 't!')}{log['command']}`",
                value=field_value,
                inline=False
            )

        embed.set_footer(text=f"Tong so nhat ky da ghi: {len(self.bot.command_history)}")
        await ctx.send(embed=embed)

    @commands.command()
    async def clear_history(self, ctx):
        """Xóa toàn bộ lịch sử sử dụng lệnh (Chỉ Owner)"""
        if ctx.author.id != OWNER_ID:
            return await ctx.send("Loi: Chi co Owner bot moi duoc phep xoa lich su!")
        
        self.bot.command_history = []
        self.bot.save_data()
        await ctx.send("Da xoa toan bo du lieu lich su lenh thanh cong.")

async def setup(bot):
    await bot.add_cog(LoggerCog(bot))
