<script setup lang="ts">
import { uiText } from '../i18n'
import { computed, ref, watch } from 'vue'
import OutpaintDialog from './OutpaintDialog.vue'
import ModalDialog from './ModalDialog.vue'
import { imageUrl } from '../api'
const props = defineProps<{ path: string; caption?: string; assetProjectId?: string }>()
const emit = defineEmits<{ close: []; refresh: [] }>()
const zoom = ref(1),
  expanding = ref(false),
  adopted = ref(''),
  version = ref(String(Date.now()))
const current = computed(() => adopted.value || props.path)
function apply(path: string) {
  adopted.value = path
  zoom.value = 1
  expanding.value = false
  version.value = String(Date.now())
  emit('refresh')
}
watch(
  () => props.path,
  () => {
    zoom.value = 1
    adopted.value = ''
    expanding.value = false
    version.value = String(Date.now())
  }
)
function close() {
  emit('close')
}
</script>
<template>
  <ModalDialog :open="!!path" class="image-dialog" :aria-label="uiText('图片预览')" @close="close">
    <header>
      <strong>{{ caption || uiText('图片预览') }}</strong>
      <div class="actions">
        <button @click="zoom = Math.max(0.25, zoom - 0.25)" :aria-label="uiText('缩小')">−</button>
        <button @click="zoom = 1">{{ uiText('适应窗口') }}</button>
        <button @click="zoom = Math.min(4, zoom + 0.25)" :aria-label="uiText('放大')">＋</button>
        <button @click="expanding = true">{{ uiText('扩图') }}</button>
        <a :href="imageUrl(current, version)" download="character.png">
          {{ uiText('下载') }}
        </a>
      </div>
    </header>
    <div class="preview-scroll">
      <img
        v-if="path"
        :src="imageUrl(current, version)"
        :alt="caption || uiText('角色图片')"
        :style="{ width: zoom * 100 + '%', maxHeight: zoom === 1 ? '78vh' : 'none' }"
      />
    </div>
  </ModalDialog>
  <OutpaintDialog
    :open="expanding"
    :source="current"
    :asset-project-id="assetProjectId"
    @close="expanding = false"
    @applied="apply"
  />
</template>
