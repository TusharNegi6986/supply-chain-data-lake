import logging
import sys
from contextlib import contextmanager

import psycopg2

from .db_config import get_db_config


logger = logging.getLogger(__name__)


def connect_db():
    """Create and return a raw psycopg2 connection."""
    try:
        return psycopg2.connect(**get_db_config())
    except psycopg2.Error as exc:
        raise RuntimeError(
            "Could not connect to PostgreSQL. "
            "Verify the database service and connection settings."
        ) from exc


@contextmanager
def cursor_scope(connection, **kwargs):
    cursor = connection.cursor(**kwargs)
    try:
        yield cursor
    finally:
        close_resource(cursor)


def rollback_preserving_error(connection):
    active_exception = sys.exc_info()[1]
    try:
        connection.rollback()
    except Exception as cleanup_error:
        if active_exception is None:
            raise

        logger.error(
            "Database rollback failed while handling an operation error "
            "(cleanup_error_type=%s).",
            type(cleanup_error).__name__,
        )


def close_resource(resource):
    active_exception = sys.exc_info()[1]
    try:
        resource.close()
    except Exception as cleanup_error:
        if active_exception is None:
            raise

        logger.error(
            "Database resource close failed while handling an operation "
            "error (cleanup_error_type=%s).",
            type(cleanup_error).__name__,
        )
