from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from quizapp.domain.entities import Answer
from quizapp.domain.errors import AttemptAlreadyCompletedError
from quizapp.domain.scoring import Score


class AttemptStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


@dataclass(frozen=True, slots=True)
class Attempt:
    id: UUID
    user_id: UUID
    quiz_id: UUID
    started_at: datetime
    status: AttemptStatus = AttemptStatus.IN_PROGRESS
    answers: tuple[Answer, ...] = ()
    score: Score | None = None
    completed_at: datetime | None = None

    @property
    def is_completed(self) -> bool:
        return self.status is AttemptStatus.COMPLETED

    def complete(self, answers: Sequence[Answer], score: Score, now: datetime) -> Attempt:
        if self.is_completed:
            raise AttemptAlreadyCompletedError("attempt is already completed")
        return replace(
            self,
            status=AttemptStatus.COMPLETED,
            answers=tuple(answers),
            score=score,
            completed_at=now,
        )
