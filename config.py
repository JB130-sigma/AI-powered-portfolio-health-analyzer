from dotenv import load_dotenv
import os

load_dotenv()

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": os.getenv("DB_PORT", "5432"),
    "dbname": os.getenv("DB_NAME", "nav_etl"),
    "user": os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}

AMFI_URL = os.getenv("AMFI_URL", "https://www.amfiindia.com/spages/NAVAll.txt")

RAW_FOLDER = os.getenv("RAW_FOLDER", "data/raw")
ARCHIVE_FOLDER = os.getenv("ARCHIVE_FOLDER", "data/archive")

# Automated Daily NAV ETL scheduler configuration
AUTO_ETL_ENABLED = os.getenv("AUTO_ETL_ENABLED", "true").strip().lower() in ("1", "true", "yes")
ETL_POLL_INTERVAL_MINUTES = max(5, int(os.getenv("ETL_POLL_INTERVAL_MINUTES", "60")))

# Security & API configuration
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "dev-insecure-change-me-in-production")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "1440"))
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"
    ).split(",")
    if origin.strip()
]

# AI Advisor (Ollama) configuration
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3:latest")

# Google OAuth 2.0 / Identity Services configuration
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
GOOGLE_REDIRECT_URI = os.getenv(
    "GOOGLE_REDIRECT_URI", "http://127.0.0.1:8000/api/v1/auth/google/callback"
).strip()
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://127.0.0.1:8000").strip().rstrip("/")
