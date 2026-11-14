import sys
from pathlib import Path

import psycopg2


BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db_config import get_db_config


def get_connection():
    return psycopg2.connect(**get_db_config())