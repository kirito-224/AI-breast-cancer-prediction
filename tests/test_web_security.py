import re


def test_web_forms_require_session_bound_flask_wtf_csrf(api_client, monkeypatch):
    monkeypatch.setitem(api_client.application.config, "WTF_CSRF_ENABLED", True)
    without_token = api_client.post("/signup", data={})
    assert without_token.status_code == 400
    assert b"Traceback" not in without_token.data

    page = api_client.get("/signup")
    match = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    assert match
    with_token = api_client.post(
        "/signup", data={"csrf_token": match.group(1)}
    )
    assert with_token.status_code == 200
    assert b"All fields are required" in with_token.data


def test_api_csrf_remains_handled_by_its_session_token(api_client, api_features, monkeypatch):
    monkeypatch.setitem(api_client.application.config, "WTF_CSRF_ENABLED", True)
    api_token = api_client.get("/api/v1/csrf-token").json["data"]["csrf_token"]
    accepted = api_client.post(
        "/api/v1/predict", json=api_features, headers={"X-CSRF-Token": api_token}
    )
    assert accepted.status_code == 201


def test_login_next_parameter_cannot_redirect_off_site(api_client):
    response = api_client.post(
        "/login?next=https://attacker.example/",
        data={"email": "api-one@example.invalid", "password": "Example123"},
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/tool")


def test_login_allows_safe_local_next_parameter(api_client):
    response = api_client.post(
        "/login?next=/profile",
        data={"email": "api-one@example.invalid", "password": "Example123"},
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/profile")


def test_logout_is_post_only_and_requires_csrf(api_client, monkeypatch):
    page = api_client.get("/tool")
    assert b'action="/logout" method="post"' in page.data
    token = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True)).group(1)
    monkeypatch.setitem(api_client.application.config, "WTF_CSRF_ENABLED", True)
    assert api_client.get("/logout").status_code == 405
    assert api_client.post("/logout").status_code == 400
    response = api_client.post("/logout", data={"csrf_token": token})
    assert response.status_code == 302
    with api_client.session_transaction() as session:
        assert "user_id" not in session


def test_cookie_and_request_limits_are_configured():
    # Import lazily so the test can inspect the configured singleton without a new app factory.
    import app as flask_app

    config = flask_app.app.config
    assert config["SESSION_COOKIE_HTTPONLY"] is True
    assert config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert config["MAX_CONTENT_LENGTH"] == 64 * 1024
    assert config["MAX_FORM_MEMORY_SIZE"] == 64 * 1024
    assert config["MAX_FORM_PARTS"] == 100
