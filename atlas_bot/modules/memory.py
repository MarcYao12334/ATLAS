"""
ATLAS — Mémoire Long Terme
Accumule les leçons apprises sur des semaines/mois.
Survit aux redémarrages. S'enrichit à chaque trade fermé.
"""
import json
import os
from datetime import datetime, timedelta
from dataclasses import dataclass, field, asdict
from typing import Optional
from loguru import logger


MEMORY_FILE = "atlas_memory.json"


# ─── Structures de données ────────────────────────────────────────────────────

@dataclass
class PatternStats:
    """Statistiques d'un pattern de trading spécifique."""
    name: str
    wins: int = 0
    losses: int = 0
    total_pnl: float = 0.0
    avg_pnl: float = 0.0
    win_rate: float = 0.0
    last_seen: str = ""
    active: bool = True          # False = pattern désactivé après trop de pertes
    consecutive_losses: int = 0
    best_pnl: float = 0.0
    worst_pnl: float = 0.0

    def update(self, pnl: float):
        if pnl > 0:
            self.wins += 1
            self.consecutive_losses = 0
        else:
            self.losses += 1
            self.consecutive_losses += 1
        self.total_pnl += pnl
        total = self.wins + self.losses
        self.avg_pnl = round(self.total_pnl / total, 3)
        self.win_rate = round(self.wins / total * 100, 1)
        self.best_pnl = max(self.best_pnl, pnl)
        self.worst_pnl = min(self.worst_pnl, pnl)
        self.last_seen = datetime.utcnow().isoformat()

        # Désactivation si 5 pertes consécutives sur ce pattern
        if self.consecutive_losses >= 5:
            self.active = False
            logger.warning(
                "Pattern '{}' DÉSACTIVÉ — {} pertes consécutives", self.name, self.consecutive_losses
            )

    def reactivate_if_due(self):
        """Réactive un pattern désactivé si le marché a changé (après 7 jours)."""
        if not self.active and self.last_seen:
            last = datetime.fromisoformat(self.last_seen)
            if datetime.utcnow() - last > timedelta(days=7):
                self.active = True
                self.consecutive_losses = 0
                logger.info("Pattern '{}' RÉACTIVÉ après 7 jours d'inactivité", self.name)


@dataclass
class RegimeStats:
    """Performance par régime de marché."""
    regime: str
    wins: int = 0
    losses: int = 0
    total_pnl: float = 0.0

    @property
    def win_rate(self) -> float:
        total = self.wins + self.losses
        return round(self.wins / total * 100, 1) if total else 0.0

    @property
    def total(self) -> int:
        return self.wins + self.losses

    def update(self, pnl: float):
        if pnl > 0: self.wins += 1
        else: self.losses += 1
        self.total_pnl += pnl


@dataclass
class RSIZoneStats:
    """Performance selon la zone RSI à l'entrée."""
    zone: str          # ex: "RSI_0_30", "RSI_30_50", "RSI_50_70", "RSI_70_100"
    wins: int = 0
    losses: int = 0
    total_pnl: float = 0.0

    @property
    def win_rate(self) -> float:
        total = self.wins + self.losses
        return round(self.wins / total * 100, 1) if total else 0.0

    def update(self, pnl: float):
        if pnl > 0: self.wins += 1
        else: self.losses += 1
        self.total_pnl += pnl


@dataclass
class GoldenRule:
    """Règle déduite automatiquement d'un pattern fort (>10 trades, WR>65%)."""
    rule: str
    source_pattern: str
    confidence: float
    created_at: str
    validated_by_trades: int


@dataclass
class LongTermMemory:
    """Structure principale de la mémoire long terme."""
    version: str = "2.0"
    created_at: str = ""
    last_updated: str = ""
    total_sessions: int = 0
    total_trades_ever: int = 0

    # Stats globales cumulées
    all_time_wins: int = 0
    all_time_losses: int = 0
    all_time_pnl: float = 0.0
    best_trade_pnl: float = 0.0
    worst_trade_pnl: float = 0.0
    max_drawdown_ever: float = 0.0

    # Patterns (setup_tag → PatternStats)
    patterns: dict = field(default_factory=dict)

    # Performance par régime
    regimes: dict = field(default_factory=lambda: {
        "TRENDING_UP": asdict(RegimeStats("TRENDING_UP")),
        "TRENDING_DOWN": asdict(RegimeStats("TRENDING_DOWN")),
        "RANGING": asdict(RegimeStats("RANGING")),
        "VOLATILE": asdict(RegimeStats("VOLATILE")),
    })

    # Performance par zone RSI
    rsi_zones: dict = field(default_factory=lambda: {
        "RSI_0_30":   asdict(RSIZoneStats("RSI_0_30")),
        "RSI_30_50":  asdict(RSIZoneStats("RSI_30_50")),
        "RSI_50_70":  asdict(RSIZoneStats("RSI_50_70")),
        "RSI_70_100": asdict(RSIZoneStats("RSI_70_100")),
    })

    # Règles d'or déduites automatiquement
    golden_rules: list = field(default_factory=list)

    # Erreurs récurrentes détectées
    recurring_mistakes: list = field(default_factory=list)

    # Journal de progression (1 entrée par semaine)
    weekly_journal: list = field(default_factory=list)


