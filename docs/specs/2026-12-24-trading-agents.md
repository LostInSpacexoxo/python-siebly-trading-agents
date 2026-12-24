# Trading agents v0.1.0

Give Python 3.13 applications and agent frameworks ten typed tools for market reads,
account reads and guarded limit orders. LostInSpacexoxo maintains this application.

## Decisions and acceptance criteria

- Use the Python SDK's typed synchronous client and managed stdio bridge. Leave all
  exchange mapping, instrument rules, depth walks, attribution and signing upstream.
- Return JSON-compatible results with decimal strings and per-venue errors. Rank
  quotes for the same pair. For a bare base asset, label the USD/USDT/USDC parity
  assumption. Expose upstream warnings and disclose the Hyperliquid fee.
- Preview against bridge risk, visible depth, spread, slippage and session limits.
  Serialize writes, enforce both live switches and count uncertain submissions against
  the budget. Only cancel handles issued to this session. Keep credentials in the bridge.
- Share input validation across the CLI and optional LangGraph, PydanticAI and CrewAI
  integrations. Provide a keyless workflow and a dry-run example for each framework.

## Verification

Exercise ten-venue normalization and inspect SDK calls with offline fixtures. Cover
invalid or missing data, order limits, confirmation, concurrent requests, registry
ownership, framework registration and tool invocation. Run a real local bridge with
SDK fixtures and outbound networking blocked. Compile, lint, type-check, build the
wheel and check the tree for secrets and machine-specific paths.
