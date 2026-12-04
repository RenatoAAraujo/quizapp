from uuid import UUID

from flask import Blueprint

from quizapp.domain.entities import Answer
from quizapp.presentation.auth import current_user, login_required
from quizapp.presentation.http import json_body, respond
from quizapp.presentation.mappers import (
    attempt_result,
    attempt_started,
    submit_response,
)
from quizapp.presentation.schemas import AttemptCreateRequest, SubmitRequest
from quizapp.presentation.services import get_services

bp = Blueprint("attempts", __name__, url_prefix="/attempts")


@bp.post("")
@login_required
def start_attempt() -> tuple:
    body = AttemptCreateRequest.model_validate(json_body())
    attempt, quiz = get_services().start_attempt.execute(current_user().id, body.quiz_id)
    return respond(attempt_started(attempt, quiz), 201)


@bp.get("/<uuid:attempt_id>")
@login_required
def get_attempt(attempt_id: UUID) -> tuple:
    attempt, quiz = get_services().get_attempt.execute(current_user().id, attempt_id)
    return respond(attempt_result(attempt, quiz))


@bp.post("/<uuid:attempt_id>/submit")
@login_required
def submit_attempt(attempt_id: UUID) -> tuple:
    body = SubmitRequest.model_validate(json_body())
    answers = tuple(Answer(question_id=item.question_id, option_id=item.option_id) for item in body.answers)
    result = get_services().submit_attempt.execute(current_user().id, attempt_id, answers)
    return respond(submit_response(result))
