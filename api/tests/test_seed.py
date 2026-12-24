from datetime import timedelta

from rewindroom.models import Loan
from rewindroom.seed import LOANS, make_seed

SEED = make_seed()
BY_ID = {loan.loan_id: loan for loan in SEED.loans}


def looks_wrong(loan: Loan) -> bool:
    twins = [
        other
        for other in SEED.loans
        if (other.borrower, other.principal_minor, other.disbursed_on)
        == (loan.borrower, loan.principal_minor, loan.disbursed_on)
    ]
    return (
        loan.outstanding_minor < 0
        or loan.matures_on - loan.disbursed_on < timedelta(days=30)
        or loan.currency == "USD"
        or len(twins) > 1
    )


def test_the_same_seed_gives_the_same_ledger() -> None:
    assert make_seed() == SEED
    assert make_seed(seed=8) != SEED
    assert len(BY_ID) == len(SEED.loans) == LOANS


def test_exactly_the_planted_rows_look_wrong() -> None:
    odd = {loan.loan_id for loan in SEED.loans if looks_wrong(loan)}
    # A duplicate also makes its original look odd, because the two are equal.
    originals = {f"LN-{int(i[3:]) - 1:04}" for i in odd} & odd
    assert len(SEED.answers) == 12
    assert len(SEED.decoys) == 8
    assert SEED.answers.keys().isdisjoint(SEED.decoys)
    assert odd == SEED.answers.keys() | SEED.decoys | originals
    assert len(originals) == 5  # three duplicates and two genuine second loans


def test_the_answers_repair_the_ledger() -> None:
    for loan_id, answer in SEED.answers.items():
        repaired = BY_ID[loan_id].model_copy(update=answer)
        assert repaired != BY_ID[loan_id]
        assert repaired.matures_on > repaired.disbursed_on
        assert f"Sanctioned in {repaired.currency}." in repaired.note
        due = repaired.principal_minor + repaired.charges_minor - repaired.repaid_minor
        assert repaired.outstanding_minor == due


def test_decoys_are_correct_and_their_note_says_why() -> None:
    for loan_id in SEED.decoys:
        loan = BY_ID[loan_id]
        assert loan.outstanding_minor == loan.principal_minor + loan.charges_minor - loan.repaid_minor
        assert any(word in loan.note for word in ("foreign currency", "overpaid", "Bridge loan", "Second loan"))
