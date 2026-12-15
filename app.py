import os
import sqlite3
import threading
from datetime import datetime, timezone

import requests
from flask import Flask, current_app, jsonify, render_template, request


QUOTES_URL = "https://dummyjson.com/quotes/random"
QUOTE_TIMEOUT_SECONDS = 5


def get_db():
    connection = sqlite3.connect(current_app.config["DATABASE"], timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def get_connection():
    return get_db()


def init_db(app):
    with app.app_context():
        connection = get_db()
        try:
            table = connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'history'"
            ).fetchone()
            if table is None:
                connection.execute(
                    """
                    CREATE TABLE history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        text TEXT NOT NULL,
                        author TEXT NOT NULL,
                        fetched_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE (text, author)
                    )
                    """
                )
            else:
                columns = {
                    row["name"]: row
                    for row in connection.execute("PRAGMA table_info(history)")
                }
                indexes = connection.execute("PRAGMA index_list(history)").fetchall()
                has_unique_quote = any(
                    index["unique"]
                    and [
                        column["name"]
                        for column in connection.execute(
                            f"PRAGMA index_info('{index['name']}')"
                        )
                    ]
                    == ["text", "author"]
                    for index in indexes
                )
                timestamp_default = columns.get("fetched_at")
                needs_rebuild = (
                    not {"id", "text", "author", "fetched_at"}.issubset(columns)
                    or not timestamp_default
                    or "CURRENT_TIMESTAMP" not in str(timestamp_default["dflt_value"]).upper()
                    or not has_unique_quote
                )
                if needs_rebuild:
                    if not {"text", "author"}.issubset(columns):
                        raise sqlite3.DatabaseError(
                            "Existing history table is missing quote text or author columns"
                        )
                    connection.execute(
                        """
                        CREATE TABLE history_migrated (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            text TEXT NOT NULL,
                            author TEXT NOT NULL,
                            fetched_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                            UNIQUE (text, author)
                        )
                        """
                    )
                    if "id" in columns and "fetched_at" in columns:
                        connection.execute(
                            """
                            INSERT OR IGNORE INTO history_migrated (id, text, author, fetched_at)
                            SELECT id, text, author, COALESCE(fetched_at, CURRENT_TIMESTAMP)
                            FROM history ORDER BY id
                            """
                        )
                    elif "id" in columns:
                        connection.execute(
                            """
                            INSERT OR IGNORE INTO history_migrated (id, text, author)
                            SELECT id, text, author FROM history ORDER BY id
                            """
                        )
                    elif "fetched_at" in columns:
                        connection.execute(
                            """
                            INSERT OR IGNORE INTO history_migrated (text, author, fetched_at)
                            SELECT text, author, COALESCE(fetched_at, CURRENT_TIMESTAMP)
                            FROM history
                            """
                        )
                    else:
                        connection.execute(
                            """
                            INSERT OR IGNORE INTO history_migrated (text, author)
                            SELECT text, author FROM history
                            """
                        )
                    connection.execute("DROP TABLE history")
                    connection.execute(
                        "ALTER TABLE history_migrated RENAME TO history"
                    )

            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS favourites (
                    quote_id INTEGER PRIMARY KEY,
                    favorited_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (quote_id) REFERENCES history(id) ON DELETE CASCADE
                )
                """
            )
            connection.commit()
        except sqlite3.Error:
            connection.rollback()
            app.logger.exception("Unable to initialize the QuoteFlow database")
            raise
        finally:
            connection.close()


def initialize_database(app):
    return init_db(app)


def fetch_quote():
    response = requests.get(
        current_app.config["QUOTES_URL"], timeout=QUOTE_TIMEOUT_SECONDS
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Quote API response must be a JSON object")
    text = payload.get("quote")
    author = payload.get("author")
    if (
        not isinstance(text, str)
        or not text.strip()
        or not isinstance(author, str)
        or not author.strip()
    ):
        raise ValueError("Quote API response is missing quote text or author")
    return {"text": text.strip(), "author": author.strip()}


def save_quote(quote):
    connection = get_db()
    try:
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO history (text, author)
            VALUES (?, ?)
            """,
            (quote["text"], quote["author"]),
        )
        connection.commit()
        saved = connection.execute(
            """
            SELECT id, text, author, fetched_at
            FROM history WHERE text = ? AND author = ?
            """,
            (quote["text"], quote["author"]),
        ).fetchone()
        if saved is None:
            raise sqlite3.DatabaseError("Saved quote could not be retrieved")
        return dict(saved), cursor.rowcount == 0
    finally:
        connection.close()


