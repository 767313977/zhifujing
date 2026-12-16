"""`app.db` 的 upsert 系列对「同批主键重复」的防护（2026-12-16 加）。

背景：iFinD 曾对同一交易日返回两行（一行只有净流入、一行只有 5日DDE），
`upsert_fill` 的 session.get 看不到同批待插入的行、`upsert_many*` 的 SQLite
`ON CONFLICT DO UPDATE` 也不允许同一条语句影响同一行两次 —— 两处都会直接抛
IntegrityError。这里锁定公共入口的去重行为，保证所有采集模块都免疫。
"""

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db import upsert, upsert_fill, upsert_many, upsert_many_fill
from app.models import Base, StockConcept, StockDde

DAY = date(2026, 12, 16)
CODE = "300880"


def _engine():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return engine


def test_upsert_fill_merges_duplicate_primary_keys():
    """两行各带一列 → 合并成一行，不撞主键，返回实际写入行数 1。"""
    engine = _engine()
    rows = [
        {"trade_date": DAY, "code": CODE, "net_inflow": 29.8865, "dde": None},
        {"trade_date": DAY, "code": CODE, "net_inflow": None, "dde": 29.8865},
    ]
    with Session(engine) as session:
        assert upsert_fill(session, StockDde, rows) == 1
        session.commit()
    with Session(engine) as session:
        row = session.get(StockDde, (DAY, CODE))
        assert row is not None
        assert row.net_inflow == pytest.approx(29.8865)
        assert row.dde == pytest.approx(29.8865)


def test_upsert_fill_duplicate_none_keeps_non_null():
    """同批重复里，后面的 None 不覆盖前面已有的非空值。"""
    engine = _engine()
    rows = [
        {"trade_date": DAY, "code": CODE, "net_inflow": 1.0, "dde": 2.0},
        {"trade_date": DAY, "code": CODE, "net_inflow": None, "dde": 3.0},
    ]
    with Session(engine) as session:
        assert upsert_fill(session, StockDde, rows) == 1
        session.commit()
    with Session(engine) as session:
        row = session.get(StockDde, (DAY, CODE))
        assert row is not None
        assert row.net_inflow == pytest.approx(1.0)
        assert row.dde == pytest.approx(3.0)


def test_upsert_merges_duplicate_primary_keys():
    engine = _engine()
    rows = [
        {"trade_date": DAY, "code": CODE, "net_inflow": 1.0, "dde": 2.0},
        {"trade_date": DAY, "code": CODE, "net_inflow": 3.0, "dde": 4.0},
    ]
    with Session(engine) as session:
        assert upsert(session, StockDde, rows) == 1
        session.commit()
    with Session(engine) as session:
        row = session.get(StockDde, (DAY, CODE))
        assert row is not None
        assert row.net_inflow == pytest.approx(3.0)
        assert row.dde == pytest.approx(4.0)


def test_upsert_many_merges_duplicate_primary_keys():
    """同一批 VALUES 里出现同主键会让 SQLite ON CONFLICT 直接报错，必须先合并。"""
    engine = _engine()
    rows = [
        {"trade_date": DAY, "code": CODE, "net_inflow": 1.0, "dde": 2.0},
        {"trade_date": DAY, "code": CODE, "net_inflow": 5.0, "dde": 6.0},
    ]
    with Session(engine) as session:
        assert upsert_many(session, StockDde, rows) == 1
        session.commit()
    with Session(engine) as session:
        row = session.get(StockDde, (DAY, CODE))
        assert row is not None
        assert row.net_inflow == pytest.approx(5.0)
        assert row.dde == pytest.approx(6.0)


def test_upsert_many_all_primary_key_table_uses_do_nothing():
    """整张表只有主键列（stock_concept）时，冲突应忽略而不是生成空 SET 报错。"""
    engine = _engine()
    rows = [
        {"trade_date": DAY, "code": CODE, "concept": "芯片"},
        {"trade_date": DAY, "code": CODE, "concept": "芯片"},
        {"trade_date": DAY, "code": CODE, "concept": "半导体"},
    ]
    with Session(engine) as session:
        assert upsert_many(session, StockConcept, rows) == 2
        session.commit()
        # 再写一次已存在的组合：忽略冲突，不报错
        assert (
            upsert_many(
                session,
                StockConcept,
                [{"trade_date": DAY, "code": CODE, "concept": "芯片"}],
            )
            == 1
        )
        session.commit()
    with Session(engine) as session:
        count = session.query(StockConcept).count()
        assert count == 2


def test_upsert_many_fill_merges_duplicate_primary_keys():
    """fill 版合并规则：非空覆盖空，空不覆盖非空；已有行也保持非空不被刷掉。"""
    engine = _engine()
    with Session(engine) as session:
        session.add(StockDde(trade_date=DAY, code=CODE, net_inflow=9.0, dde=9.0))
        session.commit()
    rows = [
        {"trade_date": DAY, "code": CODE, "net_inflow": None, "dde": 7.0},
        {"trade_date": DAY, "code": CODE, "net_inflow": None, "dde": None},
    ]
    with Session(engine) as session:
        assert upsert_many_fill(session, StockDde, rows) == 1
        session.commit()
    with Session(engine) as session:
        row = session.get(StockDde, (DAY, CODE))
        assert row is not None
        assert row.net_inflow == pytest.approx(9.0)
        assert row.dde == pytest.approx(7.0)
