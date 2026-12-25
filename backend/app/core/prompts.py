"""集中管理所有 LLM Prompt 模板。

约定：
- 每个 prompt 对应一个函数，接收动态变量，返回渲染后的完整字符串。
- 含大括号的静态片段（如 JSON 示例）抽成模块级常量，避免 f-string 转义。
- 新增 prompt 时遵循同样模式，便于统一 review、diff 与后续迁移到版本管理。
"""

# SQL 生成：JSON 输出示例（含大括号，作为常量避免 f-string 转义）
SQL_OUTPUT_EXAMPLE = (
    '能回答时输出 {"sql": "SELECT ..."}；'
    '不能回答时输出 {"error": "一句话说明缺少什么信息"}'
)


def sql_generation_prompt(
        schema_context: str,
        history: str,
        question: str,
        error_msg: str | None,
        dialect: str = "postgres",
        semantic_context: str = "",
        metric_context: str = "",
) -> str:
    """把用户问题转换成只读 SELECT SQL 的 prompt。

    明确告知数据库方言；只读约束；只用 Schema 里真实存在的表字段；
    业务规则与指标口径由语义层/指标层提供。
    语义层/指标层为空时不渲染对应 section，避免空 section 干扰模型。
    """
    history = history or "无"
    error_msg = error_msg or "无"
    semantic_context = (semantic_context or "").strip()
    metric_context = (metric_context or "").strip()

    sections = []
    if semantic_context:
        sections.append(f"## 语义层（字段 / 表 / 业务规则说明）\n{semantic_context}")
    if metric_context:
        sections.append(f"## 指标层（业务指标口径，如果相关优先采用）\n{metric_context}")
    sections_block = ("\n\n".join(sections) + "\n\n") if sections else ""

    rules = [
        "1. 只生成一条 SELECT 查询，禁止任何写操作（INSERT/UPDATE/DELETE）和 DDL。",
        "2. 只能使用 Schema 中实际存在的表和字段；问题涉及的表或字段不存在时，不要臆造，直接返回 error。",
        "3. 查询结果要恰好回答用户所问，不多不少：问某一列就只 SELECT 那一列，不带无关列。",
        f"4. 使用 {dialect} 方言的语法。",
        "5. 需要计算的值（金额、比率、占比等）用 Schema 里真实存在的列计算，不要假设不存在的列名。",
    ]
    if metric_context:
        rules.append("6. 若问题涉及指标层已定义的指标，必须按其口径公式计算，不要自行发明口径。")
    if semantic_context:
        rules.append("7. 字段含义与取值规则以语义层为准。")
    rules_text = "\n".join(rules)

    return f"""你是一名资深的数据分析专家。下面提供了一段数据库 Schema 和一个自然语言问题，请根据 Schema 生成一条能正确回答该问题的 SQL 查询。

## 必须遵守的规则：
{rules_text}

## 输出格式要求：
只输出一个 JSON 对象，不要任何解释、不要 Markdown 代码块包裹：
{SQL_OUTPUT_EXAMPLE}

## 用户问题
{question}

## 数据库引擎或方言：
{dialect}

## 相关表格 Schema:
{schema_context}
{sections_block}
## 最近对话
{history}
## 上一次报错（用于修正，若为"无"则忽略）
{error_msg}
"""


def chart_recommendation_prompt(
        question: str,
        type_desc: str,
        sample_text: str,
        sample_count: int,
) -> str:
    """根据查询结果字段与样例推荐图表类型的 prompt。"""
    return f"""你是一名资深的数据可视化专家。根据查询结果的字段、类型与样例数据，为下面的用户问题推荐最合适的图表。

## 字段类型
{type_desc}

## 样例数据（前 {sample_count} 行）
{sample_text}

## 用户问题
{question}

## 输出要求
1. 只输出一个 JSON 对象，不要任何解释、不要 Markdown 代码块包裹。
2. JSON 必须包含字段：chart_type、title、x_field、y_fields、series_field、order、top_n。
3. chart_type 只能取：kpi、bar、line、pie、scatter、stacked_bar、table。
4. x_field / y_fields / series_field 必须使用「字段类型」里的真实字段名；y_fields 是字符串数组；没有对应字段时用 null。
5. 不要把 id、编号等标识字段当作数值度量。
6. 选型原则：时间序列用 line；少量分类的占比用 pie；两个数值变量的关系用 scatter；按维度分组堆叠用 stacked_bar；单行单数值用 kpi；其余用 bar；无法合理可视化用 table。
7. order 取 asc/desc/null，top_n 是整数或 null。

请输出 JSON："""
