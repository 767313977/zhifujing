"""M6.7.6 B9：Artifact Replay Ledger（disposable SQLite，append-only）。

用途：M6.7.5 只能靠 artifact 自身哈希发现篡改，无法发现「旧的有效文件重放」。
本模块提供本地 append-only 账本：

- `register()` 首次登记；同 artifact 同哈希幂等返回；同 id 不同哈希拒绝；
- `verify()` 查询登记状态并区分 **首次验证 / 重复提交（replay） / 哈希冲突**；
- 每条记录带 `previous_entry_hash` 与 `entry_hash`，可校验链完整性；
- `ledger_meta` 保存 head sequence/hash，可发现**尾部回滚**；
- SQLite trigger 拒绝 UPDATE/DELETE，追加写只允许 INSERT；
- 损坏 / schema 不匹配 / 链断裂 / 回滚 → fail closed（LedgerIntegrityError）。

防重放判定依赖账本状态，**不依赖 artifact 自身时间戳**。
生产账本不接入；本模块只用于 disposable 测试与设计验证。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

SCHEMA_VERSION = 1
GENESIS = "GENESIS"


class LedgerError(RuntimeError):
    """账本错误基类。"""


class LedgerUnavailable(LedgerError):
    """文件不存在 / 被占用 / 无法打开。"""


class LedgerCorrupted(LedgerError):
    """不是 SQLite、schema 不匹配或 quick_check 失败。"""


class LedgerIntegrityError(LedgerError):
    """链断裂、尾部回滚或记录被篡改。"""


class LedgerConflict(LedgerError):
    """同一 artifact_id 对应不同哈希。"""


def _canonical(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _utc_text(value: datetime | None) -> str:
    moment = value or datetime.now(timezone.utc)
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise LedgerError("时间必须带时区")
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


@dataclass(frozen=True)
class LedgerEntry:
    sequence: int
    artifact_id: str
    manifest_hash: str
    artifact_hash: str
    key_id: str
    signature_algorithm: str
    created_at: str
    accepted_at: str
    acceptance_context: str
    previous_entry_hash: str
    entry_hash: str
    schema_version: int

    def as_dict(self) -> dict:
        return {
            "sequence": self.sequence,
            "artifact_id": self.artifact_id,
            "manifest_hash": self.manifest_hash,
            "artifact_hash": self.artifact_hash,
            "key_id": self.key_id,
            "signature_algorithm": self.signature_algorithm,
            "created_at": self.created_at,
            "accepted_at": self.accepted_at,
            "acceptance_context": self.acceptance_context,
            "previous_entry_hash": self.previous_entry_hash,
            "entry_hash": self.entry_hash,
            "schema_version": self.schema_version,
        }


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS ledger_schema_meta (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger_meta (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger_entries (
    sequence           INTEGER PRIMARY KEY AUTOINCREMENT,
    artifact_id        TEXT NOT NULL,
    manifest_hash      TEXT NOT NULL,
    artifact_hash      TEXT NOT NULL,
    key_id             TEXT NOT NULL,
    signature_algorithm TEXT NOT NULL,
    created_at         TEXT NOT NULL,
    accepted_at        TEXT NOT NULL,
    acceptance_context TEXT NOT NULL,
    previous_entry_hash TEXT NOT NULL,
    entry_hash         TEXT NOT NULL,
    schema_version     INTEGER NOT NULL,
    UNIQUE (artifact_id)
);
CREATE TRIGGER IF NOT EXISTS ledger_no_update
BEFORE UPDATE ON ledger_entries
BEGIN
    SELECT RAISE(ABORT, 'artifact ledger is append-only');
END;
CREATE TRIGGER IF NOT EXISTS ledger_no_delete
BEFORE DELETE ON ledger_entries
BEGIN
    SELECT RAISE(ABORT, 'artifact ledger is append-only');
END;
"""

_REQUIRED_TABLES = frozenset({"ledger_schema_meta", "ledger_meta", "ledger_entries"})


def _entry_hash(entry: dict) -> str:
    """链哈希：排除 `entry_hash` 与自增 `sequence`（后者在 INSERT 后才确定）。"""
    body = {
        key: value
        for key, value in entry.items()
        if key not in {"entry_hash", "sequence"}
    }
    return hashlib.sha256(_canonical(body).encode("utf-8")).hexdigest().upper()


