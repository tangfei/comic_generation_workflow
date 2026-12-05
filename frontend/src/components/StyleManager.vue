<script setup lang="ts">
import { uiText } from '../i18n'
import { routeString } from '../route_context'
import ModalDialog from './ModalDialog.vue'
import { routeParams, setRouteParam } from '../route_context'
import PaginationBar from './PaginationBar.vue'
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api, action, imageUrl, notice } from '../api'
interface Style {
  id: string
  name: string
  group: string
  prompt: string
  enabled: boolean
  builtin: boolean
  reference_image?: string
  test_prompt?: string
  number?: string
  name_en?: string
  source?: string
}
const data = ref<{ default: string; styles: Style[] }>({ default: '', styles: [] }),
  draft = ref<Partial<Style>>({ enabled: true }),
  editing = ref(false),
  deleting = ref<Style>(),
  query = routeString('q'),
  status = routeString('status'),
  page = ref(1),
  pageSize = ref(20),
  pending = ref(false)
const emit = defineEmits<{ refresh: []; preview: [path: string, caption: string] }>()
const filtered = computed(() =>
    [...data.value.styles]
      .sort((a, b) => Number(b.id === data.value.default) - Number(a.id === data.value.default))
      .filter(
        (s) =>
          (s.id + ' ' + s.name + ' ' + s.group + ' ' + s.prompt)
            .toLowerCase()
            .includes(query.value.toLowerCase()) &&
          (!status.value || (status.value === 'enabled') === s.enabled)
      )
  ),
  pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize.value))),
  rows = computed(() =>
    filtered.value.slice((page.value - 1) * pageSize.value, page.value * pageSize.value)
  )
async function load() {
  try {
    data.value = await api('/api/styles')
    const id = routeParams.value.get('style')
    if (id && !editing.value) {
      const row = data.value.styles.find((r) => r.id === id)
      if (row) edit(row)
    }
    page.value = Math.min(page.value, pages.value)
  } catch (e) {
    notice.value = String(e)
  }
}
function edit(style?: Style) {
  draft.value = style ? { ...style } : { enabled: true, group: '自定义' }
  editing.value = true
  if (style?.id) setRouteParam('style', style.id)
}
async function save() {
  if (pending.value) return
  pending.value = true
  try {
    if (await action('/api/styles', { style: draft.value })) {
      await load()
      draft.value = { ...data.value.styles.find((s) => s.name === draft.value.name) }
      emit('refresh')
    }
  } finally {
    pending.value = false
  }
}
async function use(style: Style, mode: string) {
  let result
  if (mode === 'toggle')
    result = await action('/api/styles', { style: { ...style, enabled: !style.enabled } })
  else
    result = await action(
      mode === 'default' ? '/api/styles' : '/api/styles/apply',
      mode === 'default' ? { default: style.id } : { id: style.id }
    )
  if (result) {
    await load()
    emit('refresh')
  }
}
async function remove() {
  if (!deleting.value) return
  if (await action('/api/styles', { delete: deleting.value.id })) {
    deleting.value = undefined
    await load()
    emit('refresh')
  }
}
async function upload(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0]
  if (!file || !draft.value.id) return
  const body = new FormData()
  body.append('id', draft.value.id)
  body.append('file', file)
  try {
    draft.value.reference_image = (await api('/api/styles/reference', body)).reference_image
    await load()
  } catch (e) {
    notice.value = String(e)
  }
}
let stopped = false,
  timer: ReturnType<typeof setTimeout>
