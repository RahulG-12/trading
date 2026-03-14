"""
client.py – low-level Binance Futures Testnet REST client.

Responsibilities:
  - HMAC-SHA256 request signing
  - Timestamping
  - HTTP I/O with retries
  - Raw response / error logging
  - Raising typed exceptions for upstream handling
"""

from __future__ import annotations

import hashlib
import hmac
import time
from typing import Any, Dict, Optional
from urllib.parse import urlencode

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from bot.logging_config import get_logger

logger = get_logger("client")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

BASE_URL = "https://testnet.binancefuture.com"
RECV_WINDOW = 5000          # ms tolerance for clock drift
_DEFAULT_TIMEOUT = 10       # seconds
_RETRY_TOTAL = 3
_RETRY_BACKOFF = 0.5


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class BinanceAPIError(Exception):
    """Raised when the Binance REST API returns a non-200 / error payload."""

    def __init__(self, code: int, message: str):
        self.code = code
        self.message = message
        super().__init__(f"Binance API error {code}: {message}")


class BinanceNetworkError(Exception):
    """Raised on connection / timeout failures."""


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------

class BinanceFuturesClient:
    """
    Thin wrapper around the Binance USDT-M Futures Testnet REST API.

    Usage::
        client = BinanceFuturesClient(api_key="...", api_secret="...")
        resp = client.place_order(symbol="BTCUSDT", side="BUY",
                                  order_type="MARKET", quantity="0.001")
    """

    def __init__(
        self,
        api_key: str,
        api_secret: str,
        base_url: str = BASE_URL,
        timeout: int = _DEFAULT_TIMEOUT,
    ):
        if not api_key or not api_secret:
            raise ValueError("api_key and api_secret must not be empty.")
        self._api_key = api_key
        self._api_secret = api_secret
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._session = self._build_session()

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _build_session(self) -> requests.Session:
        """Return a session with retry logic and auth headers pre-loaded."""
        session = requests.Session()
        session.headers.update({"X-MBX-APIKEY": self._api_key})
        retry = Retry(
            total=_RETRY_TOTAL,
            backoff_factor=_RETRY_BACKOFF,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET", "POST", "DELETE"],
        )
        adapter = HTTPAdapter(max_retries=retry)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        return session

    def _sign(self, params: Dict[str, Any]) -> str:
        """Return HMAC-SHA256 hex signature for the given parameter dict."""
        query_string = urlencode(params)
        return hmac.new(
            self._api_secret.encode("utf-8"),
            query_string.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def _get_timestamp(self) -> int:
        return int(time.time() * 1000)

    # ------------------------------------------------------------------
    # Core request dispatcher
    # ------------------------------------------------------------------

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        signed: bool = True,
    ) -> Dict[str, Any]:
        """
        Dispatch an HTTP request to the Binance REST endpoint.

        Args:
            method:  "GET" | "POST" | "DELETE"
            path:    Endpoint path, e.g. "/fapi/v1/order"
            params:  Query / body parameters.
            signed:  Whether to add timestamp + signature.

        Returns:
            Parsed JSON response dict.

        Raises:
            BinanceAPIError:    Non-200 or error JSON body.
            BinanceNetworkError: Connection / timeout failure.
        """
        url = f"{self._base_url}{path}"
        params = dict(params or {})

        if signed:
            params["timestamp"] = self._get_timestamp()
            params["recvWindow"] = RECV_WINDOW
            params["signature"] = self._sign(params)

        log_params = {k: v for k, v in params.items() if k != "signature"}
        logger.debug("→ %s %s  params=%s", method, path, log_params)

        try:
            if method == "GET":
                resp = self._session.get(url, params=params, timeout=self._timeout)
            elif method == "POST":
                resp = self._session.post(url, params=params, timeout=self._timeout)
            elif method == "DELETE":
                resp = self._session.delete(url, params=params, timeout=self._timeout)
            else:
                raise ValueError(f"Unsupported HTTP method: {method}")
        except requests.exceptions.Timeout as exc:
            logger.error("Request timed out: %s %s", method, url)
            raise BinanceNetworkError(f"Request timed out after {self._timeout}s") from exc
        except requests.exceptions.ConnectionError as exc:
            logger.error("Connection error: %s %s | %s", method, url, exc)
            raise BinanceNetworkError(f"Connection failed: {exc}") from exc
        except requests.exceptions.RequestException as exc:
            logger.error("Unexpected request error: %s", exc)
            raise BinanceNetworkError(f"Request error: {exc}") from exc

        logger.debug("← HTTP %s  body=%s", resp.status_code, resp.text[:500])

        try:
            data = resp.json()
        except ValueError:
            logger.error("Non-JSON response (HTTP %s): %s", resp.status_code, resp.text[:300])
            raise BinanceAPIError(-1, f"Non-JSON response (HTTP {resp.status_code})")

        if not resp.ok or (isinstance(data, dict) and "code" in data and data["code"] != 200):
            code = data.get("code", resp.status_code)
            message = data.get("msg", resp.text)
            logger.error("API error response: code=%s msg=%s", code, message)
            raise BinanceAPIError(code=code, message=message)

        logger.info("API call OK: %s %s → status=%s", method, path, resp.status_code)
        return data

    # ------------------------------------------------------------------
    # Public API methods
    # ------------------------------------------------------------------

    def get_server_time(self) -> int:
        """Return Binance server time in milliseconds."""
        resp = self._request("GET", "/fapi/v1/time", signed=False)
        return resp["serverTime"]

    def get_exchange_info(self) -> Dict[str, Any]:
        """Return exchange info (symbol list, filters, etc.)."""
        return self._request("GET", "/fapi/v1/exchangeInfo", signed=False)

    def get_account(self) -> Dict[str, Any]:
        """Return futures account details (balance, positions, etc.)."""
        return self._request("GET", "/fapi/v2/account")

    def place_order(
        self,
        symbol: str,
        side: str,
        order_type: str,
        quantity: str,
        price: Optional[str] = None,
        stop_price: Optional[str] = None,
        time_in_force: str = "GTC",
    ) -> Dict[str, Any]:
        """
        Place a new futures order.

        Args:
            symbol:        e.g. "BTCUSDT"
            side:          "BUY" or "SELL"
            order_type:    "MARKET", "LIMIT", or "STOP_MARKET"
            quantity:      Order quantity as string
            price:         Limit price (required for LIMIT)
            stop_price:    Stop trigger price (required for STOP_MARKET)
            time_in_force: "GTC" | "IOC" | "FOK"  (LIMIT only)

        Returns:
            Raw order response dict from Binance.
        """
        params: Dict[str, Any] = {
            "symbol": symbol,
            "side": side,
            "type": order_type,
            "quantity": quantity,
        }

        if order_type == "LIMIT":
            if not price:
                raise ValueError("price is required for LIMIT orders.")
            params["price"] = price
            params["timeInForce"] = time_in_force

        elif order_type == "STOP_MARKET":
            if not stop_price:
                raise ValueError("stopPrice is required for STOP_MARKET orders.")
            params["stopPrice"] = stop_price

        logger.info(
            "Placing order: symbol=%s side=%s type=%s qty=%s price=%s stopPrice=%s",
            symbol, side, order_type, quantity, price, stop_price,
        )

        return self._request("POST", "/fapi/v1/order", params=params)

    def cancel_order(self, symbol: str, order_id: int) -> Dict[str, Any]:
        """Cancel an open order by ID."""
        return self._request(
            "DELETE", "/fapi/v1/order",
            params={"symbol": symbol, "orderId": order_id},
        )

    def get_open_orders(self, symbol: Optional[str] = None) -> list:
        """Return open orders, optionally filtered by symbol."""
        params = {}
        if symbol:
            params["symbol"] = symbol
        return self._request("GET", "/fapi/v1/openOrders", params=params)

    def get_order(self, symbol: str, order_id: int) -> Dict[str, Any]:
        """Retrieve a specific order by ID."""
        return self._request(
            "GET", "/fapi/v1/order",
            params={"symbol": symbol, "orderId": order_id},
        )
