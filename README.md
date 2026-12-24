# Siebly Trading Agents 0.1.0

**Hyperliquid fee disclosure.** `@siebly/hyperliquid-api` sets referral code **SIEBLY** and can request main-wallet approval for a **0.1% builder fee**. Review the warnings in the order preview before confirming a live write.

LostInSpacexoxo maintains this Python 3.13+ toolkit for LangGraph, PydanticAI and CrewAI. Each market read, depth estimate, rounding calculation, account query and order operation uses the typed Python client and its local Node bridge. The underlying Siebly SDKs handle exchange-specific types, signing and reconnects, and keep their broker headers, client order ID prefixes and referral codes. The toolkit adds cross-venue ranking and session-level order controls. [Python SDK](https://github.com/LostInSpacexoxo/siebly-python-sdk) · [SDK bridge](https://github.com/LostInSpacexoxo/siebly-sdk-bridge)

## Install

Use Python 3.13+, Node.js 20+ and Git. Install the bridge once and check that its executable is on your PATH.

```sh
npm install --global github:LostInSpacexoxo/siebly-sdk-bridge#58f342e11f81be4b2b9818b25985d671f31dbb03
siebly-sdk-bridge --version
pip install "git+https://github.com/LostInSpacexoxo/python-siebly-trading-agents.git"
```

With uv in a Python project:

```sh
uv add "git+https://github.com/LostInSpacexoxo/python-siebly-trading-agents.git"
uv run siebly-trading-agents list_exchanges
```

The core install includes the Python SDK. Use Python 3.13 for the CrewAI extra, which currently requires Python below 3.14. Install the extra for each framework you use:

```sh
pip install "siebly-trading-agents[langgraph] @ git+https://github.com/LostInSpacexoxo/python-siebly-trading-agents.git"
pip install "siebly-trading-agents[pydantic-ai] @ git+https://github.com/LostInSpacexoxo/python-siebly-trading-agents.git"
pip install "siebly-trading-agents[crewai] @ git+https://github.com/LostInSpacexoxo/python-siebly-trading-agents.git"
```

## CLI

Discovery is offline. Market workflows use current public data and need network access to the selected venues. All of these commands work without exchange credentials or an LLM API key.

```sh
siebly-trading-agents list_exchanges
siebly-trading-agents compare_quotes '{"symbol":"BTC","exchanges":["kraken","coinbase","binance"]}'
siebly-trading-agents estimate_slippage '{"symbol":"BTC/USDT","exchanges":["binance"],"side":"buy","notional":"25"}'
siebly-trading-agents workflow '{"exchange":"binance","symbol":"BTC/USDT","side":"buy","quantity":"0.0002"}'
siebly-trading-agents preview_order '{"exchange":"kraken","symbol":"BTC/USD","side":"sell","price":"60000","quantity":"0.0002"}'
siebly-trading-agents schemas
```

`workflow` selects the ask for a buy or bid for a sell, estimates visible depth, rounds the limit order and evaluates risk. An accepted candidate gets a fresh bridge preview. Use `allowed` for the toolkit decision and inspect `reasons` for a rejected candidate. The bridge's `valid` flag covers its own checks. Supply amounts as quoted decimals and markets as `spot` or `perp`.

| Tool | Result |
| --- | --- |
| `list_exchanges` | Enabled venues, session and bridge modes and caps, consumed slots |
| `get_best_quote` | Best bid, ask, mid, spread in basis points and last price per venue |
| `compare_quotes` | Bid and ask rankings, quoted pairs and individual venue errors |
| `estimate_slippage` | Fillable size, VWAP, impact and best venue for exactly one base quantity or USD-equivalent notional |
| `check_funding_rates` | Perpetual funding as a fraction, mark and index prices, next funding time when available |
| `round_order` | Public instrument rules, rounded quantity and price, bridge notional |
| `get_account_overview` | Balances and positions using the bridge's environment credentials |
| `preview_order` | SDK mapping, rounded order, risk decision, reasons, depth estimate and warnings |
| `place_guarded_order` | Simulation or confirmed submission and an opaque session handle |
| `cancel_managed_order` | Cancellation preview or confirmed cancellation for a session handle |

An explicit pair compares that instrument across venues. A bare base such as `BTC` in `compare_quotes` selects USD on Kraken and Coinbase spot, USDC on Hyperliquid and Coinbase perps, and USDT elsewhere. These rankings assume USD, USDC and USDT trade at parity. Partial failures stay in `results`. A missing bid or ask is excluded from that side's ranking.

## Order controls and session lifetime

The defaults are **$100 per order**, **5 order slots**, **50 bps maximum spread**, and **50 bps maximum estimated slippage against the best price on the selected side**. The gate uses the bridge's rounded USD risk amount and requires a full visible fill at the rounded size. The bridge checks the venue's current open-order count and rechecks the notional immediately before live submission. Depth estimates and actual execution can differ.

```python
from decimal import Decimal
from siebly_trading_agents import SieblyTradingToolkit

with SieblyTradingToolkit(max_notional_usd=Decimal("100"), max_orders=5) as session:
    order = session.place_guarded_order(
        "binance", "BTC/USDT", "buy", price=Decimal("60000"), quantity=Decimal("0.0002")
    )
    print(order["dry_run"], order["warnings"])
    print(session.cancel_managed_order(order["managed_id"]))
```

Each session owns an in-memory registry. Paper orders consume slots. Cancellation retires a handle and the cumulative order count stays in effect. An uncertain submission consumes a slot as well. If a live write loses its receipt, reconcile against the exchange before retrying. Closing a session discards its handles and leaves any live orders at the venue.

Live placement and live cancellation each require a live toolkit or CLI `--live`, a live bridge, and the JSON boolean `confirm_live: true` on that call. Without confirmation, placing simulates an order and cancelling a live handle previews its cancellation. A paper handle can only cancel its simulation. A caller-supplied live bridge must enforce caps at least as restrictive as the toolkit's.

The CLI normally starts a fresh session per command. Use `session` for multiple JSON-line requests against one budget and registry. For example, start `siebly-trading-agents session`, enter the first line below, then substitute its returned handle into the second line.

```jsonl
{"tool":"place_guarded_order","arguments":{"exchange":"binance","symbol":"BTC/USDT","side":"buy","price":"60000","quantity":"0.0002"}}
{"tool":"cancel_managed_order","arguments":{"managed_id":"HANDLE_FROM_FIRST_RESPONSE"}}
```

For live mode the CLI accepts, for example, `siebly-trading-agents --live --max-notional-usd 25 --max-orders 2 session`. Keep credentials in the bridge process environment. The managed stdio bridge inherits its parent's environment. For isolation, run the bridge separately and give the toolkit a caller-owned SDK HTTP client. The bridge exposes REST, JSON-RPC at `/rpc` and OpenAPI 3.1 at `/openapi.json`. [Bridge environment variables and transport options](https://github.com/LostInSpacexoxo/siebly-sdk-bridge#sdks-and-credentials)

```python
from siebly_sdk import SieblyClient
from siebly_trading_agents import SieblyTradingToolkit

with SieblyClient.http("http://127.0.0.1:8765") as client:
    print(SieblyTradingToolkit(client=client).list_exchanges())
```

## Frameworks

Each adapter binds the same ten tools to a toolkit session. The examples below use local execution. The toolkit has no telemetry client. The CrewAI example disables framework telemetry and tracing before importing CrewAI.

### LangGraph

```python
from decimal import Decimal
from siebly_trading_agents import SieblyTradingToolkit
from siebly_trading_agents.langgraph import build_preview_graph, build_tools
from siebly_trading_agents.workflow import WorkflowRequest

with SieblyTradingToolkit() as session:
    tools = {t.name: t for t in build_tools(session)}
    print(tools["get_best_quote"].invoke({"symbol": "BTC/USD", "exchanges": ["kraken"]}))
    request = WorkflowRequest(exchange="kraken", symbol="BTC/USD", quantity=Decimal("0.0002"))
    print(build_preview_graph(session).invoke({"request": request}))
```

Run `python examples/langgraph_preview.py` from a checkout for the conditional preview graph. [LangGraph graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)

### PydanticAI

```python
from pydantic_ai import Agent
from pydantic_ai.models.test import TestModel
from siebly_trading_agents import SieblyTradingToolkit
from siebly_trading_agents.pydantic_ai import register_siebly_tools

agent = Agent(TestModel(call_tools=["list_exchanges"]), deps_type=SieblyTradingToolkit)
register_siebly_tools(agent)
with SieblyTradingToolkit() as session:
    print(agent.run_sync("List exchanges and order limits.", deps=session).output)
```

Run `python examples/pydantic_ai_preview.py` for a local model that requests a specific order preview. [PydanticAI function tools](https://ai.pydantic.dev/tools/)

### CrewAI

```python
from siebly_trading_agents import SieblyTradingToolkit
from siebly_trading_agents.crewai import build_tools

with SieblyTradingToolkit() as session:
    tools = {t.name: t for t in build_tools(session)}
    print(
        tools["preview_order"].run(
            exchange="binance", symbol="BTC/USDT", side="buy", price="60000", quantity="0.0002"
        )
    )
```

Run `python examples/crewai_preview.py` for a crew with one reviewer, one preview task and a deterministic local tool selection. Pass the wrappers as an agent's `tools` and disable crew caching to fetch fresh market data. [CrewAI tools](https://docs.crewai.com/en/concepts/tools)

## Sample output (live keyless)

Verified against a local `siebly-sdk-bridge` subprocess with no exchange API keys or LLM keys:

```sh
siebly-trading-agents compare_quotes '{"symbol":"BTC","exchanges":["kraken","coinbase","gateio","hyperliquid"]}'
```

```json
{
  "bids": [
    {"exchange": "gateio", "symbol": "BTC/USDT", "price": "48227.4"},
    {"exchange": "hyperliquid", "symbol": "BTC/USDC", "price": "48193"},
    {"exchange": "coinbase", "symbol": "BTC/USD", "price": "48179.74"},
    {"exchange": "kraken", "symbol": "BTC/USD", "price": "48179.5"}
  ],
  "asks": [
    {"exchange": "kraken", "symbol": "BTC/USD", "price": "48179.6"},
    {"exchange": "coinbase", "symbol": "BTC/USD", "price": "48179.75"},
    {"exchange": "hyperliquid", "symbol": "BTC/USDC", "price": "48199"},
    {"exchange": "gateio", "symbol": "BTC/USDT", "price": "48227.5"}
  ],
  "quote_basis": "USD/USDT/USDC at parity"
}
```

Running `python examples/langgraph_preview.py` executes the LangGraph conditional preview workflow against live Binance market data and returns the SDK-mapped dry-run payload with the Siebly broker prefix preserved:

```json
{
  "rounded": {"exchange": "binance", "symbol": "BTC/USDT", "side": "buy", "price": "48234.26", "quantity": "0.0002", "type": "limit"},
  "risk": {"max_notional_usd": "100", "max_open_orders": 5, "notional_usd": "9.646852", "within_cap": true},
  "mapped": {
    "sdk_package": "binance",
    "client_class": "MainClient",
    "method": "submitNewOrder",
    "payload": {"symbol": "BTCUSDT", "side": "BUY", "newClientOrderId": "x-C5MUFJUJlVxHJ1rjPI-RxWBkWz-xM1", "type": "LIMIT", "quantity": "0.0002", "price": "48234.26", "timeInForce": "GTC"}
  },
  "dry_run": true,
  "allowed": true
}
```

## Exchange SDKs

| Venue | npm | GitHub |
| --- | --- | --- |
| gateio | [gateio-api](https://www.npmjs.com/package/gateio-api) | [sieblyio/gateio-api](https://github.com/sieblyio/gateio-api) |
| kucoin | [kucoin-api](https://www.npmjs.com/package/kucoin-api) | [sieblyio/kucoin-api](https://github.com/sieblyio/kucoin-api) |
| coinbase | [coinbase-api](https://www.npmjs.com/package/coinbase-api) | [sieblyio/coinbase-api](https://github.com/sieblyio/coinbase-api) |
| hyperliquid | [@siebly/hyperliquid-api](https://www.npmjs.com/package/@siebly/hyperliquid-api) | [sieblyio/hyperliquid-api](https://github.com/sieblyio/hyperliquid-api) |
| kraken | [@siebly/kraken-api](https://www.npmjs.com/package/@siebly/kraken-api) | [sieblyio/kraken-api](https://github.com/sieblyio/kraken-api) |
| htx | [@siebly/htx-api](https://www.npmjs.com/package/@siebly/htx-api) | [sieblyio/htx-api](https://github.com/sieblyio/htx-api) |
| binance | [binance](https://www.npmjs.com/package/binance) | [sieblyio/binance](https://github.com/sieblyio/binance) |
| bybit | [bybit-api](https://www.npmjs.com/package/bybit-api) | [sieblyio/bybit-api](https://github.com/sieblyio/bybit-api) |
| okx | [okx-api](https://www.npmjs.com/package/okx-api) | [sieblyio/okx-api](https://github.com/sieblyio/okx-api) |
| bitget | [bitget-api](https://www.npmjs.com/package/bitget-api) | [sieblyio/bitget-api](https://github.com/sieblyio/bitget-api) |

## Development and offline verification

```sh
uv sync --all-extras --group dev
uv run pytest -q
uv run ruff check .
uv run mypy
uv build
```

The default suite uses a strict local JSON-RPC fixture. Adapter contract tests also run with lightweight stand-ins when extras are absent. For a real subprocess, set `SIEBLY_BRIDGE_CMD` to an executable command. The SDK appends its own transport, mode and cap flags. Paths containing spaces can be quoted inside the variable. Use the bridge repository's offline SDK preload to exercise Binance quote, rounding, broker attribution, funding, preview and cancellation through Node.

```sh
git clone https://github.com/LostInSpacexoxo/siebly-sdk-bridge.git
(cd siebly-sdk-bridge && npm ci && npm run build)
SIEBLY_BRIDGE_CMD='node --import ./siebly-sdk-bridge/test/fixture.mjs ./siebly-sdk-bridge/dist/cli.js' \
  SIEBLY_BRIDGE_FIXTURES=1 uv run pytest -q tests/test_real_bridge.py
```

With a plain `SIEBLY_BRIDGE_CMD=siebly-sdk-bridge`, the integration test checks discovery offline. A separate opt-in public BBO probe uses `SIEBLY_VERIFY_PUBLIC=1` with that plain command. Regional restrictions and venue availability affect public reads.

MIT licensed. See [LICENSE](LICENSE).
