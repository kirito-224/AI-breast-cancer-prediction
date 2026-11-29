"""Orchestrates retrieval, prompt construction, generation, and output checks."""

from __future__ import annotations

import json
import re

from services.ai.base_provider import BaseProvider
from services.ai.prompt_manager import build_explanation_prompt, build_question_prompt
from services.ai.response_validator import DISCLAIMER, InvalidModelResponse, response_schema, validate_response

_EMAIL = re.compile(r"\b[^\s@]+@[^\s@]+\.[^\s@]+\b", re.I)
_PHONE = re.compile(r"(?:\+?\d[\d .()\-]{7,}\d)")
_IDENTIFIERS = re.compile(r"\b(?:my name is|patient\s*(?:id|name)|medical record|mrn|date of birth|dob|home address|phone number)\b", re.I)
_MEASUREMENT_DUMP = re.compile(r"(?:radius|texture|perimeter|area|smoothness|compactness|concavity|symmetry|fractal_dimension|concave_points)_(?:mean|se|worst)\s*[:=]", re.I)
_PERSONAL_CASE = re.compile(r"\b(?:my (?:test|scan|biopsy|results?|diagnosis|symptoms?)|for me personally|i have (?:a lump|symptoms|cancer))\b", re.I)


class AIInputError(ValueError):
    pass


class AIService:
    def __init__(self, retriever, provider: BaseProvider | None):
        self.retriever = retriever
        self.provider = provider

    @staticmethod
    def validate_general_question(question: object) -> str:
        if not isinstance(question, str):
            raise AIInputError("question must be a string.")
        question = question.strip()
        if not question or len(question) > 600:
            raise AIInputError("question must contain 1 to 600 characters.")
        if any(pattern.search(question) for pattern in (_EMAIL, _PHONE, _IDENTIFIERS, _MEASUREMENT_DUMP, _PERSONAL_CASE)):
            raise AIInputError("Ask a general educational question and remove personal identifiers or medical record details.")
        return question

    def explain(self, prediction: dict, report: dict) -> dict:
        evidence = self.retriever.retrieve("breast cancer diagnosis biopsy clinical evaluation limitations")
        if not evidence:
            return self._no_evidence()
        confidence = float(prediction["confidence"])
        if not 0 <= confidence <= 1:
            raise AIInputError("Stored model confidence is invalid.")
        facts = {
            "predicted_class": "B" if prediction["diagnosis"] == "B" else "M",
            "model_confidence_percent": round(confidence * 100, 2),
        }
        context = self._model_context(report)
        prompt = build_explanation_prompt(facts, context, self._prompt_evidence(evidence))
        return self._generate(prompt, evidence)

    def ask(self, question: str) -> dict:
        evidence = self.retriever.retrieve(question)
        if not evidence:
            return self._no_evidence()
        prompt = build_question_prompt(question, self._prompt_evidence(evidence))
        return self._generate(prompt, evidence)

    def _generate(self, prompt: str, evidence: list[dict]) -> dict:
        if self.provider is None:
            from services.ai.base_provider import ProviderConfigurationError
            raise ProviderConfigurationError("Generative AI is not configured.")
        raw = self.provider.generate_json(prompt, response_schema())
        result = validate_response(raw, {item["source_id"] for item in evidence})
        # Resolve source IDs from the trusted local index, never model-supplied URLs.
        source_by_id = {}
        for item in evidence:
            source_by_id[item["source_id"]] = {
                "source_id": item["source_id"], "title": item["title"],
                "organization": item["organization"], "url": item["url"],
            }
        selected = result.pop("source_ids")
        result["sources"] = [source_by_id[source_id] for source_id in selected]
        result["medical_disclaimer"] = DISCLAIMER
        return result

    @staticmethod
    def _prompt_evidence(evidence: list[dict]) -> list[dict]:
        # Text snippets and source identifiers are public educational material.
        return [{"source_id": item["source_id"], "title": item["title"], "text": item["text"][:700]} for item in evidence]

    @staticmethod
    def _model_context(report: dict) -> dict:
        selected = report.get("selected_model", "Logistic Regression")
        evaluation = report.get("holdout_evaluation", {}).get("metrics", {})
        metrics = {key: evaluation[key] for key in ("accuracy", "recall_malignant", "roc_auc_malignant") if key in evaluation}
        return {
            "model_type": str(selected)[:100],
            "evaluation_context": json.dumps(metrics, separators=(",", ":")),
            "limitations": [
                "The reported metrics are from one held-out split and do not establish clinical performance.",
                "This educational model has not been clinically validated and is not a diagnostic system.",
            ],
        }

    @staticmethod
    def _no_evidence() -> dict:
        return {
            "summary": "I could not find relevant information in the local educational sources.",
            "prediction_explanation": "No evidence-supported explanation is available for this request.",
            "model_limitations": ["The local source collection is small and does not cover every topic."],
            "medical_disclaimer": DISCLAIMER,
            "next_steps": ["For personal health concerns, speak with a qualified healthcare professional."],
            "sources": [],
        }
