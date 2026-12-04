<script setup>
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import DiagnosisReport from '../components/DiagnosisReport.vue'
import { diagnosisStore } from '../store/diagnosis'

const result = computed(() => diagnosisStore.result)
</script>

<template>
  <section>
    <template v-if="result">
      <h1 class="page-title">诊断报告</h1>
      <p class="page-desc">
        先看第一个出错的步骤，再对比标准思路。相似题用于针对同一考点复练。
      </p>

      <DiagnosisReport :result="result" />

      <div class="actions" style="margin-top: 20px">
        <RouterLink to="/" class="btn btn-primary" style="text-decoration: none">
          再诊断一道
        </RouterLink>
        <RouterLink to="/history" class="btn btn-ghost" style="text-decoration: none">
          查看错题本
        </RouterLink>
      </div>
    </template>

    <div v-else class="card state">
      <h3>还没有诊断结果</h3>
      <p>先在「录入错题」里提交一道题，报告会显示在这里。</p>
      <RouterLink to="/" class="btn btn-primary" style="text-decoration: none">
        去录入错题
      </RouterLink>
    </div>
  </section>
</template>
