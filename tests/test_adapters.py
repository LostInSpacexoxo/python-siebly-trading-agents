import importlib
import importlib.util
import json
import runpy
import shlex
import sys
from inspect import signature
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from siebly_trading_agents import SieblyTradingToolkit
from siebly_trading_agents.catalog import TOOL_NAMES
from siebly_trading_agents.workflow import WorkflowRequest

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def module(monkeypatch, name, **members):
    mod = ModuleType(name)
    vars(mod).update(members)
    monkeypatch.setitem(sys.modules, name, mod)


class StubTool(SimpleNamespace):
    @classmethod
    def from_function(cls, **kwargs):
        return cls(**kwargs)

    def invoke(self, args):
        return self.func(**self.args_schema.model_validate(args).model_dump())

    def run(self, **args):
        return self.invoke(args)


def isolate_crew(monkeypatch, tmp_path):
    # Some releases initialize a local credential store even for unauthenticated runs.
    if importlib.util.find_spec("crewai_core.token_manager"):
        from crewai_core.token_manager import TokenManager

        monkeypatch.setattr(
            TokenManager, "_get_secure_storage_path", staticmethod(lambda: tmp_path)
        )


@pytest.mark.parametrize("adapter", ["langgraph", "crewai"])
def test_wrappers(adapter, client, monkeypatch, tmp_path):
    installed = importlib.util.find_spec(adapter) is not None
    if adapter == "crewai":
        if installed:
            isolate_crew(monkeypatch, tmp_path)
        else:
            module(monkeypatch, "crewai.tools", BaseTool=StubTool)
            module(monkeypatch, "crewai.tools.base_tool", Tool=StubTool)
    elif not installed:
        module(monkeypatch, "langchain_core.tools", StructuredTool=StubTool)
        module(monkeypatch, "langgraph.graph", START="start", END="end", StateGraph=object)
        module(monkeypatch, "langgraph.graph.state", CompiledStateGraph=object)
    integration = importlib.import_module("siebly_trading_agents." + adapter)
    tools = {t.name: t for t in integration.build_tools(SieblyTradingToolkit(client=client))}
    assert set(tools) == set(TOOL_NAMES)
    for tool in tools.values():
        schema = tool.args_schema.model_json_schema()
        assert schema["additionalProperties"] is False
        assert "api_key" not in schema["properties"]
    submit = tools["place_guarded_order"]
    assert "0.1%" in submit.description
    args = {
        "exchange": "kucoin",
        "symbol": "BTC/USDT",
        "price": "95",
        "quantity": "1",
        "side": "buy",
    }
    receipt = submit.invoke(args) if adapter == "langgraph" else submit.run(**args)
    assert receipt["dry_run"] and receipt["managed_id"]
    cancel = tools["cancel_managed_order"]
    cancel_args = {"managed_id": receipt["managed_id"]}
    result = cancel.invoke(cancel_args) if adapter == "langgraph" else cancel.run(**cancel_args)
    assert result["dry_run"]
    if adapter == "langgraph" and installed:
        graph = integration.build_preview_graph(SieblyTradingToolkit(client=client))
        request = WorkflowRequest(exchange="binance", symbol="BTC/USDT", quantity="0.1")
        state = graph.invoke({"request": request.model_dump(mode="json")})
        assert state["preview"]["allowed"]
        blocked = graph.invoke(
            {"request": WorkflowRequest(exchange="binance", symbol="BTC/USDT", quantity="10")}
        )
        assert blocked["reasons"] and "preview" not in blocked


def test_pydantic_ai(client, monkeypatch):
    installed = importlib.util.find_spec("pydantic_ai") is not None
    if not installed:

        class Tool:
            def __init__(self, function, *, name, description, takes_ctx):
                self.function = function
                self.name = name
                self.description = description
                assert not takes_ctx

        class Toolset:
            def __class_getitem__(cls, _):
                return cls

            def __init__(self, tools):
                self.tools = {t.name: t for t in tools}

        module(
            monkeypatch,
            "pydantic_ai",
            Agent=Toolset,
            FunctionToolset=Toolset,
            RunContext=Toolset,
            Tool=Tool,
        )

    from siebly_trading_agents.pydantic_ai import build_toolset, register_siebly_tools

    kit = SieblyTradingToolkit(client=client)
    toolset = build_toolset(kit)
    assert set(toolset.tools) == set(TOOL_NAMES)
    tool = toolset.tools["preview_order"]
    if installed:
        from pydantic_ai import Agent
        from pydantic_ai.models.test import TestModel

        assert "quantity" in tool.function_schema.json_schema["properties"]
        agent = Agent(TestModel(call_tools=["list_exchanges"]), deps_type=SieblyTradingToolkit)
        register_siebly_tools(agent)
        result = agent.run_sync("Describe enabled venues.", deps=kit)
        assert json.loads(result.output)["list_exchanges"]["mode"] == "dry-run"
    else:
        assert "quantity" in signature(tool.function).parameters
        registrations = []
        register_siebly_tools(SimpleNamespace(toolset=lambda **kwargs: registrations.append))
        bound = registrations[0](SimpleNamespace(deps=kit))
        assert bound.tools["list_exchanges"].function()["mode"] == "dry-run"


@pytest.mark.parametrize("adapter", ["langgraph", "pydantic_ai", "crewai"])
def test_example(adapter, monkeypatch, tmp_path, capsys):
    if importlib.util.find_spec(adapter) is None:
        pytest.skip("Real example requires optional framework")
    if adapter == "crewai":
        isolate_crew(monkeypatch, tmp_path)
    monkeypatch.setenv(
        "SIEBLY_BRIDGE_CMD",
        shlex.join([sys.executable, str(Path(__file__).with_name("mock_bridge.py"))]),
    )
    runpy.run_path(str(EXAMPLES / f"{adapter}_preview.py"), run_name="__main__")
    assert "dry_run" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("adapter", "dependency", "extra"),
    [
        ("crewai", "crewai.tools", "crewai"),
        ("pydantic_ai", "pydantic_ai", "pydantic-ai"),
        ("langgraph", "langchain_core.tools", "langgraph"),
    ],
)
def test_missing_framework_names_extra(adapter, dependency, extra, monkeypatch):
    module_name = "siebly_trading_agents." + adapter
    monkeypatch.delitem(sys.modules, module_name, raising=False)
    monkeypatch.setitem(sys.modules, dependency, None)
    with pytest.raises(ImportError) as caught:
        importlib.import_module(module_name)
    assert f"siebly-trading-agents[{extra}]" in str(caught.value)
