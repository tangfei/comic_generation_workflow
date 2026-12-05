<script setup lang="ts">
import { uiText } from '../i18n'
import { routeString } from '../route_context'
import PaginationBar from './PaginationBar.vue'
import ModalDialog from './ModalDialog.vue'
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { action, api, notice } from '../api'
const props = defineProps<{ projectTitle: string; projectId: string; busy: boolean }>()
const emit = defineEmits<{ submit: [path: string, body: unknown] }>()
const deleting = ref<any>(),
  deletingBusy = ref(false)
async function remove() {
  if (!deleting.value || deletingBusy.value) return
  deletingBusy.value = true
  try {
    if (await action('/api/export/delete', { path: deleting.value.path })) {
      deleting.value = undefined
      await load()
    }
  } finally {
    deletingBusy.value = false
  }
}
const items = ref<any[]>([]),
  query = routeString('q'),
  kind = ref(''),
  order = ref('desc'),
  page = ref(1)
let timer: ReturnType<typeof setTimeout>,
  stopped = false
const filtered = computed(() =>
  items.value
    .filter(
      (r) =>
        (!kind.value || r.kind === kind.value) &&
        (r.name + ' ' + r.group).toLowerCase().includes(query.value.toLowerCase())
    )
    .sort((a, b) => (order.value === 'desc' ? b.modified - a.modified : a.modified - b.modified))
)
const pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize.value)))
const rows = computed(() =>
  filtered.value.slice(
    (Math.min(page.value, pages.value) - 1) * pageSize.value,
    Math.min(page.value, pages.value) * pageSize.value
  )
)
async function load() {
  try {
    items.value =
      (await api('/api/export/list?project_id=' + encodeURIComponent(props.projectId))).downloads ||
      []
  } catch (e) {
    notice.value = String(e)
  }
}
async function poll() {
  await load()
  if (!stopped) timer = setTimeout(poll, 5000)
}
function bytes(n: number) {
  return n > 1048576 ? (n / 1048576).toFixed(1) + ' MB' : (n / 1024).toFixed(1) + ' KB'
}
onMounted(poll)
onUnmounted(() => {
  stopped = true
  clearTimeout(timer)
})

const pageSize = ref(20)
</script>
<template>
  <div class="section-head">
    <div>
      <h2>{{ uiText('导出作品') }}</h2>
      <p>{{ projectTitle }}</p>
    </div>
    <div class="actions">
      <button :disabled="busy" @click="emit('submit', '/api/export/strip', {})">
        {{ uiText('导出条漫预览') }}
      </button>
      <button
        class="primary"
        :disabled="busy"
        @click="emit('submit', '/api/export', { reader: true, zip: true })"
      >
        {{ uiText('导出 PDF 与作品包') }}
      </button>
    </div>
  </div>
  <div class="panel list-toolbar">
    <input
      :aria-label="uiText('搜索导出文件')"
      :placeholder="uiText('搜索文件或作品名称')"
      v-model="query"
      @input="page = 1"
    />
    <select :aria-label="uiText('文件类型')" v-model="kind" @change="page = 1">
      <option value="">{{ uiText('全部类型') }}</option>
      <option value="pdf">PDF</option>
      <option value="zip">ZIP</option>
    </select>
    <select :aria-label="uiText('导出时间排序')" v-model="order">
      <option value="desc">{{ uiText('最新在前') }}</option>
      <option value="asc">{{ uiText('最早在前') }}</option>
    </select>
    <button @click="load">{{ uiText('刷新') }}</button>
  </div>
  <div class="panel table-scroll">
    <table class="task-table">
      <thead>
        <tr>
          <th>{{ uiText('文件名称') }}</th>
          <th>{{ uiText('作品 / 导出批次') }}</th>
          <th>{{ uiText('类型') }}</th>
          <th>{{ uiText('大小') }}</th>
          <th>{{ uiText('导出时间') }}</th>
          <th>{{ uiText('操作') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="r in rows" :key="r.path">
          <td>{{ r.name }}</td>
          <td>{{ r.group }}</td>
          <td>
            <span class="pill">{{ r.kind.toUpperCase() }}</span>
          </td>
          <td class="nowrap">{{ bytes(r.size) }}</td>
          <td class="nowrap">{{ new Date(r.modified * 1000).toLocaleString() }}</td>
          <td>
            <div class="actions">
              <a class="button" download :href="r.url">{{ uiText('下载') }}</a>
              <button class="danger" @click="deleting = r">
                {{ uiText('删除') }}
              </button>
            </div>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td colspan="6" class="empty">{{ uiText('暂无匹配的导出文件') }}</td>
        </tr>
      </tbody>
    </table>
  </div>
  <PaginationBar
    v-model:page="page"
    v-model:page-size="pageSize"
    :total="filtered.length"
    :pages="pages"
  />
  <ModalDialog :open="!!deleting" @close="deleting = undefined">
    <h3>{{ uiText('删除“') }}{{ deleting?.name }}”？</h3>
    <button class="danger" :disabled="deletingBusy" @click="remove">
      {{ uiText('确认删除') }}
    </button>
  </ModalDialog>
</template>
