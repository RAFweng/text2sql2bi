<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { api } from '../api'
import CopyButton from './CopyButton.vue'
import type { Metric, MetricInput, Semantic, SemanticInput, SemanticKind } from '../types'

const tab = ref<'semantic' | 'metric'>('semantic')
const semantics = ref<Semantic[]>([])
const metrics = ref<Metric[]>([])
const loading = ref(false)
const error = ref('')

const semSearch = ref('')
const semKind = ref<'all' | SemanticKind>('all')
const metSearch = ref('')

// ── 弹窗状态 ──────────────────────────────────────────────
const modalOpen = ref(false)
const editingId = ref<number | null>(null)   // null = 新增
const semForm = reactive<{ kind: SemanticKind; table_name: string; column_name: string; name: string; content: string; aliases: string; enabled: boolean }>({
  kind: 'column', table_name: '', column_name: '', name: '', content: '', aliases: '', enabled: true,
})
const metForm = reactive<{ name: string; description: string; formula_nl: string; formula_sql: string; aggregation: string; dimensions: string; unit: string; aliases: string; enabled: boolean }>({
  name: '', description: '', formula_nl: '', formula_sql: '', aggregation: '', dimensions: '', unit: '', aliases: '', enabled: true,
})

const KIND_LABEL: Record<SemanticKind, string> = { table: '表', column: '列', rule: '规则' }

// ── 长文本悬浮提示 ────────────────────────────────────────
const tip = ref<{ text: string; left: number; top: number } | null>(null)

function showTip(e: MouseEvent, text: string | null | undefined) {
  if (!text) return
  const el = e.currentTarget as HTMLElement
  // 未溢出（未被截断）就不弹
  const clamped = el.getAttribute('data-clamp') === 'true'
  const overflow = clamped
    ? el.scrollHeight > el.clientHeight + 1
    : el.scrollWidth > el.clientWidth + 1
  if (!overflow) return
  const rect = el.getBoundingClientRect()
  const maxW = 460
  const left = Math.max(12, Math.min(rect.left, window.innerWidth - maxW - 12))
  let top = rect.bottom + 8
  if (top + 220 > window.innerHeight - 12) top = Math.max(12, rect.top - 220 - 8)
  tip.value = { text, left, top }
}

function hideTip() {
  tip.value = null
}

// ── 内容复制 ────────────────────────────────────────────
const copiedKey = ref<string | null>(null)
let copyTimer: number | undefined

async function copyText(key: string, text: string | null | undefined) {
  if (!text) return
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text)
    } else {
      const ta = document.createElement('textarea')
      ta.value = text
      ta.style.position = 'fixed'
      ta.style.opacity = '0'
      document.body.appendChild(ta)
      ta.select()
      document.execCommand('copy')
      document.body.removeChild(ta)
    }
    copiedKey.value = key
    window.clearTimeout(copyTimer)
    copyTimer = window.setTimeout(() => { copiedKey.value = null }, 1200)
  } catch {
    error.value = '复制失败，请手动选择文本复制'
  }
}

const filteredSemantics = computed(() => {
  const kw = semSearch.value.trim().toLowerCase()
  return semantics.value.filter(s =>
    (semKind.value === 'all' || s.kind === semKind.value) &&
    (!kw || s.name.toLowerCase().includes(kw) || s.content.toLowerCase().includes(kw) || (s.table_name || '').toLowerCase().includes(kw)),
  )
})

const filteredMetrics = computed(() => {
  const kw = metSearch.value.trim().toLowerCase()
  return metrics.value.filter(m =>
    !kw || m.name.toLowerCase().includes(kw) || m.description.toLowerCase().includes(kw) || m.formula_nl.toLowerCase().includes(kw),
  )
})

function splitList(v: string): string[] {
  return v.split(/[,，]/).map(x => x.trim()).filter(Boolean)
}

async function load() {
  loading.value = true
  try {
    const [s, m] = await Promise.all([api.semanticList(), api.metricList()])
    semantics.value = s
    metrics.value = m
  } catch (e) {
    error.value = e instanceof Error ? e.message : '加载失败'
  } finally {
    loading.value = false
  }
}

