"""
orders.py – high-level order management layer.

Sits between the CLI and the raw API client.  Responsibilities:
  - Accept validated inputs
  - Call the appropriate client method
  - Return a structured OrderResult for the CLI to display
  - Log all significant events at appropriate levels
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, Optional

from bot.client import BinanceFuturesClient, BinanceAPIError, BinanceNetworkError
from bot.logging_config import get_logger

logger = get_logger("orders")


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class OrderRequest:
    """Carries validated order parameters before submission."""
    symbol: str
    side: str
    order_type: str
    quantity: Decimal
    price: Optional[Decimal] = None
    stop_price: Optional[Decimal] = None
    time_in_force: str = "GTC"

    def summary(self) -> str:
        parts = [
            f"  Symbol    : {self.symbol}",
            f"  Side      : {self.side}",
            f"  Type      : {self.order_type}",
            f"  Quantity  : {self.quantity}",
        ]
        if self.price:
            parts.append(f"  Price     : {self.price}")
        if self.stop_price:
            parts.append(f"  Stop Price: {self.stop_price}")
        if self.order_type == "LIMIT":
            parts.append(f"  TIF       : {self.time_in_force}")
        return "\n".join(parts)


@dataclass
class OrderResult:
    """Holds the parsed result of an order placement attempt."""
    success: bool
    order_id: Optional[int] = None
    client_order_id: Optional[str] = None
    symbol: Optional[str] = None
    status: Optional[str] = None
    side: Optional[str] = None
    order_type: Optional[str] = None
    orig_qty: Optional[str] = None
    executed_qty: Optional[str] = None
    avg_price: Optional[str] = None
    price: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict)
    error_code: Optional[int] = None
    error_message: Optional[str] = None

    def display(self) -> str:
        """Return a human-readable block suitable for terminal printing."""
        lines = []
        if self.success:
            lines += [
                "┌─────────────────────────────────────┐",
                "│           ORDER PLACED ✓             │",
                "└─────────────────────────────────────┘",
                f"  Order ID      : {self.order_id}",
                f"  Client OID    : {self.client_order_id}",
                f"  Symbol        : {self.symbol}",
                f"  Side          : {self.side}",
                f"  Type          : {self.order_type}",
                f"  Status        : {self.status}",
                f"  Qty Ordered   : {self.orig_qty}",
                f"  Qty Executed  : {self.executed_qty}",
            ]
            if self.avg_price and self.avg_price not in ("0", "0.00000", None):
                lines.append(f"  Avg Fill Price: {self.avg_price}")
            if self.price and self.price not in ("0", "0.00000", None):
                lines.append(f"  Limit Price   : {self.price}")
        else:
            lines += [
                "┌─────────────────────────────────────┐",
                "│            ORDER FAILED ✗            │",
                "└─────────────────────────────────────┘",
                f"  Error Code    : {self.error_code}",
                f"  Error Message : {self.error_message}",
            ]
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Order manager
# ---------------------------------------------------------------------------

class OrderManager:
    """Orchestrates order placement via the API client."""

    def __init__(self, client: BinanceFuturesClient):
        self._client = client

    def place(self, request: OrderRequest) -> OrderResult:
        """
        Submit an order to the exchange and return an OrderResult.

        Never raises – all exceptions are caught and encoded in the result.
        """
        logger.info(
            "Submitting order: %s %s %s qty=%s price=%s stopPrice=%s",
            request.side, request.order_type, request.symbol,
            request.quantity, request.price, request.stop_price,
        )

        try:
            raw = self._client.place_order(
                symbol=request.symbol,
                side=request.side,
                order_type=request.order_type,
                quantity=str(request.quantity),
                price=str(request.price) if request.price else None,
                stop_price=str(request.stop_price) if request.stop_price else None,
                time_in_force=request.time_in_force,
            )
        except BinanceAPIError as exc:
            logger.error(
                "Order rejected by API: code=%s msg=%s", exc.code, exc.message
            )
            return OrderResult(
                success=False,
                error_code=exc.code,
                error_message=exc.message,
            )
        except BinanceNetworkError as exc:
            logger.error("Network error placing order: %s", exc)
            return OrderResult(
                success=False,
                error_code=-1,
                error_message=str(exc),
            )
        except Exception as exc:                         # noqa: BLE001
            logger.exception("Unexpected error placing order: %s", exc)
            return OrderResult(
                success=False,
                error_code=-99,
                error_message=f"Unexpected error: {exc}",
            )

        result = self._parse_order_response(raw)
        logger.info(
            "Order placed OK: orderId=%s status=%s executedQty=%s",
            result.order_id, result.status, result.executed_qty,
        )
        return result

    # ------------------------------------------------------------------

    @staticmethod
    def _parse_order_response(raw: Dict[str, Any]) -> OrderResult:
        return OrderResult(
            success=True,
            order_id=raw.get("orderId"),
            client_order_id=raw.get("clientOrderId"),
            symbol=raw.get("symbol"),
            status=raw.get("status"),
            side=raw.get("side"),
            order_type=raw.get("type"),
            orig_qty=raw.get("origQty"),
            executed_qty=raw.get("executedQty"),
            avg_price=raw.get("avgPrice"),
            price=raw.get("price"),
            raw=raw,
        )
