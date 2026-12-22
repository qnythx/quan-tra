from __future__ import annotations

import asyncio
import os

import discord
from discord.ext import commands

ACTION_META = {
    "warn": ("⚠️ Bạn đã bị cảnh cáo", discord.Color.gold()),
    "kick": ("👢 Bạn đã bị kick", discord.Color.orange()),
    "ban": ("🔨 Bạn đã bị ban", discord.Color.red()),
}


class ModerationCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def _dm_member(self, member: discord.Member, action: str, reason: str, guild: discord.Guild) -> bool:
        """Cố gắng DM cho thành viên biết họ vừa bị xử lý. Trả về True nếu gửi được."""
        title, color = ACTION_META.get(action, ("📋 Thông báo", discord.Color.blurple()))
        embed = discord.Embed(title=title, description=f"Lý do: {reason}", color=color)
        embed.add_field(name="Server", value=guild.name, inline=False)
        try:
            await member.send(embed=embed)
            return True
        except (discord.Forbidden, discord.HTTPException):
            return False

    @commands.hybrid_command(aliases=["purge", "xoa"])
    @commands.has_permissions(manage_messages=True)
    async def clear(self, ctx, amount: int):
        """Xóa tin nhắn trong kênh"""
        if amount <= 0 or amount > 10000:
            return await ctx.send("Loi: So luong tin nhan xoa phai tu 1 den 10000.")

        if ctx.interaction:
            await ctx.defer(ephemeral=True)
            deleted = await ctx.channel.purge(limit=amount)
            await ctx.send(f"Da xoa thanh cong {len(deleted)} tin nhan.", ephemeral=True)
        else:
            deleted = await ctx.channel.purge(limit=amount + 1)
            msg = await ctx.send(f"Da xoa thanh cong {len(deleted) - 1} tin nhan.")
            await asyncio.sleep(3)
            await msg.delete()

    @commands.hybrid_command()
    @commands.has_permissions(manage_messages=True)
    async def say(self, ctx, *, message_text: str = None):
        """Nhại lại câu nói (và ảnh/file đính kèm, kể cả ảnh từ tin nhắn đang reply)"""
        attachments = list(ctx.message.attachments)
        if ctx.message.reference and ctx.message.reference.resolved:
            attachments += list(getattr(ctx.message.reference.resolved, "attachments", []))
        files = [await a.to_file() for a in attachments]
        if not message_text and not files:
            return await ctx.send("❌ Cần có nội dung hoặc ảnh/file đính kèm để nhái lại.")
        if not ctx.interaction:
            try:
                await ctx.message.delete()
            except Exception:
                pass
        await ctx.send(content=message_text, files=files or None)

    @commands.hybrid_command()
    @commands.has_permissions(administrator=True)
    async def warn_setup(self, ctx, max_warns: int):
        """Cài đặt số lần warn tối đa trước khi kick"""
        if max_warns <= 0:
            return await ctx.send("loi: so lan warn phai lon hon 0.")
        self.bot.warn_limits[ctx.guild.id] = max_warns
        self.bot.save_data()
        await ctx.send(f"da thiet lap: thanh vien bi warn du {max_warns} lan se tu dong bi kick.")

    @commands.hybrid_command()
    @commands.has_permissions(kick_members=True)
    async def warn(self, ctx, member: discord.Member, *, reason="khong co ly do"):
        """Cảnh cáo thành viên"""
        if member.top_role >= ctx.author.top_role and ctx.author.id != ctx.guild.owner_id:
            return await ctx.send("loi: ban khong the warn nguoi co vai tro cao hon hoac bang ban.")

        guild_id = ctx.guild.id
        user_id = member.id
        limit = self.bot.warn_limits.get(guild_id, 3)

        self.bot.warns[user_id] = self.bot.warns.get(user_id, 0) + 1
        current_warns = self.bot.warns[user_id]
        self.bot.save_data()

        dmed = await self._dm_member(member, "warn", reason, ctx.guild)
        note = "" if dmed else " *(không gửi được DM)*"
        await ctx.send(
            f"canh bao: {member.mention} da bi canh cao lan {current_warns}/{limit}. "
            f"ly do: {reason.lower()}{note}"
        )

        if current_warns >= limit:
            try:
                await member.kick(reason=f"dat gioi han warn ({limit}/{limit})")
                await ctx.send(f"thong bao: {member.mention} da bi kick tu dong vi nhan du so lan canh cao.")
                self.bot.warns[user_id] = 0
                self.bot.save_data()
            except discord.Forbidden:
                await ctx.send("loi: bot khong du quyen han (role cua bot phai cao hon role cua nguoi bi kick).")

    @commands.hybrid_command()
    @commands.has_permissions(kick_members=True)
    async def kick(self, ctx, member: discord.Member, *, reason="khong co ly do"):
        """Kick thành viên"""
        dmed = await self._dm_member(member, "kick", reason, ctx.guild)
        try:
            await member.kick(reason=reason)
            note = "" if dmed else " *(không gửi được DM)*"
            await ctx.send(f"da kick thanh cong {member.mention}. ly do: {reason.lower()}{note}")
        except discord.Forbidden:
            await ctx.send("loi: bot khong co quyen kick thanh vien nay.")

    @commands.hybrid_command()
    @commands.has_permissions(ban_members=True)
    async def ban(self, ctx, member: discord.Member, *, reason="khong co ly do"):
        """Ban thành viên"""
        dmed = await self._dm_member(member, "ban", reason, ctx.guild)
        try:
            await member.ban(reason=reason)
            note = "" if dmed else " *(không gửi được DM)*"
            await ctx.send(f"da ban thanh cong {member.mention}. ly do: {reason.lower()}{note}")
        except discord.Forbidden:
            await ctx.send("loi: bot khong co quyen ban thanh vien nay.")

    @commands.hybrid_command(name="dm")
    @commands.has_permissions(administrator=True)
    async def dm(self, ctx, user_id: int, *, message: str):
        """Gửi tin nhắn riêng (DM) tới 1 người dùng bất kỳ bằng ID. VD: dm 123456789012345678 Xin chào!"""
        try:
            user = await self.bot.fetch_user(user_id)
        except discord.NotFound:
            return await ctx.send(f"❌ Không tìm thấy người dùng có ID `{user_id}`.")
        except discord.HTTPException as e:
            return await ctx.send(f"❌ Lỗi khi tra ID: `{e}`")

        full_text = f"📩 Tin nhắn từ server {ctx.guild.name} (người gửi: {ctx.author}):\n\n{message}"
        try:
            await user.send(full_text)
        except (discord.Forbidden, discord.HTTPException):
            return await ctx.send(
                f"❌ Không gửi được DM tới **{user}** (họ có thể đã tắt nhận DM từ thành viên server)."
            )
        await ctx.send(f"✅ Đã gửi DM tới **{user}**.")

    @commands.hybrid_command(name="backup")
    @commands.has_permissions(administrator=True)
    async def backup(self, ctx):
        """Sao lưu dữ liệu moderation/kinh tế (bot_data.json) thành file để tải về"""
        path = "bot_data.json"  # khớp với DATA_FILE trong main.py
        if not os.path.exists(path):
            return await ctx.send("❌ Chưa có file dữ liệu nào để sao lưu.")
        try:
            await ctx.send(
                "💾 Đây là bản sao lưu dữ liệu hiện tại (warns, kinh tế, nhật ký lệnh). "
                "Giữ file này cẩn thận để khôi phục khi cần.",
                file=discord.File(path, filename="backup_bot_data.json"),
            )
        except discord.HTTPException as e:
            await ctx.send(f"❌ Sao lưu thất bại: `{e}`")


    @commands.hybrid_command(name="softban")
    @commands.has_permissions(ban_members=True)
    @commands.guild_only()
    async def softban(self, ctx, member: discord.Member, delete_days: int = 1, *, reason: str = "Softban dọn tin nhắn"):
        """(Admin) Ban rồi unban ngay lập tức để xóa sạch tin nhắn gần đây của thành viên."""
        if member.id == ctx.author.id:
            return await ctx.send("❌ Bạn không thể tự softban chính mình.")
        if member.top_role >= ctx.guild.me.top_role:
            return await ctx.send("❌ Role của người này cao hơn hoặc ngang bot nên không thể softban.")
        days = max(0, min(7, int(delete_days)))
        try:
            await member.ban(reason=f"Softban by {ctx.author}: {reason}", delete_message_days=days)
            await ctx.guild.unban(member, reason="Softban auto-unban")
        except discord.Forbidden:
            return await ctx.send("❌ Bot thiếu quyền **Ban Members**.")
        except discord.HTTPException as e:
            return await ctx.send(f"❌ Lỗi khi softban: `{e}`")
        embed = discord.Embed(
            title="🧹 Đã Softban Thành Viên",
            description=f"**Đối tượng:** {member} (`{member.id}`)\n**Xóa tin nhắn:** {days} ngày gần nhất\n**Lý do:** {reason}",
            color=discord.Color.orange(),
        )
        await ctx.send(embed=embed)


async def setup(bot):
    await bot.add_cog(ModerationCog(bot))
