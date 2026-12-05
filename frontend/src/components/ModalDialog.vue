<script setup lang="ts">
import { uiText } from '../i18n'
import { nextTick, onBeforeUnmount, ref, useId, watch } from 'vue'
import { createBackdropDismiss } from '../modal_backdrop'
defineOptions({ inheritAttrs: false })
const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{ close: [] }>()
const dialog = ref<HTMLDialogElement>(),
  closing = ref(false),
  titleId = useId()
let closeTimer: ReturnType<typeof setTimeout> | undefined,
  previous: HTMLElement | null = null
const backdrop = createBackdropDismiss(() => dialog.value?.getBoundingClientRect())
function backdropClick(event: MouseEvent) {
  if (backdrop.click(event)) close()
}
function close() {
  backdrop.reset()
  emit('close')
}
watch(
  () => props.open,
  async (value) => {
    backdrop.reset()
    await nextTick()
    clearTimeout(closeTimer)
    if (value) {
      closing.value = false
      if (!dialog.value?.open) {
        previous = document.activeElement as HTMLElement
        dialog.value?.showModal()
      }
      const heading = dialog.value?.querySelector('h2,h3')
      if (heading && !heading.id) heading.id = titleId
      if (heading) dialog.value?.setAttribute('aria-labelledby', heading.id)
    } else if (dialog.value?.open) {
      closing.value = true
      closeTimer = setTimeout(() => {
        dialog.value?.close()
        closing.value = false
        if (previous?.isConnected) previous.focus()
      }, 160)
    }
  },
  { immediate: true }
)
onBeforeUnmount(() => {
  clearTimeout(closeTimer)
  dialog.value?.close()
})
</script>
<template>
  <Teleport to="body">
    <dialog
      ref="dialog"
      v-bind="$attrs"
      class="app-modal"
      :class="{ 'is-closing': closing }"
      @cancel.prevent="close"
      @pointerdown="backdrop.pointerDown"
      @pointerup="backdrop.pointerUp"
      @pointercancel="backdrop.reset"
      @click="backdropClick"
    >
      <div class="modal-content">
        <button type="button" class="modal-dismiss" :aria-label="uiText('关闭弹窗')" @click="close">
          ×
        </button>
        <slot />
      </div>
    </dialog>
  </Teleport>
</template>
