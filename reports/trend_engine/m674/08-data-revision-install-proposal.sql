-- M6.7.4 B8：data_revision 安装提案（**未执行**；只允许 disposable / 经批准的隔离库）
-- 严禁在 b1_research.db / history.db / b2_final_snapshot.db / fupan.db 或任何 staging 执行。
--
-- 粒度：domain（逻辑数据集）→ 多张物理表；每张表的 INSERT/UPDATE/DELETE 推进同一 domain。
-- 事务边界：触发器与业务写入同一事务；rollback 不留下 revision 变化。
-- 并发：SQLite 写锁串行化；`revision = revision + 1` 单语句原子。
-- 空事务：没有 DML 就不会触发，revision 不递增。
-- 唯一性：同一事务内多次 DML 按行递增（不是按事务递增），用于缓存精确失效。

BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS data_revision (
    domain TEXT PRIMARY KEY,
    revision INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS data_revision_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

INSERT OR IGNORE INTO data_revision_meta(key, value)
VALUES ('db_uuid', lower(hex(randomblob(16))));

-- 只给真实存在的表建行/触发器
INSERT OR IGNORE INTO data_revision(domain, revision) SELECT 'stock_daily', 0
    WHERE EXISTS (SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_daily');
INSERT OR IGNORE INTO data_revision(domain, revision) SELECT 'stock_basic', 0
    WHERE EXISTS (SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_basic');
INSERT OR IGNORE INTO data_revision(domain, revision) SELECT 'stock_universe', 0
    WHERE EXISTS (SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_universe');
INSERT OR IGNORE INTO data_revision(domain, revision) SELECT 'trade_calendar', 0
    WHERE EXISTS (SELECT 1 FROM sqlite_master WHERE type='table' AND name='trade_calendar');
INSERT OR IGNORE INTO data_revision(domain, revision) SELECT 'rps', 0
    WHERE EXISTS (SELECT 1 FROM sqlite_master WHERE type='table' AND name='rps_daily');
INSERT OR IGNORE INTO data_revision(domain, revision) SELECT 'sector_daily', 0
    WHERE EXISTS (SELECT 1 FROM sqlite_master WHERE type='table' AND name='sector_daily');
INSERT OR IGNORE INTO data_revision(domain, revision) SELECT 'sector_member', 0
    WHERE EXISTS (SELECT 1 FROM sqlite_master WHERE type='table' AND name='sector_member');
INSERT OR IGNORE INTO data_revision(domain, revision) SELECT 'backfill_manifest', 0
    WHERE EXISTS (SELECT 1 FROM sqlite_master WHERE type='table' AND name='sector_member_backfill');

-- stock_daily → stock_daily
CREATE TRIGGER IF NOT EXISTS trg_stock_daily_ai AFTER INSERT ON stock_daily BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'stock_daily';
END;
CREATE TRIGGER IF NOT EXISTS trg_stock_daily_au AFTER UPDATE ON stock_daily BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'stock_daily';
END;
CREATE TRIGGER IF NOT EXISTS trg_stock_daily_ad AFTER DELETE ON stock_daily BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'stock_daily';
END;

-- stock_basic → stock_basic
CREATE TRIGGER IF NOT EXISTS trg_stock_basic_ai AFTER INSERT ON stock_basic BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'stock_basic';
END;
CREATE TRIGGER IF NOT EXISTS trg_stock_basic_au AFTER UPDATE ON stock_basic BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'stock_basic';
END;
CREATE TRIGGER IF NOT EXISTS trg_stock_basic_ad AFTER DELETE ON stock_basic BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'stock_basic';
END;

-- stock_universe → stock_universe
CREATE TRIGGER IF NOT EXISTS trg_stock_universe_ai AFTER INSERT ON stock_universe BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'stock_universe';
END;
CREATE TRIGGER IF NOT EXISTS trg_stock_universe_au AFTER UPDATE ON stock_universe BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'stock_universe';
END;
CREATE TRIGGER IF NOT EXISTS trg_stock_universe_ad AFTER DELETE ON stock_universe BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'stock_universe';
END;

-- trade_calendar → trade_calendar
CREATE TRIGGER IF NOT EXISTS trg_trade_calendar_ai AFTER INSERT ON trade_calendar BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'trade_calendar';
END;
CREATE TRIGGER IF NOT EXISTS trg_trade_calendar_au AFTER UPDATE ON trade_calendar BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'trade_calendar';
END;
CREATE TRIGGER IF NOT EXISTS trg_trade_calendar_ad AFTER DELETE ON trade_calendar BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'trade_calendar';
END;

-- rps_daily → rps
CREATE TRIGGER IF NOT EXISTS trg_rps_daily_ai AFTER INSERT ON rps_daily BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'rps';
END;
CREATE TRIGGER IF NOT EXISTS trg_rps_daily_au AFTER UPDATE ON rps_daily BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'rps';
END;
CREATE TRIGGER IF NOT EXISTS trg_rps_daily_ad AFTER DELETE ON rps_daily BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'rps';
END;

-- sector_daily → sector_daily
CREATE TRIGGER IF NOT EXISTS trg_sector_daily_ai AFTER INSERT ON sector_daily BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'sector_daily';
END;
CREATE TRIGGER IF NOT EXISTS trg_sector_daily_au AFTER UPDATE ON sector_daily BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'sector_daily';
END;
CREATE TRIGGER IF NOT EXISTS trg_sector_daily_ad AFTER DELETE ON sector_daily BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'sector_daily';
END;

-- sector_member → sector_member
CREATE TRIGGER IF NOT EXISTS trg_sector_member_ai AFTER INSERT ON sector_member BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'sector_member';
END;
CREATE TRIGGER IF NOT EXISTS trg_sector_member_au AFTER UPDATE ON sector_member BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'sector_member';
END;
CREATE TRIGGER IF NOT EXISTS trg_sector_member_ad AFTER DELETE ON sector_member BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'sector_member';
END;

-- sector_member_backfill → backfill_manifest
CREATE TRIGGER IF NOT EXISTS trg_sector_member_backfill_ai AFTER INSERT ON sector_member_backfill BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'backfill_manifest';
END;
CREATE TRIGGER IF NOT EXISTS trg_sector_member_backfill_au AFTER UPDATE ON sector_member_backfill BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'backfill_manifest';
END;
CREATE TRIGGER IF NOT EXISTS trg_sector_member_backfill_ad AFTER DELETE ON sector_member_backfill BEGIN
    UPDATE data_revision SET revision = revision + 1 WHERE domain = 'backfill_manifest';
END;

COMMIT;

-- 安装后验证（必须全部满足）：
-- 1) SELECT count(*) FROM data_revision_meta WHERE key='db_uuid' → 1
-- 2) SELECT count(*) FROM data_revision → 与存在的 domain 数一致
-- 3) SELECT count(*) FROM sqlite_master WHERE type='trigger' AND name LIKE 'trg_%' → 存在表数 × 3
-- 4) 任一业务表插入并回滚 → 对应 revision 不变
