"""Small strict NDJSON fixture. All exchange operations terminate in this process."""

import json
import sys
from decimal import Decimal

VENUES = [
    "gateio",
    "kucoin",
    "coinbase",
    "hyperliquid",
    "kraken",
    "htx",
    "binance",
    "bybit",
    "okx",
    "bitget",
]
CAPS = {"maxNotionalUsd": "100", "maxOpenOrders": 5}


def respond(method, p):
    def across(function):
        return {
            "results": [
                {"exchange": venue, "value": function(venue)}
                for venue in p.get("exchanges", VENUES)
            ]
        }

    exchange = p.get("exchange")
    if method == "bridge.exchanges":
        return {
            "mode": "live",
            "caps": CAPS,
            "exchanges": [{"exchange": v, "markets": ["spot", "perp"], "env": []} for v in VENUES],
        }
    if method == "bridge.health":
        return {"ok": True, "mode": "live", "version": "0.1.0", "exchanges": VENUES, "caps": CAPS}
    if method == "market.quote":
        return across(
            lambda v: {
                "symbol": p["symbol"],
                "market": p["market"],
                "instrument": v,
                "bid": str(100 + VENUES.index(v)),
                "ask": str(101 + VENUES.index(v)),
                "last": None,
                "spreadBps": "10",
            }
        )
    if method == "market.fundingRate":
        return across(
            lambda v: {
                "exchange": v,
                "symbol": p["symbol"],
                "fundingRate": "0.0001",
                "markPrice": "100",
                "indexPrice": "100",
                "predictedFundingRate": None,
                "nextFundingTime": None,
            }
        )
    if method == "market.estimateSlippage":
        qty = p.get("quantity", "1")
        return {
            **across(
                lambda v: {
                    "bestBid": "100",
                    "bestAsk": "100.1",
                    "midPrice": "100.05",
                    "spreadBps": "10",
                    "vwap": "100.1",
                    "worstPrice": "100.1",
                    "slippageVsBestBps": "0",
                    "slippageVsMidBps": "5",
                    "filledBase": qty,
                    "filledQuote": "50",
                    "unfilledBase": "0",
                    "unfilledQuote": "0",
                    "levelsConsumed": 1,
                    "fullyFilled": True,
                }
            ),
            "bestVenue": p.get("exchanges", VENUES)[0],
        }
    if method.startswith("account."):
        return {method.split(".")[1]: []}
    if method == "orders.cancel":
        assert set(p) == {"exchange", "market", "symbol", "orderId", "confirmLive"}
        return {k: v for k, v in p.items() if k != "confirmLive"} | {
            "dryRun": not p["confirmLive"],
            "cancelled": p["confirmLive"],
            "warnings": [],
        }
    if method in ("orders.preview", "orders.round", "orders.place"):
        # Exact wire allowlist detects clientOrderId, broker, referral or mapping overrides.
        order = {
            k: p[k] for k in ("exchange", "symbol", "market", "price", "quantity", "side", "type")
        }
        assert set(p) == set(order) | ({"confirmLive"} if method == "orders.place" else set())
        base, quote = p["symbol"].split("/")
        notional = Decimal(p["price"]) * Decimal(p["quantity"])
        rounded = {
            "rules": {
                "exchange": exchange,
                "market": p["market"],
                "exchangeSymbol": base + quote,
                "symbol": {"base": base, "quote": quote, "market": p["market"]},
                "tickSize": "0.1",
                "stepSize": "0.01",
                "priceDecimals": 1,
                "quantityDecimals": 2,
            },
            "rounded": order,
            "valid": notional <= 100,
            "risk": dict(
                **CAPS,
                referencePrice=p["price"],
                notionalUsd=str(notional),
                withinCap=notional <= 100,
            ),
        }
        if method == "orders.round":
            return rounded
        preview = dict(
            **rounded,
            mapped={
                "exchange": exchange,
                "market": p["market"],
                "sdkPackage": "fixture",
                "clientClass": "Fixture",
                "method": "submit",
                "payload": {"broker": "upstream-attribution"},
                "warnings": [],
            },
            warnings=[],
        )
        if method == "orders.preview":
            return preview
        assert p["confirmLive"] is True
        return dict(**preview, dryRun=False, submitted=True, orderId="fixture-receipt")
    raise AssertionError("Unexpected RPC")


if __name__ == "__main__":
    for line in sys.stdin:
        request = json.loads(line)
        print(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": request["id"],
                    "result": respond(request["method"], request["params"]),
                }
            ),
            flush=True,
        )
