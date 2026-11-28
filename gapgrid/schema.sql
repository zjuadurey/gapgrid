-- gapgrid SQLite schema (v1)

CREATE TABLE IF NOT EXISTS papers (
    id            TEXT PRIMARY KEY,      -- DBLP key, e.g. conf/icse/Smith23
    title         TEXT NOT NULL,
    authors       TEXT NOT NULL,         -- JSON list
    venue_id      TEXT NOT NULL,         -- profile venue id, e.g. ICSE
    year          INTEGER NOT NULL,
    doi           TEXT,
    url           TEXT,
    pages         TEXT,
    num_pages     INTEGER,
    is_full_paper INTEGER NOT NULL DEFAULT 1,
    abstract      TEXT,
    abstract_source TEXT,                -- openalex | semantic_scholar | manual
    raw           TEXT,                  -- JSON of the DBLP hit
    collected_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_papers_venue_year ON papers(venue_id, year);
CREATE INDEX IF NOT EXISTS idx_papers_doi ON papers(doi);

-- 每篇论文每个 tier 一张卡片；schema_version 变化后可选择性重抽
CREATE TABLE IF NOT EXISTS cards (
    paper_id       TEXT NOT NULL REFERENCES papers(id),
    tier           TEXT NOT NULL,        -- full | light
    schema_version INTEGER NOT NULL,
    data           TEXT NOT NULL,        -- JSON card
    extractor      TEXT,                 -- e.g. claude-code
    created_at     TEXT NOT NULL,
    PRIMARY KEY (paper_id, tier)
);

-- 抓取日志，用于 sanity check 和增量更新
CREATE TABLE IF NOT EXISTS collect_log (
    venue_id   TEXT NOT NULL,
    year       INTEGER NOT NULL,
    source     TEXT NOT NULL,            -- 描述用的 source 字符串
    n_hits     INTEGER NOT NULL,
    n_kept     INTEGER NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (venue_id, year)
);

-- ===== 分析层（里程碑 3 起使用）=====

-- 一次“领域分析”= 一段领域描述 + 一套可编辑的两层行列分类
CREATE TABLE IF NOT EXISTS analyses (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    description TEXT NOT NULL,           -- 用户输入的领域描述
    profile     TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

-- 行（problem）和列（technique）都是两层树
CREATE TABLE IF NOT EXISTS taxonomy_nodes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id INTEGER NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
    axis        TEXT NOT NULL CHECK (axis IN ('problem', 'technique')),
    parent_id   INTEGER REFERENCES taxonomy_nodes(id) ON DELETE CASCADE,
    label       TEXT NOT NULL,
    description TEXT,
    sort_order  INTEGER NOT NULL DEFAULT 0
);

-- 论文与格子：多对多
CREATE TABLE IF NOT EXISTS assignments (
    analysis_id INTEGER NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
    paper_id    TEXT NOT NULL REFERENCES papers(id),
    node_id     INTEGER NOT NULL REFERENCES taxonomy_nodes(id) ON DELETE CASCADE,
    confidence  REAL,
    source      TEXT NOT NULL DEFAULT 'llm',   -- llm | user
    PRIMARY KEY (analysis_id, paper_id, node_id)
);

-- 空格子（或稀疏格子）的判断
CREATE TABLE IF NOT EXISTS cell_judgments (
    analysis_id     INTEGER NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
    problem_node    INTEGER NOT NULL REFERENCES taxonomy_nodes(id) ON DELETE CASCADE,
    technique_node  INTEGER NOT NULL REFERENCES taxonomy_nodes(id) ON DELETE CASCADE,
    dimension_value TEXT NOT NULL DEFAULT '*',  -- 如 quantum；'*' 表示不分层
    verdict         TEXT NOT NULL CHECK (verdict IN ('meaningless', 'superseded', 'gap', 'unsure')),
    rationale       TEXT NOT NULL,
    evidence        TEXT,                -- JSON：查重用的检索词、最接近的论文 id 及差异
    confirmed       INTEGER NOT NULL DEFAULT 0,  -- 用户是否确认
    updated_at      TEXT NOT NULL,
    PRIMARY KEY (analysis_id, problem_node, technique_node, dimension_value)
);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
