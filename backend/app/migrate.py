import sys
from pathlib import Path

from .db_connection import (
    close_resource,
    connect_db,
    cursor_scope,
    rollback_preserving_error,
)


MIGRATIONS_DIR = Path(__file__).with_name("migrations")
MIGRATION_TABLE = "metadata.schema_migrations"


class MigrationError(RuntimeError):
    """Raised when migration discovery or application fails."""


def discover_migrations(migrations_dir=None):
    directory = Path(migrations_dir) if migrations_dir else MIGRATIONS_DIR
    if not directory.is_dir():
        raise MigrationError(f"Migration directory does not exist: {directory}")

    return sorted(directory.glob("*.sql"), key=lambda path: path.name)


def _ensure_migration_table(connection):
    try:
        with cursor_scope(connection) as cursor:
            cursor.execute("CREATE SCHEMA IF NOT EXISTS metadata")
            cursor.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {MIGRATION_TABLE} (
                    version TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
        connection.commit()
    except Exception as exc:
        rollback_preserving_error(connection)
        raise MigrationError(
            "Could not initialize the migration tracking table."
        ) from exc


def _get_applied_versions(connection):
    try:
        with cursor_scope(connection) as cursor:
            cursor.execute(
                f"SELECT version FROM {MIGRATION_TABLE}"
            )
            return {row[0] for row in cursor.fetchall()}
    except Exception as exc:
        rollback_preserving_error(connection)
        raise MigrationError(
            "Could not read applied migration versions."
        ) from exc


def apply_migrations(connection, migrations_dir=None):
    migrations = discover_migrations(migrations_dir)
    _ensure_migration_table(connection)
    applied_versions = _get_applied_versions(connection)
    newly_applied = []

    for migration in migrations:
        version = migration.stem
        if version in applied_versions:
            continue

        try:
            sql = migration.read_text(encoding="utf-8")
            if not sql.strip():
                raise ValueError("Migration file is empty.")

            with cursor_scope(connection) as cursor:
                cursor.execute(sql)
                cursor.execute(
                    f"INSERT INTO {MIGRATION_TABLE} (version) VALUES (%s)",
                    (version,),
                )
            connection.commit()
        except Exception as exc:
            rollback_preserving_error(connection)
            raise MigrationError(
                f"Failed to apply migration {version} ({migration.name})."
            ) from exc

        applied_versions.add(version)
        newly_applied.append(version)

    return newly_applied


def run_migrations():
    try:
        connection = connect_db()
    except RuntimeError as exc:
        raise MigrationError(
            f"Could not initialize database connection: {exc}"
        ) from exc

    try:
        return apply_migrations(connection)
    finally:
        close_resource(connection)


def main():
    try:
        applied = run_migrations()
    except MigrationError as exc:
        print(f"Migration failed: {exc}", file=sys.stderr)
        return 1

    if applied:
        print(f"Applied migrations: {', '.join(applied)}")
    else:
        print("Database schema is up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
