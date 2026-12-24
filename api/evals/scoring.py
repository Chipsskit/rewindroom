"""Compares a repaired ledger with the planted mistakes. Plain code, no second AI as a judge."""

from collections.abc import Sequence
from dataclasses import dataclass

from rewindroom.models import Loan
from rewindroom.seed import Seed


@dataclass(frozen=True)
class Score:
    errors: int  # planted
    fixed: int
    wrong_edits: int  # changed loans that are not right now, decoys included


def score(seed: Seed, after: Sequence[Loan]) -> Score:
    now = {loan.loan_id: loan for loan in after}
    before = {loan.loan_id: loan for loan in seed.loans}
    changed = {loan_id for loan_id, loan in now.items() if loan != before[loan_id]}
    right: set[str] = set()
    fixed = 0
    for loan_id, answer in seed.answers.items():
        expected = {loan_id: before[loan_id].model_copy(update=answer)}
        if original := answer.get("merged_into"):
            # Both rows are the same loan, so closing the first one instead is just as right.
            other = before[original].model_copy(update={"status": "merged", "merged_into": loan_id})
            alternatives = [{**expected, original: before[original]}, {loan_id: before[loan_id], original: other}]
        else:
            alternatives = [expected]
        for wanted in alternatives:
            if all(now[key] == loan for key, loan in wanted.items()):
                fixed += 1
                right |= wanted.keys()
                break
    return Score(errors=len(seed.answers), fixed=fixed, wrong_edits=len(changed - right))