async function poll() {
  await load()
  if (!stopped) timer = setTimeout(poll, 4000)
}
async function generate(id?: string) {
  if (await action('/api/styles/preview', id ? { id } : {})) emit('refresh')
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
      <h2>{{ uiText('画风管理') }}</h2>
      <p>
        {{ uiText('按列表比较画风，参考图用于风格预览，实际生成由模型、提示词与工作流决定。') }}
      </p>
    </div>
    <div class="actions">
      <button @click="load">{{ uiText('刷新') }}</button>
      <button @click="generate()">{{ uiText('补齐画风参考图') }}</button>
      <button class="primary" @click="edit()">{{ uiText('新增画风') }}</button>
    </div>
  </div>
  <p class="muted">
    {{ uiText('编号风格与参考图来自') }}
    <a href="https://github.com/yang0/handraw-style" target="_blank" rel="noreferrer">
      yang0 / handraw-style
    </a>
    {{ uiText('，可在本地编辑和启用禁用。') }}
  </p>
  <div class="actions panel">
    <input
      v-model="query"
      :aria-label="uiText('搜索画风')"
      :placeholder="uiText('名称、分类或视觉特征')"
      @input="page = 1"
    />
    <select v-model="status" :aria-label="uiText('画风状态')" @change="page = 1">
      <option value="">{{ uiText('全部状态') }}</option>
      <option value="enabled">{{ uiText('已启用') }}</option>
      <option value="disabled">{{ uiText('已禁用') }}</option>
    </select>
    <span>{{ filtered.length }} {{ uiText('种画风') }}</span>
  </div>
  <div class="panel table-scroll">
    <table class="task-table style-table">
      <thead>
        <tr>
          <th>{{ uiText('参考图') }}</th>
          <th>{{ uiText('名称 / 分类') }}</th>
          <th>{{ uiText('视觉提示词') }}</th>
          <th>{{ uiText('状态') }}</th>
          <th>{{ uiText('操作') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="s in rows" :key="s.id">
          <td>
            <button
              v-if="s.reference_image"
              class="style-thumbnail"
              @click="emit('preview', s.reference_image, s.name)"
            >
              <img
                :src="imageUrl(s.reference_image)"
                :alt="s.name + uiText('参考图')"
                loading="lazy"
              />
            </button>
            <span v-else class="muted">{{ uiText('暂无参考图') }}</span>
          </td>
          <td>
            <strong>{{ s.number ? s.number + ' · ' : '' }}{{ s.name }}</strong>
            <small>
              {{ s.group }} ·
              {{
                s.source === 'handraw-style'
                  ? 'handraw-style'
                  : s.builtin
                    ? uiText('内置')
                    : uiText('自定义')
              }}
            </small>
          </td>
          <td>
            <p class="style-prompt-summary" :title="s.prompt">{{ s.prompt }}</p>
          </td>
          <td>
            <span class="pill">
              {{ s.enabled ? uiText('已启用') : uiText('已禁用') }}
            </span>
            <span v-if="s.id === data.default" class="pill">{{ uiText('默认') }}</span>
          </td>
          <td>
            <div class="actions">
              <button @click="generate(s.id)">
                {{ s.reference_image ? uiText('重新生成参考图') : uiText('生成参考图') }}
              </button>
              <button @click="edit(s)">{{ uiText('编辑') }}</button>
              <button @click="use(s, 'toggle')">
                {{ s.enabled ? uiText('禁用') : uiText('启用') }}
              </button>
              <button v-if="s.enabled" @click="use(s, 'apply')">
                {{ uiText('应用作品') }}
              </button>
              <button v-if="s.enabled && s.id !== data.default" @click="use(s, 'default')">
                {{ uiText('设为默认') }}
              </button>
              <button class="danger" v-if="!s.builtin" @click="deleting = s">
                {{ uiText('删除') }}
              </button>
            </div>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td colspan="5">{{ uiText('没有匹配画风') }}</td>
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
  <ModalDialog
    :open="editing"
    class="editor-dialog"
    @close="
      () => {
        editing = false
        setRouteParam('style', '')
      }
    "
  >
    <form class="form" @submit.prevent="save">
      <div class="section-head">
        <h3>{{ draft.id ? uiText('编辑画风') : uiText('新增画风') }}</h3>
        <button
          type="button"
          @click="
            () => {
              editing = false
              setRouteParam('style', '')
            }
          "
        >
          {{ uiText('返回列表') }}
        </button>
      </div>
      <label>
        {{ uiText('名称') }}
        <input v-model="draft.name" required maxlength="80" />
      </label>
      <label v-if="draft.name_en">
        {{ uiText('英文名称与触发词') }}
        <input v-model="draft.name_en" readonly />
      </label>
      <label>
        {{ uiText('分类') }}
        <input v-model="draft.group" />
      </label>
      <label>
        {{ uiText('视觉提示词') }}
        <textarea v-model="draft.prompt" required rows="8" maxlength="6000" />
      </label>
      <label>
        {{ uiText('测试画面提示词') }}
        <textarea
          v-model="draft.test_prompt"
          rows="3"
          maxlength="3000"
          :placeholder="uiText('例如：成年人物站在咖啡店前，半身肖像，自然光，无文字')"
        />
      </label>
      <label>
        <input type="checkbox" v-model="draft.enabled" />
        {{ uiText('启用画风') }}
      </label>
      <button
        v-if="draft.reference_image"
        type="button"
        class="style-thumbnail"
        @click="emit('preview', draft.reference_image!, draft.name || '参考图')"
      >
        <img :src="imageUrl(draft.reference_image)" :alt="uiText('当前画风参考')" />
      </button>
      <label v-if="draft.id">
        {{ uiText('上传风格参考图') }}
        <input type="file" accept="image/png,image/jpeg,image/webp" @change="upload" />
      </label>
      <p v-else class="muted">{{ uiText('先保存画风，即可上传参考图。') }}</p>
      <button class="primary" :disabled="pending">{{ uiText('保存画风') }}</button>
    </form>
  </ModalDialog>
  <ModalDialog :open="!!deleting" class="delete-task-dialog" @close="deleting = undefined">
    <h3>{{ uiText('删除画风“') }}{{ deleting?.name }}”？</h3>
    <p>{{ uiText('确认删除这个画风吗？') }}</p>
    <div class="actions">
      <button class="danger" @click="remove">{{ uiText('确认删除') }}</button>
    </div>
  </ModalDialog>
</template>
