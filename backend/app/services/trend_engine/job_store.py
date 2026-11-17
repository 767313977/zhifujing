"""M6.7.6 B3：Scheduler durable job context store（disposable SQLite）。

用途：把 M6.7.5 的 `JobContext` 从纯内存契约推进到可持久化、可恢复、可幂等验证的
本地实现。**只用于 disposable 数据库**（测试 `tmp_path` 或显式路径），刻意不接触
`backend/data` 下的研究库、`fupan.db` 或任何 staging。

设计要点见 `reports/trend_engine/m676/02-scheduler-durable-context-design.md`：

- repository 接口与 SQLite 实现分离，业务层不写散落 SQL；
- 唯一 `idempotency_key`；同 key 不同 `payload_hash` 拒绝（`IdempotencyConflict`）；
- claim / attempt 递增 / 状态迁移在同一事务内完成；
- lease + heartbeat，支持 stale RUNNING 恢复；
- 终态不可被普通重试覆盖；
- schema 版本不匹配、文件损坏、未登记状态一律 fail closed；
- 时间戳统一 UTC 且带时区；不使用系统当前时间填充 `requested_as_of`。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Protocol

from app.services.trend_engine import scheduler_temporal as st
from app.services.trend_engine.time_semantics import parse_aware

SCHEMA_VERSION = 1
PRODUCER = "trend_engine.job_store"

STATE_CREATED = "CREATED"
STATE_SCHEDULED = "SCHEDULED"
STATE_RUNNING = "RUNNING"
STATE_RETRY_WAIT = "RETRY_WAIT"
STATE_SUCCEEDED = "SUCCEEDED"
STATE_FAILED_FINAL = "FAILED_FINAL"
STATE_CANCELLED = "CANCELLED"
STATE_EXPIRED = "EXPIRED"
STATE_UNKNOWN = "UNKNOWN"

STATE_VALUES = frozenset(
    {
        STATE_CREATED,
        STATE_SCHEDULED,
        STATE_RUNNING,
        STATE_RETRY_WAIT,
        STATE_SUCCEEDED,
        STATE_FAILED_FINAL,
        STATE_CANCELLED,
        STATE_EXPIRED,
    }
)
TERMINAL_STATES = frozenset(
    {STATE_SUCCEEDED, STATE_FAILED_FINAL, STATE_CANCELLED, STATE_EXPIRED}
)
ACTIVE_STATES = frozenset(
    {STATE_CREATED, STATE_SCHEDULED, STATE_RUNNING, STATE_RETRY_WAIT}
)

#: 允许的迁移；未列出的一律 IllegalTransition。
ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    STATE_CREATED: frozenset({STATE_SCHEDULED, STATE_CANCELLED, STATE_EXPIRED}),
    STATE_SCHEDULED: frozenset({STATE_RUNNING, STATE_CANCELLED, STATE_EXPIRED}),
    STATE_RUNNING: frozenset(
        {STATE_SUCCEEDED, STATE_RETRY_WAIT, STATE_FAILED_FINAL, STATE_EXPIRED}
    ),
    STATE_RETRY_WAIT: frozenset(
        {STATE_SCHEDULED, STATE_FAILED_FINAL, STATE_CANCELLED, STATE_EXPIRED}
    ),
    STATE_SUCCEEDED: frozenset(),
    STATE_FAILED_FINAL: frozenset(),
    STATE_CANCELLED: frozenset(),
    STATE_EXPIRED: frozenset(),
}

#: 重试等待的默认退避（秒）。
DEFAULT_RETRY_DELAY_SECONDS = 60


class JobStoreError(RuntimeError):
    """job store 的基础错误；所有子类都表示拒绝而非降级。"""


class SchemaMismatch(JobStoreError):
    """schema 版本或表结构不符合预期。"""


class StoreCorrupted(JobStoreError):
    """文件不是 SQLite 或完整性检查失败。"""


class StoreBusy(JobStoreError):
    """数据库被占用，超出 busy_timeout；调用方可重试。"""


class IdempotencyConflict(JobStoreError):
    """同一幂等键对应不同 payload。"""


class JobNotFound(JobStoreError):
    """job_id 不存在。"""


class ClaimLost(JobStoreError):
    """claim 竞争失败或 lease 不属于当前 worker。"""


class IllegalTransition(JobStoreError):
    """状态机不允许该迁移。"""


class UnknownState(JobStoreError):
    """读到了未登记状态。"""


@dataclass(frozen=True)
class JobRecord:
    job_id: str
    idempotency_key: str
    payload_hash: str
    job_type: str
    target_trading_date: str
    requested_as_of: str | None
    original_context_json: str
    data_revision: str | None
    calendar_version: str
    query_mode: str
    state: str
    attempt_number: int
    max_attempts: int
    retry_after: str | None
    created_at: str
    scheduled_at: str | None
    started_at: str | None
    finished_at: str | None
    last_error_class: str | None
    last_error_code: str | None
    diagnostic_id: str | None
    result_artifact_id: str | None
    lease_owner: str | None
    lease_expires_at: str | None
    heartbeat_at: str | None
    cancel_requested_at: str | None
    schema_version: int


@dataclass(frozen=True)
class EnqueueResult:
    job_id: str
    created: bool
    state: str


@dataclass(frozen=True)
class CancelResult:
    job_id: str
    state: str
    cancelled: bool
    cancel_requested: bool


def _canonical(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _utc(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if value.tzinfo is None or value.utcoffset() is None:
        raise JobStoreError("时间必须带时区（禁止 naive datetime）")
    return value.astimezone(timezone.utc)


def _text(value: datetime | None) -> str | None:
    if value is None:
        return None
    return _utc(value).isoformat(timespec="microseconds")


def _parse(text: str | None) -> datetime | None:
    if not text:
        return None
    return parse_aware(text, field_name="timestamp")


def context_payload(context: st.JobContext) -> dict:
    """JobContext → 可持久化的 canonical 结构（不丢任何身份字段）。"""
    return {
        "job_type": context.job_type,
        "target_date": context.target_date.isoformat(),
        "data_revision": context.data_revision,
        "calendar_version": context.calendar_version,
        "timezone_name": context.timezone_name,
        "attempt": context.attempt,
        "observed_at": _text(context.observed_at),
        "known_at": _text(context.known_at),
        "params": context.params,
        "backfill": context.backfill,
        "pit_verified": context.pit_verified,
    }


def payload_digest(payload: dict | str | bytes | None) -> str:
    """请求 payload 的稳定哈希；空 payload 也有确定值。"""
    if payload is None:
        body = b""
    elif isinstance(payload, bytes):
        body = payload
    elif isinstance(payload, str):
        body = payload.encode("utf-8")
    else:
        body = _canonical(payload).encode("utf-8")
    return hashlib.sha256(body).hexdigest().upper()


class JobRepository(Protocol):
    """调度业务层依赖的接口；实现可替换（SQLite / 未来其它后端）。"""

    def enqueue(
        self,
        context: st.JobContext,
        *,
        payload_hash: str,
        query_mode: str = "CURRENT_SNAPSHOT_ONLY",
        max_attempts: int = 3,
        scheduled_at: datetime | None = None,
        requested_as_of: datetime | None = None,
        now: datetime | None = None,
    ) -> EnqueueResult: ...

    def claim(
        self, job_id: str, *, worker_id: str, lease_seconds: int = 300, now: datetime | None = None
    ) -> JobRecord: ...

    def heartbeat(
        self, job_id: str, *, worker_id: str, lease_seconds: int = 300, now: datetime | None = None
    ) -> JobRecord: ...

    def succeed(
        self,
        job_id: str,
        *,
        worker_id: str,
        result_artifact_id: str | None = None,
        now: datetime | None = None,
    ) -> JobRecord: ...

    def fail(
        self,
        job_id: str,
        *,
        worker_id: str,
        retryable: bool,
        error_class: str,
        error_code: str,
        diagnostic_id: str | None = None,
        retry_delay_seconds: int = DEFAULT_RETRY_DELAY_SECONDS,
        now: datetime | None = None,
    ) -> JobRecord: ...

    def cancel(self, job_id: str, *, actor: str = "operator", now: datetime | None = None) -> CancelResult: ...

    def promote_due_retries(self, *, now: datetime | None = None) -> int: ...

    def recover_stale_running(
        self,
        *,
        lease_grace_seconds: int = 0,
        actor: str = "recovery",
        now: datetime | None = None,
    ) -> list[JobRecord]: ...

    def get(self, job_id: str) -> JobRecord: ...

    def counts_by_state(self) -> dict[str, int]: ...

    def transitions(self, job_id: str) -> list[dict]: ...


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS job_schema_meta (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    job_id                TEXT PRIMARY KEY,
    idempotency_key       TEXT NOT NULL,
    payload_hash          TEXT NOT NULL,
    job_type              TEXT NOT NULL,
    target_trading_date   TEXT NOT NULL,
    requested_as_of       TEXT,
    original_context_json TEXT NOT NULL,
    data_revision         TEXT,
    calendar_version      TEXT NOT NULL,
    query_mode            TEXT NOT NULL,
    state                 TEXT NOT NULL,
    attempt_number        INTEGER NOT NULL DEFAULT 0,
    max_attempts          INTEGER NOT NULL DEFAULT 3,
    retry_after           TEXT,
    created_at            TEXT NOT NULL,
    scheduled_at          TEXT,
    started_at            TEXT,
    finished_at           TEXT,
    last_error_class      TEXT,
    last_error_code       TEXT,
    diagnostic_id         TEXT,
    result_artifact_id    TEXT,
    lease_owner           TEXT,
    lease_expires_at      TEXT,
    heartbeat_at          TEXT,
    cancel_requested_at   TEXT,
    schema_version        INTEGER NOT NULL DEFAULT 1,
    CONSTRAINT jobs_state_ck CHECK (state IN (
        'CREATED','SCHEDULED','RUNNING','RETRY_WAIT',
        'SUCCEEDED','FAILED_FINAL','CANCELLED','EXPIRED'
    )),
    CONSTRAINT jobs_attempt_ck CHECK (attempt_number >= 0 AND max_attempts >= 1),
    CONSTRAINT jobs_schema_ck CHECK (schema_version = 1)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_jobs_idempotency_key ON jobs(idempotency_key);
CREATE INDEX IF NOT EXISTS ix_jobs_state_retry ON jobs(state, retry_after);
CREATE INDEX IF NOT EXISTS ix_jobs_lease ON jobs(state, lease_expires_at);
CREATE INDEX IF NOT EXISTS ix_jobs_type_date ON jobs(job_type, target_trading_date);
CREATE TABLE IF NOT EXISTS job_attempts (
    job_id           TEXT NOT NULL,
    attempt_number   INTEGER NOT NULL,
    state            TEXT NOT NULL,
    started_at       TEXT NOT NULL,
    finished_at      TEXT,
    lease_owner      TEXT NOT NULL,
    observed_at      TEXT,
    data_revision    TEXT,
    calendar_version TEXT NOT NULL,
    input_hash       TEXT NOT NULL,
    error_class      TEXT,
    error_code       TEXT,
    diagnostic_id    TEXT,
    PRIMARY KEY (job_id, attempt_number),
    FOREIGN KEY (job_id) REFERENCES jobs(job_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS job_transitions (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id         TEXT NOT NULL,
    from_state     TEXT NOT NULL,
    to_state       TEXT NOT NULL,
    attempt_number INTEGER NOT NULL,
    at             TEXT NOT NULL,
    actor          TEXT NOT NULL,
    reason         TEXT,
    diagnostic_id  TEXT,
    FOREIGN KEY (job_id) REFERENCES jobs(job_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_job_transitions_job ON job_transitions(job_id, id);
"""

