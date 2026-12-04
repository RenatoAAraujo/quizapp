from dataclasses import dataclass
from uuid import UUID

from quizapp.domain.errors import InvalidQuizError


@dataclass(frozen=True, slots=True)
class Option:
    id: UUID
    text: str
    is_correct: bool = False


@dataclass(frozen=True, slots=True)
class Question:
    id: UUID
    text: str
    options: tuple[Option, ...]
    explanation: str = ""

    def __post_init__(self) -> None:
        if len(self.options) < 2:
            raise InvalidQuizError("question needs at least two options")
        if sum(option.is_correct for option in self.options) != 1:
            raise InvalidQuizError("question needs exactly one correct option")
        if len({option.id for option in self.options}) != len(self.options):
            raise InvalidQuizError("option ids must be unique within a question")

    @property
    def correct_option_id(self) -> UUID:
        return next(option.id for option in self.options if option.is_correct)


@dataclass(frozen=True, slots=True)
class Quiz:
    id: UUID
    title: str
    questions: tuple[Question, ...]

    def __post_init__(self) -> None:
        if not self.questions:
            raise InvalidQuizError("quiz needs at least one question")
        if len({question.id for question in self.questions}) != len(self.questions):
            raise InvalidQuizError("question ids must be unique within a quiz")


@dataclass(frozen=True, slots=True)
class Answer:
    question_id: UUID
    option_id: UUID
