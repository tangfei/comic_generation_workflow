<script setup lang="ts">
import { uiText } from '../i18n'
import ModalDialog from './ModalDialog.vue'
import PaginationBar from './PaginationBar.vue'
import { computed, onMounted, ref } from 'vue'
import { api, action, notice } from '../api'
defineProps<{ busy: boolean }>()
const tab = ref('prompts'),
  category = ref(''),
  query = ref(''),
  rows = ref<any[]>([]),
  selected = ref<any>(),
  detail = ref<any>(),
  item = ref(''),
  content = ref(''),
  pending = ref(false),
  loading = ref(false),
  page = ref(1)
const labels: Record<string, string> = {
  '2': '小说分析',
  '3': '角色设计',
  '4': '分镜编排',
  '5': '镜头联系表',
  '6': '动作参考',
  '7': '出图与返修',
}
const filtered = computed(() =>
    rows.value.filter(
      (r) =>
        (!category.value || r.steps.includes(category.value)) &&
        (r.title + ' ' + r.purpose).includes(query.value)
    )
  ),
  pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize.value))),
  visible = computed(() =>
    filtered.value.slice((page.value - 1) * pageSize.value, page.value * pageSize.value)
  )
async function load() {
  loading.value = true
  selected.value = undefined
  detail.value = undefined
  page.value = 1
  try {
    const steps = tab.value === 'prompts' ? ['2', '3', '4', '7'] : Object.keys(labels)
    const results = await Promise.all(
      steps.map((step) => api('/api/' + tab.value + '?step=' + step))
    )
    const merged = new Map<string, any>()
    for (const result of results)
      for (const entry of result.entries || []) {
        if (merged.has(entry.id)) merged.get(entry.id).steps.push(result.step)
        else merged.set(entry.id, { ...entry, steps: [result.step] })
      }
    rows.value = [...merged.values()]
  } catch (e) {
    notice.value = String(e)
  } finally {
    loading.value = false
  }
}
function selectTab(value: string) {
  tab.value = value
  category.value = ''
  void load()
}
async function open(entry: any, object = '') {
  try {
    const value = await api(
      '/api/' +
        tab.value +
        '/detail?id=' +
        encodeURIComponent(entry.id) +
        (object ? '&item=' + encodeURIComponent(object) : '')
    )
    selected.value = entry
    detail.value = value
    item.value = value.item || ''
    content.value = value.content || ''
  } catch (e) {
    notice.value = String(e)
  }
}
async function save() {
  pending.value = true
  try {
    const result = await action(
      '/api/' + tab.value + '/save',
      tab.value === 'prompts'
        ? {
            id: selected.value.id,
            item: item.value,
            system: detail.value.system,
            user: detail.value.user,
            text: detail.value.text,
          }
        : { id: selected.value.id, content: content.value }
    )
    if (result) {
      await open(selected.value, item.value)
      notice.value = '已保存设置'
    }
  } finally {
    pending.value = false
  }
}
async function restore() {
  if (
    await action('/api/' + tab.value + '/' + (tab.value === 'prompts' ? 'reset' : 'restore'), {
      id: selected.value.id,
      item: item.value,
    })
  )
    await open(selected.value, item.value)
}
onMounted(load)