// ── 语义层 增改删 ────────────────────────────────────────
function openSemanticCreate() {
  editingId.value = null
  Object.assign(semForm, { kind: 'column', table_name: '', column_name: '', name: '', content: '', aliases: '', enabled: true })
  modalOpen.value = true
}

function openSemanticEdit(s: Semantic) {
  editingId.value = s.id
  Object.assign(semForm, {
    kind: s.kind, table_name: s.table_name ?? '', column_name: s.column_name ?? '',
    name: s.name, content: s.content, aliases: (s.aliases || []).join(', '), enabled: s.enabled,
  })
  modalOpen.value = true
}

async function saveSemantic() {
  const body: SemanticInput = {
    kind: semForm.kind,
    table_name: semForm.table_name.trim() || null,
    column_name: semForm.column_name.trim() || null,
    name: semForm.name.trim(),
    content: semForm.content.trim(),
    aliases: splitList(semForm.aliases),
    enabled: semForm.enabled,
  }
  if (!body.content) { error.value = '内容不能为空'; return }
  try {
    if (editingId.value == null) await api.semanticCreate(body)
    else await api.semanticUpdate(editingId.value, body)
    modalOpen.value = false
    await load()
  } catch (e) { error.value = e instanceof Error ? e.message : '保存失败' }
}

async function removeSemantic(s: Semantic) {
  if (!window.confirm(`确定删除语义「${s.name}」吗？`)) return
  await api.semanticDelete(s.id)
  await load()
}

// ── 指标层 增改删 ────────────────────────────────────────
function openMetricCreate() {
  editingId.value = null
  Object.assign(metForm, { name: '', description: '', formula_nl: '', formula_sql: '', aggregation: '', dimensions: '', unit: '', aliases: '', enabled: true })
  modalOpen.value = true
}

function openMetricEdit(m: Metric) {
  editingId.value = m.id
  Object.assign(metForm, {
    name: m.name, description: m.description, formula_nl: m.formula_nl, formula_sql: m.formula_sql ?? '',
    aggregation: m.aggregation ?? '', dimensions: (m.dimensions || []).join(', '), unit: m.unit ?? '',
    aliases: (m.aliases || []).join(', '), enabled: m.enabled,
  })
  modalOpen.value = true
}

async function saveMetric() {
  const body: MetricInput = {
    name: metForm.name.trim(),
    description: metForm.description.trim(),
    formula_nl: metForm.formula_nl.trim(),
    formula_sql: metForm.formula_sql.trim() || null,
    aggregation: metForm.aggregation.trim() || null,
    dimensions: splitList(metForm.dimensions),
    unit: metForm.unit.trim() || null,
    aliases: splitList(metForm.aliases),
    enabled: metForm.enabled,
  }
  if (!body.name || !body.formula_nl) { error.value = '指标名与自然语言口径不能为空'; return }
  try {
    if (editingId.value == null) await api.metricCreate(body)
    else await api.metricUpdate(editingId.value, body)
    modalOpen.value = false
    await load()
  } catch (e) { error.value = e instanceof Error ? e.message : '保存失败' }
}

async function removeMetric(m: Metric) {
  if (!window.confirm(`确定删除指标「${m.name}」吗？`)) return
  await api.metricDelete(m.id)
  await load()
}

onMounted(load)
</script>

