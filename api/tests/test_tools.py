"""The tools without a database."""

import json
from typing import Any

import pytest

from rewindroom.agent.tools import Outcome, _run, descriptions
from rewindroom.models import LedgerRow, Loan
from rewindroom.seed import make_seed

SEED = make_seed()
ROWS = {loan.loan_id: LedgerRow(loan=loan, version=1, person_seq=None) for loan in SEED.loans}
MERGED = {i: a["merged_into"] for i, a in SEED.answers.items() if "merged_into" in a}


def run(name: str, **arguments: Any) -> Outcome:
    return _run(name, arguments, ROWS)


def test_the_checks_show_every_error_and_every_decoy() -> None:
    seen = set()
    for check in ("currency", "negative_balance", "dates", "duplicates"):
        answer = json.loads(run("find_suspects", check=check).result)
        assert answer["found"] == len(answer["suspects"])
        seen |= {loan["loan_id"] for loan in answer["suspects"]}
    originals = {f"LN-{int(i[3:]) - 1:04}" for i in seen} & seen
    assert seen == SEED.answers.keys() | SEED.decoys | originals


def test_reading_tools_never_write() -> None:
    assert run("find_suspects", check="dates").writes == ()
    assert run("read_loan", loan_id="LN-0001").writes == ()


def test_a_persons_edit_is_marked() -> None:
    row = ROWS["LN-0001"].model_copy(update={"person_seq": 4})
    answer = _run("read_loan", {"loan_id": "LN-0001"}, {"LN-0001": row})
    assert json.loads(answer.result)["edited_by_person"] is True


def test_a_correction_changes_one_field() -> None:
    [write] = run("correct_field", loan_id="LN-0001", field="outstanding_minor", value="125", reason="x").writes
    loan: Loan = write.patch.apply(ROWS["LN-0001"].loan)
    assert loan == ROWS["LN-0001"].loan.model_copy(update={"outstanding_minor": 125})


@pytest.mark.parametrize(
    ("name", "arguments", "says"),
    [
        ("correct_field", {"loan_id": "LN-0001", "field": "borrower", "value": "x", "reason": "x"}, "not valid"),
        ("correct_field", {"loan_id": "LN-0001", "field": "currency", "value": "XXX", "reason": "x"}, "not valid"),
        ("correct_field", {"loan_id": "LN-9999", "field": "currency", "value": "INR", "reason": "x"}, "no loan"),
        ("merge_duplicate", {"keep_id": "LN-0001", "duplicate_id": "LN-0001", "reason": "x"}, "Refused"),
        ("merge_duplicate", {"keep_id": "LN-0001", "duplicate_id": "LN-0002", "reason": "x"}, "Refused"),
    ],
)
def test_calls_that_must_not_write(name: str, arguments: dict[str, Any], says: str) -> None:
    outcome = run(name, **arguments)
    assert outcome.writes == ()
    assert says in outcome.result


def test_a_duplicate_can_be_merged_once() -> None:
    duplicate, keep = next(iter(MERGED.items()))
    outcome = run("merge_duplicate", keep_id=keep, duplicate_id=duplicate, reason="x")
    [write] = outcome.writes
    merged = write.patch.apply(ROWS[duplicate].loan)
    rows = {**ROWS, duplicate: LedgerRow(loan=merged, version=2, person_seq=None)}
    again = _run("merge_duplicate", {"keep_id": keep, "duplicate_id": duplicate, "reason": "x"}, rows)
    assert (again.writes, "already merged" in again.result) == ((), True)


def test_the_descriptions_fit_the_tools() -> None:
    names = [tool["function"]["name"] for tool in descriptions()]
    assert names == ["find_suspects", "read_loan", "correct_field", "merge_duplicate"]
    assert all(tool["function"]["description"] for tool in descriptions())