const pageSize = ref(20)
</script>
<template>
  <div class="section-head">
    <div>
      <h2>{{ uiText('提示词与规则') }}</h2>
      <p>{{ uiText('按用途查找生成指令与规则，选择具体角色、镜头或文本后编辑。') }}</p>
    </div>
    <button @click="load">{{ uiText('刷新列表') }}</button>
  </div>
  <div class="settings-tabs">
    <button :class="{ selected: tab === 'prompts' }" @click="selectTab('prompts')">
      {{ uiText('生成提示词') }}
    </button>
    <button :class="{ selected: tab === 'resources' }" @click="selectTab('resources')">
      {{ uiText('规则与工具') }}
    </button>
  </div>
  <div class="panel actions">
    <input
      v-model="query"
      @input="page = 1"
      :aria-label="uiText('搜索提示词或规则')"
      :placeholder="uiText('按名称或用途搜索')"
    />
    <select v-model="category" @change="page = 1" :aria-label="uiText('适用环节')">
      <option value="">{{ uiText('全部环节') }}</option>
      <option v-for="(label, id) in labels" :key="id" :value="id">{{ uiText(label) }}</option>
    </select>
  </div>
  <div class="panel table-scroll">
    <table class="task-table prompt-table">
      <thead>
        <tr>
          <th>{{ uiText('名称与用途') }}</th>
          <th>{{ uiText('适用环节') }}</th>
          <th>
            {{ tab === 'prompts' ? uiText('当前状态') : uiText('类型 / 更新时间') }}
          </th>
          <th>{{ uiText('操作') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="r in visible" :key="r.id">
          <td>
            <strong>{{ r.title }}</strong>
            <p>{{ r.purpose }}</p>
          </td>
          <td>
            <span v-for="step in r.steps" :key="step" class="pill">
              {{ uiText(labels[step]) }}
            </span>
          </td>
          <td>
            <span v-if="tab === 'prompts'">
              {{ r.customized ? r.customized + uiText('项已自定义') : uiText('使用默认提示词') }}
            </span>
            <template v-else>
              {{ r.group_name }}
              <small>{{ r.mtime }}</small>
            </template>
          </td>
          <td>
            <button @click="open(r)">
              {{ busy ? uiText('查看') : uiText('查看与编辑') }}
            </button>
          </td>
        </tr>
        <tr v-if="!visible.length">
          <td colspan="4">{{ loading ? uiText('加载中…') : uiText('没有匹配内容') }}</td>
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
  <ModalDialog :open="!!detail" class="editor-dialog prompt-dialog" @close="detail = undefined">
    <div v-if="detail" class="form">
      <div class="section-head">
        <div>
          <h3>{{ selected.title }}</h3>
          <p>{{ selected.purpose }}</p>
        </div>
      </div>
      <template v-if="tab === 'prompts'">
        <label>
          {{ uiText('作用对象') }}
          <select v-model="item" @change="open(selected, item)">
            <option v-for="i in selected.items" :key="i.id" :value="i.id">
              {{ i.label }}
            </option>
          </select>
        </label>
        <p v-if="detail.error" class="error">{{ detail.error }}</p>
        <template v-if="detail.entry.kind === 'messages'">
          <label>
            {{ uiText('系统提示词') }}
            <textarea v-model="detail.system" rows="7" :disabled="busy" />
          </label>
          <label>
            {{ uiText('用户提示词') }}
            <textarea v-model="detail.user" rows="12" :disabled="busy" />
          </label>
        </template>
        <label v-else>
          {{ uiText('提示词') }}
          <textarea v-model="detail.text" rows="18" :disabled="busy" />
        </label>
      </template>
      <label v-else>
        {{ uiText('规则内容') }}
        <textarea v-model="content" rows="22" :disabled="busy" />
      </label>
      <details>
        <summary>{{ uiText('来源与使用信息') }}</summary>
        <p>{{ selected.file || selected.path }}</p>
        <p>{{ selected.effect || selected.applied }}</p>
      </details>
      <div class="actions">
        <button
          class="primary"
          :disabled="busy || pending || (tab === 'prompts' && !detail.savable)"
          @click="save"
        >
          {{ uiText('保存修改') }}
        </button>
        <button :disabled="busy || pending" @click="restore">
          {{ tab === 'prompts' ? uiText('恢复默认提示词') : uiText('恢复上次版本') }}
        </button>
        <span v-if="busy" class="muted">{{ uiText('当前作品有任务，暂为只读。') }}</span>
      </div>
    </div>
  </ModalDialog>
</template>
