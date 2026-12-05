<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { api, notice } from '../api'
import { locale, uiText } from '../i18n'
import { replaceRouteParams } from '../route_context'

interface LogEntry {
  sequence: number
  time: number
  level: string
  message: string
}
interface LogSnapshot {
  started_at: number
  capacity: number
  records: LogEntry[]
}

const terminal = ref<HTMLElement>()
const snapshot = ref<LogSnapshot>()
const auto = ref(true)
const query = ref('')
const level = ref('')
const error = ref(false)
const pending = ref(false)
let timer: ReturnType<typeof setTimeout> | undefined
let stopped = false

const rows = computed(() => {
  const term = query.value.trim().toLowerCase()
  return (snapshot.value?.records ?? []).filter(
    (row) => (!level.value || row.level === level.value) && row.message.toLowerCase().includes(term)
  )
})

function atBottom() {
  const el = terminal.value
  return !el || el.scrollHeight - el.scrollTop - el.clientHeight < 32
}

function jumpToLatest() {
  const el = terminal.value
  if (el) el.scrollTop = el.scrollHeight
}

async function load() {
  if (stopped || pending.value) return
  const follow = atBottom()
  pending.value = true
  try {
    const result = await api<LogSnapshot>('/api/logs?limit=2000')
    if (stopped) return
    const changedSession = snapshot.value?.started_at !== result.started_at
    snapshot.value = result
    error.value = false
    if (follow || changedSession) {
      await nextTick()
      jumpToLatest()
    }
  } catch {
    error.value = true
  } finally {
    pending.value = false
  }
}

async function poll() {
  if (auto.value && !document.hidden) await load()
  if (!stopped) timer = setTimeout(poll, 3000)
}

function toggleAuto() {
  auto.value = !auto.value
  if (auto.value) void load()
}

function clock(t: number) {
  return new Date(t * 1000).toLocaleTimeString(locale.value, { hour12: false })
}

async function copyVisible() {
  try {
    const text = rows.value
      .map((row) => '[' + clock(row.time) + '] ' + row.level + ' ' + row.message)
      .join('\n')
    await navigator.clipboard.writeText(text)
    notice.value = '已复制日志'
  } catch {
    notice.value = '复制失败'
  }
}

onMounted(() => {
  replaceRouteParams({ page: '', page_size: '' })
  void poll()
})
onUnmounted(() => {
  stopped = true
  clearTimeout(timer)
})
</script>

<template>
  <div class="section-head">
    <div>
      <h2>{{ uiText('当前运行日志') }}</h2>
      <p>{{ uiText('此处显示漫画服务自本次启动以来保留的日志。') }}</p>
    </div>
    <div class="actions">
      <button type="button" :aria-pressed="!auto" @click="toggleAuto">
        {{ uiText(auto ? '暂停刷新' : '继续刷新') }}
      </button>
      <button type="button" :disabled="pending" @click="load">
        {{ uiText('刷新日志') }}
      </button>
    </div>
  </div>
  <div class="panel list-toolbar">
    <input
      type="search"
      v-model="query"
      :aria-label="uiText('搜索日志')"
      :placeholder="uiText('搜索日志内容')"
    />
    <select v-model="level" :aria-label="uiText('日志级别')">
      <option value="">{{ uiText('全部级别') }}</option>
      <option v-for="entry in ['INFO', 'WARNING', 'ERROR', 'CRITICAL']" :key="entry">
        {{ entry }}
      </option>
    </select>
  </div>
  <section class="log-terminal" :aria-label="uiText('当前运行日志')">
    <header class="log-terminal-bar">
      <span class="log-connection" :class="{ disconnected: error }">
        {{ uiText(error ? '暂未连接' : auto ? '实时跟随' : '已停止跟随') }}
      </span>
      <time v-if="snapshot?.started_at">
        {{ uiText('本次启动') }} ·
        {{ new Date(snapshot.started_at * 1000).toLocaleString(locale) }}
      </time>
      <div class="actions">
        <button type="button" :disabled="!rows.length" @click="copyVisible">
          {{ uiText('复制可见日志') }}
        </button>
        <button type="button" :disabled="!rows.length" @click="jumpToLatest">
          {{ uiText('跳到最新') }}
        </button>
      </div>
    </header>
    <div
      ref="terminal"
      class="log-terminal-output"
      tabindex="0"
      :aria-label="uiText('当前运行日志')"
    >
      <div
        v-for="row in rows"
        :key="row.sequence"
        class="log-terminal-line"
        :data-level="row.level"
      >
        <time>{{ clock(row.time) }}</time>
        <span class="log-severity">{{ row.level }}</span>
        <span class="log-terminal-message">{{ row.message }}</span>
      </div>
      <p v-if="!rows.length" class="log-terminal-empty">
        {{
          uiText(
            error
              ? '暂未连接'
              : !snapshot
                ? '正在加载日志…'
                : snapshot.records.length
                  ? '暂无匹配日志'
                  : '当前进程尚未记录日志'
          )
        }}
      </p>
    </div>
    <footer class="log-terminal-footer">
      {{ uiText('{count} 条日志', { count: rows.length }) }}
      <span v-if="snapshot && snapshot.records.length >= snapshot.capacity">
        / {{ snapshot.capacity }}
      </span>
    </footer>
  </section>
</template>
