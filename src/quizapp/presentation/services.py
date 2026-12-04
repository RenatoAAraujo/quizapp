from collections.abc import Callable
from dataclasses import dataclass
from typing import cast
from uuid import UUID

from flask import current_app

from quizapp.application.use_cases import (
    CreateQuiz,
    GetAttempt,
    GetQuiz,
    GetStats,
    ListHistory,
    ListQuizzes,
    LoginUser,
    RegisterUser,
    StartAttempt,
    SubmitAttempt,
)
from quizapp.domain.user import User

SERVICES_KEY = "quizapp.services"


@dataclass(frozen=True, slots=True)
class Services:
    register_user: RegisterUser
    login_user: LoginUser
    list_quizzes: ListQuizzes
    get_quiz: GetQuiz
    create_quiz: CreateQuiz
    start_attempt: StartAttempt
    submit_attempt: SubmitAttempt
    get_attempt: GetAttempt
    list_history: ListHistory
    get_stats: GetStats
    verify_token: Callable[[str], UUID]
    load_user: Callable[[UUID], User | None]


def get_services() -> Services:
    return cast(Services, current_app.extensions[SERVICES_KEY])
