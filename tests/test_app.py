from types import SimpleNamespace as Object

import pytest
from fastapi.testclient import TestClient
from openai import OpenAIError

from policy_search import app as web

TOKEN = "a-test-token-for-this-file"


@pytest.fixture
def client(engine):
    return TestClient(web.create_app(engine, TOKEN))


@pytest.fixture
def signed_in(client):
    assert client.post("/api/login", json={"token": TOKEN}).status_code == 204
    return client


@pytest.mark.parametrize("method, path", [("get", "/api/policies"), ("post", "/api/ask"), ("get", "/api/page/PUR-01_v4.pdf/1")])
def test_everything_private_needs_a_session(client, method, path):
    body = {"json": {"question": "gift limit"}} if method == "post" else {}
    assert getattr(client, method)(path, **body).status_code == 401
    client.cookies.set(web.COOKIE, web.sign("another-token-altogether", 9999999999))
    assert getattr(client, method)(path, **body).status_code == 401
    client.cookies.set(web.COOKIE, web.sign(TOKEN, 1))
    assert getattr(client, method)(path, **body).status_code == 401


def test_sign_in_and_out(client):
    assert client.post("/api/login", json={"token": "wrong"}).status_code == 401
    response = client.post("/api/login", json={"token": TOKEN})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and TOKEN not in cookie
    assert client.get("/api/policies").json()["countries"] == ["Germany", "India"]
    client.post("/api/logout", json={})
    assert client.get("/api/policies").status_code == 401


def test_short_tokens_are_refused(engine):
    with pytest.raises(ValueError, match="APP_TOKEN"):
        web.create_app(engine, "short")


def test_passages_point_to_the_page(signed_in):
    data = signed_in.post("/api/ask", json={"question": "What is the full-day allowance in Pune?", "country": "India"}).json()
    top = data["passages"][0]
    assert data["answer"] is None and top["file"] == "TRV-02_v2.pdf"
    page = signed_in.get(f"/api/page/{top['file']}/{top['page']}").json()
    start, end = top["passage"]
    assert "Pune" in page["text"][start:end]
    assert "Pune" in " ".join(page["text"][a:b] for a, b in top["marks"])


@pytest.mark.parametrize(
    "body, status",
    [
        ({"question": "x"}, 422),
        ({"question": "x" * 301}, 422),
        ({"question": "gift limit", "country": "Atlantis"}, 422),
        ({"question": "gift limit", "extra": 1}, 422),
        ({"question": "x" * 5000}, 413),
        ({"question": {"$ne": ""}}, 422),
    ],
)
def test_input_limits(signed_in, body, status):
    assert signed_in.post("/api/ask", json=body).status_code == status


@pytest.mark.parametrize(
    "path",
    [
        "/api/page/nothing.pdf/1",
        "/api/page/PUR-01_v4.pdf/99",
        "/api/page/PUR-01_v4.pdf/0",
        "/api/page/..%2F..%2Fpyproject.toml/1",
        "/openapi.json",
        "/docs",
    ],
)
def test_unknown_pages_are_not_found(signed_in, path):
    assert signed_in.get(path).status_code == 404


def test_calls_are_limited(client):
    codes = [client.post("/api/login", json={"token": "wrong"}).status_code for _ in range(11)]
    assert codes[-1] == 429 and codes[0] == 401


def test_security_headers_and_safe_rendering(client):
    response = client.get("/")
    assert "script-src 'self'" in response.headers["content-security-policy"] and response.headers["x-content-type-options"] == "nosniff"
    script = (web.STATIC / "app.js").read_text(encoding="utf-8")
    assert not any(risky in script for risky in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("))


def test_a_failing_model_falls_back_to_search(engine):
    def fail(**_):
        raise OpenAIError("no connection")

    client = TestClient(web.create_app(engine, TOKEN, Object(chat=fail)))
    client.post("/api/login", json={"token": TOKEN})
    data = client.post("/api/ask", json={"question": "gift limit in India"}).json()
    assert data["answer"] is None and data["passages"] and "did not respond" in data["notice"]
