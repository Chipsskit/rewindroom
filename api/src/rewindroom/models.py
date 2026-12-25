"""The shapes that travel: loans, events and requests. The TypeScript types are generated from these."""

from datetime import date, datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

Currency = Literal["INR", "USD", "SGD", "EUR"]
LoanStatus = Literal["active", "merged"]
RunStatus = Literal["running", "paused", "finished"]
PauseReason = Literal["requested", "server_restarted", "model_unavailable", "quota_exhausted", "internal_error"]
Role = Literal["operator", "viewer"]


class Loan(BaseModel):
    """One line of the ledger. Amounts are whole paise or cents."""

    loan_id: str
    borrower: str
    branch: str
    currency: Currency
    principal_minor: int
    charges_minor: int
    repaid_minor: int
    outstanding_minor: int
    disbursed_on: date
    matures_on: date
    status: LoanStatus = "active"
    merged_into: str | None = None
    note: str


class LoanPatch(BaseModel):
    """The fields that may change. A field that is left out, or null, stays as it is."""

    model_config = ConfigDict(extra="forbid")

    currency: Currency | None = None
    outstanding_minor: int | None = Field(default=None, ge=-(10**15), le=10**15)  # exact in JavaScript too
    disbursed_on: date | None = None
    matures_on: date | None = None
    status: Literal["active"] | None = Field(default=None, description="Reopens a loan that was merged.")

    @model_validator(mode="after")
    def _changes_something(self) -> Self:
        if not self.model_dump(exclude_none=True):
            raise ValueError("name at least one field to change")
        return self

    def apply(self, loan: Loan) -> Loan:
        changes = self.model_dump(exclude_none=True)
        if self.status == "active":
            changes["merged_into"] = None
        return loan.model_copy(update=changes)


class LedgerRow(BaseModel):
    loan: Loan
    version: int
    person_seq: int | None = Field(description="The newest person's edit that this row still contains.")


class RowChange(BaseModel):
    """Full rows, so undoing any change is putting `before` back."""

    before: LedgerRow
    after: LedgerRow


# --- Events ------------------------------------------------------------------------------------


class Actor(BaseModel):
    id: UUID
    name: str


class _Event(BaseModel):
    seq: int
    created_at: datetime
    actor: Actor | None = Field(description="Null means the agent.")
    agent_step_id: UUID | None = Field(description="The agent step whose memory belongs to this moment.")


class RunStarted(_Event):
    type: Literal["run_started"]
    loans: int


class StepFinished(_Event):
    type: Literal["step_finished"]
    step_id: UUID
    tool: str
    arguments: dict[str, Any]
    result: str
    changes: list[RowChange]


class Corrected(_Event):
    type: Literal["corrected"]
    changes: list[RowChange]
    through: Literal["mcp"] | None = Field(default=None, description="Set when a person's own AI tool did it.")
    reason: str | None = Field(default=None, description="The evidence. Only AI tools have to give one.")


class Rewound(_Event):
    type: Literal["rewound"]
    to_seq: int
    changes: list[RowChange]
    kept: list[str] = Field(description="Loans that a person had edited and the Operator chose to keep.")


class PauseRequested(_Event):
    type: Literal["pause_requested"]


class NextStep(BaseModel):
    """What the agent was about to do. It is information, not a question: nobody has to agree to it."""

    tool: str
    arguments: dict[str, Any]


class Paused(_Event):
    type: Literal["paused"]
    reason: PauseReason
    next_step: NextStep | None


class Resumed(_Event):
    type: Literal["resumed"]


class RunFinished(_Event):
    type: Literal["run_finished"]
    reason: Literal["done", "step_limit"]
    summary: str


Event = Annotated[
    RunStarted | StepFinished | Corrected | Rewound | PauseRequested | Paused | Resumed | RunFinished,
    Field(discriminator="type"),
]
event_adapter: TypeAdapter[Event] = TypeAdapter(Event)


def changes_of(event: Event) -> list[RowChange]:
    """The rows an event changed. Most kinds of events change none."""
    return event.changes if isinstance(event, StepFinished | Corrected | Rewound) else []


# --- Requests and answers ----------------------------------------------------------------------


class User(BaseModel):
    id: UUID
    name: str
    role: Role


class SignIn(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class Session(BaseModel):
    token: str
    expires_at: datetime
    user: User


class RunView(BaseModel):
    """Everything a screen needs to start. Later events are applied on top of `head_seq`."""

    id: UUID
    status: RunStatus
    pause_requested: bool = Field(description="Someone pressed Pause and the current step is still finishing.")
    head_seq: int
    model: str = Field(description="What decides the agent's steps. The screen shows it.")
    created_at: datetime
    rows: list[LedgerRow]


class CorrectionRequest(BaseModel):
    loan_id: str
    expected_version: int = Field(description="The version on the person's screen.")
    patch: LoanPatch


class Resolution(BaseModel):
    loan_id: str
    action: Literal["keep", "restore"] = Field(description="Keep the person's edit, or restore the older row.")


class RewindRequest(BaseModel):
    to_seq: int = Field(ge=1, description="The ledger returns to the moment right after this event.")
    head_seq: int = Field(description="The newest event on the Operator's screen.")
    resolutions: list[Resolution] = []
