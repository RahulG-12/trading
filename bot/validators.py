"""
validators.py – input validation for CLI arguments.

All validators raise ValueError with a human-readable message on failure.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Optional

VALID_SIDES = {"BUY", "SELL"}
VALID_ORDER_TYPES = {"MARKET", "LIMIT", "STOP_MARKET"}

# Minimum tick / lot constraints are enforced by the exchange; we do basic
# sanity checks here so the user gets a helpful error before any API call.
MIN_QUANTITY = Decimal("0.000001")
MAX_QUANTITY = Decimal("10000000")
MAX_PRICE = Decimal("10000000")


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------

def validate_symbol(symbol: str) -> str:
    """Return upper-cased symbol or raise ValueError."""
    if not symbol or not symbol.strip():
        raise ValueError("Symbol must not be empty.")
    cleaned = symbol.strip().upper()
    if not cleaned.isalnum():
        raise ValueError(
            f"Symbol '{cleaned}' contains invalid characters. "
            "Expected alphanumeric string, e.g. BTCUSDT."
        )
    return cleaned


def validate_side(side: str) -> str:
    """Return upper-cased side ('BUY' | 'SELL') or raise ValueError."""
    cleaned = side.strip().upper()
    if cleaned not in VALID_SIDES:
        raise ValueError(
            f"Invalid side '{cleaned}'. Must be one of: {', '.join(sorted(VALID_SIDES))}."
        )
    return cleaned


def validate_order_type(order_type: str) -> str:
    """Return upper-cased order type or raise ValueError."""
    cleaned = order_type.strip().upper()
    if cleaned not in VALID_ORDER_TYPES:
        raise ValueError(
            f"Invalid order type '{cleaned}'. "
            f"Must be one of: {', '.join(sorted(VALID_ORDER_TYPES))}."
        )
    return cleaned


def validate_quantity(quantity: str | float) -> Decimal:
    """Parse and validate quantity; return Decimal or raise ValueError."""
    try:
        qty = Decimal(str(quantity))
    except InvalidOperation:
        raise ValueError(f"Quantity '{quantity}' is not a valid number.")
    if qty <= 0:
        raise ValueError(f"Quantity must be positive, got {qty}.")
    if qty < MIN_QUANTITY:
        raise ValueError(f"Quantity {qty} is below the minimum {MIN_QUANTITY}.")
    if qty > MAX_QUANTITY:
        raise ValueError(f"Quantity {qty} exceeds the maximum {MAX_QUANTITY}.")
    return qty


def validate_price(price: str | float | None, *, required: bool = False) -> Optional[Decimal]:
    """
    Parse and validate price.

    Args:
        price:    Raw price value (may be None for MARKET orders).
        required: If True, raise ValueError when price is None/falsy.
    """
    if price is None or str(price).strip() == "":
        if required:
            raise ValueError("Price is required for LIMIT and STOP_MARKET orders.")
        return None
    try:
        p = Decimal(str(price))
    except InvalidOperation:
        raise ValueError(f"Price '{price}' is not a valid number.")
    if p <= 0:
        raise ValueError(f"Price must be positive, got {p}.")
    if p > MAX_PRICE:
        raise ValueError(f"Price {p} exceeds the maximum {MAX_PRICE}.")
    return p


def validate_stop_price(stop_price: str | float | None, *, required: bool = False) -> Optional[Decimal]:
    """Alias of validate_price used for stop-price field for clarity."""
    return validate_price(stop_price, required=required)


def validate_order_inputs(
    *,
    symbol: str,
    side: str,
    order_type: str,
    quantity: str | float,
    price: str | float | None = None,
    stop_price: str | float | None = None,
) -> dict:
    """
    Run all field-level validations and return a cleaned dict ready for the
    API layer.  Raises ValueError with a descriptive message on the first
    validation failure.
    """
    cleaned = {
        "symbol": validate_symbol(symbol),
        "side": validate_side(side),
        "order_type": validate_order_type(order_type),
        "quantity": validate_quantity(quantity),
        "price": None,
        "stop_price": None,
    }

    ot = cleaned["order_type"]

    if ot == "LIMIT":
        cleaned["price"] = validate_price(price, required=True)
    elif ot == "STOP_MARKET":
        cleaned["stop_price"] = validate_stop_price(stop_price, required=True)
    # MARKET → no price needed (ignore any supplied value)

    return cleaned
