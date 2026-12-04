from collections.abc import Callable
from functools import wraps
from typing import Any, cast

from flask import g, request

from quizapp.application.errors import ForbiddenError, InvalidTokenError
from quizapp.domain.user import User
from quizapp.presentation.services import get_services


def current_user() -> User:
    return cast(User, g.current_user)


def login_required[**P, R](view: Callable[P, R]) -> Callable[P, R]:
    @wraps(view)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        token = token.strip()
        if scheme.lower() != "bearer" or not token:
            raise InvalidTokenError("authentication required")
        services = get_services()
        user = services.load_user(services.verify_token(token))
        if user is None:
            raise InvalidTokenError("authentication required")
        g.current_user = user
        return view(*args, **kwargs)

    return wrapper


def admin_required[**P, R](view: Callable[P, R]) -> Callable[P, R]:
    @wraps(view)
    def checked(*args: Any, **kwargs: Any) -> Any:
        if not current_user().is_admin:
            raise ForbiddenError("admin role required")
        return view(*args, **kwargs)

    return login_required(checked)
