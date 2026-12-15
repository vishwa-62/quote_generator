import sqlite3

import pytest
import requests

import app as quote_app


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError("upstream status")

    def json(self):
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


@pytest.fixture
def application(tmp_path):
    database = tmp_path / "quotes.sqlite3"
    application = quote_app.create_app(
        {
            "TESTING": True,
            "DATABASE": str(database),
            "QUOTES_URL": "https://example.test/quote",
        }
    )
    return application, database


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


def test_normal_get_quote_is_proxied_saved_and_not_cached(client, monkeypatch):
    calls = mock_api(
        monkeypatch, FakeResponse({"quote": "Begin again.", "author": "A. Writer"})
    )

    response = client.get("/api/quote")

    assert response.status_code == 200
    assert response.json["quote"]["text"] == "Begin again."
    assert response.json["quote"]["author"] == "A. Writer"
    assert response.json["history"][0]["text"] == "Begin again."
    assert response.json["duplicate"] is False
    assert calls == [("https://example.test/quote", 5)]
    assert "no-store" in response.headers["Cache-Control"]


def test_duplicate_is_ignored_and_returns_existing_quote(client, monkeypatch, application):
    mock_api(monkeypatch, FakeResponse({"quote": "Keep going.", "author": "A. Writer"}))
    first = client.get("/api/quote")
    second = client.get("/api/quote")

    assert first.json["duplicate"] is False
    assert second.json["duplicate"] is True
    assert second.json["quote"]["id"] == first.json["quote"]["id"]
    with sqlite3.connect(application[1]) as connection:
        assert connection.execute("SELECT COUNT(*) FROM history").fetchone()[0] == 1


def test_history_is_limited_to_latest_ten_of_eleven_unique_quotes(client, application):
    with sqlite3.connect(application[1]) as connection:
        connection.executemany(
            "INSERT INTO history (text, author, fetched_at) VALUES (?, ?, ?)",
            [
                (f"Distinct thought {number}", "A. Writer", f"2026-03-{number:02}T00:00:00+00:00")
                for number in range(1, 12)
            ],
        )

    history = client.get("/api/history")
    stats = client.get("/api/stats")

    assert len(history.json["history"]) == 10
    assert history.json["history"][0]["text"] == "Distinct thought 11"
    assert history.json["history"][-1]["text"] == "Distinct thought 2"
    assert stats.json["total"] == 11


def test_full_history_paginates_and_counts_all_saved_quotes(client, application):
    with sqlite3.connect(application[1]) as connection:
        connection.executemany(
            "INSERT INTO history (text, author, fetched_at) VALUES (?, ?, ?)",
            [
                (f"Thought {number}", "Writer", f"2026-05-{number:02}T00:00:00+00:00")
                for number in range(1, 13)
            ],
        )

    first = client.get("/api/history/all?page=1&per_page=5")
    third = client.get("/api/history/all?page=3&per_page=5")

    assert len(first.json["history"]) == 5
    assert first.json["pages"] == 3
    assert first.json["total"] == 12
    assert third.json["history"][0]["text"] == "Thought 2"


def test_full_history_search_matches_quote_and_author_across_all_pages(client, application):
    with sqlite3.connect(application[1]) as connection:
        connection.executemany(
            "INSERT INTO history (text, author, fetched_at) VALUES (?, ?, ?)",
            [
                ("A quiet beginning.", "Mira", "2026-06-01T00:00:00+00:00"),
                ("The next chapter.", "Noah", "2026-06-02T00:00:00+00:00"),
                ("Keep showing up.", "Mira", "2026-06-03T00:00:00+00:00"),
            ],
        )

    text_search = client.get("/api/history/all?q=chapter")
    author_search = client.get("/api/history/all?q=Mira")

    assert text_search.json["total"] == 1
    assert text_search.json["history"][0]["text"] == "The next chapter."
    assert author_search.json["total"] == 2
    assert {item["author"] for item in author_search.json["history"]} == {"Mira"}


