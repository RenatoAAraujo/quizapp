from flask import Flask

from quizapp.presentation.routes.attempts import bp as attempts_bp
from quizapp.presentation.routes.auth import bp as auth_bp
from quizapp.presentation.routes.health import bp as health_bp
from quizapp.presentation.routes.quizzes import bp as quizzes_bp
from quizapp.presentation.routes.users import bp as users_bp


def register_blueprints(app: Flask) -> None:
    for blueprint in (auth_bp, quizzes_bp, attempts_bp, users_bp, health_bp):
        app.register_blueprint(blueprint)
