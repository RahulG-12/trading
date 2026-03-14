# Binance Futures Testnet Trading Bot

A clean, production-style Python CLI application for placing orders on the
**Binance USDT-M Futures Testnet**.  Supports MARKET, LIMIT, and STOP_MARKET
orders with full input validation, structured logging, and layered error
handling.

---

## Project Structure

```
trading_bot/
├── bot/
│   ├── __init__.py
│   ├── client.py          # Binance REST client (signing, retries, error mapping)
│   ├── orders.py          # OrderRequest / OrderResult dataclasses + OrderManager
│   ├── validators.py      # Field-level input validation helpers
│   └── logging_config.py  # Dual-output logging (file + console)
├── logs/
│   └── trading_bot.log    # Auto-created; sample log included in repo
├── cli.py                 # argparse CLI entry point
├── requirements.txt
└── README.md
```

---

## Setup

### 1. Get Testnet API Credentials

1. Go to [https://testnet.binancefuture.com](https://testnet.binancefuture.com)
2. Log in with your GitHub account
3. Navigate to **API Keys** → **Generate**
4. Copy your **API Key** and **Secret Key**

> The testnet is free and automatically funded with paper USDT.

### 2. Install Dependencies

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Set Credentials

**Option A – Environment variables (recommended)**
```bash
export BINANCE_API_KEY="your_api_key_here"
export BINANCE_API_SECRET="your_api_secret_here"
```

**Option B – CLI flags**
```bash
python cli.py --api-key YOUR_KEY --api-secret YOUR_SECRET ...
```

---

## Running the Bot

### Place a MARKET Order

```bash
# Market BUY 0.001 BTC
python cli.py --symbol BTCUSDT --side BUY --type MARKET --quantity 0.001

# Market SELL 0.01 ETH
python cli.py --symbol ETHUSDT --side SELL --type MARKET --quantity 0.01
```

### Place a LIMIT Order

```bash
# Limit BUY 0.001 BTC at $55,000
python cli.py --symbol BTCUSDT --side BUY --type LIMIT --quantity 0.001 --price 55000

# Limit SELL 0.1 ETH at $3,520.50 (IOC)
python cli.py --symbol ETHUSDT --side SELL --type LIMIT \
              --quantity 0.1 --price 3520.50 --tif IOC
```

### Place a STOP_MARKET Order *(bonus)*

```bash
# Stop-Market SELL trigger at $56,000
python cli.py --symbol BTCUSDT --side SELL --type STOP_MARKET \
              --quantity 0.001 --stop-price 56000
```

### Utility Commands

```bash
# Show account balances and open positions
python cli.py --account

# List all open orders
python cli.py --open-orders

# List open orders for a specific symbol
python cli.py --open-orders --symbol BTCUSDT

# Print Binance server time
python cli.py --server-time

# Print raw JSON response alongside formatted output
python cli.py --symbol BTCUSDT --side BUY --type MARKET --quantity 0.001 --raw
```

---

## Example Terminal Output

```
── Order Request ──
  Symbol    : BTCUSDT
  Side      : BUY
  Type      : MARKET
  Quantity  : 0.001

  Confirm order? [y/N]: y

  Placing order…

┌─────────────────────────────────────┐
│           ORDER PLACED ✓             │
└─────────────────────────────────────┘
  Order ID      : 3280662035
  Client OID    : x-Cb7ytekJ6c1c1d0e2f3a4b
  Symbol        : BTCUSDT
  Side          : BUY
  Type          : MARKET
  Status        : FILLED
  Qty Ordered   : 0.001
  Qty Executed  : 0.001
  Avg Fill Price: 57821.40000

  Logs written to: /path/to/logs/trading_bot.log
```

---

## Logging

All logs are written to `logs/trading_bot.log` using a rotating file handler
(5 MB × 3 backups).  The console only shows `WARNING` and above to keep the
terminal clean.

Log levels used:
| Level   | What's logged |
|---------|---------------|
| DEBUG   | Full HTTP request params, raw response bodies |
| INFO    | Order submission, API call success, result summary |
| WARNING | Validation failures, API error responses |
| ERROR   | Network failures, unexpected exceptions |

To change the console log level:
```bash
python cli.py --log-level DEBUG ...
```

---

## Assumptions

1. **Testnet only** — `BASE_URL` is hardcoded to `https://testnet.binancefuture.com`.
   Swap the constant in `bot/client.py` to use mainnet (add appropriate safeguards).
2. **Hedge mode OFF** — orders use `positionSide=BOTH` (default one-way mode).
   Adjust `client.py` if your account uses hedge mode.
3. **No position-size pre-check** — the bot does not pre-validate against your
   margin balance; the exchange will reject the order if margin is insufficient.
4. **Quantity precision** — minimum lot size / precision is enforced by the
   exchange, not pre-validated locally.  Use `--open-orders` or check testnet UI
   if an order is unexpectedly rejected.
5. **Python 3.10+** recommended; tested on 3.11.

---

## Architecture Overview

```
cli.py  (argparse, UX, confirmation prompt)
  │
  ├─ bot/validators.py   (pure functions; raise ValueError on bad input)
  │
  ├─ bot/orders.py       (OrderRequest / OrderResult; never raises – wraps exceptions)
  │        │
  │        └─ bot/client.py   (HTTP signing, retries, typed exception hierarchy)
  │
  └─ bot/logging_config.py    (singleton setup, child logger factory)
```

---

## Dependencies

| Package    | Purpose |
|------------|---------|
| `requests` | HTTP client with session + retry support |
| `urllib3`  | Retry policy for the `requests` adapter |

No third-party Binance SDK is used — all API interaction is via signed REST
calls, making the auth flow transparent and easy to audit.
