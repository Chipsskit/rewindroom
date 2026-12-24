"""What people did since the agent last looked, in words for the model."""

from collections.abc import Sequence

from rewindroom.models import Corrected, Event, LedgerRow, Rewound


def people_acted(events: Sequence[Event]) -> bool:
    return any(isinstance(event, Corrected | Rewound) for event in events)


def write_news(events: Sequence[Event], edited: Sequence[LedgerRow]) -> str | None:
    """`edited` holds the rows with a person's edit the agent has not heard of. Undone edits are not in it."""
    parts = []
    undone = sorted({c.after.loan.loan_id for e in events if isinstance(e, Rewound) for c in e.changes})
    if any(isinstance(event, Rewound) for event in events):
        parts.append("A person rewound the ledger to an earlier step.")
        if undone:
            parts.append(
                f"Changes to these loans were undone: {', '.join(undone)}. "
                "Read the evidence again before you repeat one of them."
            )
    if edited:
        ids = ", ".join(sorted(row.loan.loan_id for row in edited))
        parts.append(f"A person edited these loans: {ids}. Leave them as they are.")
    return " ".join(parts) or None