def last_quotes(limit=10):
    connection = get_db()
    try:
        rows = connection.execute(
            """
            SELECT id, text, author, fetched_at,
                   EXISTS (SELECT 1 FROM favourites WHERE quote_id = history.id) AS is_favourite
            FROM history
            ORDER BY fetched_at DESC, id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


def api_error(code, message, status, **extra):
    return jsonify(
        {"success": False, "error": {"code": code, "message": message}, **extra}
    ), status


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE=os.environ.get(
            "DATABASE_PATH", os.path.join(app.root_path, "quoteflow.sqlite3")
        ),
        QUOTES_URL=os.environ.get("QUOTES_API", QUOTES_URL),
        CORS_ORIGINS=os.environ.get("CORS_ORIGINS", ""),
    )
    if test_config:
        app.config.update(test_config)
    init_db(app)
    app.extensions["quote_api_status"] = {
        "status": "unknown",
        "checked_at": None,
        "lock": threading.Lock(),
    }

    @app.after_request
    def add_response_headers(response):
        origin = request.headers.get("Origin")
        allowed_origins = {
            item.strip().rstrip("/")
            for item in current_app.config["CORS_ORIGINS"].split(",")
            if item.strip()
        }
        if origin and origin.rstrip("/") in allowed_origins:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
            response.headers["Access-Control-Allow-Headers"] = "Content-Type"
            response.headers.add("Vary", "Origin")
        if request.path == "/api/quote":
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/quote")
    def generate_quote():
        status = app.extensions["quote_api_status"]
        try:
            quote = fetch_quote()
        except requests.Timeout:
            app.logger.exception("Quote provider request timed out")
            update_api_status(status, "unavailable")
            return quote_failure(
                "quote_timeout",
                "The quote service took too long to respond. Please try again.",
                502,
            )
        except requests.exceptions.JSONDecodeError:
            app.logger.exception("Quote provider returned invalid JSON")
            update_api_status(status, "unavailable")
            return quote_failure(
                "invalid_quote_response",
                "The quote service returned an unexpected response. Please try again.",
                502,
            )
        except requests.RequestException:
            app.logger.exception("Quote provider request failed")
            update_api_status(status, "unavailable")
            return quote_failure(
                "quote_service_unavailable",
                "We couldn't reach the quote service. Please try again shortly.",
                502,
            )
        except ValueError:
            app.logger.exception("Quote provider returned an invalid response")
            update_api_status(status, "unavailable")
            return quote_failure(
                "invalid_quote_response",
                "The quote service returned an unexpected response. Please try again.",
                502,
            )
        update_api_status(status, "connected")
        try:
            saved_quote, duplicate = save_quote(quote)
            history = last_quotes()
        except sqlite3.Error:
            app.logger.exception("Unable to save or load generated quote")
            return api_error(
                "database_error",
                "We couldn't save this quote right now. Please try again.",
                500,
            )
        return jsonify(
            {
                "success": True,
                "quote": saved_quote,
                "history": history,
                "duplicate": duplicate,
            }
        )

    def quote_failure(code, message, http_status):
        try:
            history = last_quotes()
        except sqlite3.Error:
            app.logger.exception("Unable to load saved history after quote failure")
            history = []
        return api_error(code, message, http_status, history=history)

    @app.get("/api/history")
    def quote_history():
        try:
            history = last_quotes()
        except sqlite3.Error:
            current_app.logger.exception("Unable to load quote history")
            return api_error(
                "database_error", "Quote history is temporarily unavailable.", 500
            )
        return jsonify({"success": True, "history": history})

    @app.get("/api/history/all")
    def full_quote_history():
        try:
            page = max(1, int(request.args.get("page", "1")))
            per_page = min(50, max(1, int(request.args.get("per_page", "10"))))
        except ValueError:
            return api_error(
                "invalid_pagination", "Choose a valid history page.", 400
            )
        query = request.args.get("q", "").strip()
        search_pattern = f"%{query}%"
        connection = None
        try:
            connection = get_db()
            total = connection.execute(
                """
                SELECT COUNT(*) AS total FROM history
                WHERE (? = '' OR text LIKE ? OR author LIKE ?)
                """,
                (query, search_pattern, search_pattern),
            ).fetchone()["total"]
            rows = connection.execute(
                """
                SELECT h.id, h.text, h.author, h.fetched_at,
                       EXISTS (SELECT 1 FROM favourites f WHERE f.quote_id = h.id) AS is_favourite
                FROM history h
                WHERE (? = '' OR h.text LIKE ? OR h.author LIKE ?)
                ORDER BY h.fetched_at DESC, h.id DESC
                LIMIT ? OFFSET ?
                """,
                (
                    query,
                    search_pattern,
                    search_pattern,
                    per_page,
                    (page - 1) * per_page,
                ),
            ).fetchall()
        except sqlite3.Error:
            current_app.logger.exception("Unable to load full quote history")
            return api_error(
                "database_error", "Quote history is temporarily unavailable.", 500
            )
        finally:
            if connection is not None:
                connection.close()
        pages = (total + per_page - 1) // per_page
        return jsonify(
            {
                "success": True,
                "history": [dict(row) for row in rows],
                "page": page,
                "per_page": per_page,
                "total": total,
                "pages": pages,
            }
        )

    @app.get("/api/stats")
    def quote_stats():
        connection = None
        try:
            connection = get_db()
            row = connection.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM history) AS total,
                    (SELECT COUNT(*) FROM history WHERE date(fetched_at) = date('now')) AS today,
                    (SELECT COUNT(*) FROM favourites) AS favourites
                """
            ).fetchone()
        except sqlite3.Error:
            current_app.logger.exception("Unable to load quote statistics")
            return api_error(
                "database_error", "Quote statistics are temporarily unavailable.", 500
            )
        finally:
            if connection is not None:
                connection.close()
        status = app.extensions["quote_api_status"]
        with status["lock"]:
            api_status = {
                "status": status["status"],
                "checked_at": status["checked_at"],
            }
        return jsonify(
            {
                "success": True,
                "total": row["total"],
                "today": row["today"],
                "favourites": row["favourites"],
                "api": api_status,
            }
        )

    @app.get("/api/favourites")
    def get_favourites():
        connection = None
        try:
            connection = get_db()
            rows = connection.execute(
                """
                SELECT h.id, h.text, h.author, h.fetched_at, f.favorited_at,
                       1 AS is_favourite
                FROM favourites f
                JOIN history h ON h.id = f.quote_id
                ORDER BY f.favorited_at DESC, h.id DESC
                """
            ).fetchall()
        except sqlite3.Error:
            current_app.logger.exception("Unable to load favourite quotes")
            return api_error(
                "database_error", "Favourites are temporarily unavailable.", 500
            )
        finally:
            if connection is not None:
                connection.close()
        return jsonify({"success": True, "favourites": [dict(row) for row in rows]})

    @app.post("/api/favourites")
    def add_favourite():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_error(
                "invalid_quote", "Choose a saved quote to add to favourites.", 400
            )
        text = payload.get("text")
        author = payload.get("author")
        if not isinstance(text, str) or not text.strip() or not isinstance(author, str) or not author.strip():
            return api_error(
                "invalid_quote", "Choose a saved quote to add to favourites.", 400
            )
        connection = None
        try:
            connection = get_db()
            quote = connection.execute(
                "SELECT id, text, author FROM history WHERE text = ? AND author = ?",
                (text.strip(), author.strip()),
            ).fetchone()
            if quote is None:
                return api_error(
                    "quote_not_found", "Generate and save this quote before favouriting it.", 404
                )
            connection.execute(
                "INSERT OR IGNORE INTO favourites (quote_id) VALUES (?)",
                (quote["id"],),
            )
            connection.commit()
            return jsonify({"success": True, "quote_id": quote["id"], "favourite": True})
        except sqlite3.Error:
            current_app.logger.exception("Unable to save favourite quote")
            return api_error(
                "database_error", "We couldn't save this favourite right now.", 500
            )
        finally:
            if connection is not None:
                connection.close()

    @app.delete("/api/favourites/<int:quote_id>")
    def remove_favourite(quote_id):
        connection = None
        try:
            connection = get_db()
            connection.execute(
                "DELETE FROM favourites WHERE quote_id = ?", (quote_id,)
            )
            connection.commit()
        except sqlite3.Error:
            current_app.logger.exception("Unable to remove favourite quote")
            return api_error(
                "database_error", "We couldn't update this favourite right now.", 500
            )
        finally:
            if connection is not None:
                connection.close()
        return jsonify({"success": True, "quote_id": quote_id, "favourite": False})

    return app


def update_api_status(status, result):
    with status["lock"]:
        status["status"] = result
        status["checked_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")


app = create_app()


if __name__ == "__main__":
    app.run(debug=False)
