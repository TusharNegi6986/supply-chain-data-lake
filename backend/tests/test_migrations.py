import ast
import re
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app import migrate


def _migration(directory, name, contents="SELECT 1;"):
    path = directory / name
    path.write_text(contents, encoding="utf-8")
    return path


@pytest.fixture
def mock_connection():
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.fetchall.return_value = []
    return connection, cursor


def test_discover_migrations_returns_sql_files_in_name_order(tmp_path):
    second = _migration(tmp_path, "0002_second.sql")
    first = _migration(tmp_path, "0001_first.sql")
    (tmp_path / "notes.txt").write_text("ignored", encoding="utf-8")

    assert migrate.discover_migrations(tmp_path) == [first, second]


def test_applied_migrations_are_skipped(tmp_path, mock_connection):
    connection, cursor = mock_connection
    first = _migration(tmp_path, "0001_first.sql", "FIRST MIGRATION")
    second = _migration(tmp_path, "0002_second.sql", "SECOND MIGRATION")
    cursor.fetchall.return_value = [(first.stem,)]

    applied = migrate.apply_migrations(connection, tmp_path)

    executed_sql = [
        call.args[0]
        for call in cursor.execute.call_args_list
    ]
    assert applied == [second.stem]
    assert "FIRST MIGRATION" not in executed_sql
    assert "SECOND MIGRATION" in executed_sql


def test_successful_migration_is_recorded_after_execution(
    tmp_path,
    mock_connection,
):
    connection, cursor = mock_connection
    migration = _migration(
        tmp_path,
        "0001_initial.sql",
        "CREATE TABLE example (id INTEGER);",
    )

    applied = migrate.apply_migrations(connection, tmp_path)

    assert applied == [migration.stem]
    migration_call = next(
        call
        for call in cursor.execute.call_args_list
        if call.args[0] == "CREATE TABLE example (id INTEGER);"
    )
    tracking_call = next(
        call
        for call in cursor.execute.call_args_list
        if f"INSERT INTO {migrate.MIGRATION_TABLE}" in call.args[0]
    )
    assert cursor.execute.call_args_list.index(migration_call) < (
        cursor.execute.call_args_list.index(tracking_call)
    )
    assert tracking_call.args[1] == (migration.stem,)
    assert connection.commit.call_count == 2


def test_failed_migration_is_not_recorded_and_error_is_clear(
    tmp_path,
    mock_connection,
):
    connection, cursor = mock_connection
    _migration(tmp_path, "0001_broken.sql", "BROKEN MIGRATION")

    def fail_migration(sql, params=None):
        if sql == "BROKEN MIGRATION":
            raise RuntimeError("database rejected migration")

    cursor.execute.side_effect = fail_migration

    with pytest.raises(
        migrate.MigrationError,
        match=r"Failed to apply migration 0001_broken",
    ) as error:
        migrate.apply_migrations(connection, tmp_path)

    assert isinstance(error.value.__cause__, RuntimeError)
    assert connection.rollback.call_count == 1
    assert connection.commit.call_count == 1
    assert not any(
        f"INSERT INTO {migrate.MIGRATION_TABLE}" in call.args[0]
        for call in cursor.execute.call_args_list
    )


def test_migration_runner_uses_shared_connection_and_closes_it(monkeypatch):
    connection = Mock()
    connect = Mock(return_value=connection)
    apply = Mock(return_value=["0001_initial"])
    close = Mock()
    monkeypatch.setattr(migrate, "connect_db", connect)
    monkeypatch.setattr(migrate, "apply_migrations", apply)
    monkeypatch.setattr(migrate, "close_resource", close)

    result = migrate.run_migrations()

    assert result == ["0001_initial"]
    connect.assert_called_once_with()
    apply.assert_called_once_with(connection)
    close.assert_called_once_with(connection)


