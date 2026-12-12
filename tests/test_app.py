import sqlite3

import pytest
import requests

import app as quote_app


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code

    def json(self):
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


@pytest.fixture
def application(tmp_path):
    database = tmp_path / "quotes.sqlite3"
    app = quote_app.create_app(
        {"TESTING": True, "DATABASE": str(database), "QUOTES_URL": "https://example.test/quote"}
    )
    yield app, database


@pytest.fixture
def client(application):
    return application[0].test_client()


def mock_api(monkeypatch, result):
    calls = []

    def fake_get(url, timeout):
        calls.append((url, timeout))
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(quote_app.requests, "get", fake_get)
    return calls


def test_quote_is_fetched_through_backend_saved_and_returned(client, monkeypatch, application):
    calls = mock_api(monkeypatch, FakeResponse({"quote": "Begin again.", "author": "A. Writer"}))
    response = client.post("/api/quote")

    assert response.status_code == 200
    assert response.json["quote"]["text"] == "Begin again."
    assert response.json["quote"]["author"] == "A. Writer"
    assert response.json["duplicate"] is False
    assert calls == [("https://example.test/quote", 5)]
    with sqlite3.connect(application[1]) as connection:
        row = connection.execute("SELECT text, author, fetched_at FROM history").fetchone()
    assert row[:2] == ("Begin again.", "A. Writer")
    assert row[2]


def test_duplicate_is_ignored_and_reports_existing_quote(client, monkeypatch, application):
    mock_api(monkeypatch, FakeResponse({"quote": "Keep going.", "author": "A. Writer"}))
    first = client.post("/api/quote")
    second = client.post("/api/quote")

    assert first.json["duplicate"] is False
    assert second.json["duplicate"] is True
    assert second.json["quote"]["id"] == first.json["quote"]["id"]
    with sqlite3.connect(application[1]) as connection:
        assert connection.execute("SELECT COUNT(*) FROM history").fetchone()[0] == 1


def test_history_returns_latest_ten_and_stats_counts_all(client, application):
    with sqlite3.connect(application[1]) as connection:
        connection.executemany(
            "INSERT INTO history (text, author, fetched_at) VALUES (?, ?, ?)",
            [(f"Quote {i}", "Author", f"2026-01-{i:02}T00:00:00+00:00") for i in range(1, 13)],
        )

    history = client.get("/api/history")
    stats = client.get("/api/stats")

    assert len(history.json["history"]) == 10
    assert history.json["history"][0]["text"] == "Quote 12"
    assert history.json["history"][-1]["text"] == "Quote 3"
    assert stats.json["total"] == 12


def test_history_persists_when_app_is_recreated(application):
    app, database = application
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO history (text, author, fetched_at) VALUES (?, ?, ?)",
            ("Still here.", "A. Writer", "2026-03-04T10:00:00+00:00"),
        )
    restarted = quote_app.create_app({"TESTING": True, "DATABASE": str(database)})

    response = restarted.test_client().get("/api/history")

    assert response.json["history"][0]["text"] == "Still here."


def test_external_timeout_returns_friendly_json_without_changing_saved_data(
    client, monkeypatch, application
):
    mock_api(monkeypatch, requests.Timeout())
    with sqlite3.connect(application[1]) as connection:
        connection.execute(
            "INSERT INTO history (text, author, fetched_at) VALUES (?, ?, ?)",
            ("Saved before failure.", "A. Writer", "2026-03-04T10:00:00+00:00"),
        )

    response = client.post("/api/quote")

    assert response.status_code == 504
    assert response.json["error"]["code"] == "quote_timeout"
    assert "secret" not in response.get_data(as_text=True)
    assert client.get("/api/history").json["history"][0]["text"] == "Saved before failure."


