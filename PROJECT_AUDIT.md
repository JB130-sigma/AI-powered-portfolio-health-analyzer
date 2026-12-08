# PROJECT AUDIT — AI-Based Mutual Fund Portfolio Health Analyzer

**Audit Date:** 2026-12-08  
**Repository:** `c:\Users\HP\Desktop\NAV-etl-system`  
**Database Engine Verified:** PostgreSQL 18.4 (x86_64-windows)

---

## 1. Executive Summary

The repository currently implements **only a standalone Python NAV ETL pipeline** (`NAV-etl-system`) backed by a local PostgreSQL 18.4 database (`scheme_master`, `nav_history`, `audit_log`). There is **no backend API, no authentication, no portfolio schema, no financial/risk/health calculation engine, no AI advisor integration, no reporting module, no frontend dashboard, and no automated test suite**.

Contrary to the historical note that the last NAV import was 28 August 2026, live database and archive inspection shows:
- `scheme_master` holds **16,409 schemes** (loaded once on `2026-08-30` from `data/master/SchemeData3008262127SS.csv`).
- `nav_history` holds **77,332 rows** across **14,363 distinct schemes** and **845 distinct dates** (`2008-10-02` to `2026-09-14`).
- The last successful `NAV_ETL` execution in `audit_log` was **`2026-09-12`** (business date `2026-09-11`).
- **All 27 consecutive `NAV_ETL` runs from `2026-09-23` to `2026-11-20` (audit IDs 31–57) failed** due to foreign key constraint `fk_scheme` violations on `nav_history` caused by new AMFI scheme codes (e.g., `154734`, `154768`, `154740`) missing from the static `scheme_master` CSV.
- `data/archive/` contains **31 archived AMFI files** (`NAV_2026-08-29.txt` through `NAV_2026-11-20.txt`), and `data/raw/NAVAll.txt` (dated `2026-11-20`) contains **164 scheme codes** absent from `scheme_master`.

---

## 2. Existing Architecture

Current runtime flow (batch CLI / Windows Task Scheduler via `run_etl.bat`):

```text
run_etl.bat
  └─> main.py (run_etl)
        ├─> app/scheduler/recovery.py      (already_imported_today -> queries audit_log)
        ├─> app/downloader/downloader.py   (downloads AMFI NAVAll.txt -> data/raw/ + data/archive/)
        ├─> app/parser/txt_parser.py       (parses semicolon-delimited Open Ended lines)
        ├─> app/validator/validator.py     (casts scheme_code->int, nav->Decimal, nav_date->date)
        ├─> app/loader/loader.py           (UPSERT into nav_history via psycopg2 execute_values)
        └─> app/utils/logger.py            (writes execution metadata to audit_log)

scripts/load_scheme_master.py
  └─> app/loader/csv_loader.py             (reads static CSV -> UPSERT into scheme_master)
```

---

## 3. Technology Stack

### Observed in Repository & Environment
| Layer | Technology | Version / Details |
| :--- | :--- | :--- |
| Language | Python | `3.11` (via `venv/`) |
| Database | PostgreSQL | `18.4` on Windows (`psycopg2-binary 2.9.12`) |
| Data / Parsing | `pandas 3.0.5`, `numpy 2.4.6` | CSV scheme master loading |
| HTTP Client | `requests 2.34.2` | AMFI `NAVAll.txt` download |
| Config | `python-dotenv 1.2.3` | `.env` + `config.py` |
| Automation | Windows batch (`run_etl.bat`) | Intended for Task Scheduler |
| Installed Host Tools (unused so far) | Node.js `v24.14.0`, `npm`, `git`, `ollama` (`llama3:latest`, 4.7 GB) | Available locally for Frontend & AI Advisor |

### Missing from Repository Dependencies
- No `requirements.txt` (`reqirements.txt` exists with a typo and **0 bytes**).
- No web framework (`fastapi`, `uvicorn`), migration tool (`alembic`), auth/crypto (`passlib`/`bcrypt`, `pyjwt`), testing (`pytest`), or PDF reporting (`reportlab`/`weasyprint`).

---

## 4. Module Inventory & Status

### Completed / Mostly Working Modules
| Component | File(s) | Status | Notes |
| :--- | :--- | :--- | :--- |
| Config & Env Loading | `config.py`, `.env` | Working | Loads PostgreSQL credentials and AMFI URL/paths. |
| DB Connection | `app/database/connection.py` | Working (basic) | Returns raw `psycopg2` connection; no pooling or context manager. |
| AMFI Downloader | `app/downloader/downloader.py` | Working | Downloads `NAVAll.txt`, saves to `data/raw/` and `data/archive/NAV_YYYY-MM-DD.txt`. |
| Audit Logger | `app/utils/logger.py` | Working | Inserts run telemetry into `audit_log`. |
| Same-Day Retry Guard | `app/scheduler/recovery.py` | Working (basic) | Checks `audit_log` for today's `SUCCESS` on `NAV_ETL`. |

