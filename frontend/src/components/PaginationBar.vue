<script setup lang="ts">
import { uiText } from '../i18n'
import { computed, onMounted, watch } from 'vue'
import { routeParams, replaceRouteParams } from '../route_context'
const props = defineProps<{
  page: number
  pageSize: number
  total: number
  pages?: number
  scope?: string
}>()
const emit = defineEmits<{
  'update:page': [value: number]
  'update:pageSize': [value: number]
  change: []
}>()
const count = computed(() => props.pages || Math.max(1, Math.ceil(props.total / props.pageSize)))
const keys = () =>
  props.scope ? [props.scope + '_page', props.scope + '_page_size'] : ['page', 'page_size']
function restore() {
  const [pageKey, sizeKey] = keys()
  const page = Number(routeParams.value.get(pageKey) || 1)
  const size = Number(routeParams.value.get(sizeKey) || 20)
  if (Number.isInteger(page) && page > 0 && page < 100000 && page !== props.page)
    emit('update:page', page)
  if ([10, 20, 50].includes(size) && size !== props.pageSize) emit('update:pageSize', size)
}
restore()
watch(
  () => [routeParams.value.get(keys()[0]), routeParams.value.get(keys()[1]), props.scope],
  restore
)
watch(
  () => [props.page, props.pageSize],
  () => {
    const [pageKey, sizeKey] = keys()
    replaceRouteParams({ [pageKey]: String(props.page), [sizeKey]: String(props.pageSize) })
  }
)
watch(count, (pages) => {
  if (props.total > 0 && props.page > pages) {
    emit('update:page', pages)
    emit('change')
  }
})
onMounted(() => emit('change'))

function go(page: number) {
  emit('update:page', Math.max(1, Math.min(count.value, page)))
  emit('change')
}
function resize(event: Event) {
  emit('update:pageSize', Number((event.target as HTMLSelectElement).value))
  emit('update:page', 1)
  emit('change')
}
</script>
<template>
  <nav class="pagination-bar" :aria-label="uiText('列表分页')">
    <span class="pagination-total">{{ uiText('共') }} {{ total }} {{ uiText('条') }}</span>
    <label class="page-size-label">
      {{ uiText('每页') }}
      <select :aria-label="uiText('每页条数')" :value="pageSize" @change="resize">
        <option v-for="n in [10, 20, 50]" :key="n" :value="n">{{ n }} {{ uiText('条') }}</option>
      </select>
    </label>
    <div class="pagination-controls">
      <button :disabled="page <= 1" :aria-label="uiText('上一页')" @click="go(page - 1)">‹</button>
      <span>{{ Math.min(page, count) }} / {{ count }}</span>
      <button :disabled="page >= count" :aria-label="uiText('下一页')" @click="go(page + 1)">
        ›
      </button>
    </div>
  </nav>
</template>