def test_network_failure_returns_gateway_error(client, monkeypatch):
    mock_api(monkeypatch, requests.ConnectionError())

    response = client.post("/api/quote")

    assert response.status_code == 502
    assert response.json["error"]["code"] == "quote_service_unavailable"


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {},
        {"quote": "Present, author missing"},
        {"quote": 42, "author": "A. Writer"},
        {"quote": " ", "author": "A. Writer"},
    ],
)
def test_invalid_api_payload_is_rejected(client, monkeypatch, application, payload):
    mock_api(monkeypatch, FakeResponse(payload))

    response = client.post("/api/quote")

    assert response.status_code == 502
    assert response.json["error"]["code"] == "invalid_quote_response"
    with sqlite3.connect(application[1]) as connection:
        assert connection.execute("SELECT COUNT(*) FROM history").fetchone()[0] == 0


def test_invalid_json_and_unexpected_http_status_are_rejected(client, monkeypatch):
    mock_api(monkeypatch, FakeResponse(ValueError("invalid json")))
    invalid_json = client.post("/api/quote")
    mock_api(monkeypatch, FakeResponse({}, status_code=503))
    unexpected_status = client.post("/api/quote")

    assert invalid_json.status_code == 502
    assert invalid_json.json["error"]["code"] == "invalid_quote_response"
    assert unexpected_status.status_code == 502
    assert unexpected_status.json["error"]["code"] == "quote_service_error"


def test_root_renders_application(client):
    response = client.get("/")

    assert response.status_code == 200
    assert b"QuoteFlow" in response.data
    assert b"Find a quote" in response.data


def test_github_pages_entrypoint_exists():
    entrypoint = quote_app.os.path.join(quote_app.app.root_path, "index.html")

    with open(entrypoint, encoding="utf-8") as file:
        content = file.read()

    assert "QuoteFlow" in content
    assert "./static/css/style.css" in content


def test_cors_is_limited_to_configured_origin(tmp_path):
    app = quote_app.create_app(
        {
            "TESTING": True,
            "DATABASE": str(tmp_path / "cors.sqlite3"),
            "CORS_ORIGINS": "https://vishwa-62.github.io",
        }
    )
    client = app.test_client()

    allowed = client.get(
        "/api/history", headers={"Origin": "https://vishwa-62.github.io"}
    )
    denied = client.get("/api/history", headers={"Origin": "https://example.com"})
    preflight = client.options(
        "/api/quote",
        headers={
            "Origin": "https://vishwa-62.github.io",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert allowed.headers["Access-Control-Allow-Origin"] == "https://vishwa-62.github.io"
    assert "GET, POST, OPTIONS" == allowed.headers["Access-Control-Allow-Methods"]
    assert "Access-Control-Allow-Origin" not in denied.headers
    assert preflight.headers["Access-Control-Allow-Origin"] == "https://vishwa-62.github.io"


def test_database_connection_errors_return_structured_json(client, monkeypatch):
    def fail_connection():
        raise sqlite3.OperationalError("database is unavailable")

    monkeypatch.setattr(quote_app, "get_connection", fail_connection)
    mock_api(monkeypatch, FakeResponse({"quote": "A quote.", "author": "A. Writer"}))

    quote_response = client.post("/api/quote")
    history_response = client.get("/api/history")
    stats_response = client.get("/api/stats")

    for response in (quote_response, history_response, stats_response):
        assert response.status_code == 500
        assert response.json["success"] is False
        assert response.json["error"]["code"] == "database_error"


def test_insert_or_ignore_handles_unique_constraint(application):
    database = application[1]
    with sqlite3.connect(database) as connection:
        statement = (
            "INSERT OR IGNORE INTO history (text, author, fetched_at) VALUES (?, ?, ?)"
        )
        connection.execute(statement, ("Same thought.", "A. Writer", "2026-01-01T00:00:00+00:00"))
        connection.execute(statement, ("Same thought.", "A. Writer", "2026-01-02T00:00:00+00:00"))
        assert connection.execute("SELECT COUNT(*) FROM history").fetchone()[0] == 1
