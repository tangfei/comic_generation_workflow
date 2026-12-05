<script setup lang="ts">
import { uiText } from '../i18n'
import { routeString } from '../route_context'
import ModalDialog from './ModalDialog.vue'
import { routeParams, setRouteParam } from '../route_context'
import PaginationBar from './PaginationBar.vue'
import { onMounted, onUnmounted, ref } from 'vue'
import { api, action, notice } from '../api'
defineProps<{ jobs?: any[] }>()
const emit = defineEmits<{ refresh: [] }>()
const data = ref<any>({ jobs: [], total: 0, pages: 1, active_count: 0 }),
  page = ref(1),
  pageSize = ref(20),
  status = routeString('status'),
  query = routeString('q'),
  selected = ref<any>(),
  deleting = ref<any>(),
  pending = ref(false)
const names: Record<string, string> = {
  queued: '等待中',
  running: '执行中',
  cancelling: '正在取消',
  cancelled: '已取消',
  done: '已完成',
  failed: '失败',
  partial: '部分完成',
}
function sampleFraction(job: any) {
  const image = job.image_progress
  if (!image || image.queued || typeof image.step !== 'number' || !(image.total > 0)) return null
  return Math.min(1, Math.max(0, image.step / image.total))
}
function displayProgress(job: any) {
  if (job.kind !== 'character_state' || job.state !== 'running') return job.progress
  const image = job.image_progress
  if (image?.stage === 'finalizing') return Math.max(job.progress, 0.97)
  const sampled = sampleFraction(job)
  return sampled === null ? job.progress : Math.max(job.progress, 0.2 + 0.74 * sampled)
}
let timer: ReturnType<typeof setTimeout>,
  stopped = false
