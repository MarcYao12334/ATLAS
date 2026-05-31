"""
ATLAS — Configuration centralisée
Charge les variables d'environnement depuis .env
"""
from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    # ── Exchange ─────────────────────────────────────────────────────────────
    BINANCE_API_KEY: str = Field(default="", description="Clé API Binance")
    BINANCE_SECRET: str = Field(default="", description="Secret Binance")
    PAPER_TRADING: bool = Field(default=True, description="Mode paper trading")

    # ── Anthropic ────────────────────────────────────────────────────────────
    ANTHROPIC_API_KEY: str = Field(default="", description="Clé API Anthropic")

    # ── Paramètres trading ───────────────────────────────────────────────────
    ASSET: str = Field(default="BTC/USDT")
    TIMEFRAME: str = Field(default="1h")
    RISK_PCT: float = Field(default=0.02)
    MAX_POSITION_PCT: float = Field(default=0.20)
    SCORE_MIN_ENTRY: int = Field(default=70)
    SCORE_REDUCED_SIZE: int = Field(default=50)

    # ── Gestion du risque ────────────────────────────────────────────────────
    MAX_DAILY_LOSS_PCT: float = Field(default=0.05)
    MAX_DRAWDOWN_PCT: float = Field(default=0.15)
    MAX_CONSECUTIVE_LOSSES: int = Field(default=3)

    # ── Timing ───────────────────────────────────────────────────────────────
    ANALYSIS_INTERVAL_SEC: int = Field(default=300)
    NEWS_BLOCK_BEFORE_MIN: int = Field(default=30)
    PAUSE_AFTER_LOSSES_MIN: int = Field(default=120)

    # ── Base de données ──────────────────────────────────────────────────────
    DB_PATH: str = Field(default="atlas_trades.db")

    # ── Telegram ─────────────────────────────────────────────────────────────
    TELEGRAM_TOKEN: str = Field(default="")
    TELEGRAM_CHAT_ID: str = Field(default="")

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
