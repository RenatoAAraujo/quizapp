from typing import Any

from flask import Response, jsonify, request
from pydantic import BaseModel


def json_body() -> Any:
    data = request.get_json(silent=True)
    return {} if data is None else data


def respond(model: BaseModel, status: int = 200) -> tuple[Response, int]:
    return jsonify(model.model_dump(mode="json")), status
