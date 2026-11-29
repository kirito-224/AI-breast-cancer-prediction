import json

from services.ai.ai_service import AIService
from services.ai.base_provider import ProviderRateLimited
from services.ai.response_validator import DISCLAIMER
from repositories import prediction_repository


def _payload(source_ids=None):
    return json.dumps({
        "summary": "The result is experimental.",
        "prediction_explanation": "This is a model class, not a diagnosis.",
        "model_limitations": ["Not clinically validated."],
        "medical_disclaimer": "unsafe generated disclaimer",
        "next_steps": ["Speak with a qualified healthcare professional."],
        "source_ids": source_ids or ["nci-breast-diagnosis"],
    })


class _Retriever:
    def retrieve(self, query):
        return [{"source_id": "nci-breast-diagnosis", "title": "NCI Diagnosis", "organization": "NCI",
                 "url": "https://www.cancer.gov/types/breast/diagnosis", "text": "Biopsy is used to diagnose cancer."}]


class _Provider:
    def __init__(self, raw=None, error=None):
        self.raw, self.error, self.prompts = raw or _payload(), error, []

    def generate_json(self, prompt, schema):
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        return self.raw


def _install_service(api_client, provider):
    api_client.application.extensions["ai_service"] = AIService(_Retriever(), provider)


def _make_prediction(api_database_path, api_features):
    return prediction_repository.create_prediction(
        user_id=1, diagnosis="M", confidence=0.88, features=api_features, db_path=api_database_path
    )


def test_ai_endpoints_require_authentication_and_csrf(api_client, api_csrf):
    with api_client.session_transaction() as session:
        session.pop("user_id")
    assert api_client.post("/api/v1/ai/ask", json={"question": "General breast health information"}).status_code == 401

    with api_client.session_transaction() as session:
        session["user_id"] = 1
    assert api_client.post("/api/v1/ai/ask", json={"question": "General breast health information"}).status_code == 403


def test_ask_validates_question_and_returns_safe_attributed_response(api_client, api_csrf):
    provider = _Provider()
    _install_service(api_client, provider)
    response = api_client.post("/api/v1/ai/ask", json={"question": "How is breast cancer evaluated?"}, headers={"X-CSRF-Token": api_csrf})
    assert response.status_code == 200
    assert response.json["data"]["medical_disclaimer"] == DISCLAIMER
    assert response.json["data"]["sources"][0]["url"].startswith("https://www.cancer.gov/")
    assert "How is breast cancer evaluated?" in provider.prompts[0]


def test_explainer_checks_prediction_ownership_and_never_sends_features_or_email(api_client, api_csrf, api_database_path, api_features):
    saved = _make_prediction(api_database_path, api_features)
    provider = _Provider()
    _install_service(api_client, provider)
    response = api_client.post(f"/api/v1/ai/explain/{saved['id']}", json={}, headers={"X-CSRF-Token": api_csrf})
    assert response.status_code == 200
    prompt = provider.prompts[0]
    assert "radius_mean" not in prompt
    assert "recipient_email" not in prompt
    assert '"model_confidence_percent": 88.0' in prompt

    foreign = prediction_repository.create_prediction(user_id=2, diagnosis="B", confidence=0.8, features=api_features, db_path=api_database_path)
    assert api_client.post(f"/api/v1/ai/explain/{foreign['id']}", json={}, headers={"X-CSRF-Token": api_csrf}).status_code == 404


def test_malformed_request_and_quota_errors_are_safe(api_client, api_csrf):
    provider = _Provider(error=ProviderRateLimited())
    _install_service(api_client, provider)
    response = api_client.post("/api/v1/ai/ask", json={"question": "General breast cancer education"}, headers={"X-CSRF-Token": api_csrf})
    assert response.status_code == 429
    assert "provider" not in response.get_data(as_text=True).lower()
    malformed = api_client.post("/api/v1/ai/ask", json={"question": "x", "extra": True}, headers={"X-CSRF-Token": api_csrf})
    assert malformed.status_code == 422


def test_per_user_ai_quota_is_enforced(api_client, api_csrf, monkeypatch):
    _install_service(api_client, _Provider())
    monkeypatch.setitem(api_client.application.config, "API_AI_RATE_LIMIT", 1)
    headers = {"X-CSRF-Token": api_csrf}
    first = api_client.post("/api/v1/ai/ask", json={"question": "How is cancer evaluated?"}, headers=headers)
    second = api_client.post("/api/v1/ai/ask", json={"question": "How is cancer evaluated?"}, headers=headers)
    assert first.status_code == 200
    assert second.status_code == 429
