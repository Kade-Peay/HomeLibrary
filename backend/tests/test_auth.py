from .conftest import PASSWORD, make_user


def test_me_requires_login(client):
    assert client.get("/api/auth/me").status_code == 401


def test_login_logout(client):
    make_user("Kade", "kade@example.com")

    # Email match is case-insensitive.
    r = client.post("/api/auth/login", json={"email": "Kade@Example.com", "password": PASSWORD})
    assert r.status_code == 200
    assert r.json() == {"id": 1, "name": "Kade", "email": "kade@example.com"}
    assert "password_hash" not in r.text

    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert "secure" not in cookie  # localhost is local dev, so not HTTPS-only

    assert client.get("/api/auth/me").json()["name"] == "Kade"

    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_wrong_password_and_unknown_email_look_the_same(client):
    make_user("Kade", "kade@example.com")
    wrong = client.post("/api/auth/login", json={"email": "kade@example.com", "password": "nope"})
    unknown = client.post("/api/auth/login", json={"email": "who@example.com", "password": "nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_cookie_is_secure_on_a_real_domain(client):
    make_user("Kade", "kade@example.com")
    r = client.post(
        "/api/auth/login",
        json={"email": "kade@example.com", "password": PASSWORD},
        headers={"Host": "library.example.com"},
    )
    assert "secure" in r.headers["set-cookie"].lower()


def test_allow_http_login_for_the_home_network(client, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "ALLOW_HTTP_LOGIN", True)
    make_user("Kade", "kade@example.com")
    r = client.post(
        "/api/auth/login",
        json={"email": "kade@example.com", "password": PASSWORD},
        headers={"Host": "watchlist.local:8080"},
    )
    assert r.status_code == 200 and "secure" not in r.headers["set-cookie"].lower()


def test_stolen_cookie_value_is_useless_after_logout(admin):
    token = admin.cookies.get("hl_session")
    admin.post("/api/auth/logout")
    admin.cookies.set("hl_session", token)
    assert admin.get("/api/auth/me").status_code == 401
