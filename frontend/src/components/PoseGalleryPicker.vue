<script setup lang="ts">
import { uiText } from '../i18n'
import { ref } from 'vue'
import { api, notice } from '../api'
const props = defineProps<{ text: string; disabled?: boolean }>()
const emit = defineEmits<{ select: [pose: any] }>()
const opened = ref(false),
  loading = ref(false),
  query = ref(''),
  page = ref(1)
const data = ref<any>({ items: [], pages: 1, total: 0 })
async function load() {
  loading.value = true
  try {
    data.value = await api(
      '/api/pose-gallery?q=' + encodeURIComponent(query.value) + '&page=' + page.value
    )
  } catch (e) {
    notice.value = String(e)
  } finally {
    loading.value = false
  }
}
async function search() {
  page.value = 1
  await load()
}
async function previous() {
  page.value--
  await load()
}
async function next() {
  page.value++
  await load()
}
async function toggle() {
  opened.value = !opened.value
  if (opened.value) await load()
}
async function recommend() {
  loading.value = true
  try {
    const result = await api('/api/pose-gallery/recommend', { text: props.text })
    if (result.pose) emit('select', result.pose)
    else notice.value = result.message
  } catch (e) {
    notice.value = String(e)
  } finally {
    loading.value = false
  }
}
</script>
<template>
  <div class="pose-gallery-picker">
    <div class="actions">
      <button type="button" :disabled="disabled || loading || !text.trim()" @click="recommend">
        {{ loading ? uiText('处理中…') : uiText('AI 推荐姿势') }}
      </button>
      <button type="button" :disabled="disabled || loading" @click="toggle">
        {{ opened ? uiText('收起姿势库') : uiText('从姿势库选择') }}
      </button>
      <span class="muted">
        {{ uiText('选择仅填写要求，可补充后手动生成细节；人物身份仍使用本作品参考图。') }}
      </span>
    </div>
    <div v-if="opened" class="panel">
      <div class="actions">
        <input
          v-model="query"
          :placeholder="uiText('搜索姿势、机位，如：坐姿、侧面')"
          :aria-label="uiText('搜索姿势')"
          @keydown.enter.prevent="search"
        />
        <button type="button" @click="search">{{ uiText('搜索') }}</button>
      </div>
      <div class="pose-pick-grid">
        <button
          v-for="pose in data.items"
          :key="pose.id"
          type="button"
          :disabled="disabled || loading"
          @click="emit('select', pose)"
        >
          <img
            :src="'/api/pose-gallery/' + encodeURIComponent(pose.id) + '/image'"
            :alt="pose.name"
            loading="lazy"
          />
          <strong>{{ pose.name }}</strong>
          <small>{{ pose.category }} · {{ pose.angle }}</small>
        </button>
      </div>
      <div class="actions">
        <span v-if="!data.total">{{ uiText('暂无匹配姿势') }}</span>
        <span v-else>
          {{ uiText('共') }} {{ data.total }} {{ uiText('项 ·') }} {{ page }} /
          {{ data.pages }}
        </span>
        <button type="button" :disabled="page <= 1 || loading" @click="previous">
          {{ uiText('上一页') }}
        </button>
        <button type="button" :disabled="page >= data.pages || loading" @click="next">
          {{ uiText('下一页') }}
        </button>
      </div>
    </div>
  </div>
</template>
<style scoped>
.pose-pick-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(130px, 1fr));
  gap: 12px;
  margin: 12px 0;
}
.pose-pick-grid button {
  display: flex;
  flex-direction: column;
  text-align: left;
  white-space: normal;
  gap: 5px;
}
.pose-pick-grid img {
  width: 100%;
  height: 140px;
  object-fit: contain;
  background: #f7f8fc;
}
.pose-pick-grid small {
  color: var(--muted);
}
</style>
