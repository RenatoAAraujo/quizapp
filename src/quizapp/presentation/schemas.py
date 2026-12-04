from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# Requests reject unknown fields. Passwords are not stripped, so no str_strip_whitespace.
class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Response(BaseModel):
    model_config = ConfigDict(frozen=True)


class RegisterRequest(_Request):
    email: EmailStr
    password: Annotated[str, Field(min_length=12, max_length=128)]


class LoginRequest(_Request):
    email: Annotated[str, Field(min_length=3, max_length=320)]
    password: Annotated[str, Field(min_length=1, max_length=128)]


class OptionInput(_Request):
    text: Annotated[str, Field(min_length=1, max_length=500)]
    is_correct: bool = False


class QuestionInput(_Request):
    text: Annotated[str, Field(min_length=1, max_length=1000)]
    explanation: Annotated[str, Field(max_length=1000)] = ""
    options: Annotated[list[OptionInput], Field(min_length=2, max_length=10)]


class QuizCreateRequest(_Request):
    title: Annotated[str, Field(min_length=1, max_length=200)]
    questions: Annotated[list[QuestionInput], Field(min_length=1, max_length=50)]


class AttemptCreateRequest(_Request):
    quiz_id: UUID


class AnswerInput(_Request):
    question_id: UUID
    option_id: UUID


class SubmitRequest(_Request):
    answers: Annotated[list[AnswerInput], Field(max_length=50)]


class PageQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


# Public responses never include is_correct, correct_option_id, or explanation.
class OptionPublic(_Response):
    id: UUID
    text: str


class QuestionPublic(_Response):
    id: UUID
    text: str
    options: list[OptionPublic]


class QuizSummary(_Response):
    id: UUID
    title: str
    question_count: int


class QuizPublic(_Response):
    id: UUID
    title: str
    questions: list[QuestionPublic]


class AttemptStarted(_Response):
    attempt_id: UUID
    quiz: QuizPublic
    started_at: datetime


class ScorePublic(_Response):
    correct: int
    total: int
    percentage: float


class AttemptSummary(_Response):
    attempt_id: UUID
    quiz_id: UUID
    status: str
    started_at: datetime
    completed_at: datetime | None
    score: ScorePublic | None


class PageResponse[T](_Response):
    items: list[T]
    page: int
    page_size: int
    total: int


class UserPublic(_Response):
    id: UUID
    email: str
    role: str


class TokenResponse(_Response):
    access_token: str
    token_type: Literal["bearer"] = "bearer"


class StatsResponse(_Response):
    completed: int
    average_percentage: float
    best_percentage: float


# Result responses are only returned for completed attempts, so the answer key is allowed.
class BreakdownItem(_Response):
    question_id: UUID
    question_text: str
    selected_option_id: UUID | None
    correct_option_id: UUID
    is_correct: bool
    explanation: str


class AttemptResult(_Response):
    attempt_id: UUID
    quiz_id: UUID
    quiz_title: str
    status: str
    started_at: datetime
    completed_at: datetime | None
    score: ScorePublic
    message: str
    breakdown: list[BreakdownItem]


class NotificationStatusOut(_Response):
    id: UUID
    status: str


class SubmitResponse(AttemptResult):
    notification: NotificationStatusOut
