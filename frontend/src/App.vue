<script setup lang="ts">
import LanguageSwitch from './components/LanguageSwitch.vue'
import { uiText } from './i18n'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { action, api, notice, imageUrl } from './api'
import type { Project, Library } from './api'
import ImagePreview from './components/ImagePreview.vue'
import GlobalToast from './components/GlobalToast.vue'
import PaginationBar from './components/PaginationBar.vue'
import SystemSettings from './components/SystemSettings.vue'
import ServiceStatus from './components/ServiceStatus.vue'
import PromptLibrary from './components/PromptLibrary.vue'
import NavIcon from './components/NavIcon.vue'
import NarrativeEditor from './components/NarrativeEditor.vue'
import NovelWorkspace from './components/NovelWorkspace.vue'
import CreativeStudio from './components/CreativeStudio.vue'
import ProjectManager from './components/ProjectManager.vue'
import RunLogs from './components/RunLogs.vue'
import ExportLibrary from './components/ExportLibrary.vue'
import ProjectPicker from './components/ProjectPicker.vue'
import ProductionEditor from './components/ProductionEditor.vue'
import AdvancedWorkspace from './components/AdvancedWorkspace.vue'
import ChapterManager from './components/ChapterManager.vue'
import TaskCenter from './components/TaskCenter.vue'
import PoseGuide from './components/PoseGuide.vue'
import NovelProgress from './components/NovelProgress.vue'
import CharacterLibrary from './components/CharacterLibrary.vue'
import StyleManager from './components/StyleManager.vue'

const authenticated = ref(false),
  checking = ref(true),
  username = ref('admin'),
  password = ref('')
const page = ref('overview'),
  project = ref<Project>(),
  jobs = ref<any[]>([]),
  projects = ref<any[]>([])
const library = ref<Library>({ characters: {}, chunks: [], coverage: 0, conflicts: [] })
const text = ref(''),
  title = ref(''),
  preview = ref(''),
  caption = ref(''),
  exports = ref<any[]>([])
const shotQuery = ref(''),
  shotPage = ref(1),
  shotPageSize = ref(20)
const filteredShots = computed(() =>
  (project.value?.shots || []).filter((s) =>
    (s.id + ' ' + s.scene + ' ' + s.description + ' ' + s.status).includes(shotQuery.value)
  )
)
const shotPages = computed(() =>
  Math.max(1, Math.ceil(filteredShots.value.length / shotPageSize.value))
)
const visibleShots = computed(() =>
  filteredShots.value.slice(
    (Math.min(shotPage.value, shotPages.value) - 1) * shotPageSize.value,
    Math.min(shotPage.value, shotPages.value) * shotPageSize.value
  )
)
watch(
  () => project.value?.id,
  () => {
    shotPage.value = 1
    shotQuery.value = ''
  }
)
const currentPassword = ref(''),
  newPassword = ref('')
const sectionEpoch = ref(0),
  navigationTrail = ref<string[]>([])
let returning = false
const workspace = ref<{ page: string; id: string }>()
const projectPages = ['novel', 'chapters', 'characters', 'storyboard', 'exports', 'analysis']
const hasWorkspace = computed(
  () =>
    !projectPages.includes(page.value) ||
    (workspace.value?.page === page.value && workspace.value.id === project.value?.id)
)
async function enterWorkspace(file: string, target = page.value) {
  if (await action('/api/project/load', { file })) {
    await refreshAll()
    page.value = target
    workspace.value = { page: target, id: project.value!.id }
  }
}
async function openedProject() {
  await refreshAll()
  page.value = project.value?.project_kind === 'book' ? 'chapters' : 'novel'
  workspace.value = { page: page.value, id: project.value!.id }
}
function switchArea(target: string) {
  page.value = target
  workspace.value = { page: target, id: project.value!.id }
}
function navigate(id: string) {
  workspace.value = undefined
  if (page.value === id) sectionEpoch.value++
  else page.value = id
}
function returnToPrevious() {
  if (history.length > 1) history.back()
  else navigate('projects')
}
const nav = [
  ['overview', '工作台'],
  ['novel', '小说与连续性'],
  ['characters', '角色素材库'],
  ['chapters', '章节工作台'],
  ['storyboard', '分镜与出图'],
  ['exports', '导出作品'],
  ['projects', '作品项目'],
  ['tasks', '任务中心'],
  ['styles', '画风管理'],
  ['editor', '提示词与规则'],
  ['workflows', '工作流'],
  ['studio', '独立创作'],
  ['logs', '运行日志'],
  ['settings', '系统设置'],
  ['analysis', '分析与故事板'],
]