class ArtifactLedger:
    schema_version = SCHEMA_VERSION

    def __init__(self, path: str | Path, *, create: bool = False, busy_timeout_ms: int = 2000) -> None:
        self.path = Path(path)
        self.busy_timeout_ms = int(busy_timeout_ms)
        self._initialise(create=create)

    # ---------------------------------------------------------------- 基础设施

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            str(self.path), timeout=self.busy_timeout_ms / 1000.0, isolation_level=None
        )
        connection.row_factory = sqlite3.Row
        connection.execute(f"PRAGMA busy_timeout = {self.busy_timeout_ms}")
        return connection

    @contextmanager
    def _session(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            yield connection
        finally:
            connection.close()

    def _initialise(self, *, create: bool) -> None:
        if not self.path.exists() or self.path.stat().st_size == 0:
            if not create:
                raise LedgerUnavailable("ledger 文件不存在；需要 create=True")
            with self._session() as connection:
                connection.executescript(_SCHEMA_SQL)
                connection.execute(
                    "INSERT OR REPLACE INTO ledger_schema_meta(key, value) VALUES ('schema_version', ?)",
                    (str(SCHEMA_VERSION),),
                )
                connection.execute(
                    "INSERT OR REPLACE INTO ledger_meta(key, value) VALUES ('head_sequence', '0')"
                )
                connection.execute(
                    "INSERT OR REPLACE INTO ledger_meta(key, value) VALUES ('head_hash', ?)",
                    (GENESIS,),
                )
            return

        with self.path.open("rb") as handle:
            header = handle.read(16)
        if header != b"SQLite format 3\x00":
            raise LedgerCorrupted("不是 SQLite 文件")
        with self._session() as connection:
            tables = {
                row["name"]
                for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            if not _REQUIRED_TABLES <= tables:
                raise LedgerCorrupted(f"缺少表：{sorted(_REQUIRED_TABLES - tables)}")
            row = connection.execute(
                "SELECT value FROM ledger_schema_meta WHERE key='schema_version'"
            ).fetchone()
            if row is None or int(row["value"]) != SCHEMA_VERSION:
                raise LedgerCorrupted("ledger schema_version 不匹配")
            check = connection.execute("PRAGMA quick_check").fetchone()
            if check is None or check[0] != "ok":
                raise LedgerCorrupted("quick_check 失败")
        verdict = self.verify_chain()
        if not verdict["valid"]:
            raise LedgerIntegrityError(f"ledger 链校验失败：{verdict['reason']}")

    # ---------------------------------------------------------------- 写

    def register(
        self,
        *,
        artifact_id: str,
        manifest_hash: str,
        artifact_hash: str,
        key_id: str,
        signature_algorithm: str,
        acceptance_context: str = "",
        created_at: datetime | None = None,
        now: datetime | None = None,
    ) -> tuple[LedgerEntry, bool]:
        """登记 artifact；返回 (entry, created)。重复同哈希 → created=False。"""
        if not artifact_id or not manifest_hash or not artifact_hash:
            raise LedgerError("artifact_id / manifest_hash / artifact_hash 不能为空")
        accepted_at = _utc_text(now)
        created_text = _utc_text(created_at) if created_at is not None else accepted_at
        with self._session() as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as exc:
                raise LedgerUnavailable(str(exc)) from exc
            try:
                existing = connection.execute(
                    "SELECT * FROM ledger_entries WHERE artifact_id=?", (artifact_id,)
                ).fetchone()
                if existing is not None:
                    if (
                        existing["manifest_hash"] != manifest_hash
                        or existing["artifact_hash"] != artifact_hash
                    ):
                        raise LedgerConflict(
                            f"artifact_id {artifact_id} 已登记不同哈希（疑似替换/冲突）"
                        )
                    connection.execute("COMMIT")
                    return self._row(existing), False

                head = connection.execute(
                    "SELECT value FROM ledger_meta WHERE key='head_hash'"
                ).fetchone()
                head_hash = head["value"] if head is not None else GENESIS
                body = {
                    "artifact_id": artifact_id,
                    "manifest_hash": manifest_hash,
                    "artifact_hash": artifact_hash,
                    "key_id": key_id,
                    "signature_algorithm": signature_algorithm,
                    "created_at": created_text,
                    "accepted_at": accepted_at,
                    "acceptance_context": acceptance_context,
                    "previous_entry_hash": head_hash,
                    "schema_version": SCHEMA_VERSION,
                }
                entry_hash = _entry_hash(body)
                cursor = connection.execute(
                    "INSERT INTO ledger_entries("
                    "artifact_id, manifest_hash, artifact_hash, key_id, signature_algorithm,"
                    " created_at, accepted_at, acceptance_context, previous_entry_hash,"
                    " entry_hash, schema_version"
                    ") VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        artifact_id,
                        manifest_hash,
                        artifact_hash,
                        key_id,
                        signature_algorithm,
                        created_text,
                        accepted_at,
                        acceptance_context,
                        head_hash,
                        entry_hash,
                        SCHEMA_VERSION,
                    ),
                )
                sequence = int(cursor.lastrowid)
                connection.execute(
                    "INSERT OR REPLACE INTO ledger_meta(key, value) VALUES ('head_sequence', ?)",
                    (str(sequence),),
                )
                connection.execute(
                    "INSERT OR REPLACE INTO ledger_meta(key, value) VALUES ('head_hash', ?)",
                    (entry_hash,),
                )
                connection.execute("COMMIT")
            except Exception:
                connection.execute("ROLLBACK")
                raise
        return self.get(artifact_id), True

    # ---------------------------------------------------------------- 读 / 验证

    def get(self, artifact_id: str) -> LedgerEntry:
        with self._session() as connection:
            row = connection.execute(
                "SELECT * FROM ledger_entries WHERE artifact_id=?", (artifact_id,)
            ).fetchone()
        if row is None:
            raise LedgerError(f"未登记：{artifact_id}")
        return self._row(row)

    def lookup(self, artifact_id: str) -> LedgerEntry | None:
        with self._session() as connection:
            row = connection.execute(
                "SELECT * FROM ledger_entries WHERE artifact_id=?", (artifact_id,)
            ).fetchone()
        return self._row(row) if row is not None else None

    def entries(self) -> list[LedgerEntry]:
        with self._session() as connection:
            rows = connection.execute(
                "SELECT * FROM ledger_entries ORDER BY sequence"
            ).fetchall()
        return [self._row(row) for row in rows]

    def verify(self, *, artifact_id: str, manifest_hash: str, artifact_hash: str) -> dict:
        """区分未登记 / 重复提交（replay）/ 哈希冲突。"""
        entry = self.lookup(artifact_id)
        if entry is None:
            return {
                "registered": False,
                "accepted": False,
                "replay": False,
                "reason": "NOT_REGISTERED",
                "entry": None,
            }
        exact = entry.manifest_hash == manifest_hash and entry.artifact_hash == artifact_hash
        if not exact:
            return {
                "registered": True,
                "accepted": False,
                "replay": True,
                "reason": "HASH_MISMATCH",
                "entry": entry.as_dict(),
            }
        return {
            "registered": True,
            "accepted": True,
            "replay": True,
            "reason": "ALREADY_ACCEPTED",
            "entry": entry.as_dict(),
        }

    def verify_chain(self) -> dict:
        # 三条查询必须在**同一个读事务**里：isolation_level=None 下每条 SELECT 各自
        # 一个快照，并发写入提交在两条 SELECT 之间落地时，entries 与 head 会对不上，
        # 误报 HEAD_HASH_MISMATCH（多进程登记用例偶发）。
        with self._session() as connection:
            connection.execute("BEGIN")
            try:
                rows = connection.execute(
                    "SELECT * FROM ledger_entries ORDER BY sequence"
                ).fetchall()
                head_row = connection.execute(
                    "SELECT value FROM ledger_meta WHERE key='head_sequence'"
                ).fetchone()
                head_hash_row = connection.execute(
                    "SELECT value FROM ledger_meta WHERE key='head_hash'"
                ).fetchone()
            finally:
                connection.execute("ROLLBACK")
        expected_sequence = 1
        previous = GENESIS
        for row in rows:
            entry = self._row(row)
            if entry.sequence != expected_sequence:
                return {"valid": False, "reason": f"SEQUENCE_GAP@{entry.sequence}", "entries": len(rows)}
            if entry.previous_entry_hash != previous:
                return {"valid": False, "reason": f"CHAIN_BREAK@{entry.sequence}", "entries": len(rows)}
            if entry.entry_hash != _entry_hash(entry.as_dict()):
                return {"valid": False, "reason": f"ENTRY_TAMPERED@{entry.sequence}", "entries": len(rows)}
            previous = entry.entry_hash
            expected_sequence += 1
        head_sequence = int(head_row["value"]) if head_row is not None else 0
        head_hash = head_hash_row["value"] if head_hash_row is not None else GENESIS
        if head_sequence != len(rows):
            return {"valid": False, "reason": "TAIL_ROLLBACK", "entries": len(rows)}
        if head_hash != previous:
            return {"valid": False, "reason": "HEAD_HASH_MISMATCH", "entries": len(rows)}
        return {"valid": True, "reason": "OK", "entries": len(rows)}

    @staticmethod
    def _row(row: sqlite3.Row) -> LedgerEntry:
        return LedgerEntry(
            sequence=int(row["sequence"]),
            artifact_id=row["artifact_id"],
            manifest_hash=row["manifest_hash"],
            artifact_hash=row["artifact_hash"],
            key_id=row["key_id"],
            signature_algorithm=row["signature_algorithm"],
            created_at=row["created_at"],
            accepted_at=row["accepted_at"],
            acceptance_context=row["acceptance_context"],
            previous_entry_hash=row["previous_entry_hash"],
            entry_hash=row["entry_hash"],
            schema_version=int(row["schema_version"]),
        )
