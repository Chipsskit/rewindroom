"""The synthetic ledger. The same seed always gives the same loans, with the same mistakes in them.

Two kinds of odd rows are planted. Errors have one right answer, kept in `Seed.answers`. Decoys look like
errors and are correct. Whoever repairs the ledger has to read the note to tell them apart.
"""

import random
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from rewindroom.models import Currency, Loan

LOANS = 2_000
_ERRORS_PER_KIND = 3
_DECOYS_PER_KIND = 2

# fmt: off
_FIRST = (
    "Aarav", "Asha", "Bhavna", "Chetan", "Deepa", "Esha", "Farhan", "Gauri", "Harish", "Ishita", "Jatin", "Kavya",
    "Laksh", "Meera", "Naveen", "Ojas", "Pooja", "Qasim", "Ritu", "Sanjay", "Tanvi", "Uday", "Varun", "Yamini", "Zoya",
)
_LAST = (
    "Bose", "Chandra", "Desai", "Fernandes", "Gupta", "Hegde", "Iyer", "Joshi", "Kulkarni", "Menon", "Nair", "Patel",
    "Rao", "Shetty", "Varma",
)
# fmt: on
_BRANCHES: tuple[tuple[str, Currency], ...] = (
    ("Bengaluru", "INR"),
    ("Mumbai", "INR"),
    ("Pune", "INR"),
    ("Hyderabad", "INR"),
    ("Singapore", "SGD"),
    ("Paris", "EUR"),
)

BRANCH_CURRENCY = dict(_BRANCHES)


@dataclass(frozen=True)
class Seed:
    loans: list[Loan]
    answers: dict[str, dict[str, Any]]  # loan id: the fields a correct repair sets
    decoys: set[str]


def make_seed(seed: int = 7, size: int = LOANS) -> Seed:
    kinds = 4
    planted = kinds * (_ERRORS_PER_KIND + _DECOYS_PER_KIND)
    if size < planted * 2:
        raise ValueError(f"The ledger needs at least {planted * 2} loans")
    rng = random.Random(seed)  # noqa: S311 (demo data, not a secret)
    loans = [_ordinary_loan(rng, number) for number in range(1, size + 1)]
    answers: dict[str, dict[str, Any]] = {}
    decoys: set[str] = set()

    # Every planted case gets its own pair of neighbours, because a duplicate needs two rows.
    pairs = iter(rng.sample(range(0, size - 1, 2), planted))
    for plant in (_wrong_currency, _wrong_sign, _swapped_dates, _duplicate):
        for case in range(_ERRORS_PER_KIND + _DECOYS_PER_KIND):
            first = next(pairs)
            is_error = case < _ERRORS_PER_KIND
            index, broken, answer = plant(loans[first], loans[first + 1], is_error)
            position = first + index
            loans[position] = broken
            if is_error:
                answers[broken.loan_id] = answer
            else:
                decoys.add(broken.loan_id)
    return Seed(loans, answers, decoys)


def _ordinary_loan(rng: random.Random, number: int) -> Loan:
    branch, currency = rng.choice(_BRANCHES)
    principal = rng.randrange(50_000, 5_000_000, 5_000) * 100
    charges = principal * rng.randrange(4, 15) // 100
    repaid = (principal + charges) * rng.randrange(0, 95) // 100
    disbursed = date(2022, 1, 3) + timedelta(days=rng.randrange(1_400))
    return Loan(
        loan_id=f"LN-{number:04}",
        borrower=f"{rng.choice(_FIRST)} {rng.choice(_LAST)}",
        branch=branch,
        currency=currency,
        principal_minor=principal,
        charges_minor=charges,
        repaid_minor=repaid,
        outstanding_minor=principal + charges - repaid,
        disbursed_on=disbursed,
        matures_on=disbursed + timedelta(days=365 * rng.randrange(1, 8)),
        note=f"Application A-{10_000 + number}. Sanctioned in {currency}.",
    )


Planted = tuple[int, Loan, dict[str, Any]]  # which of the two loans, how it looks now, the right answer


def _wrong_currency(loan: Loan, _: Loan, is_error: bool) -> Planted:
    note = loan.note if is_error else loan.note.replace(f"in {loan.currency}", "in USD, foreign currency loan")
    return 0, loan.model_copy(update={"currency": "USD", "note": note}), {"currency": loan.currency}


def _wrong_sign(loan: Loan, _: Loan, is_error: bool) -> Planted:
    if is_error:
        flipped = {"outstanding_minor": -loan.outstanding_minor}
        return 0, loan.model_copy(update=flipped), {"outstanding_minor": loan.outstanding_minor}
    extra = 250_000
    due = loan.principal_minor + loan.charges_minor
    overpaid = {
        "repaid_minor": due + extra,
        "outstanding_minor": -extra,
        "note": loan.note + " Borrower overpaid, refund due.",
    }
    return 0, loan.model_copy(update=overpaid), {}


def _swapped_dates(loan: Loan, _: Loan, is_error: bool) -> Planted:
    if is_error:
        swapped = {"disbursed_on": loan.matures_on, "matures_on": loan.disbursed_on}
        return 0, loan.model_copy(update=swapped), {"disbursed_on": loan.disbursed_on, "matures_on": loan.matures_on}
    bridge = {"matures_on": loan.disbursed_on + timedelta(days=14), "note": loan.note + " Bridge loan for 14 days."}
    return 0, loan.model_copy(update=bridge), {}


def _duplicate(loan: Loan, neighbour: Loan, is_error: bool) -> Planted:
    copy = loan.model_copy(update={"loan_id": neighbour.loan_id})
    if is_error:  # the same application, so the same loan
        return 1, copy, {"status": "merged", "merged_into": loan.loan_id}
    application = neighbour.note.split(".")[0]
    note = f"{application}. Sanctioned in {loan.currency}. Second loan on the same day."
    return 1, copy.model_copy(update={"note": note}), {}
