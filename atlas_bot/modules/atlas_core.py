"""
ATLAS — Cerveau IA (Agent 2)
Intégration du prompt ATLAS avec l'API Claude Anthropic
Reçoit les indicateurs + apprentissage → retourne une décision JSON
"""
import json
import anthropic
from loguru import logger
from config import settings
from modules.indicators import Indicators


client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)


def build_atlas_prompt(
    asset: str,
    timeframe: str,
    current_price: float,
    indicators: Indicators,
    balance: float,
    position: dict | None,
    learning_context: str,
    recent_prices: list[float],
) -> str:
    """Construit le prompt complet envoyé à Claude."""

    pos_info = "Aucune position ouverte."
    if position:
        unrealized = ((current_price - position["entry_price"]) / position["entry_price"]) * 100
        pos_info = (
            f"Position ouverte : LONG {position['quantity']} unités @ {position['entry_price']} "
            f"| SL: {position.get('stop_loss', 'N/A')} | TP: {position.get('take_profit', 'N/A')} "
            f"| P&L non réalisé : {unrealized:+.2f}%"
        )

    prompt = f"""Tu es ATLAS, un bot de trading algorithmique expert. Analyse le marché et prends une décision précise.

═══════════════════════════════════════════════════
DONNÉES DE MARCHÉ
═══════════════════════════════════════════════════
Actif        : {asset}
Timeframe    : {timeframe}
Prix actuel  : {current_price}
Solde dispo  : ${balance:.2f}
{pos_info}

INDICATEURS TECHNIQUES :
  RSI(14)        : {indicators.rsi}
  MACD           : {indicators.macd:.6f} | Signal: {indicators.macd_signal:.6f} | Histo: {indicators.macd_histogram:.6f}
  EMA20          : {indicators.ema20}
  EMA50          : {indicators.ema50}
  EMA200         : {indicators.ema200}
  BB Upper       : {indicators.bb_upper}
  BB Mid         : {indicators.bb_mid}
  BB Lower       : {indicators.bb_lower}
  ATR(14)        : {indicators.atr}
  Momentum(10)   : {indicators.momentum_10:+.2f}%
  Volume ratio   : {indicators.volume_ratio}x (vs moyenne 20 bougies)
  Régime         : {indicators.regime}
  Score confluenc: {indicators.score}/100

Prix récents (10 dernières bougies fermetures) :
  {' → '.join(str(p) for p in recent_prices[-10:])}

═══════════════════════════════════════════════════
HISTORIQUE & APPRENTISSAGE
═══════════════════════════════════════════════════
{learning_context}

═══════════════════════════════════════════════════
RÈGLES NON NÉGOCIABLES
═══════════════════════════════════════════════════
1. Score < 50 → HOLD obligatoire
2. Régime VOLATILE → HOLD sauf confirmation triple
3. Ne jamais risquer > 2% du capital par trade
4. Stop-loss TOUJOURS défini avant d'entrer
5. Ratio R/R minimum 1:2
6. Apprendre des patterns perdants listés ci-dessus
7. Si en position et signal inverse fort → CLOSE

═══════════════════════════════════════════════════
DÉCISION REQUISE
═══════════════════════════════════════════════════
Réponds UNIQUEMENT avec un objet JSON valide, sans texte avant ni après.
Format exact attendu :

{{
  "action": "BUY" | "SELL" | "CLOSE" | "HOLD" | "EMERGENCY_STOP",
  "direction": "LONG" | "SHORT" | null,
  "confidence": <entier 0-100>,
  "score_used": <score de confluence utilisé>,
  "reasoning": "<explication en 1-2 phrases>",
  "key_signal": "<indicateur déclencheur principal>",
  "stop_loss": <float ou null>,
  "take_profit_1": <float ou null>,
  "take_profit_2": <float ou null>,
  "risk_level": "LOW" | "MEDIUM" | "HIGH",
  "setup_tag": "<label du setup ex: RSI_OVERSOLD_EMA20_BOUNCE>",
  "warnings": ["<warning 1>", "<warning 2>"]
}}"""

    return prompt


async def get_atlas_decision(
    asset: str,
    timeframe: str,
    current_price: float,
    indicators: Indicators,
    balance: float,
    position: dict | None,
    learning_context: str,
    recent_prices: list[float],
) -> dict | None:
    """
    Appelle Claude avec le prompt ATLAS et retourne la décision parsée.
    Retourne None en cas d'erreur.
    """
    prompt = build_atlas_prompt(
        asset, timeframe, current_price, indicators,
        balance, position, learning_context, recent_prices
    )

    try:
        logger.info("Envoi analyse ATLAS à Claude — {} @ {} | Score: {}",
                    asset, current_price, indicators.score)

        message = await client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=1024,
            messages=[{"role": "user", "content": prompt}]
        )

        raw = message.content[0].text.strip()

        # Nettoyage des éventuels backticks
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        raw = raw.strip()

        decision = json.loads(raw)

        logger.info(
            "Décision ATLAS : {} | Confiance: {}% | Signal: {} | Risque: {}",
            decision.get("action"),
            decision.get("confidence"),
            decision.get("key_signal"),
            decision.get("risk_level")
        )

        return decision

    except json.JSONDecodeError as e:
        logger.error("Erreur parsing JSON réponse Claude : {} | Raw: {}", e, raw[:200])
        return None
    except anthropic.APIError as e:
        logger.error("Erreur API Anthropic : {}", e)
        return None
    except Exception as e:
        logger.error("Erreur inattendue dans atlas_core : {}", e)
        return None
