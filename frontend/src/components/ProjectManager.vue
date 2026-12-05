<script setup lang="ts">
import { uiText } from '../i18n'
import { routeString } from '../route_context'
import ModalDialog from './ModalDialog.vue'
import PaginationBar from './PaginationBar.vue'
import { computed, onMounted, ref } from 'vue'
import { api, action, notice, imageUrl } from '../api'
import ResolutionFields from './ResolutionFields.vue'
const emit = defineEmits<{
  opened: []
  refresh: []
  started: []
  preview: [path: string, caption: string]
}>()
const projects = ref<any[]>([]),
  query = routeString('q'),
  page = ref(1),
  pageSize = ref(20),
  deleting = ref<any>(),
  pending = ref(false)
const filtered = computed(() =>
    [...projects.value]
      .filter((p) => (p.title + ' ' + p.id).includes(query.value))
      .sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')))
  ),
  pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize.value))),
  rows = computed(() =>
    filtered.value.slice((page.value - 1) * pageSize.value, page.value * pageSize.value)
  )
async function load() {
  try {
    projects.value = (await api('/api/project/list')).projects
    page.value = Math.min(page.value, pages.value)
  } catch (e) {
    notice.value = String(e)
  }
}
async function open(p: any) {
  if (await action('/api/project/load', { file: p.file })) emit('opened')
}
const styles = ref<any>({ default: '', styles: [] }),
  selectedStyle = ref(''),
  styleQuery = ref('')
const styleOptions = computed(() =>
  [...styles.value.styles]
    .filter(
      (s: any) =>
        (s.enabled || s.id === selectedStyle.value) &&
        (s.id === selectedStyle.value ||
          (s.name + ' ' + s.group + ' ' + s.id)
            .toLowerCase()
            .includes(styleQuery.value.toLowerCase()))
    )
    .sort(
      (a: any, b: any) =>
        Number(b.id === styles.value.default) - Number(a.id === styles.value.default)
    )
)
const selectedStyleMeta = computed(() =>
  styles.value.styles.find((s: any) => s.id === (selectedStyle.value || styles.value.default))
)
const editing = ref(false),
  editId = ref(''),
  projectTitle = ref(''),
  sizeDefaults = ref<any>(),
  resolution = ref<any>({}),
  novelText = ref('')
async function editProject(project?: any) {
  try {
    const [defaults, catalog] = await Promise.all([api('/api/system/settings'), api('/api/styles')])
    sizeDefaults.value = defaults
    styles.value = catalog
    styleQuery.value = ''
    novelText.value = ''
    editId.value = project?.id || ''
    projectTitle.value = project?.title || ''
    const existing = project ? await api('/api/project/' + project.id + '/settings') : undefined
    selectedStyle.value = existing?.style || ''
    resolution.value = Object.fromEntries(
      ['shot', 'character'].map((kind) => [
        kind,
        {
          width: 768,
          height: 1024,
          ...(existing?.generation_resolution[kind] || { preset: 'default' }),
        },
      ])
    )
    editing.value = true
  } catch (e) {
    notice.value = String(e)
  }
}
async function uploadNovel(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0]
  if (!file) return
  const body = new FormData()
  body.append('file', file)
  try {
    novelText.value = (await api('/api/text/upload', body)).text
  } catch (e) {
    notice.value = String(e)
  }
}
async function create(run = false) {
  if (pending.value) return
  if (run && !novelText.value.trim()) {
    notice.value = '请先上传或粘贴小说正文'
    return
  }
  pending.value = true
  try {
    const value = await action(
      editId.value ? '/api/project/' + editId.value + '/settings' : '/api/project/new',
      {
        title: projectTitle.value,
        generation_resolution: resolution.value,
        text: novelText.value,
        style: selectedStyle.value,
      }
    )
    if (value) {
      editing.value = false
      await load()
      if (editId.value) emit('refresh')
      else if (run) {
        const job = await action('/api/auto/start', {})
        if (job) emit('started')
        else emit('opened')
      } else emit('opened')
    }
  } finally {
    pending.value = false
  }
}

