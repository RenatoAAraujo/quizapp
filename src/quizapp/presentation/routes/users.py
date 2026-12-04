from flask import Blueprint, request

from quizapp.presentation.auth import current_user, login_required
from quizapp.presentation.http import respond
from quizapp.presentation.mappers import attempt_summary, page_response, stats_response
from quizapp.presentation.schemas import PageQuery
from quizapp.presentation.services import get_services

bp = Blueprint("users", __name__, url_prefix="/users/me")


@bp.get("/attempts")
@login_required
def list_history() -> tuple:
    query = PageQuery.model_validate(request.args.to_dict())
    page = get_services().list_history.execute(current_user().id, query.page, query.page_size)
    return respond(page_response(page, attempt_summary))


@bp.get("/stats")
@login_required
def get_stats() -> tuple:
    return respond(stats_response(get_services().get_stats.execute(current_user().id)))
