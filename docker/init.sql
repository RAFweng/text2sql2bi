-- =====================================================================
-- PostgreSQL 初始化脚本（首次建卷时执行一次）
-- =====================================================================

-- 1) 业务数据源只读账号
CREATE USER bi_reader WITH PASSWORD 'bi_reader_password';

-- 允许只读账号连接业务库 text2sql2bi（切到哪个业务库，就补哪个库的授权）
GRANT CONNECT ON DATABASE text2sql2bi TO bi_reader;
GRANT USAGE ON SCHEMA public TO bi_reader;

-- 业务表的 SELECT 权限，按需对具体业务库执行：
-- GRANT SELECT ON ALL TABLES IN SCHEMA public TO bi_reader;

-- 2) meta 库：存我们这个项目自身的数据（历史 / 看板）
CREATE DATABASE text2sql2bi_meta;

\c text2sql2bi_meta

-- 查询历史（按 datasource_id 区分，切库后互不干扰）
CREATE TABLE IF NOT EXISTS bi_query_history (
    id           SERIAL PRIMARY KEY,
    datasource_id TEXT NOT NULL,
    question     TEXT NOT NULL,
    sql          TEXT NOT NULL,
    duration_ms  INTEGER NOT NULL,
    chart_type   TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 看板（按 datasource_id 区分）
CREATE TABLE IF NOT EXISTS bi_dashboard (
    id            UUID PRIMARY KEY,
    datasource_id TEXT NOT NULL,
    name          TEXT NOT NULL,
    description   TEXT NOT NULL DEFAULT '',
    definition    JSONB NOT NULL DEFAULT '{}',
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 语义层（按 datasource_id 区分）：字段/表/业务规则说明
CREATE TABLE IF NOT EXISTS bi_semantic (
    id            BIGSERIAL PRIMARY KEY,
    datasource_id TEXT      NOT NULL,
    kind          TEXT      NOT NULL,
    table_name    TEXT,
    column_name   TEXT,
    name          TEXT      NOT NULL,
    content       TEXT      NOT NULL,
    aliases       TEXT[]    NOT NULL DEFAULT '{}',
    enabled       BOOLEAN   NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_semantic_datasource ON bi_semantic (datasource_id);
CREATE INDEX IF NOT EXISTS idx_semantic_ds_kind   ON bi_semantic (datasource_id, kind);

-- 指标层（按 datasource_id 区分）：业务指标口径
CREATE TABLE IF NOT EXISTS bi_metric (
    id            BIGSERIAL PRIMARY KEY,
    datasource_id TEXT      NOT NULL,
    name          TEXT      NOT NULL,
    description   TEXT      NOT NULL,
    formula_nl    TEXT      NOT NULL,
    formula_sql   TEXT,
    aggregation   TEXT,
    dimensions    TEXT[]    NOT NULL DEFAULT '{}',
    unit          TEXT,
    aliases       TEXT[]    NOT NULL DEFAULT '{}',
    enabled       BOOLEAN   NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_metric_datasource ON bi_metric (datasource_id);