def test_main_reports_connection_failure_without_raising(
    monkeypatch,
    capsys,
):
    connection_error = RuntimeError(
        "Could not connect to PostgreSQL. "
        "Verify the database service and connection settings."
    )
    connect = Mock(side_effect=connection_error)
    monkeypatch.setattr(migrate, "connect_db", connect)

    result = migrate.main()

    captured = capsys.readouterr()
    assert result == 1
    assert "Migration failed:" in captured.err
    assert str(connection_error) in captured.err
    connect.assert_called_once_with()


def test_metadata_migration_covers_api_insert_and_select_columns():
    backend_dir = Path(__file__).resolve().parents[1]
    api_source = (
        backend_dir / "app" / "api" / "datasets.py"
    ).read_text(encoding="utf-8")
    migration_sql = (
        migrate.MIGRATIONS_DIR
        / "0001_initial_schemas_and_dataset_metadata.sql"
    ).read_text(encoding="utf-8")

    insert_match = re.search(
        r"INSERT INTO metadata\.uploaded_datasets\s*\((.*?)\)\s*VALUES",
        api_source,
        flags=re.DOTALL,
    )
    select_match = re.search(
        r"SELECT\s+(.*?)\s+FROM metadata\.uploaded_datasets",
        api_source,
        flags=re.DOTALL,
    )
    assert insert_match is not None
    assert select_match is not None

    insert_columns = set(
        re.findall(r"\b[a-z_][a-z_0-9]*\b", insert_match.group(1))
    )
    select_columns = set(
        re.findall(r"\b[a-z_][a-z_0-9]*\b", select_match.group(1))
    )
    table_match = re.search(
        r"CREATE TABLE IF NOT EXISTS metadata\.uploaded_datasets\s*"
        r"\((.*?)\);",
        migration_sql,
        flags=re.DOTALL,
    )
    assert table_match is not None
    defined_columns = set(
        re.findall(
            r"^\s*([a-z_][a-z_0-9]*)\s+[A-Z]",
            table_match.group(1),
            flags=re.MULTILINE,
        )
    )

    assert insert_columns <= defined_columns
    assert select_columns <= defined_columns
    assert "dataset_id TEXT PRIMARY KEY" in table_match.group(1)
    assert (
        "uploaded_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP"
        in table_match.group(1)
    )

    module = ast.parse(api_source)
    insert_call = next(
        node
        for node in ast.walk(module)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "execute_query"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and "INSERT INTO metadata.uploaded_datasets" in node.args[0].value
    )
    values_clause = re.search(
        r"\bVALUES\s*\((.*?)\)",
        insert_call.args[0].value,
        flags=re.DOTALL,
    )
    assert values_clause is not None
    assert len(insert_call.args[1].elts) == values_clause.group(1).count("%s")


def test_migrations_are_discovered_in_version_order():
    migration_names = [
        path.name for path in migrate.discover_migrations()
    ]

    assert migration_names == [
        "0001_initial_schemas_and_dataset_metadata.sql",
        "0002_core_staging_tables.sql",
        "0003_operational_tables_and_seed_data.sql",
        "0004_analytics_fact_and_views.sql",
    ]


def test_core_staging_migration_matches_existing_table_definitions():
    repository_root = Path(__file__).resolve().parents[2]
    source_path = (
        repository_root / "sql" / "staging" / "source_tables.sql"
    )
    migration_path = (
        migrate.MIGRATIONS_DIR / "0002_core_staging_tables.sql"
    )

    uncommented_source = []
    for line in source_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("\ufeff"):
            line = line[1:]
        if line.startswith("-- "):
            line = line[3:]
        uncommented_source.append(line)

    table_pattern = re.compile(
        r"CREATE TABLE IF NOT EXISTS staging\.(\w+)\s*"
        r"\((.*?)\);",
        flags=re.DOTALL,
    )
    source_tables = dict(table_pattern.findall("\n".join(uncommented_source)))
    migration_tables = dict(
        table_pattern.findall(migration_path.read_text(encoding="utf-8"))
    )

    assert migration_tables.keys() == source_tables.keys()
    for table_name, source_definition in source_tables.items():
        assert re.sub(r"\s+", " ", migration_tables[table_name]).strip() == (
            re.sub(r"\s+", " ", source_definition).strip()
        )


