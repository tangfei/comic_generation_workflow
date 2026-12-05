<script setup lang="ts">
import { uiText } from '../i18n'
import { ref, watch } from 'vue'
import PoseGalleryPicker from './PoseGalleryPicker.vue'
import { poseInstruction } from '../pose_hint'
import { api, action, notice } from '../api'
const props = defineProps<{ project: any; busy: boolean }>()
const emit = defineEmits<{ refresh: []; preview: [path: string, caption: string] }>()
const selected = ref(''),
  draft = ref<any>(),
  layout = ref<any[]>([]),
  mode = ref('page'),
  layouts = ref<any[]>([])
const posePlanning = ref(false),
  poseTarget = ref(''),
  poseInstructionDraft = ref('')
function applyPose(pose: any) {
  poseInstructionDraft.value = poseInstruction(
    pose.name,
    pose.angle,
    poseTarget.value || draft.value?.characters?.[0]
  )
  notice.value = '姿势已填入要求，可补充后点击生成细节'
}
async function completePose() {
  if (!draft.value || posePlanning.value || !poseInstructionDraft.value.trim()) return
  const id = draft.value.id,
    snapshot = JSON.stringify(draft.value)
  posePlanning.value = true
  try {
    const result = await api('/api/shot/preview-details', {
      shot_id: id,
      draft: draft.value,
      instruction: poseInstructionDraft.value,
    })
    if (draft.value?.id === id && JSON.stringify(draft.value) === snapshot) {
      Object.assign(draft.value, result.details)
      notice.value = '姿势已整理到当前草稿，请确认后保存'
    } else notice.value = '草稿已修改，未覆盖当前内容'
  } catch (e) {
    notice.value = String(e)
  } finally {
    posePlanning.value = false
  }
}
const geometry = ['x', 'y', 'w', 'h', 'font_size']
watch(
  () => props.project.id,
  () => {
    selected.value = ''
    draft.value = undefined
  }
)
async function edit(shot: any) {
  selected.value = shot.id
  draft.value = JSON.parse(JSON.stringify(shot))
  poseTarget.value = shot.characters?.[0] || ''
  poseInstructionDraft.value = ''
  try {
    layout.value = (await api('/api/bubble/layout?shot_id=' + encodeURIComponent(shot.id))).layout
  } catch (e) {
    notice.value = String(e)
  }
}
async function save() {
  const shots = props.project.shots.map((s: any) => (s.id === selected.value ? draft.value : s))
  if (await action('/api/storyboard/save', { shots })) emit('refresh')
}
async function bubbles(preview = false) {
  const result = await action('/api/bubble/' + (preview ? 'preview' : 'save'), {
    id: selected.value,
    layout: layout.value,
  })
  if (result?.preview_path) emit('preview', result.preview_path, '气泡预览')
  if (result && !preview) emit('refresh')
}
async function catalog() {
  try {
    layouts.value = (await api('/api/layout/list')).layouts
  } catch (e) {
    notice.value = String(e)
  }
}
async function run(path: string, body: any = {}) {
  if (await action(path, body)) emit('refresh')
}
function addDialogue() {
  draft.value.dialogues.push({ speaker: '', text: '', kind: 'speech' })
}
</script>
<template>
  <section class="panel form">
    <h3>{{ uiText('制作与排版') }}</h3>
    <button :disabled="busy" @click="run('/api/auto/start')">
      {{ uiText('一键完成本章') }}
    </button>
    <div class="actions">
      <button :disabled="busy" @click="run('/api/storyboard/enhance')">
        {{ uiText('整理镜头') }}
      </button>
      <button :disabled="busy" @click="run('/api/storyboard/director')">
        {{ uiText('导演分析') }}
      </button>
      <button :disabled="busy" @click="run('/api/storyboard/shot')">
        {{ uiText('新增镜头') }}
      </button>
      <button :disabled="busy" @click="run('/api/storyboard/grid25')">
        {{ uiText('生成镜头联系表') }}
      </button>
      <button
        v-if="project.grid25_image"
        @click="emit('preview', project.grid25_image, '镜头联系表')"
      >
        {{ uiText('查看联系表') }}
      </button>
      <button @click="run('/api/generate/pause')">{{ uiText('暂停生成') }}</button>
      <button @click="run('/api/generate/resume')">{{ uiText('继续生成') }}</button>
      <button @click="run('/api/generate/cancel')">{{ uiText('取消生成') }}</button>
    </div>
    <div class="actions">
      <select v-model="mode">
        <option value="page">{{ uiText('分格页') }}</option>
        <option value="webtoon">{{ uiText('条漫') }}</option>
        <option value="hybrid">{{ uiText('混排') }}</option>
      </select>
      <button :disabled="busy" @click="run('/api/layout/plan', { mode, force: true })">
        {{ uiText('规划分页') }}
      </button>
      <button :disabled="busy" @click="run('/api/page/compose')">
        {{ uiText('合成页面') }}
      </button>
      <button @click="catalog">{{ uiText('加载版式列表') }}</button>
    </div>
    <div v-for="p in project.pages" :key="p.id" class="actions">
      <span>
        {{ uiText('第') }} {{ p.index }} {{ uiText('页 ·') }}
        {{ p.layout_name || p.layout_id }}
      </span>
      <select
        v-if="layouts.length"
        :value="p.layout_id"
        :disabled="busy"
        @change="
          run('/api/page/set-layout', {
            page_id: p.id,
            layout_id: ($event.target as HTMLSelectElement).value,
          })
        "
      >
        <option
          v-for="l in layouts.filter((x) => x.panels === p.shot_ids.length)"
          :value="l.id"
          :key="l.id"
        >
          {{ l.name }}
        </option>
      </select>
      <button v-if="p.image_path" @click="emit('preview', p.image_path, '第' + p.index + '页')">
        {{ uiText('预览页面') }}
      </button>
    </div>
    <label>
      {{ uiText('编辑分镜') }}
      <select
        :aria-label="uiText('编辑分镜')"
        :value="selected"
        @change="
          edit(project.shots.find((s: any) => s.id === ($event.target as HTMLSelectElement).value))
        "
      >
        <option disabled value="">{{ uiText('选择镜头') }}</option>
        <option v-for="s in project.shots" :key="s.id" :value="s.id">
          {{ s.index }} · {{ s.scene || s.description.slice(0, 30) }}
        </option>
      </select>
    </label>
    <fieldset v-if="draft" :disabled="busy || posePlanning" class="form">
      <label v-if="draft.characters?.length > 1">
        {{ uiText('调整哪位角色的姿势') }}
        <select v-model="poseTarget">
          <option v-for="name in draft.characters" :key="name" :value="name">
            {{ name }}
          </option>
        </select>
      </label>
      <PoseGalleryPicker
        v-if="draft.characters?.length"
        :text="draft.description || ''"
        :disabled="posePlanning"
        @select="applyPose"
      />
      <label v-if="draft.characters?.length">
        {{ uiText('姿势与补充要求') }}
        <textarea
          v-model="poseInstructionDraft"
          rows="3"
          maxlength="2000"
          :placeholder="uiText('先选择姿势，也可直接填写要求；确认后手动生成细节')"
        />
      </label>
      <button
        v-if="draft.characters?.length"
        type="button"
        :disabled="posePlanning || !poseInstructionDraft.trim()"
        @click="completePose"
      >
        {{ posePlanning ? uiText('整理中…') : uiText('生成 / 重新生成细节') }}
      </button>
      <label>
        {{ uiText('场景') }}
        <input v-model="draft.scene" />
      </label>
      <label>
        {{ uiText('画面描述') }}
        <textarea v-model="draft.description" rows="4" />
      </label>
      <div class="two-column">
        <label
          v-for="[key, label] in [
            ['shot_type', '景别'],
            ['camera', '机位'],
            ['composition', '构图'],
            ['lighting', '灯光'],
            ['action', '动作'],
            ['expression', '表情'],
          ]"
          :key="key"
        >
          {{ uiText(label) }}
          <input v-model="draft[key]" />
        </label>
      </div>
      <label>
        {{ uiText('原文依据') }}
        <textarea v-model="draft.source_text" />
      </label>
      <h4>{{ uiText('对白与旁白') }}</h4>
      <div v-for="(d, i) in draft.dialogues" :key="i" class="dialogue-row">
        <input v-model="d.speaker" :placeholder="uiText('说话人')" :aria-label="uiText('说话人')" />
        <select v-model="d.kind" :aria-label="uiText('对白类型')">
          <option value="speech">{{ uiText('对白') }}</option>
          <option value="narration">{{ uiText('旁白') }}</option>
          <option value="sfx">{{ uiText('音效') }}</option>
        </select>
        <textarea v-model="d.text" :aria-label="uiText('台词')" />
        <button class="danger" @click="draft.dialogues.splice(i, 1)">
          {{ uiText('删除') }}
        </button>
      </div>
      <div class="actions">
        <button @click="addDialogue">{{ uiText('新增台词') }}</button>
        <button class="primary" @click="save">{{ uiText('保存分镜与台词') }}</button>
        <button @click="run('/api/shot/skip', { id: selected })">
          {{ uiText('跳过 / 恢复镜头') }}
        </button>
      </div>
      <h4>{{ uiText('气泡位置与文字') }}</h4>
      <p class="muted">
        {{ uiText('坐标及大小使用画布归一化比例（0—1）；预览确认后保存。留空可使用自动排版。') }}
      </p>
      <details v-for="(b, i) in layout" :key="i">
        <summary>{{ uiText('气泡') }} {{ i + 1 }} · {{ b.text }}</summary>
        <label>
          {{ uiText('文字') }}
          <textarea v-model="b.text" />
        </label>
        <div class="two-column">
          <label v-for="key in geometry" :key="key">
            {{ key }}
            <input
              type="number"
              v-model.number="b[key]"
              :step="key === 'font_size' ? 1 : 0.01"
              :min="0"
              :max="key === 'font_size' ? 256 : 1"
            />
          </label>
        </div>
      </details>
      <div class="actions">
        <button @click="bubbles(true)">{{ uiText('预览气泡') }}</button>
        <button @click="bubbles()">{{ uiText('保存气泡') }}</button>
        <button @click="run('/api/bubble/auto', { id: selected })">
          {{ uiText('自动排版气泡') }}
        </button>
      </div>
    </fieldset>
  </section>
</template>
