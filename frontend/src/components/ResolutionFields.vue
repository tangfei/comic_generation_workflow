<script setup lang="ts">
import { uiText } from '../i18n'
defineProps<{
  value: any
  defaults?: any
  allowDefault?: boolean
  disabled?: boolean
  maxSide?: number
  multiple?: number
}>()
const kinds = [
  ['shot', '分镜图片'],
  ['character', '角色素材'],
]
function describeResolution(value: any) {
  const names: Record<string, string> = {
    draft: '快速',
    standard: '标准',
    high: '精细',
    custom: '自定义',
    original: '原工作流',
  }
  return value.preset === 'custom'
    ? `${value.width} × ${value.height}`
    : (names[value.preset] || value.preset) + ' · 长边' + value.long_edge
}
</script>
<template>
  <div class="two-column">
    <fieldset v-for="[key, label] in kinds" :key="key" :disabled="disabled" class="form">
      <legend>{{ uiText(label) }}</legend>
      <label>
        {{ uiText('生成尺寸') }}
        <select v-model="value[key].preset">
          <option v-if="allowDefault" value="default">
            {{ uiText('使用系统默认')
            }}{{ defaults?.[key] ? ' · ' + describeResolution(defaults[key]) : '' }}
          </option>
          <option value="draft">{{ uiText('快速 · 长边768') }}</option>
          <option value="standard">{{ uiText('标准 · 长边1024') }}</option>
          <option value="high">{{ uiText('精细 · 长边1536') }}</option>
          <option value="custom">{{ uiText('自定义宽高') }}</option>
          <option value="original">{{ uiText('原工作流尺寸') }}</option>
        </select>
      </label>
      <div v-if="value[key].preset === 'custom'" class="two-column">
        <label>
          {{ uiText('宽度') }}
          <input
            type="number"
            v-model.number="value[key].width"
            min="256"
            :max="maxSide || 2048"
            :step="multiple || 32"
            required
          />
        </label>
        <label>
          {{ uiText('高度') }}
          <input
            type="number"
            v-model.number="value[key].height"
            min="256"
            :max="maxSide || 2048"
            :step="multiple || 32"
            required
          />
        </label>
      </div>
    </fieldset>
  </div>
</template>
