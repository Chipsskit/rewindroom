"""The four tools. Two read and two write, and every call becomes one event that can be undone.

A tool never raises for something the model did wrong. It answers with the reason, so the model can go on.
"""

import json
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, ValidationError

from rewindroom.ledger import Ledger, Merge, MergeTargetClosedError, PersonEditedError, RowWrite
from rewindroom.models import LedgerRow, Loan, LoanPatch, StepFinished
from rewindroom.problems import ProblemError, VersionConflict
from rewindroom.seed import BRANCH_CURRENCY

MAX_SUSPECTS = 20
_SHORTEST_USUAL_LOAN = timedelta(days=30)


Check = Literal["currency", "negative_balance", "dates", "duplicates"]
LoanField = Literal["currency", "outstanding_minor", "disbursed_on", "matures_on"]


class FindSuspects(BaseModel):
    """Runs one check over the whole ledger. Returns rows that look unusual, with their notes. Some are correct."""

    check: Check


class ReadLoan(BaseModel):
    """Reads one loan as it is now."""

    loan_id: str


class CorrectField(BaseModel):
    """Changes one field of one loan."""

    loan_id: str
    field: LoanField
    value: str = Field(description="The new value. Amounts as whole minor units, dates as YYYY-MM-DD.")
    reason: str = Field(description="The evidence, in one sentence.")


class MergeDuplicate(BaseModel):
    """Closes a row that is a second copy of another loan, and links it to the one that stays."""

    keep_id: str
    duplicate_id: str
    reason: str = Field(description="The evidence, in one sentence.")


@dataclass(frozen=True)
class Outcome:
    result: str
    writes: tuple[RowWrite, ...] = ()


Rows = dict[str, LedgerRow]


# --- The rules. The MCP server (mcp.py) uses them too, so both kinds of AI get the same answers ---------


def suspects(check: Check, rows: Rows) -> list[Loan]:
    """Loans that look unusual. Some are correct: the note tells."""
    loans = [row.loan for row in rows.values() if row.loan.status == "active"]
    if check == "currency":
        return [loan for loan in loans if loan.currency != BRANCH_CURRENCY[loan.branch]]
    if check == "negative_balance":
        return [loan for loan in loans if loan.outstanding_minor < 0]
    if check == "dates":
        return [loan for loan in loans if loan.matures_on - loan.disbursed_on < _SHORTEST_USUAL_LOAN]
    groups = defaultdict(list)
    for loan in loans:
        groups[_identity(loan)].append(loan)
    return [loan for group in groups.values() if len(group) > 1 for loan in group]


def amount_due(loan: Loan) -> int:
    return loan.principal_minor + loan.charges_minor - loan.repaid_minor


def why_no_merge(keep: Loan, duplicate: Loan) -> str | None:
    if keep.status != "active" or duplicate.status != "active":
        return "one of the two loans is already merged."
    if keep.loan_id == duplicate.loan_id or _identity(keep) != _identity(duplicate):
        return "a merge needs two different rows with the same borrower, amount and start date."
    return None


# --- The agent's tools ----------------------------------------------------------------------------------


def _find_suspects(call: FindSuspects, rows: Rows) -> Outcome:
    found = suspects(call.check, rows)
    shown = [_for_model(rows[loan.loan_id]) for loan in found[:MAX_SUSPECTS]]
    if call.check == "negative_balance":
        # Models are bad at sums and code is not. Whether to change anything is still the model's decision.
        for loan, evidence in zip(found, shown, strict=False):
            evidence["principal_plus_charges_minus_repaid"] = amount_due(loan)
    return Outcome(_text({"check": call.check, "found": len(found), "suspects": shown}))


def _read_loan(call: ReadLoan, rows: Rows) -> Outcome:
    return Outcome(_text(_for_model(rows[call.loan_id])))