async function remove() {
  if (!deleting.value || pending.value) return
  pending.value = true
  try {
    if (await action('/api/project/delete', { id: deleting.value.id })) {
      deleting.value = undefined
      await load()
      emit('refresh')
    }
  } finally {
    pending.value = false
  }
}
onMounted(load)
</script>
<template>
  <div class="section-head">
    <div>
      <h2>{{ uiText('作品项目') }}</h2>
    </div>
    <div class="actions">
      <button @click="load">{{ uiText('刷新') }}</button>
      <button class="primary" @click="editProject()">{{ uiText('新建作品') }}</button>
    </div>
  </div>
  <label>
    {{ uiText('搜索作品') }}
    <input v-model="query" @input="page = 1" :placeholder="uiText('作品名称或编号')" />
  </label>
  <div class="panel table-scroll">
    <table class="task-table">
      <thead>
        <tr>
          <th>{{ uiText('作品名称') }}</th>
          <th>{{ uiText('绘画风格') }}</th>
          <th>{{ uiText('人物 / 分镜') }}</th>
          <th>{{ uiText('原文') }}</th>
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
          <td>
            <div class="project-style-cell">
              <button
                v-if="p.style_reference_image"
                class="list-thumbnail"
                @click="emit('preview', p.style_reference_image, p.style_name)"
              >
                <img :src="imageUrl(p.style_reference_image)" :alt="p.style_name" loading="lazy" />
              </button>
              <span>{{ p.style_name || p.style || uiText('未设置') }}</span>
            </div>
          </td>
          <td>
            {{ p.characters }} {{ uiText('位角色 ·') }} {{ p.done }}/{{ p.shots }}
            {{ uiText('格') }}
          </td>
          <td>{{ p.novel_length.toLocaleString() }} {{ uiText('字') }}</td>
          <td>{{ p.created_at || '—' }}</td>
          <td>{{ p.updated_at }}</td>
          <td>
            <div class="actions">
              <button @click="open(p)">{{ uiText('打开作品') }}</button>
              <button @click="editProject(p)">{{ uiText('项目设置') }}</button>
              <button class="danger" @click="deleting = p">
                {{ uiText('删除') }}
              </button>
            </div>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td colspan="6">{{ uiText('没有匹配作品') }}</td>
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
  <ModalDialog :open="editing" class="editor-dialog" @close="editing = false">
    <form class="form" @submit.prevent="create(false)">
      <div class="section-head">
        <h3>{{ editId ? uiText('项目设置') : uiText('新建作品') }}</h3>
      </div>
      <label>
        {{ uiText('作品名称') }}
        <input
          v-model="projectTitle"
          required
          maxlength="200"
          :placeholder="uiText('输入作品名称')"
        />
      </label>
      <template v-if="!editId">
        <label class="button">
          {{ uiText('上传小说') }}
          <input type="file" accept=".txt,.md" hidden @change="uploadNovel" />
        </label>
        <label>
          {{ uiText('小说正文（可稍后补充）') }}
          <textarea
            v-model="novelText"
            rows="5"
            :placeholder="uiText('粘贴或上传小说，填写后可直接启动一键全流程')"
          />
        </label>
      </template>
      <section class="panel project-style-picker">
        <h4>{{ uiText('绘画风格') }}</h4>
        <label>
          {{ uiText('搜索画风') }}
          <input v-model="styleQuery" :placeholder="uiText('名称、编号或分类')" />
        </label>
        <label>
          {{ uiText('选择画风') }}
          <select v-model="selectedStyle" :aria-label="uiText('作品绘画风格')">
            <option value="">
              {{ uiText('使用系统默认（')
              }}{{
                styles.styles.find((s: any) => s.id === styles.default)?.name || styles.default
              }}）
            </option>
            <option v-for="s in styleOptions" :key="s.id" :value="s.id" :disabled="!s.enabled">
              {{ s.name }} · {{ s.group }}{{ !s.enabled ? uiText('（已停用，当前作品保留）') : '' }}
            </option>
          </select>
        </label>
        <div v-if="selectedStyleMeta" class="project-style-selected">
          <button
            v-if="selectedStyleMeta.reference_image"
            type="button"
            class="project-style-preview"
            @click="emit('preview', selectedStyleMeta.reference_image, selectedStyleMeta.name)"
          >
            <img :src="imageUrl(selectedStyleMeta.reference_image)" :alt="selectedStyleMeta.name" />
            <span>{{ uiText('点击放大参考图') }}</span>
          </button>
          <div>
            <strong>{{ selectedStyleMeta.name }}</strong>
            <p class="muted">{{ selectedStyleMeta.group }}</p>
            <p v-if="!selectedStyleMeta.reference_image" class="muted">
              {{ uiText('暂无参考图，可在画风管理中生成或上传。') }}
            </p>
          </div>
        </div>
        <p class="muted">
          {{ uiText('画风随作品保存，并用于后续角色、状态和分镜生成；更改画风不会覆盖已有图片。') }}
        </p>
      </section>
      <ResolutionFields
        :value="resolution"
        :defaults="sizeDefaults?.generation"
        :allow-default="true"
        :max-side="sizeDefaults?.max_side"
        :multiple="sizeDefaults?.multiple"
      />
      <p class="muted">
        {{
          uiText(
            '默认使用系统设置，也可单独选择档位。尺寸随项目保存；分格页保持各格比例，使用所选档位的长边预算。'
          )
        }}
      </p>
      <button
        v-if="!editId"
        type="button"
        class="primary"
        :disabled="pending || !projectTitle.trim() || !novelText.trim()"
        @click="create(true)"
      >
        {{ uiText('创建并一键全流程') }}
      </button>
      <button :disabled="pending">
        {{ editId ? uiText('保存项目设置') : uiText('创建作品') }}
      </button>
    </form>
  </ModalDialog>
  <ModalDialog :open="!!deleting" class="delete-task-dialog" @close="deleting = undefined">
    <h3>{{ uiText('删除作品“') }}{{ deleting?.title }}”？</h3>
    <p>{{ uiText('确认删除这个作品吗？') }}</p>
    <div class="actions">
      <button class="danger" :disabled="pending" @click="remove">
        {{ uiText('确认删除') }}
      </button>
    </div>
  </ModalDialog>
</template>

<style scoped>
.project-style-cell {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 150px;
}
.project-style-cell img {
  width: 48px;
  height: 56px;
  object-fit: cover;
}
.project-style-selected {
  display: flex;
  gap: 16px;
  align-items: center;
  margin-top: 12px;
}
.project-style-preview {
  display: grid;
  gap: 4px;
  padding: 6px;
}
.project-style-preview img {
  width: 120px;
  height: 135px;
  object-fit: contain;
}
.project-style-preview span {
  font-size: 12px;
}
.project-style-picker label {
  display: grid;
  gap: 6px;
  margin-top: 10px;
}
</style>
