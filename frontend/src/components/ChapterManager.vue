<script setup lang="ts">
import { uiText } from '../i18n'
import { routeString } from '../route_context'
import ModalDialog from './ModalDialog.vue'
import PoseGalleryPicker from './PoseGalleryPicker.vue'
import { poseInstruction } from '../pose_hint'
import ImagePreview from './ImagePreview.vue'
import { routeParams, setRouteParam } from '../route_context'
import PaginationBar from './PaginationBar.vue'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { action, api, imageUrl, notice } from '../api'
interface ChapterRow {
  id: string
  number: number
  title: string
  chars: number
  cells: number
  shots: number
  done: number
  refine_status: string
  error: string
  start: number
  end: number
  storyboard_outdated?: boolean
  has_export?: boolean
  created_at?: string
  created_at_inferred?: boolean
}
interface Book {
  id: string
  title: string
  prepared: boolean
  source_chars: number
  chapters: ChapterRow[]
  cast_conflicts: { name: string; reason: string }[]
  split_warning: string
}
const props = defineProps<{ busy: boolean; isChapter: boolean }>()
const emit = defineEmits<{ refresh: []; submit: [path: string, body: unknown]; opened: [] }>()
const book = ref<Book>(),
  detail = ref<any>(),
  selected = ref(''),
  query = routeString('q'),
  listPage = ref(1),
  deleting = ref<ChapterRow>()
const filtered = computed(() =>
  (book.value?.chapters || []).filter((r) => (r.title + ' ' + r.number).includes(query.value))
)
const pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize.value)))
const chapterProgress = computed(() => {
  const chapters = book.value?.chapters || []
  return [
    { label: '故事板', done: chapters.filter((row) => row.cells > 0).length },
    {
      label: '分镜',
      done: chapters.filter((row) => row.shots > 0 && !row.storyboard_outdated).length,
    },
    {
      label: '出图',
      done: chapters.filter(
        (row) => row.shots > 0 && row.done >= row.shots && !row.storyboard_outdated
      ).length,
    },
    { label: '已有导出', done: chapters.filter((row) => row.has_export).length },
  ]
})
const rows = computed(() =>
  filtered.value.slice(
    (Math.min(listPage.value, pages.value) - 1) * pageSize.value,
    Math.min(listPage.value, pages.value) * pageSize.value
  )
)
async function remove() {
  if (
    deleting.value &&
    (await action('/api/book/chapter/delete', { chapter_id: deleting.value.id }))
  ) {
    deleting.value = undefined
    detail.value = undefined
    await load()
    emit('refresh')
  }
}
let stopped = false,
  timer: ReturnType<typeof setTimeout> | undefined
async function load() {
  try {
    book.value = await api('/api/book')
    const id = routeParams.value.get('chapter')
    if (id && detail.value && !shotDraft.value) {
      const updated = await api('/api/book/chapter/' + id)
      if (routeParams.value.get('chapter') === id) detail.value = updated
    }
    if (id && !detail.value) {
      const row = book.value!.chapters.find((r) => r.id === id)
      if (row) await inspect(row)
    }
  } catch (error) {
    notice.value = String(error)
  }
}
async function poll() {
  await load()
  if (!stopped) timer = setTimeout(poll, 4000)
}
async function inspect(row: ChapterRow) {
  shotPage.value = 1
  selected.value = row.id
  setRouteParam('chapter', row.id)
  try {
    detail.value = await api('/api/book/chapter/' + row.id)
  } catch (error) {
    notice.value = String(error)
  }
}
async function open(row: ChapterRow) {
  if (await action('/api/book/chapter/open', { chapter_id: row.id })) {
    emit('refresh')
    emit('opened')
  }
}
async function parent() {
  if (await action('/api/book/open', {})) {
    await load()
    emit('refresh')
  }
}
watch(
  () => routeParams.value.get('chapter'),
  (id) => {
    if (!id) detail.value = undefined
    else if (book.value) {
      const row = book.value.chapters.find((r) => r.id === id)
      if (row) void inspect(row)
    }
  }
)
onMounted(poll)
onUnmounted(() => {
  stopped = true
  clearTimeout(timer)
})

