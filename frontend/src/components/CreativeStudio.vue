<script setup lang="ts">
import { uiText } from '../i18n'
import { routeString } from '../route_context'
import ModalDialog from './ModalDialog.vue'
import PoseGalleryPicker from './PoseGalleryPicker.vue'
import { poseInstruction, replacePoseHint } from '../pose_hint'
import { routeParams, setRouteParam } from '../route_context'
import PaginationBar from './PaginationBar.vue'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { api, action, notice, imageUrl } from '../api'
defineProps<{ busy: boolean }>()
const emit = defineEmits<{ refresh: []; preview: [path: string, caption: string] }>()
const catalog = ref<any>(),
  items = ref<any[]>([]),
  query = routeString('q'),
  mode = routeString('mode'),
  page = ref(1),
  pages = ref(1),
  total = ref(0),
  editing = ref(routeParams.value.get('view') === 'new'),
  deleting = ref<any>(),
  pending = ref(false),
  preview = ref(''),
  previewJob = ref(''),
  detail = ref<any>()
const pageSize = ref(20)
const statusLabels: Record<string, string> = {
  queued: '排队中',
  running: '生成中',
  cancelling: '取消中',
  done: '已完成',
  failed: '失败',
  cancelled: '已取消',
}
const empty = () => ({
  title: '',
  subtitle: '',
  topic: '',
  mode: 'poster',
  style_id: '',
  layout_id: '',
  color_ids: [] as string[],
  reference_image: '',
  reference_mode: 'identity',
  extra: '',
  seed: 888001,
  random_seed: true,
  rewrite: true,
  overlay_text: true,
  emoji_grid: 3,
  emoji_text_mode: 'overlay',
  emoji_texts: [] as string[],
})
function applyStudioPose(pose: any) {
  draft.value.extra = replacePoseHint(
    draft.value.extra || '',
    poseInstruction(pose.name, pose.angle)
  )
  notice.value = '姿势参考已更新到补充要求'
}
const draft = ref(empty()),
  emojiText = ref('')
const selectedMode = computed(() =>
  catalog.value?.modes.find((m: any) => m.id === draft.value.mode)
)
let stopped = false,
  timer: ReturnType<typeof setTimeout>
function search() {
  page.value = 1
  void load()
}
function changePage(delta: number) {
  page.value += delta
  void load()
}
async function load() {
  try {
    const data = await api(
      '/api/studio/history?page_size=' +
        pageSize.value +
        '&page=' +
        page.value +
        '&q=' +
        encodeURIComponent(query.value) +
        '&mode=' +
        mode.value
    )
    items.value = data.items
    const id = routeParams.value.get('creation')
    if (id && !detail.value) detail.value = items.value.find((r) => r.id === id)
    pages.value = data.pages
    page.value = data.page
    total.value = data.total
  } catch (e) {
    notice.value = String(e)
  }
}
async function poll() {
  await load()
  if (previewJob.value) {
    try {
      const job = await api('/api/jobs/' + previewJob.value + '/detail')
      if (job.state === 'done') {
        preview.value = job.result?.prompt || JSON.stringify(job.result, null, 2)
        previewJob.value = ''
      } else if (['failed', 'cancelled'].includes(job.state)) {
        preview.value = job.error || '任务已取消'
        previewJob.value = ''
      } else preview.value = job.message || '等待提示词生成…'
    } catch (e) {
      notice.value = String(e)
    }
  }
  if (!stopped) timer = setTimeout(poll, 3000)
}
function create(item?: any) {
  draft.value = { ...empty(), ...(item || {}) }
  draft.value.color_ids = [...(draft.value.color_ids || [])]
  emojiText.value = (draft.value.emoji_texts || []).join('\n')
  preview.value = ''
  editing.value = true
  setRouteParam('creation', '')
  setRouteParam('view', 'new')
  detail.value = undefined
}
function backToList() {
  editing.value = false
  setRouteParam('view', '')
}
watch(
  () => routeParams.value.get('view'),
  (value) => (editing.value = value === 'new')
)
const styleQuery = ref(''),
  styleGroup = ref(''),
  stylePage = ref(1),
  stylePageSize = ref(12)
