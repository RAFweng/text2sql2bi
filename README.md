# 自然语言数据分析平台

用中文提问，直接拿到 SQL、图表和看板。

面向不写 SQL 的业务方：输入「各区域客户贡献的销售额是多少」，系统自动检索表结构、生成只读查询、校验执行，并把结果渲染成最合适的图表。所有查询可回溯、可复跑、可沉淀为看板。

## 核心能力

- **多数据源接入**：一个「库」= 一个数据源（PostgreSQL 的某个 database，或一个 SQLite 文件）。通过 `datasources.yaml` 配置数据源清单，改 `active` 一行即可切换，schema 检索 / SQL 方言 / 执行 / 历史看板 / 缓存 / 推荐问题全链路自动跟随。
- **Schema 检索增强**：按问题向量召回 top-6 张相关表而非注入全库 DDL，跨表 JOIN 也能正确生成。表结构以 CREATE TABLE DDL 形式入向量库（原生类型 + 主外键 + 列注释 + 示例值）。
- **五层 SQL 安全防线**：AST 白名单、单语句限制、强制 LIMIT、只读事务 + 语句超时、独立只读账号，模型幻觉打不穿数据库。
- **状态机 + 错误自愈**：LangGraph 编排，任一步失败自动携带异常信息回炉重生成，最多 3 次。
- **自动图表推荐**：把查询结果的字段与样例交给模型，由模型判断图表类型与字段角色，代码据此拼接 KPI / 折线 / 饼图 / 柱状 / 散点 / 堆叠柱状 / 表格的 ECharts 配置，失败回退启发式规则。
- **结果缓存**：相同数据源 + 相同问题 + 相同上下文命中 Redis 缓存，跳过整条生成链路（默认 10 分钟）。
- **看板与历史**：分析结果可存为看板，查询历史保留问题、SQL、耗时，支持一键重跑；历史与看板按数据源隔离，存于独立的 meta 库。

## 核心链路

![Agent 链路](./graph.png)

| 节点 | 职责 |
| --- | --- |
| `retrieve_schema` | 提问向量化后在 Qdrant 检索相关表结构，拼成上下文 |
| `generate_sql` | 结合表结构、最近 6 轮对话、上一次报错，生成单条只读 SQL（强制 JSON 输出，方言随数据源） |
| `validate_sql` | sqlglot 解析 AST，校验是否为纯查询，并强制外层 `LIMIT` |
| `execute_sql` | 经 DataSource 适配器执行（PG 只读事务 + 超时；SQLite 只读打开） |
| `visualize` | 模型根据字段类型与样例推荐图表类型，代码据此拼接完整 ECharts 配置 |

三条虚线回边即重试逻辑：`generate_sql` / `validate_sql` / `execute_sql` 任一失败都回到 `generate_sql`，超过重试上限才终止。

> 链路图由 `python -m app.services.text2sql` 自动生成（需先配好 `.env`，该脚本会顺带跑一次示例查询）。

## 快速开始

**前置**：Docker、Python 3.11+、Node 18+

```bash
# 1. 启动依赖：PostgreSQL / Redis / Qdrant
docker compose up -d

# 2. 后端
cd backend
cp .env.example .env          # 填入 LLM 与 Embedding 的 API Key
pip install -e .
python -m uvicorn app.main:app --reload
# 接口文档 http://127.0.0.1:8000/docs

# 3. 前端
cd ../frontend
npm install
npm run dev
# 打开 http://127.0.0.1:5173
```

**数据源切换**：编辑 `backend/datasources.yaml`，改 `active` 字段指向某个数据源，重启后端（或重跑一次 `/schema/sync`）即可。

**首次使用**：点页面右上角「同步数据源」，或调 `POST /api/v1/schema/sync`，把当前数据源的表结构写入向量库。之后才能提问。

> 只读账号需对业务表有 SELECT 权限。若数据卷是旧版本初始化的，补一次：
> `docker compose exec postgres psql -U bi -d text2sql2bi -c "GRANT SELECT ON ALL TABLES IN SCHEMA public TO bi_reader;"`

## 数据源配置

`backend/datasources.yaml` 定义所有可用的数据源，`active` 指定当前使用哪一个：

```yaml
active: bird_california_schools   # 改这一行 = 切换数据源

datasources:
  - id: text2sql2bi               # PostgreSQL：一个 database = 一个数据源
    engine: postgres
    dsn: postgresql://bi_reader:***@localhost:54320/text2sql2bi

  - id: bird_california_schools   # SQLite：一个文件 = 一个数据源
    engine: sqlite
    path: tmp/bird/.../california_schools.sqlite
```

