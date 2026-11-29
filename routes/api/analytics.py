"""Authenticated, SQL-aggregated prediction analytics endpoint."""

from __future__ import annotations

import logging
import sqlite3

from flask import Blueprint, current_app, request, session

from routes.api import bounded_analytics_dates
from routes.api.responses import error, success
from services.history_service import get_prediction_analytics

logger = logging.getLogger(__name__)
blueprint = Blueprint("api_analytics", __name__)


@blueprint.get("/analytics")
def analytics():
    try:
        date_from, date_to = bounded_analytics_dates(
            request.args.get("date_from"), request.args.get("date_to")
        )
        data = get_prediction_analytics(
            int(session["user_id"]),
            date_from=date_from,
            date_to=date_to,
            db_path=current_app.config["DATABASE"],
        )
    except ValueError as exc:
        return error("VALIDATION_ERROR", str(exc), 400)
    except sqlite3.Error:
        logger.exception("API prediction analytics query failed.")
        return error("DATABASE_ERROR", "Prediction analytics are temporarily unavailable.", 500)
    # Keep confidence units consistent with the prediction and history endpoints.
    data["average_confidence"] = (
        float(data["average_confidence"]) * 100.0 if data["average_confidence"] is not None else None
    )
    data["confidence_unit"] = "percent"
    for record in data["recent_activity"]:
        record["confidence"] = float(record["confidence"]) * 100.0
    # Aggregates and recent activity are already scoped by the history service.
    return success(data)
