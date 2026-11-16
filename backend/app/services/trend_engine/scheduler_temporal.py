"""M6.7.5 B10：Scheduler / Job 时间语义与重试上下文。

规则：

- current-only job 必须记录实际数据观察时间 `observed_at`；
- 重试/补跑复用原始任务上下文（target_date / data_revision / calendar_version），
  不得用新 revision 冒充原任务结果；
- 无历史 PIT 数据的补跑标记 `PIT_UNVERIFIED`；
- 交易日历版本进入幂等键；
- 幂等键 = job_type + target_date + data_revision + calendar_version + params_hash；
- DST 歧义/不存在时刻显式标记，不静默重复或漏跑；
- 失败任务不得报告成功。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from app.services.trend_engine import status_codes as sc

JOB_STATUS_SUCCESS = "SUCCESS"
JOB_STATUS_PARTIAL = "PARTIAL"
JOB_STATUS_FAILED = "FAILED"


class JobContextError(ValueError):
    """任务上下文缺失或非法。"""


@dataclass(frozen=True)
class JobContext:
    job_type: str
    target_date: date
    data_revision: str | None
    calendar_version: str | None
    timezone_name: str = "Asia/Shanghai"
    attempt: int = 1
    observed_at: datetime | None = None
    known_at: datetime | None = None
    params: dict = field(default_factory=dict)
    backfill: bool = False
    pit_verified: bool = False


def _canonical(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def params_hash(params: dict | None) -> str:
    return hashlib.sha256(_canonical(params or {}).encode("utf-8")).hexdigest().upper()


def build_idempotency_key(context: JobContext) -> str:
    if not context.job_type:
        raise JobContextError("job_type 不能为空")
    if not context.calendar_version:
        raise JobContextError("calendar_version 不能为空")
    payload = {
        "job_type": context.job_type,
        "target_date": str(context.target_date),
        "data_revision": context.data_revision or "CURRENT",
        "calendar_version": context.calendar_version,
        "params_hash": params_hash(context.params),
        "timezone": context.timezone_name,
    }
    return f"job:{hashlib.sha256(_canonical(payload).encode('utf-8')).hexdigest().upper()}"


def build_retry_context(original: JobContext, *, attempt: int, observed_at: datetime | None = None) -> JobContext:
    """重试保留原始 target/revision/calendar/known_at；只允许更新 attempt/observed_at。"""
    if attempt < 1:
        raise JobContextError("attempt 必须 >= 1")
    if original.attempt != attempt - 1:
        raise JobContextError("attempt 必须连续递增")
    return replace(
        original,
        attempt=attempt,
        observed_at=observed_at or original.observed_at,
        known_at=original.known_at,
        data_revision=original.data_revision,
        calendar_version=original.calendar_version,
    )


def validate_job_context(context: JobContext) -> dict:
    flags: list[str] = []
    if not context.timezone_name:
        flags.append("TIMEZONE_MISSING")
    if not context.calendar_version:
        flags.append("CALENDAR_VERSION_MISSING")
    if not context.data_revision:
        flags.append("DATA_REVISION_UNKNOWN")
    if context.observed_at is None:
        flags.append("OBSERVED_AT_MISSING")
    if context.backfill and not context.pit_verified:
        flags.append("PIT_UNVERIFIED")
    return {
        "valid": not [flag for flag in flags if flag != "PIT_UNVERIFIED"],
        "pit_verified": "PIT_UNVERIFIED" not in flags,
        "flags": flags,
    }


def completion_status(status: str) -> dict:
    """任务完成状态 → 是否成功 + 退出码；失败不得映射成 0。"""
    if status == JOB_STATUS_SUCCESS:
        category = sc.CATEGORY_OK
    elif status == JOB_STATUS_PARTIAL:
        category = sc.CATEGORY_DATA_GAP
    else:
        category = sc.CATEGORY_INTEGRITY
    return {
        "status": status,
        "success": status == JOB_STATUS_SUCCESS,
        "category": category,
        "exit_code": int(sc.EXIT_CODES[category]),
    }


def detect_dst_issue(day: date, local_time: time, timezone_name: str) -> dict:
    """检测当地时刻的 DST 歧义/不存在；不做静默修正。"""
    zone = ZoneInfo(timezone_name)
    naive = datetime.combine(day, local_time)
    first = naive.replace(tzinfo=zone, fold=0)
    second = naive.replace(tzinfo=zone, fold=1)
    ambiguous = first.utcoffset() != second.utcoffset()
    # 不存在：round-trip 后本地时间不再等于原值
    round_trip = first.astimezone(ZoneInfo("UTC")).astimezone(zone)
    nonexistent = round_trip.replace(tzinfo=None) != naive
    flags = []
    if ambiguous:
        flags.append("DST_AMBIGUOUS")
    if nonexistent:
        flags.append("DST_NONEXISTENT")
    return {"flags": flags, "ambiguous": ambiguous, "nonexistent": nonexistent}