### Incomplete / Broken Modules
| Component | File(s) | Current State & Gaps |
| :--- | :--- | :--- |
| **Schema & Migrations** | `app/database/schema.sql` | **Empty (0 bytes)**. Actual tables exist only in the live DB; no migration framework exists. |
| **Scheme Master Loader** | `app/loader/csv_loader.py`, `scripts/load_scheme_master.py` | Only loads a static snapshot CSV (`SchemeData3008262127SS.csv`); inserts `'NaN'` string for missing ISINs (`1,419` rows affected); `except` block prints unbound `total`; no auto-sync with new schemes in `NAVAll.txt`. |
| **NAV Parser** | `app/parser/txt_parser.py` | Parses only `scheme_code`, `nav`, `nav_date`. Comments out `amc`, `fund_category`, `scheme_name`, `plan`, `option_name`, `isin_div_payout`, `isin_growth`. Only matches `Open Ended Schemes(` (ignores `Close Ended Schemes(` and `Interval Fund Schemes(`). |
| **NAV Validator** | `app/validator/validator.py` | Does **not** reject `nav <= 0` (`1,021` zero-NAV rows currently in `nav_history`), does not deduplicate `(scheme_code, nav_date)` within a batch, does not validate future/anomalous dates, and mutates input dicts in place. |
| **NAV Loader** | `app/loader/loader.py` | Fails the entire batch on `fk_scheme` violation when `NAVAll.txt` introduces new schemes; uses `ON CONFLICT DO UPDATE` (silently overwriting historical NAV values instead of preserving history / auditing changes); contains 90 lines of dead commented-out code. |
| **ETL Orchestrator** | `main.py` | `except` block references `business_date` which is unbound if download/parse/validate fails before line 34; no backfill/recovery for archived or missed dates; contains 150 lines of dead commented-out prototype code. |
| **Documentation & Packaging** | `README.md`, `reqirements.txt` | Both are **0 bytes** (`reqirements.txt` is misspelled). Only external `.docx` exists. |

### Missing Modules (Required for Target System)
1. **Backend REST API** (FastAPI application, routers, Pydantic schemas, centralized error handling, OpenAPI docs).
2. **Module B — Portfolio Management**: User registration/auth (JWT + password hashing), multi-portfolio CRUD, scheme search/filtering, transaction management (`PURCHASE`, `REDEMPTION`, `SIP`, `DIVIDEND`), CSV import/export.
3. **Module C — Portfolio Engine**: Exact cash-flow and unit-lot accounting (FIFO/lot tracking, partial redemptions, transaction charges, valuation policy for missing NAVs, realized/unrealized P&L, Absolute Return, CAGR, XIRR, fund/portfolio allocations).
4. **Module D — Risk Analytics**: Historical volatility, annualized standard deviation, Sharpe ratio, maximum drawdown, rolling returns, benchmark data & comparison, scheme/category/asset-class concentration.
5. **Module E — Portfolio Health Scoring**: Explainable multi-factor scoring model with transparent factor weights, strengths, weaknesses, and risk classification.
6. **Module F — AI Portfolio Advisor**: Grounded Ollama (`llama3:latest`) integration consuming structured Portfolio Engine + Risk + Health outputs with strict anti-hallucination and financial disclaimer guardrails.
7. **Module G — Frontend Dashboard**: Responsive fintech web UI (Overview, Holdings, Transactions, Risk Analytics, Health Score, AI Advisor, Reports, Profile/Settings).
8. **Module H — Reporting**: PDF and CSV report generation (Summary, Fund-wise Performance, Transactions, Risk Analysis, Portfolio Health).
9. **Automated Test Suite**: `pytest` unit and integration tests across ETL, Portfolio Engine, Risk, Health, Auth/API, and Dashboard integration.

---

## 5. Verified Database Structure (`PostgreSQL 18.4`)

