<script setup lang="ts">
withDefaults(defineProps<{ copied?: boolean; title?: string }>(), {
  copied: false,
  title: '复制',
})

const emit = defineEmits<{ click: [MouseEvent] }>()
</script>

<template>
  <button
    type="button"
    class="copy-icon-btn"
    :class="{ copied }"
    :title="copied ? '已复制' : title"
    :aria-label="title"
    @click="emit('click', $event)"
  >
    <svg v-if="!copied" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
      <rect x="9" y="9" width="11" height="11" rx="2.5" />
      <path d="M6.5 15H5.5A1.5 1.5 0 0 1 4 13.5v-9A1.5 1.5 0 0 1 5.5 3h9A1.5 1.5 0 0 1 16 4.5v1" />
    </svg>
    <svg v-else viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
      <path d="M5 12.5 10 17.5 19 7" />
    </svg>
  </button>
</template>

<style scoped>
.copy-icon-btn {
  position: absolute;
  right: 6px;
  bottom: 6px;
  width: 22px;
  height: 22px;
  padding: 0;
  display: grid;
  place-items: center;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: var(--panel);
  color: var(--muted);
  cursor: pointer;
  opacity: .85;
  transition: opacity .15s, color .15s, border-color .15s, background .15s;
}
.copy-icon-btn svg { width: 13px; height: 13px; }
.copy-icon-btn:hover { opacity: 1; color: var(--ink); border-color: #c4c4c4; background: #fff; }
.copy-icon-btn.copied { opacity: 1; color: #10a37f; border-color: #10a37f; background: #f2fbf7; }
</style>
