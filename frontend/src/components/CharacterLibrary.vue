<script setup lang="ts">
import { uiText } from '../i18n'
import { routeString } from '../route_context'
import { orderCharacters } from '../character_order'
import ModalDialog from './ModalDialog.vue'
import PoseGalleryPicker from './PoseGalleryPicker.vue'
import { characterImages } from '../character_images'
import { routeParams, setRouteParam } from '../route_context'
import PaginationBar from './PaginationBar.vue'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { action, api, imageUrl, notice } from '../api'
import type { Character, Library, AssetState } from '../api'
const props = defineProps<{ characters: Character[]; library: Library; busy: boolean }>()
const emit = defineEmits<{ refresh: []; preview: [path: string, caption: string] }>()
const regenerateEverything = ref(false)
const fillingStates = ref(false)
async function fillMissingStates(characterId = '') {
  if (fillingStates.value) return
  fillingStates.value = true
  try {
    if (
      await action(
        '/api/character/states/fill-missing',
        characterId ? { character_id: characterId } : {}
      )
    )
      emit('refresh')
  } finally {
    fillingStates.value = false
  }
}
const selectedId = ref(''),
  query = routeString('q'),
  dirty = ref(false),
  listPage = ref(1)
const listPages = computed(() =>
  Math.max(1, Math.ceil(filteredCharacters.value.length / characterPageSize.value))
)
const visibleCharacters = computed(() =>
  filteredCharacters.value.slice(
    (Math.min(listPage.value, listPages.value) - 1) * characterPageSize.value,
    Math.min(listPage.value, listPages.value) * characterPageSize.value
  )
)
watch(query, () => (listPage.value = 1))
function lockFeature(key: string) {
  locks.value[key] = true
  dirty.value = true
}
const characterPageSize = ref(20),
  statePageSize = ref(20)
const bodyTypes = ['纤细', '匀称', '健美', '丰腴', '壮实', '清瘦', '宽肩', '娇小']
const filteredCharacters = computed(() =>
  orderCharacters(props.characters).filter((c) =>
    [c.name, c.gender, c.age, c.identity].join(' ').includes(query.value)
  )
)
const selected = computed(() => props.characters.find((c) => c.id === selectedId.value))
const states = computed(() => props.library.characters[selectedId.value]?.states || [])
const stateQuery = routeString('state_q'),
  statePage = ref(1)
const filteredStates = computed(() =>
  states.value.filter((s) =>
    (s.name + ' ' + s.description + ' ' + s.chapter).includes(stateQuery.value)
  )
)
const statePages = computed(() =>
  Math.max(1, Math.ceil(filteredStates.value.length / statePageSize.value))
)
const stateRows = computed(() =>
  filteredStates.value.slice(
    (Math.min(statePage.value, statePages.value) - 1) * statePageSize.value,
    Math.min(statePage.value, statePages.value) * statePageSize.value
  )
)
const draft = ref<Partial<AssetState>>({})
const editing = ref(false)
const design = ref(''),
  brief = ref(''),
  features = ref<Record<string, string>>({}),
  locks = ref<Record<string, boolean>>({}),
  collisions = ref<any[]>([])
