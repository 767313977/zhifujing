"""个股事件（公告 / 研报 / 解禁）的**带 TTL 的落库缓存**。

分工：`sources/em_events.py` 只管取数与归一，这里负责「什么时候该重新请求」。
TTL：公告 6 小时，研报 / 解禁 1 天 —— 它们都不是盘中会变的数据，没必要每次打开
个股页都打一次上游；而杀猪盘体检与事件面板读的是同一份缓存，一次请求两处用。

**不抛异常**：返回值里 `note` 说明失败原因，`stale=True` 表示给的是旧缓存。
页面把这一块当增强信息 —— 上游挂了不该让个股页报错，也不该把已缓存的公告清空。
"""

import logging
from dataclasses import asdict
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.db import session_scope, upsert_many
from app.external_guard import enabled as external_fetch_enabled
from app.models import StockEventCache
from app.runtime_context import user_research_write_blocked
from app.sources import em_events

logger = logging.getLogger(__name__)

#: kind → (取数函数, 缓存有效期)
KINDS: dict[str, tuple[object, timedelta]] = {
    "notices": (em_events.fetch_notices, timedelta(hours=6)),
    "reports": (em_events.fetch_reports, timedelta(hours=24)),
    "unlock": (em_events.fetch_unlocks, timedelta(hours=24)),
}


def _read(
    code: str, kind: str, session: Session | None = None
) -> tuple[list[dict] | None, datetime | None]:
    if session is not None:
        row = session.get(StockEventCache, (code, kind))
        return (None, None) if row is None else (list(row.payload or []), row.fetched_at)
    with session_scope() as db:
        row = db.get(StockEventCache, (code, kind))
        if row is None:
            return None, None
        return list(row.payload or []), row.fetched_at


def _write(code: str, kind: str, rows: list[dict]) -> None:
    if user_research_write_blocked():
        # S6.12：普通 HTTP 请求不写研究数据；本次取到的数据照常返回，只是不落缓存
        logger.info("请求内跳过事件缓存写入：%s/%s", code, kind)
        return
    with session_scope() as session:
        # 走 SQLite 原子 upsert：同一只票并发打开时不会出现「都查到 None → 都 INSERT」
        # 撞 (code, kind) 主键（与 2026-12-16 的写入竞态同类）。
        upsert_many(
            session,
            StockEventCache,
            [
                {
                    "code": code,
                    "kind": kind,
                    "fetched_at": datetime.now(),
                    "payload": rows,
                }
            ],
        )


def peek(code: str, kind: str, session: Session | None = None) -> list[dict]:
    """只读缓存、**不请求上游**；没有缓存时返回空列表。

    给「不想为了看一眼而打外部接口」的场景用（如收盘简报里的自选公告）：
    用户打开过个股页或跑过体检后自然会有缓存。

    批量接口（风险角标）手里已经有会话，传 `session` 复用同一个连接，
    避免几十只票各开一次 `session_scope`。
    """
    rows, _ = _read(code, kind, session)
    return rows or []


def load(code: str, kind: str) -> dict:
    """读一件事的数据：`{rows, fetched_at, stale, note}`。

    - 缓存新鲜 → 直接用，不发请求；
    - 过期或没有 → 请求上游，成功后写回缓存；
    - 上游失败 → 有旧缓存就给旧缓存（`stale=True`），没有就返回空行 + `note`。

    `kind` 只接受 `KINDS` 里的三个值；非法值直接抛 `ValueError`（这是编程错误，
    不是数据源问题，不该静默吞掉）。
    """
    if kind not in KINDS:
        raise ValueError(f"未知的事件类型：{kind}")
    fetcher, ttl = KINDS[kind]
    rows, fetched_at = _read(code, kind)
    fresh = fetched_at is not None and datetime.now() - fetched_at < ttl
    if rows is not None and fresh:
        return {
            "rows": rows,
            "fetched_at": fetched_at.isoformat(timespec="seconds"),
            "stale": False,
            "note": None,
        }

    if not external_fetch_enabled():
        # 离线验收：**根本不去请求上游**，只给已有缓存（或明确说没有）
        if rows is not None:
            return {
                "rows": rows,
                "fetched_at": (
                    fetched_at.isoformat(timespec="seconds") if fetched_at else None
                ),
                "stale": True,
                "note": "离线验收模式：未请求上游，显示的是上次缓存",
            }
        return {
            "rows": [],
            "fetched_at": None,
            "stale": False,
            "note": "离线验收模式：未请求上游，本地暂无缓存",
        }

    try:
        items = fetcher(code)  # type: ignore[operator]
    except Exception as exc:  # noqa: BLE001 - 上游失败只降级，不让页面 500
        logger.warning("取 %s 的 %s 失败：%s", code, kind, exc)
        if rows is not None:
            return {
                "rows": rows,
                "fetched_at": (
                    fetched_at.isoformat(timespec="seconds") if fetched_at else None
                ),
                "stale": True,
                "note": "数据源暂时不可用，显示的是上次缓存",
            }
        return {
            "rows": [],
            "fetched_at": None,
            "stale": False,
            "note": "数据源暂时没返回，请稍后再试",
        }

    payload = [asdict(item) for item in items]
    try:
        _write(code, kind, payload)
    except Exception as exc:  # noqa: BLE001 - 写缓存失败不影响这次返回
        logger.warning("写 %s 的 %s 缓存失败：%s", code, kind, exc)
    return {
        "rows": payload,
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "stale": False,
        "note": None,
    }
