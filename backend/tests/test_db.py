import sys
from pathlib import Path
from unittest.mock import Mock

import psycopg2
import pytest

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPOSITORY_ROOT / "backend"
PIPELINE_DIR = REPOSITORY_ROOT / "pipeline"
sys.path.insert(0, str(REPOSITORY_ROOT))
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(PIPELINE_DIR))

from app import db as backend_db
from app import db_connection
import pipeline.db as pipeline_db
import pipeline.load as pipeline_load


def test_connect_db_returns_raw_connection(monkeypatch):
    connection = Mock()
    config = {"host": "mock-host"}
    connect = Mock(return_value=connection)
    monkeypatch.setattr(db_connection, "get_db_config", lambda: config)
    monkeypatch.setattr(db_connection.psycopg2, "connect", connect)

    result = db_connection.connect_db()

    assert result is connection
    connect.assert_called_once_with(**config)


def test_connect_db_raises_safe_error_on_connection_failure(monkeypatch):
    connection_error = psycopg2.OperationalError("mock connection failure")
    connect = Mock(side_effect=connection_error)
    monkeypatch.setattr(db_connection, "get_db_config", lambda: {})
    monkeypatch.setattr(db_connection.psycopg2, "connect", connect)

    with pytest.raises(
        RuntimeError,
        match="Could not connect to PostgreSQL",
    ) as error:
        db_connection.connect_db()

    assert error.value.__cause__ is connection_error
    assert "mock connection failure" not in str(error.value)


def test_backend_and_pipeline_factories_return_raw_connections(monkeypatch):
    connection = Mock()
    backend_connect = Mock(return_value=connection)
    pipeline_connect = Mock(return_value=connection)
    monkeypatch.setattr(backend_db, "connect_db", backend_connect)
    monkeypatch.setattr(pipeline_db, "connect_db", pipeline_connect)

    assert backend_db.get_connection() is connection
    assert pipeline_db.get_connection() is connection
    backend_connect.assert_called_once_with()
    pipeline_connect.assert_called_once_with()


def test_fetch_all_closes_cursor_and_connection_after_success(monkeypatch):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.fetchall.return_value = [{"value": 1}]
    monkeypatch.setattr(backend_db, "get_connection", lambda: connection)

    result = backend_db.fetch_all("SELECT value")

    assert result == [{"value": 1}]
    cursor.close.assert_called_once_with()
    connection.close.assert_called_once_with()


def test_fetch_all_preserves_query_error_when_cleanup_fails(monkeypatch):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.execute.side_effect = ValueError("query failed")
    cursor.close.side_effect = OSError("cursor cleanup failed")
    connection.close.side_effect = OSError("connection cleanup failed")
    monkeypatch.setattr(backend_db, "get_connection", lambda: connection)

    with pytest.raises(ValueError, match="query failed"):
        backend_db.fetch_all("SELECT value")

    cursor.close.assert_called_once_with()
    connection.close.assert_called_once_with()


def test_execute_query_commits_and_closes_after_success(monkeypatch):
    connection = Mock()
    cursor = connection.cursor.return_value
    monkeypatch.setattr(backend_db, "get_connection", lambda: connection)

    backend_db.execute_query("UPDATE example SET value = %s", (1,))

    cursor.close.assert_called_once_with()
    connection.commit.assert_called_once_with()
    connection.rollback.assert_not_called()
    connection.close.assert_called_once_with()


def test_execute_query_rolls_back_and_preserves_error_on_failure(monkeypatch):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.execute.side_effect = ValueError("write failed")
    cursor.close.side_effect = OSError("cursor cleanup failed")
    connection.rollback.side_effect = OSError("rollback failed")
    connection.close.side_effect = OSError("connection cleanup failed")
    monkeypatch.setattr(backend_db, "get_connection", lambda: connection)

    with pytest.raises(ValueError, match="write failed"):
        backend_db.execute_query("UPDATE example SET value = %s", (1,))

    cursor.close.assert_called_once_with()
    connection.commit.assert_not_called()
    connection.rollback.assert_called_once_with()
    connection.close.assert_called_once_with()


def test_pipeline_load_copy_failure_rolls_back_and_cleans_up(
    tmp_path,
    monkeypatch,
):
    source_file = tmp_path / "source.csv"
    source_file.write_text("column\nvalue\n", encoding="utf-8")
    connection = Mock()
    cursor = connection.cursor.return_value
    copy_error = RuntimeError("COPY failed")
    cursor.copy_expert.side_effect = copy_error
    monkeypatch.setattr(pipeline_load, "PROCESSED_FILE", source_file)
    monkeypatch.setattr(pipeline_load, "get_connection", lambda: connection)

    with pytest.raises(RuntimeError, match="COPY failed") as error:
        pipeline_load.load_processed_data()

    assert error.value is copy_error
    connection.rollback.assert_called_once_with()
    cursor.close.assert_called_once_with()
    connection.close.assert_called_once_with()
    connection.commit.assert_not_called()
