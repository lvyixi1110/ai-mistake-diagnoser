<script setup>
import { STEP_STATUS_LABELS } from '../constants/diagnosis'

defineProps({
  steps: { type: Array, default: () => [] },
  errorStepNo: { type: Number, default: null },
})
</script>

<template>
  <div class="steps">
    <article
      v-for="step in steps"
      :key="step.step_no"
      class="step"
      :class="{
        'is-error': step.status === 'error' || step.step_no === errorStepNo,
        'is-uncertain': step.status === 'uncertain',
      }"
    >
      <header class="step-head">
        <span class="step-no">第 {{ step.step_no }} 步</span>
        <span
          class="tag"
          :class="{
            'tag-danger': step.status === 'error' || step.step_no === errorStepNo,
            'tag-success': step.status === 'ok' && step.step_no !== errorStepNo,
            'tag-accent': step.status === 'uncertain',
          }"
        >
          {{ step.step_no === errorStepNo ? '首个出错步骤' : STEP_STATUS_LABELS[step.status] || step.status }}
        </span>
      </header>

      <div class="step-body">
        <div class="step-col">
          <h4>你的写法</h4>
          <p>{{ step.student_step }}</p>
        </div>
        <div class="step-col">
          <h4>标准思路</h4>
          <p>{{ step.correct_step }}</p>
        </div>
      </div>

      <div v-if="step.difference" class="step-diff">
        <strong>差异：</strong>{{ step.difference }}
      </div>
      <div v-if="step.comment" class="step-comment">{{ step.comment }}</div>
    </article>
  </div>
</template>
