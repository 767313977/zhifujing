"""外部源健壮性回归（2026-12-24 全面体检）。

覆盖这次体检发现的几个「源端口径变了但采集器静默接受」的问题：
1. 开盘红成分股 `st` 上限收到 50（传 1000 返回 0 行 / 10 行短页）→ 必须按 50 翻页；
2. iFinD 选股结果 CSV 缺失、退回 100 行表格时（matched 可能 < 1000）也要细分前缀；
3. QVIX 上游停更：来源还能返回历史行、但最新日期落后最近交易日 → 必须报停更。
"""

from contextlib import contextmanager
from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.jobs import collect_qvix
from app.jobs.collect_universe import PREFIXES, crawl_prefixes
from app.models import Base, MarketSentiment, TradeCalendar, VolatilityDaily
from app.sources import kaipanhong


def _member_row(code: str) -> list:
    row = [None] * 11
    row[kaipanhong.MEMBER_CODE] = code
    row[kaipanhong.MEMBER_NAME] = code
    return row


def test_board_members_paginates_with_page_size_50():
    """默认页大小必须是 50（st=1000 会被开盘红拒掉），Index 按行偏移翻页。"""
    assert kaipanhong.MEMBER_PAGE_SIZE == 50
    pages = {
        "0": {"Count": 120, "list": [_member_row(f"60{i:04d}") for i in range(50)]},
        "50": {"Count": 120, "list": [_member_row(f"60{i:04d}") for i in range(50, 100)]},
        "100": {"Count": 120, "list": [_member_row(f"60{i:04d}") for i in range(100, 120)]},
    }
    indexes: list[str] = []

    def fake_post(trade_date, params, description):
        indexes.append(params["Index"])
        assert params["st"] == "50"
        return pages[params["Index"]]

    source = object.__new__(kaipanhong.KaipanhongSource)
    source._post = fake_post  # type: ignore[method-assign]

    members = kaipanhong.KaipanhongSource.board_members(
        source, "P1", date(2026, 12, 23)
    )

    assert len(members) == 120
    assert indexes == ["0", "50", "100"]


def test_board_members_rejects_empty_first_page():
    """首页 0 行且 Count=0（st 档位被拒）→ 抛错，不能静默当空名单。"""
    source = object.__new__(kaipanhong.KaipanhongSource)
    source._post = lambda *args, **kwargs: {"Count": 0, "list": []}  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="首页返回 0 行"):
        kaipanhong.KaipanhongSource.board_members(source, "P1", date(2026, 12, 24))


class _CsvMissingIfind:
    """前缀 600 模拟 CSV 缺失：matched=746、只拿回 100 行表格；细分后的子前缀正常。"""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def search_stocks_full(self, query: str):
        prefix = query.split(":", 1)[1]
        self.calls.append(prefix)
        if prefix == "600":
            codes = [f"600{i:03d}.SH" for i in range(100)]
            return 746, [{"证券代码": code} for code in codes]
        if prefix.startswith("600") and len(prefix) == 4:
            base = int(prefix) * 100
            codes = [f"{base + i:06d}.SH" for i in range(75)]
            return 75, [{"证券代码": code} for code in codes]
        return 0, []


def test_crawl_prefixes_splits_when_csv_missing():
    """matched=746 < 1000 但 CSV 缺失只拿到 100 行 → 仍要细分，而不是直接报错。"""
    client = _CsvMissingIfind()

    found, calls = crawl_prefixes(client, lambda prefix: f"q:{prefix}", "测试")

    assert len(found) == 750  # 10 个 4 位子前缀 × 75 只
    # 顶层 14 个前缀各 1 次 + 600 细分出的 10 个子前缀
    assert calls == len(PREFIXES) + 10
    assert "600" in client.calls
    assert "6000" in client.calls and "6009" in client.calls


def test_universe_crawl_retries_once_when_all_empty(monkeypatch):
    """选股接口整轮瞬时全空 → 先重试一次，不能直接当成池子拿不到。"""
    from app.jobs import collect_universe

    calls = {"n": 0}

    def fake_crawl(client, query_of, what):
        calls["n"] += 1
        if calls["n"] == 1:
            return {}, len(collect_universe.PREFIXES)
        return {"600000": {"证券代码": "600000.SH"}}, len(collect_universe.PREFIXES)

    monkeypatch.setattr(collect_universe, "crawl_prefixes", fake_crawl)
    monkeypatch.setattr(collect_universe.time, "sleep", lambda _seconds: None)
    collector = collect_universe.UniverseCollector.__new__(
        collect_universe.UniverseCollector
    )
    collector.ifind = None

    rows = collector._crawl()

    assert calls["n"] == 2
    assert len(rows) == 1


