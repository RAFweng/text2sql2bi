<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { format } from 'sql-formatter'
import { api } from './api'
import ChartView from './components/ChartView.vue'
import EvalView from './components/EvalView.vue'
import SemanticView from './components/SemanticView.vue'
import type { Dashboard, QueryHistoryRecord, QueryResponse } from './types'

const question = ref('')
const loading = ref(false)
const syncing = ref(false)
const online = ref(false)
const activePage = ref<'analysis' | 'dashboards' | 'history' | 'eval' | 'semantic'>('analysis')
const result = ref<QueryResponse | null>(null)
const dashboards = ref<Dashboard[]>([])
const queryHistory = ref<QueryHistoryRecord[]>([])
const historySearch = ref('')
const expandedHistoryId = ref<number | null>(null)
const error = ref('')
const activeView = ref<'chart' | 'table'>('chart')
const sqlOpen = ref(false)
const sqlCopied = ref(false)
const history = ref<Array<{ role: string; content: string }>>([])
const sidebarCollapsed = ref(false)

const suggestions = ref<string[]>([])

const chartTypeName = computed(() => ({ kpi: '指标卡', bar: '柱状图', line: '趋势图', pie: '占比图', scatter: '散点图', stacked_bar: '堆叠柱状图', table: '数据表' }[result.value?.chart?.type ?? 'table']))
const pageHeading = computed(() => ({
  analysis: ['数据工作台 / 对话分析', '让数据直接回答问题'],
  dashboards: ['数据工作台 / 数据看板', '沉淀你的关键业务洞察'],
  history: ['数据工作台 / 查询历史', '回顾每一次数据探索'],
  eval: ['数据工作台 / 评估', '查看 BIRD 评测记录'],
  semantic: ['数据工作台 / 语义指标', '维护字段口径与业务指标'],
}[activePage.value]))
const filteredHistory = computed(() => {
  const keyword = historySearch.value.trim().toLowerCase()
  return keyword ? queryHistory.value.filter((item) => item.question.toLowerCase().includes(keyword)) : queryHistory.value
})

const formattedSql = computed(() => {
  const sql = result.value?.sql
  if (!sql) return ''
  try {
    return format(sql, {
      language: 'postgresql',
      keywordCase: 'upper',
      tabWidth: 2,
      linesBetweenQueries: 1,
    })
  } catch {
    return sql
  }
})

function formatSql(sql: string) {
  try {
    return format(sql, { language: 'postgresql', keywordCase: 'upper', tabWidth: 2 })
  } catch {
    return sql
  }
}

function dashboardResponse(item: Dashboard): QueryResponse | null {
  const response = item.definition?.response
  return response && typeof response === 'object' && 'question' in response
    ? response as unknown as QueryResponse
    : null
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
  }).format(new Date(value))
}

function toggleSidebar() {
  sidebarCollapsed.value = !sidebarCollapsed.value
}

async function showPage(page: 'analysis' | 'dashboards' | 'history' | 'eval' | 'semantic') {
  activePage.value = page
  error.value = ''
  if (page === 'dashboards') dashboards.value = await api.dashboards().catch(() => [])
  if (page === 'history') queryHistory.value = await api.history().catch(() => [])
}

async function runQuery(text = question.value) {
  const clean = text.trim()
  if (!clean || loading.value) return
  question.value = clean
  loading.value = true
  error.value = ''
  try {
    const response = await api.query(clean, history.value)
    result.value = response
    history.value.push({ role: 'user', content: clean }, { role: 'assistant', content: response.answer })
    queryHistory.value = await api.history().catch(() => queryHistory.value)
    activeView.value = response.chart?.type === 'table' ? 'table' : 'chart'
    question.value = ''
  } catch (e) {
    error.value = e instanceof Error ? e.message : '查询失败'
  } finally {
    loading.value = false
  }
}

async function syncSchema() {
  syncing.value = true
  error.value = ''
  try {
    const data = await api.syncSchema()
    error.value = `已同步 ${data.tables} 张业务表到 Qdrant`
  } catch (e) {
    error.value = e instanceof Error ? e.message : '同步失败'
  } finally {
    syncing.value = false
  }
}

async function saveCurrent() {
  if (!result.value) return
  const name = window.prompt('仪表盘名称', result.value.chart?.title ?? result.value.question)
  if (!name) return
  await api.saveDashboard(name, { query: result.value.question, response: result.value })
  dashboards.value = await api.dashboards()
}

