import json
import os

import discord
from discord.ext import commands


FORWARD_FILE = "json/forward_channels.json"
WEBHOOK_NAME = "QuanTraForward"


class ForwardCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.routes: dict[str, int] = {}
        self._webhook_cache: dict[int, discord.Webhook] = {}
        self._load_routes()

    def _is_owner(self, ctx) -> bool:
        if self.bot.owner_id is not None and ctx.author.id == self.bot.owner_id:
            return True
        if self.bot.owner_ids is not None and ctx.author.id in self.bot.owner_ids:
            return True
        return False

    def _load_routes(self):
        if os.path.exists(FORWARD_FILE):
            try:
                with open(FORWARD_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.routes = {str(k): int(v) for k, v in data.items()}
            except Exception as e:
                print(f"Lỗi khi tải {FORWARD_FILE}: {e}")

    def _save_routes(self):
        try:
            with open(FORWARD_FILE, "w", encoding="utf-8") as f:
                json.dump(self.routes, f, indent=4, ensure_ascii=False)
        except Exception as e:
            print(f"Lỗi khi lưu {FORWARD_FILE}: {e}")

    async def _resolve_channel(self, ctx, ref: str):
        cleaned = ref.strip().strip("<#>")
        if cleaned.isdigit():
            cid = int(cleaned)
            ch = self.bot.get_channel(cid)
            if ch is None:
                ch = await self.bot.fetch_channel(cid)
            return ch
        if ctx.guild:
            ch = discord.utils.get(ctx.guild.text_channels, name=ref.lstrip("#"))
            if ch is not None:
                return ch
        raise ValueError(f"Không tìm thấy kênh: `{ref}`")

    async def _get_webhook(self, target_channel: discord.TextChannel) -> discord.Webhook:
        cached = self._webhook_cache.get(target_channel.id)
        if cached is not None:
            return cached

        webhooks = await target_channel.webhooks()
        for wh in webhooks:
            if wh.name == WEBHOOK_NAME and wh.token:
                self._webhook_cache[target_channel.id] = wh
                return wh

        wh = await target_channel.create_webhook(name=WEBHOOK_NAME)
        self._webhook_cache[target_channel.id] = wh
        return wh

    @commands.command(name="setforward")
    async def setforward(
        self,
        ctx,
        source_channel: str,
        target_channel: str = None,
    ):
        """Gắn kênh nguồn -> kênh đích (hỗ trợ xuyên server qua ID kênh, chỉ Owner).
        Dùng: t!setforward <id_hoac_#nguon> <id_hoac_#dich>  HOẶC  t!setforward <id_hoac_#dich>
        """
        if not self._is_owner(ctx):
            return

        try:
            if target_channel is None:
                src = ctx.channel
                dst = await self._resolve_channel(ctx, source_channel)
            else:
                src = await self._resolve_channel(ctx, source_channel)
                dst = await self._resolve_channel(ctx, target_channel)
        except Exception as e:
            return await ctx.send(f"❌ {e}")

        if src.id == dst.id:
            return await ctx.send("❌ Kênh nguồn và kênh đích không được trùng nhau.")

        self.routes[str(src.id)] = dst.id
        self._save_routes()
        src_guild = getattr(getattr(src, "guild", None), "name", "Server")
        dst_guild = getattr(getattr(dst, "guild", None), "name", "Server")
        await ctx.send(
            f"✅ Đã gắn chuyển tiếp: {src.mention} (`{src_guild}`) → {dst.mention} (`{dst_guild}`) qua Webhook."
        )

    @commands.command(name="removeforward", aliases=["unforward"])
    async def removeforward(self, ctx, source_channel: str = None):
        """Gỡ chuyển tiếp khỏi kênh nguồn (hỗ trợ ID kênh xuyên server, chỉ Owner)"""
        if not self._is_owner(ctx):
            return

        try:
            src = await self._resolve_channel(ctx, source_channel) if source_channel else ctx.channel
        except Exception as e:
            return await ctx.send(f"❌ {e}")

        if str(src.id) not in self.routes:
            return await ctx.send(f"⚠️ Kênh {src.mention} chưa được gắn chuyển tiếp.")

        del self.routes[str(src.id)]
        self._save_routes()
        await ctx.send(f"🗑️ Đã tắt chuyển tiếp từ {src.mention}.")

    @commands.command(name="forwards")
    async def list_forwards(self, ctx):
        """Xem danh sách các kênh đang chuyển tiếp (chỉ Owner)"""
        if not self._is_owner(ctx):
            return

        if not self.routes:
            return await ctx.send("Chưa có kênh nào được gắn chuyển tiếp.")

        lines = []
        for src_id, dst_id in self.routes.items():
            src_ch = self.bot.get_channel(int(src_id))
            dst_ch = self.bot.get_channel(int(dst_id))
            src_label = f"<#{src_id}> (`{src_ch.guild.name}`)" if getattr(src_ch, "guild", None) else f"<#{src_id}>"
            dst_label = f"<#{dst_id}> (`{dst_ch.guild.name}`)" if getattr(dst_ch, "guild", None) else f"<#{dst_id}>"
            lines.append(f"• {src_label} → {dst_label}")
        await ctx.send("**Danh sách kênh chuyển tiếp:**\n" + "\n".join(lines))

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.webhook_id is not None:
            return
        if self.bot.user and message.author.id == self.bot.user.id:
            return

        target_id = self.routes.get(str(message.channel.id))
        if not target_id or target_id == message.channel.id:
            return

        target_channel = self.bot.get_channel(target_id)
        if target_channel is None:
            try:
                target_channel = await self.bot.fetch_channel(target_id)
            except Exception:
                return

        if not message.content and not message.attachments and not message.embeds:
            return

        files = []
        for att in message.attachments:
            try:
                files.append(await att.to_file())
            except Exception:
                pass

        kwargs = {
            "username": message.author.display_name[:80],
            "avatar_url": message.author.display_avatar.url,
            "allowed_mentions": discord.AllowedMentions.none(),
        }
        if message.content:
            kwargs["content"] = message.content[:2000]
        if files:
            kwargs["files"] = files
        if message.embeds and not message.content:
            kwargs["embeds"] = message.embeds[:10]

        try:
            wh = await self._get_webhook(target_channel)
            await wh.send(**kwargs)
        except discord.NotFound:
            self._webhook_cache.pop(target_id, None)
            try:
                wh = await self._get_webhook(target_channel)
                await wh.send(**kwargs)
            except Exception as e:
                print(f"Lỗi webhook forward: {e}")
        except Exception as e:
            print(f"Lỗi webhook forward: {e}")


async def setup(bot):
    await bot.add_cog(ForwardCog(bot))
