import os
import sqlite3
from datetime import datetime, timezone

import requests
from flask import Flask, current_app, jsonify, render_template, request


QUOTES_URL = "https://dummyjson.com/quotes/random"


def get_connection():
    connection = sqlite3.connect(current_app.config["DATABASE"], timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database(app):
    with app.app_context():
        connection = get_connection()
        try:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    author TEXT NOT NULL,
                    fetched_at TEXT NOT NULL,
                    UNIQUE (text, author)
                )
                """
            )
            connection.commit()
        finally:
            connection.close()


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE=os.environ.get(
            "DATABASE_PATH", os.path.join(app.root_path, "quoteflow.sqlite3")
        ),
        QUOTES_URL=QUOTES_URL,
        CORS_ORIGINS=os.environ.get("CORS_ORIGINS", ""),
    )
    if test_config:
        app.config.update(test_config)
    initialize_database(app)

    @app.after_request
    def add_cors_headers(response):
        origin = request.headers.get("Origin")
        allowed_origins = {
            item.strip().rstrip("/")
            for item in current_app.config["CORS_ORIGINS"].split(",")
            if item.strip()
        }
        if origin and origin.rstrip("/") in allowed_origins:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            response.headers["Access-Control-Allow-Headers"] = "Content-Type"
            response.headers.add("Vary", "Origin")
        return response

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.post("/api/quote")
    def generate_quote():
        try:
            response = requests.get(current_app.config["QUOTES_URL"], timeout=5)
        except requests.Timeout:
            return api_error(
                "quote_timeout",
                "The quote service took too long to respond. Please try again.",
                504,
            )
        except requests.RequestException:
            return api_error(
                "quote_service_unavailable",
                "We couldn't reach the quote service. Please try again shortly.",
                502,
            )

        if response.status_code != 200:
            return api_error(
                "quote_service_error",
                "The quote service is temporarily unavailable. Please try again.",
                502,
            )

        try:
            payload = response.json()
        except (ValueError, requests.exceptions.JSONDecodeError):
            return api_error(
                "invalid_quote_response",
                "The quote service returned an unexpected response. Please try again.",
                502,
            )

        if not isinstance(payload, dict):
            return api_error(
                "invalid_quote_response",
                "The quote service returned an unexpected response. Please try again.",
                502,
            )
        quote_text = payload.get("quote")
        author = payload.get("author")
        if (
            not isinstance(quote_text, str)
            or not quote_text.strip()
            or not isinstance(author, str)
            or not author.strip()
        ):
            return api_error(
                "invalid_quote_response",
                "The quote service returned an incomplete quote. Please try again.",
                502,
            )

        fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        connection = None
        try:
            connection = get_connection()
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO history (text, author, fetched_at)
                VALUES (?, ?, ?)
                """,
                (quote_text.strip(), author.strip(), fetched_at),
            )
            connection.commit()
            saved_quote = connection.execute(
                """
                SELECT id, text, author, fetched_at
                FROM history
                WHERE text = ? AND author = ?
                """,
                (quote_text.strip(), author.strip()),
            ).fetchone()
        except sqlite3.Error:
            current_app.logger.exception("Unable to save generated quote")
            return api_error(
                "database_error",
                "We couldn't save this quote right now. Please try again.",
                500,
            )
        finally:
            if connection is not None:
                connection.close()

        if saved_quote is None:
            current_app.logger.error("Saved quote could not be retrieved")
            return api_error(
                "database_error",
                "We couldn't save this quote right now. Please try again.",
                500,
            )

        return jsonify(
            {
                "success": True,
                "quote": dict(saved_quote),
                "duplicate": cursor.rowcount == 0,
            }
        )

    @app.get("/api/history")
    def quote_history():
        connection = None
        try:
            connection = get_connection()
            rows = connection.execute(
                """
                SELECT id, text, author, fetched_at
                FROM history
                ORDER BY fetched_at DESC, id DESC
                LIMIT 10
                """
            ).fetchall()
        except sqlite3.Error:
            current_app.logger.exception("Unable to load quote history")
            return api_error(
                "database_error",
                "Quote history is temporarily unavailable.",
                500,
            )
        finally:
            if connection is not None:
                connection.close()
        return jsonify({"success": True, "history": [dict(row) for row in rows]})

    @app.get("/api/stats")
    def quote_stats():
        connection = None
        try:
            connection = get_connection()
            total = connection.execute(
                "SELECT COUNT(*) AS total FROM history"
            ).fetchone()["total"]
        except sqlite3.Error:
            current_app.logger.exception("Unable to load quote statistics")
            return api_error(
                "database_error",
                "Quote statistics are temporarily unavailable.",
                500,
            )
        finally:
            if connection is not None:
                connection.close()
        return jsonify({"success": True, "total": total})

    return app


def api_error(code, message, status):
    return jsonify({"success": False, "error": {"code": code, "message": message}}), status


app = create_app()


if __name__ == "__main__":
    app.run(debug=False)