const styleGroups = computed(() => [
  ...new Set<string>(
    (catalog.value?.styles || []).map((s: any) => s.group_zh || s.group || '其他')
  ),
])
const filteredStyles = computed(() =>
  (catalog.value?.styles || []).filter(
    (s: any) =>
      (!styleGroup.value || (s.group_zh || s.group || '其他') === styleGroup.value) &&
      (s.id + ' ' + s.name + ' ' + s.name_zh).toLowerCase().includes(styleQuery.value.toLowerCase())
  )
)
const visibleStyles = computed(() =>
  filteredStyles.value.slice(
    (stylePage.value - 1) * stylePageSize.value,
    stylePage.value * stylePageSize.value
  )
)
function payload() {
  return {
    ...draft.value,
    emoji_texts: emojiText.value
      .split('\n')
      .map((s) => s.trim())
      .filter(Boolean),
  }
}
async function generate() {
  if (pending.value) return
  pending.value = true
  try {
    const data = await action('/api/studio/generate', payload())
    if (data) {
      backToList()
      query.value = ''
      mode.value = ''
      page.value = 1
      await load()
      emit('refresh')
    }
  } finally {
    pending.value = false
  }
}
async function jobAction(item: any, operation: 'retry' | 'cancel') {
  const path =
    operation === 'retry'
      ? '/api/jobs/' + item.job_id + '/retry'
      : '/api/job/' + item.job_id + '/cancel'
  if (await action(path, {})) {
    await load()
    emit('refresh')
  }
}
async function compile() {
  const data = await action('/api/studio/rewrite-preview', payload())
  if (data?.job_id) {
    previewJob.value = data.job_id
    preview.value = '提示词预览正在排队…'
    emit('refresh')
  }
}
async function upload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  const body = new FormData()
  body.append('file', file)
  try {
    draft.value.reference_image = (await api('/api/studio/upload-ref', body)).path
  } catch (e) {
    notice.value = String(e)
  }
  input.value = ''
}
async function remove() {
  if (await action('/api/studio/delete', { id: deleting.value.id })) {
    deleting.value = undefined
    await load()
  }
}
onMounted(async () => {
  try {
    catalog.value = await api('/api/studio/catalog')
  } catch (e) {
    notice.value = String(e)
  }
  void poll()
})
onUnmounted(() => {
  stopped = true
  clearTimeout(timer)
})
</script>
<template>
  <template v-if="!editing">
    <div class="section-head">
      <div>
        <h2>{{ uiText('独立创作') }}</h2>
        <p>{{ uiText('海报、封面、社媒图文与表情包，独立管理每次创作。') }}</p>
      </div>
      <div class="actions">
        <button @click="load">{{ uiText('刷新列表') }}</button>
        <button class="primary" @click="create()">{{ uiText('新建创作') }}</button>
      </div>
    </div>
    <div class="panel list-toolbar">
      <input
        :aria-label="uiText('搜索创作')"
        :placeholder="uiText('搜索标题或创作主题')"
        v-model="query"
        @change="search()"
      />
      <select :aria-label="uiText('创作类型筛选')" v-model="mode" @change="search()">
        <option value="">{{ uiText('全部类型') }}</option>
        <option v-for="m in catalog?.modes" :key="m.id" :value="m.id">{{ m.name }}</option>
      </select>
      <button @click="search()">{{ uiText('搜索') }}</button>
    </div>
    <div class="panel table-scroll">
      <table class="task-table studio-table">
        <thead>
          <tr>
            <th>{{ uiText('预览') }}</th>
            <th>{{ uiText('标题 / 主题') }}</th>
            <th>{{ uiText('类型与画风') }}</th>
            <th>{{ uiText('状态 / 进度') }}</th>
            <th>{{ uiText('尺寸') }}</th>
            <th>{{ uiText('创建时间') }}</th>
            <th>{{ uiText('操作') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="i in items" :key="i.id">
            <td>
              <button
                v-if="i.image"
                class="list-thumbnail"
                @click="emit('preview', i.image, i.title || i.topic)"
              >
                <img :src="imageUrl(i.image)" :alt="i.title || i.topic" loading="lazy" />
              </button>
              <span v-else class="muted">{{ uiText('等待出图') }}</span>
            </td>
            <td>
              <strong>{{ i.title || i.topic }}</strong>
              <small>{{ i.topic }}</small>
            </td>
            <td>
              {{ i.mode_name || i.mode }}
              <small>{{ i.style_id }}</small>
            </td>
            <td>
              <span class="pill">{{ uiText(statusLabels[i.state] || i.state) }}</span>
              <small v-if="i.state === 'running'">{{ Math.round((i.progress || 0) * 100) }}%</small>
              <small v-if="!i.image">{{ i.message }}</small>
            </td>
            <td class="nowrap">{{ i.size?.join(' × ') || '—' }}</td>
            <td class="nowrap">
              {{ i.created_ts ? new Date(i.created_ts * 1000).toLocaleString() : i.created_at }}
            </td>
            <td>
              <div class="actions">
                <button
                  v-if="i.image"
                  @click="
                    () => {
                      detail = i
                      setRouteParam('creation', i.id)
                    }
                  "
                >
                  {{ uiText('详情') }}
                </button>
                <button v-if="i.image" @click="create(i)">
                  {{ uiText('再次创作') }}
                </button>
                <button
                  v-if="['failed', 'cancelled'].includes(i.state) && i.job_id"
                  @click="jobAction(i, 'retry')"
                >
                  {{ uiText('重试') }}
                </button>
                <button
                  v-if="['queued', 'running'].includes(i.state) && i.job_id"
                  class="danger"
                  @click="jobAction(i, 'cancel')"
                >
                  {{ uiText('取消') }}
                </button>
                <a
                  v-if="i.image"
                  class="button"
                  download
                  :href="'/api/download?path=' + encodeURIComponent(i.image)"
                >
                  {{ uiText('下载') }}
                </a>
                <button
                  v-if="!['queued', 'running', 'cancelling'].includes(i.state)"
                  class="danger"
                  @click="deleting = i"
                >
                  {{ uiText('删除') }}
                </button>
              </div>
            </td>
          </tr>
          <tr v-if="!items.length">
            <td colspan="7" class="empty">
              {{ uiText('暂无匹配的创作，点击“新建创作”开始。') }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <PaginationBar
      v-model:page="page"
      v-model:page-size="pageSize"
      :total="total"
      :pages="pages"
      @change="load"
    />
  </template>
  <section v-if="editing" class="studio-create-page">
    <div class="section-head">
      <div>
        <button class="text-button" @click="backToList">
          {{ uiText('← 返回创作列表') }}
        </button>
        <h2>{{ uiText('新建独立创作') }}</h2>
        <p>{{ uiText('设置内容与画风，使用本地模型生成海报、插画或图文作品。') }}</p>
      </div>
    </div>
    <form class="form studio-create-form" @submit.prevent="generate">
      <div class="two-column">
        <label>
          {{ uiText('创作类型') }}
          <select
            :aria-label="uiText('创作类型')"
            v-model="draft.mode"
            @change="draft.layout_id = ''"
          >
            <option v-for="m in catalog?.modes" :key="m.id" :value="m.id">
              {{ m.name }}
            </option>
          </select>
        </label>
      </div>
      <section class="panel studio-style-selector">
        <div class="section-head">
          <div>
            <h3>{{ uiText('选择画风') }}</h3>
            <p>
              {{ uiText('默认使用系统画风，也可选择编号风格。参考图可点击放大。') }}
            </p>
          </div>
          <button type="button" :class="{ primary: !draft.style_id }" @click="draft.style_id = ''">
            {{ uiText('使用默认画风') }}
          </button>
        </div>
        <div class="list-toolbar">
          <input
            v-model="styleQuery"
            :aria-label="uiText('搜索创作画风')"
            :placeholder="uiText('搜索编号、名称')"
            @input="stylePage = 1"
          />
          <select v-model="styleGroup" :aria-label="uiText('画风分类')" @change="stylePage = 1">
            <option value="">{{ uiText('全部分类') }}</option>
            <option v-for="g in styleGroups" :key="g" :value="g">{{ g }}</option>
          </select>
        </div>
        <div class="studio-style-grid">
          <article
            v-for="s in visibleStyles"
            :key="s.id"
            class="studio-style-card"
            :class="{ selected: draft.style_id === s.id }"
          >
            <button type="button" class="studio-style-pick" @click="draft.style_id = s.id">
              <img
                v-if="s.image"
                :src="imageUrl(s.image)"
                :alt="s.name_zh || s.name"
                loading="lazy"
              />
              <span v-else class="style-no-preview">{{ uiText('暂无参考图') }}</span>
              <strong>{{ s.name_zh || s.name }}</strong>
              <small>{{ s.id }}</small>
            </button>
            <button
              v-if="s.image"
              type="button"
              class="style-enlarge"
              :aria-label="uiText('放大') + (s.name_zh || s.name)"
              @click="emit('preview', s.image, s.name_zh || s.name)"
            >
              {{ uiText('放大预览') }}
            </button>
          </article>
        </div>
        <p v-if="!visibleStyles.length" class="empty">{{ uiText('没有匹配画风') }}</p>
        <PaginationBar
          v-model:page="stylePage"
          v-model:page-size="stylePageSize"
          :total="filteredStyles.length"
        />
      </section>
      <p class="muted">{{ selectedMode?.desc }} · {{ selectedMode?.size.join(' × ') }}</p>
      <label>
        {{ uiText('创作主题') }}
        <textarea
          v-model="draft.topic"
          rows="4"
          required
          :placeholder="uiText('描述主体、动作、场景与想表达的内容')"
        />
      </label>
      <div class="two-column">
        <label>
          {{ uiText('标题') }}
          <input v-model="draft.title" />
        </label>
        <label>
          {{ uiText('副标题') }}
          <input v-model="draft.subtitle" />
        </label>
      </div>
      <div class="two-column">
        <label v-if="selectedMode?.layouts?.length">
          {{ uiText('版式') }}
          <select v-model="draft.layout_id">
            <option value="">{{ uiText('自动选择') }}</option>
            <option v-for="l in selectedMode.layouts" :key="l.id" :value="l.id">
              {{ l.name }}
            </option>
          </select>
        </label>
        <label>
          {{ uiText('参考图用途') }}
          <select v-model="draft.reference_mode">
            <option value="identity">{{ uiText('保留主体身份') }}</option>
            <option value="style">{{ uiText('参考画风') }}</option>
          </select>
        </label>
      </div>
      <div class="reference-upload">
        <label class="button">
          {{ uiText('上传参考图') }}
          <input type="file" accept="image/png,image/jpeg,image/webp" hidden @change="upload" />
        </label>
        <button
          v-if="draft.reference_image"
          type="button"
          class="list-thumbnail"
          @click="emit('preview', draft.reference_image, '创作参考图')"
        >
          <img :src="imageUrl(draft.reference_image)" :alt="uiText('创作参考图')" />
        </button>
        <button v-if="draft.reference_image" type="button" @click="draft.reference_image = ''">
          {{ uiText('移除参考图') }}
        </button>
      </div>
      <details>
        <summary>{{ uiText('高级创作设置') }}</summary>
        <div class="form">
          <label>
            {{ uiText('补充要求') }}
            <textarea v-model="draft.extra" rows="3" />
          </label>
          <details>
            <summary>{{ uiText('人物姿势参考（可选）') }}</summary>
            <PoseGalleryPicker
              :text="draft.topic + ' ' + draft.extra"
              :disabled="pending"
              @select="applyStudioPose"
            />
          </details>
          <label class="inline-check">
            <input type="checkbox" v-model="draft.random_seed" />
            {{ uiText('每次随机生成（关闭后使用固定种子复现）') }}
          </label>
          <label>
            {{ uiText('固定种子') }}
            <input
              type="number"
              min="0"
              v-model.number="draft.seed"
              :disabled="draft.random_seed"
            />
          </label>
          <label class="inline-check">
            <input type="checkbox" v-model="draft.rewrite" />
            {{ uiText('自动优化提示词') }}
          </label>
          <label class="inline-check">
            <input type="checkbox" v-model="draft.overlay_text" />
            {{ uiText('后期排版标题') }}
          </label>
          <label v-if="catalog?.colors?.length">
            {{ uiText('主题色') }}
            <select multiple v-model="draft.color_ids">
              <option v-for="c in catalog.colors" :key="c.id" :value="c.id">
                {{ c.name }}
              </option>
            </select>
          </label>
          <template v-if="draft.mode === 'emoji'">
            <label>
              {{ uiText('表情网格') }}
              <select v-model.number="draft.emoji_grid">
                <option :value="2">2 × 2</option>
                <option :value="3">3 × 3</option>
                <option :value="4">4 × 4</option>
              </select>
            </label>
            <label>
              {{ uiText('表情配文（每行一句）') }}
              <textarea v-model="emojiText" rows="4" />
            </label>
          </template>
        </div>
      </details>
      <pre v-if="preview" class="prompt-preview">{{ preview }}</pre>
      <div class="actions">
        <button
          type="button"
          :disabled="pending || !!previewJob || !draft.topic.trim()"
          @click="compile"
        >
          {{ uiText('预览提示词') }}
        </button>
        <button class="primary" :disabled="pending || !draft.topic.trim()">
          {{ uiText('加入生成队列') }}
        </button>
      </div>
    </form>
  </section>
  <ModalDialog
    :open="!!detail"
    class="editor-dialog"
    @close="
      () => {
        detail = undefined
        setRouteParam('creation', '')
      }
    "
  >
    <template v-if="detail">
      <div class="section-head">
        <h3>{{ detail.title || detail.topic }}</h3>
        <button
          @click="
            () => {
              detail = undefined
              setRouteParam('creation', '')
            }
          "
        >
          {{ uiText('返回列表') }}
        </button>
      </div>
      <button class="asset" @click="emit('preview', detail.image, detail.topic)">
        <img :src="imageUrl(detail.image)" :alt="detail.topic" />
      </button>
      <p>{{ detail.topic }}</p>
      <details>
        <summary>{{ uiText('生成参数与提示词') }}</summary>
        <p>{{ uiText('种子') }} {{ detail.seed }} · {{ detail.elapsed }} {{ uiText('秒') }}</p>
        <pre class="prompt-preview">{{ detail.prompt }}</pre>
      </details>
    </template>
  </ModalDialog>
  <ModalDialog :open="!!deleting" class="delete-task-dialog" @close="deleting = undefined">
    <h3>{{ uiText('确认删除这个创作作品吗？') }}</h3>
    <div class="actions">
      <button class="danger" @click="remove">{{ uiText('确认删除') }}</button>
    </div>
  </ModalDialog>
</template>
