import discord
from discord.ext import commands
import json
import os
import sys
import asyncio
import shutil
import subprocess

import env_loader
env_loader.load_env()

import guild_settings
import json_store

# BOT SETUP
BOT_TOKEN = os.getenv("BOT_TOKEN", "YOUR_DISCORD_BOT_TOKEN_HERE")
OWNER_ID = 1278867909229285448  # ID qnythx
SHARD_COUNT = int(os.getenv("BOT_SHARD_COUNT", "2"))  # Có thể đổi trong .env (vd: BOT_SHARD_COUNT=2)

# INTENTS SETUP
intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.presences = True

# CAI DAT RIENG TUNG SERVER (prefix tuy chinh, ngon ngu mac dinh)
settings_store = guild_settings.GuildSettings()


def get_prefix(bot_, message):
    """Prefix riêng cho từng server (mặc định t!), luôn chấp nhận thêm @mention bot."""
    guild_id = message.guild.id if message.guild else None
    prefixes = settings_store.get_prefixes(guild_id)
    return commands.when_mentioned_or(*prefixes)(bot_, message)


# PREFIX
class QuanTraContext(commands.Context):
    async def send(self, content=None, **kwargs):
        if self.author and self.command:
            req_tag = f"Yêu cầu bởi {self.author.name}"
            embed = kwargs.get("embed")
            embeds = kwargs.get("embeds")

            if embed is not None and isinstance(embed, discord.Embed):
                footer_text = embed.footer.text or ""
                if req_tag not in footer_text:
                    new_text = f"{footer_text} • {req_tag}" if footer_text else req_tag
                    icon_url = embed.footer.icon_url or self.author.display_avatar.url
                    embed.set_footer(text=new_text[:2048], icon_url=icon_url)
            elif embeds:
                last_embed = embeds[-1]
                if isinstance(last_embed, discord.Embed):
                    footer_text = last_embed.footer.text or ""
                    if req_tag not in footer_text:
                        new_text = f"{footer_text} • {req_tag}" if footer_text else req_tag
                        icon_url = last_embed.footer.icon_url or self.author.display_avatar.url
                        last_embed.set_footer(text=new_text[:2048], icon_url=icon_url)
            elif content is not None and isinstance(content, str):
                if req_tag not in content:
                    suffix = f"-# {req_tag}" if not content else f"\n-# {req_tag}"
                    if len(content) + len(suffix) <= 2000:
                        content = content + suffix
            elif content is None and (kwargs.get("file") or kwargs.get("files") or kwargs.get("view")):
                content = f"-# {req_tag}"

        return await super().send(content=content, **kwargs)


class QuanTraBot(commands.AutoShardedBot):
    async def get_context(self, origin, *, cls=QuanTraContext):
        return await super().get_context(origin, cls=cls)


bot = QuanTraBot(
    command_prefix=get_prefix,
    intents=intents,
    help_command=None,
    owner_id=OWNER_ID,
    shard_count=SHARD_COUNT if SHARD_COUNT > 0 else None,
)
bot.guild_settings = settings_store

# FILE DATA
DATA_FILE = json_store.json_path("bot_data.json")

# LUU TRU DU LIEU BO NHO TAM
bot.warns = {}
bot.warn_limits = {}
bot.economy = {}
bot.command_history = []


def load_data():
    """Tai du lieu tu file data"""
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                bot.warns = {int(k): v for k, v in data.get("warns", {}).items()}
                bot.warn_limits = {int(k): v for k, v in data.get("warn_limits", {}).items()}
                bot.economy = {int(k): v for k, v in data.get("economy", {}).items()}
                bot.command_history = data.get("command_history", [])
                print("Đã tải dữ liệu thành công từ file JSON.")
        except Exception as e:
            print(f"Lỗi khi tải file dữ liệu: {e}")
    else:
        save_data()


def save_data():
    """Ghi dl vao file data"""
    try:
        data = {
            "warns": {str(k): v for k, v in bot.warns.items()},
            "warn_limits": {str(k): v for k, v in bot.warn_limits.items()},
            "economy": {str(k): v for k, v in bot.economy.items()},
            "command_history": bot.command_history[-1000:],
        }
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
    except Exception as e:
        print(f"Lỗi khi ghi file dữ liệu: {e}")


bot.save_data = save_data


