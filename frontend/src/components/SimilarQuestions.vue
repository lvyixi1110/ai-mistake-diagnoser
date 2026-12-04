<script setup>
import { DIFFICULTY_LABELS } from '../constants/diagnosis'

defineProps({
  questions: { type: Array, default: () => [] },
})
</script>

<template>
  <ul class="sq-list">
    <li v-for="(q, i) in questions" :key="i" class="sq-item">
      <p>{{ q.text }}</p>
      <div class="sq-meta">
        <span class="tag tag-accent">{{ DIFFICULTY_LABELS[q.difficulty] || q.difficulty }}</span>
        <span class="tag mono">{{ q.knowledge_point }}</span>
      </div>
    </li>
  </ul>
</template>
