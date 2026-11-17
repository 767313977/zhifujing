-- M6.7.6 B2：Scheduler durable job context schema 提案
-- 状态：仅提案。禁止在任何现有研究库 / M6.4 staging / fupan.db 执行。
-- 目标：disposable SQLite（B3 的 job_store.py 在 tmp_path 中创建）。
-- 时间：所有 TEXT 时间戳为 UTC ISO8601（含 +00:00），target_trading_date 为业务日期。

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS job_schema_meta (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

-- schema_version = 1
INSERT OR IGNORE INTO job_schema_meta(key, value, updated_at) VALUES
    ('schema_version', '1', strftime('%Y-%m-%dT%H:%M:%f+00:00', 'now')),
    ('producer', 'trend_engine.job_store', strftime('%Y-%m-%dT%H:%M:%f+00:00', 'now'));

CREATE TABLE IF NOT EXISTS jobs (
    job_id                TEXT PRIMARY KEY,
    idempotency_key       TEXT NOT NULL,
    payload_hash          TEXT NOT NULL,
    job_type              TEXT NOT NULL,
    target_trading_date   TEXT NOT NULL,
    requested_as_of       TEXT,
    original_context_json TEXT NOT NULL,
    data_revision         TEXT,
    calendar_version      TEXT NOT NULL,
    query_mode            TEXT NOT NULL,
    state                 TEXT NOT NULL,
    attempt_number        INTEGER NOT NULL DEFAULT 0,
    max_attempts          INTEGER NOT NULL DEFAULT 3,
    retry_after           TEXT,
    created_at            TEXT NOT NULL,
    scheduled_at          TEXT,
    started_at            TEXT,
    finished_at           TEXT,
    last_error_class      TEXT,
    last_error_code       TEXT,
    diagnostic_id         TEXT,
    result_artifact_id    TEXT,
    lease_owner           TEXT,
    lease_expires_at      TEXT,
    heartbeat_at          TEXT,
    cancel_requested_at   TEXT,
    schema_version        INTEGER NOT NULL DEFAULT 1,
    CONSTRAINT jobs_state_ck CHECK (state IN (
        'CREATED','SCHEDULED','RUNNING','RETRY_WAIT',
        'SUCCEEDED','FAILED_FINAL','CANCELLED','EXPIRED'
    )),
    CONSTRAINT jobs_attempt_ck CHECK (attempt_number >= 0 AND max_attempts >= 1),
    CONSTRAINT jobs_schema_ck CHECK (schema_version = 1)
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_jobs_idempotency_key
    ON jobs(idempotency_key);
CREATE INDEX IF NOT EXISTS ix_jobs_state_retry
    ON jobs(state, retry_after);
CREATE INDEX IF NOT EXISTS ix_jobs_lease
    ON jobs(state, lease_expires_at);
CREATE INDEX IF NOT EXISTS ix_jobs_type_date
    ON jobs(job_type, target_trading_date);

CREATE TABLE IF NOT EXISTS job_attempts (
    job_id          TEXT NOT NULL,
    attempt_number  INTEGER NOT NULL,
    state           TEXT NOT NULL,
    started_at      TEXT NOT NULL,
    finished_at     TEXT,
    lease_owner     TEXT NOT NULL,
    observed_at     TEXT,
    data_revision   TEXT,
    calendar_version TEXT NOT NULL,
    input_hash      TEXT NOT NULL,
    error_class     TEXT,
    error_code      TEXT,
    diagnostic_id   TEXT,
    PRIMARY KEY (job_id, attempt_number),
    FOREIGN KEY (job_id) REFERENCES jobs(job_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS job_transitions (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id         TEXT NOT NULL,
    from_state     TEXT NOT NULL,
    to_state       TEXT NOT NULL,
    attempt_number INTEGER NOT NULL,
    at             TEXT NOT NULL,
    actor          TEXT NOT NULL,
    reason         TEXT,
    diagnostic_id  TEXT,
    FOREIGN KEY (job_id) REFERENCES jobs(job_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_job_transitions_job
    ON job_transitions(job_id, id);

-- 说明：
-- 1. 终态保护由应用层条件更新实现（WHERE state NOT IN 终态）；
--    未加 trigger，避免与实现层重复且难以在旧 SQLite 上维护。
-- 2. 不使用 AUTOINCREMENT 于 jobs，job_id 为 UUID4。
-- 3. 不建 view / trigger；不做 ATTACH；不引用任何现有数据库。
