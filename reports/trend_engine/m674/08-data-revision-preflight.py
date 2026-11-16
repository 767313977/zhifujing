"""M6.7.4 B8：data_revision 安装预检（**只读**，默认拒绝任何非 disposable 库）。

用法：

    python reports/trend_engine/m674/08-data-revision-preflight.py --db <path> [--json]

退出码：0 = 可安装/已就绪；2 = 未就绪（可安装但有缺口）；3 = 拒绝执行（受保护库/非 disposable）。
本脚本永远不写库、不建表、不装触发器。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
from pathlib import Path

#: 四个原始研究库：任何情况下都不允许被本脚本检查通过。
FORBIDDEN_NAMES = {
    "b1_research.db",
    "history.db",
    "b2_final_snapshot.db",
    "fupan.db",
}

#: 既有 staging 目录：只允许只读哈希，不允许安装/预检。
FORBIDDEN_PATH_PARTS = {"m64_staging", "staging", "research"}

#: 允许的 disposable 标识（文件名/父目录）。
DISPOSABLE_MARKERS = ("m674", "m675", "disposable", "pytest", "tmp")

REQUIRED_TABLES = ("data_revision", "data_revision_meta")

#: 四个原始研究库的默认位置（用于 schema 指纹识别「复制后伪装」）。
PROTECTED_DB_PATHS = (
    "backend/data/b1_research.db",
    "backend/data/history.db",
    "backend/data/b2_final_snapshot.db",
    "backend/data/fupan.db",
)


class PreflightRejected(RuntimeError):
    """路径不在允许范围内。"""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def schema_fingerprint(path: Path) -> str:
    """表名 + 列定义指纹；用于识别复制后的原始库。只读。"""
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        rows = []
        tables = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        for table in tables:
            columns = [f"{row[1]}:{row[2]}" for row in connection.execute(f"PRAGMA table_info('{table}')")]
            rows.append(f"{table}({','.join(columns)})")
        digest = hashlib.sha256("|".join(rows).encode("utf-8")).hexdigest().upper()
        return digest
    finally:
        connection.close()


def _protected_fingerprints(root: Path) -> dict[str, str]:
    fingerprints: dict[str, str] = {}
    for relative in PROTECTED_DB_PATHS:
        path = root / relative
        if path.exists():
            try:
                fingerprints[relative] = schema_fingerprint(path)
            except sqlite3.Error:
                continue
    return fingerprints


def assert_disposable(path: Path, *, root: Path | None = None) -> Path:
    """拒绝四个原始库、既有 staging、symlink/硬链接、URI 与未知身份。"""
    raw = str(path)
    if raw.startswith("file:"):
        raise PreflightRejected("拒绝：不接受 SQLite URI 字符串，请传真实文件路径")
    candidate = Path(path).expanduser()
    if any(part == ".." for part in candidate.parts):
        raise PreflightRejected("拒绝：路径包含 ..")
    resolved = candidate.resolve()
    if resolved.name in FORBIDDEN_NAMES:
        raise PreflightRejected(f"拒绝：{resolved.name} 是受保护研究库")
    for part in (candidate, *candidate.parents):
        if part.exists() and part.is_symlink():
            raise PreflightRejected(f"拒绝：路径含 symlink：{part}")
    if resolved.exists():
        stat = resolved.stat()
        if stat.st_nlink > 1:
            raise PreflightRejected("拒绝：路径是硬链接（可能伪装原始库）")
        fingerprints = _protected_fingerprints(root or Path.cwd())
        if fingerprints and schema_fingerprint(resolved) in fingerprints.values():
            raise PreflightRejected("拒绝：schema 指纹与受保护研究库一致（疑似复制伪装）")
    parts = {part.lower() for part in resolved.parts}
    if parts & FORBIDDEN_PATH_PARTS:
        raise PreflightRejected("拒绝：路径位于既有 staging/研究目录")
    if os.environ.get("M674_DISPOSABLE_DB") == "1" or os.environ.get("M675_DISPOSABLE_DB") == "1":
        return resolved
    haystack = "|".join(part.lower() for part in resolved.parts)
    if not any(marker in haystack for marker in DISPOSABLE_MARKERS):
        raise PreflightRejected("拒绝：未标记为 disposable（文件名/目录需含 m674/m675/disposable/tmp）")
    return resolved


def inspect(path: Path) -> dict:
    """只读检查；不创建文件、不写库。"""
    resolved = assert_disposable(path)
    if not resolved.exists():
        return {
            "path": resolved.name,
            "exists": False,
            "ready": False,
            "warnings": ["数据库文件不存在（预检不会创建）"],
        }
    connection = sqlite3.connect(f"file:{resolved}?mode=ro", uri=True)
    try:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        triggers = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='trigger'")
        }
        revision_rows = []
        if "data_revision" in tables:
            revision_rows = [
                {"domain": row[0], "revision": row[1]}
                for row in connection.execute(
                    "SELECT domain, revision FROM data_revision ORDER BY domain"
                )
            ]
        db_uuid = None
        if "data_revision_meta" in tables:
            row = connection.execute(
                "SELECT value FROM data_revision_meta WHERE key = 'db_uuid'"
            ).fetchone()
            db_uuid = row[0] if row else None
        integrity = connection.execute("PRAGMA integrity_check").fetchone()
        warnings = []
        for table in REQUIRED_TABLES:
            if table not in tables:
                warnings.append(f"缺少表 {table}")
        if not db_uuid:
            warnings.append("缺少 db_uuid")
        if not revision_rows:
            warnings.append("data_revision 没有行")
        return {
            "path": resolved.name,
            "exists": True,
            "tables": sorted(tables),
            "trigger_count": len(triggers),
            "revision_rows": revision_rows,
            "db_uuid_present": bool(db_uuid),
            "integrity_check": integrity[0] if integrity else None,
            "ready": not warnings and integrity and integrity[0] == "ok",
            "warnings": warnings,
        }
    finally:
        connection.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="data_revision 只读安装预检")
    parser.add_argument("--db", required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        payload = inspect(Path(args.db))
    except PreflightRejected as exc:
        print(json.dumps({"rejected": str(exc)}, ensure_ascii=False))
        return 3
    print(json.dumps(payload, ensure_ascii=False, indent=2 if args.json else None))
    return 0 if payload.get("ready") else 2


if __name__ == "__main__":
    raise SystemExit(main())