### `scheme_master` (16,409 rows)
| Column | Type | Nullable | Default |
| :--- | :--- | :--- | :--- |
| `scheme_code` | `integer` | NO | — (PK: `scheme_master_pkey`) |
| `amc` | `character varying` | NO | — (Index: `idx_amc`) |
| `scheme_name` | `text` | NO | — |
| `created_at` | `timestamp without time zone` | YES | `CURRENT_TIMESTAMP` |
| `scheme_type` | `character varying` | YES | — |
| `scheme_category` | `character varying` | YES | — |
| `scheme_nav_name` | `character varying` | YES | — |
| `minimum_amount` | `numeric` | YES | — |
| `launch_date` | `date` | YES | — |
| `closure_date` | `date` | YES | — |
| `isin` | `character varying` | YES | — |

### `nav_history` (77,332 rows)
| Column | Type | Nullable | Default |
| :--- | :--- | :--- | :--- |
| `id` | `bigint` | NO | `nextval('import_log_id_seq'...)` / `nav_history_id_seq` (PK: `nav_history_pkey`) |
| `scheme_code` | `integer` | NO | — (FK: `fk_scheme` -> `scheme_master.scheme_code`) |
| `nav` | `numeric` | NO | — |
| `nav_date` | `date` | NO | — |
| `imported_at` | `timestamp without time zone` | YES | `CURRENT_TIMESTAMP` |

- **Unique Constraint:** `unique_daily_nav` on `(scheme_code, nav_date)`.
- **Missing Index:** No standalone index on `(nav_date)` or `(scheme_code, nav_date DESC)` explicitly beyond the unique index; adding `(nav_date)` and `(scheme_code, nav_date DESC)` will optimize latest-NAV and time-series queries.
- **Data Range Observed:** `nav_date` from `2008-10-02` to `2026-09-14`, `845` distinct dates, `14,363` distinct schemes, `0` orphan rows, **`1,021` rows with `nav <= 0` (`0.0000`)**.

### `audit_log` (56 rows)
| Column | Type | Nullable | Default |
| :--- | :--- | :--- | :--- |
| `id` | `bigint` | NO | `nextval('import_log_id_seq'::regclass)` (PK: `import_log_pkey`) |
| `execution_date` | `date` | NO | — |
| `total_records` | `integer` | NO | — |
| `inserted_records` | `integer` | NO | — |
| `rejected_records` | `integer` | NO | — |
| `execution_seconds` | `numeric` | YES | — |
| `status` | `character varying` | YES | — |
| `created_at` | `timestamp without time zone` | YES | `CURRENT_TIMESTAMP` |
| `error_message` | `character varying` | YES | — |
| `task_name` | `character varying` | NO | `'NAV_ETL'` |
| `business_date` | `date` | YES | — |

---

## 6. Known Issues, Bugs & Security Gaps

### Critical Bugs
1. **FK Failure Blocking All ETL Runs Since 2026-09-23:** `nav_history.scheme_code` references `scheme_master.scheme_code`, but `NAVAll.txt` contains 164 new schemes not present in the Aug 30 CSV. `load_nav_history()` aborts the entire transaction on conflict.
2. **UnboundLocalError in Exception Handlers:**
   - `main.py` line 63: `business_date` is referenced in `except Exception` even if failure happens in `download_nav_file()` or `parse_nav_file()`.
   - `scripts/load_scheme_master.py` line 49: `total` is printed in `except Exception` before assignment.
3. **Silent Historical NAV Overwrites:** `loader.py` uses `ON CONFLICT (scheme_code, nav_date) DO UPDATE SET nav = EXCLUDED.nav`, violating immutability of historical NAV records.
4. **Invalid `0.0000` NAVs Stored:** `validator.py` accepts `nav <= 0` (`1,021` zero-NAV records exist in `nav_history`).
5. **Literal `'NaN'` Strings in `scheme_master.isin`:** `csv_loader.py` does not normalize `pd.isna()` on string columns (`1,419` rows have `isin = 'NaN'`).
6. **Parser Misclassification Risk:** `txt_parser.py` checks `line[0].isdigit()` without excluding AMC names starting with digits (e.g., `360 ONE Mutual Fund`) prior to splitting, and ignores Close Ended / Interval Fund categories.
7. **Incomplete Backfill / Recovery:** 31 archived files exist in `data/archive/` (covering `2026-08-29` to `2026-11-20`), most of which failed to load into PostgreSQL.

### Architectural & Security Gaps
1. **No Schema-as-Code / Migrations:** `app/database/schema.sql` is empty; recreating the DB from repo alone is currently impossible.
2. **No Connection Pooling or Transaction Boundaries Across Steps:** Each helper opens/closes raw connections independently.
3. **No Authentication / Authorization / CORS / Rate Limiting / Input Validation Layer:** Required before exposing any user/portfolio endpoints.
4. **No `requirements.txt`:** `reqirements.txt` is misspelled and empty.
5. **Dead Code:** Large commented-out blocks in `main.py` and `app/loader/loader.py`.