def _qvix_engine():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        for offset in range(0, 9):
            day = date(2026, 12, 16) + timedelta(days=offset)
            session.add(TradeCalendar(trade_date=day))
        session.add(MarketSentiment(trade_date=date(2026, 12, 24)))
        session.commit()
    return engine


def test_qvix_refresh_detects_stale_upstream(monkeypatch):
    """来源还能返回历史行、但最新日期停在 11-18 → 必须抛 QvixStaleError 且不写库。"""
    engine = _qvix_engine()

    @contextmanager
    def scope():
        with Session(engine) as session:
            yield session
            session.commit()

    monkeypatch.setattr(collect_qvix, "session_scope", scope)

    def fake_rows(_api: str, code: str, name: str) -> list[dict]:
        return [
            {
                "trade_date": date(2026, 11, 17) + timedelta(days=i),
                "code": code,
                "name": name,
                "close": 20.0 + i,
            }
            for i in range(2)
        ]

    monkeypatch.setattr(collect_qvix, "_rows", fake_rows)

    with pytest.raises(collect_qvix.QvixStaleError) as excinfo:
        collect_qvix.refresh()
    assert "2026-11-18" in str(excinfo.value)

    with Session(engine) as session:
        count = session.scalar(select(func.count()).select_from(VolatilityDaily))
    assert count == 0


def test_qvix_refresh_writes_when_fresh(monkeypatch):
    """来源最新日期跟上最近交易日时正常写库。"""
    engine = _qvix_engine()

    @contextmanager
    def scope():
        with Session(engine) as session:
            yield session
            session.commit()

    monkeypatch.setattr(collect_qvix, "session_scope", scope)

    def fake_rows(_api: str, code: str, name: str) -> list[dict]:
        return [
            {
                "trade_date": date(2026, 12, 23) + timedelta(days=i),
                "code": code,
                "name": name,
                "close": 20.0 + i,
            }
            for i in range(2)
        ]

    monkeypatch.setattr(collect_qvix, "_rows", fake_rows)

    written = collect_qvix.refresh()

    assert written == 4  # 两个品种 × 两行
    with Session(engine) as session:
        days = session.scalars(
            select(VolatilityDaily.trade_date).order_by(VolatilityDaily.trade_date)
        ).all()
    assert max(days) == date(2026, 12, 24)


def test_board_flow_prefers_stored_sector_members(monkeypatch):
    """板块资金流优先用 `sector_member` 已存名单，只对缺行的板块回退开盘红。"""
    from app.jobs import collect_board_flow
    from app.models import SectorDaily, SectorMember, StockDde

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    day = date(2026, 12, 24)
    prev = date(2026, 12, 23)
    with Session(engine) as session:
        session.add_all(
            [
                SectorDaily(trade_date=day, sector_code="B1", name="板块一"),
                SectorDaily(trade_date=day, sector_code="B2", name="板块二"),
                StockDde(trade_date=day, code="600000", net_inflow=10.0),
                StockDde(trade_date=day, code="600001", net_inflow=20.0),
                StockDde(trade_date=day, code="600002", net_inflow=5.0),
                SectorMember(trade_date=prev, sector_code="B1", code="600000", name="甲"),
                SectorMember(trade_date=prev, sector_code="B1", code="600001", name="乙"),
            ]
        )
        session.commit()

    @contextmanager
    def scope():
        with Session(engine) as session:
            yield session
            session.commit()

    calls: list[tuple[str, date]] = []

    class _StubSource:
        def __init__(self, settings):
            pass

        def board_members(self, code, trade_date, stats=None):
            calls.append((code, trade_date))
            return [{"code": "600002"}]

    monkeypatch.setattr(collect_board_flow, "session_scope", scope)
    monkeypatch.setattr(collect_board_flow, "MIN_COVERAGE", 2)
    monkeypatch.setattr(collect_board_flow, "previous_trade_day", lambda _day: prev)
    monkeypatch.setattr(collect_board_flow, "KaipanhongSource", _StubSource)

    result = collect_board_flow.aggregate(day)

    assert result["status"] == "ok"
    assert result["member_date"] == prev.isoformat()
    # B1 用已存名单（2 只），只有 B2 回退开盘红
    assert calls == [("B2", prev)]
    with Session(engine) as session:
        rows = {
            code: (net, count)
            for code, net, count in session.execute(
                select(
                    SectorDaily.sector_code,
                    SectorDaily.net_inflow,
                    SectorDaily.member_count,
                ).where(SectorDaily.trade_date == day)
            ).all()
        }
    assert rows["B1"] == (30.0, 2)
    assert rows["B2"] == (5.0, 1)
