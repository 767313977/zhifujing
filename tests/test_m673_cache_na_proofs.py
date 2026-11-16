"""M6.7.3 B3：42 条缓存复审与 N/A 证据。"""

from __future__ import annotations

import ast
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/trend_engine/m673/03-cache-42-sites-re-audit.csv"

WIRED_MODULES = {
    "backend/app/api/patterns.py",
    "backend/app/api/pools.py",
    "backend/app/api/stock.py",
    "backend/app/services/research_screen.py",
    "backend/app/services/stock_phase.py",
}

NA_MODULES = {
    "backend/app/api/admin.py",
    "backend/app/api/anomaly_map.py",
    "backend/app/api/auction.py",
    "backend/app/api/etf.py",
    "backend/app/api/market.py",
    "backend/app/jobs/collect_etf_bar.py",
    "backend/app/services/etf_flow.py",
    "backend/app/services/etf_track.py",
    "backend/app/services/trade_journal.py",
    "backend/app/egress_policy.py",
    "backend/app/config.py",
}


def test_reaudit_covers_all_sites() -> None:
    rows = list(csv.DictReader(REPORT.open(encoding="utf-8")))
    assert len(rows) == 42
    statuses = {row["final_disposition"] for row in rows}
    assert statuses <= {
        "WIRED_IDENTITY",
        "PARTIAL_WIRED",
        "NOT_APPLICABLE",
        "CONST_NOT_CACHE",
    }
    for row in rows:
        assert row["exists_now"] in {"yes", "no"}
        assert row["is_real_cache"] in {"yes", "no"}
        assert row["evidence"]


def test_constants_are_not_caches() -> None:
    from app.api import anomaly_map, etf, patterns, pools, stock
    from app.services import financials

    constants = {
        "anomaly_start_max": anomaly_map._START_CACHE_MAX,
        "anomaly_map_max": anomaly_map._MAP_CACHE_MAX,
        "etf_track_max": etf._TRACK_CACHE_MAX,
        "patterns_track_max": patterns._TRACK_CACHE_MAX,
        "pools_track_max": pools._TRACK_CACHE_MAX,
        "news_cache_max": stock.NEWS_CACHE_MAX,
        "trap_cache_max": stock.TRAP_CACHE_MAX,
        "financials_cache_days": financials.CACHE_DAYS,
    }
    for name, value in constants.items():
        assert isinstance(value, (int, float)), f"{name} 被误判为缓存"


def test_na_modules_do_not_import_trend_price_contracts() -> None:
    forbidden = {"Bars", "build_return_chain_bars", "build_bars", "PriceSeriesMetadata"}
    for relative in sorted(NA_MODULES):
        tree = ast.parse((ROOT / relative).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if module == "app.services.patterns":
                    names = {alias.name for alias in node.names}
                    assert not (names & forbidden), f"{relative} 不应依赖价格序列对象"
                assert module != "app.services.trend_engine.price_series", f"{relative} 不应依赖价格域"


def test_wired_modules_carry_identity_tokens() -> None:
    for relative in sorted(WIRED_MODULES):
        source = (ROOT / relative).read_text(encoding="utf-8")
        assert "synthetic_key_parts" in source or "_trap_key" in source, f"{relative} 未接身份"


def test_trap_cache_key_isolated_by_code_and_identity(monkeypatch) -> None:
    from app.api import stock

    first = stock._trap_key("300001")
    second = stock._trap_key("300002")
    assert first != second
    assert "SYNTHETIC_RETURN_CHAIN" in first
    monkeypatch.setattr(stock, "_TRAP_IDENTITY", ("trap", "OTHER", "trap-2", "pit-2"))
    assert stock._trap_key("300001") != first


def test_news_cache_stays_external_only() -> None:
    from app.api import stock

    source = Path(stock.__file__).read_text(encoding="utf-8")
    assert "_news_cache" in source
    assert "StockNewsOut" in source
    # 新闻不是价格序列，不参与价格域缓存
    assert "price_domain" not in source.split("_news_cache")[0][-400:]
