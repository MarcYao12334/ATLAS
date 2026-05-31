"""
ATLAS — Trade Executor (Agent 3)
Gère les ordres via ccxt (Binance) et suit les positions ouvertes
"""
import ccxt.async_support as ccxt
from loguru import logger
from config import settings
from modules.database import save_trade_open, save_trade_close
from modules.risk_manager import RiskManager
from modules.learning_module import on_trade_closed as memory_on_closed


def create_exchange() -> ccxt.binance:
    """Crée et configure l'instance Binance (Testnet ou Live)."""
    exchange = ccxt.binance({
        "apiKey": settings.BINANCE_API_KEY,
        "secret": settings.BINANCE_SECRET,
        "enableRateLimit": True,
        "options": {"defaultType": "spot"},
    })

    if settings.PAPER_TRADING:
        # Testnet Binance Spot
        exchange.set_sandbox_mode(True)
        logger.info("Mode PAPER TRADING activé (Binance Testnet)")
    else:
        logger.warning("Mode LIVE activé — capital réel engagé !")

    return exchange


class TradeExecutor:
    def __init__(self, risk_manager: RiskManager):
        self.exchange = create_exchange()
        self.risk_manager = risk_manager
        self.open_position: dict | None = None
        self.open_trade_id: int | None = None

    async def fetch_balance(self) -> float:
        """Récupère le solde USDT disponible."""
        try:
            balance = await self.exchange.fetch_balance()
            usdt = float(balance["USDT"]["free"])
            logger.debug("Solde USDT disponible : ${:.2f}", usdt)
            return usdt
        except Exception as e:
            logger.error("Erreur fetch_balance : {}", e)
            return 0.0

    async def fetch_ohlcv(self, symbol: str, timeframe: str,
                          limit: int = 210) -> list[list]:
        """Récupère les bougies OHLCV depuis Binance."""
        try:
            ohlcv = await self.exchange.fetch_ohlcv(symbol, timeframe, limit=limit)
            logger.debug("OHLCV récupérés : {} bougies pour {}", len(ohlcv), symbol)
            return ohlcv
        except Exception as e:
            logger.error("Erreur fetch_ohlcv {}/{} : {}", symbol, timeframe, e)
            return []

    async def open_long(
        self, symbol: str, entry_price: float, stop_loss: float,
        take_profit: float, score: int, rsi: float,
        regime: str, setup_tag: str, confidence: int
    ) -> bool:
        """Ouvre une position long (achat au marché)."""
        balance = await self.fetch_balance()
        can, reason = self.risk_manager.can_trade(balance)
        if not can:
            logger.warning("Trade refusé par RiskManager : {}", reason)
            return False

        quantity = self.risk_manager.calculate_position_size(
            balance, entry_price, stop_loss
        )
        if quantity <= 0:
            return False

        # Sizing réduit si score modéré
        if score < settings.SCORE_MIN_ENTRY and score >= settings.SCORE_REDUCED_SIZE:
            quantity *= 0.5
            logger.info("Sizing réduit à 50% (score modéré : {})", score)

        try:
            if not settings.PAPER_TRADING:
                order = await self.exchange.create_market_buy_order(symbol, quantity)
                actual_price = float(order["average"] or entry_price)
            else:
                # Simulation paper trading
                actual_price = entry_price
                order = {"id": f"paper_{symbol}_{int(entry_price)}"}

            self.open_position = {
                "symbol": symbol,
                "direction": "LONG",
                "entry_price": actual_price,
                "stop_loss": stop_loss,
                "take_profit": take_profit,
                "quantity": quantity,
                "order_id": order.get("id"),
                "regime": regime,
                "rsi_entry": rsi,
                "setup_tag": setup_tag,
            }

            self.open_trade_id = await save_trade_open({
                "asset": symbol, "direction": "LONG",
                "entry_price": actual_price, "stop_loss": stop_loss,
                "take_profit": take_profit, "quantity": quantity,
                "score_entry": score, "rsi_entry": rsi,
                "regime": regime, "setup_tag": setup_tag,
                "confidence": confidence,
            })

            logger.success(
                "LONG ouvert : {} unités {} @ {} | SL: {} | TP: {}",
                quantity, symbol, actual_price, stop_loss, take_profit
            )
            return True

        except Exception as e:
            logger.error("Erreur open_long {} : {}", symbol, e)
            return False

    async def close_position(
        self, current_price: float, exit_reason: str = "MANUAL",
        post_mortem: str = ""
    ) -> dict | None:
        """Ferme la position ouverte (vente au marché)."""
        if not self.open_position or not self.open_trade_id:
            logger.warning("close_position appelé sans position ouverte")
            return None

        pos = self.open_position
        quantity = pos["quantity"]
        symbol = pos["symbol"]

        try:
            if not settings.PAPER_TRADING:
                order = await self.exchange.create_market_sell_order(symbol, quantity)
                actual_exit = float(order["average"] or current_price)
            else:
                actual_exit = current_price

            pnl_pct = ((actual_exit - pos["entry_price"]) / pos["entry_price"]) * 100
            pnl_usd = (actual_exit - pos["entry_price"]) * quantity

            close_data = {
                "exit_price": actual_exit,
                "pnl_pct": round(pnl_pct, 4),
                "pnl_usd": round(pnl_usd, 4),
                "exit_reason": exit_reason,
                "post_mortem": post_mortem,
            }

            await save_trade_close(self.open_trade_id, close_data)
            await self.risk_manager.on_trade_closed(pnl_pct)

            await memory_on_closed({
                "pnl_pct": pnl_pct,
                "setup_tag": pos.get("setup_tag", "UNKNOWN"),
                "regime": pos.get("regime", "RANGING"),
                "rsi_entry": pos.get("rsi_entry"),
                "exit_reason": exit_reason,
            })

            result_emoji = "✅" if pnl_pct > 0 else "❌"
            logger.log(
                "SUCCESS" if pnl_pct > 0 else "WARNING",
                "{} Position fermée : {} @ {} | PnL: {:+.2f}% (${:+.2f}) | Raison: {}",
                result_emoji, symbol, actual_exit, pnl_pct, pnl_usd, exit_reason
            )

            self.open_position = None
            self.open_trade_id = None
            return close_data

        except Exception as e:
            logger.error("Erreur close_position {} : {}", symbol, e)
            return None

    async def check_sl_tp(self, current_price: float) -> str | None:
        """
        Vérifie si le SL ou TP est atteint.
        Retourne 'SL', 'TP' ou None.
        """
        if not self.open_position:
            return None

        pos = self.open_position
        if current_price <= pos["stop_loss"]:
            logger.warning("STOP-LOSS atteint ! {} <= {}", current_price, pos["stop_loss"])
            await self.close_position(
                current_price,
                exit_reason="SL",
                post_mortem="Stop-loss déclenché automatiquement"
            )
            return "SL"

        if pos.get("take_profit") and current_price >= pos["take_profit"]:
            logger.success("TAKE-PROFIT atteint ! {} >= {}", current_price, pos["take_profit"])
            await self.close_position(
                current_price,
                exit_reason="TP1",
                post_mortem="Take-profit TP1 atteint"
            )
            return "TP"

        return None

    async def close(self):
        """Ferme proprement la connexion à l'exchange."""
        await self.exchange.close()