@bot.command(name="wakelock", aliases=["wake"])
async def toggle_wakelock(ctx, mode: str = "on"):
    """(Owner) Bật/tắt termux-wake-lock từ xa."""
    if ctx.author.id != OWNER_ID:
        return
    cmd_name = "termux-wake-unlock" if mode.lower() in {"off", "tat", "unlock"} else "termux-wake-lock"
    if not shutil.which(cmd_name):
        return await ctx.send(f"⚠️ Không tìm thấy `{cmd_name}` (máy này không phải Termux).")
    try:
        subprocess.run([cmd_name], check=False, timeout=5)
        await ctx.send(f"✅ Đã chạy `{cmd_name}` trên Termux.")
    except Exception as e:
        await ctx.send(f"❌ Lỗi chạy `{cmd_name}`: `{e}`")


@bot.command(name="restart", aliases=["reboot"])
async def restart_bot(ctx):
    """(Owner) Lưu dữ liệu và khởi động lại bot."""
    if ctx.author.id != OWNER_ID:
        return
    await ctx.send("🔄 Đang lưu dữ liệu và khởi động lại bot...")
    try:
        save_data()
    except Exception:
        pass
    bot._restart_requested = True
    await bot.close()


@bot.command(name="shutdown", aliases=["off", "tatbot"])
async def shutdown_bot(ctx):
    """(Owner) Lưu dữ liệu và tắt hẳn bot."""
    if ctx.author.id != OWNER_ID:
        return
    await ctx.send("🛑 Đang lưu dữ liệu và tắt bot...")
    try:
        save_data()
    except Exception:
        pass
    bot._restart_requested = False
    await bot.close()


@bot.event
async def on_command_error(ctx, error):
    """Xử lý lỗi chung khi gọi lệnh"""
    if ctx.cog and ctx.cog._get_overridden_method(ctx.cog.cog_command_error) is not None:
        return
    if isinstance(error, commands.CommandOnCooldown):
        await ctx.reply(f"Chậm lại chút, thử lại <t:{int(__import__('time').time()+error.retry_after)+1}:R>.", mention_author=False, delete_after=error.retry_after + 1)
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send("Lỗi: Thiếu tham số bắt buộc khi sử dụng lệnh.")
    elif isinstance(error, commands.MissingPermissions):
        await ctx.send("Lỗi: Bạn không có quyền hạn phù hợp để sử dụng lệnh này.")
    elif isinstance(error, commands.BadArgument):
        await ctx.send("Lỗi: Tham số nhập vào không hợp lệ.")


# QLY COGS

@bot.command(name="load")
async def load_cog(ctx, extension: str):
    """Nap cogs vao"""
    if ctx.author.id != OWNER_ID:
        return await ctx.send("Lỗi: Chỉ Owner mới có quyền nạp Cog!")
    try:
        await bot.load_extension(f"cogs.{extension}")
        await ctx.send(f"✅ Đã nạp thành công Cog: `{extension}`")
    except Exception as e:
        await ctx.send(f"❌ Lỗi khi nạp Cog `{extension}`:\n```{e}```")


@bot.command(name="unload")
async def unload_cog(ctx, extension: str):
    """Go 1 cogs"""
    if ctx.author.id != OWNER_ID:
        return await ctx.send("Lỗi: Chỉ Owner mới có quyền gỡ Cog!")
    try:
        await bot.unload_extension(f"cogs.{extension}")
        await ctx.send(f"✅ Đã gỡ thành công Cog: `{extension}`")
    except Exception as e:
        await ctx.send(f"❌ Lỗi khi gỡ Cog `{extension}`:\n```{e}```")


@bot.command(name="reload")
async def reload_cog(ctx, extension: str = None):
    """Tai lai cogs"""
    is_owner = (
        (bot.owner_id is not None and ctx.author.id == bot.owner_id)
        or (bot.owner_ids is not None and ctx.author.id in bot.owner_ids)
    )
    if not is_owner:
        return

    if extension:
        try:
            await bot.reload_extension(f"cogs.{extension}")
            await ctx.send(f"🔄 Đã tải lại thành công Cog: `{extension}`")
        except Exception as e:
            await ctx.send(f"❌ Lỗi khi tải lại Cog `{extension}`:\n```{e}```")
    else:
        reloaded = []
        failed = []
        for filename in os.listdir("./cogs"):
            if filename.endswith(".py") and not filename.startswith("__"):
                cog_name = filename[:-3]
                try:
                    await bot.reload_extension(f"cogs.{cog_name}")
                    reloaded.append(f"`{cog_name}`")
                except Exception as e:
                    failed.append(f"`{cog_name}` ({e})")

        msg = f"🔄 **Kết quả reload toàn bộ Cogs:**\n- Thành công: {', '.join(reloaded) if reloaded else 'Không có'}"
        if failed:
            msg += f"\n- Thất bại: {', '.join(failed)}"
        await ctx.send(msg)


