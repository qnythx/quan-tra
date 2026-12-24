"""Kênh không cần prefix (ping -> t!ping) & Trợ lý AI hỗ trợ tính năng bot."""

import json
import os
from typing import List, Optional, Set

import discord
from discord.ext import commands

OWNER_ID = 1278867909229285448
CONFIG_FILE = os.path.join("json", "noprefix_config.json")
PREFIX = "t!"


def _is_question_like(text: str) -> bool:
    low = text.strip().lower()
    triggers = (
        "bot ", "làm sao", "cách ", "hướng dẫn", "lệnh nào",
        "có lệnh", "tính năng", "sao để", "dùng sao", "help me",
    )
    return low.endswith("?") or any(t in low for t in triggers)


class NoPrefixCog(commands.Cog, name="NoPrefix"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.channel_ids: Set[int] = set()
        self._load_config()

    def _is_owner(self, user_id: int) -> bool:
        if user_id == OWNER_ID:
            return True
        if self.bot.owner_id is not None and user_id == self.bot.owner_id:
            return True
        if self.bot.owner_ids is not None and user_id in self.bot.owner_ids:
            return True
        return False

    def _load_config(self):
        if not os.path.exists(CONFIG_FILE):
            return
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                self.channel_ids = {int(x) for x in data.get("channels", []) if str(x).isdigit()}
        except Exception:
            pass

    def _save_config(self):
        os.makedirs("json", exist_ok=True)
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump({"channels": sorted(self.channel_ids)}, f, indent=2)
        except Exception:
            pass

    def _build_bot_knowledge(self, max_chars: int = 4500) -> str:
        lines: List[str] = []
        for cmd in sorted(self.bot.commands, key=lambda c: c.name):
            if cmd.hidden:
                continue
            doc = (cmd.short_doc or "").strip()
            alias_txt = f" (aliases: {','.join(cmd.aliases)})" if cmd.aliases else ""
            lines.append(f"- {PREFIX}{cmd.name}{alias_txt}: {doc}")
        text = "\n".join(lines)
        return text[:max_chars]

    def _offline_match(self, question: str) -> str:
        q = question.lower().strip()
        words = [w for w in q.replace("?", " ").replace(",", " ").split() if len(w) >= 2]
        scored = []
        for cmd in self.bot.commands:
            if cmd.hidden:
                continue
            hay = " ".join([
                cmd.name,
                *cmd.aliases,
                cmd.cog_name or "",
                cmd.short_doc or "",
                cmd.help or "",
            ]).lower()
            score = sum(1 for w in words if w in hay)
            if cmd.name.lower() in q:
                score += 3
            if score > 0:
                scored.append((score, cmd))
        scored.sort(key=lambda x: x[0], reverse=True)
        if not scored:
            return (
                f"Mình chưa rõ ý bạn về `{question[:120]}`.\n"
                f"Gõ **`{PREFIX}help`** để xem toàn bộ danh sách lệnh theo nhóm nhé!"
            )
        lines = [f"🤖 **Gợi ý lệnh liên quan tới `{question[:100]}`:**"]
        for _, cmd in scored[:6]:
            doc = (cmd.short_doc or "Chưa có mô tả").strip()
            lines.append(f"• **`{PREFIX}{cmd.name}`** — {doc}")
        lines.append(f"-# Xem chi tiết: `{PREFIX}help <tên_lệnh>`")
        return "\n".join(lines)

    async def _answer_support(self, question: str) -> str:
        ai_cog = self.bot.get_cog("AICog") or self.bot.get_cog("ai")
        ai_client = getattr(ai_cog, "ai_client", None) if ai_cog else None
        if ai_client is not None:
            try:
                knowledge = self._build_bot_knowledge()
                prompt = (
                    "Bạn là trợ lý hỗ trợ kỹ thuật cho bot Discord 'Quán Trà' (prefix: t!). "
                    "Hãy trả lời NGẮN GỌN, dễ hiểu bằng tiếng Việt, chỉ dựa vào danh sách lệnh thật bên dưới. "
                    "Không bịa lệnh không có.\n\n"
                    f"Danh sách lệnh hiện có:\n{knowledge}\n\n"
                    f"Câu hỏi của người dùng: {question}"
                )
                resp = ai_client.models.generate_content(
                    model="gemini-2.5-flash",
                    contents=prompt,
                )
                text = (getattr(resp, "text", "") or "").strip()
                if text:
                    return text[:1900]
            except Exception:
                pass
        return self._offline_match(question)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        if message.channel.id not in self.channel_ids:
            return

        content = (message.content or "").strip()
        if not content:
            return

        # Nếu đã gõ prefix rồi thì để bot xử lý bình thường
        if content.startswith((PREFIX, "t?", ".", "/")):
            return

        first = content.split(None, 1)[0].lower()
        cmd = self.bot.get_command(first)
        if cmd is not None:
            # Ghép prefix tạm để invoke đúng pipeline của discord.py
            fake_content = PREFIX + content
            orig_content = message.content
            try:
                message.content = fake_content
                ctx = await self.bot.get_context(message)
            finally:
                message.content = orig_content
            if ctx.valid:
                await self.bot.invoke(ctx)
            return

        # Không khớp đúng tên lệnh/alias của bot (vd: ohelp, chat thường...) -> bỏ qua hoàn toàn
        return

    @commands.command(name="noprefix", aliases=["noprefixchannel", "khongprefix"])
    async def noprefix_on(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None):
        """(Owner) Bật dùng lệnh không cần prefix (+ AI hỗ trợ) cho 1 kênh."""
        if not self._is_owner(ctx.author.id):
            return
        target = channel or ctx.channel
        self.channel_ids.add(target.id)
        self._save_config()
        await ctx.send(
            f"✅ Đã bật chế độ **không cần prefix** tại {target.mention}.\n"
            f"Giờ trong kênh này gõ thẳng `ping`, `help`, `status`, `ship @ai`... hoặc hỏi trực tiếp về tính năng bot đều được!"
        )

    @commands.command(name="noprefixoff", aliases=["npoff"])
    async def noprefix_off(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None):
        """(Owner) Tắt chế độ không cần prefix ở 1 kênh."""
        if not self._is_owner(ctx.author.id):
            return
        target = channel or ctx.channel
        self.channel_ids.discard(target.id)
        self._save_config()
        await ctx.send(f"✅ Đã tắt chế độ không cần prefix tại {target.mention}.")

    @commands.command(name="noprefixlist", aliases=["nplist"])
    async def noprefix_list(self, ctx: commands.Context):
        """Xem danh sách kênh đang bật không cần prefix."""
        if not self.channel_ids:
            return await ctx.send("Chưa có kênh nào bật chế độ không cần prefix. Dùng `t!noprefix #kênh`.")
        mentions = ", ".join(f"<#{cid}>" for cid in sorted(self.channel_ids))
        await ctx.send(f"⚡ **Kênh không cần prefix:** {mentions}")

    @commands.command(name="hotro", aliases=["supportbot", "huongdan", "hoi"])
    async def hotro(self, ctx: commands.Context, *, question: str = ""):
        """Hỏi AI hỗ trợ về mọi tính năng & lệnh của bot Quán Trà."""
        if not question.strip():
            return await ctx.send(
                "Hỏi gì về bot nào! Ví dụ: `t!hotro làm sao chơi nối từ?` hoặc `t!hotro lệnh nào xem pin?`"
            )
        async with ctx.typing():
            reply = await self._answer_support(question.strip())
        await ctx.reply(reply, mention_author=False)


async def setup(bot: commands.Bot):
    await bot.add_cog(NoPrefixCog(bot))
