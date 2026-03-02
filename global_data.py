import discord
from discord.ext import commands, tasks
import yfinance as yf
import datetime
import asyncio
import os
from dotenv import load_dotenv

# 載入 .env 檔案 (在 Railway 上執行時，這行不會報錯，會自動去抓 Railway 後台的變數)
load_dotenv()

# ================= 絕對必填設定區 =================
# 1. 透過環境變數安全讀取 Token (請在 .env 或 Railway 後台設定 DISCORD_TOKEN)
TOKEN = os.getenv('DISCORD_TOKEN')

# 安全機制：如果抓不到 Token，直接停止執行並報錯
if not TOKEN:
    raise ValueError("❌ 找不到 DISCORD_TOKEN！請確認 .env 檔案或 Railway 環境變數是否已設定。")

# 2. 這裡填入你要發送晨報的頻道數字 ID (不要加引號)
target_channel_id = 1474779673648042137

# 自動播報時間設定 (24小時制，台灣時間)
MORNING_REPORT_TIME = "08:30" 
# ==================================================

intents = discord.Intents.all()
# 為了避免跟晚上的機器人指令衝突，晨間機器人的指令我們可以用 !m_ 開頭
bot = commands.Bot(command_prefix='!', intents=intents)

# ==================================================
# ☀️ 晨間大盤與資金流向核心邏輯
# ==================================================
def get_price_data(ticker_symbol):
    """取得指數或ETF的最新收盤價與漲跌幅"""
    try:
        tk = yf.Ticker(ticker_symbol)
        hist = tk.history(period="5d")
        if len(hist) >= 2:
            current = hist['Close'].iloc[-1]
            previous = hist['Close'].iloc[-2]
            change = current - previous
            pct_change = (change / previous) * 100
            return current, change, pct_change
    except: pass
    return None, None, None

def get_us_sector_flows():
    """透過美股 8 大板塊 ETF，抓出昨晚美國最強的資金流向"""
    sectors = {
        'SMH': '晶片半導體', 
        'XLK': '科技業', 
        'XLF': '金融業', 
        'XLV': '醫療保健', 
        'XLE': '能源業', 
        'XLY': '非必需消費', 
        'XLI': '傳統工業', 
        'XLC': '通訊服務'
    }
    results = []
    for sym, name in sectors.items():
        _, _, pct = get_price_data(sym)
        if pct is not None:
            results.append((name, pct))
    
    # 依照漲幅排序，只抓出吸金最強的「前 3 名」族群
    results.sort(key=lambda x: x[1], reverse=True)
    return results[:3]

async def generate_morning_report():
    # 取得台灣時間作為標題日期
    tw_date = (datetime.datetime.utcnow() + datetime.timedelta(hours=8)).date()
    
    embed = discord.Embed(
        title=f"☀️ {tw_date} 盤前全球資金與大盤速報", 
        description="追蹤美股昨晚資金流向，精準預測今日台股開盤主流！",
        color=0xf39c12 # 早晨的橘黃色
    )
    
    # 1. 🌪️ 美股資金流向區塊 (最重要！)
    us_flows = get_us_sector_flows()
    if us_flows:
        flow_text = " ｜ ".join([f"🔥 **{name}** ({pct:+.1f}%)" for name, pct in us_flows])
        embed.add_field(name="🌪️【昨夜美股資金匯聚重心】(影響今日台股板塊)", value=f"> {flow_text}\n", inline=False)

    # 2. 🦅 美股大盤區塊
    markets_us = {
        "🇺🇸 費城半導體 (SOX)": "^SOX",
        "🇺🇸 那斯達克 (IXIC)": "^IXIC",
        "🇺🇸 道瓊工業 (DJI)": "^DJI"
    }
    us_content = ""
    for name, symbol in markets_us.items():
        price, change, pct = get_price_data(symbol)
        if price is not None:
            icon, color_code = ("🔺", "🔴") if change > 0 else ("🔻", "🟢") if change < 0 else ("➖", "⚪")
            us_content += f"{color_code} **{name}**\n> 指數:`{price:,.2f}` | 漲跌:`{change:+,.2f}` ({icon} `{pct:+.2f}%`)\n"
    embed.add_field(name="🦅【美股昨日收盤戰況】", value=us_content if us_content else "資料抓取中...", inline=False)

    # 3. 🌏 日韓早盤區塊
    markets_asia = {
        "🇯🇵 日經 225 (早盤即時)": "^N225",
        "🇰🇷 韓國 KOSPI (早盤即時)": "^KS11",
        "🇰🇷 三星電子 (亞洲半導體指標)": "005930.KS"
    }
    asia_content = ""
    for name, symbol in markets_asia.items():
        price, change, pct = get_price_data(symbol)
        if price is not None:
            icon, color_code = ("🔺", "🔴") if change > 0 else ("🔻", "🟢") if change < 0 else ("➖", "⚪")
            asia_content += f"{color_code} **{name}**\n> 指數/股價:`{price:,.2f}` | 漲跌:`{change:+,.2f}` ({icon} `{pct:+.2f}%`)\n"
    embed.add_field(name="🌏【日韓今日早盤戰況】(8:30 資金風向)", value=asia_content if asia_content else "資料抓取中...", inline=False)

    embed.set_footer(text="💡 提示：若美股半導體強勢，今日台股電子股易有表現；若資金避險至傳產，請避開高本益比科技股。")
    return embed

# ==================================================
# ⏰ 自動排程與手動指令區
# ==================================================
@tasks.loop(minutes=1)
async def schedule_morning():
    # 強制使用台灣時間 (UTC+8) 判斷
    tw_time = datetime.datetime.utcnow() + datetime.timedelta(hours=8)
    now = tw_time.strftime("%H:%M")
    
    if now == MORNING_REPORT_TIME and target_channel_id:
        channel = bot.get_channel(target_channel_id)
        if channel:
            embed = await generate_morning_report()
            await channel.send(embed=embed)
            await asyncio.sleep(61) # 避免重複發送

@bot.command()
async def morning(ctx):
    """手動呼叫晨報"""
    msg = await ctx.send("☀️ 正在跨海抓取昨夜美股資金流向與亞股早盤...")
    embed = await generate_morning_report()
    await msg.edit(content=None, embed=embed)

@bot.event
async def on_ready():
    print(f'☀️ 專屬晨間速報機 {bot.user} 已上線！')
    if target_channel_id:
        channel = bot.get_channel(target_channel_id)
        if channel:
            await channel.send(f"✅ **系統廣播**：晨間大盤機已獨立連線！每日 `{MORNING_REPORT_TIME}` 準時發送盤前速報。")
    
    if not schedule_morning.is_running():
        schedule_morning.start()

bot.run(TOKEN)