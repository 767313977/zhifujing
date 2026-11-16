-- M6.7.3 B6 提案：data_revision 安装 DDL（仅用于 disposable / 隔离库）
-- 禁止在四个原始研究库或任何 staging 执行。
--
-- 粒度：domain（逻辑数据集）→ 多张物理表；每张表的 INSERT/UPDATE/DELETE 都推进同一 domain。
-- 事务边界：触发器与业务写入在同一事务内，rollback 不留下 revision 变化。
-- 并发：SQLite 写锁串行化；revision 更新是同一 statement 内的原子 +1。
-- 缺失：读取方必须 fail closed（no-cache），不得用时间戳或 MAX(trade_date) 代替。

CREATE TABLE IF NOT EXISTS data_revision (
    domain TEXT PRIMARY KEY,
    revision INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS data_revision_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

INSERT OR IGNORE INTO data_revision_meta(key, value) VALUES ('db_uuid', lower(hex(randomblob(16))));

INSERT OR IGNORE INTO data_revision(domain, revision)
SELECT 'stock_daily', 0 WHERE EXISTS (SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_daily');
INSERT OR IGNORE INTO data_revision(domain, revision)
SELECT 'stock_basic', 0 WHERE EXISTS (SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_basic');
INSERT OR IGNORE INTO data_revision(domain, revision)
SELECT 'stock_universe', 0 WHERE EXISTS (SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_universe');
INSERT OR IGNORE INTO data_revision(domain, revision)
SELECT 'trade_calendar', 0 WHERE EXISTS (SELECT 1 FROM sqlite_master WHERE type='table' AND name='trade_calendar');
INSERT OR IGNORE INTO data_revision(domain, revision)
SELECT 'rps', 0 WHERE EXISTS (SELECT 1 FROM sqlite_master WHERE type='table' AND name='rps_daily');
INSERT OR IGNORE INTO data_revision(domain, revision)
SELECT 'sector_daily', 0 WHERE EXISTS (SELECT 1 FROM sqlite_master WHERE type='table' AND name='sector_daily');
INSERT OR IGNORE INTO data_revision(domain, revision)
SELECT 'sector_member', 0 WHERE EXISTS (SELECT 1 FROM sqlite_master WHERE type='table' AND name='sector_member');
INSERT OR IGNORE INTO data_revision(domain, revision)
SELECT 'backfill_manifest', 0 WHERE EXISTS (SELECT 1 FROM sqlite_master WHERE type='table' AND name='sector_member_backfill');

-- 示例：stock_daily 的三类触发器（其余表同构，按 domain 替换表名/域名）
CREATE TRIGGER IF NOT EXISTS trg_stock_daily_ai AFTER INSERT ON stock_daily
BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'stock_daily';
END;
CREATE TRIGGER IF NOT EXISTS trg_stock_daily_au AFTER UPDATE ON stock_daily
BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'stock_daily';
END;
CREATE TRIGGER IF NOT EXISTS trg_stock_daily_ad AFTER DELETE ON stock_daily
BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'stock_daily';
END;
