"""Authenticated, CSRF-protected educational AI endpoints."""

from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path

from flask import Blueprint, current_app, request, session
from werkzeug.exceptions import BadRequest

from repositories import prediction_repository
from routes.api.responses import error, success
from services.ai.base_provider import ProviderConfigurationError, ProviderRateLimited, ProviderUnavailable
from services.ai.ai_service import AIInputError
from services.ai.response_validator import InvalidModelResponse
from services.ai.rate_limiter import consume_ai_quota
from services.api_rate_limiter import RateLimitExceeded

logger = logging.getLogger(__name__)
blueprint = Blueprint("api_ai", __name__)


def _quota():
    try:
        consume_ai_quota(
            int(session["user_id"]),
            limit=int(current_app.config["API_AI_RATE_LIMIT"]),
            window_seconds=int(current_app.config["API_AI_RATE_WINDOW_SECONDS"]),
            db_path=current_app.config["DATABASE"],
        )
        return None
    except RateLimitExceeded as exc:
        response = error("RATE_LIMITED", "AI request limit reached. Try again later.", 429)
        response.headers["Retry-After"] = str(exc.retry_after)
        return response
    except sqlite3.Error:
        logger.exception("AI quota storage failed.")
        return error("AI_UNAVAILABLE", "The educational AI service is temporarily unavailable.", 503)


def _service():
    return current_app.extensions["ai_service"]


def _provider_error(exc):
    if isinstance(exc, ProviderRateLimited):
        return error("AI_RATE_LIMITED", "The AI service has reached a temporary request limit. Try again later.", 429)
    if isinstance(exc, ProviderConfigurationError):
        return error("AI_NOT_CONFIGURED", "The educational AI service is not configured.", 503)
    if isinstance(exc, ProviderUnavailable):
        return error("AI_UNAVAILABLE", "The educational AI service is temporarily unavailable.", 503)
    return error("AI_INVALID_RESPONSE", "The educational AI response could not be validated.", 502)


@blueprint.post("/explain/<int:prediction_id>")
def explain_prediction(prediction_id: int):
    if request.content_length and request.content_length > 1024:
        return error("REQUEST_TOO_LARGE", "The request body exceeds the allowed size.", 413)
    if not request.is_json:
        return error("UNSUPPORTED_MEDIA_TYPE", "This endpoint requires application/json.", 415)
    try:
        payload = request.get_json()
    except BadRequest:
        return error("BAD_REQUEST", "Request body must contain valid JSON.", 400)
    if payload != {}:
        return error("VALIDATION_ERROR", "This endpoint accepts an empty JSON object only.", 422)
    user_id = int(session["user_id"])
    try:
        prediction = prediction_repository.get_prediction_by_id(prediction_id, user_id, db_path=current_app.config["DATABASE"])
    except sqlite3.Error:
        logger.exception("AI prediction lookup failed.")
        return error("DATABASE_ERROR", "The requested prediction is unavailable.", 500)
    if prediction is None:
        return error("NOT_FOUND", "The requested prediction was not found.", 404)
    limited = _quota()
    if limited:
        return limited
    try:
        report_path = Path(current_app.root_path) / "reports" / "evaluation_report.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if not isinstance(report, dict):
            raise ValueError("Invalid evaluation report.")
        result = _service().explain(prediction, report)
    except (ProviderConfigurationError, ProviderRateLimited, ProviderUnavailable) as exc:
        return _provider_error(exc)
    except InvalidModelResponse:
        return error("AI_INVALID_RESPONSE", "The educational AI response could not be validated.", 502)
    except (OSError, ValueError, TypeError):
        logger.exception("AI explanation could not be completed.")
        return error("AI_UNAVAILABLE", "The educational AI service is temporarily unavailable.", 503)
    except Exception:
        logger.exception("AI explanation failed.")
        return error("AI_UNAVAILABLE", "The educational AI service is temporarily unavailable.", 503)
    return success(result)


@blueprint.post("/ask")
def ask_question():
    if not request.is_json:
        return error("UNSUPPORTED_MEDIA_TYPE", "This endpoint requires application/json.", 415)
    try:
        payload = request.get_json()
    except BadRequest:
        return error("BAD_REQUEST", "Request body must contain valid JSON.", 400)
    if not isinstance(payload, dict) or set(payload) != {"question"}:
        return error("VALIDATION_ERROR", "JSON body must contain only a question field.", 422)
    try:
        question = _service().validate_general_question(payload["question"])
    except AIInputError as exc:
        return error("VALIDATION_ERROR", str(exc), 422)
    limited = _quota()
    if limited:
        return limited
    try:
        result = _service().ask(question)
    except (ProviderConfigurationError, ProviderRateLimited, ProviderUnavailable) as exc:
        return _provider_error(exc)
    except InvalidModelResponse:
        return error("AI_INVALID_RESPONSE", "The educational AI response could not be validated.", 502)
    except Exception:
        # Never log the prompt, question, or generated content.
        logger.exception("AI education request failed.")
        return error("AI_UNAVAILABLE", "The educational AI service is temporarily unavailable.", 503)
    return success(result)
