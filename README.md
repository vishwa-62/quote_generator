# QuoteFlow

**A Little Inspiration, Every Day.** QuoteFlow is a responsive, single-page quote generator that retrieves inspirational quotes through a Flask backend, saves each unique quote to SQLite, and keeps a searchable history across browser refreshes and server restarts.

## Internship task

VirtualWorks Full Stack Development Internship — Task 4: Quote Generator with History.

## Project objectives

- Connect an HTML, CSS, and JavaScript frontend to a Python Flask REST API.
- Retrieve random quotes from DummyJSON without exposing external API requests to the browser.
- Persist unique quotes and timestamps in SQLite.
- Present a polished, accessible, responsive interface with an enduring quote history.

## Features

- Generate quotes from `https://dummyjson.com/quotes/random` via the Flask backend with a five-second request timeout.
- Validate upstream responses and return friendly, structured JSON errors for timeouts, connectivity issues, invalid responses, and unexpected status codes.
- Save quotes with a database-level unique constraint and parameterized `INSERT OR IGNORE` SQL.
- Keep the latest ten unique quotes, searchable by quote text or author, and show each saved timestamp.
- Preserve the current quote and existing history when quote generation fails.
- Copy and share quotes (native Web Share where supported, clipboard fallback where available).
- Toggle and remember light/dark themes; show quote counts, loading feedback, and accessible notifications.
- Initialize the database automatically without deleting existing data.

## Technology stack

| Area | Technology |
| --- | --- |
| Frontend | HTML5, CSS3, vanilla JavaScript, Fetch API |
| Backend | Python 3, Flask, Requests |
| Database | SQLite |
| Quote provider | DummyJSON Quotes API |
| Tests | pytest, Flask test client, mocked Requests calls |

## System architecture

```text
Browser (HTML/CSS/JavaScript)
  ├── POST /api/quote ── Flask ── Requests (5-second timeout) ── DummyJSON
  │                         └── SQLite: INSERT OR IGNORE
  ├── GET /api/history ─── Flask ── SQLite (latest 10)
  └── GET /api/stats ───── Flask ── SQLite (unique quote count)
```

The browser only communicates with this application. The external quotes service is called server-side.

## Database schema

The application creates `quoteflow.sqlite3` in the project directory on startup.

```sql
CREATE TABLE history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    author TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    UNIQUE (text, author)
);
```

History is ordered by `fetched_at DESC, id DESC`. The unique constraint and `INSERT OR IGNORE` prevent duplicate quote/author pairs, including concurrent inserts. Duplicate generations return the existing saved record and do not change its original fetched timestamp.

## REST API

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/` | Render the QuoteFlow application. |
| `POST` | `/api/quote` | Fetch, validate, and save a random quote. |
| `GET` | `/api/history` | Return up to ten latest saved quotes. |
| `GET` | `/api/stats` | Return the total number of saved unique quotes. |

Successful quote response:

```json
{
  "success": true,
  "quote": {
    "id": 1,
    "text": "Quote content",
    "author": "Quote author",
    "fetched_at": "2026-01-01T12:00:00+00:00"
  },
  "duplicate": false
}
```

Errors use a consistent envelope with a stable code and user-safe message:

```json
{
  "success": false,
  "error": {
    "code": "quote_timeout",
    "message": "The quote service took too long to respond. Please try again."
  }
}
```

Quote upstream timeouts return `504`; upstream connectivity, status, or response validation errors return `502`; database errors return `500`. History and statistics responses use `{"success": true, "history": [...]}` and `{"success": true, "total": 0}` respectively.

## External API

QuoteFlow uses the [DummyJSON random quote endpoint](https://dummyjson.com/quotes/random). Its response must contain non-empty string values for `quote` and `author`. Requests are made only by Flask using the Python Requests library and a five-second timeout.

## Installation and setup

Requires Python 3.10 or later and internet access to install packages and retrieve quotes.

From the project directory in PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If PowerShell prevents environment activation, call the environment's Python directly as shown below.

## Run the application

```powershell
.\.venv\Scripts\python.exe app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). The database and schema are initialized automatically at startup; saved quotes remain in the local SQLite file after stopping and restarting the server.

## Deploy to GitHub Pages

GitHub Pages serves static files only; it cannot run Flask or SQLite. The repository root `index.html` provides the static frontend, while the Flask API must be hosted separately for quote generation and saved history.

1. In GitHub, enable **Settings → Pages → Deploy from a branch**, select `main` and `/ (root)`. The site will then load the QuoteFlow app instead of displaying the README.
2. Deploy the included `render.yaml` as a Render Blueprint. It configures the Flask API, an allow-listed GitHub Pages CORS origin, and a persistent SQLite disk. **The Blueprint uses a paid Render Starter service and persistent disk; review Render's current pricing before deploying.**
3. Copy the API base URL shown by Render (for example, `https://your-service.onrender.com`) into `static/js/config.js`:

   ```js
   window.QUOTEFLOW_API_BASE_URL = "https://your-service.onrender.com";
   ```

4. Commit and push that URL configuration. GitHub Pages will redeploy the frontend, which then calls the Flask service. Keep the API URL free of a trailing slash.

Until the separate backend is deployed and configured, GitHub Pages can display the app UI but cannot generate or persist quotes; it shows a setup notification rather than calling DummyJSON directly from the browser.

## Testing

Run the automated backend suite:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Tests use mocked upstream responses and a temporary SQLite database to cover backend proxying, the five-second timeout, unique insert behavior, history ordering and limit, persistence across app recreation, network and timeout failures, malformed payloads, unexpected HTTP status, and page rendering.

**Latest test run:** `python -m pytest -q` — 17 passed. The suite was run successfully during deployment-fix validation.

**Manual browser checks:** On the live local app, quote generation updated the quote/history, copy displayed a success notification, and unsupported native sharing used the clipboard fallback. History search and light/dark theme switching worked. The static GitHub Pages entry point and its CSS/JavaScript load from the repository root. A 390px mobile viewport had no horizontal overflow. A simulated `504` displayed a friendly error while preserving the displayed quote and history. Browser permission and native-share behavior can vary by browser.

## Application screenshot

![QuoteFlow application](screenshots/quoteflow.png)

The screenshot is captured from the running local application. To recapture it, start the Flask server, open `http://127.0.0.1:5000` in a browser at the desired viewport size, and save a PNG as `screenshots/quoteflow.png`.

## Future enhancements

- Add quote categories, favorites, and user-managed collections.
- Offer optional scheduled quote delivery.
- Add pagination and server-side history search for larger collections.
- Introduce deployment configuration and a production WSGI server.
