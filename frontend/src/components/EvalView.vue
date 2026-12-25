<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '../api'
import type { EvalResult, EvalRunDetail, EvalRunSummary } from '../types'

const runs = ref<EvalRunSummary[]>([])
const selectedRun = ref<EvalRunDetail | null>(null)
const expanded = ref<number | null>(null)

const baselineRuns = computed(() => runs.value.filter(r => r.mode === 'baseline'))
const oursRuns = computed(() => runs.value.filter(r => r.mode === 'ours'))

// ── 对比 run 状态 ────────────────────────────────────────────
const compareRunId = ref('')
const compareRun = ref<EvalRunDetail | null>(null)
const compareLoading = ref(false)

const compareCandidates = computed(() =>
  runs.value.filter(r => !selectedRun.value || r.run_id !== selectedRun.value.run_id)
)
const curLabel = computed(() => selectedRun.value?.mode === 'baseline' ? '基准' : '我们')
const compareLabel = computed(() => compareRun.value?.mode === 'baseline' ? '基准' : '对比')

const compareMap = computed(() => {
  const m = new Map<number, EvalResult>()
  for (const r of compareRun.value?.results ?? []) m.set(r.question_id, r)
  return m
})

type CompareState = 'both_correct' | 'improved' | 'regressed' | 'both_wrong' | 'missing'

function cmpItem(r: EvalResult): EvalResult | null {
  return compareMap.value.get(r.question_id) ?? null
}

function cmpState(r: EvalResult): CompareState {
  const c = cmpItem(r)
  if (!c) return 'missing'
  const mine = r.correct === true
  const base = c.correct === true
  if (mine && base) return 'both_correct'
  if (mine && !base) return 'improved'
  if (!mine && base) return 'regressed'
  return 'both_wrong'
}

function cmpSymbol(r: EvalResult): string {
  const c = cmpItem(r)
  if (!c) return '未跑'
  return c.correct === null ? '—' : (c.correct ? '✓' : '✗')
}

// ── 筛选 / 分页状态 ──────────────────────────────────────────
type Verdict = 'all' | 'correct' | 'wrong' | 'failed'
type CompareFilter = 'all' | 'base_correct' | 'base_wrong' | 'improved' | 'regressed' | 'both_correct' | 'both_wrong'
const DB_ALL = '__all__'
const PAGE_SIZES = [20, 50, 100]

const dbFilter = ref<string>(DB_ALL)
const verdictFilter = ref<Verdict>('all')
const compareFilter = ref<CompareFilter>('all')
const page = ref(1)
const pageSize = ref(20)

const results = computed<EvalResult[]>(() => selectedRun.value?.results ?? [])

function verdictOf(r: EvalResult): Exclude<Verdict, 'all'> {
  if (r.correct === true) return 'correct'
  if (r.correct === false) return 'wrong'
  return 'failed'   // correct === null：执行失败 / 生成失败 / gold 跑不通
}

// 库下拉：始终列出全部库，题数按「判分 + 对比筛选」交叉统计，0 条置灰
const dbOptions = computed(() => {
  const counts = new Map<string, number>()
  for (const r of results.value) counts.set(r.db_id, 0)
  for (const r of results.value) {
    if (verdictFilter.value !== 'all' && verdictOf(r) !== verdictFilter.value) continue
    if (!matchCompare(r)) continue
    counts.set(r.db_id, (counts.get(r.db_id) ?? 0) + 1)
  }
  return [...counts.entries()]
    .sort((a, b) => a[0].localeCompare(b[0]))
    .map(([id, n]) => ({ id, n }))
})

// 当前库筛选下的题池（供判分 / 对比下拉做交叉计数）
function dbPool(): EvalResult[] {
  return results.value.filter(r => dbFilter.value === DB_ALL || r.db_id === dbFilter.value)
}

