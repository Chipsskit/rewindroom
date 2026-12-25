"""The Python half of the shared history. The TypeScript half is web/src/room/state.test.ts."""

import json

from rewindroom.models import LedgerRow, changes_of, event_adapter
from tests.shared_history import FILE


def test_replaying_the_events_gives_every_saved_ledger() -> None:
    history = json.loads(FILE.read_text(encoding="utf-8"))
    start = {row["loan"]["loan_id"]: LedgerRow(**row) for row in history["start"]}
    rows, after = dict(start), {}
    for raw in history["events"]:
        event = event_adapter.validate_python(raw)
        for change in changes_of(event):
            assert rows[change.after.loan.loan_id] == change.before
            rows[change.after.loan.loan_id] = change.after
        after[event.seq] = [row for loan_id, row in rows.items() if row != start[loan_id]]
    assert len(history["after"]) >= 10
    for moment in history["after"]:
        assert after[moment["seq"]] == [LedgerRow(**row) for row in moment["rows"]]