def test_operational_migration_matches_existing_table_definitions():
    repository_root = Path(__file__).resolve().parents[2]
    source_path = (
        repository_root / "sql" / "staging" / "operational_seed_tables.sql"
    )
    migration_path = (
        migrate.MIGRATIONS_DIR
        / "0003_operational_tables_and_seed_data.sql"
    )

    uncommented_source = []
    for line in source_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("\ufeff"):
            line = line[1:]
        if line.startswith("-- "):
            line = line[3:]
        uncommented_source.append(line)

    table_pattern = re.compile(
        r"CREATE TABLE IF NOT EXISTS staging\.(\w+)\s*"
        r"\((.*?)\);",
        flags=re.DOTALL,
    )
    source_tables = dict(table_pattern.findall("\n".join(uncommented_source)))
    migration_sql = migration_path.read_text(encoding="utf-8")
    migration_tables = dict(table_pattern.findall(migration_sql))

    assert migration_tables.keys() == source_tables.keys()
    for table_name, source_definition in source_tables.items():
        assert re.sub(r"\s+", " ", migration_tables[table_name]).strip() == (
            re.sub(r"\s+", " ", source_definition).strip()
        )


def test_operational_seed_inserts_match_source_and_are_repeatable():
    repository_root = Path(__file__).resolve().parents[2]
    source_sql = (
        repository_root / "sql" / "staging" / "seed_data.sql"
    ).read_text(encoding="utf-8")
    migration_sql = (
        migrate.MIGRATIONS_DIR
        / "0003_operational_tables_and_seed_data.sql"
    ).read_text(encoding="utf-8")
    insert_pattern = re.compile(
        r"INSERT INTO staging\.seed_(?:suppliers|warehouses)\s*"
        r"\(.*?;",
        flags=re.DOTALL,
    )

    source_inserts = [
        re.sub(r"\s+", " ", statement).strip()
        for statement in insert_pattern.findall(source_sql)
    ]
    migration_inserts = [
        re.sub(r"\s+", " ", statement).strip()
        for statement in insert_pattern.findall(migration_sql)
    ]

    assert migration_inserts == source_inserts
    assert len(migration_inserts) == 2
    assert "ON CONFLICT (supplier_id) DO UPDATE SET" in migration_inserts[0]
    assert "ON CONFLICT (warehouse_id) DO UPDATE SET" in migration_inserts[1]


def test_analytics_fact_table_matches_original_definition():
    repository_root = Path(__file__).resolve().parents[2]
    source_path = (
        repository_root / "sql" / "analytics" / "fact_order_items.sql"
    )
    migration_path = (
        migrate.MIGRATIONS_DIR / "0004_analytics_fact_and_views.sql"
    )

    source_sql = "\n".join(
        line[3:] if line.startswith("-- ") else line
        for line in source_path.read_text(encoding="utf-8-sig").splitlines()
    )
    source_match = re.search(
        r"CREATE TABLE analytics\.fact_order_items\s*\((.*?)\);",
        source_sql,
        flags=re.DOTALL,
    )
    migration_sql = migration_path.read_text(encoding="utf-8")
    migration_match = re.search(
        r"CREATE TABLE IF NOT EXISTS analytics\.fact_order_items\s*"
        r"\((.*?)\);",
        migration_sql,
        flags=re.DOTALL,
    )

    assert source_match is not None
    assert migration_match is not None
    assert re.sub(r"\s+", " ", source_match.group(1)).strip() == (
        re.sub(r"\s+", " ", migration_match.group(1)).strip()
    )
    assert "DROP TABLE" not in migration_sql