const shotPage = ref(1),
  shotPageSize = ref(20),
  shotQuery = ref(''),
  shotDraft = ref<any>(),
  shotProps = ref(''),
  preview = ref('')
const shotFields = [
  ['scene', '场景 / 具体位置'],
  ['description', '画面描述与环境'],
  ['shot_type', '景别'],
  ['camera', '机位与视角'],
  ['composition', '构图'],
  ['action', '互动动作 · 单一瞬间'],
  ['expression', '表情'],
  ['gaze', '视线'],
  ['focus', '视觉焦点'],
  ['lighting', '光线'],
  ['time_of_day', '时间'],
  ['mood', '氛围'],
]
const filteredShots = computed(() =>
  (detail.value?.shots || []).filter((s: any) =>
    [s.index, s.scene, s.description, ...s.characters].join(' ').includes(shotQuery.value)
  )
)
const shotPages = computed(() =>
  Math.max(1, Math.ceil(filteredShots.value.length / shotPageSize.value))
)
const shotRows = computed(() =>
  filteredShots.value.slice(
    (Math.min(shotPage.value, shotPages.value) - 1) * shotPageSize.value,
    Math.min(shotPage.value, shotPages.value) * shotPageSize.value
  )
)
const rebuilding = ref(false)
function showPreview(path: string) {
  preview.value = path
}
const poseTarget = ref('')
function applyShotPose(pose: any) {
  shotInstruction.value = poseInstruction(
    pose.name,
    pose.angle,
    poseTarget.value || shotDraft.value?.characters?.[0]
  )
  notice.value = '姿势已填入要求，可补充后点击生成镜头细节'
}
const shotInstruction = ref(''),
  shotGenerating = ref(false)
