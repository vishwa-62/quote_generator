import json
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import app as quote_app


class PracticeQuoteHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        mode = parse_qs(urlparse(self.path).query).get("mode", ["normal"])[0]
        if mode == "slow":
            time.sleep(8)
        if mode == "fail":
            self.send_response(503)
            self.end_headers()
            return

        payload = '{"malformed":' if mode == "bad-json" else json.dumps(
            {"quote": "The real test is showing up.", "author": "Practice API"}
        )
        body = payload.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def log_message(self, _format, *_args):
        pass


def create_client(tmp_path, url):
    application = quote_app.create_app(
        {
            "TESTING": True,
            "DATABASE": str(tmp_path / "practice.sqlite3"),
            "QUOTES_URL": url,
        }
    )
    return application.test_client(), tmp_path / "practice.sqlite3"


def test_real_local_provider_normal_response_and_repeat_are_saved_once(tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), PracticeQuoteHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{server.server_port}/random"
        client, database = create_client(tmp_path, base_url)

        first = client.get("/api/quote")
        repeated = client.get("/api/quote?ignored=1")

        assert first.status_code == 200
        assert first.json["quote"]["text"] == "The real test is showing up."
        assert repeated.json["duplicate"] is True
        with sqlite3.connect(database) as connection:
            assert connection.execute("SELECT COUNT(*) FROM history").fetchone()[0] == 1
    finally:
        server.shutdown()
        server.server_close()


def test_real_local_provider_http_failure_returns_502_and_saved_history(tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), PracticeQuoteHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/random?mode=fail"
        client, database = create_client(tmp_path, url)
        with sqlite3.connect(database) as connection:
            connection.execute(
                "INSERT INTO history (text, author) VALUES (?, ?)",
                ("A prior thought.", "Practice API"),
            )

        response = client.get("/api/quote")

        assert response.status_code == 502
        assert response.json["history"][0]["text"] == "A prior thought."
    finally:
        server.shutdown()
        server.server_close()


def test_real_local_provider_slow_eight_second_response_hits_five_second_timeout(
    tmp_path,
):
    server = ThreadingHTTPServer(("127.0.0.1", 0), PracticeQuoteHandler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/random?mode=slow"
        client, _database = create_client(tmp_path, url)
        started = time.monotonic()

        response = client.get("/api/quote")
        elapsed = time.monotonic() - started

        assert response.status_code == 502
        assert response.json["error"]["code"] == "quote_timeout"
        assert 4.5 <= elapsed < 7
    finally:
        server.shutdown()
        server.server_close()


def test_real_local_provider_malformed_json_is_rejected(tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), PracticeQuoteHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/random?mode=bad-json"
        client, _database = create_client(tmp_path, url)

        response = client.get("/api/quote")

        assert response.status_code == 502
        assert response.json["error"]["code"] == "invalid_quote_response"
    finally:
        server.shutdown()
        server.server_close()