const navGroups = [
  { label: '工作空间', items: ['overview', 'projects', 'tasks'] },
  { label: '漫画创作', items: ['novel', 'chapters', 'characters', 'storyboard', 'exports'] },
  { label: '素材与工具', items: ['styles', 'editor', 'workflows', 'studio'] },
  { label: '系统管理', items: ['logs', 'settings'] },
]

let restoringRoute = false
function persistRoute() {
  if (!authenticated.value || restoringRoute) return
  const scoped = projectPages.includes(page.value) && hasWorkspace.value
  const current = new URLSearchParams(location.hash.split('?')[1] || '')
  const params =
    location.hash.split('?')[0] === '#' + page.value &&
    (!scoped || current.get('project') === workspace.value?.id)
      ? current
      : new URLSearchParams()
  if (scoped) params.set('project', workspace.value!.id)
  else if (projectPages.includes(page.value))
    for (const key of ['project', 'character', 'chapter', 'tab']) params.delete(key)
  const hash = '#' + page.value + (params.size ? '?' + params.toString() : '')
  if (location.hash !== hash) location.hash = hash
}
watch([page, workspace], persistRoute)
async function hashChanged() {
  const [raw, query] = location.hash.slice(1).split('?')
  const value = raw || 'overview'
  if (!nav.some(([id]) => id === value)) return
  const id = new URLSearchParams(query || '').get('project')
  restoringRoute = true
  try {
    page.value = value
    if (!authenticated.value) return
    if (projectPages.includes(value) && id) {
      if (project.value?.id !== id) {
        const result = await api('/api/project/load', { file: id + '.json' })
        if (result) await refreshAll()
      }
      workspace.value = { page: value, id }
    } else if (projectPages.includes(value)) workspace.value = undefined
  } catch (e) {
    notice.value = String(e)
    workspace.value = undefined
  } finally {
    restoringRoute = false
  }
}
const active = computed(
  () =>
    jobs.value.filter(
      (j) =>
        ['queued', 'running', 'cancelling'].includes(j.state) &&
        (j.group_id || j.project_id) === (project.value?.book_id || project.value?.id)
    ).length
)
let timer: ReturnType<typeof setTimeout> | undefined,
  stopped = false,
  lastDone = ''
