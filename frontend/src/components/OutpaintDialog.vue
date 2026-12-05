<script setup lang="ts">
import { uiText } from '../i18n'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import ModalDialog from './ModalDialog.vue'
import { api, imageUrl, notice } from '../api'
const props = defineProps<{ open: boolean; source: string; assetProjectId?: string }>()
const emit = defineEmits<{ close: []; applied: [path: string] }>()
const info = ref<any>(),
  rows = ref<any[]>([]),
  choices = ref<{ id: string; strength: number }[]>([]),
  result = ref<any>()
const busy = ref(false),
  progress = ref(''),
  scene = ref(''),
  feather = ref(0),
  seed = ref(-1)
const pad = ref({ left: 128, right: 128, top: 0, bottom: 0 })
let token = 0
const selected = (id: string) => choices.value.find((c) => c.id === id)
const dimensions = computed(() =>
  info.value
    ? [
        Math.ceil((info.value.width + pad.value.left + pad.value.right) / 32) * 32,
        Math.ceil((info.value.height + pad.value.top + pad.value.bottom) / 32) * 32,
      ]
    : []
)
watch(
  () => [props.open, props.source],
  async () => {
    const current = ++token
    busy.value = false
    result.value = undefined
    progress.value = ''
    info.value = undefined
    if (!props.open || !props.source) return
    try {
      const [source, catalog] = await Promise.all([
        api('/api/outpaint/info?path=' + encodeURIComponent(props.source)),
        api('/api/loras'),
      ])
      if (current !== token) return
      info.value = source
      rows.value = catalog.items.filter((r: any) => r.enabled && r.family === 'qwen_image_2.1')
      choices.value = JSON.parse(JSON.stringify(catalog.profiles.outpaint || []))
      if (!choices.value.length) {
        const first = rows.value.find((r: any) => r.purpose === 'outpaint')
        if (first) choices.value = [{ id: first.id, strength: 1 }]
      }
    } catch (error) {
      if (current === token) notice.value = String(error)
    }
  },
  { immediate: true }
)
onBeforeUnmount(() => {
  token++
})
function choose(row: any, checked: boolean) {
  choices.value = choices.value.filter((c) => c.id !== row.id)
  if (checked) choices.value.push({ id: row.id, strength: 1 })
}
async function poll(id: string, current: number) {
  while (props.open && current === token) {
    const job = await api('/api/jobs/' + id + '/detail')
    if (current !== token || !props.open) return
    progress.value = job.message || '等待执行'
    if (job.state === 'done') return job.result
    if (['failed', 'cancelled'].includes(job.state))
      throw new Error(job.error || job.message || '任务未完成')
    await new Promise((resolve) => setTimeout(resolve, 1500))
  }
}
async function generate() {
  if (!info.value || busy.value) return
  const current = token
  busy.value = true
  result.value = undefined
  try {
    const job = await api('/api/outpaint/start', {
      source_path: props.source,
      source_version: info.value.source_version,
      asset_project_id: props.assetProjectId,
      ...pad.value,
      scene: scene.value,
      feather: feather.value,
      seed: seed.value,
      loras: choices.value,
    })
    progress.value = '扩图任务已提交'
    const value = await poll(job.job_id, current)
    if (value?.outpaint_id && current === token)
      result.value = await api('/api/outpaint/result/' + value.outpaint_id)
  } catch (error) {
    if (current === token) notice.value = String(error)
  } finally {
    if (current === token) busy.value = false
  }
}
async function adopt() {
  if (!result.value || busy.value) return
  const current = token
  busy.value = true
  try {
    const job = await api('/api/outpaint/apply', { outpaint_id: result.value.outpaint_id })
    const value = await poll(job.job_id, current)
    if (value?.image_path && current === token) {
      result.value.applied = true
      emit('applied', value.image_path)
      notice.value = '已采用扩图版本，原始文件保留'
    }
  } catch (error) {
    if (current === token) notice.value = String(error)
  } finally {
    if (current === token) busy.value = false
  }
}
</script>
<template>
  <ModalDialog :open="open" class="editor-dialog outpaint-dialog" @close="emit('close')">
    <h3>{{ uiText('扩展图片画布') }}</h3>
    <p>{{ uiText('扩展边缘并保留原图，新结果作为独立版本保存，确认后再采用。') }}</p>
    <p v-if="info" class="muted">
      {{ uiText('原图') }} {{ info.width }} × {{ info.height }} → {{ dimensions[0] }} ×
      {{ dimensions[1] }} {{ uiText('· 宽高自动对齐到32像素') }}
    </p>
    <form class="form" @submit.prevent="generate">
      <fieldset :disabled="busy" style="border: 0; padding: 0; margin: 0; min-width: 0">
        <div class="two-column">
          <label
            v-for="[key, label] in [
              ['left', '向左扩展'],
              ['right', '向右扩展'],
              ['top', '向上扩展'],
              ['bottom', '向下扩展'],
            ]"
            :key="key"
          >
            {{ uiText(label) }}{{ uiText('（像素）') }}
            <input
              v-model.number="pad[key as keyof typeof pad]"
              type="number"
              min="0"
              max="2048"
              step="32"
              required
            />
          </label>
        </div>
        <label>
          {{ uiText('扩展区域描述') }}
          <textarea
            v-model="scene"
            rows="3"
            maxlength="2000"
            :placeholder="uiText('例如：延续图书馆书架、木地板与柔和日光')"
          />
        </label>
        <div class="two-column">
          <label>
            {{ uiText('接缝羽化（0保留原区域全部像素）') }}
            <input v-model.number="feather" type="number" min="0" max="64" />
          </label>
          <label>
            {{ uiText('随机种子（-1随机）') }}
            <input v-model.number="seed" type="number" min="-1" />
          </label>
        </div>
        <h4>{{ uiText('本次LoRA组合') }}</h4>
        <div v-for="row in rows" :key="row.id" class="outpaint-lora">
          <label>
            <span>
              <input
                type="checkbox"
                :checked="!!selected(row.id)"
                @change="choose(row, ($event.target as HTMLInputElement).checked)"
              />
              {{ row.name }}
              <small>
                {{ row.purpose === 'outpaint' ? uiText('扩图') : uiText('风格') }}
              </small>
            </span>
          </label>
          <input
            v-if="selected(row.id)"
            v-model.number="selected(row.id)!.strength"
            type="number"
            min="-2"
            max="2"
            step="0.05"
            :aria-label="uiText('LoRA强度')"
          />
        </div>
        <p v-if="!rows.length" class="muted">
          {{ uiText('先在“系统设置 → LoRA管理”登记兼容权重。') }}
        </p>
      </fieldset>
      <div class="actions">
        <button class="primary" type="submit" :disabled="busy || !info || !choices.length">
          {{ busy ? uiText('处理中…') : uiText('开始扩图') }}
        </button>
        <span class="muted">{{ progress }}</span>
      </div>
    </form>
    <div v-if="result" class="outpaint-result">
      <h4>{{ uiText('扩图结果 ·') }} {{ result.width }} × {{ result.height }}</h4>
      <img :src="imageUrl(result.image_path)" :alt="uiText('扩图结果')" />
      <div class="actions">
        <a
          class="button"
          :href="'/api/download?path=' + encodeURIComponent(result.image_path)"
          download
        >
          {{ uiText('下载扩图') }}
        </a>
        <button class="primary" :disabled="busy || result.applied" @click="adopt">
          {{ result.applied ? uiText('已采用') : uiText('采用到当前图片') }}
        </button>
      </div>
    </div>
  </ModalDialog>
</template>
<style scoped>
.outpaint-lora {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 8px 0;
}
.outpaint-lora > input {
  width: 90px;
  min-width: 0;
}
.outpaint-result img {
  display: block;
  max-width: 100%;
  max-height: 60vh;
  object-fit: contain;
  margin: 12px auto;
}
</style>
