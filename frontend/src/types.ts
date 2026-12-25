export type ChartType = 'kpi' | 'bar' | 'line' | 'pie' | 'scatter' | 'stacked_bar' | 'table'

export interface ChartSpec {
  type: ChartType
  title: string
  option: Record<string, unknown>
}

export interface QueryResponse {
  question: string
  answer: string
  sql: string
  success: boolean
  columns: string[]
  rows: unknown[][]
  row_count: number
  chart: ChartSpec | null
  duration_ms: number
  from_cache: boolean
  error: string | null
}

export interface Dashboard {
  id: string
  name: string
  description: string
  definition: Record<string, unknown>
  created_at: string
  updated_at: string
}

export interface QueryHistoryRecord {
  id: number
  question: string
  sql: string
  chart_type: ChartType
  duration_ms: number
  created_at: string
}

export interface EvalDifficultyStat {
  count: number
  correct: number
}

export interface EvalRunSummary {
  run_id: string
  mode: 'baseline' | 'ours'
  created_at: string
  model: string
  summary: {
    total: number
    correct: number
    difficulty: Record<string, EvalDifficultyStat>
  }
}

export interface EvalResult {
  question_id: number
  db_id: string
  difficulty: string
  question: string
  pred_sql: string | null
  gold_sql: string
  pred_res: unknown[][] | null
  gold_res: unknown[][] | null
  correct: boolean | null      // 可空：exec_failed / gen_failed / gold_failed 时为 null
  status?: string | null       // correct | wrong | exec_failed | gen_failed | gold_failed
  error: string | null
}

export interface EvalRunDetail extends EvalRunSummary {
  results: EvalResult[]
}

// ── 语义层 / 指标层 ──────────────────────────────────────
export type SemanticKind = 'table' | 'column' | 'rule'

export interface Semantic {
  id: number
  datasource_id: string
  kind: SemanticKind
  table_name: string | null
  column_name: string | null
  name: string
  content: string
  aliases: string[]
  enabled: boolean
  created_at: string
  updated_at: string
}

export interface SemanticInput {
  kind: SemanticKind
  table_name: string | null
  column_name: string | null
  name: string
  content: string
  aliases: string[]
  enabled: boolean
}

export interface Metric {
  id: number
  datasource_id: string
  name: string
  description: string
  formula_nl: string
  formula_sql: string | null
  aggregation: string | null
  dimensions: string[]
  unit: string | null
  aliases: string[]
  enabled: boolean
  created_at: string
  updated_at: string
}

export interface MetricInput {
  name: string
  description: string
  formula_nl: string
  formula_sql: string | null
  aggregation: string | null
  dimensions: string[]
  unit: string | null
  aliases: string[]
  enabled: boolean
}
