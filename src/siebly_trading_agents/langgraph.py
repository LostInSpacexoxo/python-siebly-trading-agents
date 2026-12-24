"""LangGraph integration. Install the langgraph extra."""

try:
    from langchain_core.tools import StructuredTool
    from langgraph.graph import END, START, StateGraph
    from langgraph.graph.state import CompiledStateGraph
except ImportError as exc:
    raise ImportError(
        "Install siebly-trading-agents[langgraph] to use the LangGraph adapter"
    ) from exc

from .catalog import tool_specs
from .toolkit import SieblyTradingToolkit
from .workflow import PreviewWorkflow, WorkflowInput, WorkflowState


def build_tools(toolkit: SieblyTradingToolkit) -> list[StructuredTool]:
    """Bind the ten structured tools to a shared toolkit session."""
    return [
        StructuredTool.from_function(
            func=s.function, name=s.name, description=s.description, args_schema=s.schema
        )
        for s in tool_specs(toolkit)
    ]


def build_preview_graph(toolkit: SieblyTradingToolkit) -> CompiledStateGraph:
    """Compile the quote → depth → rounding → gate → preview graph."""
    steps = PreviewWorkflow(toolkit)
    graph = StateGraph(WorkflowState, input_schema=WorkflowInput)
    graph.add_sequence(
        [
            ("fetch_quote", steps.quote),
            ("estimate_depth", steps.slippage),
            ("round_limit", steps.rounding),
            ("risk_gate", steps.risk_gate),
        ]
    )
    graph.add_node("dry_run_preview", steps.preview)
    graph.add_edge(START, "fetch_quote")
    graph.add_conditional_edges(
        "risk_gate",
        lambda state: END if state["reasons"] else "dry_run_preview",
        [END, "dry_run_preview"],
    )
    graph.add_edge("dry_run_preview", END)
    return graph.compile()
