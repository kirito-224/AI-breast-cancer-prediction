"""Strict validator for untrusted model generated JSON."""

from __future__ import annotations

import json
import re

RESPONSE_KEYS = {"summary", "prediction_explanation", "model_limitations", "medical_disclaimer", "next_steps", "source_ids"}
MAX_FIELD_CHARS = 900
MAX_LIST_ITEMS = 6
MAX_ITEM_CHARS = 350
DISCLAIMER = (
    "This experimental software is not a medical device and cannot diagnose cancer or guide treatment. "
    "Model confidence is not clinical certainty. Please discuss concerns with a qualified healthcare professional."
)


class InvalidModelResponse(ValueError):
    pass


def response_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "prediction_explanation": {"type": "string"},
            "model_limitations": {"type": "array", "items": {"type": "string"}},
            "medical_disclaimer": {"type": "string"},
            "next_steps": {"type": "array", "items": {"type": "string"}},
            "source_ids": {"type": "array", "items": {"type": "string"}},
        },
        "additionalProperties": False,
        "required": sorted(RESPONSE_KEYS),
        "propertyOrdering": ["summary", "prediction_explanation", "model_limitations", "medical_disclaimer", "next_steps", "source_ids"],
    }


def validate_response(raw: str, allowed_source_ids: set[str]) -> dict:
    if not isinstance(raw, str) or len(raw) > 6000:
        raise InvalidModelResponse("Generated response exceeded the allowed size.")
    try:
        value = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        raise InvalidModelResponse("Generated response was not valid JSON.") from exc
    if not isinstance(value, dict) or set(value) != RESPONSE_KEYS:
        raise InvalidModelResponse("Generated response did not match the required schema.")
    for key in ("summary", "prediction_explanation", "medical_disclaimer"):
        text = value[key]
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_FIELD_CHARS:
            raise InvalidModelResponse("Generated response contained an invalid text field.")
    for key in ("model_limitations", "next_steps", "source_ids"):
        items = value[key]
        if not isinstance(items, list) or len(items) > MAX_LIST_ITEMS:
            raise InvalidModelResponse("Generated response contained an invalid list field.")
        for item in items:
            limit = MAX_ITEM_CHARS if key != "source_ids" else 80
            if not isinstance(item, str) or not item.strip() or len(item) > limit:
                raise InvalidModelResponse("Generated response contained an invalid list item.")
    if len(set(value["source_ids"])) != len(value["source_ids"]) or not set(value["source_ids"]).issubset(allowed_source_ids):
        raise InvalidModelResponse("Generated response referenced an unknown source.")
    all_text = " ".join([value["summary"], value["prediction_explanation"], *value["model_limitations"], *value["next_steps"]]).lower()
    if re.search(r"https?://|www\.", all_text):
        raise InvalidModelResponse("Generated response contained an unverified citation URL.")
    if allowed_source_ids and not value["source_ids"]:
        raise InvalidModelResponse("Generated response did not cite retrieved educational sources.")
    unsafe_phrases = (
        "you have cancer", "you do not have cancer", "you don't have cancer", "you are cancer-free",
        "start taking", "stop taking", "take this medication", "you need chemotherapy", "your treatment should",
    )
    if any(phrase in all_text for phrase in unsafe_phrases):
        raise InvalidModelResponse("Generated response contained unsupported personal medical advice.")
    # Add server-controlled safety language even if the model omits it.
    value["summary"] = "Experimental machine-learning output, not a diagnosis. " + value["summary"]
    value["prediction_explanation"] = value["prediction_explanation"] + " Model confidence is not probability of disease or clinical certainty."
    value["model_limitations"] = (value["model_limitations"] + ["This model has not been clinically validated."])[:MAX_LIST_ITEMS]
    value["next_steps"] = (value["next_steps"] + ["For personal health concerns, seek evaluation from a qualified healthcare professional."])[:MAX_LIST_ITEMS]
    if len(value["summary"]) > MAX_FIELD_CHARS or len(value["prediction_explanation"]) > MAX_FIELD_CHARS:
        raise InvalidModelResponse("Generated response exceeded the allowed size.")
    # Disclaimer is deterministic and cannot be weakened by generated text.
    value["medical_disclaimer"] = DISCLAIMER
    return value
