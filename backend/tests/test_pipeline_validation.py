import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pipeline import ingest, run_pipeline


@pytest.fixture
def pipeline_paths(tmp_path, monkeypatch):
    raw_dir = tmp_path / "raw"
    report_dir = tmp_path / "reports"
    raw_dir.mkdir()
    monkeypatch.setattr(ingest, "RAW_DIR", raw_dir)
    monkeypatch.setattr(ingest, "REPORT_DIR", report_dir)
    return raw_dir, report_dir


def _read_report(report_dir):
    report_file = report_dir / "validation_report.json"
    return json.loads(report_file.read_text(encoding="utf-8"))


def _valid_row_result(**overrides):
    result = {
        "total_rows": 1,
        "duplicate_order_item_ids": 0,
        "missing_order_ids": 0,
        "missing_customer_ids": 0,
        "missing_product_ids": 0,
        "missing_order_item_ids": 0,
    }
    result.update(overrides)
    return result


def _valid_business_result(**overrides):
    result = {
        "invalid_late_delivery_risk": 0,
        "invalid_quantities": 0,
        "invalid_product_prices": 0,
        "invalid_shipping_days": 0,
        "missing_order_dates": 0,
        "missing_shipping_dates": 0,
        "shipping_modes": [],
    }
    result.update(overrides)
    return result


def _mock_row_and_business_validation(
    monkeypatch,
    row_result=None,
    business_result=None,
):
    monkeypatch.setattr(
        ingest,
        "validate_rows",
        lambda _path: row_result or _valid_row_result(),
    )
    monkeypatch.setattr(
        ingest,
        "validate_business_rules",
        lambda _path: business_result or _valid_business_result(),
    )


def test_schema_failure_writes_failed_report_and_returns_nonzero(
    pipeline_paths,
):
    raw_dir, report_dir = pipeline_paths
    (raw_dir / "DataCoSupplyChainDataset.csv").write_text(
        "unexpected,column\n",
        encoding="latin1",
    )

    result = ingest.main()

    report = _read_report(report_dir)
    assert result != 0
    assert report["schema_validation"]["passed"] is False
    assert report["row_validation"] is None
    assert report["business_rule_validation"] is None
    assert report["overall_status"] == "FAILED"


def test_required_row_failure_writes_failed_report_and_returns_nonzero(
    pipeline_paths,
    monkeypatch,
):
    raw_dir, report_dir = pipeline_paths
    (raw_dir / "DataCoSupplyChainDataset.csv").touch()
    monkeypatch.setattr(
        ingest,
        "validate_schema",
        lambda _path: {"passed": True},
    )
    _mock_row_and_business_validation(
        monkeypatch,
        row_result=_valid_row_result(missing_order_ids=1),
    )

    result = ingest.main()

    report = _read_report(report_dir)
    assert result != 0
    assert report["row_validation"]["passed"] is False
    assert report["row_validation"]["failed_checks"] == ["missing_order_ids"]
    assert report["overall_status"] == "FAILED"


def test_zero_rows_fail_required_row_validation(
    pipeline_paths,
    monkeypatch,
):
    raw_dir, report_dir = pipeline_paths
    (raw_dir / "DataCoSupplyChainDataset.csv").touch()
    monkeypatch.setattr(
        ingest,
        "validate_schema",
        lambda _path: {"passed": True},
    )
    _mock_row_and_business_validation(
        monkeypatch,
        row_result=_valid_row_result(total_rows=0),
    )

    result = ingest.main()

    report = _read_report(report_dir)
    assert result != 0
    assert report["row_validation"]["failed_checks"] == ["total_rows"]
    assert report["overall_status"] == "FAILED"