- 前端「试试」的推荐问题作为资产放在 `app/assets/suggestions.json`（按数据源 id 分组），每次随机展示 4 个。
- 切库后：schema 检索、SQL 方言、执行、历史看板、缓存、推荐问题全部自动跟随当前数据源，互不串扰。

## 配置项

配置分两处：

- **`.env`**：应用自身配置（LLM / Embedding / Qdrant / Redis / meta 库），由 `pydantic-settings` 校验，缺项启动即报错。
- **`datasources.yaml`**：业务数据源清单（见上）。

| 变量 | 说明 |
| --- | --- |
| `POSTGRES_DSN` | meta 库（存历史/看板等应用自身数据），账号 `bi` |
| `LOG_LEVEL` | 日志级别（默认 `INFO`） |
| `LLM_MODEL` / `LLM_API_KEY` / `LLM_BASE_URL` | 生成 SQL 与图表的模型 |
| `EMBEDDING_MODEL` / `EMBEDDING_DIM` | 表结构向量化模型及其维度，需与 Qdrant 集合一致 |
| `QDRANT_URL` / `QDRANT_COLLECTION` | 向量库地址与集合名（schema 集合按数据源自动加后缀） |
| `SQL_MAX_ROWS` | 单次查询返回行数上限（默认 500） |
| `SQL_TIMEOUT_SECONDS` | 单条 SQL 执行超时（默认 15） |
| `SQL_MAX_RETRY` | 生成失败最大重试次数（默认 3） |
| `CACHE_TTL_SECONDS` | 查询结果缓存时长（默认 600） |
| `CHART_SAMPLE_ROWS` | 图表推荐时喂给模型的样例行数（默认 10） |

## 接口

统一前缀 `/api/v1`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/health` | 健康检查，探测 meta 数据库连通性 |
| GET | `/suggestions` | 获取当前数据源的推荐问题 |
| POST | `/schema/sync` | 采集当前数据源表结构并写入向量库 |
| POST | `/query` | 核心接口：提问 → SQL → 数据 → 图表 |
| GET | `/history` | 查询历史（支持 `limit`，按数据源隔离） |
| DELETE | `/history/{id}` | 删除单条历史 |
| GET | `/dashboards` | 看板列表（按数据源隔离） |
| POST | `/dashboards` | 保存看板 |
| DELETE | `/dashboards/{id}` | 删除看板 |

## 项目结构

```
text2sql2bi/
├── backend/
│   ├── datasources.yaml     # 数据源清单 + active 切换
│   └── app/
│       ├── api/routes/      # HTTP 路由层，只做参数校验与转发
│       ├── assets/          # 包内静态资产（推荐问题 suggestions.json）
│       ├── core/            # 配置、外部客户端、Prompt 模板、类型映射
│       ├── datasources/     # 数据源适配器（PG / SQLite），统一取表结构 / 执行 / 方言
│       ├── services/        # 业务核心：状态机、Schema 检索、SQL 校验、图表生成、缓存
│       ├── repositories/    # 应用数据存储（meta 连接池 + 历史/看板访问）
│       └── schemas/         # Pydantic 请求/响应模型
├── frontend/src/            # Vue 3 + TS 单页工作台（分析 / 看板 / 历史）
├── docker/init.sql          # 只读账号 + meta 库建表
├── docker-compose.yml       # PG / Redis / Qdrant
└── graph.png                # Agent 链路图
```

## 安全设计

用户 SQL 完全由模型生成，因此执行前经过多道关卡：

1. **AST 白名单**：仅放行 `SELECT` / `UNION` / `INTERSECT` / `EXCEPT`，递归禁止 `INSERT`、`UPDATE`、`DELETE`、`DROP`、`CREATE`、`ALTER`、`TRUNCATE`、`GRANT`，多语句直接拒绝。
2. **强制 LIMIT**：在合法查询外层包一层 `SELECT * FROM (...) LIMIT 500`，防止误查全表撑爆内存。
3. **只读事务**（PG）：执行前 `SET TRANSACTION READ ONLY`；SQLite 以只读模式打开文件。
4. **语句超时**（PG）：`SET LOCAL statement_timeout = 15000`，慢查询自动中断。
5. **账号隔离**（PG）：执行用只读账号 `bi_reader`，元数据与写入走 `bi` 账号，两者分库。

## 技术栈

后端 Python 3.11 / FastAPI / LangGraph / psycopg3 异步连接池 / sqlite3 / Qdrant / Redis
前端 Vue 3 + TypeScript / Vite / ECharts
基础设施 PostgreSQL 16 / Redis 7 / Qdrant，Docker Compose 编排
