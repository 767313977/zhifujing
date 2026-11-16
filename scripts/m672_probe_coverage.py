"""M6.7.2 B8：概念/板块数据覆盖只读探针。

只读打开 `backend/data/b1_research.db`（SQLite `mode=ro`），不做任何写入。
用法：

    python scripts/m672_probe_coverage.py
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "backend/data/b1_research.db"


def main() -> int:
    connection = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    try:
        tables = [
            row[0]
            for row in connection.execute(
                "select name from sqlite_master where type='table' "
                "and (name like '%concept%' or name like '%sector%') order by name"
            )
        ]
        concept = connection.execute(
            "select min(trade_date), max(trade_date), count(distinct trade_date), "
            "count(distinct concept) from stock_concept"
        ).fetchone()
        sectors = connection.execute(
            "select taxonomy, min(trade_date), max(trade_date), count(distinct trade_date) "
            "from sector_daily group by taxonomy order by taxonomy"
        ).fetchall()
        members = connection.execute(
            "select min(trade_date), max(trade_date), count(distinct trade_date), "
            "count(distinct sector_code) from sector_member"
        ).fetchone()
        null_concepts = connection.execute(
            "select count(*) from stock_concept where concept is null or concept = ''"
        ).fetchone()[0]
    finally:
        connection.close()

    payload = {
        "db": str(DB),
        "tables": tables,
        "stock_concept": {
            "earliest": concept[0],
            "latest": concept[1],
            "distinct_days": concept[2],
            "distinct_concepts": concept[3],
            "null_or_empty_rows": null_concepts,
        },
        "sector_daily": [
            {"taxonomy": row[0], "earliest": row[1], "latest": row[2], "distinct_days": row[3]}
            for row in sectors
        ],
        "sector_member": {
            "earliest": members[0],
            "latest": members[1],
            "distinct_days": members[2],
            "distinct_sectors": members[3],
        },
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
