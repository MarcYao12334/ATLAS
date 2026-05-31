"""
ATLAS — Risk Manager (Agent 4)
Vérifie toutes les conditions de sécurité avant/pendant/après chaque trade
"""
from datetime import datetime, date
from loguru import logger
from config import settings
from modules.database import get_bot_state, set_bot_state


class RiskManager:
    def __init__(self, initial_balance: float):
        self.initial_balance = initial_balance
        self.daily_start_balance = initial_balance
        self.peak_balance = initial_balance
        self.consecutive_losses = 0
        self.pause_until: datetime | None = None
        self.daily_stop = False
        self.emergency_stop = False

    async def load_state(self):
        """Recharge l'état depuis la DB (redémarrage du bot)."""
        consec = await get_bot_state("consecutive_losses")
        if consec:
            self.consecutive_losses = int(consec)
        pause = await get_bot_state("pause_until")
        if pause:
            self.pause_until = datetime.fromisoformat(pause)

    async def save_state(self):
        await set_bot_state("consecutive_losses", str(self.consecutive_losses))
        if self.pause_until:
            await set_bot_state("pause_until", self.pause_until.isoformat())

    def calculate_position_size(
        self, balance: float, entry_price: float, stop_loss: float
    ) -> float:
        """
        Calcule la quantité à acheter en respectant la règle des 2%.
        quantity = (balance × risk_pct) / (entry_price - stop_loss)
        """
        risk_amount = balance * settings.RISK_PCT
        risk_per_unit = abs(entry_price - stop_loss)

        if risk_per_unit <= 0:
            logger.warning("Stop-loss invalide (= prix d'entrée), trade annulé")
            return 0.0

        quantity = risk_amount / risk_per_unit
        max_cost = balance * settings.MAX_POSITION_PCT
        max_quantity = max_cost / entry_price

        final_qty = min(quantity, max_quantity)
        cost = final_qty * entry_price

        logger.info(
            "Sizing — Risque: ${:.2f} | Qty: {:.6f} | Coût: ${:.2f} ({:.1f}% du capital)",
            risk_amount, final_qty, cost, (cost / balance) * 100
        )
        return round(final_qty, 6)

    def can_trade(self, balance: float) -> tuple[bool, str]:
        """
        Vérifie si le bot a le droit d'ouvrir un nouveau trade.
        Retourne (True/False, raison si False).
        """
        # Arrêt d'urgence
        if self.emergency_stop:
            return False, "EMERGENCY_STOP actif — intervention humaine requise"

        # Arrêt journalier
        if self.daily_stop:
            return False, "Limite de perte journalière atteinte — arrêt jusqu'à demain"

        # Pause après pertes consécutives
        if self.pause_until and datetime.utcnow() < self.pause_until:
            remaining = int((self.pause_until - datetime.utcnow()).total_seconds() / 60)
            return False, f"Pause active — {remaining} min restantes ({self.consecutive_losses} pertes consécutives)"

        # Perte journalière
        daily_loss_pct = (balance - self.daily_start_balance) / self.daily_start_balance
        if daily_loss_pct < -settings.MAX_DAILY_LOSS_PCT:
            self.daily_stop = True
            logger.warning("Limite perte journalière atteinte : {:.2f}%", daily_loss_pct * 100)
            return False, f"Perte journalière > {settings.MAX_DAILY_LOSS_PCT*100}%"

        # Drawdown total
        self.peak_balance = max(self.peak_balance, balance)
        drawdown = (balance - self.peak_balance) / self.peak_balance
        if drawdown < -settings.MAX_DRAWDOWN_PCT:
            self.emergency_stop = True
            logger.critical("DRAWDOWN CRITIQUE : {:.2f}% — Bot arrêté d'urgence", drawdown * 100)
            return False, f"Drawdown total > {settings.MAX_DRAWDOWN_PCT*100}% — ALERTE HUMAINE"

        # Solde insuffisant
        if balance < 10:
            return False, "Solde insuffisant (< $10)"

        return True, "OK"

    async def on_trade_closed(self, pnl_pct: float):
        """Appelé après la fermeture de chaque trade."""
        if pnl_pct < 0:
            self.consecutive_losses += 1
            logger.warning("Perte #{} consécutive", self.consecutive_losses)

            if self.consecutive_losses >= settings.MAX_CONSECUTIVE_LOSSES:
                from datetime import timedelta
                self.pause_until = datetime.utcnow() + timedelta(
                    minutes=settings.PAUSE_AFTER_LOSSES_MIN
                )
                logger.warning(
                    "{} pertes consécutives — Pause de {}min activée",
                    self.consecutive_losses, settings.PAUSE_AFTER_LOSSES_MIN
                )
        else:
            if self.consecutive_losses > 0:
                logger.info("Série de pertes réinitialisée (trade gagnant)")
            self.consecutive_losses = 0

        await self.save_state()

    def reset_daily(self, current_balance: float):
        """Réinitialise les compteurs journaliers (à appeler chaque minuit)."""
        self.daily_start_balance = current_balance
        self.daily_stop = False
        logger.info("Compteurs journaliers réinitialisés — Balance: ${:.2f}", current_balance)
