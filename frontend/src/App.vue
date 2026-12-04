<script setup>
import { RouterLink, RouterView, useRoute } from 'vue-router'
import { computed } from 'vue'

const route = useRoute()
const isReport = computed(() => route.name === 'report')
</script>

<template>
  <div class="app-shell">
    <header class="app-header">
      <div class="brand">
        <span class="brand-mark">AI</span>
        <div class="brand-text">
          <strong>错题 · 解题诊断器</strong>
          <small>先定位思维卡点，再教学</small>
        </div>
      </div>
      <nav class="app-nav">
        <RouterLink to="/" :class="{ active: !isReport }">录入错题</RouterLink>
        <RouterLink to="/report" :class="{ active: isReport }">诊断报告</RouterLink>
      </nav>
    </header>

    <main class="app-main">
      <RouterView />
    </main>

    <footer class="app-footer">
      <span>一期仅支持文本粘贴录入 · 拍照上传规划中</span>
    </footer>
  </div>
</template>