const sceneFields = [
  ['location', '位置与接触表面'],
  ['supporting_characters', '同框人物与位置'],
  ['pose', '本张姿势与动作'],
  ['body_orientation', '身体朝向'],
  ['body_support', '躯干与支撑关系'],
  ['hands', '手部动作与接触对象'],
  ['legs', '腿脚位置'],
  ['gaze', '视线与表情'],
  ['props', '道具与细节'],
  ['camera', '景别与机位'],
  ['lighting', '环境与光线'],
  ['clothing_details', '服装层次与材质'],
]
const featureFields = [
  ['face', '脸部骨相'],
  ['eyes', '眼型与眼距'],
  ['nose', '鼻形'],
  ['lips', '唇形'],
  ['brows', '眉形'],
  ['skin', '肤色与皮肤'],
  ['hair', '发型发色'],
  ['body', '身体比例'],
  ['build', '体态'],
  ['outfit', '默认服装'],
  ['asymmetry', '独特细节'],
  ['signature', '标志特征'],
]
async function redesign() {
  if (!selected.value) return
  const feature_overrides = Object.fromEntries(
    Object.entries(features.value).filter(([k, v]) => locks.value[k] && v.trim())
  )
  if (
    await action('/api/character/design', {
      id: selected.value.id,
      creative_brief: brief.value,
      feature_overrides,
      design: design.value,
    })
  ) {
    dirty.value = false
    emit('refresh')
  }
}
async function saveDesign() {
  if (!selected.value) return false
  const overrides = Object.fromEntries(
    Object.entries(features.value).filter(([k, v]) => locks.value[k] && v.trim())
  )
  if (
    await action('/api/character/update', {
      id: selected.value.id,
      design: design.value,
      creative_brief: brief.value,
      feature_overrides: overrides,
    })
  ) {
    dirty.value = false
    emit('refresh')
    return true
  }
  return false
}
async function checkDistinctness() {
  try {
    collisions.value = (await api('/api/character/distinctness')).collisions
  } catch (e) {
    notice.value = String(e)
  }
}
watch(selected, (c) => {
  if (c && !dirty.value && !editing.value) fillDraft(c)
})
function fillDraft(c: Character) {
  design.value = c.design
  brief.value = c.creative_brief || ''
  features.value = { ...c.hard_features, ...c.feature_overrides }
  locks.value = Object.fromEntries(Object.keys(c.feature_overrides || {}).map((k) => [k, true]))
  editing.value = false
}
function open(c: Character) {
  selectedId.value = c.id
  dirty.value = false
  fillDraft(c)
}
const detailInstruction = ref(''),
  detailGenerating = ref(false),
  detailProgress = ref('')
let detailRequest = 0
onBeforeUnmount(() => {
  detailRequest++
})
watch(editing, () => {
  detailRequest++
  detailGenerating.value = false
  detailProgress.value = ''
})
async function generateDetails() {
  if ((!detailInstruction.value.trim() && !pendingPose.value?.hint) || detailGenerating.value)
    return
  const token = ++detailRequest
  const snapshot = JSON.stringify(draft.value)
  detailGenerating.value = true
  detailProgress.value = '正在生成细节…'
  try {
    const result = await api('/api/character/state/preview-details', {
      character_id: selectedId.value,
      instruction: [pendingPose.value?.hint, detailInstruction.value.trim()]
        .filter(Boolean)
        .join('\n'),
      draft: draft.value,
    })
    if (!editing.value || token !== detailRequest) return
    if (JSON.stringify(draft.value) !== snapshot) {
      notice.value = '草稿已修改，未覆盖当前内容，请重新生成'
      return
    }
    const changed = sceneFields.filter(
      ([key]) => (draft.value.scene_details?.[key] || '') !== (result.scene_details[key] || '')
    ).length
    draft.value.scene_details = { ...result.scene_details }
    draft.value.pose_gallery_id = pendingPose.value?.id || ''
    draft.value.pose_gallery_hint = pendingPose.value?.hint || ''
    // Keep the user's description independent of the optional pose reference.
    if (result.description && !pendingPose.value) draft.value.description = result.description
    draft.value.scene_details_source = 'generated'
    draft.value.scene_plan = { inferred_fields: result.inferred_fields || [] }
    notice.value = changed
      ? `已更新 ${changed} 项细节，请确认后保存`
      : '模型未修改细节，请换一种更具体的要求后重试'
  } catch (error) {
    if (token === detailRequest) notice.value = String(error)
  } finally {
    if (token === detailRequest) {
      detailGenerating.value = false
      detailProgress.value = ''
    }
  }
}
const pendingPose = ref<{ id: string; hint: string; label: string }>()
function applyGalleryPose(pose: { id: string; name: string; angle: string }) {
  if (detailGenerating.value) return
  const label = [pose.name, pose.angle].filter(Boolean).join(' · ')
  pendingPose.value = { id: pose.id, label, hint: `姿势参考：${label}。保留当前服装和场景。` }
  notice.value = '已选姿势，可以补充要求后再生成细节'
}
function clearGalleryPose() {
  pendingPose.value = undefined
  if (draft.value.pose_gallery_id) {
    const details = { ...draft.value.scene_details }
    for (const key of [
      'pose',
      'body_orientation',
      'body_support',
      'hands',
      'legs',
      'gaze',
      'camera',
    ]) {
      delete details[key]
    }
    draft.value.scene_details = details
    draft.value.pose_gallery_id = ''
    draft.value.pose_gallery_hint = ''
    draft.value.scene_plan = {}
  }
  notice.value = '已清除姿势参考，请按需要修改文字描述并保存'
}

