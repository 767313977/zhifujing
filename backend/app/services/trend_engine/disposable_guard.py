"""M6.7.7 B13：disposable 资源路径守卫。

故障注入/压力测试只能作用于一次性数据库；本模块拒绝：

- 四个原始研究库文件名；
- `backend/data` 下的任何路径；
- symlink / hardlink（nlink > 1）；
- SQLite URI（`file:`、`?mode=`）；
- 不在允许根目录下的路径。

异常消息只含路径名，不含用户目录。
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

PROTECTED_DB_NAMES = frozenset(
    {"b1_research.db", "history.db", "b2_final_snapshot.db", "fupan.db"}
)


class UnsafeDisposablePath(RuntimeError):
    pass


def assert_disposable_path(path: str | Path, *, allowed_root: str | Path | None = None) -> Path:
    raw = str(path)
    if "file:" in raw or "?" in raw or "mode=" in raw:
        raise UnsafeDisposablePath("拒绝 SQLite URI / 查询串")
    candidate = Path(raw)
    if candidate.is_symlink():
        raise UnsafeDisposablePath(f"拒绝 symlink：{candidate.name}")
    if candidate.name in PROTECTED_DB_NAMES:
        raise UnsafeDisposablePath(f"拒绝保护库：{candidate.name}")
    resolved = candidate.resolve()
    parts = [part.lower() for part in resolved.parts]
    if "backend" in parts and "data" in parts:
        index = parts.index("backend")
        if index + 1 < len(parts) and parts[index + 1] == "data":
            raise UnsafeDisposablePath("拒绝 backend/data 下的路径")
    if candidate.exists():
        try:
            if os.stat(candidate).st_nlink > 1:
                raise UnsafeDisposablePath("拒绝 hardlink（nlink > 1）")
        except OSError as exc:
            raise UnsafeDisposablePath(f"无法检查文件链接数：{exc}") from exc
    root = Path(allowed_root).resolve() if allowed_root else Path(tempfile.gettempdir()).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise UnsafeDisposablePath(f"路径不在允许根目录：{root.name}") from exc
    return resolved
