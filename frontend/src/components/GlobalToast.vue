<script setup lang="ts">
import { uiText } from '../i18n'
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { notice } from '../api'
const host = ref<HTMLElement>(),
  toast = ref<HTMLElement>()
let observer: MutationObserver | undefined,
  scheduled = false,
  stopped = false
let layers: HTMLDialogElement[] = []
async function sync() {
  if (scheduled || stopped) return
  scheduled = true
  try {
    await nextTick()
    // A modal makes the rest of the document inert: keep the toast in the active
    // dialog, then use the popover top layer to escape clipping and stacking.
    const dialogs = Array.from(document.querySelectorAll<HTMLDialogElement>('dialog:modal'))
    layers = layers.filter(
      (dialog) => dialog.isConnected && dialog.open && dialog.matches(':modal')
    )
    const target =
      layers.at(-1) ||
      document.querySelector<HTMLDialogElement>('dialog:modal:focus-within') ||
      dialogs.at(-1) ||
      document.fullscreenElement ||
      document.body
    if (host.value !== target) {
      host.value = target as HTMLElement
      await nextTick()
    }
    const element = toast.value
    if (element && notice.value && !element.matches(':popover-open')) element.showPopover?.()
  } finally {
    scheduled = false
  }
}
watch(notice, sync, { flush: 'post' })
onMounted(() => {
  observer = new MutationObserver((records) => {
    for (const record of records) {
      if (record.type === 'attributes' && record.target instanceof HTMLDialogElement) {
        const element = record.target
        layers = layers.filter((dialog) => dialog !== element)
        if (element.open && element.matches(':modal')) layers.push(element)
      }
    }
    void sync()
  })
  observer.observe(document.body, {
    subtree: true,
    childList: true,
    attributes: true,
    attributeFilter: ['open'],
  })
  document.addEventListener('fullscreenchange', sync)
  void sync()
})
onUnmounted(() => {
  stopped = true
  observer?.disconnect()
  document.removeEventListener('fullscreenchange', sync)
})
</script>
<template>
  <Teleport v-if="host" :to="host">
    <div
      v-if="notice"
      ref="toast"
      popover="manual"
      class="global-toast"
      role="status"
      aria-live="polite"
      aria-atomic="true"
      @click.stop
    >
      <span class="global-toast-symbol" aria-hidden="true">i</span>
      <span class="global-toast-message">{{ uiText(notice) }}</span>
      <button type="button" :aria-label="uiText('关闭消息')" @click="notice = ''">×</button>
    </div>
  </Teleport>
</template>
