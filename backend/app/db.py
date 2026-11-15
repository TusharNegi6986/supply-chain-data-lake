
from psycopg2.extras import RealDictCursor

from .db_connection import (
    close_resource,
    connect_db,
    cursor_scope,
    rollback_preserving_error,
)


def get_connection():
    return connect_db()


def fetch_all(query: str, params: tuple = ()):
    conn = get_connection()
    try:
        with cursor_scope(conn, cursor_factory=RealDictCursor) as cursor:
            cursor.execute(query, params)
            return [dict(row) for row in cursor.fetchall()]
    finally:
        close_resource(conn)


def fetch_one(query: str, params: tuple = ()):
    conn = get_connection()
    try:
        with cursor_scope(conn, cursor_factory=RealDictCursor) as cursor:
            cursor.execute(query, params)
            row = cursor.fetchone()
            return dict(row) if row else None
    finally:
        close_resource(conn)


def execute_query(query: str, params: tuple = ()):
    conn = get_connection()
    try:
        with cursor_scope(conn) as cursor:
            cursor.execute(query, params)
        conn.commit()
    except Exception:
        rollback_preserving_error(conn)
        raise
    finally:
        close_resource(conn)
