"""M6.7.2 B8：概念/板块覆盖边界测试。"""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.services.trend_engine.coverage import (
    CONCEPT_DATASET,
    STATUS_IN_COVERAGE,
    STATUS_NO_COVERAGE_DATA,
    STATUS_OUTSIDE_COVERAGE,
    DatasetCoverage,
    OutsideCoverageError,
    check_coverage,
    read_coverage,
    require_coverage,
    research_window,
)


def _coverage(earliest: date | None, latest: date | None, days: int = 10) -> DatasetCoverage:
    return DatasetCoverage("stock_concept", None, earliest, latest, days)


def test_before_earliest_is_outside_coverage() -> None:
    result = check_coverage(date(2025, 1, 1), _coverage(date(2025, 3, 5), date(2026, 9, 28)))
    assert result["status"] == STATUS_OUTSIDE_COVERAGE
    assert result["reason"] == "BEFORE_EARLIEST"
    with pytest.raises(OutsideCoverageError):
        require_coverage(date(2025, 1, 1), _coverage(date(2025, 3, 5), date(2026, 9, 28)))


def test_after_latest_is_outside_coverage() -> None:
    result = check_coverage(date(2026, 10, 1), _coverage(date(2025, 3, 5), date(2026, 9, 28)))
    assert result["status"] == STATUS_OUTSIDE_COVERAGE
    assert result["reason"] == "AFTER_LATEST"


def test_inside_window_is_covered() -> None:
    result = check_coverage(date(2026, 1, 5), _coverage(date(2025, 3, 5), date(2026, 9, 28)))
    assert result["status"] == STATUS_IN_COVERAGE
    assert result["covered"] is True


def test_empty_dataset_is_not_covered() -> None:
    result = check_coverage(date(2026, 1, 5), _coverage(None, None, 0))
    assert result["status"] == STATUS_NO_COVERAGE_DATA
    assert research_window(_coverage(None, None, 0))["usable"] is False


def test_read_coverage_from_isolated_sqlite(tmp_path) -> None:
    db = tmp_path / "coverage.db"
    engine = create_engine(f"sqlite:///{db}")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE stock_concept (trade_date DATE, code TEXT, concept TEXT)")
        connection.exec_driver_sql(
            "INSERT INTO stock_concept VALUES ('2025-03-05','600000','银行'),"
            "('2026-09-28','600000','银行')"
        )
    with Session(engine) as session:
        coverage = read_coverage(session, CONCEPT_DATASET)
    assert coverage.earliest == date(2025, 3, 5)
    assert coverage.latest == date(2026, 9, 28)
    assert coverage.distinct_days == 2
