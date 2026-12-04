import logging
import threading
from concurrent.futures import Executor
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from quizapp.application.ports import Clock
from quizapp.domain.notification import NotificationStatus
from quizapp.domain.scoring import performance_message
from quizapp.infrastructure.db.models import (
    AttemptRow,
    NotificationRow,
    QuizRow,
    UserRow,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class NotificationPayload:
    notification_id: UUID
    user_id: UUID
    email: str
    quiz_title: str
    correct: int
    total: int
    percentage: float
    message: str


class MockEmailSender:
    def __init__(self, fail: bool) -> None:
        self._fail = fail

    def send(self, payload: NotificationPayload) -> None:
        if self._fail:
            raise RuntimeError("mock email failure (MOCK_EMAIL_FAIL=true)")
        logger.info(
            "Mock email: user_id=%s email=%s quiz=%r score=%d/%d percentage=%.2f message=%r at=%s",
            payload.user_id,
            payload.email,
            payload.quiz_title,
            payload.correct,
            payload.total,
            payload.percentage,
            payload.message,
            datetime.now().isoformat(timespec="seconds"),
        )


class NotificationWorker:
    """Delivers outbox rows off the request path; safe to re-run because claims are conditional."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        sender: MockEmailSender,
        clock: Clock,
        executor: Executor,
        *,
        max_attempts: int,
        backoff_base_seconds: float,
        sending_ttl_seconds: int,
    ) -> None:
        self._session_factory = session_factory
        self._sender = sender
        self._clock = clock
        self._executor = executor
        self._max_attempts = max_attempts
        self._backoff_base_seconds = backoff_base_seconds
        self._sending_ttl = timedelta(seconds=sending_ttl_seconds)
        self._timers: set[threading.Timer] = set()
        self._lock = threading.Lock()
        self._closed = False

    def enqueue(self, notification_id: UUID) -> None:
        self._executor.submit(self._deliver, notification_id)

    def recover(self) -> int:
        """Startup sweep: release stale claims, then re-enqueue every due pending row."""
        now = self._clock.now()
        with self._session_factory() as session, session.begin():
            session.execute(
                update(NotificationRow)
                .where(
                    NotificationRow.status == NotificationStatus.SENDING.value,
                    NotificationRow.locked_at < now - self._sending_ttl,
                )
                .values(status=NotificationStatus.PENDING.value, locked_at=None)
            )
            due_ids = list(
                session.scalars(
                    select(NotificationRow.id).where(
                        NotificationRow.status == NotificationStatus.PENDING.value,
                        or_(NotificationRow.next_attempt_at.is_(None), NotificationRow.next_attempt_at <= now),
                    )
                )
            )
        for notification_id in due_ids:
            self.enqueue(notification_id)
        return len(due_ids)

    def shutdown(self) -> None:
        with self._lock:
            self._closed = True
            timers = list(self._timers)
            self._timers.clear()
        for timer in timers:
            timer.cancel()
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _deliver(self, notification_id: UUID) -> None:
        if not self._claim(notification_id):
            return
        try:
            payload = self._load_payload(notification_id)
            self._sender.send(payload)
        except Exception:
            logger.exception("Notification %s delivery failed", notification_id)
            self._record_failure(notification_id)
            return
        self._mark_sent(notification_id)

    def _claim(self, notification_id: UUID) -> bool:
        now = self._clock.now()
        with self._session_factory() as session, session.begin():
            result = session.execute(
                update(NotificationRow)
                .where(
                    NotificationRow.id == notification_id,
                    NotificationRow.status == NotificationStatus.PENDING.value,
                    or_(NotificationRow.next_attempt_at.is_(None), NotificationRow.next_attempt_at <= now),
                )
                .values(status=NotificationStatus.SENDING.value, locked_at=now)
            )
            return result.rowcount == 1

    def _load_payload(self, notification_id: UUID) -> NotificationPayload:
        with self._session_factory() as session:
            row = session.get(NotificationRow, notification_id)
            if row is None:
                raise LookupError(f"notification {notification_id} does not exist")
            attempt = session.get(AttemptRow, row.attempt_id)
            quiz = session.get(QuizRow, attempt.quiz_id) if attempt is not None else None
            user = session.get(UserRow, row.user_id)
            if attempt is None or quiz is None or user is None or attempt.score_percentage is None:
                raise LookupError(f"notification {notification_id} has no completed attempt")
            return NotificationPayload(
                notification_id=notification_id,
                user_id=user.id,
                email=user.email,
                quiz_title=quiz.title,
                correct=attempt.score_correct or 0,
                total=attempt.score_total or 0,
                percentage=attempt.score_percentage,
                message=performance_message(attempt.score_percentage),
            )

    def _mark_sent(self, notification_id: UUID) -> None:
        with self._session_factory() as session, session.begin():
            row = session.get(NotificationRow, notification_id)
            if row is not None:
                row.status = NotificationStatus.SENT.value
                row.locked_at = None
                row.next_attempt_at = None

    def _record_failure(self, notification_id: UUID) -> None:
        now = self._clock.now()
        retry_in: float | None = None
        with self._session_factory() as session, session.begin():
            row = session.get(NotificationRow, notification_id)
            if row is None:
                return
            row.attempts += 1
            row.locked_at = None
            if row.attempts >= self._max_attempts:
                row.status = NotificationStatus.FAILED.value
                row.next_attempt_at = None
            else:
                retry_in = self._backoff_base_seconds * (2 ** (row.attempts - 1))
                row.status = NotificationStatus.PENDING.value
                row.next_attempt_at = now + timedelta(seconds=retry_in)
        if retry_in is not None:
            self._schedule(notification_id, retry_in)

    def _schedule(self, notification_id: UUID, delay_seconds: float) -> None:
        with self._lock:
            if self._closed:
                return
            timer = threading.Timer(delay_seconds, self._fire, args=(notification_id,))
            timer.daemon = True
            self._timers.add(timer)
            timer.start()

    def _fire(self, notification_id: UUID) -> None:
        with self._lock:
            self._timers = {timer for timer in self._timers if timer.is_alive()}
            if self._closed:
                return
        try:
            self.enqueue(notification_id)
        except RuntimeError:
            logger.warning("Executor closed before retry of notification %s", notification_id)