---

## 7. API Structure (Current vs Target)

- **Current:** None (0 HTTP endpoints).
- **Target FastAPI Surface (`/api/v1`):**
  - `/auth/*`: `POST /register`, `POST /login`, `GET /me`, `PUT /me`
  - `/schemes/*`: `GET /search`, `GET /{scheme_code}`, `GET /{scheme_code}/nav-history`
  - `/etl/*`: `GET /status`, `POST /run` (admin/protected), `POST /backfill`
  - `/portfolios/*`: CRUD `/`, `GET /{id}/summary`, `GET /{id}/holdings`, `GET /{id}/valuation-history`
  - `/portfolios/{id}/transactions/*`: `GET`, `POST`, `DELETE`, `POST /import-csv`, `GET /export-csv`
  - `/portfolios/{id}/analytics/*`: `GET /risk`, `GET /health`
  - `/portfolios/{id}/advisor/*`: `POST /ask`, `GET /insights`
  - `/portfolios/{id}/reports/*`: `GET /export/csv`, `GET /export/pdf`

---

## 8. Recommended Implementation Sequence

1. **Phase 0 — Foundation & Packaging:** Create proper `requirements.txt`, remove dead typo file `reqirements.txt` (or replace cleanly), initialize `pytest`, structure `app/` cleanly while preserving existing ETL modules, and establish SQL migration/schema management (`app/database/schema.sql` + versioned migrations).
2. **Phase 1 — Module A (Data Foundation):**
   - Fix `csv_loader.py` (`NaN` handling) and `scripts/load_scheme_master.py` (`total` bug).
   - Upgrade `txt_parser.py` to capture all scheme categories (Open/Close/Interval) and full scheme metadata (`scheme_name`, `amc`, `category`, `plan`, `option`, `isin`s) cleanly.
   - Upgrade `validator.py` to reject `nav <= 0`, missing/future dates, invalid scheme codes, and intra-batch duplicates; preserve rejection reasons.
   - Upgrade `loader.py` to auto-upsert newly discovered schemes from `NAVAll.txt` into `scheme_master` safely before inserting `nav_history`, use `ON CONFLICT (scheme_code, nav_date) DO NOTHING` (or log discrepancies without silently overwriting), and wrap loads in proper transactions.
   - Fix `main.py` exception handling, add archive backfill capability to recover the 2026-09-23 to 2026-11-20 archived NAV files, and clean up `nav_history` zero-NAV anomalies safely.
3. **Phase 2 — Module B (Portfolio Management & Auth) + FastAPI Core:**
   - Add DB tables: `users`, `portfolios`, `transactions`, `benchmarks` / `benchmark_history`, `etl_rejected_records` (or audit detail).
   - Implement JWT auth, password hashing, FastAPI app, scheme search, portfolio CRUD, transaction CRUD, and CSV import/export.
4. **Phase 3 — Module C (Portfolio Engine) + Independent Financial Tests:**
   - Implement FIFO lot accounting, partial redemption realized/unrealized P&L, SIP/multi-purchase cash flows, XIRR (Newton-Raphson + bisection fallback), CAGR, missing-NAV carry-forward valuation policy, and fund/portfolio allocations.
   - Verify with independently calculated unit tests before moving on.
5. **Phase 4 — Module D (Risk Analytics) & Benchmark Integration:**
   - Support benchmark index series (e.g., NIFTY 50 / TRI or proxy ETF/index scheme data in DB with documented fallback), volatility, std dev, Sharpe ratio, max drawdown, rolling returns, concentration metrics, and category/asset allocation.
6. **Phase 5 — Module E (Portfolio Health Scoring):**
   - Explainable weighted scoring engine with sub-score breakdowns, strengths, weaknesses, and action flags.
7. **Phase 6 — Module F (AI Portfolio Advisor):**
   - Grounded `llama3:latest` (Ollama) service receiving strict JSON summaries from Modules C/D/E, enforcing disclaimers and data-sufficiency checks.
8. **Phase 7 — Module H (Reporting):**
   - CSV and PDF (`reportlab`) report generators for Summary, Fund-wise Performance, Transactions, Risk, and Health.
9. **Phase 8 — Module G (Frontend Dashboard):**
   - React + Vite + Tailwind/Recharts fintech dashboard wired to the live FastAPI endpoints with full responsive UX, tooltips, loading/empty/error states.
10. **Phase 9 — End-to-End Verification & Deployment Docs:**
    - Full `pytest` suite, frontend build/integration verification, and `README.md` setup/deployment documentation.