_REQUIRED_TABLES = frozenset({"job_schema_meta", "jobs", "job_attempts", "job_transitions"})


def _assert_transition(from_state: str, to_state: str) -> None:
    if from_state == STATE_UNKNOWN or from_state not in STATE_VALUES:
        raise UnknownState(f"未登记状态：{from_state}")
    if to_state not in STATE_VALUES:
        raise IllegalTransition(f"目标状态未登记：{to_state}")
    if to_state not in ALLOWED_TRANSITIONS[from_state]:
        raise IllegalTransition(f"非法迁移 {from_state} → {to_state}")


class SqliteJobStore:
    """disposable SQLite 实现；每次操作独立连接，写操作单事务。"""

    schema_version = SCHEMA_VERSION

    def __init__(self, path: str | Path, *, create: bool = False, busy_timeout_ms: int = 2000) -> None:
        self.path = Path(path)
        self.busy_timeout_ms = int(busy_timeout_ms)
        self._write_lock = threading.Lock()
        if create:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialise(create=create)

    # ---------------------------------------------------------------- 基础设施

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=self.busy_timeout_ms / 1000.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(f"PRAGMA busy_timeout = {self.busy_timeout_ms}")
        return conn

    @contextmanager
    def _session(self) -> Iterator[sqlite3.Connection]:
        """每次操作独立连接，用完即关（Windows 上否则无法删除临时文件）。"""
        conn = self._connect()
        try:
            yield conn
        finally:
            conn.close()

    def _initialise(self, *, create: bool) -> None:
        if not self.path.exists() or self.path.stat().st_size == 0:
            if not create:
                raise SchemaMismatch("job store 文件不存在；需要 create=True 才会建库")
            with self._write_lock, self._session() as conn:
                conn.executescript(_SCHEMA_SQL)
                now_text = _text(datetime.now(timezone.utc))
                conn.execute(
                    "INSERT OR REPLACE INTO job_schema_meta(key, value, updated_at) VALUES (?,?,?)",
                    ("schema_version", str(SCHEMA_VERSION), now_text),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO job_schema_meta(key, value, updated_at) VALUES (?,?,?)",
                    ("producer", PRODUCER, now_text),
                )
            return

        with self.path.open("rb") as handle:
            header = handle.read(16)
        if header != b"SQLite format 3\x00":
            raise StoreCorrupted("不是 SQLite 文件（头部签名不匹配）")
        with self._write_lock, self._session() as conn:
            tables = {
                row["name"]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            if not _REQUIRED_TABLES <= tables:
                raise SchemaMismatch(f"缺少表：{sorted(_REQUIRED_TABLES - tables)}")
            row = conn.execute(
                "SELECT value FROM job_schema_meta WHERE key='schema_version'"
            ).fetchone()
            if row is None:
                raise SchemaMismatch("缺少 schema_version 记录")
            try:
                found = int(row["value"])
            except (TypeError, ValueError) as exc:
                raise SchemaMismatch(f"schema_version 非法：{row['value']!r}") from exc
            if found != SCHEMA_VERSION:
                raise SchemaMismatch(f"schema_version 不匹配：{found} != {SCHEMA_VERSION}")
            check = conn.execute("PRAGMA quick_check").fetchone()
            if check is None or check[0] != "ok":
                raise StoreCorrupted(f"quick_check 失败：{check[0] if check else 'no result'}")

    @staticmethod
    def _exec(conn: sqlite3.Connection, statement: str) -> None:
        try:
            conn.execute(statement)
        except sqlite3.OperationalError as exc:
            message = str(exc).lower()
            if "locked" in message or "busy" in message:
                raise StoreBusy(str(exc)) from exc
            raise

    @staticmethod
    def _record(row: sqlite3.Row | None) -> JobRecord:
        if row is None:
            raise JobNotFound("job 不存在")
        state = row["state"]
        if state not in STATE_VALUES:
            raise UnknownState(f"未登记状态：{state}")
        return JobRecord(**{key: row[key] for key in row.keys()})

    @staticmethod
    def _log_transition(
        conn: sqlite3.Connection,
        *,
        job_id: str,
        from_state: str,
        to_state: str,
        attempt_number: int,
        at: datetime,
        actor: str,
        reason: str | None,
        diagnostic_id: str | None,
    ) -> None:
        _assert_transition(from_state, to_state)
        conn.execute(
            "INSERT INTO job_transitions"
            "(job_id, from_state, to_state, attempt_number, at, actor, reason, diagnostic_id)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (job_id, from_state, to_state, attempt_number, _text(at), actor, reason, diagnostic_id),
        )

    # ---------------------------------------------------------------- enqueue

    def enqueue(
        self,
        context: st.JobContext,
        *,
        payload_hash: str,
        query_mode: str = "CURRENT_SNAPSHOT_ONLY",
        max_attempts: int = 3,
        scheduled_at: datetime | None = None,
        requested_as_of: datetime | None = None,
        now: datetime | None = None,
    ) -> EnqueueResult:
        if not payload_hash:
            raise JobStoreError("payload_hash 不能为空")
        if max_attempts < 1:
            raise JobStoreError("max_attempts 必须 >= 1")
        moment = _utc(now)
        key = st.build_idempotency_key(context)
        scheduled = _utc(scheduled_at) if scheduled_at else moment
        # 只存调用方显式给出的 as_of；绝不用系统当前时间替代。
        requested_as_of_text = _text(requested_as_of) if requested_as_of is not None else None
        original = _canonical(context_payload(context))
        with self._write_lock, self._session() as conn:
            self._exec(conn, "BEGIN IMMEDIATE")
            try:
                existing = conn.execute(
                    "SELECT * FROM jobs WHERE idempotency_key=?", (key,)
                ).fetchone()
                if existing is not None:
                    if existing["payload_hash"] != payload_hash:
                        raise IdempotencyConflict(
                            "同一幂等键对应不同 payload；拒绝覆盖已有 job"
                        )
                    conn.execute("COMMIT")
                    return EnqueueResult(job_id=existing["job_id"], created=False, state=existing["state"])

                job_id = f"job-{hashlib.sha256((key + payload_hash + _text(moment)).encode()).hexdigest()[:24]}"
                conn.execute(
                    "INSERT INTO jobs("
                    "job_id, idempotency_key, payload_hash, job_type, target_trading_date,"
                    " requested_as_of, original_context_json, data_revision, calendar_version,"
                    " query_mode, state, attempt_number, max_attempts, created_at, scheduled_at,"
                    " schema_version"
                    ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        job_id,
                        key,
                        payload_hash,
                        context.job_type,
                        context.target_date.isoformat(),
                        requested_as_of_text,
                        original,
                        context.data_revision,
                        context.calendar_version or "",
                        str(query_mode),
                        STATE_CREATED,
                        0,
                        max_attempts,
                        _text(moment),
                        _text(scheduled),
                        SCHEMA_VERSION,
                    ),
                )
                self._log_transition(
                    conn,
                    job_id=job_id,
                    from_state=STATE_CREATED,
                    to_state=STATE_SCHEDULED,
                    attempt_number=0,
                    at=moment,
                    actor="enqueue",
                    reason=None,
                    diagnostic_id=None,
                )
                conn.execute(
                    "UPDATE jobs SET state=? WHERE job_id=?", (STATE_SCHEDULED, job_id)
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return EnqueueResult(job_id=job_id, created=True, state=STATE_SCHEDULED)

    # ---------------------------------------------------------------- claim

    def claim(
        self, job_id: str, *, worker_id: str, lease_seconds: int = 300, now: datetime | None = None
    ) -> JobRecord:
        if not worker_id:
            raise JobStoreError("worker_id 不能为空")
        if lease_seconds <= 0:
            raise JobStoreError("lease_seconds 必须为正")
        moment = _utc(now)
        lease_until = _text(datetime.fromtimestamp(moment.timestamp() + lease_seconds, timezone.utc))
        with self._write_lock, self._session() as conn:
            self._exec(conn, "BEGIN IMMEDIATE")
            try:
                row = conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
                if row is None:
                    raise JobNotFound(job_id)
                record = self._record(row)
                if record.state in TERMINAL_STATES:
                    raise IllegalTransition(f"终态不可 claim：{record.state}")
                if record.state == STATE_RETRY_WAIT:
                    raise IllegalTransition("RETRY_WAIT 需先 promote_due_retries 再 claim")
                if record.state != STATE_SCHEDULED:
                    raise ClaimLost(f"当前状态不可 claim：{record.state}")
                if record.attempt_number >= record.max_attempts:
                    raise IllegalTransition("attempt 已耗尽，不能 claim")
                updated = conn.execute(
                    "UPDATE jobs SET state=?, attempt_number=attempt_number+1,"
                    " started_at=COALESCE(started_at, ?), lease_owner=?, lease_expires_at=?,"
                    " heartbeat_at=?, retry_after=NULL"
                    " WHERE job_id=? AND state=? AND attempt_number < max_attempts",
                    (
                        STATE_RUNNING,
                        _text(moment),
                        worker_id,
                        lease_until,
                        _text(moment),
                        job_id,
                        STATE_SCHEDULED,
                    ),
                )
                if updated.rowcount != 1:
                    raise ClaimLost("claim 竞争失败（状态已被其它 worker 改变）")
                attempt_number = record.attempt_number + 1
                conn.execute(
                    "INSERT INTO job_attempts("
                    "job_id, attempt_number, state, started_at, lease_owner, observed_at,"
                    " data_revision, calendar_version, input_hash)"
                    " VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        job_id,
                        attempt_number,
                        STATE_RUNNING,
                        _text(moment),
                        worker_id,
                        _text(record_requested_as_of(record)),
                        record.data_revision,
                        record.calendar_version,
                        input_hash_from_record(record),
                    ),
                )
                self._log_transition(
                    conn,
                    job_id=job_id,
                    from_state=STATE_SCHEDULED,
                    to_state=STATE_RUNNING,
                    attempt_number=attempt_number,
                    at=moment,
                    actor=f"worker:{worker_id}",
                    reason=None,
                    diagnostic_id=record.diagnostic_id,
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return self.get(job_id)

    # ---------------------------------------------------------------- heartbeat

    def heartbeat(
        self, job_id: str, *, worker_id: str, lease_seconds: int = 300, now: datetime | None = None
    ) -> JobRecord:
        moment = _utc(now)
        lease_until = _text(datetime.fromtimestamp(moment.timestamp() + lease_seconds, timezone.utc))
        with self._write_lock, self._session() as conn:
            try:
                cursor = conn.execute(
                    "UPDATE jobs SET heartbeat_at=?, lease_expires_at=?"
                    " WHERE job_id=? AND state=? AND lease_owner=?",
                    (_text(moment), lease_until, job_id, STATE_RUNNING, worker_id),
                )
            except sqlite3.OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    raise StoreBusy(str(exc)) from exc
                raise
            if cursor.rowcount != 1:
                raise ClaimLost("heartbeat 失败：lease 不属于当前 worker 或任务已非 RUNNING")
        return self.get(job_id)

    # ---------------------------------------------------------------- 终态

    def succeed(
        self,
        job_id: str,
        *,
        worker_id: str,
        result_artifact_id: str | None = None,
        now: datetime | None = None,
    ) -> JobRecord:
        moment = _utc(now)
        with self._write_lock, self._session() as conn:
            self._exec(conn, "BEGIN IMMEDIATE")
            try:
                record = self._lock_running(conn, job_id, worker_id)
                self._log_transition(
                    conn,
                    job_id=job_id,
                    from_state=STATE_RUNNING,
                    to_state=STATE_SUCCEEDED,
                    attempt_number=record.attempt_number,
                    at=moment,
                    actor=f"worker:{worker_id}",
                    reason=None,
                    diagnostic_id=record.diagnostic_id,
                )
                conn.execute(
                    "UPDATE jobs SET state=?, finished_at=?, result_artifact_id=?,"
                    " lease_owner=NULL, lease_expires_at=NULL, last_error_class=NULL,"
                    " last_error_code=NULL WHERE job_id=? AND state=?",
                    (STATE_SUCCEEDED, _text(moment), result_artifact_id, job_id, STATE_RUNNING),
                )
                conn.execute(
                    "UPDATE job_attempts SET state=?, finished_at=?"
                    " WHERE job_id=? AND attempt_number=?",
                    (STATE_SUCCEEDED, _text(moment), job_id, record.attempt_number),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return self.get(job_id)

    def fail(
        self,
        job_id: str,
        *,
        worker_id: str,
        retryable: bool,
        error_class: str,
        error_code: str,
        diagnostic_id: str | None = None,
        retry_delay_seconds: int = DEFAULT_RETRY_DELAY_SECONDS,
        now: datetime | None = None,
    ) -> JobRecord:
        if not error_class or not error_code:
            raise JobStoreError("error_class / error_code 不能为空")
        moment = _utc(now)
        with self._write_lock, self._session() as conn:
            self._exec(conn, "BEGIN IMMEDIATE")
            try:
                record = self._lock_running(conn, job_id, worker_id)
                exhausted = record.attempt_number >= record.max_attempts
                target = STATE_RETRY_WAIT if (retryable and not exhausted) else STATE_FAILED_FINAL
                retry_after = None
                finished_at = None
                if target == STATE_RETRY_WAIT:
                    retry_after = _text(
                        datetime.fromtimestamp(
                            moment.timestamp() + max(0, int(retry_delay_seconds)), timezone.utc
                        )
                    )
                else:
                    finished_at = _text(moment)
                self._log_transition(
                    conn,
                    job_id=job_id,
                    from_state=STATE_RUNNING,
                    to_state=target,
                    attempt_number=record.attempt_number,
                    at=moment,
                    actor=f"worker:{worker_id}",
                    reason=error_code,
                    diagnostic_id=diagnostic_id or record.diagnostic_id,
                )
                conn.execute(
                    "UPDATE jobs SET state=?, retry_after=?, finished_at=?, last_error_class=?,"
                    " last_error_code=?, diagnostic_id=COALESCE(?, diagnostic_id),"
                    " lease_owner=NULL, lease_expires_at=NULL"
                    " WHERE job_id=? AND state=?",
                    (
                        target,
                        retry_after,
                        finished_at,
                        error_class,
                        error_code,
                        diagnostic_id,
                        job_id,
                        STATE_RUNNING,
                    ),
                )
                conn.execute(
                    "UPDATE job_attempts SET state=?, finished_at=?, error_class=?, error_code=?,"
                    " diagnostic_id=COALESCE(?, diagnostic_id)"
                    " WHERE job_id=? AND attempt_number=?",
                    (
                        target,
                        _text(moment),
                        error_class,
                        error_code,
                        diagnostic_id,
                        job_id,
                        record.attempt_number,
                    ),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return self.get(job_id)

    def _lock_running(self, conn: sqlite3.Connection, job_id: str, worker_id: str) -> JobRecord:
        row = conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        if row is None:
            raise JobNotFound(job_id)
        record = self._record(row)
        if record.state in TERMINAL_STATES:
            raise IllegalTransition(f"终态不可再变更：{record.state}")
        if record.state != STATE_RUNNING:
            raise IllegalTransition(f"任务不在 RUNNING：{record.state}")
        if record.lease_owner != worker_id:
            raise ClaimLost("lease 不属于当前 worker")
        return record

    # ---------------------------------------------------------------- 取消 / 重试 / 恢复

    def cancel(self, job_id: str, *, actor: str = "operator", now: datetime | None = None) -> CancelResult:
        moment = _utc(now)
        with self._write_lock, self._session() as conn:
            self._exec(conn, "BEGIN IMMEDIATE")
            try:
                row = conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
                if row is None:
                    raise JobNotFound(job_id)
                record = self._record(row)
                if record.state in TERMINAL_STATES:
                    conn.execute("COMMIT")
                    return CancelResult(job_id, record.state, False, False)
                if record.state == STATE_RUNNING:
                    conn.execute(
                        "UPDATE jobs SET cancel_requested_at=COALESCE(cancel_requested_at, ?)"
                        " WHERE job_id=?",
                        (_text(moment), job_id),
                    )
                    conn.execute("COMMIT")
                    return CancelResult(job_id, STATE_RUNNING, False, True)
                self._log_transition(
                    conn,
                    job_id=job_id,
                    from_state=record.state,
                    to_state=STATE_CANCELLED,
                    attempt_number=record.attempt_number,
                    at=moment,
                    actor=actor,
                    reason="CANCELLED_BY_OPERATOR",
                    diagnostic_id=record.diagnostic_id,
                )
                conn.execute(
                    "UPDATE jobs SET state=?, finished_at=?, lease_owner=NULL,"
                    " lease_expires_at=NULL WHERE job_id=?",
                    (STATE_CANCELLED, _text(moment), job_id),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return CancelResult(job_id, STATE_CANCELLED, True, False)

    def promote_due_retries(self, *, now: datetime | None = None) -> int:
        moment = _utc(now)
        with self._write_lock, self._session() as conn:
            self._exec(conn, "BEGIN IMMEDIATE")
            try:
                rows = conn.execute(
                    "SELECT * FROM jobs WHERE state=? AND retry_after IS NOT NULL"
                    " AND retry_after <= ?",
                    (STATE_RETRY_WAIT, _text(moment)),
                ).fetchall()
                for row in rows:
                    record = self._record(row)
                    self._log_transition(
                        conn,
                        job_id=record.job_id,
                        from_state=STATE_RETRY_WAIT,
                        to_state=STATE_SCHEDULED,
                        attempt_number=record.attempt_number,
                        at=moment,
                        actor="retry-scheduler",
                        reason="RETRY_DUE",
                        diagnostic_id=record.diagnostic_id,
                    )
                conn.execute(
                    "UPDATE jobs SET state=?, retry_after=NULL"
                    " WHERE state=? AND retry_after IS NOT NULL AND retry_after <= ?",
                    (STATE_SCHEDULED, STATE_RETRY_WAIT, _text(moment)),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return len(rows)

    def recover_stale_running(
        self,
        *,
        lease_grace_seconds: int = 0,
        actor: str = "recovery",
        now: datetime | None = None,
    ) -> list[JobRecord]:
        moment = _utc(now)
        threshold = _text(
            datetime.fromtimestamp(moment.timestamp() - max(0, int(lease_grace_seconds)), timezone.utc)
        )
        recovered: list[str] = []
        with self._write_lock, self._session() as conn:
            self._exec(conn, "BEGIN IMMEDIATE")
            try:
                rows = conn.execute(
                    "SELECT * FROM jobs WHERE state=? AND lease_expires_at IS NOT NULL"
                    " AND lease_expires_at < ?",
                    (STATE_RUNNING, threshold),
                ).fetchall()
                for row in rows:
                    record = self._record(row)
                    exhausted = record.attempt_number >= record.max_attempts
                    target = STATE_FAILED_FINAL if exhausted else STATE_RETRY_WAIT
                    self._log_transition(
                        conn,
                        job_id=record.job_id,
                        from_state=STATE_RUNNING,
                        to_state=target,
                        attempt_number=record.attempt_number,
                        at=moment,
                        actor=actor,
                        reason="WORKER_LEASE_EXPIRED",
                        diagnostic_id=record.diagnostic_id,
                    )
                    conn.execute(
                        "UPDATE jobs SET state=?, retry_after=?, finished_at=?,"
                        " last_error_class=?, last_error_code=?, lease_owner=NULL,"
                        " lease_expires_at=NULL WHERE job_id=? AND state=?",
                        (
                            target,
                            None if exhausted else _text(moment),
                            _text(moment) if exhausted else None,
                            "RETRYABLE_TRANSIENT",
                            "WORKER_LEASE_EXPIRED",
                            record.job_id,
                            STATE_RUNNING,
                        ),
                    )
                    conn.execute(
                        "UPDATE job_attempts SET state=?, finished_at=?,"
                        " error_class=?, error_code=?"
                        " WHERE job_id=? AND attempt_number=?",
                        (
                            target,
                            _text(moment),
                            "RETRYABLE_TRANSIENT",
                            "WORKER_LEASE_EXPIRED",
                            record.job_id,
                            record.attempt_number,
                        ),
                    )
                    recovered.append(record.job_id)
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return [self.get(job_id) for job_id in recovered]

    # ---------------------------------------------------------------- 读

    def get(self, job_id: str) -> JobRecord:
        with self._session() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        return self._record(row)

    def find_by_idempotency_key(self, key: str) -> JobRecord | None:
        with self._session() as conn:
            row = conn.execute(
                "SELECT * FROM jobs WHERE idempotency_key=?", (key,)
            ).fetchone()
        return self._record(row) if row is not None else None

    def counts_by_state(self) -> dict[str, int]:
        with self._session() as conn:
            rows = conn.execute(
                "SELECT state, COUNT(*) AS n FROM jobs GROUP BY state"
            ).fetchall()
        for row in rows:
            if row["state"] not in STATE_VALUES:
                raise UnknownState(f"未登记状态：{row['state']}")
        return {row["state"]: int(row["n"]) for row in rows}

    def transitions(self, job_id: str) -> list[dict]:
        with self._session() as conn:
            rows = conn.execute(
                "SELECT * FROM job_transitions WHERE job_id=? ORDER BY id", (job_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def verify_transition_chain(self, job_id: str) -> dict:
        """校验一个 job 的迁移审计链连续且状态合法（用于多进程断言）。"""
        rows = self.transitions(job_id)
        if not rows:
            return {"valid": False, "reason": "NO_TRANSITIONS", "count": 0}
        previous_to: str | None = None
        problems: list[str] = []
        last_attempt = -1
        for offset, row in enumerate(rows):
            if previous_to is not None and row["from_state"] != previous_to:
                problems.append(f"CHAIN_BREAK@{offset}")
            if row["to_state"] not in STATE_VALUES:
                problems.append(f"UNKNOWN_STATE@{offset}")
            if row["attempt_number"] < last_attempt:
                problems.append(f"ATTEMPT_REGRESSION@{offset}")
            last_attempt = int(row["attempt_number"])
            previous_to = row["to_state"]
        return {
            "valid": not problems,
            "reason": "OK" if not problems else problems[0],
            "count": len(rows),
        }

    def attempts(self, job_id: str) -> list[dict]:
        with self._session() as conn:
            rows = conn.execute(
                "SELECT * FROM job_attempts WHERE job_id=? ORDER BY attempt_number", (job_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def schema_meta(self) -> dict[str, str]:
        with self._session() as conn:
            rows = conn.execute("SELECT key, value FROM job_schema_meta").fetchall()
        return {row["key"]: row["value"] for row in rows}


def record_requested_as_of(record: JobRecord) -> datetime | None:
    return _parse(record.requested_as_of)


def input_hash_from_record(record: JobRecord) -> str:
    """从持久化字段重建 attempt 输入哈希（不重新解析上下文）。"""
    return hashlib.sha256(
        _canonical(
            {
                "payload_hash": record.payload_hash,
                "target_date": record.target_trading_date,
                "data_revision": record.data_revision,
                "calendar_version": record.calendar_version,
                "original_context": record.original_context_json,
            }
        ).encode("utf-8")
    ).hexdigest().upper()


def open_job_store(path: str | Path, *, create: bool = False, busy_timeout_ms: int = 2000) -> SqliteJobStore:
    return SqliteJobStore(path, create=create, busy_timeout_ms=busy_timeout_ms)
