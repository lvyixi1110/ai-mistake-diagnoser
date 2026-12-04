<script setup>
defineProps({
  points: { type: Array, default: () => [] },
})
</script>

<template>
  <div v-if="points.length" class="kp-list">
    <div v-for="kp in points" :key="kp.code + kp.name" class="kp">
      <span class="kp-name">{{ kp.name }}</span>
      <span class="kp-code">{{ kp.code }} · {{ Math.round(kp.confidence * 100) }}%</span>
    </div>
  </div>
  <p v-else class="empty">暂无知识点标签</p>
</template>
