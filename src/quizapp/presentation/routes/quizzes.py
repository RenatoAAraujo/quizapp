from flask import Blueprint, request

from quizapp.presentation.auth import admin_required, current_user, login_required
from quizapp.presentation.http import json_body, respond
from quizapp.presentation.mappers import (
    page_response,
    quiz_from_request,
    quiz_public,
    quiz_summary,
)
from quizapp.presentation.schemas import PageQuery, QuizCreateRequest
from quizapp.presentation.services import get_services

bp = Blueprint("quizzes", __name__, url_prefix="/quizzes")


@bp.get("")
@login_required
def list_quizzes() -> tuple:
    query = PageQuery.model_validate(request.args.to_dict())
    page = get_services().list_quizzes.execute(query.page, query.page_size)
    return respond(page_response(page, quiz_summary))


@bp.get("/<uuid:quiz_id>")
@login_required
def get_quiz(quiz_id) -> tuple:
    return respond(quiz_public(get_services().get_quiz.execute(quiz_id)))


@bp.post("")
@admin_required
def create_quiz() -> tuple:
    body = QuizCreateRequest.model_validate(json_body())
    created = get_services().create_quiz.execute(current_user(), quiz_from_request(body))
    return respond(quiz_public(created), 201)