function referenceSnapshot(s: AssetState) {
  return s.versions?.at(-1)?.reference?.path || ''
}
function edit(s?: AssetState) {
  pendingPose.value = undefined
  detailInstruction.value = ''
  draft.value = s
    ? { ...s, scene_details: { ...(s.scene_details || {}) } }
    : {
        name: '',
        description: '',
        chapter: '',
        evidence: '',
        source: 'manual',
        scene_details: {},
      }
  if (s?.pose_gallery_id) {
    const id = s.pose_gallery_id
    const hint = s.pose_gallery_hint || ''
    pendingPose.value = {
      id,
      hint,
      label: hint.replace(/^姿势参考：|。保留当前服装和场景。$/g, '') || id,
    }
    if (!hint) {
      void api('/api/pose-gallery?q=' + encodeURIComponent(id))
        .then((result) => {
          const entry = result.items?.find((item: { id: string }) => item.id === id)
          if (entry && pendingPose.value?.id === id && draft.value.id === s.id) {
            const label = [entry.name, entry.angle].filter(Boolean).join(' · ')
            pendingPose.value = {
              id,
              label,
              hint: `姿势参考：${label}。保留当前服装和场景。`,
            }
          }
        })
        .catch(() => {
          /* The saved ID remains visible if the gallery is unavailable. */
        })
    }
  }
  editing.value = true
}
async function save(generateImage = false) {
  const saved = await action('/api/character/state', {
    ...draft.value,
    character_id: selectedId.value,
  })
  if (!saved) return
  emit('refresh')
  if (generateImage) {
    const queued = await action('/api/character/state/generate', {
      character_id: selectedId.value,
      state_id: saved.id,
    })
    if (!queued) return
    notice.value = '状态已保存，图片生成已提交'
  }
  editing.value = false
}
const deletingState = ref<AssetState>()
async function deleteState() {
  if (!deletingState.value) return
  if (
    await action('/api/character/state/delete', {
      character_id: selectedId.value,
      state_id: deletingState.value.id,
    })
  ) {
    deletingState.value = undefined
    emit('refresh')
  }
}
async function extractStates(s?: AssetState) {
  if (
    await action('/api/character/states/extract', {
      character_id: selectedId.value,
      state_id: s?.id,
    })
  ) {
    notice.value = s ? '场景细节重新提取任务已提交' : '角色服装与状态重新提取任务已提交'
    emit('refresh')
  }
}
async function generate(s: AssetState) {
  if (!selected.value?.main_visual && !selected.value?.face_source && !selected.value?.face_ref) {
    notice.value = '请先生成该角色的默认预设主视图，再生成状态图'
    return
  }
  await action('/api/character/state/generate', {
    character_id: selectedId.value,
    state_id: s.id,
  })
  emit('refresh')
}
async function upload(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0]
  if (!file) return
  const data = new FormData()
  data.append('id', selectedId.value)
  data.append('file', file)
  try {
    await api('/api/character/face-upload', data)
    notice.value = '面部参考已保存'
    emit('refresh')
  } catch (e) {
    notice.value = String(e)
  }
}
const images = characterImages

