import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.db_config import get_db_config


def test_get_db_config_loads_repository_root_env_values(
    tmp_path,
    monkeypatch,
):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "DB_HOST=db.example.test",
                "DB_PORT=5433",
                "DB_NAME=test_supply_chain",
                "DB_USER=test_user",
                "DB_PASSWORD=unit-test-placeholder",
            ]
        ),
        encoding="utf-8",
    )
    for name in ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("app.db_config._repository_root", lambda: tmp_path)

    config = get_db_config()

    assert config == {
        "host": "db.example.test",
        "port": "5433",
        "database": "test_supply_chain",
        "user": "test_user",
        "password": "unit-test-placeholder",
    }


def test_get_db_config_prefers_process_environment(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "DB_HOST=file-host\nDB_PASSWORD=file-placeholder\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("DB_HOST", "environment-host")
    monkeypatch.setenv("DB_PASSWORD", "environment-placeholder")

    config = get_db_config(env_file)

    assert config["host"] == "environment-host"
    assert config["password"] == "environment-placeholder"


def test_get_db_config_fails_clearly_without_password(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("DB_HOST=localhost\n", encoding="utf-8")
    monkeypatch.delenv("DB_PASSWORD", raising=False)

    with pytest.raises(RuntimeError, match="DB_PASSWORD must be set"):
        get_db_config(env_file)


@pytest.mark.parametrize("password", ["", "   "])
def test_get_db_config_rejects_blank_password(
    password,
    tmp_path,
    monkeypatch,
):
    env_file = tmp_path / ".env"
    for name in ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DB_PASSWORD", password)

    with pytest.raises(RuntimeError, match="DB_PASSWORD must be set"):
        get_db_config(env_file)


def test_get_db_config_uses_default_settings(tmp_path, monkeypatch):
    for name in ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DB_PASSWORD", "unit-test-placeholder")

    config = get_db_config(tmp_path / ".env")

    assert {
        "host": config["host"],
        "port": config["port"],
        "database": config["database"],
        "user": config["user"],
    } == {
        "host": "localhost",
        "port": "5432",
        "database": "supply_chain_db",
        "user": "postgres",
    }