// 判分下拉：题数按「库筛选 + 对比筛选」交叉统计
const verdictCounts = computed(() => {
  const pool = dbPool().filter(matchCompare)
  const c = { all: pool.length, correct: 0, wrong: 0, failed: 0 }
  for (const r of pool) c[verdictOf(r)] += 1
  return c
})

// 对比下拉：题数按「库筛选 + 判分筛选」交叉统计
const compareCounts = computed(() => {
  const pool = dbPool().filter(r => verdictFilter.value === 'all' || verdictOf(r) === verdictFilter.value)
  const c = {
    all: 0, common: 0, missing: 0,
    base_correct: 0, base_wrong: 0,
    both_correct: 0, improved: 0, regressed: 0, both_wrong: 0,
  }
  for (const r of pool) {
    c.all += 1
    const s = cmpState(r)
    if (s === 'missing') { c.missing += 1; continue }
    c.common += 1
    const cItem = cmpItem(r)!
    const base = cItem.correct === true
    if (base) c.base_correct += 1
    else c.base_wrong += 1
    c[s] += 1
  }
  return c
})

function matchCompare(r: EvalResult): boolean {
  if (!compareRun.value || compareFilter.value === 'all') return true
  if (!cmpItem(r)) return false
  const s = cmpState(r)
  switch (compareFilter.value) {
    case 'base_correct': return cmpItem(r)!.correct === true
    case 'base_wrong': return cmpItem(r)!.correct !== true
    case 'improved': return s === 'improved'
    case 'regressed': return s === 'regressed'
    case 'both_correct': return s === 'both_correct'
    case 'both_wrong': return s === 'both_wrong'
  }
  return true
}

const filtered = computed(() => results.value.filter(r =>
  (dbFilter.value === DB_ALL || r.db_id === dbFilter.value) &&
  (verdictFilter.value === 'all' || verdictOf(r) === verdictFilter.value) &&
  matchCompare(r)
))

// 当前筛选下的实时正确率（分母口径与后端一致：只有 gold 跑不通的题剔除，执行/生成失败算答错）
const filteredStat = computed(() => {
  const graded = filtered.value.filter(r =>
    r.status ? r.status !== 'gold_failed' : r.correct !== null
  )
  const ok = graded.filter(r => r.correct === true).length
  return {
    total: filtered.value.length,
    graded: graded.length,
    correct: ok,
    acc: graded.length ? (ok / graded.length * 100).toFixed(1) : '-',
  }
})

const totalPages = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize.value)))

const pageItems = computed(() => {
  const start = (page.value - 1) * pageSize.value
  return filtered.value.slice(start, start + pageSize.value)
})

const rangeText = computed(() => {
  if (!filtered.value.length) return '0 条'
  const from = (page.value - 1) * pageSize.value + 1
  const to = Math.min(page.value * pageSize.value, filtered.value.length)
  return `${from}–${to} / 共 ${filtered.value.length} 条`
})

// 页码按钮：≤7 页全列出，否则首尾固定 + 当前页左右各一页，中间用 … 折叠
const pageList = computed<(number | '…')[]>(() => {
  const n = totalPages.value
  const cur = page.value
  if (n <= 7) return Array.from({ length: n }, (_, i) => i + 1)
  const out: (number | '…')[] = [1]
  const from = Math.max(2, cur - 1)
  const to = Math.min(n - 1, cur + 1)
  if (from > 2) out.push('…')
  for (let i = from; i <= to; i++) out.push(i)
  if (to < n - 1) out.push('…')
  out.push(n)
  return out
})

function goPage(p: number) {
  page.value = Math.min(Math.max(1, p), totalPages.value)
  expanded.value = null
}

function resetFilters() {
  dbFilter.value = DB_ALL
  verdictFilter.value = 'all'
  compareFilter.value = 'all'
  page.value = 1
  expanded.value = null
}

