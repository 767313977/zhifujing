"""回补龙虎榜「买卖前五席位」（东财个股龙虎榜详情，akshare）。

席位明细是**逐股逐日**取的：一只票买 / 卖各 1 次请求，源限速默认 1 次/秒。
所以它不在 15:05 主链里 —— 每天由 `run_late`（17:30 / 19:30）采当天，历史用这个
脚本补。按一天 60~100 只票估算，一天约 2~4 分钟；默认补最近 10 个交易日。

前置条件：目标日期的 `lhb`（龙虎榜汇总）必须已在库里 —— 席位是它的下钻，脚本
不负责补龙虎榜本身。

用法::

    python scripts/backfill_lhb_seats.py --days 10          # 最近 10 个交易日
    python scripts/backfill_lhb_seats.py --date 2026-12-05  # 只补一天
    python scripts/backfill_lhb_seats.py --from 2026-11-20 --to 2026-12-05
    python scripts/backfill_lhb_seats.py --days 5 --force   # 已有也重抓（口径升级时）

可中断重跑：默认只补「买入 / 卖出两组还没采全」的票，已经采完的直接跳过。
"""

import argparse
import logging
import sys
from datetime import date
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.config import get_settings  # noqa: E402 - 依赖上面改 sys.path
from app.db import init_db  # noqa: E402
from app.jobs.collect_daily import DailyCollector, collect_guard  # noqa: E402
from app.timeutil import today_cn  # noqa: E402

logger = logging.getLogger("backfill_lhb_seats")


def _parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"日期要写 YYYY-MM-DD，收到 {value}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="回补龙虎榜买卖前五席位")
    parser.add_argument("--date", type=_parse_date, help="只补某一天（优先级最高）")
    parser.add_argument("--from", dest="start", type=_parse_date, help="起始日期（含）")
    parser.add_argument("--to", dest="end", type=_parse_date, help="结束日期（含），缺省=今天")
    parser.add_argument(
        "--days",
        type=int,
        default=10,
        help="没给 --from / --date 时，补最近几个交易日（默认 10）",
    )
    parser.add_argument("--force", action="store_true", help="已采过的票也重抓")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    init_db(allow_migrate=False)

    collector = DailyCollector(get_settings())
    end = args.end or today_cn()

    if args.date:
        days = [args.date]
    elif args.start:
        days = collector._trade_dates(args.start, end)  # noqa: SLF001 - 脚本内部使用
    else:
        start = end  # 用日历反推最近 N 个交易日
        calendar_days = max(args.days * 3, 20)
        candidates = collector._trade_dates(  # noqa: SLF001
            date.fromordinal(start.toordinal() - calendar_days), end
        )
        days = candidates[-args.days :]

    if not days:
        print("区间内没有交易日，什么也没做")
        return 0

    total = 0
    print(f"准备补 {len(days)} 个交易日：{days[0]} ~ {days[-1]}（force={args.force}）")
    with collect_guard("席位回补"):
        for day in reversed(days):  # 最近的先补，先让页面上的日期可用
            try:
                written = collector.collect_lhb_seats(day, force=args.force)
            except Exception as exc:  # noqa: BLE001 - 单日失败继续补更早的
                print(f"  {day}: 失败 {type(exc).__name__}: {exc}")
                continue
            total += written
            print(f"  {day}: 写入 {written} 行")
    print(f"完成，共写入 {total} 行")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
