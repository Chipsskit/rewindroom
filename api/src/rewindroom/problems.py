"""Every error the API can return, told apart by `code`. The page switches on the code, never on a message."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from rewindroom.models import LedgerRow, RunStatus


class NotSignedIn(BaseModel):
    code: Literal["NOT_SIGNED_IN"] = "NOT_SIGNED_IN"
    message: str = "Sign in first."


class NotAllowed(BaseModel):
    code: Literal["NOT_ALLOWED"] = "NOT_ALLOWED"
    message: str = "Only an Operator can do this."


class NotFound(BaseModel):
    code: Literal["NOT_FOUND"] = "NOT_FOUND"
    message: str


class FieldProblem(BaseModel):
    path: str
    message: str


class InvalidInput(BaseModel):
    code: Literal["INVALID_INPUT"] = "INVALID_INPUT"
    message: str
    fields: list[FieldProblem] = []


class VersionConflict(BaseModel):
    code: Literal["VERSION_CONFLICT"] = "VERSION_CONFLICT"
    message: str
    changed_by: str
    current: LedgerRow


class StaleView(BaseModel):
    code: Literal["STALE_VIEW"] = "STALE_VIEW"
    message: str = "Something happened since your screen was updated. Look again before you rewind."
    head_seq: int


class RunNotPaused(BaseModel):
    code: Literal["RUN_NOT_PAUSED"] = "RUN_NOT_PAUSED"
    message: str = "Pause the run first."
    status: RunStatus


class RowConflict(BaseModel):
    loan_id: str
    edited_by: str
    edited_at: datetime
    current: LedgerRow
    target: LedgerRow


class RewindConflict(BaseModel):
    code: Literal["REWIND_CONFLICT"] = "REWIND_CONFLICT"
    message: str = "People edited these loans after that step. Choose what to keep."
    conflicts: list[RowConflict]


class QuotaExhausted(BaseModel):
    code: Literal["QUOTA_EXHAUSTED"] = "QUOTA_EXHAUSTED"
    message: str


Problem = (
    NotSignedIn
    | NotAllowed
    | NotFound
    | InvalidInput
    | VersionConflict
    | StaleView
    | RunNotPaused
    | RewindConflict
    | QuotaExhausted
)
RewindRefused = Annotated[StaleView | RunNotPaused | RewindConflict, Field(discriminator="code")]

STATUS: dict[type[BaseModel], int] = {
    NotSignedIn: 401,
    NotAllowed: 403,
    NotFound: 404,
    InvalidInput: 422,
    VersionConflict: 409,
    StaleView: 409,
    RunNotPaused: 409,
    RewindConflict: 409,
    QuotaExhausted: 429,
}


class ProblemError(Exception):
    """Raise it anywhere. The app turns it into the matching answer."""

    def __init__(self, problem: Problem) -> None:
        super().__init__(problem.message)
        self.problem = problem