def test_required_business_rule_failure_writes_failed_report_and_returns_nonzero(
    pipeline_paths,
    monkeypatch,
):
    raw_dir, report_dir = pipeline_paths
    (raw_dir / "DataCoSupplyChainDataset.csv").touch()
    monkeypatch.setenv(ingest.BUSINESS_RULES_MODE_ENV, "required")
    monkeypatch.setattr(
        ingest,
        "validate_schema",
        lambda _path: {"passed": True},
    )
    _mock_row_and_business_validation(
        monkeypatch,
        business_result=_valid_business_result(invalid_quantities=1),
    )

    result = ingest.main()

    report = _read_report(report_dir)
    assert result != 0
    assert report["business_rule_validation"]["required"] is True
    assert report["business_rule_validation"]["passed"] is False
    assert report["business_rule_validation"]["failed_checks"] == [
        "invalid_quantities"
    ]
    assert report["overall_status"] == "FAILED"


def test_optional_business_rule_failures_do_not_fail_validation(
    pipeline_paths,
    monkeypatch,
):
    raw_dir, report_dir = pipeline_paths
    (raw_dir / "DataCoSupplyChainDataset.csv").touch()
    monkeypatch.setenv(ingest.BUSINESS_RULES_MODE_ENV, "optional")
    monkeypatch.setattr(
        ingest,
        "validate_schema",
        lambda _path: {"passed": True},
    )
    _mock_row_and_business_validation(
        monkeypatch,
        business_result=_valid_business_result(invalid_quantities=1),
    )

    result = ingest.main()

    report = _read_report(report_dir)
    assert result == 0
    assert report["business_rule_validation"]["required"] is False
    assert report["business_rule_validation"]["passed"] is False
    assert report["business_rule_validation"]["failed_checks"] == [
        "invalid_quantities"
    ]
    assert report["overall_status"] == "PASSED"


def test_invalid_business_rule_mode_raises_configuration_error(
    pipeline_paths,
    monkeypatch,
):
    _raw_dir, report_dir = pipeline_paths
    monkeypatch.setenv(ingest.BUSINESS_RULES_MODE_ENV, "invalid")

    with pytest.raises(
        ValueError,
        match=(
            "PIPELINE_BUSINESS_RULES_MODE must be "
            "'required' or 'optional'"
        ),
    ):
        ingest.main()

    assert not (report_dir / "validation_report.json").exists()


def test_successful_validation_writes_passed_report_and_returns_zero(
    pipeline_paths,
    monkeypatch,
):
    raw_dir, report_dir = pipeline_paths
    (raw_dir / "DataCoSupplyChainDataset.csv").touch()
    monkeypatch.setattr(
        ingest,
        "validate_schema",
        lambda _path: {"passed": True},
    )
    _mock_row_and_business_validation(monkeypatch)

    result = ingest.main()

    report = _read_report(report_dir)
    assert result == 0
    assert report["row_validation"]["passed"] is True
    assert report["business_rule_validation"]["passed"] is True
    assert report["overall_status"] == "PASSED"


def test_runner_stops_after_first_failed_stage(tmp_path, monkeypatch):
    monkeypatch.setattr(run_pipeline, "REPORT_DIR", tmp_path)
    monkeypatch.setattr(run_pipeline, "LOG_FILE", tmp_path / "pipeline.log")
    subprocess_run = Mock(return_value=SimpleNamespace(returncode=2))
    monkeypatch.setattr(run_pipeline.subprocess, "run", subprocess_run)

    with pytest.raises(SystemExit) as error:
        run_pipeline.main()

    assert error.value.code == 2
    assert subprocess_run.call_count == 1
    assert subprocess_run.call_args.args[0][1] == str(
        run_pipeline.STEPS[0][1]
    )


def test_runner_runs_all_stages_when_each_succeeds(tmp_path, monkeypatch):
    monkeypatch.setattr(run_pipeline, "REPORT_DIR", tmp_path)
    monkeypatch.setattr(run_pipeline, "LOG_FILE", tmp_path / "pipeline.log")
    subprocess_run = Mock(return_value=SimpleNamespace(returncode=0))
    monkeypatch.setattr(run_pipeline.subprocess, "run", subprocess_run)

    run_pipeline.main()

    assert subprocess_run.call_count == len(run_pipeline.STEPS)
    launched_scripts = [
        call.args[0][1] for call in subprocess_run.call_args_list
    ]
    assert launched_scripts == [
        str(script) for _name, script in run_pipeline.STEPS
    ]