function expire() {
  authenticated.value = false
  password.value = ''
}
async function refreshAssets() {
  const owner = project.value?.id
  const data = await api('/api/project/assets')
  const assets = await api('/api/library')
  if (project.value?.id === owner && data.id === owner) {
    project.value = { ...project.value, ...data }
    library.value = assets
  }
}
async function refreshAll() {
  await Promise.all([load(), refreshJobs()])
}
let loadSequence = 0
async function load() {
  const sequence = ++loadSequence
  try {
    const previous = project.value
    const latest = await api('/api/project')
    if (sequence !== loadSequence) return
    const switched = previous?.id !== latest.id
    if (switched || text.value === previous?.novel_text) text.value = latest.novel_text || ''
    if (switched || title.value === previous?.title) title.value = latest.title
    project.value = latest
    const assets = await api('/api/library')
    if (sequence !== loadSequence) return
    library.value = assets
    projects.value = (await api('/api/project/list')).projects
  } catch (e) {
    notice.value = String(e)
  }
}
async function poll() {
  if (stopped) return
  try {
    if (authenticated.value) {
      jobs.value = (await api('/api/jobs?active_only=true&page_size=200')).jobs
      const done = jobs.value
        .filter(
          (j) =>
            ['queued', 'running', 'cancelling'].includes(j.state) &&
            (j.group_id || j.project_id) === (project.value?.book_id || project.value?.id)
        )
        .map((j) => j.id + j.state)
        .join()
      if (jobs.value.some((j) => ['queued', 'running', 'cancelling'].includes(j.state)))
        await refreshAssets()
      if (done !== lastDone) {
        lastDone = done
        await load()
        await listExports()
      }
    }
  } catch (e) {
    notice.value = String(e)
  } finally {
    if (!stopped) timer = setTimeout(poll, 2000)
  }
}
async function login() {
  try {
    await api('/api/auth/login', { username: username.value, password: password.value })
    password.value = ''
    authenticated.value = true
    await load()
    await refreshJobs()
    await hashChanged()
  } catch (e) {
    notice.value = String(e)
  }
}
async function refreshJobs() {
  if (authenticated.value) jobs.value = (await api('/api/jobs?active_only=true&page_size=200')).jobs
}
async function submit(path: string, body: unknown = {}) {
  const data = await action(path, body)
  if (data) {
    await refreshJobs()
    if (data.job_id) page.value = 'tasks'
  }
  return data
}
async function saveNovel() {
  const data = await action('/api/project/save', { title: title.value, novel_text: text.value })
  if (data) await load()
  return !!data
}
async function uploadPose(event: Event, shotId: string) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  const body = new FormData()
  body.append('shot_id', shotId)
  body.append('file', file)
  try {
    await api('/api/shot/pose-upload', body)
    notice.value = '动作参考已保存，下次出图时使用'
    await load()
  } catch (error) {
    notice.value = String(error)
  }
  input.value = ''
}
async function upload(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0]
  if (!file) return
  const body = new FormData()
  body.append('file', file)
  try {
    const value = await api('/api/text/upload', body)
    text.value = value.text
    notice.value = `已读取 ${value.length} 字，请保存后提取整本人物`
  } catch (e) {
    notice.value = String(e)
  }
}
function show(path: string, name: string) {
  preview.value = path
  caption.value = name
}
async function loadProject(file: string) {
  if (await action('/api/project/load', { file })) await load()
}
async function createProject() {
  if (await action('/api/project/new', { title: '新作品' })) await load()
}
async function listExports() {
  try {
    exports.value = (await api('/api/export/list')).downloads || []
  } catch (e) {
    notice.value = String(e)
  }
}
onMounted(async () => {
  window.addEventListener('session-expired', expire)
  window.addEventListener('hashchange', hashChanged)
  hashChanged()
  try {
    await api('/api/auth/me')
    authenticated.value = true
    await load()
    await hashChanged()
  } catch {
  } finally {
    checking.value = false
    poll()
  }
})
onUnmounted(() => {
  stopped = true
  clearTimeout(timer)
  window.removeEventListener('session-expired', expire)
  window.removeEventListener('hashchange', hashChanged)
})
</script>
<template>
  <main v-if="!authenticated" class="login-shell">
    <div class="login-brand">
      <span class="brand-mark">{{ uiText('漫') }}</span>
      <p class="eyebrow">COMIC GENERATION WORKFLOW</p>
      <h1>
        {{ uiText('把故事，') }}
        <br />
        {{ uiText('变成看得见的世界。') }}
      </h1>
      <p>
        {{ uiText('本地模型驱动的漫画创作工作台') }}
        <br />
        {{ uiText('从整本小说到角色、分镜与画面。') }}
      </p>
      <div class="login-orbit"></div>
    </div>
    <form class="login-form form" @submit.prevent="login">
      <LanguageSwitch class="login-language" />
      <span class="eyebrow">{{ uiText('欢迎回来') }}</span>
      <h2>{{ uiText('登录创作工作台') }}</h2>
      <p>{{ uiText('使用管理员账号进入漫画工作台。') }}</p>
      <label>
        {{ uiText('用户名') }}
        <input v-model="username" autocomplete="username" required />
      </label>
      <label>
        {{ uiText('密码') }}
        <input v-model="password" type="password" autocomplete="current-password" required />
      </label>
      <button class="primary" :disabled="checking">
        {{ checking ? uiText('正在连接…') : uiText('登录') }}
      </button>
      <p class="muted">
        {{ uiText('首次登录信息位于运行数据目录的 admin-initial-password.txt。') }}
      </p>
    </form>
  </main>
  <div v-else class="app-shell">
    <aside class="sidebar">
      <a class="brand" href="#" @click.prevent="page = 'overview'">
        <span class="brand-mark">{{ uiText('漫') }}</span>
        <div>
          {{ uiText('漫画工坊') }}
          <small>COMIC WORKFLOW</small>
        </div>
      </a>
      <nav :aria-label="uiText('主导航')" class="grouped-navigation">
        <section v-for="group in navGroups" :key="group.label" class="nav-group">
          <span class="nav-group-label">{{ uiText(group.label) }}</span>
          <button
            v-for="id in group.items"
            :key="id"
            :class="{ selected: page === id }"
            :aria-current="page === id ? 'page' : undefined"
            @click="navigate(id)"
          >
            <NavIcon :name="id" />
            <span>{{ uiText(nav.find((entry) => entry[0] === id)?.[1]) }}</span>
            <b v-if="id === 'tasks' && jobs.length">{{ jobs.length }}</b>
          </button>
        </section>
      </nav>
      <ServiceStatus />
    </aside>
    <div class="main-shell">
      <header class="topbar">
        <button :aria-label="uiText('返回上一页')" @click="returnToPrevious">
          {{ uiText('← 返回') }}
        </button>
        <div v-if="projectPages.includes(page) && hasWorkspace" class="workspace-context">
          <span class="eyebrow">{{ uiText('当前作品') }}</span>
          <strong>{{ project?.title || uiText('未命名作品') }}</strong>
        </div>
        <strong v-else class="page-context">
          {{ uiText(nav.find((n) => n[0] === page)?.[1]) }}
        </strong>
        <div class="actions">
          <span class="pill" :class="active ? 'running' : ''">
            {{
              active ? uiText('{count} 个任务执行或排队', { count: active }) : uiText('工作台空闲')
            }}
          </span>
          <LanguageSwitch />
          <button @click="api('/api/auth/logout', {}).then(expire)">
            {{ uiText('退出登录') }}
          </button>
        </div>
      </header>
      <main class="content">
        <template v-if="page === 'overview'">
          <section class="hero">
            <div>
              <span class="eyebrow">{{ uiText('你的下一部作品，从这里开始') }}</span>
              <h1>{{ uiText('让文字成为画面。') }}</h1>
              <p>
                {{ uiText('统一角色身份，编排故事节奏，逐步构建你的漫画世界。') }}
              </p>
              <button class="primary" @click="navigate('projects')">
                {{ uiText('选择作品 →') }}
              </button>
            </div>
            <div class="hero-art">
              <span>STORY</span>
              <span>CHARACTER</span>
              <span>FRAME</span>
            </div>
          </section>
          <div class="stat-grid">
            <article class="panel">
              <span>{{ uiText('人物角色') }}</span>
              <strong>{{ project?.characters.length || 0 }}</strong>
            </article>
            <article class="panel">
              <span>
                {{ project?.project_kind === 'book' ? uiText('章节制作单元') : uiText('本章分镜') }}
              </span>
              <strong>
                {{
                  project?.project_kind === 'book'
                    ? project.chapters.length
                    : project?.shots.length || 0
                }}
              </strong>
            </article>
            <article class="panel">
              <span>{{ uiText('整本索引覆盖') }}</span>
              <strong>
                {{ Math.round(library.coverage * 100) }}
                <small>%</small>
              </strong>
            </article>
            <article class="panel">
              <span>{{ uiText('待完成任务') }}</span>
              <strong>{{ active }}</strong>
            </article>
          </div>
          <div class="panel">
            <h2>{{ uiText('作品项目') }}</h2>
            <p>{{ uiText('在独立项目列表管理作品、切换与软删除。') }}</p>
            <button @click="navigate('projects')">
              {{ uiText('进入作品项目 →') }}
            </button>
          </div>
        </template>
        <ProjectPicker
          v-if="!hasWorkspace"
          :key="page"
          :area="uiText(nav.find((n) => n[0] === page)?.[1] || '作品')"
          @select="enterWorkspace"
        />
        <div
          v-if="projectPages.includes(page) && hasWorkspace"
          class="workspace-breadcrumb actions"
        >
          <button @click="workspace = undefined">{{ uiText('← 返回作品列表') }}</button>
          <span>{{ project?.title }}</span>
        </div>
        <NovelWorkspace
          v-if="page === 'novel' && hasWorkspace && project"
          :key="project.id"
          :project="project"
          :library="library"
          :busy="!!active"
          @refresh="refreshAll"
          @submit="submit"
          @manage="switchArea('analysis')"
        />
        <ChapterManager
          v-if="page === 'chapters' && project && hasWorkspace"
          :key="project.id + ':' + sectionEpoch"
          :busy="!!active"
          :is-chapter="project.project_kind === 'chapter'"
          @refresh="refreshAll"
          @submit="submit"
          @opened="refreshAll().then(() => switchArea('storyboard'))"
        />
        <CharacterLibrary
          v-if="page === 'characters' && project && hasWorkspace"
          :key="project.id + ':' + sectionEpoch"
          :busy="!!active"
          :characters="project.characters"
          :library="library"
          @refresh="refreshAll"
          @preview="show"
        />
        <template v-if="page === 'storyboard' && hasWorkspace">
          <div v-if="project?.project_kind === 'book'" class="panel">
            <h2>{{ uiText('全书按章节制作') }}</h2>
            <p>
              {{ uiText('故事板和分镜已归属各章。请打开章节，再生成图片、编辑气泡或导出。') }}
            </p>
            <button class="primary" @click="switchArea('chapters')">
              {{ uiText('进入章节工作台') }}
            </button>
          </div>
          <template v-else>
            <div class="section-head">
              <div>
                <h2>{{ uiText('分镜与出图') }}</h2>
                <p>{{ uiText('先拆解镜头，再单张或批量加入生成队列。') }}</p>
              </div>
              <div class="actions">
                <button @click="submit('/api/storyboard/decompose')">
                  {{ uiText('拆解分镜') }}
                </button>
                <button class="primary" @click="submit('/api/generate/start')">
                  {{ uiText('批量生成分镜') }}
                </button>
              </div>
            </div>

            <ProductionEditor
              v-if="project"
              :project="project"
              :busy="!!active"
              @refresh="refreshAll"
              @preview="show"
            />
            <PoseGuide @generate="submit('/api/storyboard/poses25')" />
            <p v-if="!project?.shots.length" class="empty">
              {{ uiText('完成小说内容分析后，点击拆解分镜。') }}
            </p>
            <div class="panel list-toolbar">
              <input
                v-model="shotQuery"
                @input="shotPage = 1"
                :aria-label="uiText('搜索分镜')"
                :placeholder="uiText('搜索场景、镜头描述或状态')"
              />
            </div>
            <div class="shot-grid">
              <article v-for="shot in visibleShots" :key="shot.id" class="panel">
                <button
                  v-if="shot.image_path"
                  class="asset"
                  @click="show(shot.image_path, '分镜 ' + shot.id)"
                >
                  <img :src="imageUrl(shot.image_path)" :alt="shot.description" loading="lazy" />
                </button>
                <div v-else class="state-placeholder">
                  {{ uiText('待生成画面') }}
                </div>
                <blockquote v-if="shot.caption" class="shot-caption">
                  {{ shot.caption }}
                </blockquote>
                <span class="eyebrow">
                  {{ uiText('镜头') }} {{ shot.index || shot.id }} ·
                  {{ shot.status }}
                </span>
                <h3>{{ shot.scene }}</h3>
                <p>{{ shot.description }}</p>
                <span v-if="shot.storyboard_cell_id" class="pill">
                  {{ uiText('本章故事板') }} {{ shot.storyboard_cell_id }}
                </span>
                <p v-if="shot.review_note" class="error">{{ shot.review_note }}</p>
                <p class="muted">{{ uiText('生成尺寸') }} {{ shot.panel_size?.join(' × ') }}</p>
                <label v-for="name in shot.characters" :key="name" class="shot-state-label">
                  {{ name }} {{ uiText('· 造型') }}
                  <select
                    :value="shot.look_override?.[name]?.replace('state:', '') || ''"
                    @change="
                      action('/api/shot/state', {
                        shot_id: shot.id,
                        character_id: project?.characters.find((c) => c.name === name)?.id,
                        state_id: ($event.target as HTMLSelectElement).value,
                      }).then(() => load())
                    "
                  >
                    <option value="">{{ uiText('默认造型') }}</option>
                    <option
                      v-for="state in library.characters[
                        project!.characters.find((c) => c.name === name)?.id || ''
                      ]?.states || []"
                      :key="state.id"
                      :value="state.id"
                      :disabled="!state.image"
                    >
                      {{ state.name }}{{ state.image ? '' : uiText('（先生成参考图）') }}
                    </option>
                  </select>
                </label>
                <div class="actions">
                  <label class="button">
                    {{ shot.pose_image ? uiText('更换动作参考') : uiText('上传动作参考') }}
                    <input
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      hidden
                      @change="uploadPose($event, shot.id)"
                    />
                  </label>
                  <button v-if="shot.pose_image" @click="show(shot.pose_image, '动作参考')">
                    {{ uiText('查看参考') }}
                  </button>
                  <button
                    v-if="shot.pose_image"
                    @click="
                      action('/api/shot/pose-clear', {
                        shot_id: shot.id,
                      }).then(() => load())
                    "
                  >
                    {{ uiText('清除参考') }}
                  </button>
                </div>
                <button @click="submit('/api/generate/single', { id: shot.id })">
                  {{ uiText('单张生成') }}
                </button>
              </article>
            </div>
          </template>
        </template>
        <PaginationBar
          v-if="page === 'storyboard' && hasWorkspace && project?.project_kind !== 'book'"
          v-model:page="shotPage"
          v-model:page-size="shotPageSize"
          :total="filteredShots.length"
          :pages="shotPages"
        />
        <TaskCenter v-if="page === 'tasks'" :jobs="jobs" @refresh="refreshJobs" />
        <StyleManager
          v-if="page === 'styles'"
          :key="sectionEpoch"
          @refresh="load"
          @preview="show"
        />
        <CreativeStudio
          v-if="page === 'studio'"
          :busy="!!active"
          @refresh="refreshAll"
          @preview="show"
        />
        <PromptLibrary v-if="page === 'editor'" :key="sectionEpoch" :busy="!!active" />
        <ProjectManager
          v-if="page === 'projects'"
          :key="sectionEpoch"
          @opened="openedProject"
          @preview="show"
          @started="refreshAll().then(() => navigate('tasks'))"
          @refresh="refreshAll"
        />
        <NarrativeEditor
          v-if="page === 'analysis' && hasWorkspace && project"
          :project="project"
          :busy="!!active"
          @refresh="refreshAll"
        />
        <RunLogs v-if="page === 'logs'" :key="sectionEpoch" />
        <AdvancedWorkspace
          v-if="page === 'workflows'"
          :key="'workflow-' + sectionEpoch"
          initial-tab="workflows"
          :busy="!!active"
          @refresh="refreshAll"
        />
        <ExportLibrary
          v-if="page === 'exports' && hasWorkspace"
          :project-id="project?.id || ''"
          :project-title="project?.title || ''"
          :busy="!!active"
          @submit="submit"
        />
        <template v-if="page === 'settings'">
          <SystemSettings :busy="!!jobs.length" />
        </template>
      </main>
    </div>
    <ImagePreview
      :path="preview"
      :caption="caption"
      :asset-project-id="project?.id"
      @refresh="refreshAll"
      @close="preview = ''"
    />
  </div>
  <GlobalToast />
</template>