async function completeShot() {
  if (!shotInstruction.value.trim() || shotGenerating.value) return
  const id = shotDraft.value.id,
    snapshot = JSON.stringify(shotDraft.value)
  shotGenerating.value = true
  try {
    const result = await api('/api/book/chapter/shot/preview-details', {
      chapter_id: selected.value,
      shot_id: id,
      instruction: shotInstruction.value,
      draft: shotDraft.value,
    })
    if (!shotDraft.value || shotDraft.value.id !== id) return
    if (JSON.stringify(shotDraft.value) !== snapshot) {
      notice.value = '草稿已修改，未覆盖当前内容'
      return
    }
    Object.assign(shotDraft.value, result.details)
    shotProps.value = (shotDraft.value.props || []).join('、')
    notice.value = '镜头细节已完善，请确认后保存'
  } catch (error) {
    notice.value = String(error)
  } finally {
    shotGenerating.value = false
  }
}
function editShot(shot: any) {
  shotInstruction.value = ''
  poseTarget.value = shot.characters?.[0] || ''
  shotDraft.value = {
    ...JSON.parse(JSON.stringify(shot)),
    character_actions: { ...(shot.character_actions || {}) },
    char_positions: { ...(shot.char_positions || {}) },
    character_outfits: { ...(shot.character_outfits || {}) },
  }
  shotProps.value = (shot.props || []).join('、')
}
async function saveShot() {
  if (
    await action('/api/book/chapter/shot/save', {
      chapter_id: selected.value,
      shot_id: shotDraft.value.id,
      details: {
        ...shotDraft.value,
        props: shotProps.value
          .split(/[、,，\n]/)
          .map((s) => s.trim())
          .filter(Boolean),
      },
    })
  )
    shotDraft.value = undefined
}
const pageSize = ref(20)
</script>
<template>
  <div class="section-head">
    <div>
      <h2>{{ uiText('章节工作台') }}</h2>
      <p>{{ uiText('全书人物统一去重，每章独立精修、拆镜和出图。') }}</p>
    </div>
    <button v-if="isChapter" :disabled="busy" @click="parent">{{ uiText('返回全书') }}</button>
  </div>
  <div v-if="!detail" class="panel">
    <div class="section-head">
      <div>
        <h3>{{ book?.title }}</h3>
        <p>
          {{ book?.source_chars.toLocaleString() || 0 }} {{ uiText('字 ·') }}
          {{ book?.chapters.length || 0 }} {{ uiText('个章节 / 制作单元') }}
        </p>
      </div>
      <div class="actions">
        <button @click="emit('submit', '/api/book/prepare', {})">
          {{ uiText('识别原文章节') }}
        </button>
        <button class="primary" @click="emit('submit', '/api/book/refine', {})">
          {{ uiText('逐章精修故事板') }}
        </button>
        <button @click="emit('submit', '/api/book/storyboard', {})">
          {{ uiText('逐章展开分镜') }}
        </button>
      </div>
    </div>
    <div v-if="book?.chapters.length" class="actions" :aria-label="uiText('章节制作进度')">
      <span v-for="stage in chapterProgress" :key="stage.label" class="pill">
        {{ uiText(stage.label) }} {{ stage.done }} / {{ book.chapters.length }}
      </span>
    </div>
    <p class="muted">
      {{
        uiText(
          '原文有章节标题时直接精确拆分；无标题时由模型识别叙事边界。长章节可分为多个制作单元，全部原文保留。故事板数量随情节决定，25格联系表仅用于预览。'
        )
      }}
    </p>
    <p v-if="book?.split_warning" class="error">{{ book.split_warning }}</p>
    <details v-if="book?.cast_conflicts.length" class="review-notes">
      <summary>
        {{ uiText('人物待核对 ·') }} {{ book.cast_conflicts.length }} {{ uiText('项') }}
      </summary>
      <ul>
        <li v-for="(conflict, i) in book.cast_conflicts" :key="i">
          {{ conflict.name }}：{{ conflict.reason }}
        </li>
      </ul>
    </details>
  </div>
  <div v-if="!detail" class="panel list-toolbar">
    <input
      :aria-label="uiText('搜索章节')"
      :placeholder="uiText('搜索章节名称或序号')"
      v-model="query"
      @input="listPage = 1"
    />
  </div>
  <p v-if="!detail && !book?.chapters.length" class="empty">
    {{ uiText('先保存全文，再识别章节；也可直接点击“逐章精修故事板”自动建立章节清单。') }}
  </p>
  <div v-else-if="!detail" class="panel chapter-table">
    <table>
      <thead>
        <tr>
          <th>{{ uiText('章节') }}</th>
          <th>{{ uiText('原文字数') }}</th>
          <th>{{ uiText('故事板') }}</th>
          <th>{{ uiText('分镜 / 完成') }}</th>
          <th>{{ uiText('状态') }}</th>
          <th>{{ uiText('创建时间') }}</th>
          <th>{{ uiText('操作') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="row.id" :class="{ active: row.id === selected }">
          <td>
            <strong>{{ row.number }}. {{ row.title }}</strong>
            <small>{{ row.start }}—{{ row.end }}</small>
            <p v-if="row.error" class="error">{{ row.error }}</p>
          </td>
          <td>{{ row.chars.toLocaleString() }}</td>
          <td>{{ row.cells }}</td>
          <td>{{ row.shots }} / {{ row.done }}</td>
          <td>
            <span class="pill">{{ uiText(row.refine_status) }}</span>
            <small v-if="row.storyboard_outdated">{{ uiText('分镜待同步') }}</small>
            <small v-else-if="row.has_export">{{ uiText('已有导出') }}</small>
          </td>
          <td
            class="nowrap"
            :title="row.created_at_inferred ? uiText('历史章节缺少独立时间，沿用作品创建时间') : ''"
          >
            {{ row.created_at || '—' }}
          </td>
          <td>
            <div class="actions">
              <button @click="inspect(row)">{{ uiText('查看详情') }}</button>
              <button
                :disabled="busy"
                @click="emit('submit', '/api/book/sample', { chapter_id: row.id })"
              >
                {{ uiText('生成样章') }}
              </button>
              <button class="danger" :disabled="busy" @click="deleting = row">
                {{ uiText('删除') }}
              </button>
              <button @click="emit('submit', '/api/book/refine', { chapter_id: row.id })">
                {{ uiText('精修 / 续跑') }}
              </button>
              <button @click="emit('submit', '/api/book/storyboard', { chapter_id: row.id })">
                {{ uiText('展开分镜') }}
              </button>
              <button class="primary" :disabled="busy || !row.cells" @click="open(row)">
                {{ uiText('打开本章制作') }}
              </button>
            </div>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
  <PaginationBar
    v-if="!detail"
    v-model:page="listPage"
    v-model:page-size="pageSize"
    :total="filtered.length"
    :pages="pages"
  />
  <ModalDialog :open="!!deleting" class="delete-task-dialog" @close="deleting = undefined">
    <h3>{{ uiText('删除章节“') }}{{ deleting?.title }}”？</h3>
    <div class="actions">
      <button class="danger" @click="remove">{{ uiText('确认删除') }}</button>
    </div>
  </ModalDialog>
  <section v-if="detail" class="panel">
    <button @click="setRouteParam('chapter', '')">{{ uiText('← 返回章节列表') }}</button>
    <div class="section-head">
      <div>
        <h3>{{ detail.title }}</h3>
        <p>{{ detail.core_task }}</p>
      </div>
      <span class="pill">
        {{ detail.cells.length }} {{ uiText('个故事板节拍 ·') }} {{ detail.shots.length }}
        {{ uiText('个分镜') }}
      </span>
    </div>
    <p v-for="(warning, i) in detail.warnings" :key="i" class="error">{{ warning }}</p>
    <p v-if="detail.storyboard_outdated" class="error">
      {{ uiText('本章故事板已更新。重新展开分镜前，已有图仍可预览。') }}
    </p>
    <h3>{{ uiText('镜头图片与细节') }}</h3>
    <button @click="rebuilding = true">{{ uiText('重新展开本章分镜') }}</button>
    <button @click="action('/api/book/chapter/shot/extract', { chapter_id: selected })">
      {{ uiText('从原文提取本章全部镜头细节') }}
    </button>
    <div class="list-toolbar actions">
      <input
        v-model="shotQuery"
        @input="shotPage = 1"
        :placeholder="uiText('搜索镜头、角色或场景')"
      />
      <button @click="inspect(book!.chapters.find((r) => r.id === selected)!)">
        {{ uiText('刷新镜头') }}
      </button>
      <button class="primary" @click="open(book!.chapters.find((r) => r.id === selected)!)">
        {{ uiText('进入本章出图') }}
      </button>
    </div>
    <p v-if="!detail.shots.length" class="empty">
      {{ uiText('本章尚未展开分镜；先展开分镜，再进入本章出图。') }}
    </p>
    <div v-else class="table-scroll">
      <table class="task-table">
        <thead>
          <tr>
            <th>{{ uiText('图片') }}</th>
            <th>{{ uiText('镜头 / 状态') }}</th>
            <th>{{ uiText('人物引用') }}</th>
            <th>{{ uiText('画面与互动') }}</th>
            <th>{{ uiText('操作') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="shot in shotRows" :key="shot.id">
            <td>
              <button
                v-if="shot.image_path || shot.raw_image_path"
                class="list-thumbnail"
                @click="showPreview(shot.image_path || shot.raw_image_path)"
              >
                <img
                  :src="imageUrl(shot.image_path || shot.raw_image_path, shot.image_version)"
                  :alt="uiText('镜头 ') + shot.index"
                  loading="lazy"
                />
              </button>
              <span v-else class="muted">{{ uiText('尚未出图') }}</span>
            </td>
            <td>
              <strong>
                {{ uiText('第') }} {{ shot.index }} {{ uiText('镜 ·') }}
                {{ shot.shot_type }}
              </strong>
              <p>{{ uiText(shot.status) }}</p>
              <small>{{ shot.scene }}</small>
            </td>
            <td>
              <span v-for="name in shot.characters" :key="name" class="pill">
                {{ name }}
              </span>
            </td>
            <td>
              <p>{{ shot.description }}</p>
              <blockquote v-if="shot.caption">{{ shot.caption }}</blockquote>
              <small>{{ shot.action }}</small>
              <p v-if="shot.review_note" class="muted">{{ shot.review_note }}</p>
            </td>
            <td>
              <div class="actions">
                <button @click="editShot(shot)">
                  {{ uiText('查看 / 编辑细节') }}
                </button>
                <button
                  v-if="shot.review_note?.includes('模型未展开')"
                  @click="
                    action('/api/book/chapter/shot/save', {
                      chapter_id: selected,
                      shot_id: shot.id,
                      details: {},
                      confirm_beat: true,
                    })
                  "
                >
                  {{ uiText('确认本镜节拍') }}
                </button>
                <button
                  class="primary"
                  :disabled="detail.storyboard_outdated"
                  @click="
                    action('/api/book/chapter/shot/generate', {
                      chapter_id: selected,
                      shot_id: shot.id,
                    })
                  "
                >
                  {{
                    shot.image_path || shot.raw_image_path
                      ? uiText('重新生成这一镜')
                      : uiText('生成这一镜')
                  }}
                </button>
                <button
                  @click="
                    action('/api/book/chapter/shot/extract', {
                      chapter_id: selected,
                      shot_id: shot.id,
                    })
                  "
                >
                  {{ uiText('从原文提取细节') }}
                </button>
                <button v-if="shot.raw_image_path" @click="showPreview(shot.raw_image_path)">
                  {{ uiText('查看原图') }}
                </button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
      <PaginationBar
        v-model:page="shotPage"
        v-model:page-size="shotPageSize"
        :total="filteredShots.length"
        :pages="shotPages"
      />
    </div>
    <details>
      <summary>{{ uiText('本章精修故事板 · 不限制25格') }}</summary>
      <article v-for="cell in detail.cells" :key="cell.cell" class="chapter-beat">
        <strong>{{ cell.cell }} · {{ cell.shot_type }} · {{ cell.subject_action }}</strong>
        <p>{{ cell.environment }}</p>
        <blockquote>{{ cell.quote }}</blockquote>
        <span class="pill">
          {{ uiText('对应分镜') }}
          {{
            detail.shots.filter(
              (shot: any) => String(shot.storyboard_cell_id) === String(cell.cell)
            ).length
          }}
          个
        </span>
        <span v-if="cell.needs_review" class="pill failed">
          {{ uiText('原文依据需核对') }}
        </span>
      </article>
    </details>
  </section>
  <ModalDialog :open="rebuilding" @close="rebuilding = false">
    <h3>{{ uiText('重新展开本章分镜？') }}</h3>
    <p>{{ uiText('将替换本章镜头列表。完成后请补充细节，再重新生成图片。') }}</p>
    <button
      class="primary"
      @click="
        action('/api/book/storyboard', { chapter_id: selected, force: true }).then((result) => {
          if (result) rebuilding = false
        })
      "
    >
      {{ uiText('确认重新展开') }}
    </button>
  </ModalDialog>
  <ModalDialog :open="!!shotDraft" class="editor-dialog" @close="shotDraft = undefined">
    <form v-if="shotDraft" class="form" @submit.prevent="saveShot">
      <h3>{{ uiText('第') }} {{ shotDraft.index }} {{ uiText('镜 · 画面与多人细节') }}</h3>
      <details v-if="shotDraft.generation_inputs?.workflow">
        <summary>{{ uiText('上次出图参数') }}</summary>
        <p>
          {{ shotDraft.generation_inputs.workflow }}
          · {{ shotDraft.generation_inputs.resolution?.join('×') }}
          <template v-if="shotDraft.generation_inputs.sampling?.steps">
            · {{ shotDraft.generation_inputs.sampling.steps }} {{ uiText('步') }}
          </template>
          {{ uiText('· 参考图') }}
          {{ shotDraft.generation_inputs.references?.length || 0 }} {{ uiText('张') }}
        </p>
        <p v-for="lora in shotDraft.generation_inputs.loras" :key="lora.filename">
          {{ lora.filename }} · {{ lora.strength }}
        </p>
        <pre>{{ shotDraft.generation_inputs.prompt }}</pre>
      </details>
      <label v-if="shotDraft.characters?.length > 1">
        {{ uiText('调整哪位角色的姿势') }}
        <select v-model="poseTarget">
          <option v-for="name in shotDraft.characters" :key="name" :value="name">
            {{ name }}
          </option>
        </select>
      </label>
      <PoseGalleryPicker
        :text="shotInstruction || shotDraft.description || ''"
        :disabled="shotGenerating"
        @select="applyShotPose"
      />
      <p class="muted">
        {{
          uiText(
            '保持人物与素材引用；按一个明确瞬间描述各自动作、接触关系和站位。保存后需重新出图才会应用。'
          )
        }}
      </p>
      <label>
        {{ uiText('一句话完善镜头') }}
        <textarea
          v-model="shotInstruction"
          :disabled="shotGenerating"
          rows="2"
          maxlength="2000"
          :placeholder="uiText('描述各人物动作、站位、互动关系或需要补充的叙事信息')"
        />
      </label>
      <button
        type="button"
        :disabled="shotGenerating || !shotInstruction.trim()"
        @click="completeShot"
      >
        {{ shotGenerating ? uiText('完善中…') : uiText('生成 / 重新生成镜头细节') }}
      </button>
      <label>
        {{ uiText('图下旁白 / 原文说明') }}
        <textarea
          v-model="shotDraft.caption"
          rows="3"
          maxlength="1000"
          :placeholder="uiText('必要的时空、因果和叙述，独立显示在图片下方')"
        />
      </label>
      <div class="two-column">
        <label v-for="[key, label] in shotFields" :key="key">
          {{ uiText(label) }}
          <textarea v-model="shotDraft[key]" rows="2" maxlength="4000" />
        </label>
      </div>
      <section v-for="name in shotDraft.characters" :key="name" class="panel">
        <h4>{{ name }} {{ uiText('· 已引用人物') }}</h4>
        <label>
          {{ uiText('本镜头穿着') }}
          <textarea v-model="shotDraft.character_outfits[name]" maxlength="1200" rows="2" />
        </label>
        <label>
          {{ uiText('本镜头动作') }}
          <textarea v-model="shotDraft.character_actions[name]" maxlength="1200" rows="2" />
        </label>
        <label>
          {{ uiText('画面站位') }}
          <textarea v-model="shotDraft.char_positions[name]" maxlength="1200" rows="2" />
        </label>
        <small v-if="shotDraft.look_override?.[name]">
          {{ uiText('造型引用：') }}{{ shotDraft.look_override[name] }}
        </small>
      </section>
      <details v-if="shotDraft.action_beats?.length" open>
        <summary>{{ uiText('完整动作过程 · 当前画面仅呈现所选定格') }}</summary>
        <ol>
          <li v-for="(beat, i) in shotDraft.action_beats" :key="i">{{ beat }}</li>
        </ol>
      </details>
      <label>
        {{ uiText('道具 · 顿号分隔') }}
        <input v-model="shotProps" />
      </label>
      <details>
        <summary>{{ uiText('原文依据与对话') }}</summary>
        <blockquote>{{ shotDraft.source_quote || shotDraft.source_text }}</blockquote>
        <p v-for="(line, i) in shotDraft.dialogues" :key="i">{{ line.speaker }}：{{ line.text }}</p>
      </details>
      <button type="submit" class="primary">{{ uiText('保存镜头细节') }}</button>
    </form>
  </ModalDialog>
  <ImagePreview
    :path="preview"
    :asset-project-id="detail?.id"
    @close="preview = ''"
    @refresh="load"
  />
</template>
