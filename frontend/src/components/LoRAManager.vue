<script setup lang="ts">
import { uiText } from '../i18n'
import { routeString } from '../route_context'
import { computed, onMounted, ref } from 'vue'
import { action, api, notice } from '../api'
import ModalDialog from './ModalDialog.vue'
import PaginationBar from './PaginationBar.vue'
type Choice = { id: string; strength: number }
const rows = ref<any[]>([]),
  files = ref<string[]>([]),
  query = routeString('q'),
  page = ref(1),
  pageSize = ref(20)
const profiles = ref<Record<string, Choice[]>>({ generation: [], outpaint: [] }),
  profile = ref('generation')
const draft = ref<any>(),
  deleting = ref<any>(),
  loading = ref(false),
  saving = ref(false)
const filtered = computed(() =>
  rows.value.filter((r) =>
    [r.name, r.filename].join(' ').toLowerCase().includes(query.value.toLowerCase())
  )
)
const pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize.value)))
const visible = computed(() =>
  filtered.value.slice(
    (Math.min(page.value, pages.value) - 1) * pageSize.value,
    Math.min(page.value, pages.value) * pageSize.value
  )
)
const selected = (id: string) => profiles.value[profile.value].find((r) => r.id === id)
const eligible = (row: any) =>
  row.enabled &&
  row.compatibility?.compatible !== false &&
  row.family === 'qwen_image_2.1' &&
  (profile.value === 'outpaint' || row.purpose !== 'outpaint')
