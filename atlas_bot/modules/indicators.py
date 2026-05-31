"""
ATLAS — Module Indicateurs Techniques
Calcul de RSI, MACD, EMA, Bollinger Bands, ATR et régime de marché
"""
import numpy as np
import pandas as pd
from dataclasses import dataclass
from typing import Literal


@dataclass
class Indicators:
    rsi: float
    macd: float
    macd_signal: float
    macd_histogram: float
    ema20: float
    ema50: float
    ema200: float
    bb_upper: float
    bb_mid: float
    bb_lower: float
    atr: float
    momentum_10: float          # % variation sur 10 bougies
    volume_ratio: float         # Volume actuel / moyenne 20 bougies
    regime: Literal["TRENDING_UP", "TRENDING_DOWN", "RANGING", "VOLATILE"]
    score: int                  # Score de confluence 0-100


def compute_rsi(closes: np.ndarray, period: int = 14) -> float:
    if len(closes) < period + 1:
        return 50.0
    deltas = np.diff(closes)
    gains = np.where(deltas > 0, deltas, 0)
    losses = np.where(deltas < 0, -deltas, 0)
    avg_gain = np.mean(gains[-period:])
    avg_loss = np.mean(losses[-period:])
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def compute_ema(closes: np.ndarray, period: int) -> float:
    if len(closes) < period:
        return float(closes[-1])
    series = pd.Series(closes)
    return round(float(series.ewm(span=period, adjust=False).mean().iloc[-1]), 4)


def compute_macd(closes: np.ndarray,
                 fast: int = 12, slow: int = 26, signal: int = 9
                 ) -> tuple[float, float, float]:
    series = pd.Series(closes)
    ema_fast = series.ewm(span=fast, adjust=False).mean()
    ema_slow = series.ewm(span=slow, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    histogram = macd_line - signal_line
    return (
        round(float(macd_line.iloc[-1]), 6),
        round(float(signal_line.iloc[-1]), 6),
        round(float(histogram.iloc[-1]), 6),
    )


def compute_bollinger(closes: np.ndarray, period: int = 20,
                      std_dev: float = 2.0) -> tuple[float, float, float]:
    if len(closes) < period:
        p = float(closes[-1])
        return p, p, p
    window = closes[-period:]
    mid = np.mean(window)
    std = np.std(window, ddof=1)
    return (
        round(mid + std_dev * std, 4),
        round(mid, 4),
        round(mid - std_dev * std, 4),
    )


def compute_atr(highs: np.ndarray, lows: np.ndarray,
                closes: np.ndarray, period: int = 14) -> float:
    if len(closes) < period + 1:
        return float(highs[-1] - lows[-1])
    tr_list = []
    for i in range(1, len(closes)):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
        tr_list.append(tr)
    return round(float(np.mean(tr_list[-period:])), 4)


def detect_regime(closes: np.ndarray, atr: float,
                  ema20: float, ema50: float, ema200: float) -> str:
    """Détermine le régime de marché actuel."""
    price = closes[-1]

    # Volatilité relative (ATR / prix)
    atr_pct = (atr / price) * 100

    # Alignement des EMAs
    emas_bullish = ema20 > ema50 > ema200
    emas_bearish = ema20 < ema50 < ema200
    price_above = price > ema20

    if atr_pct > 3.0:
        return "VOLATILE"
    elif emas_bullish and price_above:
        return "TRENDING_UP"
    elif emas_bearish and not price_above:
        return "TRENDING_DOWN"
    else:
        return "RANGING"


def compute_confluence_score(
    rsi: float, macd_histo: float, closes: np.ndarray,
    ema20: float, ema50: float, ema200: float,
    bb_upper: float, bb_lower: float, volume_ratio: float,
    regime: str
) -> int:
    """
    Calcule un score de confluence haussier sur 100 points.
    Score > 70 = signal fort, 50-70 = modéré, < 50 = HOLD
    """
    price = closes[-1]
    score = 0

    # ── RSI (20 pts) ─────────────────────────────────────────────────────────
    if rsi < 30:
        score += 20          # Survente → signal achat fort
    elif rsi < 40:
        score += 12
    elif rsi > 70:
        score -= 10          # Surachat → pénalité
    elif rsi > 60:
        score -= 5

    # ── MACD (20 pts) ────────────────────────────────────────────────────────
    if macd_histo > 0:
        score += 20 if macd_histo > 0.001 else 10
    else:
        score -= 5

    # ── EMA Stack (20 pts) ───────────────────────────────────────────────────
    if ema20 > ema50 > ema200 and price > ema20:
        score += 20
    elif ema20 > ema50 and price > ema20:
        score += 12
    elif price > ema20:
        score += 6

    # ── Bollinger Bands (15 pts) ─────────────────────────────────────────────
    bb_range = bb_upper - bb_lower
    if bb_range > 0:
        position = (price - bb_lower) / bb_range
        if position < 0.2:
            score += 15     # Rebond sur bande basse
        elif position > 0.8:
            score -= 8      # Rejet sur bande haute
        elif 0.4 < position < 0.6:
            score += 5

    # ── Volume (15 pts) ──────────────────────────────────────────────────────
    if volume_ratio > 1.5:
        score += 15
    elif volume_ratio > 1.2:
        score += 8
    elif volume_ratio < 0.7:
        score -= 5

    # ── Ajustement selon le régime ───────────────────────────────────────────
    if regime == "VOLATILE":
        score = int(score * 0.5)    # Pénalité forte en régime volatile
    elif regime == "RANGING":
        score = int(score * 0.8)

    return max(0, min(100, score))


def calculate_all(ohlcv: list[list]) -> Indicators:
    """
    Point d'entrée principal. Reçoit une liste de bougies OHLCV
    (format ccxt : [timestamp, open, high, low, close, volume])
    et retourne tous les indicateurs calculés.
    """
    if len(ohlcv) < 26:
        raise ValueError(f"Besoin d'au moins 26 bougies, reçu : {len(ohlcv)}")

    data = np.array(ohlcv, dtype=float)
    highs  = data[:, 2]
    lows   = data[:, 3]
    closes = data[:, 4]
    volumes = data[:, 5]

    rsi   = compute_rsi(closes)
    macd, macd_sig, macd_histo = compute_macd(closes)
    ema20 = compute_ema(closes, 20)
    ema50 = compute_ema(closes, 50)
    ema200 = compute_ema(closes, 200) if len(closes) >= 200 else compute_ema(closes, len(closes))
    bb_upper, bb_mid, bb_lower = compute_bollinger(closes)
    atr = compute_atr(highs, lows, closes)

    momentum_10 = 0.0
    if len(closes) >= 10:
        momentum_10 = round(((closes[-1] - closes[-10]) / closes[-10]) * 100, 2)

    vol_avg20 = float(np.mean(volumes[-20:])) if len(volumes) >= 20 else float(np.mean(volumes))
    volume_ratio = round(float(volumes[-1]) / vol_avg20, 2) if vol_avg20 > 0 else 1.0

    regime = detect_regime(closes, atr, ema20, ema50, ema200)

    score = compute_confluence_score(
        rsi, macd_histo, closes,
        ema20, ema50, ema200,
        bb_upper, bb_lower,
        volume_ratio, regime
    )

    return Indicators(
        rsi=rsi, macd=macd, macd_signal=macd_sig,
        macd_histogram=macd_histo,
        ema20=ema20, ema50=ema50, ema200=ema200,
        bb_upper=bb_upper, bb_mid=bb_mid, bb_lower=bb_lower,
        atr=atr, momentum_10=momentum_10,
        volume_ratio=volume_ratio, regime=regime, score=score
    )
