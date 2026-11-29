"""Prediction creation endpoint."""

from __future__ import annotations

import logging
import sqlite3

from flask import Blueprint, current_app, request, session
from werkzeug.exceptions import BadRequest

from repositories import prediction_repository
from routes.api.responses import error, success
from services.api_rate_limiter import RateLimitExceeded, consume_user_quota
from services.prediction_service import (
    ModelLoadError,
    PredictionError,
    PredictionInputError,
    PredictionService,
)

logger = logging.getLogger(__name__)
blueprint = Blueprint("api_prediction", __name__)


@blueprint.post("/predict")
def predict():
    if not request.is_json:
        return error("UNSUPPORTED_MEDIA_TYPE", "This endpoint requires application/json.", 415)
    try:
        payload = request.get_json()
    except BadRequest:
        return error("BAD_REQUEST", "Request body must contain valid JSON.", 400)
    if not isinstance(payload, dict):
        return error("VALIDATION_ERROR", "JSON body must be an object of diagnostic measurements.", 422)
    # Browser form inputs may be numeric strings, but this REST endpoint accepts
    # JSON numbers only. In Python, bool is an int subclass, so reject it too.
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in payload.values()):
        return error("VALIDATION_ERROR", "Each diagnostic measurement must be a JSON number.", 422)

    try:
        validated_features = PredictionService.validate_features(payload)
    except PredictionInputError:
        return error("VALIDATION_ERROR", "Provide exactly 30 valid diagnostic measurements.", 422)

    user_id = int(session["user_id"])
    try:
        consume_user_quota(
            user_id,
            limit=int(current_app.config["API_PREDICT_RATE_LIMIT"]),
            window_seconds=int(current_app.config["API_PREDICT_RATE_WINDOW_SECONDS"]),
            db_path=current_app.config["DATABASE"],
        )
    except RateLimitExceeded as exc:
        response = error("RATE_LIMITED", "Prediction request limit reached. Try again later.", 429)
        response.headers["Retry-After"] = str(exc.retry_after)
        return response
    except sqlite3.Error:
        logger.exception("API prediction rate-limit storage failed.")
        return error("RATE_LIMIT_UNAVAILABLE", "Prediction is temporarily unavailable.", 503)

    service = current_app.extensions["prediction_service"]
    try:
        result = service.predict(validated_features)
    except PredictionInputError:
        return error("VALIDATION_ERROR", "Provide exactly 30 valid diagnostic measurements.", 422)
    except ModelLoadError:
        logger.exception("API prediction model is unavailable.")
        return error("MODEL_UNAVAILABLE", "Prediction is temporarily unavailable.", 503)
    except PredictionError:
        logger.exception("API prediction inference failed.")
        return error("PREDICTION_FAILED", "The prediction could not be completed.", 500)

    try:
        saved = prediction_repository.create_prediction(
            user_id=user_id,
            diagnosis=result["predicted_class"],
            confidence=result["confidence"],
            features=result["features"],
            model_version=current_app.extensions.get("prediction_model_version"),
            db_path=current_app.config["DATABASE"],
        )
    except (sqlite3.Error, prediction_repository.PredictionRepositoryError):
        logger.exception("API prediction persistence failed.")
        return error("PERSISTENCE_FAILED", "The prediction could not be saved.", 500)

    return success({
        "prediction_id": int(saved["id"]),
        "diagnosis": saved["diagnosis"],
        "confidence": float(saved["confidence"]) * 100.0,
        "confidence_unit": "percent",
        "model_version": saved.get("model_version"),
    }, 201)
