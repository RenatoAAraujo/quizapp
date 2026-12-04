from collections.abc import Callable
from typing import Any
from uuid import uuid4

from quizapp.application.models import Page, SubmitResult, UserStats
from quizapp.domain.attempt import Attempt
from quizapp.domain.entities import Option, Question, Quiz
from quizapp.domain.scoring import performance_message
from quizapp.domain.user import User
from quizapp.presentation.schemas import (
    AttemptResult,
    AttemptStarted,
    AttemptSummary,
    BreakdownItem,
    NotificationStatusOut,
    OptionPublic,
    PageResponse,
    QuestionPublic,
    QuizCreateRequest,
    QuizPublic,
    QuizSummary,
    ScorePublic,
    StatsResponse,
    SubmitResponse,
    UserPublic,
)


def quiz_summary(quiz: Quiz) -> QuizSummary:
    return QuizSummary(id=quiz.id, title=quiz.title, question_count=len(quiz.questions))


def quiz_public(quiz: Quiz) -> QuizPublic:
    return QuizPublic(
        id=quiz.id,
        title=quiz.title,
        questions=[
            QuestionPublic(
                id=question.id,
                text=question.text,
                options=[OptionPublic(id=option.id, text=option.text) for option in question.options],
            )
            for question in quiz.questions
        ],
    )


def attempt_started(attempt: Attempt, quiz: Quiz) -> AttemptStarted:
    return AttemptStarted(attempt_id=attempt.id, quiz=quiz_public(quiz), started_at=attempt.started_at)


def attempt_summary(attempt: Attempt) -> AttemptSummary:
    score = None
    if attempt.score is not None:
        score = ScorePublic(
            correct=attempt.score.correct,
            total=attempt.score.total,
            percentage=attempt.score.percentage,
        )
    return AttemptSummary(
        attempt_id=attempt.id,
        quiz_id=attempt.quiz_id,
        status=attempt.status.value,
        started_at=attempt.started_at,
        completed_at=attempt.completed_at,
        score=score,
    )


def attempt_result(attempt: Attempt, quiz: Quiz, message: str | None = None) -> AttemptResult:
    if attempt.score is None:
        raise RuntimeError("only completed attempts have a result")
    selected = {answer.question_id: answer.option_id for answer in attempt.answers}
    breakdown = [_breakdown_item(question, selected.get(question.id)) for question in quiz.questions]
    return AttemptResult(
        attempt_id=attempt.id,
        quiz_id=quiz.id,
        quiz_title=quiz.title,
        status=attempt.status.value,
        started_at=attempt.started_at,
        completed_at=attempt.completed_at,
        score=ScorePublic(
            correct=attempt.score.correct,
            total=attempt.score.total,
            percentage=attempt.score.percentage,
        ),
        message=message or performance_message(attempt.score.percentage),
        breakdown=breakdown,
    )


def submit_response(result: SubmitResult) -> SubmitResponse:
    base = attempt_result(result.attempt, result.quiz, message=result.message)
    return SubmitResponse(
        **base.model_dump(),
        notification=NotificationStatusOut(
            id=result.notification_id,
            status=result.notification_status.value,
        ),
    )


def user_public(user: User) -> UserPublic:
    return UserPublic(id=user.id, email=user.email, role=user.role.value)


def stats_response(stats: UserStats) -> StatsResponse:
    return StatsResponse(
        completed=stats.completed,
        average_percentage=stats.average_percentage,
        best_percentage=stats.best_percentage,
    )


def page_response[T, U](page: Page[T], to_item: Callable[[T], U]) -> PageResponse[U]:
    return PageResponse(
        items=[to_item(item) for item in page.items],
        page=page.page,
        page_size=page.page_size,
        total=page.total,
    )


def quiz_from_request(body: QuizCreateRequest) -> Quiz:
    questions = tuple(
        Question(
            id=uuid4(),
            text=question.text,
            explanation=question.explanation,
            options=tuple(
                Option(id=uuid4(), text=option.text, is_correct=option.is_correct)
                for option in question.options
            ),
        )
        for question in body.questions
    )
    return Quiz(id=uuid4(), title=body.title, questions=questions)


def _breakdown_item(question: Question, selected_option_id: Any) -> BreakdownItem:
    correct_option_id = question.correct_option_id
    return BreakdownItem(
        question_id=question.id,
        question_text=question.text,
        selected_option_id=selected_option_id,
        correct_option_id=correct_option_id,
        is_correct=selected_option_id == correct_option_id,
        explanation=question.explanation,
    )
