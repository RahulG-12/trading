#!/usr/bin/env python3
"""
cli.py – Command-line interface for the Binance Futures Testnet trading bot.

Usage examples:
    # Market buy
    python cli.py --symbol BTCUSDT --side BUY --type MARKET --quantity 0.001

    # Limit sell
    python cli.py --symbol ETHUSDT --side SELL --type LIMIT --quantity 0.1 --price 3500

    # Stop-market (bonus order type)
    python cli.py --symbol BTCUSDT --side SELL --type STOP_MARKET --quantity 0.001 --stop-price 58000

    # Check account balance
    python cli.py --account

    # List open orders
    python cli.py --open-orders --symbol BTCUSDT

Environment variables (alternative to flags):
    BINANCE_API_KEY
    BINANCE_API_SECRET
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import textwrap
from decimal import Decimal

from bot.client import BinanceFuturesClient, BinanceAPIError, BinanceNetworkError
from bot.logging_config import setup_logging, get_logger, LOG_FILE
from bot.orders import OrderManager, OrderRequest
from bot.validators import validate_order_inputs

# Initialise logging before anything else
setup_logging()
logger = get_logger("cli")

# ---------------------------------------------------------------------------
# ANSI colour helpers (degrade gracefully on Windows)
# ---------------------------------------------------------------------------

_USE_COLOUR = sys.stdout.isatty() and os.name != "nt"

def _c(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _USE_COLOUR else text

def green(t: str) -> str:   return _c(t, "32")
def red(t: str) -> str:     return _c(t, "31")
def yellow(t: str) -> str:  return _c(t, "33")
def cyan(t: str) -> str:    return _c(t, "36")
def bold(t: str) -> str:    return _c(t, "1")


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trading_bot",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=bold("Binance Futures Testnet Trading Bot"),
        epilog=textwrap.dedent(
            """\
            Examples:
              Market BUY:
                python cli.py --symbol BTCUSDT --side BUY --type MARKET --quantity 0.001

              Limit SELL:
                python cli.py --symbol ETHUSDT --side SELL --type LIMIT \\
                              --quantity 0.1 --price 3500

              Stop-Market SELL (bonus):
                python cli.py --symbol BTCUSDT --side SELL --type STOP_MARKET \\
                              --quantity 0.001 --stop-price 58000

              Account balance:
                python cli.py --account

              Open orders:
                python cli.py --open-orders --symbol BTCUSDT
            """
        ),
    )

    # --- Credentials ---
    creds = parser.add_argument_group("API credentials")
    creds.add_argument(
        "--api-key",
        default=os.environ.get("BINANCE_API_KEY", ""),
        metavar="KEY",
        help="Binance API key (or set BINANCE_API_KEY env var)",
    )
    creds.add_argument(
        "--api-secret",
        default=os.environ.get("BINANCE_API_SECRET", ""),
        metavar="SECRET",
        help="Binance API secret (or set BINANCE_API_SECRET env var)",
    )

    # --- Order parameters ---
    order = parser.add_argument_group("Order parameters")
    order.add_argument("--symbol",    metavar="SYM",  help="Trading pair, e.g. BTCUSDT")
    order.add_argument("--side",      metavar="SIDE", help="BUY or SELL")
    order.add_argument("--type",      metavar="TYPE", dest="order_type",
                       help="MARKET | LIMIT | STOP_MARKET")
    order.add_argument("--quantity",  metavar="QTY",  type=str, help="Order quantity")
    order.add_argument("--price",     metavar="PX",   type=str, help="Limit price (LIMIT only)")
    order.add_argument("--stop-price", metavar="SPX", dest="stop_price", type=str,
                       help="Stop trigger price (STOP_MARKET only)")
    order.add_argument("--tif",       metavar="TIF",  default="GTC",
                       choices=["GTC", "IOC", "FOK"],
                       help="Time-in-force for LIMIT orders (default: GTC)")

    # --- Utility actions ---
    util = parser.add_argument_group("Utility actions (no order placed)")
    util.add_argument("--account",     action="store_true",
                      help="Display account balance summary")
    util.add_argument("--open-orders", action="store_true",
                      help="List open orders (use with --symbol to filter)")
    util.add_argument("--server-time", action="store_true",
                      help="Print Binance server time and exit")

    # --- Misc ---
    parser.add_argument("--raw",   action="store_true",
                        help="Also print raw JSON API response")
    parser.add_argument("--log-level", default="INFO",
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
                        help="Console log level (default: INFO)")

    return parser


# ---------------------------------------------------------------------------
# Utility handlers
# ---------------------------------------------------------------------------

def cmd_server_time(client: BinanceFuturesClient) -> None:
    ts = client.get_server_time()
    print(f"  Binance server time: {ts} ms")
    import datetime
    dt = datetime.datetime.utcfromtimestamp(ts / 1000)
    print(f"  UTC: {dt.strftime('%Y-%m-%d %H:%M:%S')}")


def cmd_account(client: BinanceFuturesClient) -> None:
    data = client.get_account()
    assets = [a for a in data.get("assets", []) if float(a.get("walletBalance", 0)) > 0]
    positions = [p for p in data.get("positions", []) if float(p.get("positionAmt", 0)) != 0]

    print(bold("\n── Account Balances ──"))
    if assets:
        for a in assets:
            print(
                f"  {a['asset']:<8} wallet={a['walletBalance']:<16} "
                f"unrealizedPnL={a.get('unrealizedProfit','?')}"
            )
    else:
        print("  No non-zero asset balances found.")

    print(bold("\n── Open Positions ──"))
    if positions:
        for p in positions:
            print(
                f"  {p['symbol']:<12} side={p['positionSide']:<5} "
                f"amt={p['positionAmt']:<12} entryPrice={p['entryPrice']}"
            )
    else:
        print("  No open positions.")


def cmd_open_orders(client: BinanceFuturesClient, symbol: str | None) -> None:
    orders = client.get_open_orders(symbol=symbol)
    print(bold(f"\n── Open Orders {('for ' + symbol) if symbol else '(all)'} ──"))
    if not orders:
        print("  No open orders.")
        return
    for o in orders:
        print(
            f"  ID={o['orderId']}  {o['symbol']}  {o['side']} {o['type']}  "
            f"qty={o['origQty']}  price={o['price']}  status={o['status']}"
        )


# ---------------------------------------------------------------------------
# Main order flow
# ---------------------------------------------------------------------------

def cmd_place_order(args: argparse.Namespace, client: BinanceFuturesClient) -> int:
    """Validate inputs, display summary, place order, display result. Returns exit code."""

    # --- Validate all inputs at once ---
    print(bold("\n── Order Request ──"))
    try:
        cleaned = validate_order_inputs(
            symbol=args.symbol or "",
            side=args.side or "",
            order_type=args.order_type or "",
            quantity=args.quantity or "",
            price=args.price,
            stop_price=args.stop_price,
        )
    except ValueError as exc:
        print(red(f"  ✗ Validation error: {exc}"))
        logger.warning("Validation failed: %s", exc)
        return 1

    # --- Build and display request ---
    request = OrderRequest(
        symbol=cleaned["symbol"],
        side=cleaned["side"],
        order_type=cleaned["order_type"],
        quantity=cleaned["quantity"],
        price=cleaned["price"],
        stop_price=cleaned["stop_price"],
        time_in_force=args.tif,
    )
    print(request.summary())

    # --- Confirmation prompt ---
    print()
    try:
        answer = input(yellow("  Confirm order? [y/N]: ")).strip().lower()
    except (EOFError, KeyboardInterrupt):
        print("\n  Aborted.")
        return 0

    if answer not in ("y", "yes"):
        print("  Order cancelled.")
        logger.info("Order cancelled by user.")
        return 0

    # --- Place order ---
    manager = OrderManager(client)
    print(cyan("\n  Placing order…"))
    result = manager.place(request)

    # --- Display result ---
    print()
    print(green(result.display()) if result.success else red(result.display()))

    if args.raw and result.raw:
        print(bold("\n── Raw API Response ──"))
        print(json.dumps(result.raw, indent=2))

    print(f"\n  Logs written to: {LOG_FILE}")
    return 0 if result.success else 1


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    # Re-initialise with user-chosen log level
    setup_logging(args.log_level)

    logger.info("CLI invoked: %s", " ".join(sys.argv[1:]))

    # --- Credentials check ---
    if not args.api_key or not args.api_secret:
        print(red(
            "✗  API credentials not found.\n"
            "   Set --api-key / --api-secret flags  OR  export:\n"
            "     BINANCE_API_KEY=<your_key>\n"
            "     BINANCE_API_SECRET=<your_secret>"
        ))
        return 1

    # --- Build client ---
    try:
        client = BinanceFuturesClient(
            api_key=args.api_key,
            api_secret=args.api_secret,
        )
    except Exception as exc:       # noqa: BLE001
        print(red(f"✗  Failed to initialise client: {exc}"))
        return 1

    # --- Dispatch utility commands ---
    if args.server_time:
        cmd_server_time(client)
        return 0

    if args.account:
        try:
            cmd_account(client)
        except (BinanceAPIError, BinanceNetworkError) as exc:
            print(red(f"✗  {exc}"))
            return 1
        return 0

    if args.open_orders:
        try:
            cmd_open_orders(client, symbol=args.symbol)
        except (BinanceAPIError, BinanceNetworkError) as exc:
            print(red(f"✗  {exc}"))
            return 1
        return 0

    # --- Dispatch order placement ---
    # Require order-specific flags
    missing = [
        flag for flag, val in [
            ("--symbol", args.symbol),
            ("--side", args.side),
            ("--type / --order-type", args.order_type),
            ("--quantity", args.quantity),
        ]
        if not val
    ]
    if missing:
        print(red(f"✗  Missing required argument(s): {', '.join(missing)}"))
        print("   Run with --help for usage details.")
        return 1

    return cmd_place_order(args, client)


if __name__ == "__main__":
    sys.exit(main())