async function load() {
  try {
    data.value = await api(
      '/api/jobs?' +
        new URLSearchParams({
          page: String(page.value),
          page_size: String(pageSize.value),
          status: status.value,
          q: query.value,
        })
    )
    page.value = data.value.page
    const requested = routeParams.value.get('task')
    if (requested && selected.value?.id !== requested)
      selected.value = await api('/api/jobs/' + requested + '/detail')
    if (selected.value) {
      selected.value = await api('/api/jobs/' + selected.value.id + '/detail')
    }
  } catch (e) {
    notice.value = String(e)
  }
}
async function poll() {
  await load()
  if (!stopped) timer = setTimeout(poll, 2000)
}
async function manage(job: any, op: string) {
  if (pending.value) return
  pending.value = true
  try {
    if (
      await action(
        op === 'retry'
          ? `/api/jobs/${job.id}/retry`
          : op === 'delete'
            ? `/api/jobs/${job.id}/delete`
            : `/api/job/${job.id}/cancel`
      )
    ) {
      if (op === 'delete') {
        deleting.value = undefined
        if (selected.value?.id === job.id) selected.value = undefined
      }
      await load()
      emit('refresh')
    }
  } finally {
    pending.value = false
  }
}
async function inspect(job: any) {
  try {
    selected.value = await api('/api/jobs/' + job.id + '/detail')
    setRouteParam('task', job.id)
  } catch (e) {
    notice.value = String(e)
  }
}
function closeDetail() {
  selected.value = undefined
  setRouteParam('task', '')
}
function chapterLink(project: string, chapter: string) {
  return '#chapters?' + new URLSearchParams({ project, chapter })
}
function changePage(value: number) {
  page.value = value
  void load()
}
function filter() {
  page.value = 1
  void load()
}
onMounted(poll)
onUnmounted(() => {
  stopped = true
  clearTimeout(timer)
})
</script>
<template>
  <div class="section-head">
    <div>
      <h2>{{ uiText('任务中心') }}</h2>
      <p>
        {{ uiText('独立资源可并行；同一模型或同一作品的数据依赖会等待。离开页面后任务继续。') }}
      </p>
    </div>
    <div class="actions">
      <span class="pill">{{ data.active_count }} {{ uiText('个待完成') }}</span>
      <button @click="action('/api/jobs/drain', { enabled: !data.draining }).then(load)">
        {{ data.draining ? uiText('恢复任务派发') : uiText('暂停任务派发') }}
      </button>
    </div>
  </div>
  <form class="actions panel" @submit.prevent="filter">
    <input
      v-model="query"
      :placeholder="uiText('搜索任务名称或编号')"
      :aria-label="uiText('搜索任务')"
    />
    <select v-model="status" :aria-label="uiText('任务状态')" @change="filter">
      <option value="">{{ uiText('全部状态') }}</option>
      <option v-for="(label, id) in names" :key="id" :value="id">{{ uiText(label) }}</option>
    </select>
    <button>{{ uiText('查询') }}</button>
    <button type="button" @click="load">{{ uiText('刷新') }}</button>
  </form>
  <div class="table-scroll panel">
    <table class="task-table task-center-table">
      <thead>
        <tr>
          <th>{{ uiText('任务 / 编号') }}</th>
          <th>{{ uiText('状态 / 资源') }}</th>
          <th>{{ uiText('进度与等待原因') }}</th>
          <th>{{ uiText('创建 / 耗时') }}</th>
          <th>{{ uiText('操作') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="job in data.jobs" :key="job.id">
          <td>
            <button class="task-title" @click="inspect(job)">{{ job.title }}</button>
            <small>{{ job.id }} · {{ job.project_id }}</small>
          </td>
          <td>
            <span class="pill" :class="job.state">{{ uiText(names[job.state]) }}</span>
            <small>
              {{ job.resources?.join(' + ') || job.lane || uiText('模型') }}
              <template v-if="job.queue_position">
                {{ uiText('· 第') }}{{ job.queue_position }}位
              </template>
            </small>
          </td>
          <td>
            <progress
              :value="displayProgress(job)"
              max="1"
              :aria-label="job.title + uiText('进度')"
            />
            <p>{{ uiText(job.message) }}</p>
            <template v-if="job.image_progress">
              <small>
                {{ job.image_progress.message }}
                <template v-if="sampleFraction(job) !== null">
                  · {{ job.image_progress.step }}/{{ job.image_progress.total }}
                  {{ uiText('步') }}
                </template>
              </small>
              <progress
                v-if="job.kind !== 'character_state' && sampleFraction(job) !== null"
                :value="sampleFraction(job) ?? 0"
                max="1"
                :aria-label="uiText('当前图片采样进度')"
              />
            </template>
          </td>
          <td>
            {{ new Date(job.created * 1000).toLocaleString() }}
            <small>{{ Math.round(job.elapsed) }} {{ uiText('秒') }}</small>
          </td>
          <td>
            <div class="actions">
              <button @click="inspect(job)">{{ uiText('详情') }}</button>
              <button
                v-if="['queued', 'running'].includes(job.state)"
                :disabled="pending"
                @click="manage(job, 'cancel')"
              >
                {{ uiText('取消') }}
              </button>
              <button
                v-if="['partial', 'failed', 'cancelled'].includes(job.state)"
                :disabled="pending"
                @click="manage(job, 'retry')"
              >
                {{ job.state === 'partial' ? uiText('重试失败项') : uiText('重试') }}
              </button>
              <button
                class="danger"
                v-if="['done', 'partial', 'failed', 'cancelled'].includes(job.state)"
                :disabled="pending"
                @click="deleting = job"
              >
                {{ uiText('删除记录') }}
              </button>
            </div>
          </td>
        </tr>
        <tr v-if="!data.jobs.length">
          <td colspan="5">{{ uiText('没有匹配的任务') }}</td>
        </tr>
      </tbody>
    </table>
  </div>
  <PaginationBar
    v-model:page="page"
    v-model:page-size="pageSize"
    :total="data.total"
    :pages="data.pages"
    @change="load"
  />
  <ModalDialog :open="!!selected" class="editor-dialog task-detail-dialog" @close="closeDetail()">
    <section v-if="selected">
      <div class="section-head">
        <h3>{{ selected.title }}</h3>
      </div>
      <p>{{ uiText(selected.message) }}</p>
      <p v-if="selected.retry_count" class="muted">
        {{ uiText('已重试') }} {{ selected.retry_count }}
        {{ uiText('次 · 使用同一任务编号') }}
      </p>
      <ul v-if="selected.result?.failed_items?.length">
        <li v-for="item in selected.result.failed_items" :key="item.id || item.state_id">
          <a
            v-if="selected.result.book_id && item.id"
            :href="chapterLink(selected.result.book_id, item.id)"
            @click="closeDetail()"
          >
            {{ item.name }}
          </a>
          <strong v-else>{{ item.name }}</strong>
          · {{ item.error }}
        </li>
      </ul>
      <pre v-if="selected.result?.prompt">{{ selected.result.prompt }}</pre>
      <p class="error" v-if="selected.error">{{ selected.error }}</p>
      <a
        v-for="file in selected.result?.downloads || []"
        :key="file.path"
        class="button"
        :href="file.url"
        download
      >
        {{ uiText('下载') }} {{ file.name }}
      </a>
      <p v-for="w in selected.result?.warnings || []" :key="w">{{ w }}</p>
    </section>
  </ModalDialog>
  <ModalDialog :open="!!deleting" class="delete-task-dialog" @close="deleting = undefined">
    <h3>{{ uiText('删除这条任务记录？') }}</h3>

    <div class="actions">
      <button class="danger" :disabled="pending" @click="manage(deleting, 'delete')">
        {{ uiText('确认删除') }}
      </button>
    </div>
  </ModalDialog>
</template>