# ─── Fonctions principales ────────────────────────────────────────────────────

def load_memory() -> LongTermMemory:
    """Charge la mémoire depuis le fichier JSON. Crée une nouvelle si absente."""
    if os.path.exists(MEMORY_FILE):
        try:
            with open(MEMORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            mem = LongTermMemory(**data)
            mem.total_sessions += 1
            logger.info(
                "Mémoire long terme chargée — {} trades au total | WR historique: {:.1f}%",
                mem.total_trades_ever,
                (mem.all_time_wins / max(1, mem.total_trades_ever)) * 100
            )
            return mem
        except Exception as e:
            logger.error("Erreur chargement mémoire : {} — Création d'une nouvelle mémoire", e)

    mem = LongTermMemory(
        created_at=datetime.utcnow().isoformat(),
        total_sessions=1
    )
    logger.info("Nouvelle mémoire long terme créée : {}", MEMORY_FILE)
    save_memory(mem)
    return mem


def save_memory(mem: LongTermMemory):
    """Sauvegarde la mémoire dans le fichier JSON."""
    mem.last_updated = datetime.utcnow().isoformat()
    try:
        with open(MEMORY_FILE, "w", encoding="utf-8") as f:
            json.dump(asdict(mem), f, indent=2, ensure_ascii=False)
    except Exception as e:
        logger.error("Erreur sauvegarde mémoire : {}", e)


def _get_rsi_zone(rsi: Optional[float]) -> str:
    if rsi is None: return "RSI_30_50"
    if rsi < 30:  return "RSI_0_30"
    if rsi < 50:  return "RSI_30_50"
    if rsi < 70:  return "RSI_50_70"
    return "RSI_70_100"


def record_trade(mem: LongTermMemory, trade: dict) -> LongTermMemory:
    """
    Enregistre un trade fermé dans la mémoire long terme.
    Appelé automatiquement à chaque fermeture de position.
    """
    pnl = trade.get("pnl_pct", 0)
    setup = trade.get("setup_tag") or "UNKNOWN"
    regime = trade.get("regime") or "RANGING"
    rsi    = trade.get("rsi_entry")

    # ── Stats globales ────────────────────────────────────────────────────────
    mem.total_trades_ever += 1
    if pnl > 0: mem.all_time_wins += 1
    else: mem.all_time_losses += 1
    mem.all_time_pnl   = round(mem.all_time_pnl + pnl, 3)
    mem.best_trade_pnl  = max(mem.best_trade_pnl, pnl)
    mem.worst_trade_pnl = min(mem.worst_trade_pnl, pnl)

    # ── Pattern (setup_tag) ───────────────────────────────────────────────────
    if setup not in mem.patterns:
        mem.patterns[setup] = asdict(PatternStats(name=setup))
    p = PatternStats(**mem.patterns[setup])
    p.update(pnl)
    mem.patterns[setup] = asdict(p)

    # ── Régime de marché ──────────────────────────────────────────────────────
    if regime in mem.regimes:
        r = RegimeStats(**mem.regimes[regime])
        r.update(pnl)
        mem.regimes[regime] = asdict(r)

    # ── Zone RSI ──────────────────────────────────────────────────────────────
    zone = _get_rsi_zone(rsi)
    if zone in mem.rsi_zones:
        z = RSIZoneStats(**mem.rsi_zones[zone])
        z.update(pnl)
        mem.rsi_zones[zone] = asdict(z)

    # ── Déduction automatique des règles d'or ─────────────────────────────────
    mem = _derive_golden_rules(mem)
    mem = _detect_recurring_mistakes(mem)

    # ── Journal hebdomadaire ──────────────────────────────────────────────────
    mem = _update_weekly_journal(mem)

    save_memory(mem)
    logger.debug("Mémoire mise à jour — Trade #{} enregistré ({} setup)",
                 mem.total_trades_ever, setup)
    return mem


def _derive_golden_rules(mem: LongTermMemory) -> LongTermMemory:
    """Déduit automatiquement des règles d'or depuis les patterns forts."""
    new_rules = []

    # Règles depuis les patterns
    for name, data in mem.patterns.items():
        p = PatternStats(**data)
        total = p.wins + p.losses
        if total < 8:
            continue  # Pas assez de données

        rule = None
        if p.win_rate >= 65 and total >= 10:
            rule = f"FAVORISER le setup '{name}' — WR {p.win_rate}% sur {total} trades (gain moy: +{p.avg_pnl:.2f}%)"
        elif p.win_rate <= 35 and total >= 8:
            rule = f"ÉVITER le setup '{name}' — WR {p.win_rate}% sur {total} trades (perte moy: {p.avg_pnl:.2f}%)"

        if rule:
            # Éviter les doublons
            existing = [r["rule"] for r in mem.golden_rules]
            if rule not in existing:
                new_rules.append(asdict(GoldenRule(
                    rule=rule, source_pattern=name,
                    confidence=p.win_rate,
                    created_at=datetime.utcnow().isoformat(),
                    validated_by_trades=total
                )))

    # Règles depuis les zones RSI
    for zone, data in mem.rsi_zones.items():
        z = RSIZoneStats(**data)
        total = z.wins + z.losses
        if total < 8: continue
        rule = None
        if zone == "RSI_0_30" and z.win_rate >= 60:
            rule = f"RSI < 30 = zone de rebond validée — WR {z.win_rate}% ({total} trades)"
        elif zone == "RSI_70_100" and z.win_rate <= 40:
            rule = f"RSI > 70 = zone à éviter pour les achats — WR {z.win_rate}% ({total} trades)"
        if rule:
            existing = [r["rule"] for r in mem.golden_rules]
            if rule not in existing:
                new_rules.append(asdict(GoldenRule(
                    rule=rule, source_pattern=zone,
                    confidence=z.win_rate,
                    created_at=datetime.utcnow().isoformat(),
                    validated_by_trades=total
                )))

    # Règles depuis les régimes
    for regime_name, data in mem.regimes.items():
        r = RegimeStats(**data)
        if r.total < 8: continue
        rule = None
        if regime_name == "VOLATILE" and r.win_rate <= 40:
            rule = f"NE PAS trader en régime VOLATILE — WR {r.win_rate}% ({r.total} trades)"
        elif regime_name == "RANGING" and r.win_rate <= 45:
            rule = f"RÉDUIRE le sizing en régime RANGING — WR {r.win_rate}% ({r.total} trades)"
        if rule:
            existing = [r2["rule"] for r2 in mem.golden_rules]
            if rule not in existing:
                new_rules.append(asdict(GoldenRule(
                    rule=rule, source_pattern=regime_name,
                    confidence=r.win_rate,
                    created_at=datetime.utcnow().isoformat(),
                    validated_by_trades=r.total
                )))

    if new_rules:
        mem.golden_rules.extend(new_rules)
        for r in new_rules:
            logger.success("Nouvelle règle d'or déduite : {}", r["rule"])

    # Garder les 20 règles les plus récentes
    mem.golden_rules = sorted(
        mem.golden_rules, key=lambda x: x["validated_by_trades"], reverse=True
    )[:20]

    return mem


def _detect_recurring_mistakes(mem: LongTermMemory) -> LongTermMemory:
    """Identifie les erreurs qui reviennent souvent."""
    mistakes = []

    # Patterns désactivés
    for name, data in mem.patterns.items():
        p = PatternStats(**data)
        if not p.active:
            mistakes.append(f"Pattern '{name}' répétitivement perdant — désactivé ({p.consecutive_losses} pertes consécutives)")

    # Zone RSI la plus perdante
    worst_zone = min(mem.rsi_zones.items(),
                     key=lambda x: RSIZoneStats(**x[1]).win_rate
                     if (RSIZoneStats(**x[1]).wins + RSIZoneStats(**x[1]).losses) >= 5
                     else 999, default=None)
    if worst_zone:
        z = RSIZoneStats(**worst_zone[1])
        if (z.wins + z.losses) >= 5 and z.win_rate < 40:
            mistakes.append(f"Zone RSI '{worst_zone[0]}' systématiquement perdante — WR: {z.win_rate}%")

    mem.recurring_mistakes = mistakes[:10]
    return mem


def _update_weekly_journal(mem: LongTermMemory) -> LongTermMemory:
    """Ajoute une entrée dans le journal hebdomadaire tous les 20 trades."""
    if mem.total_trades_ever % 20 != 0:
        return mem

    total = mem.total_trades_ever
    wr = round(mem.all_time_wins / max(1, total) * 100, 1)
    entry = {
        "date": datetime.utcnow().strftime("%Y-%m-%d"),
        "trades": total,
        "win_rate": wr,
        "total_pnl": round(mem.all_time_pnl, 2),
        "golden_rules_count": len(mem.golden_rules),
        "active_patterns": sum(1 for p in mem.patterns.values() if PatternStats(**p).active),
        "note": f"Jalon {total} trades — WR global: {wr}%"
    }
    mem.weekly_journal.append(entry)
    logger.info("Journal hebdomadaire mis à jour — {} trades | WR: {}%", total, wr)
    return mem


def build_memory_prompt(mem: LongTermMemory) -> str:
    """
    Construit le bloc de mémoire long terme à injecter dans le prompt ATLAS.
    Résumé concis des leçons accumulées sur toute la durée de vie du bot.
    """
    total = mem.total_trades_ever
    if total == 0:
        return "Mémoire long terme : aucun historique. Premier démarrage du bot."

    wr = round(mem.all_time_wins / total * 100, 1)
    lines = [f"MÉMOIRE LONG TERME ({total} trades depuis la création du bot) :"]
    lines.append(f"  Win rate historique : {wr}% | PnL cumulé : {mem.all_time_pnl:+.2f}%")
    lines.append(f"  Meilleur trade : +{mem.best_trade_pnl:.2f}% | Pire trade : {mem.worst_trade_pnl:.2f}%")

    # Règles d'or (les 5 plus validées)
    if mem.golden_rules:
        lines.append("\nRÈGLES D'OR DÉDUITES DE L'EXPÉRIENCE :")
        for r in mem.golden_rules[:5]:
            lines.append(f"  ★ {r['rule']}")

    # Patterns actifs les plus performants
    active = {k: v for k, v in mem.patterns.items() if PatternStats(**v).active}
    if active:
        best = sorted(active.items(),
                      key=lambda x: PatternStats(**x[1]).win_rate
                      if (PatternStats(**x[1]).wins + PatternStats(**x[1]).losses) >= 5 else -1,
                      reverse=True)[:3]
        if best:
            lines.append("\nSETUPS LES PLUS FIABLES :")
            for name, data in best:
                p = PatternStats(**data)
                t = p.wins + p.losses
                if t >= 5:
                    lines.append(f"  ✓ {name} — WR: {p.win_rate}% ({t} trades, gain moy: +{max(0, p.avg_pnl):.2f}%)")

    # Erreurs récurrentes
    if mem.recurring_mistakes:
        lines.append("\nERREURS RÉCURRENTES À NE PLUS COMMETTRE :")
        for m in mem.recurring_mistakes[:3]:
            lines.append(f"  ✗ {m}")

    # Performance par régime
    regime_lines = []
    for regime_name, data in mem.regimes.items():
        r = RegimeStats(**data)
        if r.total >= 5:
            regime_lines.append(f"  {regime_name}: WR {r.win_rate}% ({r.total} trades)")
    if regime_lines:
        lines.append("\nPERFORMANCE PAR RÉGIME DE MARCHÉ :")
        lines.extend(regime_lines)

    return "\n".join(lines)


def get_memory_summary(mem: LongTermMemory) -> dict:
    """Résumé lisible de la mémoire pour le dashboard."""
    total = mem.total_trades_ever
    return {
        "total_trades": total,
        "win_rate": round(mem.all_time_wins / max(1, total) * 100, 1),
        "total_pnl": round(mem.all_time_pnl, 2),
        "golden_rules": len(mem.golden_rules),
        "active_patterns": sum(1 for p in mem.patterns.values() if PatternStats(**p).active),
        "disabled_patterns": sum(1 for p in mem.patterns.values() if not PatternStats(**p).active),
        "sessions": mem.total_sessions,
        "best_trade": mem.best_trade_pnl,
        "worst_trade": mem.worst_trade_pnl,
    }
