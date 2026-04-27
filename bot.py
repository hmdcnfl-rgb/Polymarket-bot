import asyncio
import aiohttp
import logging
from datetime import datetime
from telegram import Bot
from telegram.constants import ParseMode

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(message)s")
log = logging.getLogger(__name__)

TELEGRAM_TOKEN     = "7828197912:AAECI-I37KtnGXt8tJuvtwCx0FaPIIYhiP8"
CHAT_ID            = "6118672283"
WIN_RATE_THRESHOLD = 0.90
MIN_TRADE_AMOUNT   = 100
MIN_TRADE_COUNT    = 20
POLL_INTERVAL      = 30
CLOB_API           = "https://clob.polymarket.com"
GAMMA_API          = "https://gamma-api.polymarket.com"

seen_trades = set()

async def get_wallet_stats(session, wallet):
    try:
        async with session.get(f"{GAMMA_API}/profiles/{wallet}", timeout=aiohttp.ClientTimeout(total=10)) as r:
            if r.status != 200:
                return None
            data = await r.json()
        wins   = int(data.get("positionsWon",  0))
        losses = int(data.get("positionsLost", 0))
        total  = wins + losses
        if total < MIN_TRADE_COUNT:
            return None
        win_rate = wins / total
        if win_rate < WIN_RATE_THRESHOLD:
            return None
        return {"wallet": wallet, "win_rate": win_rate, "wins": wins, "losses": losses, "pnl": float(data.get("pnl", 0))}
    except:
        return None

async def get_top_wallets(session):
    wallets = []
    try:
        async with session.get(f"{GAMMA_API}/leaderboard?window=monthly&limit=200", timeout=aiohttp.ClientTimeout(total=15)) as r:
            if r.status != 200:
                return wallets
            data = await r.json()
        for entry in data:
            addr = entry.get("proxyWallet") or entry.get("wallet") or entry.get("address")
            if addr:
                wallets.append(addr)
    except Exception as e:
        log.error(f"Leaderboard hatası: {e}")
    return wallets

async def get_recent_trades(session, wallet):
    try:
        async with session.get(f"{CLOB_API}/trades?maker_address={wallet}&limit=5", timeout=aiohttp.ClientTimeout(total=10)) as r:
            if r.status != 200:
                return []
            data = await r.json()
        return data.get("data", [])
    except:
        return []

async def get_market_info(session, condition_id):
    try:
        async with session.get(f"{GAMMA_API}/markets/{condition_id}", timeout=aiohttp.ClientTimeout(total=10)) as r:
            if r.status != 200:
                return {}
            return await r.json()
    except:
        return {}

async def send_alert(bot, stats, trade, market):
    side      = trade.get("side", "?").upper()
    price     = float(trade.get("price", 0))
    size      = float(trade.get("size",  0))
    usd_value = price * size
    if usd_value < MIN_TRADE_AMOUNT:
        return
    market_title   = market.get("question", market.get("title", "Bilinmeyen Piyasa"))
    market_slug    = market.get("slug", "")
    polymarket_url = f"https://polymarket.com/event/{market_slug}" if market_slug else "https://polymarket.com"
    emoji   = "🟢" if side == "BUY" else "🔴"
    win_pct = round(stats["win_rate"] * 100, 1)
    msg = (
        f"🐋 WHALE HAREKETİ\n"
        f"───────────────────\n"
        f"📊 Piyasa: {market_title}\n"
        f"{emoji} İşlem: {side} @ ${price:.3f}\n"
        f"💵 Miktar: ${usd_value:,.0f}\n"
        f"👛 Cüzdan: {stats['wallet'][:6]}...{stats['wallet'][-4:]}\n"
        f"🏆 Win Rate: %{win_pct} ({stats['wins']}W / {stats['losses']}L)\n"
        f"💰 Toplam Kar: ${stats['pnl']:,.0f}\n"
        f"⏰ {datetime.now().strftime('%H:%M:%S')}\n"
        f"───────────────────\n"
        f"🔗 {polymarket_url}"
    )
    await bot.send_message(chat_id=CHAT_ID, text=msg)
    log.info(f"Alert gönderildi: {market_title} | {side} | ${usd_value:.0f}")

async def main():
    bot = Bot(token=TELEGRAM_TOKEN)
    await bot.send_message(chat_id=CHAT_ID, text="🚀 Polymarket Whale Tracker Başladı!\n\n✅ Win Rate: %90+\n✅ Min Tutar: $100\n\nWhale hareketleri izleniyor... 👀")
    async with aiohttp.ClientSession() as session:
        qualified_wallets = {}
        last_refresh = 0
        while True:
            try:
                now = asyncio.get_event_loop().time()
                if now - last_refresh > 600:
                    top_wallets = await get_top_wallets(session)
                    results = await asyncio.gather(*[get_wallet_stats(session, w) for w in top_wallets])
                    qualified_wallets = {s["wallet"]: s for s in results if s}
                    log.info(f"%90+ win rate'li {len(qualified_wallets)} cüzdan bulundu")
                    last_refresh = now
                for wallet, stats in qualified_wallets.items():
                    trades = await get_recent_trades(session, wallet)
                    for trade in trades:
                        trade_id = trade.get("id") or trade.get("transaction_hash")
                        if not trade_id or trade_id in seen_trades:
                            continue
                        seen_trades.add(trade_id)
                        condition_id = trade.get("condition_id", "")
                        market = await get_market_info(session, condition_id) if condition_id else {}
                        await send_alert(bot, stats, trade, market)
                        await asyncio.sleep(0.5)
                await asyncio.sleep(POLL_INTERVAL)
            except Exception as e:
                log.error(f"Hata: {e}")
                await asyncio.sleep(60)

if __name__ == "__main__":
    asyncio.run(main())