// 切筛选 / 切每页条数 → 回第 1 页并收起详情
watch([dbFilter, verdictFilter, compareFilter, pageSize], () => {
  page.value = 1
  expanded.value = null
})
// 筛选后页数变少 → 当前页夹到最后一页
watch(totalPages, n => { if (page.value > n) page.value = n })

// ── 数据加载 ────────────────────────────────────────────────
async function loadRuns() {
  runs.value = await api.listRuns().catch(() => [])
}

async function selectCompare(runId: string) {
  compareRunId.value = runId
  compareFilter.value = 'all'
  compareRun.value = null
  if (!runId) return
  compareLoading.value = true
  try {
    compareRun.value = await api.getRun(runId).catch(() => null)
  } finally {
    compareLoading.value = false
  }
}

function onCompareChange(e: Event) {
  selectCompare((e.target as HTMLSelectElement).value)
}

async function openRun(runId: string) {
  selectedRun.value = await api.getRun(runId).catch(() => null)
  resetFilters()
  compareRun.value = null
  compareRunId.value = ''
  if (!selectedRun.value) return
  // 默认挑另一类模式里最新的一次 run 作为对比对象（ours ↔ baseline）
  const wantMode = selectedRun.value.mode === 'baseline' ? 'ours' : 'baseline'
  const candidates = runs.value.filter(r => r.run_id !== selectedRun.value!.run_id)
  const preferred = candidates.find(r => r.mode === wantMode) ?? candidates[0]
  if (preferred) await selectCompare(preferred.run_id)
}

function backToList() {
  selectedRun.value = null
  compareRun.value = null
  compareRunId.value = ''
  compareFilter.value = 'all'
  expanded.value = null
}

function toggle(qid: number) {
  expanded.value = expanded.value === qid ? null : qid
}

function accuracy(run: EvalRunSummary) {
  return run.summary.total ? (run.summary.correct / run.summary.total * 100).toFixed(1) : '0.0'
}

function diffAccuracy(run: EvalRunSummary, d: string) {
  const s = run.summary.difficulty[d]
  return s && s.count ? (s.correct / s.count * 100).toFixed(1) : '-'
}

function fmtRes(res: unknown[][] | null) {
  if (res === null || res === undefined) return '（无结果）'
  return JSON.stringify(res, null, 1).slice(0, 2000)
}

onMounted(loadRuns)
</script>

