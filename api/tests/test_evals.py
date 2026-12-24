from pathlib import Path

import pytest
from evals.recorder import NotRecordedError, RecordedModel
from evals.run import UnfinishedError, examine, worse_than
from evals.scoring import Score, score
from evals.stand_in import StandIn

from rewindroom.config import Settings
from rewindroom.seed import make_seed

SEED = make_seed()


def repaired() -> dict[str, object]:
    return {loan.loan_id: loan.model_copy(update=SEED.answers.get(loan.loan_id, {})) for loan in SEED.loans}


def test_scores_of_known_ledgers() -> None:
    assert score(SEED, SEED.loans) == Score(errors=12, fixed=0, wrong_edits=0)
    assert score(SEED, list(repaired().values())) == Score(errors=12, fixed=12, wrong_edits=0)  # type: ignore[arg-type]


def test_a_changed_decoy_and_a_half_repair_are_wrong_edits() -> None:
    loans = {loan.loan_id: loan for loan in SEED.loans}
    decoy = min(SEED.decoys)
    half = next(i for i, answer in SEED.answers.items() if "disbursed_on" in answer)
    loans[decoy] = loans[decoy].model_copy(update={"outstanding_minor": 1})
    loans[half] = loans[half].model_copy(update={"disbursed_on": SEED.answers[half]["disbursed_on"]})
    assert score(SEED, list(loans.values())) == Score(errors=12, fixed=0, wrong_edits=2)


def test_either_copy_of_a_duplicate_may_stay_but_not_neither() -> None:
    copy, original = next((i, a["merged_into"]) for i, a in SEED.answers.items() if "merged_into" in a)
    loans = {loan.loan_id: loan for loan in SEED.loans}
    loans[original] = loans[original].model_copy(update={"status": "merged", "merged_into": copy})
    assert score(SEED, list(loans.values())) == Score(errors=12, fixed=1, wrong_edits=0)
    loans[copy] = loans[copy].model_copy(update={"status": "merged", "merged_into": original})
    assert score(SEED, list(loans.values())) == Score(errors=12, fixed=0, wrong_edits=2)


async def test_a_recording_gives_the_same_result_without_the_model(settings: Settings, tmp_path: Path) -> None:
    file = tmp_path / "recording.jsonl"
    first = await examine(settings, RecordedModel("m", file, StandIn()))
    again = await examine(settings, RecordedModel("m", file))
    assert first == again
    assert first.score == Score(errors=12, fixed=12, wrong_edits=0)


async def test_the_gate_notices_a_careless_agent(settings: Settings) -> None:
    good, bad = Score(errors=12, fixed=12, wrong_edits=0), (await examine(settings, StandIn(careless=True))).score
    assert bad.wrong_edits > 0
    assert worse_than(good, bad)
    assert worse_than(good, good) == []


async def test_an_unknown_request_stops_the_exam(settings: Settings, tmp_path: Path) -> None:
    model = RecordedModel("m", tmp_path / "empty.jsonl")
    with pytest.raises(NotRecordedError):
        await model.complete([], [])
    with pytest.raises(UnfinishedError):
        await examine(settings, model)
