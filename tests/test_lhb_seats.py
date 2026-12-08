"""龙虎榜席位明细（2026-12-08）：采集、分组接口与席位反查。

钉住三件事：
1. 同一只票同日多条上榜原因只采一次（按 code 去重），买卖两侧各写 5 行；
2. 买入 / 卖出两组都采过的票，下一趟不再发请求（默认只补缺）；
3. 接口把「还没采到」与「没有席位」分开：没数据时 `available=false`，不画成 0。
"""

from contextlib import contextmanager
from datetime import date
from typing import ClassVar

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.api.limit import lhb_seat_history, lhb_seats
from app.jobs import collect_daily
from app.jobs.collect_daily import DailyCollector
from app.models import Base, Lhb, LhbSeat

DAY = date(2026, 12, 4)
PREV = date(2026, 12, 3)


def _engine():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return engine


def _patch_scope(monkeypatch, engine) -> None:
    @contextmanager
    def scope():
        with Session(engine) as session:
            yield session
            session.commit()

    monkeypatch.setattr(collect_daily, "session_scope", scope)


def _collector(ak) -> DailyCollector:
    collector = DailyCollector.__new__(DailyCollector)
    collector.settings = None
    collector._step_note = None
    collector._step_status = None
    collector.ak = ak
    return collector


def _records(side: str) -> list[dict]:
    """东财「个股龙虎榜详情」的 5 行（字段名与 akshare 返回一致）。"""
    prefix = "买入" if side == "buy" else "卖出"
    return [
        {
            "序号": rank,
            "交易营业部名称": f"{prefix}营业部{rank}",
            "买入金额": 1000.0 * rank if side == "buy" else None,
            "买入金额-占总成交比例": 0.01 * rank if side == "buy" else None,
            "卖出金额": 1000.0 * rank if side == "sell" else None,
            "卖出金额-占总成交比例": 0.02 * rank if side == "sell" else None,
            "净额": 1000.0 * rank if side == "buy" else -1000.0 * rank,
            "类型": "日涨幅偏离值达7%的证券",
        }
        for rank in range(1, 6)
    ]


class _FakeAk:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def lhb_seat_detail(self, _day: date, code: str, side: str) -> list[dict]:
        self.calls.append((code, side))
        return _records(side)


def _add_lhb(engine, *, code: str = "600000", name: str = "浦发银行") -> None:
    with Session(engine) as session:
        # 同一只票两条上榜原因：席位只该采一次
        session.add(Lhb(trade_date=DAY, code=code, reason="r1", name=name))
        session.add(Lhb(trade_date=DAY, code=code, reason="r2", name=name))
        session.commit()


def test_collect_seats_writes_both_sides_once_per_code(monkeypatch):
    engine = _engine()
    _patch_scope(monkeypatch, engine)
    _add_lhb(engine)
    ak = _FakeAk()

    written = _collector(ak).collect_lhb_seats(DAY)

    assert written == 10
    assert ak.calls == [("600000", "buy"), ("600000", "sell")]
    with Session(engine) as session:
        sides = session.execute(
            select(LhbSeat.side, func.count()).group_by(LhbSeat.side)
        ).all()
        ranks = session.scalars(
            select(LhbSeat.rank).where(LhbSeat.side == "buy").order_by(LhbSeat.rank)
        ).all()
    assert dict(sides) == {"buy": 5, "sell": 5}
    assert ranks == [1, 2, 3, 4, 5]


def test_collect_seats_skips_codes_already_complete(monkeypatch):
    """买入 / 卖出两组都有 → 不再发请求（晚间两趟不会重复花请求）。"""
    engine = _engine()
    _patch_scope(monkeypatch, engine)
    _add_lhb(engine)
    with Session(engine) as session:
        for side in ("buy", "sell"):
            for rank in range(1, 6):
                session.add(
                    LhbSeat(
                        trade_date=DAY,
                        code="600000",
                        side=side,
                        rank=rank,
                        name="浦发银行",
                        seat_name=f"{side}-{rank}",
                    )
                )
        session.commit()

    class _NoCallAk:
        calls: ClassVar[list] = []

        def lhb_seat_detail(self, *_args):
            self.calls.append(1)
            raise AssertionError("已经采全的票不该再请求")

    ak = _NoCallAk()
    written = _collector(ak).collect_lhb_seats(DAY)

    assert written == 0
    assert ak.calls == []


def test_collect_seats_without_lhb_marks_partial(monkeypatch):
    engine = _engine()
    _patch_scope(monkeypatch, engine)
    collector = _collector(_FakeAk())

    row = collector._step(DAY, "lhb_seats", lambda: collector.collect_lhb_seats(DAY))

    assert row["status"] == "partial"
    assert "龙虎榜 0 行" in (row["message"] or "")


@pytest.fixture()
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def _add_seat(session: Session, *, side: str, rank: int, seat: str, net: float, day=DAY) -> None:
    session.add(
        LhbSeat(
            trade_date=day,
            code="600000",
            side=side,
            rank=rank,
            name="浦发银行",
            seat_name=seat,
            buy_amount=abs(net) if net > 0 else None,
            sell_amount=abs(net) if net < 0 else None,
            net_amount=net,
            buy_ratio=0.1 if net > 0 else None,
            sell_ratio=0.1 if net < 0 else None,
        )
    )


def test_seats_endpoint_groups_buy_and_sell(session):
    _add_seat(session, side="buy", rank=1, seat="甲营业部", net=1200)
    _add_seat(session, side="sell", rank=1, seat="乙营业部", net=-900)
    session.commit()

    out = lhb_seats(trade_date=DAY, code="600000", session=session)

    assert out.available is True
    assert out.name == "浦发银行"
    assert [item.seat_name for item in out.buy] == ["甲营业部"]
    assert [item.seat_name for item in out.sell] == ["乙营业部"]
    # 普通营业部按「游资」归类，未命中绰号表
    assert out.buy[0].seat_kind == "hot_money"
    assert out.buy[0].seat_nickname is None


def test_seats_endpoint_distinguishes_uncollected(session):
    """还没采到席位时 available=False，但股票名仍从 `lhb` 取得到。"""
    session.add(Lhb(trade_date=DAY, code="600000", reason="r1", name="浦发银行"))
    session.commit()

    out = lhb_seats(trade_date=DAY, code="600000", session=session)

    assert out.available is False
    assert out.name == "浦发银行"
    assert out.buy == [] and out.sell == []


def test_seat_history_dedupes_same_day_and_stock(session):
    # 同一只票同日同时出现在买入 / 卖出榜：只留一条，方向按净额
    _add_seat(session, side="buy", rank=1, seat="甲营业部", net=1200)
    _add_seat(session, side="sell", rank=1, seat="甲营业部", net=-1200)
    # 另一天、另一只票
    session.add(
        LhbSeat(
            trade_date=PREV,
            code="000001",
            side="buy",
            rank=2,
            name="平安银行",
            seat_name="甲营业部",
            net_amount=300,
        )
    )
    session.commit()

    out = lhb_seat_history(seat_name="甲营业部", days=250, session=session)

    assert [(item.trade_date, item.code) for item in out.items] == [
        (DAY, "600000"),
        (PREV, "000001"),
    ]
    assert out.items[0].side == "buy"
    assert out.seat_kind == "hot_money"
