"""Versioned, session-authenticated JSON API."""

from __future__ import annotations

from datetime import date, timedelta
import hmac
import logging
import secrets

from flask import Blueprint, request, session
from werkzeug.exceptions import HTTPException

logger = logging.getLogger(__name__)
api_v1 = Blueprint("api_v1", __name__, url_prefix="/api/v1")
from routes.api.responses import error, success


@api_v1.before_request
def authenticate_api_request():
    user_id = session.get("user_id")
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        return error("UNAUTHENTICATED", "Authentication is required.", 401)
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        expected = session.get("api_csrf_token")
        supplied = request.headers.get("X-CSRF-Token", "")
        if not isinstance(expected, str) or not supplied or not hmac.compare_digest(expected, supplied):
            return error("CSRF_FAILED", "A valid CSRF token is required.", 403)


@api_v1.get("/csrf-token")
def csrf_token():
    token = session.get("api_csrf_token")
    if not isinstance(token, str) or len(token) < 32:
        token = secrets.token_urlsafe(32)
        session["api_csrf_token"] = token
    return success({"csrf_token": token})


def bounded_analytics_dates(date_from: str | None, date_to: str | None) -> tuple[str, str]:
    """Bound analytics SQL work to at most one year, defaulting to the last year."""
    try:
        start = date.fromisoformat(date_from) if date_from else None
        end = date.fromisoformat(date_to) if date_to else None
    except ValueError as exc:
        raise ValueError("Analytics dates must be ISO dates (YYYY-MM-DD).") from exc

    today = date.today()
    if start is None and end is None:
        end = today
        start = end - timedelta(days=365)
    elif start is None:
        start = end - timedelta(days=365)
    elif end is None:
        end = today

    if start > end:
        raise ValueError("date_from must not be later than date_to.")
    if (end - start).days > 366:
        raise ValueError("Analytics date range cannot exceed 366 days.")
    return start.isoformat(), end.isoformat()


@api_v1.errorhandler(HTTPException)
def handle_http_error(exc: HTTPException):
    status = exc.code or 500
    codes = {
        400: ("BAD_REQUEST", "The request could not be parsed."),
        404: ("NOT_FOUND", "The requested API resource was not found."),
        405: ("METHOD_NOT_ALLOWED", "This HTTP method is not supported for this resource."),
        415: ("UNSUPPORTED_MEDIA_TYPE", "This endpoint requires application/json."),
        413: ("REQUEST_TOO_LARGE", "The request body exceeds the allowed size."),
    }
    code, message = codes.get(status, ("HTTP_ERROR", "The request could not be completed."))
    return error(code, message, status)


@api_v1.errorhandler(Exception)
def handle_unexpected_error(exc: Exception):
    if isinstance(exc, HTTPException):
        return handle_http_error(exc)
    logger.exception("Unexpected error handling versioned API request.")
    return error("INTERNAL_ERROR", "The request could not be completed.", 500)


from routes.api import ai, analytics, history, model, prediction  # noqa: E402

api_v1.register_blueprint(prediction.blueprint)
api_v1.register_blueprint(history.blueprint)
api_v1.register_blueprint(analytics.blueprint)
api_v1.register_blueprint(model.blueprint)
api_v1.register_blueprint(ai.blueprint, url_prefix="/ai")

__all__ = ["api_v1", "handle_http_error"]
