from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from quizapp.domain.entities import Answer, Quiz
from quizapp.domain.errors import DomainError, InvalidAnswerError

# Each tier starts at its lower bound (inclusive). Percentages are rounded to
# two decimals, so 19.99 falls in the first tier and 20.00 in the second.
PERFORMANCE_TIERS: tuple[tuple[float, str], ...] = (
    (0, "Keep practicing"),
    (20, "Getting there"),
    (40, "Halfway there"),
    (60, "Good work"),
    (80, "Excellent"),
)


@dataclass(frozen=True, slots=True)
class Score:
    correct: int
    total: int
    percentage: float


def pure_score(quiz: Quiz, answers: Sequence[Answer]) -> Score:
    correct_by_question: dict[UUID, UUID] = {
        question.id: question.correct_option_id for question in quiz.questions
    }
    options_by_question: dict[UUID, frozenset[UUID]] = {
        question.id: frozenset(option.id for option in question.options) for question in quiz.questions
    }

    answered: set[UUID] = set()
    correct = 0
    for answer in answers:
        if answer.question_id not in correct_by_question:
            raise InvalidAnswerError("answer references an unknown question")
        if answer.option_id not in options_by_question[answer.question_id]:
            raise InvalidAnswerError("answer option does not belong to its question")
        if answer.question_id in answered:
            raise InvalidAnswerError("question was answered more than once")
        answered.add(answer.question_id)
        if answer.option_id == correct_by_question[answer.question_id]:
            correct += 1

    total = len(quiz.questions)
    return Score(correct=correct, total=total, percentage=round(correct * 100 / total, 2))


def performance_message(percentage: float) -> str:
    if not 0 <= percentage <= 100:
        raise DomainError("percentage must be between 0 and 100")
    message = PERFORMANCE_TIERS[0][1]
    for lower_bound, tier_message in PERFORMANCE_TIERS:
        if percentage >= lower_bound:
            message = tier_message
    return message