<template>
  <div class="semantic-page">
    <div class="page-title-row">
      <div>
        <p class="eyebrow">语义与指标</p>
        <h2>语义层 / 指标层</h2>
        <p>维护字段口径、业务规则与指标公式。保存后即时写入 PostgreSQL 与 Qdrant，供 SQL 生成时检索拼接。</p>
      </div>
      <button class="btn" @click="load">{{ loading ? '加载中…' : '刷新' }}</button>
    </div>

    <p v-if="error" class="notice">{{ error }}</p>

    <div class="tab-bar">
      <button :class="{ active: tab === 'semantic' }" @click="tab = 'semantic'">语义层（{{ semantics.length }}）</button>
      <button :class="{ active: tab === 'metric' }" @click="tab = 'metric'">指标层（{{ metrics.length }}）</button>
    </div>

    <!-- 语义层 -->
    <template v-if="tab === 'semantic'">
      <div class="toolbar">
        <input v-model="semSearch" class="search" placeholder="搜索名称 / 内容 / 表名" />
        <select v-model="semKind">
          <option value="all">全部类型</option>
          <option value="table">表</option>
          <option value="column">列</option>
          <option value="rule">规则</option>
        </select>
        <button class="btn btn-primary" @click="openSemanticCreate">＋ 新增语义</button>
        <span class="count">{{ filteredSemantics.length }} 条</span>
      </div>

      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>类型</th><th>表</th><th>列</th><th>名称</th><th>内容</th><th>别名</th><th>启用</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="s in filteredSemantics" :key="s.id">
              <td class="kind-cell"><span class="kind-badge">{{ KIND_LABEL[s.kind] }}</span></td>
              <td><div class="ellipsis" @mouseenter="showTip($event, s.table_name)" @mouseleave="hideTip">{{ s.table_name ?? '—' }}</div></td>
              <td><div class="ellipsis" @mouseenter="showTip($event, s.column_name)" @mouseleave="hideTip">{{ s.column_name ?? '—' }}</div></td>
              <td class="strong"><div class="ellipsis" @mouseenter="showTip($event, s.name)" @mouseleave="hideTip">{{ s.name || '—' }}</div></td>
              <td class="content-cell">
                <div class="cell-flex">
                  <div class="clamp-text" data-clamp="true" @mouseenter="showTip($event, s.content)" @mouseleave="hideTip">{{ s.content }}</div>
                  <CopyButton :copied="copiedKey === `sem-${s.id}`" title="复制内容" @click="copyText(`sem-${s.id}`, s.content)" />
                </div>
              </td>
              <td><div class="ellipsis" @mouseenter="showTip($event, (s.aliases || []).join(', '))" @mouseleave="hideTip">{{ (s.aliases || []).join(', ') || '—' }}</div></td>
              <td>{{ s.enabled ? '✓' : '✗' }}</td>
              <td class="ops">
                <button @click="openSemanticEdit(s)">编辑</button>
                <button class="danger" @click="removeSemantic(s)">删除</button>
              </td>
            </tr>
            <tr v-if="!filteredSemantics.length"><td colspan="8" class="empty">暂无数据</td></tr>
          </tbody>
        </table>
      </div>
    </template>

    <!-- 指标层 -->
    <template v-else>
      <div class="toolbar">
        <input v-model="metSearch" class="search" placeholder="搜索名称 / 描述 / 口径" />
        <button class="btn btn-primary" @click="openMetricCreate">＋ 新增指标</button>
        <span class="count">{{ filteredMetrics.length }} 条</span>
      </div>

      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>名称</th><th>描述</th><th>口径（NL）</th><th>口径（SQL）</th><th>聚合</th><th>维度</th><th>单位</th><th>启用</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="m in filteredMetrics" :key="m.id">
              <td class="strong"><div class="ellipsis" @mouseenter="showTip($event, m.name)" @mouseleave="hideTip">{{ m.name }}</div></td>
              <td class="content-cell">
                <div class="cell-flex">
                  <div class="clamp-text" data-clamp="true" @mouseenter="showTip($event, m.description)" @mouseleave="hideTip">{{ m.description || '—' }}</div>
                  <CopyButton v-if="m.description" :copied="copiedKey === `met-desc-${m.id}`" title="复制描述" @click="copyText(`met-desc-${m.id}`, m.description)" />
                </div>
              </td>
              <td class="content-cell">
                <div class="cell-flex">
                  <div class="clamp-text" data-clamp="true" @mouseenter="showTip($event, m.formula_nl)" @mouseleave="hideTip">{{ m.formula_nl }}</div>
                  <CopyButton :copied="copiedKey === `met-nl-${m.id}`" title="复制口径" @click="copyText(`met-nl-${m.id}`, m.formula_nl)" />
                </div>
              </td>
              <td class="content-cell mono">
                <div class="cell-flex">
                  <div class="clamp-text" data-clamp="true" @mouseenter="showTip($event, m.formula_sql)" @mouseleave="hideTip">{{ m.formula_sql || '—' }}</div>
                  <CopyButton v-if="m.formula_sql" :copied="copiedKey === `met-sql-${m.id}`" title="复制 SQL 片段" @click="copyText(`met-sql-${m.id}`, m.formula_sql)" />
                </div>
              </td>
              <td><div class="ellipsis" @mouseenter="showTip($event, m.aggregation)" @mouseleave="hideTip">{{ m.aggregation ?? '—' }}</div></td>
              <td><div class="ellipsis" @mouseenter="showTip($event, (m.dimensions || []).join(', '))" @mouseleave="hideTip">{{ (m.dimensions || []).join(', ') || '—' }}</div></td>
              <td><div class="ellipsis" @mouseenter="showTip($event, m.unit)" @mouseleave="hideTip">{{ m.unit ?? '—' }}</div></td>
              <td>{{ m.enabled ? '✓' : '✗' }}</td>
              <td class="ops">
                <button @click="openMetricEdit(m)">编辑</button>
                <button class="danger" @click="removeMetric(m)">删除</button>
              </td>
            </tr>
            <tr v-if="!filteredMetrics.length"><td colspan="9" class="empty">暂无数据</td></tr>
          </tbody>
        </table>
      </div>
    </template>

    <!-- 弹窗 -->
    <div v-if="modalOpen" class="modal-mask" @click.self="modalOpen = false">
      <div class="modal">
        <h3>{{ tab === 'semantic' ? (editingId == null ? '新增语义' : '编辑语义') : (editingId == null ? '新增指标' : '编辑指标') }}</h3>

        <!-- 语义表单 -->
        <div v-if="tab === 'semantic'" class="form">
          <label>类型
            <select v-model="semForm.kind">
              <option value="table">表</option>
              <option value="column">列</option>
              <option value="rule">规则</option>
            </select>
          </label>
          <div class="form-row">
            <label>表名<input v-model="semForm.table_name" placeholder="table_name（可空）" /></label>
            <label>列名<input v-model="semForm.column_name" placeholder="column_name（可空）" /></label>
          </div>
          <label>名称<input v-model="semForm.name" placeholder="展示名 / 列名" /></label>
          <label>内容<textarea v-model="semForm.content" rows="4" placeholder="语义描述 / 取值说明 / 业务规则" /></label>
          <label>别名（逗号分隔）<input v-model="semForm.aliases" placeholder="synonym1, synonym2" /></label>
          <label class="inline"><input type="checkbox" v-model="semForm.enabled" /> 启用</label>
        </div>

        <!-- 指标表单 -->
        <div v-else class="form">
          <label>指标名<input v-model="metForm.name" placeholder="如：免费餐食率" /></label>
          <label>业务描述<input v-model="metForm.description" placeholder="指标是什么" /></label>
          <label>口径（自然语言）<input v-model="metForm.formula_nl" placeholder="如：免费餐食数 ÷ 在校人数" /></label>
          <label>口径（SQL 片段）<input v-model="metForm.formula_sql" placeholder="可空，如 SUM(free)/SUM(enroll)" /></label>
          <div class="form-row">
            <label>聚合
              <select v-model="metForm.aggregation">
                <option value="">无</option>
                <option value="sum">sum</option>
                <option value="count">count</option>
                <option value="countDistinct">countDistinct</option>
                <option value="avg">avg</option>
                <option value="min">min</option>
                <option value="max">max</option>
                <option value="ratio">ratio</option>
              </select>
            </label>
            <label>单位<input v-model="metForm.unit" placeholder="元 / % / 人" /></label>
          </div>
          <label>维度（逗号分隔）<input v-model="metForm.dimensions" placeholder="dim1, dim2" /></label>
          <label>别名（逗号分隔）<input v-model="metForm.aliases" placeholder="alias1, alias2" /></label>
          <label class="inline"><input type="checkbox" v-model="metForm.enabled" /> 启用</label>
        </div>

        <div class="modal-actions">
          <button class="btn" @click="modalOpen = false">取消</button>
          <button class="btn btn-primary" @click="tab === 'semantic' ? saveSemantic() : saveMetric()">保存</button>
        </div>
      </div>
    </div>

    <!-- 长文本悬浮全文 -->
    <Teleport to="body">
      <div v-if="tip" class="hover-tip" :style="{ left: tip.left + 'px', top: tip.top + 'px' }">{{ tip.text }}</div>
    </Teleport>
  </div>
