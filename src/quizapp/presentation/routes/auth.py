from flask import Blueprint, current_app, request

from quizapp.presentation.http import json_body, respond
from quizapp.presentation.mappers import user_public
from quizapp.presentation.ratelimit import RATE_LIMITER_KEY, FixedWindowRateLimiter
from quizapp.presentation.schemas import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
)
from quizapp.presentation.services import get_services

bp = Blueprint("auth", __name__, url_prefix="/auth")


@bp.before_request
def _rate_limit() -> None:
    limiter: FixedWindowRateLimiter = current_app.extensions[RATE_LIMITER_KEY]
    limiter.check(request.remote_addr or "unknown")


@bp.post("/register")
def register() -> tuple:
    body = RegisterRequest.model_validate(json_body())
    user = get_services().register_user.execute(str(body.email), body.password)
    return respond(user_public(user), 201)


@bp.post("/login")
def login() -> tuple:
    body = LoginRequest.model_validate(json_body())
    token = get_services().login_user.execute(body.email, body.password)
    return respond(TokenResponse(access_token=token))
