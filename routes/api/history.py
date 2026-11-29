"""Authenticated prediction history endpoints."""

from __future__ import annotations

import logging
import sqlite3

from flask import Blueprint, current_app, request, session

from routes.api.responses import error, success
from services import history_service

logger = logging.getLogger(__name__)
blueprint = Blueprint("api_history", __name__)
MAX_PAGE_NUMBER = 10_000


def _positive_int(value, name: str, default: int, maximum: int | None = None) -> int:
    if value is None:
        return default
    if not value.isascii() or not value.isdecimal():
        raise ValueError(f"{name} must be a positive integer.")
    parsed = int(value)
    if parsed < 1 or parsed > MAX_PAGE_NUMBER or (maximum is not None and parsed > maximum):
        raise ValueError(f"{name} is outside the supported range.")
    return parsed


def _public_record(record: dict) -> dict:
    return {
        "prediction_id": int(record["id"]),
        "diagnosis": record["diagnosis"],
        "confidence": float(record["confidence"]) * 100.0,
        "confidence_unit": "percent",
        "model_version": record.get("model_version"),
        "created_at": record["created_at"],
    }


@blueprint.get("/predictions")
def list_predictions():
    try:
        page = _positive_int(request.args.get("page"), "page", 1)
        per_page = _positive_int(request.args.get("per_page"), "per_page", 20, 100)
        diagnosis = request.args.get("diagnosis")
        if diagnosis == "":
            diagnosis = None
        result = history_service.get_paginated_history(
            int(session["user_id"]),
            page=page,
            page_size=per_page,
            diagnosis=diagnosis,
            date_from=request.args.get("date_from"),
            date_to=request.args.get("date_to"),
            db_path=current_app.config["DATABASE"],
        )
    except ValueError as exc:
        return error("VALIDATION_ERROR", str(exc), 400)
    except sqlite3.Error:
        logger.exception("API prediction history query failed.")
        return error("DATABASE_ERROR", "Prediction history is temporarily unavailable.", 500)
    return success({
        "items": [_public_record(item) for item in result["items"]],
        "page": result["page"],
        "per_page": result["page_size"],
        "total": result["total"],
        "pages": result["pages"],
    })


@blueprint.get("/predictions/<prediction_id>")
def get_prediction(prediction_id: str):
    try:
        validated_id = _positive_int(prediction_id, "prediction_id", 0)
        record = history_service.get_prediction_details(
            int(session["user_id"]), validated_id, db_path=current_app.config["DATABASE"]
        )
    except ValueError:
        return error("VALIDATION_ERROR", "prediction_id must be a positive integer.", 400)
    except sqlite3.Error:
        logger.exception("API prediction detail query failed.")
        return error("DATABASE_ERROR", "Prediction details are temporarily unavailable.", 500)
    if record is None:
        return error("NOT_FOUND", "The requested prediction was not found.", 404)
    # Avoid returning internal user IDs, recipient addresses, or raw diagnostics.
    return success(_public_record(record))
