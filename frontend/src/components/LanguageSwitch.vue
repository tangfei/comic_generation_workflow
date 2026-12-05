<script setup lang="ts">
import { locale, uiText } from '../i18n'
</script>

<template>
  <select v-model="locale" class="language-switch" :aria-label="uiText('界面语言')">
    <option value="zh-CN">简体中文</option>
    <option value="en">English</option>
  </select>
</template>
