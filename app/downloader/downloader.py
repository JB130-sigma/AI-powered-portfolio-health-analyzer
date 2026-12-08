import requests
from pathlib import Path
from datetime import datetime
from config import AMFI_URL, RAW_FOLDER, ARCHIVE_FOLDER

def download_nav_file():
    response = requests.get(AMFI_URL, timeout=60)
    response.raise_for_status()

    raw_path = Path(RAW_FOLDER)
    archive_path = Path(ARCHIVE_FOLDER)

    raw_path.mkdir(parents=True, exist_ok=True)
    archive_path.mkdir(parents=True, exist_ok=True)

    latest_file = raw_path / "NAVAll.txt"

    latest_file.write_bytes(response.content)

    today = datetime.today().strftime("%Y-%m-%d")
    archive_file = archive_path / f"NAV_{today}.txt"

    archive_file.write_bytes(response.content)

    return latest_file