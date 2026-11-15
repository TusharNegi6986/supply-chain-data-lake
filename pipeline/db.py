import sys
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db_connection import (
    close_resource,
    connect_db,
    cursor_scope,
    rollback_preserving_error,
)


def get_connection():
    return connect_db()