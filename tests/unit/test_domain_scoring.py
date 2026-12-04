from collections.abc import Callable
from uuid import UUID, uuid4

import pytest

from quizapp.domain.entities import Answer, Option, Question, Quiz
from quizapp.domain.errors import DomainError, InvalidAnswerError, InvalidQuizError
from quizapp.domain.scoring import Score, performance_message, pure_score


def build_quiz(size: int) -> Quiz:
    questions = tuple(
        Question(
            id=uuid4(),
            text=f"Question {index}",
            options=(
                Option(id=uuid4(), text="right", is_correct=True),
                Option(id=uuid4(), text="wrong"),
            ),
        )
        for index in range(size)
    )
    return Quiz(id=uuid4(), title="Sample", questions=questions)


def answers_for(quiz: Quiz, correct: int, wrong: int = 0) -> list[Answer]:
    answers: list[Answer] = []
    for index, question in enumerate(quiz.questions[: correct + wrong]):
        if index < correct:
            option_id = question.correct_option_id
        else:
            option_id = next(option.id for option in question.options if not option.is_correct)
        answers.append(Answer(question_id=question.id, option_id=option_id))
    return answers


@pytest.mark.parametrize(
    ("size", "correct", "wrong", "expected_percentage"),
    [
        (5, 5, 0, 100.0),
        (5, 0, 5, 0.0),
        (5, 0, 0, 0.0),
        (5, 3, 0, 60.0),
        (5, 2, 2, 40.0),
        (3, 1, 0, 33.33),
        (3, 2, 0, 66.67),
    ],
)
def test_pure_score_counts_unanswered_as_wrong(
    size: int, correct: int, wrong: int, expected_percentage: float
) -> None:
    quiz = build_quiz(size)

    score = pure_score(quiz, answers_for(quiz, correct, wrong))

    assert score == Score(correct=correct, total=size, percentage=expected_percentage)


@pytest.mark.parametrize(
    ("correct", "expected_message"),
    [
        (0, "Keep practicing"),
        (19, "Keep practicing"),
        (20, "Getting there"),
        (39, "Getting there"),
        (40, "Halfway there"),
        (59, "Halfway there"),
        (60, "Good work"),
        (79, "Good work"),
        (80, "Excellent"),
        (100, "Excellent"),
    ],
)
def test_performance_message_tier_boundaries(correct: int, expected_message: str) -> None:
    quiz = build_quiz(100)
    score = pure_score(quiz, answers_for(quiz, correct))

    assert performance_message(score.percentage) == expected_message


@pytest.mark.parametrize(
    ("percentage", "expected_message"),
    [
        (19.99, "Keep practicing"),
        (20.0, "Getting there"),
        (39.99, "Getting there"),
        (40.0, "Halfway there"),
        (59.99, "Halfway there"),
        (60.0, "Good work"),
        (79.99, "Good work"),
        (80.0, "Excellent"),
    ],
)
def test_performance_message_rounded_percentages(percentage: float, expected_message: str) -> None:
    assert performance_message(percentage) == expected_message


def test_performance_message_rejects_out_of_range() -> None:
    with pytest.raises(DomainError):
        performance_message(100.01)


def _unknown_question(quiz: Quiz) -> list[Answer]:
    return [Answer(question_id=uuid4(), option_id=quiz.questions[0].correct_option_id)]


def _foreign_option(quiz: Quiz) -> list[Answer]:
    other = build_quiz(1)
    return [Answer(question_id=quiz.questions[0].id, option_id=other.questions[0].correct_option_id)]


def _duplicate_answer(quiz: Quiz) -> list[Answer]:
    answer = Answer(question_id=quiz.questions[0].id, option_id=quiz.questions[0].correct_option_id)
    return [answer, answer]


@pytest.mark.parametrize("build_answers", [_unknown_question, _foreign_option, _duplicate_answer])
def test_pure_score_rejects_invalid_answers(build_answers: Callable[[Quiz], list[Answer]]) -> None:
    quiz = build_quiz(3)

    with pytest.raises(InvalidAnswerError):
        pure_score(quiz, build_answers(quiz))


def _option(is_correct: bool) -> Option:
    return Option(id=uuid4(), text="option", is_correct=is_correct)


@pytest.mark.parametrize(
    "build_quiz_under_test",
    [
        lambda: Question(id=uuid4(), text="one option", options=(_option(True),)),
        lambda: Question(id=uuid4(), text="no correct", options=(_option(False), _option(False))),
        lambda: Question(id=uuid4(), text="two correct", options=(_option(True), _option(True))),
        lambda: Quiz(id=uuid4(), title="empty", questions=()),
    ],
)
def test_invalid_entities_are_rejected(build_quiz_under_test: Callable[[], object]) -> None:
    with pytest.raises(InvalidQuizError):
        build_quiz_under_test()


def test_option_ids_must_be_unique_within_question() -> None:
    shared_id: UUID = uuid4()
    with pytest.raises(InvalidQuizError):
        Question(
            id=uuid4(),
            text="duplicate ids",
            options=(Option(id=shared_id, text="a", is_correct=True), Option(id=shared_id, text="b")),
        )
