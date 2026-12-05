<script setup lang="ts">
import { uiText } from '../i18n'
import PaginationBar from './PaginationBar.vue'
import { routeString } from '../route_context'
import { computed, onMounted, ref } from 'vue'
import { api, notice } from '../api'
defineProps<{ area: string }>()
const emit = defineEmits<{ select: [file: string] }>()
const items = ref<any[]>([]),
  query = routeString('q'),
  page = ref(1)
const filtered = computed(() =>
  [...items.value]
    .filter((p) => (p.title + ' ' + p.id).toLowerCase().includes(query.value.toLowerCase()))
    .sort(
      (a, b) =>
        String(b.created_at || '').localeCompare(String(a.created_at || '')) ||
        b.id.localeCompare(a.id)
    )
)
const pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize.value)))
const rows = computed(() =>
  filtered.value.slice((page.value - 1) * pageSize.value, page.value * pageSize.value)
)
async function load() {
  try {
    items.value = (await api('/api/project/list')).projects
  } catch (e) {
    notice.value = String(e)
  }
}
onMounted(load)

const pageSize = ref(20)
</script>
<template>
  <div class="section-head">
    <div>
      <h2>{{ area }}</h2>
      <p>{{ uiText('选择作品后进入{area}。', { area }) }}</p>
    </div>
    <button @click="load">{{ uiText('刷新作品') }}</button>
  </div>
  <div class="panel list-toolbar">
    <input
      :aria-label="uiText('搜索作品')"
      v-model="query"
      @input="page = 1"
      :placeholder="uiText('搜索作品名称或编号')"
    />
  </div>
  <div class="panel table-scroll">
    <table class="task-table project-picker">
      <thead>
        <tr>
          <th>{{ uiText('作品名称') }}</th>
          <th>{{ uiText('原文') }}</th>
          <th>{{ uiText('角色') }}</th>
          <th>{{ uiText('章节') }}</th>
          <th>{{ uiText('创建时间') }}</th>
          <th>{{ uiText('更新时间') }}</th>
          <th>{{ uiText('操作') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="p in rows" :key="p.id" :data-project-id="p.id">
          <td>
            <strong>{{ p.title }}</strong>
            <small>{{ p.id }}</small>
          </td>
          <td>{{ p.novel_length.toLocaleString() }} {{ uiText('字') }}</td>
          <td>{{ p.characters }}</td>
          <td>{{ p.chapters || 0 }}</td>
          <td class="nowrap">{{ p.created_at || '—' }}</td>
          <td>{{ p.updated_at }}</td>
          <td>
            <button class="primary" @click="emit('select', p.file)">
              {{ uiText('进入{area}', { area }) }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td colspan="7" class="empty">
            {{ uiText('暂无匹配作品，请先在作品项目中创建。') }}
          </td>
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
</template>
