"""M6.7.5 B3：历史展示的时间与 PIT 语义契约（纯函数，不查库）。

核心规则：

- `effective_at`（业务生效）≠ `known_at`（可合理获知）≠ `ingested_at`（入库）；
- `announced_at` 与 `ingested_at` 不要求相等，但入库不得早于公告；
- 后来的公告不得回填成过去已知：`known_at >= announced_at`；
- 当前快照不能推导历史：无 `known_at` 一律 `PIT_UNVERIFIED`；
- `as_of` 必须声明精度（交易日收盘 / 自然日 / 精确时刻）；
- 区间统一「双闭区间」；
- 复权因子/公司行为必须使用其可知时间，不得使用未来公告的因子；
- 所有 datetime 必须带时区，禁止 naive datetime 参与比较。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from zoneinfo import ZoneInfo

DEFAULT_TIMEZONE = "Asia/Shanghai"

STATUS_OK = "OK"
STATUS_PIT_UNVERIFIED = "PIT_UNVERIFIED"
STATUS_TIME_INVALID = "TIME_INVALID"


class TimeSemanticsError(ValueError):
    """时间字段非法或自相矛盾。"""


class AsOfPrecision(str, Enum):
    TRADING_CLOSE = "TRADING_CLOSE"
    NATURAL_DAY = "NATURAL_DAY"
    EXACT = "EXACT"


def parse_aware(value: str | datetime, *, field_name: str = "datetime") -> datetime:
    """解析带时区的 datetime；naive 输入直接拒绝。"""
    if isinstance(value, datetime):
        parsed = value
    else:
        try:
            parsed = datetime.fromisoformat(value)
        except (TypeError, ValueError) as exc:
            raise TimeSemanticsError(f"{field_name} 无法解析：{value!r}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise TimeSemanticsError(f"{field_name} 必须是带时区的 datetime：{value!r}")
    return parsed


def to_timezone(value: str | datetime, timezone_name: str, *, field_name: str = "datetime") -> datetime:
    """显式时区转换；未知时区拒绝，不做隐式本地化。"""
    parsed = parse_aware(value, field_name=field_name)
    try:
        zone = ZoneInfo(timezone_name)
    except Exception as exc:  # noqa: BLE001 - 未知时区一律拒绝
        raise TimeSemanticsError(f"未知时区：{timezone_name}") from exc
    return parsed.astimezone(zone)


@dataclass(frozen=True)
class TimeFacts:
    """一条历史事实的时间四元组 + 观察上下文。"""

    effective_at: datetime | None = None
    announced_at: datetime | None = None
    known_at: datetime | None = None
    ingested_at: datetime | None = None
    as_of: datetime | None = None
    as_of_precision: AsOfPrecision | None = None
    timezone_name: str = DEFAULT_TIMEZONE
    trading_date: date | None = None
    calendar_version: str | None = None
    data_revision: str | None = None
    notes: dict = field(default_factory=dict)


def validate_time_facts(facts: TimeFacts) -> dict:
    """结构化校验；不抛异常，便于批量审计。"""
    flags: list[str] = []
    for name in ("effective_at", "announced_at", "known_at", "ingested_at", "as_of"):
        value = getattr(facts, name)
        if value is not None:
            try:
                parse_aware(value, field_name=name)
            except TimeSemanticsError:
                flags.append(f"{name.upper()}_NAIVE_OR_INVALID")
    if facts.as_of is not None and facts.as_of_precision is None:
        flags.append("AS_OF_PRECISION_MISSING")
    if facts.known_at and facts.announced_at and facts.known_at < facts.announced_at:
        flags.append("KNOWN_BEFORE_ANNOUNCED")
    if facts.ingested_at and facts.announced_at and facts.ingested_at < facts.announced_at:
        flags.append("INGESTED_BEFORE_ANNOUNCED")
    if facts.ingested_at and facts.known_at and facts.ingested_at < facts.known_at:
        flags.append("INGESTED_BEFORE_KNOWN")
    if facts.as_of is not None and facts.known_at and facts.known_at > facts.as_of:
        flags.append("KNOWN_AFTER_AS_OF")
    if facts.as_of is not None and facts.effective_at and facts.effective_at > facts.as_of:
        flags.append("EFFECTIVE_AFTER_AS_OF")
    if facts.as_of is not None and facts.as_of_precision is AsOfPrecision.TRADING_CLOSE and facts.trading_date is None:
        flags.append("TRADING_DATE_MISSING")
    if facts.as_of is not None and not facts.calendar_version:
        flags.append("CALENDAR_VERSION_MISSING")
    if facts.known_at is None:
        flags.append("PIT_UNVERIFIED")
    return {
        "valid": not [flag for flag in flags if flag != "PIT_UNVERIFIED"],
        "pit_verified": "PIT_UNVERIFIED" not in flags,
        "status": STATUS_PIT_UNVERIFIED if "PIT_UNVERIFIED" in flags else STATUS_OK,
        "flags": flags,
    }


def require_time_contract(facts: TimeFacts) -> dict:
    """严格入口：任何非 PIT_UNVERIFIED 的 flag 都抛错。"""
    verdict = validate_time_facts(facts)
    blocking = [flag for flag in verdict["flags"] if flag != "PIT_UNVERIFIED"]
    if blocking:
        raise TimeSemanticsError(f"时间语义非法：{blocking}")
    return verdict


@dataclass(frozen=True)
class DateRange:
    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise TimeSemanticsError("区间结束早于开始")

    def contains(self, day: date) -> bool:
        """双闭区间。"""
        return self.start <= day <= self.end


def normalize_range(start: date, end: date) -> DateRange:
    """统一双闭区间；不做静默交换。"""
    return DateRange(start=start, end=end)


def require_factor_known_at(factor_known_at: datetime, as_of: datetime) -> None:
    """因子/公司行为必须在其可知时间之后才可使用。"""
    known = parse_aware(factor_known_at, field_name="factor_known_at")
    observed = parse_aware(as_of, field_name="as_of")
    if known > observed:
        raise TimeSemanticsError("复权因子在 as_of 之后才可知，禁止回填使用")


def describe_as_of(precision: AsOfPrecision, day: date, timezone_name: str = DEFAULT_TIMEZONE) -> dict:
    """把 as_of 语义写清楚，供报告/诊断使用。"""
    return {
        "precision": precision.value,
        "trading_date": day.isoformat(),
        "timezone": timezone_name,
        "meaning": {
            AsOfPrecision.TRADING_CLOSE: "该交易日收盘后可见的数据",
            AsOfPrecision.NATURAL_DAY: "该自然日 00:00 起可见的数据",
            AsOfPrecision.EXACT: "精确时刻可见的数据",
        }[precision],
    }


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
