"""集中管理所有 LLM Prompt 模板。

约定：
- 每个 prompt 对应一个函数，接收动态变量，返回渲染后的完整字符串。
- 含大括号的静态片段（如 JSON 示例）抽成模块级常量，避免 f-string 转义。
- 新增 prompt 时遵循同样模式，便于统一 review、diff 与后续迁移到版本管理
  （如 LangSmith / PromptLayer / YAML 配置）。
"""

# SQL 生成：JSON 输出示例（含大括号，作为常量避免 f-string 转义）
SQL_OUTPUT_EXAMPLE = '能回答时 {"sql":"..."}；不能回答时 {"error":"一句话说明缺什么"}'


def sql_generation_prompt(
        schema_context: str,
        history: str,
        question: str,
        error_msg: str | None,
) -> str:
    """把用户问题转换成只读 SELECT SQL 的 prompt。"""
    history = history or "无"
    error_msg = error_msg or ""

    return f"""你是资深 BI 数据分析师。根据 PostgreSQL Schema，把用户问题转换成一条只读 SELECT SQL。

输出规则：
1. 只输出一个 JSON 对象，不要解释、不要 Markdown 包裹：{SQL_OUTPUT_EXAMPLE}。
2. 只能使用Schema中存在的表和字段，问题涉及的表或字段不存在时，不要勉强生成。
3. 收入金额使用order_items.quantity * order_items.unit_price。
4. 除非用户明确要求，否则订单分析只统计status='paid'。
5. 使用PostgreSQL方言。
6. 只生成一条SELECT查询，不得生成写操作和DDL。

Schema：
{schema_context}

最近对话消息：
{history}

用户问题：
{question}

上一次的错误：
{error_msg}"""


def chart_recommendation_prompt(
        question: str,
        type_desc: str,
        sample_text: str,
        sample_count: int,
) -> str:
    """根据查询结果字段与样例推荐图表类型的 prompt。"""
    return f"""你是资深 BI 数据分析师。根据查询结果的字段与样例数据，为下面的用户问题推荐最合适的图表。

字段类型：
{type_desc}

样例数据（前 {sample_count} 行）：
{sample_text}

用户问题：
{question}

输出规则：
1. 只输出一个 JSON 对象，不要解释、不要 Markdown 包裹。
2. JSON 必须包含字段：chart_type、title、x_field、y_fields、series_field、order、top_n。
3. chart_type 只能取：kpi、bar、line、pie、scatter、stacked_bar、table。
4. x_field / y_fields / series_field 必须使用上面"字段类型"里的真实字段名；y_fields 是字符串数组；没有对应字段时用 null。
5. 不要把 id、编号等标识字段当作数值度量；数值度量通常是金额、数量、销售额、客单价等。
6. 时间字段（date/month/year/week）通常用 line；地区/类别/渠道等占比且分类少时用 pie；两个数值变量的关系用 scatter；需要按某个维度分组堆叠时用 stacked_bar；其余用 bar。
7. 单行单数值结果用 kpi。
8. 无法合理可视化时用 table。
9. order 取 asc/desc/null，top_n 是整数或 null。

请输出 JSON："""
