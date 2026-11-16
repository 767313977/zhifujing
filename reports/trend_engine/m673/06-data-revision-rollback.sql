-- M6.7.3 B6 提案：data_revision 回滚 DDL（仅用于 disposable / 隔离库）
-- 回滚只删除 revision 基础设施，不触碰业务数据。
-- 回滚后读取方必须 fail closed（no-cache），不得回退到时间戳/MAX(date)。

DROP TRIGGER IF EXISTS trg_stock_daily_ai;
DROP TRIGGER IF EXISTS trg_stock_daily_au;
DROP TRIGGER IF EXISTS trg_stock_daily_ad;
DROP TRIGGER IF EXISTS trg_stock_basic_ai;
DROP TRIGGER IF EXISTS trg_stock_basic_au;
DROP TRIGGER IF EXISTS trg_stock_basic_ad;
DROP TRIGGER IF EXISTS trg_stock_universe_ai;
DROP TRIGGER IF EXISTS trg_stock_universe_au;
DROP TRIGGER IF EXISTS trg_stock_universe_ad;
DROP TRIGGER IF EXISTS trg_trade_calendar_ai;
DROP TRIGGER IF EXISTS trg_trade_calendar_au;
DROP TRIGGER IF EXISTS trg_trade_calendar_ad;
DROP TRIGGER IF EXISTS trg_rps_daily_ai;
DROP TRIGGER IF EXISTS trg_rps_daily_au;
DROP TRIGGER IF EXISTS trg_rps_daily_ad;
DROP TRIGGER IF EXISTS trg_sector_daily_ai;
DROP TRIGGER IF EXISTS trg_sector_daily_au;
DROP TRIGGER IF EXISTS trg_sector_daily_ad;
DROP TRIGGER IF EXISTS trg_sector_member_ai;
DROP TRIGGER IF EXISTS trg_sector_member_au;
DROP TRIGGER IF EXISTS trg_sector_member_ad;
DROP TRIGGER IF EXISTS trg_sector_member_backfill_ai;
DROP TRIGGER IF EXISTS trg_sector_member_backfill_au;
DROP TRIGGER IF EXISTS trg_sector_member_backfill_ad;

DROP TABLE IF EXISTS data_revision;
DROP TABLE IF EXISTS data_revision_meta;

-- 备份要求：回滚前先备份整个 SQLite 文件（含 -wal/-shm），
-- 恢复后必须重新计算 revision 基线（或继续 no-cache），避免 ABA。
