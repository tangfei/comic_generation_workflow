<script setup lang="ts">
import { uiText } from '../i18n'
import { onMounted, ref } from 'vue'
import { api, action, notice } from '../api'
import ResolutionFields from './ResolutionFields.vue'
import LoRAManager from './LoRAManager.vue'
defineProps<{ busy: boolean }>()
const data = ref<any>(),
  models = ref<any>({}),
  generation = ref<any>({}),
  tab = ref('models'),
  pending = ref(false),
  status = ref<any>()
const currentPassword = ref(''),
  newPassword = ref('')
function expire() {
  window.dispatchEvent(new Event('session-expired'))
}
const groups = [
  {
    title: '文字模型',
    fields: [
      ['TEXT_API_BASE', '服务API地址'],
      ['TEXT_MODEL', '模型名称'],
      ['TEXT_TIMEOUT', '请求超时（秒）'],
      ['TEXT_API_KEY_FILE', '密钥文件路径（可选）'],
    ],
  },
  {
    title: '图像模型与ComfyUI',
    fields: [
      ['COMFY_API_HOST', 'ComfyUI服务地址'],
      ['IMAGE_TIMEOUT', '生成超时（秒）'],
      ['QWEN_IMAGE_MODEL', 'Qwen图像模型文件名'],
      ['QWEN_IMAGE_STEPS', 'Qwen采样步数（0=自动，非Turbo 40 / Turbo 8）'],
      ['QWEN_IMAGE_ENCODER', '文字编码器文件名'],
      ['QWEN_IMAGE_VAE', 'VAE文件名'],
      ['QWEN_CONTROLNET_MODEL', 'ControlNet文件名'],
    ],
  },
]
async function load() {
  try {
    data.value = await api('/api/system/settings')
    models.value = { ...data.value.models, TEXT_API_KEY: '', COMFY_API_KEY: '' }
    generation.value = JSON.parse(JSON.stringify(data.value.generation))
  } catch (e) {
    notice.value = String(e)
  }
}
async function saveModels() {
  pending.value = true
  try {
    if (await action('/api/system/models', models.value)) {
      await load()
      window.dispatchEvent(new Event('system-settings-changed'))
    }
  } finally {
    pending.value = false
  }
}
async function saveGeneration() {
  pending.value = true
  try {
    if (await action('/api/system/generation', generation.value)) await load()
  } finally {
    pending.value = false
  }
}
async function check() {
  try {
    status.value = await api('/api/system/status?force=true')
    window.dispatchEvent(new Event('system-settings-changed'))
  } catch (e) {
    notice.value = String(e)
  }
}
onMounted(load)
</script>
<template>
  <div class="section-head">
    <h2>{{ uiText('系统设置') }}</h2>
    <button @click="check">{{ uiText('检查服务') }}</button>
  </div>
  <div class="settings-tabs">
    <button :class="{ selected: tab === 'models' }" @click="tab = 'models'">
      {{ uiText('模型与服务') }}
    </button>
    <button :class="{ selected: tab === 'generation' }" @click="tab = 'generation'">
      {{ uiText('默认生成尺寸') }}
    </button>
    <button :class="{ selected: tab === 'loras' }" @click="tab = 'loras'">
      {{ uiText('LoRA管理') }}
    </button>
    <button :class="{ selected: tab === 'password' }" @click="tab = 'password'">
      {{ uiText('修改登录密码') }}
    </button>
  </div>
  <div v-if="status" class="panel service-summary">
    <span v-for="key in ['text', 'image']" :key="key">
      <i class="service-dot" :class="status[key].ok ? 'available' : 'unavailable'"></i>
      {{ status[key].name }} · {{ status[key].message }}
    </span>
  </div>
  <form v-if="data && tab === 'models'" class="form" @submit.prevent="saveModels">
    <div class="panel form" v-for="g in groups" :key="g.title">
      <h3>{{ uiText(g.title) }}</h3>
      <div class="two-column">
        <label v-for="[key, label] in g.fields" :key="key">
          {{ uiText(label) }}
          <input
            v-if="key === 'QWEN_IMAGE_STEPS'"
            type="number"
            min="0"
            max="100"
            step="1"
            v-model.number="models[key]"
            required
          />
          <input
            v-else-if="key.endsWith('TIMEOUT')"
            type="number"
            min="10"
            max="14400"
            v-model.number="models[key]"
            required
          />
          <input v-else v-model="models[key]" :required="!key.endsWith('KEY_FILE')" />
        </label>
      </div>
      <template v-if="g.title === '文字模型'">
        <label>
          <input type="checkbox" v-model="models.TEXT_API_NEEDS_KEY" />
          {{ uiText('文字服务需要鉴权') }}
        </label>
        <label>
          {{ uiText('API密钥')
          }}{{ data.has_text_key ? uiText('（已配置，留空保留）') : uiText('（可选）') }}
          <input type="password" v-model="models.TEXT_API_KEY" autocomplete="new-password" />
        </label>
      </template>
      <template v-else>
        <label>
          {{ uiText('图像模型类型') }}
          <select v-model="models.IMAGE_FAMILY">
            <option value="qwen">Qwen Image</option>
            <option value="zimage">Z-Image</option>
          </select>
        </label>
        <label>
          {{ uiText('ComfyUI密钥')
          }}{{ data.has_image_key ? uiText('（已配置，留空保留）') : uiText('（可选）') }}
          <input type="password" v-model="models.COMFY_API_KEY" autocomplete="new-password" />
        </label>
      </template>
    </div>
    <div class="actions">
      <button class="primary" :disabled="busy || pending">
        {{ uiText('保存模型与服务') }}
      </button>
      <span v-if="busy" class="muted">
        {{ uiText('有任务执行或排队，结束后可切换模型配置。') }}
      </span>
    </div>
  </form>
  <form v-if="data && tab === 'generation'" class="panel form" @submit.prevent="saveGeneration">
    <h3>{{ uiText('新项目的默认生成尺寸') }}</h3>
    <ResolutionFields :value="generation" :max-side="data.max_side" :multiple="data.multiple" />
    <p class="muted">
      {{ uiText('仅用于新项目，可在创建时调整。') }}
    </p>
    <button class="primary" :disabled="pending">{{ uiText('保存默认尺寸') }}</button>
  </form>
  <div v-if="tab === 'password'" class="two-column">
    <form
      class="panel form"
      @submit.prevent="
        action('/api/auth/password', {
          current_password: currentPassword,
          password: newPassword,
        }).then((v) => {
          if (v) expire()
        })
      "
    >
      <h3>{{ uiText('修改登录密码') }}</h3>
      <label>
        {{ uiText('当前密码') }}
        <input type="password" v-model="currentPassword" autocomplete="current-password" required />
      </label>
      <label>
        {{ uiText('新密码（至少12位）') }}
        <input
          type="password"
          v-model="newPassword"
          autocomplete="new-password"
          required
          minlength="12"
        />
      </label>
      <button class="primary">{{ uiText('保存并重新登录') }}</button>
    </form>
  </div>
  <LoRAManager v-if="tab === 'loras'" />
</template>
