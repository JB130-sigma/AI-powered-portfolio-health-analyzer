# AI-Based Mutual Fund Portfolio Health Analyzer

An end-to-end financial data platform, portfolio accounting engine, risk & health analytics system, and grounded AI advisor backed by **PostgreSQL 18**, **FastAPI**, **Ollama (`llama3`)**, and **React + Vite**.

---

## Architecture Overview

1. **Module A — Data Foundation & AMFI ETL (`app/downloader/`, `app/parser/`, `app/validator/`, `app/loader/`, `app/scheduler/`, `main.py`)**
   - Automated daily ingestion of AMFI `NAVAll.txt` with archival in `data/archive/`.
   - Auto-synchronizes newly launched AMFI schemes into `scheme_master` prior to `nav_history` insertion.
   - Strict validation (`nav > 0`, valid dates, intra-batch deduplication) with rejection logging (`etl_rejected_records`).
   - Immutable historical NAVs (`ON CONFLICT DO NOTHING`) with conflict detection logged to `nav_discrepancies`.
   - Versioned SQL migrations via `app/database/migrator.py`.

2. **Module B — Portfolio Management & Auth (`app/auth/`, `app/schemes/`, `app/portfolio/`)**
   - JWT authentication with `bcrypt` password hashing and per-user portfolio authorization isolation.
   - Multi-portfolio CRUD, live AMFI scheme search (`>16,500` schemes), and transaction ledger (`PURCHASE`, `SIP`, `REDEMPTION`, `DIVIDEND`) with unit-balance verification and CSV import/export.

3. **Module C — Portfolio Engine (`app/portfolio/engine.py`)**
   - FIFO unit-lot accounting including transaction charges.
   - Realized P&L, unrealized P&L, dividends, absolute return, CAGR, and exact-date XIRR (Newton-Raphson + bisection fallback).
   - Documented carry-forward NAV valuation policy with explicit `MISSING_NAV` and stale-NAV (`>7 days`) flags.

4. **Module D & E — Risk Analytics & Explainable Health Scoring (`app/analytics/`, `app/health/`)**
   - Cadence-normalized annualized volatility, Sharpe ratio (6.50% p.a. risk-free proxy), maximum drawdown, rolling returns, HHI concentration, AMFI asset-class allocation, and real `NIFTY_50_PROXY` benchmark comparison (scheme `120716`).
   - Transparent 6-factor, 100-point Portfolio Health Score with strengths, weaknesses, and data sufficiency flags.

5. **Module F — Grounded AI Portfolio Advisor (`app/advisor/`)**
   - Integrates locally with Ollama (`llama3:latest`) using structured JSON outputs from Modules C, D, and E.
   - Includes a deterministic grounded fallback when Ollama is offline, data-gap callouts, and mandatory financial disclaimers.

6. **Module H — Reporting (`app/reports/`)**
   - Downloadable CSV reports (`summary`, `performance`, `transactions`, `risk`, `health`) and multi-section ReportLab PDF reports.

7. **Module G — Frontend Dashboard (`frontend/`)**
   - Responsive React + Tailwind + Recharts dashboard served in production by FastAPI or in dev via Vite.

---

## Setup & Installation

### 1. Environment Configuration
Ensure `.env` exists in the repository root with PostgreSQL settings:
```env
DB_HOST=localhost
DB_PORT=5432
DB_NAME=nav_etl
DB_USER=postgres
DB_PASSWORD=your_password
JWT_SECRET_KEY=replace-with-a-strong-random-secret
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3:latest
AUTO_ETL_ENABLED=true
ETL_POLL_INTERVAL_MINUTES=60

# Google OAuth 2.0 ("Continue with Google")
GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=your-client-secret
GOOGLE_REDIRECT_URI=http://127.0.0.1:8000/api/v1/auth/google/callback
FRONTEND_URL=http://127.0.0.1:8000
```

### 2. Backend Setup & Database Migrations
```powershell
.\venv\Scripts\activate
pip install -r requirements.txt
python -m app.database.migrator
```

### 3. Run ETL & Archive Backfill
```powershell
python main.py --backfill   # idempotently load archived files in data/archive/
python main.py              # run daily AMFI NAV ETL (skips if already succeeded today)
python main.py --force      # force re-run today
```

### 4. Frontend Build & Run
```powershell
cd frontend
npm install
npm run build   # builds frontend/dist for FastAPI static serving
```

### 5. Start the Application
**Production / Unified Server (FastAPI serving API + built React UI):**
```powershell
.\venv\Scripts\uvicorn.exe app.api.main:app --host 127.0.0.1 --port 8000
```
Open `http://127.0.0.1:8000` (API docs at `http://127.0.0.1:8000/docs`).

**Development Mode (Hot Reload Frontend + Backend):**
- Terminal 1: `.\venv\Scripts\uvicorn.exe app.api.main:app --reload --port 8000`
- Terminal 2: `cd frontend; npm run dev` (open `http://localhost:5173`)

**Optional Local AI (Ollama):**
```powershell
ollama serve
ollama run llama3:latest
```

---

## Running Automated Tests
```powershell
.\venv\Scripts\pytest.exe
```