def test_database_schema_has_default_timestamp_unique_constraint_and_preserves_rows(
    tmp_path,
):
    database = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute(
            """
            CREATE TABLE history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                author TEXT NOT NULL,
                fetched_at TEXT NOT NULL,
                UNIQUE(text, author)
            )
            """
        )
        connection.execute(
            "INSERT INTO history (text, author, fetched_at) VALUES (?, ?, ?)",
            ("Keep this entry.", "Existing Author", "2026-01-03T10:00:00+00:00"),
        )

    app = quote_app.create_app({"TESTING": True, "DATABASE": str(database)})

    with sqlite3.connect(database) as connection:
        columns = {
            row[1]: row for row in connection.execute("PRAGMA table_info(history)")
        }
        saved = connection.execute(
            "SELECT text, author, fetched_at FROM history"
        ).fetchone()
        connection.execute(
            "INSERT INTO history (text, author) VALUES (?, ?)",
            ("Uses default timestamp.", "Another Author"),
        )
        default_saved = connection.execute(
            "SELECT fetched_at FROM history WHERE text = ?",
            ("Uses default timestamp.",),
        ).fetchone()[0]

    assert app.test_client().get("/api/history").status_code == 200
    assert "CURRENT_TIMESTAMP" in columns["fetched_at"][4].upper()
    assert saved == ("Keep this entry.", "Existing Author", "2026-01-03T10:00:00+00:00")
    assert default_saved


def test_history_survives_application_restart(application):
    app, database = application
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO history (text, author) VALUES (?, ?)",
            ("Still here.", "A. Writer"),
        )
    restarted = quote_app.create_app({"TESTING": True, "DATABASE": str(database)})

    response = restarted.test_client().get("/api/history")

    assert response.json["history"][0]["text"] == "Still here."


def test_timeout_failure_returns_502_friendly_error_and_existing_history(
    client, monkeypatch, application
):
    mock_api(monkeypatch, requests.Timeout("slow provider"))
    with sqlite3.connect(application[1]) as connection:
        connection.execute(
            "INSERT INTO history (text, author) VALUES (?, ?)",
            ("Saved before failure.", "A. Writer"),
        )

    response = client.get("/api/quote")

    assert response.status_code == 502
    assert response.json["error"]["code"] == "quote_timeout"
    assert "slow provider" not in response.get_data(as_text=True)
    assert response.json["history"][0]["text"] == "Saved before failure."


def test_connection_and_http_errors_are_logged_and_return_gateway_error(
    client, monkeypatch
):
    mock_api(monkeypatch, requests.ConnectionError("network detail"))
    connection_error = client.get("/api/quote")
    mock_api(monkeypatch, FakeResponse({}, status_code=503))
    http_error = client.get("/api/quote")

    assert connection_error.status_code == 502
    assert connection_error.json["error"]["code"] == "quote_service_unavailable"
    assert "network detail" not in connection_error.get_data(as_text=True)
    assert http_error.status_code == 502
    assert http_error.json["error"]["code"] == "quote_service_unavailable"


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {},
        {"quote": "Present, author missing"},
        {"quote": 42, "author": "A. Writer"},
        {"quote": " ", "author": "A. Writer"},
        {"quote": "Quote", "author": ""},
    ],
)
def test_invalid_api_payloads_are_rejected_without_saving(
    client, monkeypatch, application, payload
):
    mock_api(monkeypatch, FakeResponse(payload))

    response = client.get("/api/quote")

    assert response.status_code == 502
    assert response.json["error"]["code"] == "invalid_quote_response"
    with sqlite3.connect(application[1]) as connection:
        assert connection.execute("SELECT COUNT(*) FROM history").fetchone()[0] == 0


def test_invalid_json_is_reported_as_bad_gateway(client, monkeypatch):
    mock_api(monkeypatch, FakeResponse(ValueError("invalid json")))

    response = client.get("/api/quote")

    assert response.status_code == 502
    assert response.json["error"]["code"] == "invalid_quote_response"


def test_favourites_are_persistent_and_toggleable(client, monkeypatch, application):
    mock_api(monkeypatch, FakeResponse({"quote": "Keep this close.", "author": "Writer"}))
    generated = client.get("/api/quote").json["quote"]
    add = client.post(
        "/api/favourites",
        json={"text": generated["text"], "author": generated["author"]},
    )
    duplicate_add = client.post(
        "/api/favourites",
        json={"text": generated["text"], "author": generated["author"]},
    )
    listed = client.get("/api/favourites")
    restarted = quote_app.create_app(
        {"TESTING": True, "DATABASE": str(application[1])}
    ).test_client()

    assert add.status_code == 200
    assert duplicate_add.status_code == 200
    assert len(listed.json["favourites"]) == 1
    assert listed.json["favourites"][0]["is_favourite"] == 1
    assert restarted.get("/api/favourites").json["favourites"][0]["id"] == generated["id"]
    assert restarted.delete(f"/api/favourites/{generated['id']}").json["favourite"] is False
    assert restarted.get("/api/favourites").json["favourites"] == []


