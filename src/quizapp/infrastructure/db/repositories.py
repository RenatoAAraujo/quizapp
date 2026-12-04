from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from quizapp.application.models import UserStats
from quizapp.domain.attempt import Attempt, AttemptStatus
from quizapp.domain.entities import Answer, Option, Question, Quiz
from quizapp.domain.notification import Notification, NotificationStatus
from quizapp.domain.scoring import Score
from quizapp.domain.user import Role, User
from quizapp.infrastructure.db.models import (
    AttemptAnswerRow,
    AttemptRow,
    NotificationRow,
    OptionRow,
    QuestionRow,
    QuizRow,
    UserRow,
)


class SqlUserRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, user_id: UUID) -> User | None:
        row = self._session.get(UserRow, user_id)
        return _user_to_domain(row) if row is not None else None

    def get_by_email(self, email: str) -> User | None:
        row = self._session.scalar(select(UserRow).where(UserRow.email == email))
        return _user_to_domain(row) if row is not None else None

    def add(self, user: User) -> None:
        self._session.add(
            UserRow(
                id=user.id,
                email=user.email,
                password_hash=user.password_hash,
                role=user.role.value,
            )
        )


class SqlQuizRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, quiz_id: UUID) -> Quiz | None:
        row = self._session.scalar(_quiz_query().where(QuizRow.id == quiz_id))
        return _quiz_to_domain(row) if row is not None else None

    def list_page(self, page: int, page_size: int) -> tuple[list[Quiz], int]:
        total = self._session.scalar(select(func.count()).select_from(QuizRow)) or 0
        rows = self._session.scalars(
            _quiz_query()
            .order_by(QuizRow.title, QuizRow.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
        return [_quiz_to_domain(row) for row in rows], total

    def existing_titles(self) -> set[str]:
        return set(self._session.scalars(select(QuizRow.title)))

    def add(self, quiz: Quiz) -> None:
        self._session.add(
            QuizRow(
                id=quiz.id,
                title=quiz.title,
                questions=[
                    QuestionRow(
                        id=question.id,
                        position=q_index,
                        text=question.text,
                        explanation=question.explanation,
                        options=[
                            OptionRow(
                                id=option.id,
                                position=o_index,
                                text=option.text,
                                is_correct=option.is_correct,
                            )
                            for o_index, option in enumerate(question.options)
                        ],
                    )
                    for q_index, question in enumerate(quiz.questions)
                ],
            )
        )


class SqlAttemptRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, attempt_id: UUID, user_id: UUID) -> Attempt | None:
        row = self._session.scalar(
            _attempt_query().where(AttemptRow.id == attempt_id, AttemptRow.user_id == user_id)
        )
        return _attempt_to_domain(row) if row is not None else None

    def get_for_update(self, attempt_id: UUID, user_id: UUID) -> Attempt | None:
        # Filtering by owner means another user's attempt looks like a missing one.
        stmt = (
            _attempt_query()
            .where(AttemptRow.id == attempt_id, AttemptRow.user_id == user_id)
            .with_for_update()
        )
        row = self._session.scalar(stmt)
        return _attempt_to_domain(row) if row is not None else None

    def add(self, attempt: Attempt) -> None:
        self._session.add(
            AttemptRow(
                id=attempt.id,
                user_id=attempt.user_id,
                quiz_id=attempt.quiz_id,
                started_at=attempt.started_at,
                status=attempt.status.value,
            )
        )

    def save(self, attempt: Attempt) -> None:
        row = self._session.scalar(_attempt_query().where(AttemptRow.id == attempt.id))
        if row is None:
            raise LookupError(f"attempt {attempt.id} does not exist")
        row.status = attempt.status.value
        row.completed_at = attempt.completed_at
        if attempt.score is not None:
            row.score_correct = attempt.score.correct
            row.score_total = attempt.score.total
            row.score_percentage = attempt.score.percentage
        stored_question_ids = {answer.question_id for answer in row.answers}
        for answer in attempt.answers:
            if answer.question_id not in stored_question_ids:
                row.answers.append(
                    AttemptAnswerRow(question_id=answer.question_id, option_id=answer.option_id)
                )

    def list_for_user(self, user_id: UUID, page: int, page_size: int) -> tuple[list[Attempt], int]:
        total = (
            self._session.scalar(
                select(func.count(AttemptRow.id)).where(AttemptRow.user_id == user_id)
            )
            or 0
        )
        rows = self._session.scalars(
            _attempt_query()
            .where(AttemptRow.user_id == user_id)
            .order_by(AttemptRow.started_at.desc(), AttemptRow.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
        return [_attempt_to_domain(row) for row in rows], total

    def stats_for_user(self, user_id: UUID) -> UserStats:
        completed, average, best = self._session.execute(
            select(
                func.count(AttemptRow.id),
                func.avg(AttemptRow.score_percentage),
                func.max(AttemptRow.score_percentage),
            ).where(
                AttemptRow.user_id == user_id,
                AttemptRow.status == AttemptStatus.COMPLETED.value,
            )
        ).one()
        return UserStats(
            completed=completed,
            average_percentage=round(float(average or 0.0), 2),
            best_percentage=float(best or 0.0),
        )


class SqlNotificationOutbox:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, notification: Notification) -> None:
        self._session.add(
            NotificationRow(
                id=notification.id,
                attempt_id=notification.attempt_id,
                user_id=notification.user_id,
                created_at=notification.created_at,
                status=NotificationStatus.PENDING.value,
                attempts=0,
            )
        )


def _quiz_query():
    return select(QuizRow).options(
        selectinload(QuizRow.questions).selectinload(QuestionRow.options)
    )


def _attempt_query():
    return select(AttemptRow).options(selectinload(AttemptRow.answers))


def _user_to_domain(row: UserRow) -> User:
    return User(
        id=row.id,
        email=row.email,
        password_hash=row.password_hash,
        role=Role(row.role),
    )


def _quiz_to_domain(row: QuizRow) -> Quiz:
    return Quiz(
        id=row.id,
        title=row.title,
        questions=tuple(_question_to_domain(question) for question in row.questions),
    )


def _question_to_domain(row: QuestionRow) -> Question:
    return Question(
        id=row.id,
        text=row.text,
        explanation=row.explanation,
        options=tuple(
            Option(id=option.id, text=option.text, is_correct=option.is_correct)
            for option in row.options
        ),
    )


def _attempt_to_domain(row: AttemptRow) -> Attempt:
    score = None
    if row.score_correct is not None and row.score_total is not None and row.score_percentage is not None:
        score = Score(
            correct=row.score_correct,
            total=row.score_total,
            percentage=row.score_percentage,
        )
    return Attempt(
        id=row.id,
        user_id=row.user_id,
        quiz_id=row.quiz_id,
        started_at=row.started_at,
        status=AttemptStatus(row.status),
        answers=tuple(
            Answer(question_id=answer.question_id, option_id=answer.option_id)
            for answer in row.answers
        ),
        score=score,
        completed_at=row.completed_at,
    )
