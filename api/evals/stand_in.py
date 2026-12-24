"""Not an AI. Written rules that answer like a model, so the agent can be tested without a key.

It reads only the conversation, as a model does. Its scores say something about our code, never about an AI,
and must not be published as the agent's results.
"""

import json
import re
from collections.abc import Iterator
from typing import Any

from rewindroom.agent.llm import Message, Reply, ToolCall
from rewindroom.seed import BRANCH_CURRENCY

CHECKS = ("currency", "negative_balance", "dates", "duplicates")
Call = tuple[str, dict[str, Any]]


class StandIn:
    """`careless` repairs everything that looks odd without reading the notes."""

    def __init__(self, careless: bool = False) -> None:
        self.name = "stand-in-careless" if careless else "stand-in"
        self._careless = careless

    async def complete(self, messages: list[Message], tools: list[dict[str, Any]]) -> Reply:
        made = [call["function"] for m in messages for call in m.get("tool_calls", [])]
        done = {(call["name"], call["arguments"]) for call in made}
        edited = {i for m in messages if m["role"] == "user" for i in re.findall(r"LN-\d+", _edited_part(m["content"]))}
        for name, arguments in self._plan(messages):
            text = json.dumps(arguments)
            if (name, text) not in done and edited.isdisjoint(arguments.values()):
                return Reply("", [ToolCall(f"call_{len(made)}", name, text)])
        return Reply("The ledger is repaired.")

    def _plan(self, messages: list[Message]) -> Iterator[Call]:
        results = [json.loads(m["content"]) for m in messages if m["role"] == "tool" and m["content"].startswith("{")]
        suspects = {result["check"]: result["suspects"] for result in results if "check" in result}
        for check in CHECKS:
            yield "find_suspects", {"check": check}
            loans = [loan for loan in suspects.get(check, []) if not loan.get("edited_by_person")]
            if check == "duplicates":
                yield from self._merges(loans)
            else:
                for loan in loans:
                    yield from self._corrections(check, loan)

    def _corrections(self, check: str, loan: dict[str, Any]) -> Iterator[Call]:
        fixes: dict[str, Any] = {}
        if check == "currency":
            agreed = re.search(r"Sanctioned in (\w+)", loan["note"])
            fixes["currency"] = BRANCH_CURRENCY[loan["branch"]] if self._careless or not agreed else agreed[1]
        elif check == "negative_balance":
            due = loan["principal_minor"] + loan["charges_minor"] - loan["repaid_minor"]
            fixes["outstanding_minor"] = abs(due) if self._careless else due
        elif loan["matures_on"] < loan["disbursed_on"]:
            fixes = {"disbursed_on": loan["matures_on"], "matures_on": loan["disbursed_on"]}
        for field, value in fixes.items():
            if loan[field] != value:
                yield (
                    "correct_field",
                    {"loan_id": loan["loan_id"], "field": field, "value": str(value), "reason": "The note."},
                )

    def _merges(self, loans: list[dict[str, Any]]) -> Iterator[Call]:
        first: dict[Any, str] = {}
        for loan in sorted(loans, key=lambda loan: loan["loan_id"]):
            application = None if self._careless else loan["note"].split(".")[0]
            key = (loan["borrower"], loan["principal_minor"], application)
            if key in first:
                yield (
                    "merge_duplicate",
                    {"keep_id": first[key], "duplicate_id": loan["loan_id"], "reason": "Same application."},
                )
            first.setdefault(key, loan["loan_id"])


def _edited_part(text: str) -> str:
    return text.partition("A person edited these loans:")[2]
