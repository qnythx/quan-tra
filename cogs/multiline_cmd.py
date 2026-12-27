"""
Multi-line Command cho Quán Trà
Cho phép gửi nhiều lệnh trên nhiều dòng trong 1 tin nhắn Discord:
  t!help
  t!ping
  t!bio name ghoangloc

An toàn:
  - Chỉ chạy khi dòng 1 KHÔNG phải lệnh cần nội dung nhiều dòng (t!py, t!sh, t!code, t!ts...).
  - Chỉ tách các dòng bắt đầu bằng prefix (t!) từ dòng 2 trở đi (dòng 1 do main bot tự chạy).
  - Giới hạn tối đa 15 lệnh / 1 tin nhắn để tránh spam rate limit Discord.
"""

from __future__ import annotations

import asyncio
import discord
from discord.ext import commands

# Các lệnh nhận nhiều dòng làm đối số — KHÔNG được tách dòng
MULTILINE_BODY_CMDS = {
    "py", "eval", "sh", "termux", "code", "ts", "teacode", "trascript",
    "editfile", "say", "embed", "announce", "poll", "note", "preview",
}

MAX_LINES_PER_MSG = 15


class MultiLineCmdCog(commands.Cog, name="MultiLineCmd"):
    """Tự động chạy các lệnh ở dòng 2, 3, ... trong cùng 1 tin nhắn."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    def _get_prefix(self) -> str:
        pref = self.bot.command_prefix
        if isinstance(pref, str):
            return pref
        if isinstance(pref, (list, tuple)) and pref:
            return pref[0]
        return "t!"

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        if "\n" not in message.content:
            return

        prefix = self._get_prefix()
        lines = [ln.strip() for ln in message.content.splitlines() if ln.strip()]
        if len(lines) < 2:
            return

        # Dòng 1 phải là 1 lệnh hợp lệ và KHÔNG thuộc nhóm lệnh nhập code/text nhiều dòng
        first_line = lines[0]
        if not first_line.startswith(prefix):
            return

        first_cmd = first_line[len(prefix):].strip().split(None, 1)
        if not first_cmd:
            return
        first_name = first_cmd[0].lower()
        if first_name in MULTILINE_BODY_CMDS:
            return

        # Chỉ kích hoạt nếu có ít nhất 1 dòng phía sau cũng bắt đầu bằng prefix
        extra_lines = [ln for ln in lines[1:] if ln.startswith(prefix)]
        if not extra_lines:
            return

        # Chờ một nhịp ngắn để dòng 1 chạy trước cho đúng thứ tự
        await asyncio.sleep(0.35)

        orig_content = message.content
        for ln in extra_lines[:MAX_LINES_PER_MSG]:
            # Kiểm tra lệnh tồn tại trước khi gọi
            cmd_token = ln[len(prefix):].strip().split(None, 1)
            if not cmd_token:
                continue
            if self.bot.get_command(cmd_token[0].lower()) is None:
                continue
            try:
                message.content = ln
                ctx = await self.bot.get_context(message)
                if ctx.command is not None:
                    await self.bot.invoke(ctx)
            finally:
                message.content = orig_content
            await asyncio.sleep(0.3)


async def setup(bot: commands.Bot):
    await bot.add_cog(MultiLineCmdCog(bot))