def test_analytics_views_preserve_definitions_and_cover_api_queries():
    repository_root = Path(__file__).resolve().parents[2]
    source_path = (
        repository_root / "sql" / "analytics" / "analytics_views.sql"
    )
    api_path = repository_root / "backend" / "app" / "main.py"
    migration_path = (
        migrate.MIGRATIONS_DIR / "0004_analytics_fact_and_views.sql"
    )

    source_sql = "\n".join(
        line[3:] if line.startswith("-- ") else line
        for line in source_path.read_text(encoding="utf-8-sig").splitlines()
    )
    migration_sql = migration_path.read_text(encoding="utf-8")
    view_pattern = re.compile(
        r"CREATE OR REPLACE VIEW analytics\.(\w+)\s+AS(.*?);",
        flags=re.DOTALL,
    )
    source_views = dict(view_pattern.findall(source_sql))
    migration_views = dict(view_pattern.findall(migration_sql))

    assert len(source_views) == 10
    assert migration_views.keys() == source_views.keys()
    for view_name, source_definition in source_views.items():
        normalized_source = re.sub(r"\s+", " ", source_definition).strip()
        if view_name == "supply_chain_kpis":
            normalized_source = normalized_source.replace(
                "COUNT(*) AS total_orders",
                "COUNT(DISTINCT o.order_id) AS total_orders",
                1,
            )
            old_perfect_orders = (
                "COUNT(*) FILTER ( WHERE o.order_status NOT IN "
                "( 'CANCELED', 'SUSPECTED_FRAUD' ) AND d.on_time = TRUE "
                "AND d.delivery_status = 'Shipping on time' ) "
                "AS perfect_orders"
            )
            new_perfect_orders = (
                "COUNT(DISTINCT CASE WHEN o.order_status NOT IN "
                "( 'CANCELED', 'SUSPECTED_FRAUD' ) AND d.on_time = TRUE "
                "AND d.delivery_status = 'Shipping on time' THEN o.order_id "
                "END) AS perfect_orders"
            )
            assert old_perfect_orders in normalized_source
            normalized_source = normalized_source.replace(
                old_perfect_orders,
                new_perfect_orders,
                1,
            )

        assert re.sub(
            r"\s+",
            " ",
            migration_views[view_name],
        ).strip() == normalized_source

    api_source = api_path.read_text(encoding="utf-8")
    api_views = set(
        re.findall(r"FROM\s+analytics\.(\w+)", api_source)
    )
    assert api_views == {
        "supply_chain_kpis",
        "monthly_sales",
        "category_performance",
        "delivery_performance",
        "shipping_mode_performance",
        "warehouse_inventory_performance",
    }
    assert api_views <= migration_views.keys()


def test_supply_chain_perfect_order_metrics_count_distinct_order_ids():
    migration_path = (
        migrate.MIGRATIONS_DIR / "0004_analytics_fact_and_views.sql"
    )
    migration_sql = migration_path.read_text(encoding="utf-8")
    cte_match = re.search(
        r"perfect_order_metrics\s+AS\s*\((.*?)\)\s*\n\s*SELECT",
        migration_sql,
        flags=re.DOTALL,
    )

    assert cte_match is not None
    cte_sql = cte_match.group(1)
    assert re.search(
        r"COUNT\s*\(\s*DISTINCT\s+o\.order_id\s*\)\s+AS\s+total_orders",
        cte_sql,
    )
    assert re.search(
        r"COUNT\s*\(\s*DISTINCT\s+CASE\s+WHEN\s+"
        r"o\.order_status\s+NOT\s+IN\s*\(\s*'CANCELED',\s*"
        r"'SUSPECTED_FRAUD'\s*\)\s+AND\s+d\.on_time\s*=\s*TRUE\s+"
        r"AND\s+d\.delivery_status\s*=\s*'Shipping on time'\s+"
        r"THEN\s+o\.order_id\s+END\s*\)\s+AS\s+perfect_orders",
        cte_sql,
        flags=re.DOTALL,
    )
