<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api } from '../api'
import type { EvalRunDetail, EvalRunSummary } from '../types'

const runs = ref<EvalRunSummary[]>([])
const selectedRun = ref<EvalRunDetail | null>(null)
const expanded = ref<number | null>(null)

const baselineRuns = computed(() => runs.value.filter(r => r.mode === 'baseline'))
const oursRuns = computed(() => runs.value.filter(r => r.mode === 'ours'))

async function loadRuns() {
  runs.value = await api.listRuns().catch(() => [])
}

async function openRun(runId: string) {
  selectedRun.value = await api.getRun(runId).catch(() => null)
  expanded.value = null
}

function backToList() {
  selectedRun.value = null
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

      <div class="result-list">
        <div v-for="r in selectedRun.results" :key="r.question_id" class="result-item">
          <div class="result-row" @click="toggle(r.question_id)">
            <span class="result-mark" :class="r.correct === null ? 'skip' : (r.correct ? 'ok' : 'bad')"> {{ r.correct === null ? '—' : (r.correct ? '✓' : '✗') }} </span>
            <span class="result-qid">q{{ r.question_id }}</span>
            <span class="result-db">{{ r.db_id }}</span>
            <span class="result-diff">{{ r.difficulty }}</span>
            <span v-if="r.error" class="result-err">{{ r.error }}</span>
          </div>
          <div v-if="expanded === r.question_id" class="result-detail">
            <div class="detail-block"><strong>问题</strong><p>{{ r.question }}</p></div>
            <div class="detail-grid">
              <div class="detail-block"><strong>预测 SQL</strong><pre>{{ r.pred_sql ?? '（生成失败）' }}</pre></div>
              <div class="detail-block"><strong>Gold SQL</strong><pre>{{ r.gold_sql }}</pre></div>
            </div>
            <div class="detail-grid">
              <div class="detail-block"><strong>预测结果</strong><pre>{{ fmtRes(r.pred_res) }}</pre></div>
              <div class="detail-block"><strong>Gold 结果</strong><pre>{{ fmtRes(r.gold_res) }}</pre></div>
            </div>
          </div>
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
.eval-summary { display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0 20px; }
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
.result-detail { border-top: 1px solid var(--line-soft); padding: 14px 16px; display: flex; flex-direction: column; gap: 12px; }
.detail-block strong { display: block; font-size: 12px; color: var(--muted); margin-bottom: 6px; }
.detail-block p { margin: 0; font-size: 13px; color: var(--ink); line-height: 1.6; }
.detail-block pre { margin: 0; padding: 10px 12px; background: #f6f7f9; border-radius: 8px; font: 11px/1.6 'Cascadia Code', Consolas, monospace; white-space: pre-wrap; word-break: break-all; color: var(--ink); }
.detail-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
@media (max-width: 760px) { .detail-grid { grid-template-columns: 1fr; } }
</style>
