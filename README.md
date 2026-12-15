# QuoteFlow

**Words That Inspire. Moments That Matter.**

QuoteFlow is a responsive quote discovery dashboard built for the VirtualWorks Full Stack Development Internship, Task 4: **Quote Generator with History**. It retrieves quotes through Flask, keeps a durable SQLite collection, and lets you search, favourite, copy, and share the words you want to remember.

## Features

- Discover quotes from DummyJSON through the Python backend (5-second request timeout).
- Preserve the official `GET /api/quote` generation flow and include recent history in its response.
- Save unique quote/author pairs in SQLite, without losing history on restart.
- See the latest ten quotes, with full-history pagination and text/author search.
- Favourite and unfavourite saved quotes; favourites persist in SQLite.
- View live statistics for total unique quotes, quotes saved today, and favourites.
- See API connection status after a real upstream request.
- Copy and share quotes, with a clipboard fallback when native sharing is unavailable.
- Switch between persistent light and dark themes.
- Use the interface on desktop, tablet, and mobile.
- Receive helpful error messages while technical upstream details are logged server-side.

## Technology

- Python 3, Flask, Requests, SQLite
- HTML, CSS, vanilla JavaScript
- pytest and Flask's test client

No client-side framework or Node.js runtime is needed.

## Architecture

```text
Browser (templates/index.html; static/css and static/js)
  ├── GET /api/quote ── Flask ── Requests (5 seconds) ── DummyJSON
  │                         └── SQLite history + recent-history response
  ├── GET /api/history ─── Flask ── latest ten saved quotes
  ├── GET /api/history/all ─ Flask ─ paginated/searchable saved quotes
  ├── GET/POST/DELETE /api/favourites ─ Flask ─ SQLite
  └── GET /api/stats ─── Flask ── SQLite counts and latest API status
```

External quote requests are made only from Flask. The browser never calls DummyJSON directly.

## Database

The database path defaults to `quoteflow.sqlite3` in the project root. Set `DATABASE_PATH` to use another file.

```sql
CREATE TABLE history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    author TEXT NOT NULL,
    fetched_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (text, author)
);

CREATE TABLE favourites (
    quote_id INTEGER PRIMARY KEY REFERENCES history(id) ON DELETE CASCADE,
    favorited_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
```

Initialization is automatic. A legacy `history` table is migrated in place while preserving existing rows. New quote inserts use parameterized SQL and `INSERT OR IGNORE`; duplicate requests keep the original saved timestamp.

## API

All responses are JSON. Quote-generation failures return HTTP 502 and include the existing saved history where available.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Serve the dashboard |
| `GET` | `/api/quote` | Fetch, validate, save and return a quote plus recent history |
| `GET` | `/api/history` | Return the latest 10 unique quotes |
| `GET` | `/api/history/all?page=1&per_page=10&q=` | Search and paginate all saved quotes |
| `GET` | `/api/favourites` | List favourites |
| `POST` | `/api/favourites` | Favourite a saved quote using `{"text":"…","author":"…"}` |
| `DELETE` | `/api/favourites/<quote_id>` | Remove a favourite |
| `GET` | `/api/stats` | Return total, today, favourite counts and API status |

Successful quote generation keeps the requested response shape:

```json
{
  "success": true,
  "quote": {
    "id": 1,
    "text": "Quote content",
    "author": "Author name",
    "fetched_at": "2026-12-15T12:00:00+00:00"
  },
  "history": [],
  "duplicate": false
}
```

An upstream failure uses a friendly error envelope and retains history:

```json
{
  "success": false,
  "error": {
    "code": "quote_timeout",
    "message": "The quote service took too long to respond. Please try again."
  },
  "history": []
}
```

`GET /api/quote` responses are sent with no-cache headers. Provider timeouts, connection failures, HTTP errors, malformed JSON, and invalid quote fields return HTTP 502.

## Project structure

```text
quote-generator-with-history/
├── app.py
├── index.html                 # Static-host entry point
├── templates/
│   └── index.html             # Flask-served dashboard
├── static/
│   ├── css/style.css
│   └── js/
│       ├── config.js          # Optional deployed API base URL
│       └── script.js
├── tests/
│   ├── test_app.py
│   └── test_provider_integration.py
├── screenshots/
│   ├── quoteflow.png
│   └── quoteflow-dark.png
├── requirements.txt
├── render.yaml
└── .gitignore
```

## Run locally (Windows PowerShell)

From the project directory:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). The database initializes automatically. Use `Ctrl+C` to stop the server; restart it to verify saved history and favourites remain available.

To select a quote API URL for local testing, set `QUOTES_API` in the same PowerShell session before starting Flask:

```powershell
$env:QUOTES_API = "http://127.0.0.1:8080/quotes/random"
python app.py
```

To select a separate database:

```powershell
$env:DATABASE_PATH = ".\test-quotes.sqlite3"
python app.py
```

For regular use, leave `QUOTES_API` unset; QuoteFlow defaults to `https://dummyjson.com/quotes/random`.

## Tests and verification

Run the complete suite using the project virtual environment:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The backend tests use temporary SQLite databases, so automated tests do not alter the normal `quoteflow.sqlite3` database. The local HTTP-provider integration tests exercise successful generation, repeated quote de-duplication, an upstream HTTP failure, an eight-second slow response against the five-second timeout, and malformed JSON. The app tests cover HTTP contract, migration and preservation, restart persistence, latest-ten limits with 11 distinct rows, full-history paging and search, favourites, statistics, cache headers, CORS, and database/provider errors.

**Verified in this workspace:** `.\.venv\Scripts\python.exe -m pytest -q` — **28 passed in 9.62 seconds**.

**Browser verification:** Local Flask page loaded; real DummyJSON quote request and history save worked; favourite persisted; quote and author search worked; copy and unsupported-native-share clipboard fallback worked; theme toggled and persisted; no application page errors were observed; 390px mobile viewport had no horizontal overflow.

The starter-requested `README.txt`, `api_notes.md`, `no_duplicates.md`, `timeouts_and_errors.md`, `test_plan.md`, `mock_quotes_api.py`, and `README_template.md` were not present in the supplied workspace. The test suite therefore uses its own temporary local HTTP provider rather than claiming to have run the absent official mock utility.

## Screenshots

Captured from the running local Flask application:

**Light theme**

![QuoteFlow dashboard in light theme](screenshots/quoteflow.png)

**Dark theme**

![QuoteFlow dashboard in dark theme](screenshots/quoteflow-dark.png)

To recapture them, run Flask, open `http://127.0.0.1:5000`, set the desired theme with the header toggle, and save a full-page screenshot to the corresponding file in `screenshots/`.

## Deployment note

The root `index.html` is a static-host entry point; static hosting cannot run Flask or SQLite. Deploy the Flask API separately and set its base URL in `static/js/config.js`. The included `render.yaml` configures the Flask service, persistent disk, and allow-listed GitHub Pages CORS origin. Review the provider's current hosting and disk pricing before deploying.

## Credits

- Quote content API: [DummyJSON Quotes](https://dummyjson.com/docs/quotes)
- Internship task: VirtualWorks Full Stack Development Internship, Task 4
