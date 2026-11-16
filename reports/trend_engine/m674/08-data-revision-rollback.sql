-- M6.7.4 B8：data_revision 回滚提案（**未执行**；只允许 disposable / 经批准的隔离库）
-- 只删除 revision 基础设施，不触碰业务数据；回滚后读取方必须 fail closed（no-cache）。

BEGIN IMMEDIATE;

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

COMMIT;

-- 备份要求：回滚前先备份整个 SQLite 文件（含 -wal/-shm）。
-- 恢复后 revision 会从备份点继续；若备份早于回滚，必须重新安装并重建基线，
-- 不允许把旧 revision 与回滚后的数据混用。
