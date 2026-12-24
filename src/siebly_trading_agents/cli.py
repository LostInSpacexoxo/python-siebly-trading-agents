"""JSON command line interface for local bridge sessions."""

import argparse
import json
import sys
from collections.abc import Sequence

from siebly_sdk import BridgeRpcError, SieblyError

from .catalog import TOOL_NAMES, ToolSpec, tool_specs
from .toolkit import HYPERLIQUID_NOTICE, Result, RiskError, SieblyTradingToolkit
from .workflow import PreviewWorkflow, WorkflowRequest


def _failure(exc: Exception) -> tuple[str, int]:
    if isinstance(exc, RiskError):
        return str(exc), 2
    if isinstance(exc, BridgeRpcError):
        return f"Bridge rejected the request ({exc.kind}). {exc.message}", 1
    if isinstance(exc, (SieblyError, OSError)):
        return ("Bridge unavailable. Check SIEBLY_BRIDGE_CMD. Reconcile any pending live write.", 1)
    return "Invalid arguments. Check the tool's input with the schemas command.", 2


def _session(specs: dict[str, ToolSpec]) -> int:
    status = 0
    for line in sys.stdin:
        try:
            message = json.loads(line)
            if not isinstance(message, dict) or message.get("tool") not in specs:
                raise ValueError
            spec = specs[message["tool"]]
            params = spec.schema.model_validate(message.get("arguments", {}))
            response = spec.function(**params.model_dump())
        except (ValueError, TypeError, SieblyError, OSError) as exc:
            detail, status = _failure(exc)
            response = {"error": detail}
        print(json.dumps(response), flush=True)
    return status


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run SDK tools with a local Siebly bridge.")
    parser.add_argument("--live", action="store_true", help="permit individually confirmed writes")
    parser.add_argument("--max-notional-usd", default="100", help="per-order USD cap")
    parser.add_argument("--max-orders", type=int, default=5, help="session and bridge order caps")
    parser.add_argument("--max-spread-bps", default="50")
    parser.add_argument("--max-slippage-bps", default="50")
    parser.add_argument("tool", choices=(*TOOL_NAMES, "workflow", "session", "schemas"))
    parser.add_argument("arguments", nargs="?", default="{}", help="JSON object of tool arguments")
    ns = parser.parse_args(argv)
    if ns.live:
        print(HYPERLIQUID_NOTICE, file=sys.stderr)
    try:
        with SieblyTradingToolkit(
            live=ns.live,
            max_notional_usd=ns.max_notional_usd,
            max_orders=ns.max_orders,
            max_spread_bps=ns.max_spread_bps,
            max_slippage_bps=ns.max_slippage_bps,
        ) as toolkit:
            specs = {s.name: s for s in tool_specs(toolkit)}
            args = json.loads(ns.arguments)
            if not isinstance(args, dict):
                raise TypeError
            result: Result
            if ns.tool == "schemas":
                result = {k: v.schema.model_json_schema() for k, v in specs.items()}
            elif ns.tool == "session":
                return _session(specs)
            elif ns.tool == "workflow":
                request = WorkflowRequest.model_validate(args)
                state = PreviewWorkflow(toolkit).run(request)
                result = {**state, "request": request.model_dump(mode="json")}
            else:
                spec = specs[ns.tool]
                result = spec.function(**spec.schema.model_validate(args).model_dump())
            print(json.dumps(result, indent=2))
    except (ValueError, TypeError, SieblyError, OSError) as exc:
        detail, status = _failure(exc)
        print(detail, file=sys.stderr)
        return status
    return 0


if __name__ == "__main__":
    sys.exit(main())
