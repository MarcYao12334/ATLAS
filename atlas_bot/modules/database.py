"""
ATLAS — Module Database (SQLite async)
Stockage des trades, de la config et des métriques d'apprentissage
"""
import aiosqlite
from datetime import datetime
from loguru import logger
from config import settings


async def init_db():
    """Crée les tables si elles n'existent pas encore."""
    async with aiosqlite.connect(settings.DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS trades (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                asset       TEXT    NOT NULL,
                direction   TEXT    NOT NULL,  -- LONG | SHORT
                entry_price REAL    NOT NULL,
                exit_price  REAL,
                stop_loss   REAL,
                take_profit REAL,
                quantity    REAL    NOT NULL,
                pnl_pct     REAL,
                pnl_usd     REAL,
                duration_s  INTEGER,
                exit_reason TEXT,              -- TP1|TP2|TP3|SL|MANUAL|EMERGENCY
                score_entry INTEGER,
                rsi_entry   REAL,
                regime      TEXT,
                setup_tag   TEXT,
                result      TEXT,              -- WIN | LOSS | BREAKEVEN
                post_mortem TEXT,
                confidence  INTEGER,
                opened_at   TEXT    NOT NULL,
                closed_at   TEXT
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS daily_stats (
                date            TEXT PRIMARY KEY,
                starting_balance REAL,
                ending_balance  REAL,
                total_trades    INTEGER DEFAULT 0,
                wins            INTEGER DEFAULT 0,
                losses          INTEGER DEFAULT 0,
                daily_pnl_pct   REAL    DEFAULT 0.0,
                max_drawdown    REAL    DEFAULT 0.0,
                bot_stopped     INTEGER DEFAULT 0
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS bot_state (
                key     TEXT PRIMARY KEY,
                value   TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        await db.commit()
    logger.info("Base de données initialisée : {}", settings.DB_PATH)


async def save_trade_open(trade: dict) -> int:
    """Enregistre l'ouverture d'un trade. Retourne l'ID."""
    async with aiosqlite.connect(settings.DB_PATH) as db:
        cursor = await db.execute("""
            INSERT INTO trades
                (asset, direction, entry_price, stop_loss, take_profit,
                 quantity, score_entry, rsi_entry, regime, setup_tag,
                 confidence, opened_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            trade["asset"], trade["direction"], trade["entry_price"],
            trade.get("stop_loss"), trade.get("take_profit"),
            trade["quantity"], trade.get("score_entry"),
            trade.get("rsi_entry"), trade.get("regime"),
            trade.get("setup_tag"), trade.get("confidence"),
            datetime.utcnow().isoformat()
        ))
        await db.commit()
        trade_id = cursor.lastrowid
    logger.info("Trade #{} ouvert : {} {} @ {}", trade_id,
                trade["direction"], trade["asset"], trade["entry_price"])
    return trade_id


async def save_trade_close(trade_id: int, close_data: dict):
    """Met à jour le trade à sa fermeture."""
    opened_at_row = None
    async with aiosqlite.connect(settings.DB_PATH) as db:
        row = await (await db.execute(
            "SELECT opened_at, entry_price FROM trades WHERE id=?", (trade_id,)
        )).fetchone()
        if row:
            opened_at = datetime.fromisoformat(row[0])
            duration = int((datetime.utcnow() - opened_at).total_seconds())
        else:
            duration = 0

        result = "WIN" if (close_data.get("pnl_pct", 0) > 0) else \
                 "LOSS" if (close_data.get("pnl_pct", 0) < 0) else "BREAKEVEN"

        await db.execute("""
            UPDATE trades SET
                exit_price  = ?,
                pnl_pct     = ?,
                pnl_usd     = ?,
                duration_s  = ?,
                exit_reason = ?,
                result      = ?,
                post_mortem = ?,
                closed_at   = ?
            WHERE id = ?
        """, (
            close_data["exit_price"],
            close_data.get("pnl_pct"),
            close_data.get("pnl_usd"),
            duration,
            close_data.get("exit_reason", "MANUAL"),
            result,
            close_data.get("post_mortem", ""),
            datetime.utcnow().isoformat(),
            trade_id
        ))
        await db.commit()
    logger.info("Trade #{} fermé — Résultat : {} | PnL : {:.2f}%",
                trade_id, result, close_data.get("pnl_pct", 0))


async def get_recent_trades(limit: int = 50) -> list[dict]:
    """Récupère les N derniers trades fermés pour le module d'apprentissage."""
    async with aiosqlite.connect(settings.DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await (await db.execute("""
            SELECT * FROM trades
            WHERE closed_at IS NOT NULL
            ORDER BY closed_at DESC
            LIMIT ?
        """, (limit,))).fetchall()
    return [dict(r) for r in rows]


async def get_bot_state(key: str) -> str | None:
    """Lit une valeur de l'état persistent du bot."""
    async with aiosqlite.connect(settings.DB_PATH) as db:
        row = await (await db.execute(
            "SELECT value FROM bot_state WHERE key=?", (key,)
        )).fetchone()
    return row[0] if row else None


async def set_bot_state(key: str, value: str):
    """Sauvegarde une valeur d'état du bot."""
    async with aiosqlite.connect(settings.DB_PATH) as db:
        await db.execute("""
            INSERT INTO bot_state (key, value, updated_at)
            VALUES (?,?,?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value,
                                            updated_at=excluded.updated_at
        """, (key, value, datetime.utcnow().isoformat()))
        await db.commit()
