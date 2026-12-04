from dataclasses import dataclass
from uuid import UUID

from quizapp.domain.attempt import Attempt
from quizapp.domain.entities import Quiz
from quizapp.domain.notification import NotificationStatus


@dataclass(frozen=True, slots=True)
class Page[T]:
    items: list[T]
    page: int
    page_size: int
    total: int


@dataclass(frozen=True, slots=True)
class UserStats:
    completed: int
    average_percentage: float
    best_percentage: float


@dataclass(frozen=True, slots=True)
class SubmitResult:
    attempt: Attempt
    quiz: Quiz
    message: str
    notification_id: UUID
    notification_status: NotificationStatus
