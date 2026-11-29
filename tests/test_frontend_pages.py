from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_ai_assistant_page_renders_navigation_and_chat_states(api_client):
    response = api_client.get("/assistant")
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert '<title>AI Assistant' in page
    assert 'id="assistant-thread"' in page
    assert 'id="assistant-question"' in page
    assert 'What is breast cancer screening?' in page
    assert 'This educational assistant is not a medical diagnostic tool' in page
    for route in ("/", "/tool", "/history", "/assistant", "/profile", "/logout"):
        assert route in page
    assert 'name="csrf_token"' in page


def test_history_page_renders_filters_pagination_and_empty_states(api_client):
    response = api_client.get("/history")
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert '<title>Prediction History' in page
    assert 'id="diagnosis-filter"' in page
    assert 'value="B">Benign' in page
    assert 'value="M">Malignant' in page
    assert 'id="history-empty"' in page
    assert 'id="history-pagination"' in page
    assert 'Only records belonging to your signed-in account are shown.' in page
    assert "history.js" in page


def test_frontend_pages_keep_authenticated_access(api_client):
    with api_client.session_transaction() as session:
        session.pop("user_id", None)
    assistant = api_client.get("/assistant")
    history = api_client.get("/history")
    assert assistant.status_code == 302
    assert history.status_code == 302
    assert "/login?next=" in assistant.headers["Location"]
    assert "/login?next=" in history.headers["Location"]


def test_frontend_scripts_use_existing_api_csrf_and_response_contracts():
    assistant = (PROJECT_ROOT / "static" / "assistant.js").read_text(encoding="utf-8")
    history = (PROJECT_ROOT / "static" / "history.js").read_text(encoding="utf-8")
    styles = (PROJECT_ROOT / "static" / "workspace.css").read_text(encoding="utf-8")

    assert "'/api/v1/ai/ask'" in assistant
    assert "'/api/v1/csrf-token'" in assistant
    assert "'X-CSRF-Token'" in assistant
    assert "AI_RATE_LIMITED" in assistant and "UNAUTHENTICATED" in assistant
    assert "data.sources" in assistant and "noopener noreferrer" in assistant

    assert "/api/v1/predictions?" in history
    assert "diagnosis" in history and "page" in history
    assert "/api/v1/predictions/${encodeURIComponent(record.prediction_id)}" in history
    assert "error.status === 404" in history and "error.status === 401" in history
    assert "@media (max-width: 700px)" in styles
    assert "prefers-reduced-motion" in styles