</template>

<style scoped>
.semantic-page { padding: 4px 0; }
.tab-bar { display: flex; gap: 8px; margin: 16px 0 14px; border-bottom: 1px solid var(--line-soft); }
.tab-bar button { padding: 8px 14px; background: none; border: none; border-bottom: 2px solid transparent; cursor: pointer; color: var(--muted); font-size: 14px; font-weight: 600; }
.tab-bar button.active { color: var(--ink); border-bottom-color: var(--primary); }
.toolbar { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }
.toolbar .search { flex: 1; max-width: 360px; height: 32px; padding: 0 10px; border: 1px solid var(--line); border-radius: 8px; outline: none; }
.toolbar select { height: 32px; padding: 0 8px; border: 1px solid var(--line); border-radius: 8px; background: var(--panel); }
.toolbar .count { margin-left: auto; color: var(--muted); font-size: 12px; }
.table-wrap { background: var(--panel); border: 1px solid var(--line-soft); border-radius: var(--radius); overflow: auto; max-height: 62vh; }
.table-wrap table { width: 100%; border-collapse: collapse; font-size: 13px; }
.table-wrap th, .table-wrap td { padding: 9px 12px; text-align: left; border-bottom: 1px solid var(--line-soft); vertical-align: top; }
.table-wrap th { position: sticky; top: 0; background: #fafbfc; color: var(--muted); font-weight: 600; font-size: 12px; white-space: nowrap; }
.table-wrap td.strong { font-weight: 600; color: var(--ink); }
.table-wrap td.content-cell { position: relative; max-width: 360px; padding-right: 34px; white-space: normal; word-break: break-word; color: var(--ink-2); }
.table-wrap td.mono { font-family: Consolas, monospace; font-size: 12px; }
.ellipsis { max-width: 180px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.cell-flex { display: block; }
.clamp-text { max-width: 300px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; word-break: break-word; white-space: pre-wrap; }
.hover-tip { position: fixed; z-index: 200; max-width: 460px; max-height: 55vh; overflow: auto; padding: 10px 12px; border-radius: 8px; background: #1f2329; color: #fff; font-size: 12px; line-height: 1.6; white-space: pre-wrap; word-break: break-word; box-shadow: 0 6px 20px rgba(0,0,0,.22); pointer-events: none; }
.table-wrap td.empty { text-align: center; color: var(--muted); padding: 24px; }
.kind-cell { white-space: nowrap; width: 1%; }
.kind-badge { display: inline-block; font-size: 11px; padding: 2px 8px; border-radius: 20px; background: var(--primary-soft); color: var(--primary); white-space: nowrap; }
.ops { white-space: nowrap; }
.ops button { margin-right: 6px; padding: 3px 8px; border: 1px solid var(--line); border-radius: 6px; background: transparent; cursor: pointer; font-size: 12px; }
.ops button.danger { color: #e35d6a; }
.ops button.danger:hover { border-color: #e35d6a; }

.modal-mask { position: fixed; inset: 0; background: rgba(0,0,0,.4); display: flex; align-items: center; justify-content: center; z-index: 100; }
.modal { width: 560px; max-width: 92vw; max-height: 84vh; overflow: auto; background: var(--panel); border-radius: 12px; padding: 20px; }
.modal h3 { margin: 0 0 16px; }
.form { display: flex; flex-direction: column; gap: 12px; }
.form label { display: flex; flex-direction: column; gap: 5px; font-size: 12px; color: var(--muted); }
.form label.inline { flex-direction: row; align-items: center; gap: 8px; color: var(--ink); }
.form input, .form textarea, .form select { padding: 8px 10px; border: 1px solid var(--line); border-radius: 8px; font-size: 13px; outline: none; background: #fff; }
.form-row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.modal-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 18px; }
@media (max-width: 760px) { .form-row { grid-template-columns: 1fr; } }
</style>
