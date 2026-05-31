"""
ATLAS — Notifier Telegram
Envoie les alertes importantes sur Telegram (optionnel)
"""
import aiohttp
from loguru import logger
from config import settings


async def send_telegram(message: str):
    """Envoie un message Telegram si les credentials sont configurés."""
    if not settings.TELEGRAM_TOKEN or not settings.TELEGRAM_CHAT_ID:
        return

    url = f"https://api.telegram.org/bot{settings.TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": settings.TELEGRAM_CHAT_ID,
        "text": f"🤖 ATLAS\n\n{message}",
        "parse_mode": "HTML"
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=5)) as resp:
                if resp.status != 200:
                    logger.warning("Telegram HTTP {}", resp.status)
    except Exception as e:
        logger.debug("Notification Telegram ignorée : {}", e)


async def notify_buy(asset: str, price: float, qty: float,
                     sl: float, tp: float, confidence: int, reason: str):
    await send_telegram(
        f"📈 <b>LONG OUVERT</b>\n"
        f"Asset    : {asset}\n"
        f"Prix     : ${price:,.2f}\n"
        f"Quantité : {qty:.6f}\n"
        f"SL       : ${sl:,.2f}\n"
        f"TP       : ${tp:,.2f}\n"
        f"Confiance: {confidence}%\n"
        f"Signal   : {reason}"
    )


async def notify_close(asset: str, price: float, pnl_pct: float,
                       pnl_usd: float, reason: str):
    emoji = "✅" if pnl_pct > 0 else "❌"
    sign = "+" if pnl_pct > 0 else ""
    await send_telegram(
        f"{emoji} <b>POSITION FERMÉE</b>\n"
        f"Asset  : {asset}\n"
        f"Prix   : ${price:,.2f}\n"
        f"PnL    : {sign}{pnl_pct:.2f}% ({sign}${pnl_usd:.2f})\n"
        f"Raison : {reason}"
    )


async def notify_alert(message: str):
    await send_telegram(f"⚠️ <b>ALERTE</b>\n{message}")


async def notify_emergency(message: str):
    await send_telegram(f"🚨 <b>URGENCE</b>\n{message}\n\nIntervention humaine requise !")
