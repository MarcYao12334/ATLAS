"""
ATLAS — Module d'Apprentissage (v2 avec mémoire long terme)
Combine la mémoire court terme (50 derniers trades) et la mémoire long terme
pour construire un contexte d'apprentissage complet injecté dans le prompt Claude.
"""
from modules.database import get_recent_trades
from modules.memory import (
    load_memory, record_trade, build_memory_prompt,
    get_memory_summary, LongTermMemory
)
from loguru import logger

_mem: LongTermMemory | None = None


def get_memory() -> LongTermMemory:
    global _mem
    if _mem is None:
        _mem = load_memory()
    return _mem


async def on_trade_closed(trade: dict):
    """À appeler dès qu'un trade est fermé — met à jour toute la mémoire."""
    global _mem
    _mem = record_trade(get_memory(), trade)
    logger.info("Mémoire long terme mise à jour — {} trades au total", _mem.total_trades_ever)


async def build_learning_context(limit: int = 50) -> dict:
    """
    Construit le contexte complet d'apprentissage :
    - Mémoire court terme : 50 derniers trades (DB SQLite)
    - Mémoire long terme  : patterns, règles d'or, erreurs récurrentes
    """
    # ── Court terme (session actuelle + récent) ───────────────────────────────
    trades = await get_recent_trades(limit)
    closed = [t for t in trades if t.get("closed_at") and t.get("pnl_pct") is not None]

    if not closed:
        short_term_text = "Pas encore de trades fermés dans cette session."
        stats = {}
        warnings = []
        strengths = []
        consecutive_losses = 0
    else:
        wins   = [t for t in closed if t["result"] == "WIN"]
        losses = [t for t in closed if t["result"] == "LOSS"]
        total  = len(closed)

        win_rate     = round(len(wins) / total * 100, 1)
        avg_win_pct  = round(sum(t["pnl_pct"] for t in wins) / len(wins), 2) if wins else 0
        avg_loss_pct = round(sum(t["pnl_pct"] for t in losses) / len(losses), 2) if losses else 0
        gross_gains  = sum(t["pnl_pct"] for t in wins) if wins else 0
        gross_losses = abs(sum(t["pnl_pct"] for t in losses)) if losses else 0.001
        profit_factor = round(gross_gains / gross_losses, 2)

        consecutive_losses = 0
        for t in sorted(closed, key=lambda x: x["closed_at"], reverse=True):
            if t["result"] == "LOSS": consecutive_losses += 1
            else: break

        # Analyse patterns court terme
        warnings  = []
        strengths = []

        rsi_losses = [t for t in losses if t.get("rsi_entry") and t["rsi_entry"] > 65]
        rsi_wins   = [t for t in wins   if t.get("rsi_entry") and t["rsi_entry"] < 35]
        if len(rsi_losses) >= 2:
            warnings.append(f"RSI > 65 à l'entrée : {len(rsi_losses)} pertes récentes")
        if len(rsi_wins) >= 2:
            strengths.append(f"RSI < 35 : {len(rsi_wins)} gains récents ({round(len(rsi_wins)/(len(rsi_wins)+len([t for t in losses if t.get('rsi_entry') and t['rsi_entry'] < 35]))*100)}% WR)")

        volatile_losses = [t for t in losses if t.get("regime") == "VOLATILE"]
        if volatile_losses:
            warnings.append(f"Régime VOLATILE : {len(volatile_losses)} perte(s) récente(s)")

        last_10 = sorted(closed, key=lambda x: x["closed_at"], reverse=True)[:10]
        last_10_wr = round(sum(1 for t in last_10 if t["result"] == "WIN") / len(last_10) * 100, 1)
        if last_10_wr < 40 and len(last_10) >= 5:
            warnings.append(f"Win rate sur les 10 derniers : {last_10_wr}% — en baisse")

        recent_5 = sorted(closed, key=lambda x: x["closed_at"], reverse=True)[:5]
        trades_lines = [
            f"  {t['direction']} @ {t['entry_price']} → {t['exit_price']} | "
            f"PnL: {'+' if t['pnl_pct'] > 0 else ''}{t['pnl_pct']:.2f}% | "
            f"RSI: {t.get('rsi_entry','?')} | Régime: {t.get('regime','?')} | "
            f"Setup: {t.get('setup_tag','?')}"
            for t in recent_5
        ]
        short_term_text = "\n".join(trades_lines) or "Aucun."
        stats = {
            "total": total, "wins": len(wins), "losses": len(losses),
            "win_rate": win_rate, "profit_factor": profit_factor,
            "avg_win_pct": avg_win_pct, "avg_loss_pct": avg_loss_pct,
            "consecutive_losses": consecutive_losses,
            "last_10_win_rate": last_10_wr if closed else 0,
        }

    # ── Long terme (toute la durée de vie du bot) ─────────────────────────────
    mem = get_memory()
    long_term_text = build_memory_prompt(mem)
    mem_summary    = get_memory_summary(mem)

    # ── Injection complète dans le prompt ─────────────────────────────────────
    warnings_text  = "\n".join(f"  ⚠ {w}" for w in warnings)  if warnings  else "  ✓ Aucun pattern négatif récent."
    strengths_text = "\n".join(f"  ✓ {s}" for s in strengths) if strengths else "  - Données insuffisantes."

    prompt_injection = f"""
{long_term_text}

─────────────────────────────────────────────
PERFORMANCE SESSION ACTUELLE ({stats.get('total', 0)} trades) :
  Win Rate       : {stats.get('win_rate', '—')}%
  Profit Factor  : {stats.get('profit_factor', '—')}
  Gain moyen     : +{stats.get('avg_win_pct', 0):.2f}%
  Perte moyenne  : {stats.get('avg_loss_pct', 0):.2f}%
  Pertes consécutives actuelles : {consecutive_losses}

SIGNAUX D'ALERTE SESSION :
{warnings_text}

SIGNAUX POSITIFS SESSION :
{strengths_text}

5 DERNIERS TRADES :
{short_term_text}
"""

    return {
        "summary": f"LT: {mem_summary['total_trades']} trades | WR: {mem_summary['win_rate']}% | {mem_summary['golden_rules']} règles d'or",
        "stats": stats,
        "warnings": warnings,
        "strengths": strengths,
        "prompt_injection": prompt_injection,
        "consecutive_losses": consecutive_losses,
        "memory_summary": mem_summary,
    }