<template>
  <div class="eval-page">
    <template v-if="!selectedRun">
      <div class="page-title-row">
        <div><p class="eyebrow">评估</p><h2>BIRD 评测记录</h2><p>每次运行「基准」或「我们的实现」都会在这里留下记录。</p></div>
      </div>

      <section v-for="mode in (['baseline', 'ours'] as const)" :key="mode" class="eval-section">
        <h3 class="eval-group-title">{{ mode === 'baseline' ? '基准（官方 prompt）' : '我们的实现（检索 + 自有 prompt）' }}</h3>
        <div v-if="(mode === 'baseline' ? baselineRuns : oursRuns).length" class="run-grid">
          <article v-for="run in (mode === 'baseline' ? baselineRuns : oursRuns)" :key="run.run_id" class="run-card" @click="openRun(run.run_id)">
            <div class="run-head">
              <span class="run-model">{{ run.model }}</span>
              <span class="run-time">{{ run.created_at.replace('T', ' ').slice(0, 19) }}</span>
            </div>
            <div class="run-score">{{ accuracy(run) }}%</div>
            <div class="run-meta">{{ run.summary.correct }} / {{ run.summary.total }} 正确</div>
            <div class="run-diffs">
              <span v-for="d in ['simple', 'moderate', 'challenging']" :key="d" class="diff-chip" v-show="run.summary.difficulty[d]">
                {{ d }} {{ diffAccuracy(run, d) }}%
              </span>
            </div>
          </article>
        </div>
        <p v-else class="eval-empty">暂无记录</p>
      </section>
    </template>

    <template v-else>
      <div class="page-title-row">
        <div>
          <button class="btn" @click="backToList">← 返回列表</button>
          <p class="eyebrow" style="margin-top:14px">评估详情</p>
          <h2>{{ selectedRun.mode === 'baseline' ? '基准' : '我们的实现' }} · {{ selectedRun.model }}</h2>
          <p>{{ selectedRun.created_at.replace('T', ' ').slice(0, 19) }} · {{ selectedRun.summary.correct }} / {{ selectedRun.summary.total }} 正确（{{ accuracy(selectedRun) }}%）</p>
        </div>
      </div>

      <div class="eval-summary">
        <span v-for="d in ['simple', 'moderate', 'challenging']" :key="d" class="diff-chip" v-show="selectedRun.summary.difficulty[d]">
          {{ d }}：{{ selectedRun.summary.difficulty[d]?.correct }} / {{ selectedRun.summary.difficulty[d]?.count }}（{{ diffAccuracy(selectedRun, d) }}%）
        </span>
      </div>

      <!-- 对比概览 -->
      <div v-if="compareLoading" class="compare-bar">对比数据加载中…</div>
      <div v-else-if="compareRun" class="compare-bar">
        <span class="compare-title">对比「{{ compareRun.run_id }}」（{{ compareLabel }} · {{ compareRun.results.length }} 题）</span>
        <span class="cmp-pill ok">都做对 {{ compareCounts.both_correct }}</span>
        <span class="cmp-pill bad">都做错 {{ compareCounts.both_wrong }}</span>
        <span class="cmp-pill improved">{{ curLabel }}优 {{ compareCounts.improved }}</span>
        <span class="cmp-pill regressed">{{ curLabel }}劣 {{ compareCounts.regressed }}</span>
        <span v-if="compareCounts.missing" class="cmp-pill muted">{{ compareLabel }}未跑 {{ compareCounts.missing }}</span>
      </div>

      <!-- 筛选工具栏 -->
      <div class="eval-toolbar">
        <label class="filter-field">
          <span>数据源</span>
          <select v-model="dbFilter">
            <option :value="DB_ALL">全部库（{{ verdictCounts.all }}）</option>
            <option v-for="o in dbOptions" :key="o.id" :value="o.id" :disabled="o.n === 0">
              {{ o.id }}（{{ o.n }}）
            </option>
          </select>
        </label>

        <label class="filter-field">
          <span>结果</span>
          <select v-model="verdictFilter">
            <option value="all">全部（{{ verdictCounts.all }}）</option>
            <option value="correct">正确（{{ verdictCounts.correct }}）</option>
            <option value="wrong">错误（{{ verdictCounts.wrong }}）</option>
            <option v-if="verdictCounts.failed" value="failed">失败（{{ verdictCounts.failed }}）</option>
          </select>
        </label>

        <label class="filter-field">
          <span>对比</span>
          <select :value="compareRunId" @change="onCompareChange">
            <option value="">不对比</option>
            <option v-for="r in compareCandidates" :key="r.run_id" :value="r.run_id">
              [{{ r.mode === 'baseline' ? '基准' : '我们' }}] {{ r.run_id }}（{{ accuracy(r) }}%）
            </option>
          </select>
        </label>

        <label v-if="compareRun" class="filter-field">
          <span>对比明细</span>
          <select v-model="compareFilter">
            <option value="all">全部（{{ compareCounts.common }}）</option>
            <option value="base_correct">{{ compareLabel }}做对（{{ compareCounts.base_correct }}）</option>
            <option value="base_wrong">{{ compareLabel }}做错（{{ compareCounts.base_wrong }}）</option>
            <option value="improved">{{ curLabel }}做对 · {{ compareLabel }}做错（{{ compareCounts.improved }}）</option>
            <option value="regressed">{{ compareLabel }}做对 · {{ curLabel }}做错（{{ compareCounts.regressed }}）</option>
            <option value="both_correct">都做对（{{ compareCounts.both_correct }}）</option>
            <option value="both_wrong">都做错（{{ compareCounts.both_wrong }}）</option>
          </select>
        </label>

        <label class="filter-field">
          <span>每页</span>
          <select v-model.number="pageSize">
            <option v-for="s in PAGE_SIZES" :key="s" :value="s">{{ s }} 条</option>
          </select>
        </label>

        <button
          v-if="dbFilter !== DB_ALL || verdictFilter !== 'all' || compareFilter !== 'all'"
          class="btn"
          @click="resetFilters"
        >重置</button>

        <span class="filter-stat">
          筛出 {{ filteredStat.total }} 题
          <template v-if="filteredStat.graded">，正确 {{ filteredStat.correct }}（{{ filteredStat.acc }}%）</template>
        </span>
      </div>

      <p v-if="!filtered.length" class="eval-empty">当前筛选下没有题目</p>

      <div v-else class="result-list">
        <div v-for="r in pageItems" :key="r.question_id" class="result-item">
          <div class="result-row" @click="toggle(r.question_id)">
            <span class="result-mark" :class="r.correct === null ? 'skip' : (r.correct ? 'ok' : 'bad')" :title="`${curLabel}：${r.correct === null ? '失败' : (r.correct ? '正确' : '错误')}`"> {{ r.correct === null ? '—' : (r.correct ? '✓' : '✗') }} </span>
            <span class="result-qid">q{{ r.question_id }}</span>
            <span class="result-db">{{ r.db_id }}</span>
            <span class="result-diff">{{ r.difficulty }}</span>
            <template v-if="compareRun">
              <span
                class="cmp-chip"
                :class="cmpItem(r) ? (cmpItem(r)!.correct === null ? 'skip' : (cmpItem(r)!.correct ? 'ok' : 'bad')) : 'missing'"
                :title="`${compareLabel}「${compareRun.run_id}」`"
              >{{ compareLabel }} {{ cmpSymbol(r) }}</span>
              <span v-if="cmpState(r) === 'improved'" class="diff-flag improved">较{{ compareLabel }}改善</span>
              <span v-else-if="cmpState(r) === 'regressed'" class="diff-flag regressed">较{{ compareLabel }}回归</span>
            </template>
            <span v-if="r.error" class="result-err">{{ r.error }}</span>
          </div>
          <div v-if="expanded === r.question_id" class="result-detail">
            <div class="detail-block"><strong>问题</strong><p>{{ r.question }}</p></div>
            <div class="detail-grid">
              <div class="detail-block"><strong>{{ curLabel }}预测 SQL</strong><pre>{{ r.pred_sql ?? '（生成失败）' }}</pre></div>
              <div class="detail-block"><strong>Gold SQL</strong><pre>{{ r.gold_sql }}</pre></div>
            </div>
            <div class="detail-grid">
              <div class="detail-block"><strong>{{ curLabel }}预测结果</strong><pre>{{ fmtRes(r.pred_res) }}</pre></div>
              <div class="detail-block"><strong>Gold 结果</strong><pre>{{ fmtRes(r.gold_res) }}</pre></div>
            </div>
            <template v-if="compareRun">
              <div class="compare-detail-head">
                <strong>{{ compareLabel }}（{{ compareRun.run_id }}）</strong>
                <span v-if="cmpItem(r)" class="result-mark" :class="cmpItem(r)!.correct === null ? 'skip' : (cmpItem(r)!.correct ? 'ok' : 'bad')">
                  {{ cmpItem(r)!.correct === null ? '—' : (cmpItem(r)!.correct ? '✓' : '✗') }}
                </span>
                <span v-else class="eval-empty">该对比记录中未包含此题</span>
              </div>
              <template v-if="cmpItem(r)">
                <div class="detail-grid">
                  <div class="detail-block"><strong>{{ compareLabel }}预测 SQL</strong><pre>{{ cmpItem(r)!.pred_sql ?? '（生成失败）' }}</pre></div>
                  <div class="detail-block"><strong>{{ compareLabel }}预测结果</strong><pre>{{ fmtRes(cmpItem(r)!.pred_res) }}</pre></div>
                </div>
                <div v-if="cmpItem(r)!.gold_sql && cmpItem(r)!.gold_sql !== r.gold_sql" class="detail-grid">
                  <div class="detail-block"><strong>{{ compareLabel }} Gold SQL（与当前 run 不同）</strong><pre>{{ cmpItem(r)!.gold_sql }}</pre></div>
                </div>
              </template>
            </template>
          </div>
        </div>
      </div>

      <!-- 分页条 -->
      <div v-if="filtered.length" class="eval-pager">
        <span class="pager-info">{{ rangeText }} · 第 {{ page }} / {{ totalPages }} 页</span>
        <div class="pager-btns">
          <button class="btn" :disabled="page <= 1" @click="goPage(1)">首页</button>
          <button class="btn" :disabled="page <= 1" @click="goPage(page - 1)">上一页</button>
          <template v-for="(p, i) in pageList" :key="i">
            <span v-if="p === '…'" class="pager-gap">…</span>
            <button v-else class="btn pager-num" :class="{ active: p === page }" @click="goPage(p)">{{ p }}</button>
          </template>
          <button class="btn" :disabled="page >= totalPages" @click="goPage(page + 1)">下一页</button>
          <button class="btn" :disabled="page >= totalPages" @click="goPage(totalPages)">末页</button>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.eval-page { padding: 4px 0; }