watch(selectedId, (id) => setRouteParam('character', id))
watch(
  () => routeParams.value.get('character'),
  (id) => {
    const c = props.characters.find((c) => c.id === id)
    if (c && selectedId.value !== id) open(c)
    else if (!id) selectedId.value = ''
  },
  { immediate: true }
)
</script>
<template>
  <div class="section-head">
    <div>
      <h2>{{ uiText('角色素材库') }}</h2>
      <p>{{ uiText('身份参考保持稳定，服装与场景状态独立管理。') }}</p>
    </div>
    <div class="actions character-batch-actions">
      <button
        class="primary"
        @click="
          action('/api/character/all-images', { missing_only: true }).then(() => emit('refresh'))
        "
      >
        {{ uiText('补齐默认预设') }}
      </button>
      <button @click="action('/api/character/all-images').then(() => emit('refresh'))">
        {{ uiText('重生成全部默认预设') }}
      </button>
      <button
        class="primary"
        :disabled="fillingStates || !characters.length"
        :title="uiText('补齐本作品所有角色缺少的服装与场景状态图片，保留已有图片')"
        @click="fillMissingStates()"
      >
        {{ fillingStates ? uiText('提交中…') : uiText('补齐所有状态图片') }}
      </button>
      <button class="primary" @click="regenerateEverything = true">
        {{ uiText('全部重新生成图片') }}
      </button>
    </div>
  </div>
  <div v-if="!selected">
    <div v-if="!characters.length" class="empty">
      {{ uiText('先完成小说分析，或整本人物提取。') }}
    </div>
    <div class="panel list-toolbar character-toolbar">
      <input
        v-model="query"
        :placeholder="uiText('搜索姓名、身份或年龄')"
        :aria-label="uiText('搜索角色')"
      />
      <button @click="emit('refresh')">{{ uiText('刷新角色资产') }}</button>
      <span class="muted">
        {{ busy ? uiText('生成中，每2秒刷新已完成资产') : uiText('可手动刷新最新资产') }}
      </span>
    </div>
    <div class="character-list">
      <article v-for="c in visibleCharacters" :key="c.id" class="panel character-row">
        <div class="character-row-header">
          <button class="portrait character-card" @click="open(c)">
            <img
              v-if="c.main_visual"
              :src="imageUrl(c.main_visual, c.asset_version)"
              :alt="c.name"
            />
            <span v-else>{{ c.name.slice(0, 1) }}</span>
          </button>
          <div class="character-row-copy">
            <h3>{{ c.name }}</h3>
            <small class="muted">{{ uiText('创建时间：') }}{{ c.created_at || '—' }}</small>
            <p>{{ [c.gender, c.age, c.identity].filter(Boolean).join(' · ') }}</p>
            <p>{{ c.hard_features?.body_type || c.hard_features?.build }}</p>
            <div class="badges">
              <span class="pill">{{ uiText('主图：') }}{{ uiText(c.image_status) }}</span>
              <span class="pill">
                {{ uiText('面部：') }}{{ c.face_ref ? uiText('已就绪') : uiText('待生成') }}
              </span>
              <span class="pill">
                {{ uiText('姿态：') }}{{ c.pose_status || uiText('待生成') }}
              </span>
              <span class="pill">
                {{ library.characters[c.id]?.states.length || 0 }}
                {{ uiText('种状态') }}
              </span>
            </div>
          </div>
          <div class="actions">
            <button @click="open(c)">{{ uiText('设定与状态') }}</button>
            <button
              :disabled="busy"
              @click="action('/api/character/images', { id: c.id }).then(() => emit('refresh'))"
            >
              {{ uiText('生成预设') }}
            </button>
          </div>
        </div>
        <div class="character-row-assets">
          <button
            v-for="[name, path] in images(c)"
            :key="name"
            class="asset"
            @click="emit('preview', path, c.name + ' · ' + name)"
          >
            <img :src="imageUrl(path, c.asset_version)" :alt="c.name + ' ' + name" loading="lazy" />
            <span>{{ name }}</span>
          </button>
          <p v-if="!images(c).length" class="muted">{{ uiText('尚未生成参考资产') }}</p>
        </div>
      </article>
    </div>
    <PaginationBar
      scope="characters"
      v-model:page="listPage"
      v-model:page-size="characterPageSize"
      :total="filteredCharacters.length"
      :pages="listPages"
    />
  </div>
  <template v-else>
    <div class="section-head">
      <button @click="selectedId = ''">{{ uiText('← 全部角色') }}</button>
      <h2>{{ selected.name }}</h2>
      <span class="pill">{{ selected.identity }}</span>
    </div>
    <div class="panel form" @input="dirty = true">
      <h3>{{ uiText('人物设定与身份参考') }}</h3>
      <button @click="emit('refresh')">{{ uiText('刷新角色资产') }}</button>
      <label>
        {{ uiText('身材类型') }}
        <select v-model="features.body_type" :disabled="busy" @change="lockFeature('body_type')">
          <option value="">{{ uiText('自定义 / 未指定') }}</option>
          <option v-for="t in bodyTypes" :key="t" :value="t">{{ t }}</option>
        </select>
      </label>
      <label>
        {{ uiText('身高描述') }}
        <input
          v-model="features.height"
          :disabled="busy"
          @input="lockFeature('height')"
          :placeholder="uiText('例如：约170cm；或比另一角色高半个头')"
        />
      </label>
      <label>
        {{ uiText('创作要求') }}
        <textarea
          v-model="brief"
          rows="3"
          :placeholder="
            uiText(
              '例如：成年女性，精致游戏CG，宽颧骨与柔和方下颌，厚下唇，健美曲线；晚宴穿修身短裙、丝袜和高跟鞋。按小说和场景调整。'
            )
          "
        />
      </label>
      <details>
        <summary>{{ uiText('面部、身体与服装特征 · 勾选后锁定') }}</summary>
        <p class="muted">
          {{
            uiText(
              '锁定项会传入角色图及分镜提示词，重新设计时保留。更改后需要重新出图才能看到效果。'
            )
          }}
        </p>
        <div class="two-column">
          <label v-for="[key, label] in featureFields" :key="key">
            <span>
              <input type="checkbox" v-model="locks[key]" />
              {{ uiText(label) }}
            </span>
            <input v-model="features[key]" @input="locks[key] = true" />
          </label>
        </div>
      </details>
      <textarea v-model="design" rows="5" :aria-label="uiText('角色人设')"></textarea>
      <div class="actions">
        <button @click="saveDesign()">{{ uiText('保存人设') }}</button>
        <button class="primary" @click="redesign">{{ uiText('按要求重新设计') }}</button>
        <button @click="checkDistinctness">{{ uiText('检查角色辨识度') }}</button>
        <label class="button">
          {{ uiText('上传真人面部参考') }}
          <input type="file" accept="image/*" hidden @change="upload" />
        </label>
        <button
          @click="action('/api/character/images', { id: selected.id }).then(() => emit('refresh'))"
        >
          {{ uiText('全部重新生成') }}
        </button>
      </div>
      <div v-if="selected.face_source" class="panel face-reference-panel">
        <div>
          <h4>{{ uiText('当前真人面部参考') }}</h4>
          <p>{{ uiText('重新生成时使用这张图片保持人物身份。') }}</p>
        </div>
        <button
          class="list-thumbnail"
          @click="emit('preview', selected.face_source, '真人面部参考')"
        >
          <img :src="imageUrl(selected.face_source)" :alt="uiText('已上传的真人面部参考')" />
        </button>
        <div class="actions">
          <button
            class="primary"
            @click="
              action('/api/character/images', { id: selected.id }).then(() => emit('refresh'))
            "
          >
            {{ uiText('按参考脸重新生成角色') }}
          </button>
          <button
            class="danger"
            @click="
              action('/api/character/face-clear', { id: selected.id }).then(() => emit('refresh'))
            "
          >
            {{ uiText('移除参考') }}
          </button>
        </div>
      </div>
      <p class="muted">
        {{ uiText('上传你有权使用的人脸照片。生成结果保留为独立资产；不同造型可分别重新生成。') }}
      </p>
      <p v-for="(c, i) in collisions" :key="i" class="error">
        {{ c.a }} / {{ c.b }}：{{ c.shared_labels.join('、')
        }}{{ uiText('。请调整骨相或五官比例，不能仅换饰品。') }}
      </p>
      <div class="asset-grid">
        <article v-for="[name, path] in images(selected)" :key="name" class="asset-tile">
          <button class="asset" @click="emit('preview', path, name)">
            <img :src="imageUrl(path, selected.asset_version)" :alt="name" loading="lazy" />
            <span>{{ name }}</span>
          </button>
          <button
            @click="
              action('/api/character/regenerate', {
                id: selected!.id,
                which: name,
              }).then(() => emit('refresh'))
            "
          >
            {{ uiText('重新生成') }}
          </button>
        </article>
      </div>
    </div>
    <div class="section-head">
      <div>
        <h3>{{ uiText('服装与场景状态') }}</h3>
        <p>
          {{
            uiText(
              '管理角色的服装与外观变化；场景图可包含同伴、司机等必要人物，分别说明位置与动作。'
            )
          }}
        </p>
      </div>
      <div class="actions">
        <button @click="extractStates()">{{ uiText('从原文重新提取') }}</button>
        <button
          class="primary"
          :disabled="!states.length"
          @click="action('/api/character/states/generate-all', { character_id: selectedId })"
        >
          {{ uiText('全部重新生成图片') }}
        </button>
        <button :disabled="fillingStates" @click="fillMissingStates(selectedId)">
          {{ uiText('补齐当前角色状态图片') }}
        </button>
        <button class="primary" @click="edit()">{{ uiText('＋ 新增状态') }}</button>
      </div>
    </div>
    <ModalDialog :open="editing" class="editor-dialog state-editor" @close="editing = false">
      <form class="form" @submit.prevent="save(false)">
        <h3>{{ draft.id ? uiText('编辑状态') : uiText('新增状态') }}</h3>
        <h4>{{ uiText('姿势参考（可选）') }}</h4>
        <div v-if="pendingPose" class="actions">
          <span>{{ uiText('当前参考姿势：') }}{{ pendingPose.label }}</span>
          <button type="button" :disabled="detailGenerating" @click="clearGalleryPose">
            {{ uiText('清空参考姿势') }}
          </button>
          <small v-if="pendingPose.id !== draft.pose_gallery_id">
            {{ uiText('生成细节后应用此姿势') }}
          </small>
        </div>
        <p v-else class="muted">
          {{ uiText('未选择参考姿势。旧状态描述如仍写有姿势，可直接编辑。') }}
        </p>
        <PoseGalleryPicker
          :text="detailInstruction || draft.description || ''"
          :disabled="detailGenerating"
          @select="applyGalleryPose"
        />
        <label>
          {{ uiText('状态名称') }}
          <input
            v-model="draft.name"
            required
            maxlength="100"
            :placeholder="uiText('例如：第三章 · 雨夜外套')"
          />
        </label>
        <label>
          {{ uiText('章节 / 场景') }}
          <input v-model="draft.chapter" />
        </label>
        <label>
          {{ uiText('服装、发型与状态描述') }}
          <textarea v-model="draft.description" required maxlength="6000" rows="4"></textarea>
        </label>
        <label>
          {{ uiText('原文依据') }}
          <textarea v-model="draft.evidence" rows="2"></textarea>
        </label>
        <section class="form">
          <h4>{{ uiText('场景与动作细节') }}</h4>

          <p class="muted">
            {{
              uiText(
                '每项只写一种明确状态，例如“双眼微闭”；不写备选、旁白和连续动作。留空时，生成前结合原文整理为以当前角色为主体、包含必要同框人物的单一时刻画面。'
              )
            }}
          </p>
          <label>
            {{ uiText('一句话生成细节') }}
            <textarea
              v-model="detailInstruction"
              rows="2"
              maxlength="2000"
              :disabled="detailGenerating"
              :placeholder="uiText('例如：坐在车后座，左手拿手袋，右手整理围巾，看向窗外')"
            />
          </label>
          <div class="actions">
            <button
              type="button"
              :disabled="(!detailInstruction.trim() && !pendingPose?.hint) || detailGenerating"
              @click="generateDetails"
            >
              {{ detailGenerating ? uiText('生成中…') : uiText('生成 / 重新生成细节') }}
            </button>
            <span class="muted">
              {{ detailProgress || uiText('仅填写当前草稿，确认保存后生效') }}
            </span>
          </div>
          <div class="two-column">
            <label v-for="[key, label] in sceneFields" :key="key">
              {{ uiText(label) }}
              <textarea
                :value="draft.scene_details?.[key] || ''"
                rows="2"
                @input="
                  draft.scene_details = {
                    ...(draft.scene_details || {}),
                    [key]: ($event.target as HTMLTextAreaElement).value,
                  }
                "
              />
            </label>
          </div>
        </section>
        <div class="actions">
          <button type="submit" :disabled="detailGenerating">
            {{ uiText('仅保存') }}
          </button>
          <button type="button" class="primary" :disabled="detailGenerating" @click="save(true)">
            {{ uiText('保存并生成图片') }}
          </button>
        </div>
      </form>
    </ModalDialog>
    <div class="panel list-toolbar">
      <input
        :aria-label="uiText('搜索角色状态')"
        v-model="stateQuery"
        @input="statePage = 1"
        :placeholder="uiText('搜索状态、服装或章节')"
      />
    </div>
    <div class="panel table-scroll">
      <table class="task-table state-table">
        <thead>
          <tr>
            <th>{{ uiText('参考图') }}</th>
            <th>{{ uiText('状态名称') }}</th>
            <th>{{ uiText('章节 / 场景') }}</th>
            <th>{{ uiText('服装与状态') }}</th>
            <th>{{ uiText('来源') }}</th>
            <th>{{ uiText('操作') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="s in stateRows" :key="s.id">
            <td>
              <button
                v-if="s.image"
                class="list-thumbnail"
                @click="emit('preview', s.image, s.name)"
              >
                <img :src="imageUrl(s.image)" :alt="s.name" />
              </button>
              <span v-else class="muted">{{ uiText('待生成') }}</span>
            </td>
            <td>{{ s.name }}</td>
            <td>{{ s.chapter }}</td>
            <td>{{ s.description }}</td>
            <td>
              {{ s.source === 'extracted' ? uiText('原文提取') : uiText('手动编辑') }}
              <small v-if="s.stale">{{ uiText('需重新核对') }}</small>
              <small v-if="s.needs_regeneration">
                {{ uiText('细节已更新，图片待重新生成') }}
              </small>
            </td>
            <td>
              <div class="actions">
                <button @click="edit(s)">{{ uiText('编辑') }}</button>
                <button @click="extractStates(s)">
                  {{ uiText('重新提取场景细节') }}
                </button>
                <button class="danger" :disabled="busy" @click="deletingState = s">
                  {{ uiText('删除') }}
                </button>
                <button class="primary" @click="generate(s)">
                  {{ s.image ? uiText('重新生成') : uiText('单独生成') }}
                </button>
              </div>
              <button
                v-if="referenceSnapshot(s)"
                @click="emit('preview', referenceSnapshot(s), '本次使用的身份参考')"
              >
                {{ uiText('查看本次身份参考') }}
              </button>
              <small v-if="s.versions?.at(-1)?.sampling?.steps">
                {{ uiText('生成设置：') }}{{ s.versions?.at(-1)?.sampling?.steps }}
                {{ uiText('步') }}
              </small>
              <details v-if="s.versions?.length">
                <summary>{{ uiText('历史版本') }}</summary>
                <button
                  v-for="v in s.versions"
                  :key="v.path"
                  @click="emit('preview', v.path, v.description)"
                >
                  {{ uiText('查看') }} {{ v.revision }}
                </button>
              </details>
            </td>
          </tr>
          <tr v-if="!stateRows.length">
            <td colspan="6" class="empty">{{ uiText('暂无匹配的状态') }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <PaginationBar
      scope="states"
      v-model:page="statePage"
      v-model:page-size="statePageSize"
      :total="filteredStates.length"
      :pages="statePages"
    />
    <div v-if="Object.keys(selected.extra_looks).length" class="panel">
      <h3>{{ uiText('历史造型') }}</h3>
      <p v-for="(c, i) in collisions" :key="i" class="error">
        {{ c.a }} / {{ c.b }}：{{ c.shared_labels.join('、')
        }}{{ uiText('。请调整骨相或五官比例，不能仅换饰品。') }}
      </p>
      <div class="asset-grid">
        <template v-for="(look, name) in selected.extra_looks" :key="name">
          <button
            v-if="look.main_visual && !String(name).startsWith('state:')"
            class="asset"
            @click="emit('preview', look.main_visual, String(name))"
          >
            <img :src="imageUrl(look.main_visual)" :alt="String(name)" />
            <span>{{ name }}</span>
          </button>
        </template>
      </div>
    </div>
  </template>
  <ModalDialog :open="regenerateEverything" @close="regenerateEverything = false">
    <h3>{{ uiText('重新生成全部角色图片？') }}</h3>
    <p>{{ uiText('包含所有角色的默认预设与服装状态图，上传的真人参考照片保留。') }}</p>
    <button
      class="primary"
      @click="
        action('/api/character/all-assets').then((result) => {
          if (result) regenerateEverything = false
        })
      "
    >
      {{ uiText('确认重新生成') }}
    </button>
  </ModalDialog>
  <ModalDialog
    :open="!!deletingState"
    class="delete-task-dialog"
    @close="deletingState = undefined"
  >
    <h3>{{ uiText('删除状态“') }}{{ deletingState?.name }}”？</h3>
    <button class="danger" :disabled="busy" @click="deleteState">
      {{ uiText('确认删除') }}
    </button>
  </ModalDialog>
</template>
