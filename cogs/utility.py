import discord
from discord.ext import commands
from typing import Union

class UtilityCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command()
    async def ping(self, ctx):
        """Kiểm tra độ độ trễ của bot"""
        latency = round(self.bot.latency * 1000)
        await ctx.send(f"pong! {latency}ms")

    @commands.hybrid_command(aliases=["userinfo", "whois"])
    async def in4(self, ctx, *, member: Union[discord.Member, discord.User] = None):
        """Hiển thị thông tin người dùng"""
        target = member or ctx.author

        bio = "Chua thiet lap tieu su."
        try:
            fetched_user = await self.bot.fetch_user(target.id)
            if fetched_user.bio:
                bio = fetched_user.bio
        except Exception:
            pass

        if isinstance(target, discord.Member):
            roles = [role.mention for role in target.roles if role.name != "@everyone"]
            roles_str = ", ".join(roles) if roles else "Khong co"
            embed_color = target.color if target.color != discord.Color.default() else discord.Color.blue()
        else:
            roles_str = "Khong thuoc server nay"
            embed_color = discord.Color.blue()

        embed = discord.Embed(
            title=f"Thong Tin Nguoi Dung: {target.display_name}",
            description=f"**Tieu su:**\n```{bio}```",
            color=embed_color
        )
        embed.set_thumbnail(url=target.display_avatar.url)
        embed.add_field(name="Ten nguoi dung", value=f"`{target.name}`", inline=True)
        embed.add_field(name="ID", value=f"`{target.id}`", inline=True)
        embed.add_field(
            name="Ngay tao tai khoan", 
            value=f"<t:{int(target.created_at.timestamp())}:F>\n(<t:{int(target.created_at.timestamp())}:R>)", 
            inline=False
        )
        
        if isinstance(target, discord.Member) and target.joined_at:
            embed.add_field(
                name="Ngay tham gia may chu", 
                value=f"<t:{int(target.joined_at.timestamp())}:F>\n(<t:{int(target.joined_at.timestamp())}:R>)", 
                inline=False
            )

        embed.add_field(name="Vai tro", value=roles_str, inline=False)
        embed.set_image(url=target.display_avatar.url)
        embed.set_footer(text=f"Yeu cau boi {ctx.author.name}", icon_url=ctx.author.display_avatar.url)

        await ctx.send(embed=embed)

    @commands.hybrid_command(aliases=["av"])
    async def avatar(self, ctx, *, member: Union[discord.Member, discord.User] = None):
        """Xem avatar ảnh đại diện"""
        target = member or ctx.author
        embed = discord.Embed(
            title=f"Avatar cua {target.display_name}",
            color=discord.Color.purple()
        )
        embed.set_image(url=target.display_avatar.url)
        embed.add_field(name="Link tai anh", value=f"[Nhap vao day]({target.display_avatar.url})")
        await ctx.send(embed=embed)

    @commands.hybrid_command(aliases=["server", "svin4"])
    async def serverinfo(self, ctx):
        """Xem thông tin server"""
        guild = ctx.guild
        if not guild:
            return await ctx.send("Lenh nay chi dung duoc trong Server!")

        embed = discord.Embed(
            title=f"Thong Tin Server: {guild.name}",
            color=discord.Color.blue()
        )
        if guild.icon:
            embed.set_thumbnail(url=guild.icon.url)

        embed.add_field(name="Chu so huu", value=f"<@{guild.owner_id}>", inline=True)
        embed.add_field(name="Server ID", value=f"`{guild.id}`", inline=True)
        embed.add_field(name="Thanh vien", value=f"`{guild.member_count}` nguoi", inline=True)
        embed.add_field(name="So kenh", value=f"`{len(guild.channels)}` kenh", inline=True)
        embed.add_field(name="So vai tro", value=f"`{len(guild.roles)}` role", inline=True)
        embed.add_field(name="Ngay tao", value=f"<t:{int(guild.created_at.timestamp())}:F>", inline=False)

        await ctx.send(embed=embed)

    @commands.hybrid_command()
    async def poll(self, ctx, *, question: str):
        """Tạo cuộc bình chọn"""
        await ctx.message.delete()
        embed = discord.Embed(
            title="Cuoc Binh Schon",
            description=question,
            color=discord.Color.orange()
        )
        embed.set_footer(text=f"Tao boi {ctx.author.name}", icon_url=ctx.author.display_avatar.url)
        
        poll_msg = await ctx.send(embed=embed)
        await poll_msg.add_reaction("👍")
        await poll_msg.add_reaction("👎")

async def setup(bot):
    await bot.add_cog(UtilityCog(bot))
