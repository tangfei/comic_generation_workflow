<script setup lang="ts">
import { uiText } from '../i18n'
import ModalDialog from './ModalDialog.vue'
import { computed, ref, watch } from 'vue'
import { api, action, notice } from '../api'
import NovelProgress from './NovelProgress.vue'
const resetting = ref(false)
async function resetAll() {
  pending.value = true
  try {
    if (await save()) {
      emit('submit', '/api/auto/start', { reset_generated: true })
      resetting.value = false
    }
  } finally {
    pending.value = false
  }
}
const props = defineProps<{ project: any; library: any; busy: boolean }>()
const emit = defineEmits<{ refresh: []; submit: [path: string, body: unknown]; manage: [] }>()
const title = ref(''),
  text = ref(''),
  tab = ref('source'),
  pending = ref(false),
  query = ref(''),
  page = ref(1),
  detail = ref<any>(),
  dirty = ref(false)
watch(
  () => props.project,
  (p) => {
    if (!dirty.value) {
      title.value = p.title
      text.value = p.novel_text || ''
    }
  },
  { immediate: true }
)
const filtered = computed(() =>
  (props.library.chunks || []).filter((r: any) => JSON.stringify(r).includes(query.value))
)
const pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / 20)))
const rows = computed(() =>
  filtered.value.slice(
    (Math.min(page.value, pages.value) - 1) * 20,
    Math.min(page.value, pages.value) * 20
  )
)
async function save() {
  const data = await action('/api/project/save', { title: title.value, novel_text: text.value })
  if (data) {
    dirty.value = false
    emit('refresh')
  }
  return !!data
}
async function run(path: string) {
  if (pending.value) return
  pending.value = true
  try {
    if (await save())
      emit('submit', path, path === '/api/analyze' ? { title: title.value, text: text.value } : {})
  } finally {
    pending.value = false
  }
}
async function upload(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0]
  if (!file) return
  pending.value = true
  try {
    const body = new FormData()
    body.append('file', file)
    text.value = (await api('/api/text/upload', body)).text
    dirty.value = true
    notice.value = '原文已载入，请保存或选择处理操作'
  } catch (e) {
    notice.value = String(e)
  } finally {
    pending.value = false
  }
}
</script>
<template>
  <div class="section-head">
    <div>
      <h2>{{ uiText('小说与连续性') }}</h2>
      <p>{{ project.title }} {{ uiText('· 管理原文、分析进度和全书连续性。') }}</p>
    </div>
    <button @click="emit('manage')">{{ uiText('分析与故事板 →') }}</button>
  </div>
  <div class="stat-grid novel-stats">
    <article class="panel">
      <span>{{ uiText('原文字数') }}</span>
      <strong>{{ text.length.toLocaleString() }}</strong>
    </article>
    <article class="panel">
      <span>{{ uiText('人物档案') }}</span>
      <strong>{{ project.characters.length }}</strong>
    </article>
    <article class="panel">
      <span>{{ uiText('场景档案') }}</span>
      <strong>{{ project.scenes.length }}</strong>
    </article>
    <article class="panel">
      <span>{{ uiText('连续性覆盖') }}</span>
      <strong>
        {{ Math.round(library.coverage * 100) }}
        <small>%</small>
      </strong>
    </article>
  </div>
  <div class="settings-tabs">
    <button :class="{ selected: tab === 'source' }" @click="tab = 'source'">
      {{ uiText('原文与导入') }}
    </button>
    <button :class="{ selected: tab === 'progress' }" @click="tab = 'progress'">
      {{ uiText('处理进度') }}
    </button>
    <button :class="{ selected: tab === 'continuity' }" @click="tab = 'continuity'">
      {{ uiText('连续性记录') }}
    </button>
  </div>
  <form v-if="tab === 'source'" class="panel form" @submit.prevent="save">
    <div class="section-head">
      <h3>{{ uiText('小说原文') }}</h3>
      <label class="button" :class="{ muted: busy }">
        {{ uiText('上传小说') }}
        <input type="file" accept=".txt,.md" hidden :disabled="busy || pending" @change="upload" />
      </label>
    </div>
    <label>
      {{ uiText('作品名称') }}
      <input v-model="title" :disabled="busy" required @input="dirty = true" />
    </label>
    <label>
      {{ uiText('正文') }}
      <textarea
        v-model="text"
        rows="15"
        :disabled="busy"
        @input="dirty = true"
        :placeholder="uiText('上传或粘贴小说全文')"
      />
    </label>
    <div class="actions">
      <span class="muted">
        {{ text.length.toLocaleString() }} {{ uiText('字 ·') }}
        {{ dirty ? uiText('有未保存修改') : uiText('已保存') }}
      </span>
      <button :disabled="busy || pending">{{ uiText('保存原文') }}</button>
    </div>
    <div class="novel-run-actions">
      <div>
        <strong>{{ uiText('从原文开始创作') }}</strong>
        <p>{{ uiText('整本小说自动分章，人物在全书统一管理，逐章生成故事板和分镜。') }}</p>
      </div>
      <div class="actions">
        <button
          type="button"
          :disabled="busy || pending || !text.trim()"
          @click="run('/api/novel/index')"
        >
          {{ uiText('提取人物与状态') }}
        </button>
        <button
          type="button"
          :disabled="busy || pending || !text.trim()"
          @click="run('/api/analyze')"
        >
          {{ uiText('全文内容分析') }}
        </button>
        <button
          type="button"
          class="primary"
          :disabled="busy || pending || !text.trim()"
          @click="run('/api/auto/start')"
        >
          {{ uiText('一键全流程') }}
        </button>
      </div>
    </div>
  </form>
  <NovelProgress v-if="tab === 'progress'" :key="project.id" />
  <template v-if="tab === 'continuity'">
    <div class="panel list-toolbar">
      <input
        :aria-label="uiText('搜索连续性记录')"
        v-model="query"
        @input="page = 1"
        :placeholder="uiText('搜索文本段、事件或人物')"
      />
    </div>
    <div class="panel table-scroll">
      <table class="task-table">
        <thead>
          <tr>
            <th>{{ uiText('文本段') }}</th>
            <th>{{ uiText('原文范围') }}</th>
            <th>{{ uiText('事件数') }}</th>
            <th>{{ uiText('操作') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(r, i) in rows" :key="r.number || i">
            <td>{{ uiText('第') }} {{ r.number }} {{ uiText('段') }}</td>
            <td>{{ r.offset }}—{{ r.end }}</td>
            <td>{{ r.events?.length || 0 }}</td>
            <td>
              <button @click="detail = r">{{ uiText('查看记录') }}</button>
            </td>
          </tr>
          <tr v-if="!rows.length">
            <td colspan="4" class="empty">
              {{ uiText('暂无连续性记录，请先提取人物与状态。') }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="actions">
      <span>
        {{ uiText('共') }} {{ filtered.length }} {{ uiText('段 · 第') }}
        {{ Math.min(page, pages) }} / {{ pages }} {{ uiText('页') }}
      </span>
      <button :disabled="page <= 1" @click="page--">{{ uiText('上一页') }}</button>
      <button :disabled="page >= pages" @click="page++">{{ uiText('下一页') }}</button>
    </div>
    <details v-if="library.conflicts?.length" class="panel">
      <summary>{{ uiText('待核对事项 ·') }} {{ library.conflicts.length }}</summary>
      <ul>
        <li v-for="(c, i) in library.conflicts" :key="i">{{ c }}</li>
      </ul>
    </details>
    <details v-if="library.plot_threads?.length" class="panel">
      <summary>{{ uiText('剧情与关系线索 ·') }} {{ library.plot_threads.length }}</summary>
      <ul>
        <li v-for="(t, i) in library.plot_threads" :key="i">{{ t }}</li>
      </ul>
    </details>
  </template>
  <ModalDialog :open="!!detail" class="editor-dialog" @close="detail = undefined">
    <template v-if="detail">
      <div class="section-head">
        <h3>{{ uiText('第') }} {{ detail.number }} {{ uiText('段连续性记录') }}</h3>
      </div>
      <article v-for="(event, i) in detail.events" :key="i" class="chapter-beat">
        <strong>{{ event.summary }}</strong>
        <blockquote>{{ event.evidence }}</blockquote>
      </article>
      <p v-if="!detail.events?.length">{{ uiText('本段暂无事件记录。') }}</p>
    </template>
  </ModalDialog>
  <ModalDialog :open="resetting" class="delete-task-dialog" @close="resetting = false">
    <h3>{{ uiText('清空当前作品并重新生成？') }}</h3>
    <p>
      {{ uiText('将清空当前作品的人物、状态、章节、分镜和生成历史，保留原文与项目设置。') }}
    </p>
    <button class="danger" :disabled="pending" @click="resetAll">
      {{ uiText('确认清空并重新生成') }}
    </button>
  </ModalDialog>
</template>