@bot.command(name="cogs")
async def list_cogs(ctx):
    """liet ke tat ca cac Cog dang hd va danh sach file trong thu muc cogs"""
    if ctx.author.id != OWNER_ID:
        return await ctx.send("Lỗi: Chỉ Owner mới có quyền xem danh sách Cog!")

    loaded_cogs = [cog.replace("cogs.", "") for cog in bot.extensions.keys()]
    all_files = []

    moved_json = json_store.migrate_all_root_json()
    if moved_json:
        print(f"[json] Đã chuyển {len(moved_json)} file vào json/: {', '.join(moved_json)}")
    if os.path.exists("./cogs"):
        all_files = [f[:-3] for f in os.listdir("./cogs") if f.endswith(".py") and not f.startswith("__")]

    embed = discord.Embed(title="Danh Sách Cogs", color=discord.Color.blue())
    embed.add_field(
        name=" Đang chạy",
        value=", ".join([f"`{c}`" for c in loaded_cogs]) if loaded_cogs else "Không có Cog nào đang chạy",
        inline=False,
    )
    embed.add_field(
        name=" File trong cogs/",
        value=", ".join([f"`{f}`" for f in all_files]) if all_files else "Thư mục cogs trống",
        inline=False,
    )
    await ctx.send(embed=embed)


@bot.event
async def on_ready():
    if not getattr(bot, "_data_loaded", False):
        load_data()
        bot._data_loaded = True
    shard_total = bot.shard_count or 1
    print(f"Logged in as {bot.user} ({bot.user.id}) | Shards: {shard_total}")
    try:
        await bot.change_presence(
            status=discord.Status.online,
            activity=discord.Streaming(
                name="t!help | /help • Quán Trà",
                url="https://www.twitch.tv/discord",
            ),
        )
    except Exception as e:
        print(f"[presence] error: {e}")
    if not getattr(bot, "_tree_synced", False):
        bot._tree_synced = True
        try:
            synced = await bot.tree.sync()
            print(f"[slash] synced {len(synced)} commands")
        except discord.HTTPException as e:
            if e.code == 50240:
                try:
                    remote = await bot.tree.fetch_commands()
                    for cmd in remote:
                        if getattr(cmd.type, "value", cmd.type) == 4:
                            await bot.http.delete_global_command(bot.application_id, cmd.id)
                    synced = await bot.tree.sync()
                    print(f"[slash] synced {len(synced)} commands (cleared Entry Point)")
                except Exception as e2:
                    print(f"[slash] sync error: {e2}")
            else:
                print(f"[slash] sync error: {e}")
        except Exception as e:
            print(f"[slash] sync error: {e}")


# KHOI DONG BOT

async def main():
    if shutil.which("termux-wake-lock"):
        try:
            subprocess.run(["termux-wake-lock"], check=False, timeout=5)
            print("[termux] da tu dong bat termux-wake-lock")
        except Exception as e:
            print(f"[termux] loi wake-lock: {e}")
    if os.path.exists("./cogs"):
        for filename in os.listdir("./cogs"):
            if filename.endswith(".py") and not filename.startswith("__"):
                try:
                    await bot.load_extension(f"cogs.{filename[:-3]}")
                    print(f"da nap cog {filename[:-3]}")
                except Exception as e:
                    print(f"loi khi nap cog {filename}: {e}")

    token = os.getenv("BOT_TOKEN", BOT_TOKEN)
    if not token or token == "YOUR_DISCORD_BOT_TOKEN_HERE":
        print("loi chua dien token")
        return

    try:
        await bot.start(token)
    finally:
        if getattr(bot, "_restart_requested", False):
            os.execv(sys.executable, [sys.executable] + sys.argv)


if __name__ == "__main__":
    asyncio.run(main())