.eval-section { margin-bottom: 28px; }
.eval-group-title { margin: 0 0 12px; font-size: 14px; color: var(--muted); font-weight: 600; }
.run-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 12px; }
.run-card { background: var(--panel); border: 1px solid var(--line-soft); border-radius: var(--radius); padding: 16px; cursor: pointer; transition: border-color .15s, box-shadow .15s; }
.run-card:hover { border-color: var(--primary); box-shadow: 0 4px 16px rgba(0,0,0,.08); }
.run-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.run-model { font-size: 12px; color: var(--muted); }
.run-time { font-size: 11px; color: var(--muted); }
.run-score { font-size: 30px; font-weight: 700; color: var(--primary); }
.run-meta { font-size: 12px; color: var(--ink-2); margin: 4px 0 10px; }
.run-diffs { display: flex; flex-wrap: wrap; gap: 6px; }
.diff-chip { font-size: 11px; padding: 2px 8px; border-radius: 20px; background: var(--primary-soft); color: var(--primary); }
.eval-empty { color: var(--muted); font-size: 13px; }
.eval-summary { display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0; }

/* 筛选工具栏 */
.eval-toolbar {
  display: flex; flex-wrap: wrap; align-items: center; gap: 10px;
  padding: 10px 12px; margin-bottom: 14px;
  border: 1px solid var(--line-soft); border-radius: var(--radius-sm); background: var(--panel);
}
.filter-field { display: inline-flex; align-items: center; gap: 6px; color: var(--muted); font-size: 12px; }
.filter-field select {
  height: 30px; max-width: 260px; padding: 0 8px;
  border: 1px solid var(--line); border-radius: 8px; background: var(--panel);
  color: var(--ink); font: 12px Inter, sans-serif; outline: none; cursor: pointer;
}
.filter-field select:hover { border-color: #d4d4d4; }
.filter-field select:focus { border-color: #c4c4c4; box-shadow: 0 0 0 3px rgba(0,0,0,.04); }
.filter-stat { margin-left: auto; color: var(--muted); font-size: 12px; }

.result-list { display: flex; flex-direction: column; gap: 8px; }
.result-item { background: var(--panel); border: 1px solid var(--line-soft); border-radius: 10px; overflow: hidden; }
.result-row { display: flex; align-items: center; gap: 12px; padding: 10px 16px; cursor: pointer; }
.result-row:hover { background: rgba(0,0,0,.03); }
.result-mark { width: 22px; height: 22px; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-size: 12px; flex: none; }
.result-mark.ok { background: #e6f7ef; color: #10a37f; }
.result-mark.bad { background: #fdecec; color: #e35d6a; }
.result-mark.skip { background: var(--line-soft); color: var(--muted); }
.result-qid { font-weight: 600; font-size: 13px; }
.result-db { color: var(--muted); font-size: 12px; }
.result-diff { font-size: 11px; padding: 2px 8px; border-radius: 20px; background: var(--line-soft); color: var(--muted); }
.result-err { margin-left: auto; font-size: 12px; color: #e35d6a; }
.cmp-chip { font-size: 11px; padding: 2px 8px; border-radius: 20px; white-space: nowrap; border: 1px dashed transparent; }
.cmp-chip.ok { background: #e6f7ef; color: #10a37f; }
.cmp-chip.bad { background: #fdecec; color: #e35d6a; }
.cmp-chip.skip { background: var(--line-soft); color: var(--muted); }
.cmp-chip.missing { background: transparent; color: var(--muted-2); border-color: var(--line); }
.diff-flag { font-size: 11px; padding: 2px 8px; border-radius: 20px; white-space: nowrap; font-weight: 600; }
.diff-flag.improved { background: #e6f7ef; color: #0b7a5c; }
.diff-flag.regressed { background: #fff1e6; color: #c2610c; }
.compare-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: -4px 0 14px; padding: 9px 12px; border: 1px solid var(--line-soft); border-radius: var(--radius-sm); background: var(--panel); font-size: 12px; }
.compare-title { font-weight: 600; color: var(--ink); margin-right: 4px; }
.cmp-pill { padding: 2px 9px; border-radius: 20px; font-size: 11px; }
.cmp-pill.ok { background: #e6f7ef; color: #10a37f; }
.cmp-pill.bad { background: #fdecec; color: #e35d6a; }
.cmp-pill.improved { background: #e6f7ef; color: #0b7a5c; }
.cmp-pill.regressed { background: #fff1e6; color: #c2610c; }
.cmp-pill.muted { background: var(--line-soft); color: var(--muted); }
.result-detail { border-top: 1px solid var(--line-soft); padding: 14px 16px; display: flex; flex-direction: column; gap: 12px; }
.compare-detail-head { display: flex; align-items: center; gap: 8px; padding-top: 10px; border-top: 1px dashed var(--line-soft); }
.compare-detail-head strong { font-size: 12px; color: var(--muted); }
.detail-block strong { display: block; font-size: 12px; color: var(--muted); margin-bottom: 6px; }
.detail-block p { margin: 0; font-size: 13px; color: var(--ink); line-height: 1.6; }
.detail-block pre { margin: 0; padding: 10px 12px; background: #f6f7f9; border-radius: 8px; font: 11px/1.6 'Cascadia Code', Consolas, monospace; white-space: pre-wrap; word-break: break-all; color: var(--ink); }
.detail-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }

/* 分页条 */
.eval-pager { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-top: 16px; }
.pager-info { color: var(--muted); font-size: 12px; }
.pager-btns { display: flex; align-items: center; gap: 4px; }
.pager-btns .btn { padding: 5px 10px; font-size: 12px; }
.pager-btns .btn:disabled { color: var(--muted-2); background: transparent; cursor: not-allowed; }
.pager-num { min-width: 32px; text-align: center; }
.pager-num.active, .pager-num.active:hover { border-color: var(--primary); background: var(--primary); color: #fff; }
.pager-gap { padding: 0 4px; color: var(--muted-2); font-size: 12px; }

@media (max-width: 760px) {
  .detail-grid { grid-template-columns: 1fr; }
  .filter-stat { margin-left: 0; width: 100%; }
}
</style>
