"""M6.7.2 B8：数据集覆盖边界（概念 / 板块）。

规则：

- 请求日期早于 `earliest` 或晚于 `latest` → `OUTSIDE_COVERAGE`；
- 完全无数据 → `NO_COVERAGE_DATA`；
- 不得把空结果当成「该日没有成分」；
- 不同 taxonomy / 不同数据集分别计算，不合并。

只读查询；不写库、不填充当前快照。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import SectorDaily, SectorMember, StockConcept

STATUS_IN_COVERAGE = "IN_COVERAGE"
STATUS_OUTSIDE_COVERAGE = "OUTSIDE_COVERAGE"
STATUS_NO_COVERAGE_DATA = "NO_COVERAGE_DATA"

CONCEPT_DATASET = "stock_concept"
SECTOR_DAILY_DATASET = "sector_daily"
SECTOR_MEMBER_DATASET = "sector_member"


class OutsideCoverageError(ValueError):
    """请求日期不在数据集覆盖区间内。"""


@dataclass(frozen=True)
class DatasetCoverage:
    dataset: str
    taxonomy: str | None
    earliest: date | None
    latest: date | None
    distinct_days: int

    def as_dict(self) -> dict:
        return {
            "dataset": self.dataset,
            "taxonomy": self.taxonomy,
            "earliest": str(self.earliest) if self.earliest else None,
            "latest": str(self.latest) if self.latest else None,
            "distinct_days": self.distinct_days,
        }


def read_coverage(session: Session, dataset: str, taxonomy: str | None = None) -> DatasetCoverage:
    if dataset == CONCEPT_DATASET:
        earliest, latest, days = session.execute(
            select(func.min(StockConcept.trade_date), func.max(StockConcept.trade_date), func.count(func.distinct(StockConcept.trade_date)))
        ).one()
    elif dataset == SECTOR_DAILY_DATASET:
        statement = select(
            func.min(SectorDaily.trade_date),
            func.max(SectorDaily.trade_date),
            func.count(func.distinct(SectorDaily.trade_date)),
        )
        if taxonomy:
            statement = statement.where(SectorDaily.taxonomy == taxonomy)
        earliest, latest, days = session.execute(statement).one()
    elif dataset == SECTOR_MEMBER_DATASET:
        earliest, latest, days = session.execute(
            select(
                func.min(SectorMember.trade_date),
                func.max(SectorMember.trade_date),
                func.count(func.distinct(SectorMember.trade_date)),
            )
        ).one()
    else:
        raise ValueError(f"未知数据集：{dataset}")
    return DatasetCoverage(
        dataset=dataset,
        taxonomy=taxonomy,
        earliest=earliest,
        latest=latest,
        distinct_days=int(days or 0),
    )


def check_coverage(day: date, coverage: DatasetCoverage) -> dict:
    """返回结构化结论；不抛异常，便于报告输出。"""
    if coverage.earliest is None or coverage.latest is None:
        return {"status": STATUS_NO_COVERAGE_DATA, "covered": False, "coverage": coverage.as_dict()}
    if day < coverage.earliest:
        return {
            "status": STATUS_OUTSIDE_COVERAGE,
            "covered": False,
            "reason": "BEFORE_EARLIEST",
            "coverage": coverage.as_dict(),
        }
    if day > coverage.latest:
        return {
            "status": STATUS_OUTSIDE_COVERAGE,
            "covered": False,
            "reason": "AFTER_LATEST",
            "coverage": coverage.as_dict(),
        }
    return {"status": STATUS_IN_COVERAGE, "covered": True, "coverage": coverage.as_dict()}


def require_coverage(day: date, coverage: DatasetCoverage) -> None:
    """严格入口：越界直接阻断。"""
    result = check_coverage(day, coverage)
    if not result["covered"]:
        raise OutsideCoverageError(f"{coverage.dataset} 覆盖不足：{result['status']} {result.get('reason', '')}".strip())


def research_window(coverage: DatasetCoverage) -> dict:
    """报告用：有效覆盖区间与样本可用性。"""
    return {
        "dataset": coverage.dataset,
        "taxonomy": coverage.taxonomy,
        "effective_start": str(coverage.earliest) if coverage.earliest else None,
        "effective_end": str(coverage.latest) if coverage.latest else None,
        "distinct_days": coverage.distinct_days,
        "usable": coverage.earliest is not None and coverage.distinct_days > 0,
    }
