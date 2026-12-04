from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class NotificationStatus(StrEnum):
    PENDING = "pending"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class Notification:
    id: UUID
    attempt_id: UUID
    user_id: UUID
    created_at: datetime
    status: NotificationStatus = NotificationStatus.PENDING
    attempts: int = 0
