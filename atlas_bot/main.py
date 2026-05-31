"""
ATLAS — Point d'entrée principal
Boucle de trading autonome avec IA Claude + Binance
"""
import asyncio
import sys
from datetime import datetime, time as dtime
from loguru import logger

from config import settings
from modules.database import init_db, set_bot_state
from modules.indicators import calculate_all
from modules.atlas_core import get_atlas_decision
from modules.trade_executor import TradeExecutor
from modules.risk_manager import RiskManager
from modules.learning_module import build_learning_context
from modules.notifier import notify_alert, notify_buy, notify_close, notify_emergency


# ─── Configuration des logs ──────────────────────────────────────────────────
logger.remove()
logger.add(sys.stdout, level="INFO",
           format="<green>{time:HH:mm:ss}</green> | <level>{level:<8}</level> | {message}")
logger.add("logs/atlas_{time:YYYY-MM-DD}.log", rotation="00:00", retention="30 days",
           level="DEBUG", encoding="utf-8")


class ATLASBot:
    def __init__(self):
        self.running = False
        self.cycle_count = 0
        self.balance = 0.0
        self.risk_manager: RiskManager | None = None
        self.executor: TradeExecutor | None = None

    async def startup(self):
        """Initialisation complète du bot."""
        logger.info("═" * 50)
        logger.info(" ATLAS — Algorithmic Trading & Learning Autonomous System")
        logger.info(" Mode : {}", "PAPER TRADING" if settings.PAPER_TRADING else "⚠ LIVE")
        logger.info(" Actif : {} | Timeframe : {}", settings.ASSET, settings.TIMEFRAME)
        logger.info("═" * 50)

        # Init base de données
        import os
        os.makedirs("logs", exist_ok=True)
        await init_db()

        # Récupérer le solde initial
        temp_executor = TradeExecutor(RiskManager(0))
        self.balance = await temp_executor.fetch_balance()
        await temp_executor.close()

        if self.balance <= 0:
            logger.error("Solde USDT = 0. Vérifie tes clés API Binance.")
            return False

        logger.info("Solde initial : ${:.2f} USDT", self.balance)

        # Init modules
        self.risk_manager = RiskManager(self.balance)
        await self.risk_manager.load_state()
        self.executor = TradeExecutor(self.risk_manager)

        await set_bot_state("started_at", datetime.utcnow().isoformat())
        await set_bot_state("asset", settings.ASSET)
        await set_bot_state("timeframe", settings.TIMEFRAME)

        self.running = True
        return True

    async def run_cycle(self):
        """Exécute un cycle complet d'analyse et de décision."""
        self.cycle_count += 1
        logger.info("── Cycle #{} ──────────────────────────", self.cycle_count)

        # 1. Récupérer les données marché
        ohlcv = await self.executor.fetch_ohlcv(settings.ASSET, settings.TIMEFRAME)
        if len(ohlcv) < 30:
            logger.warning("Données insuffisantes ({}), cycle ignoré", len(ohlcv))
            return

        current_price = float(ohlcv[-1][4])
        recent_prices = [float(c[4]) for c in ohlcv[-10:]]

        # 2. Vérifier SL/TP de la position ouverte
        if self.executor.open_position:
            triggered = await self.executor.check_sl_tp(current_price)
            if triggered:
                await notify_close(
                    settings.ASSET, current_price,
                    0, 0,  # PnL déjà loggé dans close_position
                    f"Auto-{triggered}"
                )

        # 3. Calculer les indicateurs
        try:
            indicators = calculate_all(ohlcv)
        except ValueError as e:
            logger.warning("Erreur calcul indicateurs : {}", e)
            return

        logger.info(
            "Prix: {} | RSI: {} | Score: {}/100 | Régime: {}",
            current_price, indicators.rsi, indicators.score, indicators.regime
        )

        # 4. Vérification risque avant analyse IA
        self.balance = await self.executor.fetch_balance()
        can_trade, block_reason = self.risk_manager.can_trade(self.balance)

        if not can_trade and not self.executor.open_position:
            logger.warning("Analyse IA ignorée : {}", block_reason)
            return

        # 5. Contexte d'apprentissage
        learning = await build_learning_context(limit=50)
        logger.debug("Apprentissage : {}", learning["summary"])

        # Alerte si trop de pertes consécutives
        if learning["consecutive_losses"] >= settings.MAX_CONSECUTIVE_LOSSES - 1:
            await notify_alert(
                f"{learning['consecutive_losses']} pertes consécutives — Prudence maximale"
            )

        # 6. Décision ATLAS (Claude API)
        decision = await get_atlas_decision(
            asset=settings.ASSET,
            timeframe=settings.TIMEFRAME,
            current_price=current_price,
            indicators=indicators,
            balance=self.balance,
            position=self.executor.open_position,
            learning_context=learning["prompt_injection"],
            recent_prices=recent_prices,
        )

        if not decision:
            logger.warning("Aucune décision reçue de Claude, cycle ignoré")
            return

        # 7. Exécuter la décision
        action = decision.get("action", "HOLD")
        confidence = decision.get("confidence", 0)
        stop_loss = decision.get("stop_loss")
        take_profit = decision.get("take_profit_1")
        setup_tag = decision.get("setup_tag", "UNKNOWN")
        reasoning = decision.get("reasoning", "")

        if action == "EMERGENCY_STOP":
            self.risk_manager.emergency_stop = True
            logger.critical("EMERGENCY_STOP demandé par ATLAS : {}", reasoning)
            await notify_emergency(reasoning)
            self.running = False

        elif action == "BUY" and not self.executor.open_position:
            if can_trade and stop_loss and take_profit:
                success = await self.executor.open_long(
                    symbol=settings.ASSET,
                    entry_price=current_price,
                    stop_loss=stop_loss,
                    take_profit=take_profit,
                    score=indicators.score,
                    rsi=indicators.rsi,
                    regime=indicators.regime,
                    setup_tag=setup_tag,
                    confidence=confidence,
                )
                if success:
                    await notify_buy(
                        settings.ASSET, current_price,
                        self.executor.open_position["quantity"],
                        stop_loss, take_profit, confidence, reasoning
                    )
            else:
                logger.warning("BUY ignoré — can_trade:{} SL:{} TP:{}", can_trade, stop_loss, take_profit)

        elif action in ("SELL", "CLOSE") and self.executor.open_position:
            result = await self.executor.close_position(
                current_price,
                exit_reason="ATLAS_SIGNAL",
                post_mortem=reasoning
            )
            if result:
                await notify_close(
                    settings.ASSET, current_price,
                    result["pnl_pct"], result["pnl_usd"], "Signal ATLAS"
                )

        elif action == "HOLD":
            logger.info("HOLD — {} (confiance: {}%)", reasoning[:80], confidence)

        # 8. Reset journalier à minuit
        now = datetime.utcnow()
        if now.hour == 0 and now.minute < 6:
            self.risk_manager.reset_daily(self.balance)

    async def run(self):
        """Lance la boucle principale infinie."""
        if not await self.startup():
            return

        logger.info("Bot démarré — Analyse toutes les {}s", settings.ANALYSIS_INTERVAL_SEC)

        try:
            while self.running:
                try:
                    await self.run_cycle()
                except Exception as e:
                    logger.error("Erreur dans run_cycle : {}", e, exc_info=True)
                    await notify_alert(f"Erreur cycle #{self.cycle_count}: {str(e)[:200]}")

                await asyncio.sleep(settings.ANALYSIS_INTERVAL_SEC)

        except KeyboardInterrupt:
            logger.info("Arrêt manuel (Ctrl+C)")
        finally:
            await self.shutdown()

    async def shutdown(self):
        """Nettoyage avant arrêt."""
        logger.info("Arrêt d'ATLAS...")
        if self.executor:
            if self.executor.open_position:
                logger.warning(
                    "Position ouverte à l'arrêt : {} {}",
                    self.executor.open_position["direction"],
                    self.executor.open_position["symbol"]
                )
            await self.executor.close()
        await set_bot_state("stopped_at", datetime.utcnow().isoformat())
        logger.info("ATLAS arrêté proprement. {} cycles effectués.", self.cycle_count)


if __name__ == "__main__":
    bot = ATLASBot()
    asyncio.run(bot.run())
