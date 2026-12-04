import logging
import sys

from flask import Flask

from quizapp.config import Settings
from quizapp.container import Container, build_container
from quizapp.presentation.errors import register_error_handlers
from quizapp.presentation.ratelimit import RATE_LIMITER_KEY, FixedWindowRateLimiter
from quizapp.presentation.routes import register_blueprints
from quizapp.presentation.security import register_security_headers
from quizapp.presentation.services import SERVICES_KEY
from quizapp.redaction import SecretRedactionFilter

_HANDLER_MARKER = "_quizapp_handler"
_CONTAINER_KEY = "quizapp.container"


def _configure_logging(settings: Settings) -> None:
    root = logging.getLogger()
    if any(getattr(h, _HANDLER_MARKER, False) for h in root.handlers):
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    handler.addFilter(SecretRedactionFilter(settings.sensitive_values()))
    setattr(handler, _HANDLER_MARKER, True)
    root.addHandler(handler)
    root.setLevel(logging.INFO)


def create_app(settings: Settings | None = None, container: Container | None = None) -> Flask:
    settings = settings or Settings()
    _configure_logging(settings)

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = settings.max_request_body_bytes
    app.config["JSON_SORT_KEYS"] = False

    owned = container or build_container(settings)
    app.extensions[SERVICES_KEY] = owned.services
    app.extensions[_CONTAINER_KEY] = owned
    app.extensions[RATE_LIMITER_KEY] = FixedWindowRateLimiter(settings.auth_rate_limit_per_minute)

    register_security_headers(app)
    register_error_handlers(app)
    register_blueprints(app)

    # Requires tables to exist, so run the bootstrap command before starting the app.
    owned.notifications.recover()
    return app