def test_statistics_are_based_on_saved_quotes_and_favourites(client, monkeypatch):
    mock_api(monkeypatch, FakeResponse({"quote": "Today is a gift.", "author": "Writer"}))
    quote = client.get("/api/quote").json["quote"]
    client.post("/api/favourites", json={"text": quote["text"], "author": quote["author"]})

    stats = client.get("/api/stats")

    assert stats.json["total"] == 1
    assert stats.json["today"] == 1
    assert stats.json["favourites"] == 1
    assert stats.json["api"]["status"] == "connected"
    assert stats.json["api"]["checked_at"]


def test_database_errors_return_structured_json(client, monkeypatch):
    def fail_connection():
        raise sqlite3.OperationalError("database is unavailable")

    monkeypatch.setattr(quote_app, "get_db", fail_connection)
    mock_api(monkeypatch, FakeResponse({"quote": "A quote.", "author": "A. Writer"}))

    quote_response = client.get("/api/quote")
    history_response = client.get("/api/history")
    stats_response = client.get("/api/stats")

    for response in (quote_response, history_response, stats_response):
        assert response.status_code == 500
        assert response.json["success"] is False
        assert response.json["error"]["code"] == "database_error"


def test_root_renders_application_and_static_entrypoint_exists(client):
    response = client.get("/")

    assert response.status_code == 200
    assert b"QuoteFlow" in response.data
    assert b"Generate new quote" in response.data
    with open(
        quote_app.os.path.join(quote_app.app.root_path, "index.html"),
        encoding="utf-8",
    ) as file:
        static_entry = file.read()
    assert "QuoteFlow" in static_entry
    assert "./static/css/style.css" in static_entry


def test_quote_api_uses_configured_external_url(monkeypatch, tmp_path):
    monkeypatch.setenv("QUOTES_API", "http://127.0.0.1:8080/random")
    application = quote_app.create_app(
        {"TESTING": True, "DATABASE": str(tmp_path / "env.sqlite3")}
    )
    calls = mock_api(
        monkeypatch, FakeResponse({"quote": "Configurable.", "author": "Writer"})
    )

    response = application.test_client().get("/api/quote")

    assert response.status_code == 200
    assert calls == [("http://127.0.0.1:8080/random", 5)]


def test_cors_is_restricted_to_configured_origin(tmp_path):
    application = quote_app.create_app(
        {
            "TESTING": True,
            "DATABASE": str(tmp_path / "cors.sqlite3"),
            "CORS_ORIGINS": "https://vishwa-62.github.io",
        }
    )
    client = application.test_client()

    allowed = client.get(
        "/api/history", headers={"Origin": "https://vishwa-62.github.io"}
    )
    denied = client.get("/api/history", headers={"Origin": "https://example.com"})
    preflight = client.options(
        "/api/favourites",
        headers={
            "Origin": "https://vishwa-62.github.io",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert allowed.headers["Access-Control-Allow-Origin"] == "https://vishwa-62.github.io"
    assert "GET" in allowed.headers["Access-Control-Allow-Methods"]
    assert "POST" in allowed.headers["Access-Control-Allow-Methods"]
    assert "DELETE" in allowed.headers["Access-Control-Allow-Methods"]
    assert "Access-Control-Allow-Origin" not in denied.headers
    assert preflight.headers["Access-Control-Allow-Origin"] == "https://vishwa-62.github.io"


def test_bad_pagination_values_return_friendly_validation_error(client):
    response = client.get("/api/history/all?page=nope")

    assert response.status_code == 400
    assert response.json["error"]["code"] == "invalid_pagination"


def test_timeout_status_is_updated_after_failed_provider_attempt(client, monkeypatch):
    mock_api(monkeypatch, requests.Timeout())

    client.get("/api/quote")
    status = client.get("/api/stats").json["api"]

    assert status["status"] == "unavailable"
    assert status["checked_at"]