function openDashboard(item: Dashboard) {
  const saved = dashboardResponse(item)
  if (!saved) return
  result.value = saved
  activePage.value = 'analysis'
  sqlOpen.value = false
}

async function removeDashboard(item: Dashboard) {
  if (!window.confirm(`确定删除看板“${item.name}”吗？`)) return
  await api.deleteDashboard(item.id)
  dashboards.value = dashboards.value.filter((dashboard) => dashboard.id !== item.id)
}

async function rerunHistory(item: QueryHistoryRecord) {
  activePage.value = 'analysis'
  history.value = []
  await runQuery(item.question)
}

async function removeHistory(item: QueryHistoryRecord) {
  if (!window.confirm('确定删除这条查询记录吗？')) return
  await api.deleteHistory(item.id)
  queryHistory.value = queryHistory.value.filter((record) => record.id !== item.id)
}

function newAnalysis() {
  activePage.value = 'analysis'
  result.value = null
  history.value = []
  question.value = ''
  error.value = ''
}

async function copySql() {
  if (!result.value?.sql) return
  await window.navigator.clipboard.writeText(result.value.sql)
  sqlCopied.value = true
  window.setTimeout(() => { sqlCopied.value = false }, 1600)
}

onMounted(async () => {
  online.value = (await api.health().catch(() => ({ database: false }))).database
  suggestions.value = (await api.suggestions().catch(() => ({ suggestions: [] }))).suggestions
  dashboards.value = await api.dashboards().catch(() => [])
  queryHistory.value = await api.history().catch(() => [])
})
</script>