async function load(refresh = false) {
  loading.value = true
  try {
    const value = await api('/api/loras' + (refresh ? '?refresh=true' : ''))
    rows.value = value.items
    profiles.value = value.profiles
    if (refresh) files.value = value.files
    if (value.warning) notice.value = value.warning
  } catch (error) {
    notice.value = String(error)
  } finally {
    loading.value = false
  }
}
function choose(row: any, checked: boolean) {
  if (checked && !eligible(row)) {
    notice.value = '请选择已启用且与Qwen Image 2.1兼容的LoRA'
    return
  }
  profiles.value[profile.value] = profiles.value[profile.value].filter((c) => c.id !== row.id)
  if (checked) profiles.value[profile.value].push({ id: row.id, strength: 1 })
}
function edit(row?: any) {
  draft.value = row
    ? { ...row }
    : {
        name: '',
        filename: files.value[0] || '',
        family: 'qwen_image_2.1',
        purpose: 'generation',
        enabled: true,
        notes: '',
      }
}
async function save() {
  saving.value = true
  try {
    if (await action('/api/loras/save', draft.value)) {
      draft.value = undefined
      await load()
    }
  } finally {
    saving.value = false
  }
}
async function remove() {
  if (await action('/api/loras/delete', { id: deleting.value.id })) {
    deleting.value = undefined
    await load()
  }
}
async function toggle(row: any) {
  if (await action('/api/loras/save', { ...row, enabled: !row.enabled })) await load()
}
onMounted(() => load(true))
</script>
<template>
  <div class="section-head">
    <div>
      <h3>{{ uiText('LoRA管理') }}</h3>
      <p>{{ uiText('将权重放入 ComfyUI 的 models/loras 后，刷新权重列表。') }}</p>
    </div>
    <div class="actions">
      <button :disabled="loading" @click="load(true)">
        {{ loading ? uiText('读取中…') : uiText('刷新权重列表') }}
      </button>
      <button class="primary" @click="edit()">{{ uiText('登记LoRA') }}</button>
    </div>
  </div>
  <div class="panel">
    <div class="settings-tabs">
      <button :class="{ selected: profile === 'generation' }" @click="profile = 'generation'">
        {{ uiText('常规出图组合') }}
      </button>
      <button :class="{ selected: profile === 'outpaint' }" @click="profile = 'outpaint'">
        {{ uiText('扩图组合') }}
      </button>
    </div>
    <p class="muted">
      {{
        profile === 'generation'
          ? uiText('用于 Qwen Image 2.1 常规出图。')
          : uiText('至少选择一个扩图 LoRA，可叠加兼容的风格 LoRA。')
      }}{{ uiText('按序叠加，每个权重有独立强度。') }}
    </p>
    <div class="actions">
      <span>{{ uiText('已选择') }} {{ profiles[profile].length }} 个</span>
      <button class="primary" @click="action('/api/loras/profiles', profiles)">
        {{ uiText('保存LoRA组合') }}
      </button>
    </div>
  </div>
  <div class="panel list-toolbar">
    <input v-model="query" @input="page = 1" :placeholder="uiText('搜索名称或文件名')" />
  </div>
  <div class="panel table-scroll">
    <table class="task-table lora-table">
      <thead>
        <tr>
          <th>{{ uiText('选择 / 顺序') }}</th>
          <th>{{ uiText('名称 / 文件') }}</th>
          <th>{{ uiText('基模 / 用途') }}</th>
          <th>{{ uiText('强度') }}</th>
          <th>{{ uiText('状态') }}</th>
          <th>{{ uiText('创建时间') }}</th>
          <th>{{ uiText('操作') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in visible" :key="row.id">
          <td>
            <input
              type="checkbox"
              :checked="!!selected(row.id)"
              :disabled="!eligible(row) && !selected(row.id)"
              @change="choose(row, ($event.target as HTMLInputElement).checked)"
            />
            <span v-if="selected(row.id)">
              {{ profiles[profile].findIndex((c) => c.id === row.id) + 1 }}
            </span>
          </td>
          <td class="lora-file">
            <strong>{{ row.name }}</strong>
            <small>{{ row.filename }}</small>
            <small :class="{ 'error-text': row.compatibility?.compatible === false }">
              {{ row.compatibility?.message }}
            </small>
          </td>
          <td>
            {{ row.family === 'qwen_image_2.1' ? 'Qwen Image 2.1' : uiText('其他基模') }}
            <small>
              {{ row.purpose === 'outpaint' ? uiText('扩图') : uiText('常规生成') }}
            </small>
          </td>
          <td>
            <input
              v-if="selected(row.id)"
              v-model.number="selected(row.id)!.strength"
              type="number"
              min="-2"
              max="2"
              step="0.05"
              class="lora-strength"
            />
            <span v-else>—</span>
          </td>
          <td>
            <span class="pill">
              {{ row.enabled ? uiText('已启用') : uiText('已停用') }}
            </span>
          </td>
          <td class="nowrap">
            {{ row.created_at ? new Date(row.created_at * 1000).toLocaleString() : '—' }}
          </td>
          <td>
            <div class="actions">
              <button @click="edit(row)">{{ uiText('编辑') }}</button>
              <button @click="toggle(row)">
                {{ row.enabled ? uiText('停用') : uiText('启用') }}
              </button>
              <button class="danger" @click="deleting = row">
                {{ uiText('删除') }}
              </button>
            </div>
          </td>
        </tr>
        <tr v-if="!visible.length">
          <td colspan="7" class="empty">
            {{ uiText('暂无LoRA记录，下载权重后点击“刷新权重列表”和“登记LoRA”。') }}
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
  <ModalDialog :open="!!draft" class="editor-dialog" @close="draft = undefined">
    <form v-if="draft" class="form" @submit.prevent="save">
      <h3>{{ draft.id ? uiText('编辑LoRA') : uiText('登记LoRA') }}</h3>
      <label>
        {{ uiText('显示名称') }}
        <input v-model="draft.name" required maxlength="160" />
      </label>
      <label>
        {{ uiText('已安装权重') }}
        <select v-model="draft.filename" required>
          <option value="" disabled>{{ uiText('先刷新权重列表') }}</option>
          <option
            v-for="name in [...new Set([...files, draft.filename].filter(Boolean))]"
            :key="name"
            :value="name"
          >
            {{ name }}
          </option>
        </select>
      </label>
      <div class="two-column">
        <label>
          {{ uiText('兼容基模') }}
          <select v-model="draft.family">
            <option value="qwen_image_2.1">Qwen Image 2.1</option>
            <option value="other">{{ uiText('其他（仅登记）') }}</option>
          </select>
        </label>
        <label>
          {{ uiText('用途') }}
          <select v-model="draft.purpose">
            <option value="generation">{{ uiText('常规出图') }}</option>
            <option value="outpaint">{{ uiText('扩图') }}</option>
          </select>
        </label>
      </div>
      <label>
        <span>
          <input type="checkbox" v-model="draft.enabled" />
          {{ uiText('启用此LoRA') }}
        </span>
      </label>
      <label>
        {{ uiText('备注') }}
        <textarea v-model="draft.notes" rows="3" maxlength="4000" />
      </label>
      <button type="submit" class="primary" :disabled="saving">{{ uiText('保存') }}</button>
    </form>
  </ModalDialog>
  <ModalDialog :open="!!deleting" @close="deleting = undefined">
    <h3>{{ uiText('删除“') }}{{ deleting?.name }}”？</h3>
    <button class="danger" @click="remove">{{ uiText('确认删除') }}</button>
  </ModalDialog>
</template>
<style scoped>
.lora-file {
  min-width: 180px;
  max-width: 360px;
  overflow-wrap: anywhere;
}
.lora-strength {
  width: 90px;
  min-width: 0;
}
.lora-table td {
  vertical-align: middle;
}
</style>
