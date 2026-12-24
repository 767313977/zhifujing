"""ERP 的 PE 列名解析（2026-12-24 线上故障回归）。

iFinD EDB 把「滚动市盈率(TTM):沪深300（单位：倍）」改名成
「市盈率:沪深300指数（单位：倍）」，旧实现按「滚动市盈率」前缀匹配会整列取空，
ERP 报「30 个交易日无可用 PE/国债数据」。这里钉住新旧两种列名都能取到值。
"""

from app.jobs.collect_erp import _pe_cell


def test_new_ename_column_is_recognized():
    row = {"日期": "2026-12-24", "市盈率:沪深300指数（单位：倍）": "13.6856"}
    assert _pe_cell(row) == 13.6856


def test_old_ttm_column_still_works():
    row = {"日期": "2026-11-12", "滚动市盈率(TTM):沪深300（单位：倍）": "13.9"}
    assert _pe_cell(row) == 13.9


def test_ttm_preferred_when_both_present():
    row = {
        "市盈率:沪深300指数（单位：倍）": "13.6",
        "滚动市盈率(TTM):沪深300（单位：倍）": "13.2",
    }
    assert _pe_cell(row) == 13.2


def test_missing_pe_column_returns_none():
    assert _pe_cell({"日期": "2026-12-24", "市净率:沪深300指数（单位：倍）": "1.2"}) is None