<template>
  <div :class="['app-shell', { 'sidebar-collapsed': sidebarCollapsed }]">
    <aside class="sidebar">
      <div class="sidebar-header">
        <div class="brand">
          <span class="brand-mark">Q</span>
          <div class="brand-text"><strong>QueryUN</strong><small>TEXT TO SQL · BI</small></div>
        </div>
        <button class="icon-btn" title="折叠侧边栏" @click="toggleSidebar">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <rect x="3" y="3" width="18" height="18" rx="3" />
            <path d="M9 3v18" />
          </svg>
        </button>
      </div>

      <button class="new-chat" @click="newAnalysis">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
          <path d="M12 5v14M5 12h14" />
        </svg>
        <span>新建分析</span>
      </button>

      <nav>
        <p class="nav-label">工作区</p>
        <button :class="['nav-item', { active: activePage === 'analysis' }]" @click="showPage('analysis')">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8z" />
          </svg>
          <span>对话分析</span>
        </button>
        <button :class="['nav-item', { active: activePage === 'dashboards' }]" @click="showPage('dashboards')">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <rect x="3" y="3" width="7" height="9" rx="1" />
            <rect x="14" y="3" width="7" height="5" rx="1" />
            <rect x="14" y="12" width="7" height="9" rx="1" />
            <rect x="3" y="16" width="7" height="5" rx="1" />
          </svg>
          <span>数据看板</span>
        </button>
        <button :class="['nav-item', { active: activePage === 'history' }]" @click="showPage('history')">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="9" />
            <path d="M12 7v5l3 2" />
          </svg>
          <span>查询历史</span>
        </button>
        <button :class="['nav-item', { active: activePage === 'eval' }]" @click="showPage('eval')">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M3 3v18h18" />
            <path d="M8 17v-3l4-4 4 4v3" />
          </svg>
          <span>评估</span>
        </button>
        <button :class="['nav-item', { active: activePage === 'semantic' }]" @click="showPage('semantic')">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" />
            <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
          </svg>
          <span>语义指标</span>
        </button>

        <p class="nav-label">已保存看板</p>
        <button v-for="item in dashboards" :key="item.id" class="saved-item" @click="openDashboard(item)">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
            <path d="M4 6h16M4 12h16M4 18h16" />
          </svg>
          <span>{{ item.name }}</span>
        </button>
        <p v-if="!dashboards.length" class="empty-saved">暂无已保存看板</p>
      </nav>

      <div class="sidebar-footer">
        <div class="avatar">DA</div>
        <div class="footer-text"><strong>Data Analyst</strong><small>分析工作区</small></div>
        <button class="icon-btn" title="更多">
          <svg viewBox="0 0 24 24" fill="currentColor">
            <circle cx="5" cy="12" r="1.6" /><circle cx="12" cy="12" r="1.6" /><circle cx="19" cy="12" r="1.6" />
          </svg>
        </button>
      </div>
    </aside>

    <main>
      <header class="topbar">
        <div class="topbar-title">
          <p class="eyebrow">{{ pageHeading[0] }}</p>
          <h1>{{ pageHeading[1] }}</h1>
        </div>
        <div class="top-actions">
          <span :class="['status', online ? 'online' : 'offline']"><i />{{ online ? '服务正常' : '服务离线' }}</span>
          <button v-if="activePage === 'analysis'" class="btn" :disabled="syncing" @click="syncSchema">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M21 12a9 9 0 1 1-3-6.7" /><path d="M21 3v6h-6" />
            </svg>
            {{ syncing ? '同步中…' : '同步数据源' }}
          </button>
        </div>
      </header>

      <section class="workspace">
        <template v-if="activePage === 'analysis'">
          <div class="home-hero" :class="{ 'is-result': result }">
            <h2 v-if="!result">有什么可以帮你分析？</h2>
            <form class="composer" @submit.prevent="runQuery()">
              <textarea v-model="question" rows="3" placeholder="例如：按月份统计今年各区域的销售额趋势，并找出增长最快的区域" @keydown.ctrl.enter.prevent="runQuery()" />
              <div class="composer-actions">
                <span class="composer-hint">Ctrl + Enter 发送</span>
                <button class="send-btn" :disabled="loading || !question.trim()" title="发送">
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                    <path d="M22 2 11 13" /><path d="M22 2 15 22 11 13 2 9 22 2z" />
                  </svg>
                </button>
              </div>
            </form>
            <div class="suggestions">
              <span>试试：</span>
              <button v-for="item in suggestions" :key="item" @click="runQuery(item)">{{ item }}</button>
            </div>
          </div>

          <p v-if="error" :class="['notice', error.startsWith('已同步') ? 'success' : '']">{{ error }}</p>

          <div v-if="loading" class="loading-panel">
            <span class="loader" />
            <div><strong>正在理解问题并生成查询</strong><small>检索 Schema · 生成 SQL · 安全校验 · 构建图表</small></div>
          </div>

          <template v-else-if="result">
            <div class="result-head">
              <div><p class="eyebrow">分析结果</p><h2>{{ result.chart?.title || result.question }}</h2></div>
              <div class="result-meta"><span>{{ result.row_count }} 条记录</span><span>{{ result.duration_ms }} ms</span><span v-if="result.from_cache">缓存命中</span></div>
            </div>

            <div class="insight-strip">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M12 2l1.8 5.6L19 9l-5.2 1.4L12 16l-1.8-5.6L5 9l5.2-1.4L12 2z" />
              </svg>
              <div><strong>智能洞察</strong><p>{{ result.answer }}</p></div>
            </div>

            <section class="visual-card">
              <div class="card-toolbar">
                <div class="tabs">
                  <button :class="{ active: activeView === 'chart' }" @click="activeView = 'chart'">图表</button>
                  <button :class="{ active: activeView === 'table' }" @click="activeView = 'table'">数据</button>
                </div>
                <div class="toolbar-actions">
                  <span>{{ chartTypeName }}</span>
                  <button class="btn" @click="sqlOpen = !sqlOpen">&lt;/&gt; SQL</button>
                  <button class="btn btn-primary" @click="saveCurrent">保存到看板</button>
                </div>
              </div>

              <div v-if="activeView === 'chart' && result.chart?.type === 'kpi'" class="kpi-view"><small>{{ result.chart.title }}</small><strong>{{ result.chart.option.value }}</strong><span>实时查询指标</span></div>
              <ChartView v-else-if="activeView === 'chart' && result.chart && result.chart.type !== 'table'" :option="result.chart.option" />
              <div v-else class="table-wrap"><table><thead><tr><th v-for="column in result.columns" :key="column">{{ column }}</th></tr></thead><tbody><tr v-for="(row, i) in result.rows" :key="i"><td v-for="(cell, j) in row" :key="j">{{ cell }}</td></tr></tbody></table><p v-if="!result.rows.length">暂无数据</p></div>

              <div v-if="sqlOpen" class="sql-panel">
                <div class="sql-panel-head">
                  <span><i /> PostgreSQL · FORMATTED SQL</span>
                  <button @click="copySql">{{ sqlCopied ? '已复制' : '复制 SQL' }}</button>
                </div>
                <pre><code>{{ formattedSql }}</code></pre>
              </div>
            </section>
          </template>

          <section v-else-if="!loading" class="empty-state">
            <p>系统会自动检索数据结构、生成安全 SQL，并把结果转换成最合适的图表。</p>
            <div class="capabilities"><span>✓ 只读 SQL 安全校验</span><span>✓ Qdrant Schema 检索</span><span>✓ 自动图表推荐</span></div>
          </section>
        </template>

        <template v-else-if="activePage === 'dashboards'">
          <div class="page-title-row">
            <div><p class="eyebrow">已保存内容</p><h2>数据看板</h2><p>集中查看通过对话分析保存的指标与图表。</p></div>
            <button class="btn btn-primary" @click="newAnalysis">＋ 创建分析</button>
          </div>

          <div v-if="dashboards.length" class="dashboard-grid">
            <article v-for="item in dashboards" :key="item.id" class="dashboard-card">
              <div class="dashboard-card-head">
                <div><span class="chart-badge">{{ dashboardResponse(item)?.chart?.type ?? 'table' }}</span><small>{{ formatDate(item.updated_at) }}</small></div>
                <button class="icon-action danger" title="删除看板" @click="removeDashboard(item)">
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6 6 18M6 6l12 12" /></svg>
                </button>
              </div>
              <h3>{{ item.name }}</h3>
              <p>{{ dashboardResponse(item)?.question || item.description }}</p>
              <div class="dashboard-preview">
                <div v-if="dashboardResponse(item)?.chart?.type === 'kpi'" class="mini-kpi">
                  <strong>{{ dashboardResponse(item)?.chart?.option.value }}</strong><span>关键指标</span>
                </div>
                <ChartView v-else-if="dashboardResponse(item)?.chart && dashboardResponse(item)?.chart?.type !== 'table'" :option="dashboardResponse(item)!.chart!.option" />
                <div v-else class="mini-table"><span v-for="column in dashboardResponse(item)?.columns.slice(0, 4)" :key="column">{{ column }}</span></div>
              </div>
              <div class="dashboard-card-foot"><span>{{ dashboardResponse(item)?.row_count ?? 0 }} 条数据</span><button @click="openDashboard(item)">打开分析 →</button></div>
            </article>
          </div>
          <section v-else class="empty-state compact-empty">
            <div class="empty-icon">▦</div>
            <h2>还没有保存的看板</h2>
            <p>完成一次分析后，点击“保存到看板”即可在这里长期查看。</p>
            <button class="btn btn-primary" @click="newAnalysis">开始第一次分析</button>
          </section>
        </template>

        <template v-else-if="activePage === 'history'">
          <div class="page-title-row history-title-row">
            <div><p class="eyebrow">最近查询</p><h2>查询历史</h2><p>查看生成过的 SQL，或从历史问题重新发起分析。</p></div>
            <label class="history-search">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
              <input v-model="historySearch" placeholder="搜索历史问题" />
            </label>
          </div>

          <div v-if="filteredHistory.length" class="history-list">
            <article v-for="item in filteredHistory" :key="item.id" class="history-item">
              <div class="history-icon">{{ item.chart_type === 'line' ? '⌁' : item.chart_type === 'pie' ? '◔' : item.chart_type === 'kpi' ? '#' : item.chart_type === 'scatter' ? '◇' : item.chart_type === 'stacked_bar' ? '▤' : '▦' }}</div>
              <div class="history-main">
                <h3>{{ item.question }}</h3>
                <div class="history-meta"><span>{{ item.chart_type?.toUpperCase() || 'UNKNOWN' }}</span><span>{{ item.duration_ms }} ms</span><span>{{ formatDate(item.created_at) }}</span></div>
                <div v-if="expandedHistoryId === item.id" class="history-sql"><pre><code>{{ formatSql(item.sql) }}</code></pre></div>
              </div>
              <div class="history-actions">
                <button @click="expandedHistoryId = expandedHistoryId === item.id ? null : item.id">{{ expandedHistoryId === item.id ? '收起 SQL' : '查看 SQL' }}</button>
                <button class="rerun" @click="rerunHistory(item)">再次查询</button>
                <button class="icon-action danger" title="删除记录" @click="removeHistory(item)">
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6 6 18M6 6l12 12" /></svg>
                </button>
              </div>
            </article>
          </div>
          <section v-else class="empty-state compact-empty">
            <div class="empty-icon">◫</div>
            <h2>{{ historySearch ? '没有匹配的查询' : '暂无查询历史' }}</h2>
            <p>{{ historySearch ? '换一个关键词试试。' : '成功执行的自然语言查询会自动保存在这里。' }}</p>
          </section>
        </template>

        <template v-else-if="activePage === 'semantic'">
          <SemanticView />
        </template>

        <template v-else>
          <EvalView />
        </template>
      </section>
    </main>
  </div>
</template>
