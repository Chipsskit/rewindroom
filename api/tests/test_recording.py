"""The first screen's recording has to fit today's code. If this fails, run `make capture-run`."""

import json

from evals.capture import FILE
from evals.run import DEMO_SEED
from evals.scoring import score
from pydantic import TypeAdapter

from rewindroom.models import Corrected, Event, LedgerRow, Loan, Rewound, RunFinished, StepFinished
from rewindroom.seed import make_seed


def test_the_recording_replays_to_the_score_it_claims() -> None:
    saved = json.loads(FILE.read_text(encoding="utf-8"))
    seed = make_seed(DEMO_SEED)
    loans = [Loan.model_validate(dict(zip(saved["fields"], values, strict=True))) for values in saved["loans"]]
    assert loans == seed.loans

    events = TypeAdapter(list[Event]).validate_python(saved["events"])
    assert [event.seq for event in events] == list(range(1, len(events) + 1))
    rows = {loan.loan_id: LedgerRow(loan=loan, version=1, person_seq=None) for loan in loans}
    for event in events:
        if isinstance(event, StepFinished | Corrected | Rewound):
            for change in event.changes:
                loan_id = change.before.loan.loan_id
                assert change.before == rows[loan_id]
                rows[loan_id] = change.after

    result = score(seed, [row.loan for row in rows.values()])
    assert saved["score"] == {"errors": result.errors, "fixed": result.fixed, "wrong_edits": result.wrong_edits}
    assert isinstance(events[-1], RunFinished)
    assert any(isinstance(event, Rewound) and event.kept for event in events), "it should show a kept correction"
