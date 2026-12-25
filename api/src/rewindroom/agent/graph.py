"""The graph: decide, gate, act, and around again.

`decide` asks the model and changes nothing. `gate` is where a pause takes effect. `act` runs one tool.
The gate is a node of its own because LangGraph restarts an interrupted node from its first line, so nothing
that changes data may stand before `interrupt()`.
"""

import operator
from pathlib import Path
from typing import Annotated, Any, Literal, TypedDict
from uuid import UUID, uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt

from rewindroom.agent.llm import ChatModel, Message, ToolCall
from rewindroom.agent.news import people_acted, write_news
from rewindroom.agent.tools import descriptions, use_tool
from rewindroom.ledger import Ledger
from rewindroom.models import StepFinished

PROMPT = (Path(__file__).parent / "prompt.md").read_text(encoding="utf-8")
TASK: Message = {"role": "user", "content": "Repair the ledger."}

Graph = CompiledStateGraph[Any, Any, Any, Any]


class Proposal(TypedDict):
    step_id: str  # made here and saved before the tool runs, so a repeated step is recognised
    call: Message  # the model's own message, sent back to it word for word
    call_id: str
    tool: str
    arguments: str


class State(TypedDict, total=False):
    """What the agent remembers. The ledger itself is never in here."""

    messages: Annotated[list[Message], operator.add]
    proposal: Proposal | None
    step_id: str | None  # the last finished step
    heard_seq: int  # the newest event the agent knows about
    dropped: str | None  # a tool call that was about to run when a person changed the ledger
    finished: Literal["done", "step_limit"] | None
    summary: str


def build_graph(ledger: Ledger, model: ChatModel, checkpointer: BaseCheckpointSaver[Any], max_steps: int) -> Graph:
    tools = descriptions()

    async def decide(state: State, config: RunnableConfig) -> State:
        run_id = _run_id(config)
        events = await ledger.get_events(run_id, state["heard_seq"])
        news = write_news(events, await ledger.get_person_edits(run_id, state["heard_seq"]))
        if dropped := state.get("dropped"):
            news = f"{news or ''}\n{dropped}".strip()
        new: list[Message] = [{"role": "user", "content": news}] if news else []
        known: State = {"messages": new, "heard_seq": events[-1].seq if events else state["heard_seq"], "dropped": None}
        if await ledger.count_steps(run_id) >= max_steps:
            summary = f"Stopped after {max_steps} steps, the limit for one run."
            return {**known, "proposal": None, "finished": "step_limit", "summary": summary}

        system: Message = {"role": "system", "content": PROMPT}
        reply = await model.complete([system, *state["messages"], *new], tools)
        if not reply.tool_calls:
            return {
                **known,
                "proposal": None,
                "finished": "done",
                "summary": reply.text.strip() or "The agent finished without a summary.",
            }
        # One step is one tool call, so one step can be undone. Further calls are dropped, and asked for again.
        call = reply.tool_calls[0]
        return {**known, "proposal": _propose(reply.text, call), "finished": None}

    async def gate(state: State, config: RunnableConfig) -> Command[Literal["act", "decide"]]:
        run_id = _run_id(config)
        if await ledger.is_pause_requested(run_id):
            interrupt("paused")
        # The proposal was made for a ledger that a person has changed since. Decide again.
        if people_acted(await ledger.get_events(run_id, state["heard_seq"])):
            return Command(goto="decide", update={"proposal": None, "dropped": _dropped(state["proposal"])})
        return Command(goto="act")

    async def act(state: State, config: RunnableConfig) -> State:
        proposal = state["proposal"]
        assert proposal is not None
        event = await use_tool(
            ledger, _run_id(config), UUID(proposal["step_id"]), proposal["tool"], proposal["arguments"]
        )
        return remember(proposal, event)

    def after_decide(state: State) -> str:
        return "gate" if state["proposal"] else END

    graph = StateGraph(State)
    graph.add_node("decide", decide)
    graph.add_node("gate", gate)
    graph.add_node("act", act)
    graph.add_edge(START, "decide")
    graph.add_conditional_edges("decide", after_decide, ["gate", END])
    graph.add_edge("act", "decide")
    return graph.compile(checkpointer=checkpointer)


def first_state() -> State:
    return {"messages": [TASK], "proposal": None, "step_id": None, "heard_seq": 1, "finished": None, "summary": ""}


def remember(proposal: Proposal, event: StepFinished) -> State:
    """The agent's memory of one finished step."""
    answer: Message = {"role": "tool", "tool_call_id": proposal["call_id"], "content": event.result}
    return {"messages": [proposal["call"], answer], "proposal": None, "step_id": proposal["step_id"]}


def _dropped(proposal: Proposal | None) -> str | None:
    """Without this, the model believes the step was done, or forgets it and the rest of its list."""
    if proposal is None:
        return None
    return (
        f"Your next call, {proposal['tool']} with {proposal['arguments']}, was not run, because the ledger had "
        "changed. If it is still right, make it again now. Then go on with the list you were working on."
    )


def _run_id(config: RunnableConfig) -> UUID:
    return UUID(config["configurable"]["thread_id"])


def _propose(text: str, call: ToolCall) -> Proposal:
    tool_call: dict[str, Any] = {
        "id": call.id,
        "type": "function",
        "function": {"name": call.name, "arguments": call.arguments},
    }
    if call.extra:
        tool_call["extra_content"] = call.extra
    return {
        "step_id": str(uuid4()),
        "call": {"role": "assistant", "content": text, "tool_calls": [tool_call]},
        "call_id": call.id,
        "tool": call.name,
        "arguments": call.arguments,
    }
