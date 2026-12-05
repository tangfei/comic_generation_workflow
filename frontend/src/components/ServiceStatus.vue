<script setup lang="ts">
import { uiText } from '../i18n'
import { onMounted, onUnmounted, ref } from 'vue'
import { api } from '../api'
const data = ref<any>(),
  pending = ref(false)
let stopped = false,
  timer: ReturnType<typeof setTimeout>
async function load(force = false) {
  if (pending.value) return
  pending.value = true
  try {
    data.value = await api('/api/system/status' + (force ? '?force=true' : ''))
  } catch {
    data.value = undefined
  } finally {
    pending.value = false
  }
}
async function poll() {
  if (!document.hidden) await load()
  if (!stopped) timer = setTimeout(poll, 30000)
}
function refresh() {
  void load(true)
}
onMounted(() => {
  void poll()
  window.addEventListener('system-settings-changed', refresh)
})
onUnmounted(() => {
  stopped = true
  clearTimeout(timer)
  window.removeEventListener('system-settings-changed', refresh)
})
</script>
<template>
  <div class="sidebar-services">
    <div class="service-heading">
      <span>{{ uiText('模型与服务') }}</span>
      <button :disabled="pending" :aria-label="uiText('刷新模型服务状态')" @click="refresh">
        {{ pending ? '…' : '↻' }}
      </button>
    </div>
    <div
      v-for="[key, label] in [
        ['text', '文字模型'],
        ['image', '图像模型'],
      ]"
      :key="key"
      class="sidebar-service"
    >
      <span
        class="service-dot"
        :class="data ? (data[key].ok ? 'available' : 'unavailable') : ''"
      ></span>
      <div>
        <span class="service-kind">
          {{ uiText(label) }} · {{ data ? data[key].message : uiText('检查中') }}
        </span>
        <strong :title="data?.[key]?.name">
          {{ data?.[key]?.name || uiText('暂未取得模型名称') }}
        </strong>
      </div>
    </div>
  </div>
</template>
