import os
from pathlib import Path

from dotenv import load_dotenv


def _repository_root() -> Path:
    module_path = Path(__file__).resolve()

    for parent in module_path.parents:
        if (parent / ".git").exists() or (parent / "pipeline").is_dir():
            return parent

    return module_path.parents[1]


def get_db_config(env_file: Path | None = None) -> dict[str, str]:
    """Load PostgreSQL settings from the environment and repository .env."""
    load_dotenv(
        dotenv_path=env_file or (_repository_root() / ".env"),
        override=False,
    )

    password = os.getenv("DB_PASSWORD")
    if not password or not password.strip():
        raise RuntimeError(
            "Database configuration error: DB_PASSWORD must be set "
            "in the environment or repository-root .env file."
        )

    return {
        "host": os.getenv("DB_HOST", "localhost"),
        "port": os.getenv("DB_PORT", "5432"),
        "database": os.getenv("DB_NAME", "supply_chain_db"),
        "user": os.getenv("DB_USER", "postgres"),
        "password": password,
    }
