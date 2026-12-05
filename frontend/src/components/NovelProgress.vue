<script setup lang="ts">
import { uiText } from '../i18n'
import { onMounted, onUnmounted, ref } from 'vue'
import { api } from '../api'
const runs = ref<any[]>([])
let timer: ReturnType<typeof setTimeout> | undefined
let stopped = false
const names: Record<string, string> = {
  analysis: '全文分析',
  index: '人物与状态提取',
  refine: '全文精修',
}
const states: Record<string, string> = {
  running: '分段处理中',
  merging: '分层汇总中',
  complete: '全文处理完成',
  failed: '已停止，可重试',
  cancelled: '已取消，可继续',
}
async function refresh() {
  try {
    runs.value = (await api('/api/novel/progress')).runs
  } catch {
    /* Auth and connection status are handled by the application. */
  } finally {
    if (!stopped) timer = setTimeout(refresh, 3000)
  }
}
onMounted(refresh)
onUnmounted(() => {
  stopped = true
  clearTimeout(timer)
})
</script>
<template>
  <section v-if="runs.length" class="panel">
    <h3>{{ uiText('全文处理检查点') }}</h3>
    <article v-for="run in runs" :key="run.kind">
      <div class="section-head">
        <strong>{{ uiText(names[run.kind] || run.kind) }}</strong>
        <span class="pill">{{ uiText(states[run.status] || run.status) }}</span>
      </div>
      <progress
        :value="run.covered_chars"
        :max="run.source_length"
        :aria-label="names[run.kind] + uiText('原文覆盖率')"
      ></progress>
      <p>
        {{ uiText('原文覆盖') }} {{ run.covered_chars.toLocaleString() }} /
        {{ run.source_length.toLocaleString() }} {{ uiText('字 ·') }} {{ run.completed_chunks }}
        {{ uiText('个片段 · 复用') }} {{ run.cache_hits }}
        {{ uiText('次调用') }}
      </p>
      <p v-if="run.error" class="error">{{ run.error }}</p>
      <details>
        <summary>{{ uiText('查看已处理片段与摘要') }}</summary>
        <article v-for="segment in run.segments" :key="segment.start">
          <strong>{{ segment.start }}—{{ segment.end }} · {{ segment.chapter }}</strong>
          <p>{{ segment.summary }}</p>
        </article>
      </details>
    </article>
  </section>
</template>
