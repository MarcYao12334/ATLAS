# ATLAS — Algorithmic Trading & Learning Autonomous System

Bot de trading IA autonome propulsé par **Claude (Anthropic)** + **Binance** via ccxt.

## Structure du projet

```
atlas_bot/
├── main.py                  # Boucle principale
├── config.py                # Configuration centralisée
├── requirements.txt
├── .env.example             # → Copier en .env et remplir
├── Dockerfile
├── docker-compose.yml
└── modules/
    ├── indicators.py        # RSI, MACD, EMA, Bollinger, ATR
    ├── atlas_core.py        # Cerveau IA (prompt ATLAS + Claude API)
    ├── trade_executor.py    # Ordres Binance via ccxt
    ├── risk_manager.py      # Gestion du risque (2% rule, drawdown)
    ├── learning_module.py   # Apprentissage depuis l'historique
    ├── database.py          # SQLite (trades + état bot)
    └── notifier.py          # Alertes Telegram
```

## Installation rapide

```bash
# 1. Cloner et installer les dépendances
git clone <repo>
cd atlas_bot
pip install -r requirements.txt

# 2. Configurer l'environnement
cp .env.example .env
# Editer .env avec tes clés API

# 3. Lancer en paper trading (recommandé d'abord)
python main.py
```

## Démarrage avec Docker

```bash
cp .env.example .env
# Editer .env

docker-compose up -d
docker-compose logs -f atlas
```

## Configuration clé (.env)

| Variable | Défaut | Description |
|---|---|---|
| `BINANCE_API_KEY` | — | Clé API Binance |
| `BINANCE_SECRET` | — | Secret Binance |
| `PAPER_TRADING` | `true` | Testnet = true, Live = false |
| `ANTHROPIC_API_KEY` | — | Clé API Claude |
| `ASSET` | `BTC/USDT` | Paire à trader |
| `TIMEFRAME` | `1h` | Timeframe d'analyse |
| `RISK_PCT` | `0.02` | 2% du capital par trade |
| `SCORE_MIN_ENTRY` | `70` | Score minimum pour entrer |

## Règles de sécurité intégrées

- ✅ **2% risk max** par trade (calculé automatiquement)
- ✅ **Stop-loss obligatoire** à chaque entrée
- ✅ **Pause 2h** après 3 pertes consécutives
- ✅ **Arrêt journalier** si perte > 5%
- ✅ **Emergency stop** si drawdown > 15%
- ✅ **Paper trading** activé par défaut

## ⚠️ Avertissement

Ce bot est un outil éducatif. Toujours tester en paper trading
avant tout engagement de capital réel. Les performances passées
ne garantissent pas les performances futures.
