import type { Dashboard, EvalRunDetail, EvalRunSummary, Metric, MetricInput, QueryHistoryRecord, QueryResponse, Semantic, SemanticInput } from './types'

const API = '/api/v1'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
  })
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(data.detail ?? '请求失败')
  return data as T
}

export const api = {
  health: () => request<{ status: string; database: boolean }>('/health'),
  suggestions: () => request<{ suggestions: string[] }>('/suggestions'),
  syncSchema: () => request<{ tables: number; collection: string }>('/schema/sync', { method: 'POST' }),
  query: (question: string, history: Array<{ role: string; content: string }>) =>
    request<QueryResponse>('/query', {
      method: 'POST',
      body: JSON.stringify({ question, history }),
    }),
  dashboards: () => request<Dashboard[]>('/dashboards'),
  saveDashboard: (name: string, definition: Record<string, unknown>) =>
    request<Dashboard>('/dashboards', {
      method: 'POST',
      body: JSON.stringify({ name, description: '通过自然语言分析生成', definition }),
    }),
  deleteDashboard: (id: string) => request<void>(`/dashboards/${id}`, { method: 'DELETE' }),
  history: () => request<QueryHistoryRecord[]>('/history'),
  deleteHistory: (id: number) => request<void>(`/history/${id}`, { method: 'DELETE' }),
  listRuns: () => request<EvalRunSummary[]>('/eval/runs'),
  getRun: (runId: string) => request<EvalRunDetail>(`/eval/runs/${runId}`),
  // 语义层
  semanticList: (params?: { kind?: string; q?: string }) => {
    const qs = new URLSearchParams()
    if (params?.kind) qs.set('kind', params.kind)
    if (params?.q) qs.set('q', params.q)
    const suffix = qs.toString() ? `?${qs.toString()}` : ''
    return request<Semantic[]>(`/semantic${suffix}`)
  },
  semanticCreate: (body: SemanticInput) => request<Semantic>('/semantic', { method: 'POST', body: JSON.stringify(body) }),
  semanticUpdate: (id: number, body: SemanticInput) => request<Semantic>(`/semantic/${id}`, { method: 'PUT', body: JSON.stringify(body) }),
  semanticDelete: (id: number) => request<void>(`/semantic/${id}`, { method: 'DELETE' }),
  // 指标层
  metricList: () => request<Metric[]>('/metric'),
  metricCreate: (body: MetricInput) => request<Metric>('/metric', { method: 'POST', body: JSON.stringify(body) }),
  metricUpdate: (id: number, body: MetricInput) => request<Metric>(`/metric/${id}`, { method: 'PUT', body: JSON.stringify(body) }),
  metricDelete: (id: number) => request<void>(`/metric/${id}`, { method: 'DELETE' }),
}