def _correct_field(call: CorrectField, rows: Rows) -> Outcome:
    row = rows[call.loan_id]
    patch = LoanPatch.model_validate({call.field: call.value})
    if patch.apply(row.loan) == row.loan:
        return Outcome(f"Nothing to do: {call.field} of {call.loan_id} already is {call.value}.")
    # The whole row comes back, so the model can check its work and still has both dates after changing one.
    now = _text(_for_model(row.model_copy(update={"loan": patch.apply(row.loan)})))
    before = getattr(row.loan, call.field)
    return Outcome(
        f"Done. {call.field} was {before} and is now {call.value}. The loan now: {now}",
        (RowWrite(call.loan_id, row.version, patch),),
    )


def _merge_duplicate(call: MergeDuplicate, rows: Rows) -> Outcome:
    keep, duplicate = rows[call.keep_id], rows[call.duplicate_id]
    if refusal := why_no_merge(keep.loan, duplicate.loan):
        return Outcome(f"Refused: {refusal}")
    write = RowWrite(call.duplicate_id, duplicate.version, Merge(into=call.keep_id))
    return Outcome(f"Done. {call.duplicate_id} is merged into {call.keep_id}.", (write,))


def _identity(loan: Loan) -> tuple[Any, ...]:
    return loan.borrower, loan.principal_minor, loan.disbursed_on


@dataclass(frozen=True)
class Tool:
    arguments: type[BaseModel]
    run: Callable[[Any, Rows], Outcome]


TOOLS: dict[str, Tool] = {
    "find_suspects": Tool(FindSuspects, _find_suspects),
    "read_loan": Tool(ReadLoan, _read_loan),
    "correct_field": Tool(CorrectField, _correct_field),
    "merge_duplicate": Tool(MergeDuplicate, _merge_duplicate),
}


def descriptions() -> list[dict[str, Any]]:
    """The tools in the form the model server wants."""
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": tool.arguments.__doc__,
                "parameters": {
                    key: value
                    for key, value in tool.arguments.model_json_schema().items()
                    if key not in ("title", "description")
                },
            },
        }
        for name, tool in TOOLS.items()
    ]


async def use_tool(ledger: Ledger, run_id: UUID, step_id: UUID, name: str, arguments: str) -> StepFinished:
    """Runs one call of the model and records it. Safe to repeat with the same `step_id`."""
    parsed = _parse(arguments)

    def record(outcome: Outcome) -> Awaitable[StepFinished]:
        return ledger.record_step(
            run_id, step_id, tool=name, arguments=parsed, result=outcome.result, writes=outcome.writes
        )

    rows = {row.loan.loan_id: row for row in (await ledger.get_run(run_id)).rows}
    try:
        return await record(_run(name, parsed, rows))
    except PersonEditedError as error:
        return await record(Outcome(f"Refused: a person edited {error}. Leave this row as it is."))
    except MergeTargetClosedError as error:
        return await record(Outcome(f"Refused: {error} was just merged into another loan."))
    except ProblemError as error:
        if not isinstance(error.problem, VersionConflict):
            raise
        return await record(Outcome(f"Refused: {error.problem.message} Read the loan again."))


def _run(name: str, arguments: dict[str, Any], rows: Rows) -> Outcome:
    tool = TOOLS.get(name)
    if tool is None:
        return Outcome(f"There is no tool {name!r}. The tools are {', '.join(TOOLS)}.")
    try:
        return tool.run(tool.arguments.model_validate(arguments), rows)
    except ValidationError as error:
        problems = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'value'}: {e['msg']}" for e in error.errors())
        return Outcome(f"The call is not valid. {problems}")
    except KeyError as error:
        return Outcome(f"There is no loan {error}.")


def _parse(arguments: str) -> dict[str, Any]:
    try:
        value = json.loads(arguments)
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _for_model(row: LedgerRow) -> dict[str, Any]:
    loan = row.loan.model_dump(mode="json", exclude_none=True)
    return {**loan, "edited_by_person": True} if row.person_seq is not None else loan


def _text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
