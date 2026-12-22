import os
import discord
from discord.ext import commands
from google import genai
from google.genai import types

class AICog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "")
        self.ai_client = genai.Client(api_key=self.gemini_api_key)
        
        self.system_prompt = (
            "Bạn tên là Quán Trà, một trợ lý Discord thông minh và hiểu biết. "
            "Chủ sở hữu (owner) duy nhất của bạn là <@1278867909229285448>. "
            "Server support chính thức của bạn là https://discord.gg/bF66fabeCU"
            "Hãy luôn xôm xao, ấm áp hoặc hài hước nhẹ nhàng tùy người chat."
        )
        self.ai_config = types.GenerateContentConfig(
            system_instruction=self.system_prompt,
        )
        self.ai_channel_ids = [1528663379668111482, 1557414985129533481]

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot:
            return

        is_in_ai_channel = message.channel.id in self.ai_channel_ids
        is_mentioned = self.bot.user.mentioned_in(message)
        is_reply_to_bot = (
            message.reference 
            and message.reference.resolved 
            and message.reference.resolved.author == self.bot.user
        )

        if is_in_ai_channel or is_mentioned or is_reply_to_bot:
            content = message.content.replace(f"<@{self.bot.user.id}>", "").strip()
            if not content:
                content = "lô"

            async with message.channel.typing():
                try:
                    response = self.ai_client.models.generate_content(
                        model='gemini-3.5-flash-lite',
                        contents=content,
                        config=self.ai_config,
                    )
                    
                    reply_text = response.text.strip()

                    if len(reply_text) > 2000:
                        for i in range(0, len(reply_text), 1900):
                            await message.reply(reply_text[i:i+1900])
                    else:
                        await message.reply(reply_text)
                except Exception as e:
                    print(f"Lỗi Gemini AI: {e}")
                    await message.reply("Lỗi: Không thể kết nối đến bộ não Gemini AI lúc này.")

async def setup(bot):
    await bot.add_cog(AICog(bot))
