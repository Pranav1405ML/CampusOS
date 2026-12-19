# Timetable Agent MVP

A deliberately small terminal-based timetable agent:

1. `setup_db.py` validates Claude's flat Excel workbook and imports it into a SQL database.
2. `agent.py` accepts natural-language questions in the terminal.
3. Gemini chooses from four function tools; Python code executes all database queries.

No FastAPI server or frontend is required for this MVP. SQLite is the default database. PostgreSQL is supported via `DATABASE_URL`.

## Files

- `db.py`: engine, session factory and database setup.
- `models.py`: SQLAlchemy tables (`Faculty`, `Room`, `TimetableEntry`).
- `excel_ingestion.py`: Excel parsing and validation before writes.
- `setup_db.py`: validate and import/re-import the workbook transactionally.
- `queries.py`: deterministic SQL query functions and safe faculty/room resolution.
- `tools.py`: Gemini tool schemas and tool dispatcher.
- `agent.py`: terminal interface and Gemini Interactions API tool-calling loop.

## Quick start (Windows PowerShell)

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env`, set `GEMINI_API_KEY`, then run:

```powershell
python setup_db.py --validate-only
python setup_db.py
python agent.py
```

## Quick start (Linux/macOS/WSL)

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`, set `GEMINI_API_KEY`, then run:

```bash
python setup_db.py --validate-only
python setup_db.py
python agent.py
```

## Example questions

- `Show me the timetable for SY A on Monday.`
- `Is Professor Pramod free on Monday during period 3?`
- `Is room H309 free on Tuesday during periods 4 to 5?`
- `Find available labs on Wednesday during period 7.`

Period ranges are inclusive. The current workbook has numbered periods but this MVP does not yet have a verified period-to-clock-time mapping; ask using period numbers, not clock times.

## Important import behavior

- Parsing and structural validation happen before existing imported records are changed.
- The import runs inside one transaction. A failed import rolls back instead of leaving partial data.
- Running `python setup_db.py` replaces the three MVP imported tables; it does not append duplicates.
- The workbook's `CHECK:` faculty entries are imported as `verified=False` and printed as warnings. Faculty-specific availability questions for those abbreviations will ask for verification rather than claim a potentially incorrect person's availability.
- Missing faculty or room references, duplicate identifiers, invalid periods, or duplicate timetable rows stop the import.

## PostgreSQL option

Create an empty database, install/use the included `psycopg` dependency, and set `DATABASE_URL` in `.env`:

```env
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@localhost:5432/timetable_db
```

Then run `python setup_db.py` again. For the first MVP run, SQLite is simpler and requires no external service.

## SDK note

This project uses `google-genai==2.32.0`, the official Python SDK version listed as the latest PyPI release on 2026-10-23, and the Gemini Interactions API for function-call/result handoffs. Model availability may differ by API key/project, so `GEMINI_MODEL` is configurable.

## Run the web frontend

This repository now includes a Streamlit dashboard while retaining the existing Gemini agent, SQLAlchemy database, query functions, and Excel importer.

```bash
pip install -r requirements.txt
streamlit run app.py
```

Open the local URL printed by Streamlit (usually `http://localhost:8501`). Add `GEMINI_API_KEY` to `.env` to enable the AI Assistant. The Overview, Timetable, and Data & Upload pages can be used without an API key; common schedule and room questions also run locally. Other prompts require Gemini.

The upload page expects the same validated workbook format as the existing importer: `Faculty`, `Rooms`, and `Timetable` sheets. Periods are numbered; no clock-time conversion is assumed.

### Conversation memory and offline queries

Try `SY A Monday`, then `What about Tuesday?`, or ask `Is H309 free on Monday in period 2?` followed by `And period 4?`. Recognized requests query the current database without calling Gemini. For other requests, Gemini receives up to four earlier exchanges (300 characters per question and 500 per answer) and can make up to three tool rounds.

Memory belongs to the current Streamlit session or CLI process. Use **Clear conversation** or type `/clear` in the CLI to reset it. Run `python -m unittest test_conversation` to test without a key.
