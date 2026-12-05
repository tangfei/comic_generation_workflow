<script setup lang="ts">
import { uiText } from '../i18n'
import { onMounted, ref } from 'vue'
import { api, notice } from '../api'
const automatic = ref(false)
const emit = defineEmits<{ generate: [] }>()
onMounted(async () => {
  try {
    automatic.value = (await api('/api/config')).pose_capabilities?.automatic === true
  } catch (error) {
    notice.value = String(error)
  }
})
</script>
<template>
  <div class="panel pose-guide">
    <div class="section-head">
      <div>
        <h3>
          {{ uiText('动作参考') }}
          <span class="pill">{{ uiText('可选') }}</span>
        </h3>
        <p>
          {{
            uiText(
              '默认根据分镜描述生成动作，可直接继续出图。需要指定姿势时，在对应分镜上传参考图。'
            )
          }}
        </p>
      </div>
      <button v-if="automatic" @click="emit('generate')">
        {{ uiText('为关键动作生成参考') }}
      </button>
    </div>
    <p class="muted">
      {{ uiText('图片参考限定动作与构图；角色身份与服装仍由角色素材和所选状态决定。') }}
    </p>
  </div>
</template>
