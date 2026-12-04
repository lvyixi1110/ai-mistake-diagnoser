<script setup>
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import KnowledgeTags from '../components/KnowledgeTags.vue'
import SimilarQuestions from '../components/SimilarQuestions.vue'
import StepCompare from '../components/StepCompare.vue'
import { errorTypeLabel } from '../constants/diagnosis'
import { diagnosisStore } from '../store/diagnosis'

const result = computed(() => diagnosisStore.result)
const verdict = computed(() => (result.value && result.value.verdict) || {})
const steps = computed(() => (result.value && result.value.steps) || [])
const knowledgePoints = computed(() => (result.value && result.value.knowledge_points) || [])
const similarQuestions = computed(() => (result.value && result.value.similar_questions) || [])
const meta = computed(() => (result.value && result.value.meta) || {})

const secondaryLabels = computed(() =>
  (verdict.value.secondary_types || []).map((t) => errorTypeLabel(t)),
)
</script>

<template>
  <section>
    <template v-if="result">
      <h1 class="page-title">诊断报告</h1>
      <p class="page-desc">
        先看第一个出错的步骤，再对比标准思路。相似题用于针对同一考点复练。
      </p>

      <div v-if="meta.fake_mode" class="banner banner-warning">
        <div class="banner-body">
          <strong>当前为假数据模式</strong>：后端未配置模型密钥，返回内容为固定示例，仅用于联调。
        </div>
      </div>

      <!-- 结论 -->
      <div class="card">
        <div class="card-head">
          <h2>结论</h2>
          <span class="mono">{{ result.diagnosis_id }}</span>
        </div>

        <div class="verdict">
          <span class="tag" :class="verdict.is_correct ? 'tag-success' : 'tag-danger'">
            {{ verdict.is_correct ? '解法正确' : '存在错误' }}
          </span>
          <span v-if="verdict.error_type" class="tag tag-danger">
            {{ errorTypeLabel(verdict.error_type) }}
          </span>
          <span v-if="verdict.error_step_no" class="tag">
            首个出错步骤：第 {{ verdict.error_step_no }} 步
          </span>
          <span v-for="label in secondaryLabels" :key="label" class="tag">
            兼有：{{ label }}
          </span>
        </div>

        <p class="summary-text">{{ verdict.summary || '暂无结论摘要' }}</p>
      </div>

      <!-- 分步对照 -->
      <div v-if="steps.length" class="card">
        <div class="card-head">
          <h2>分步对照</h2>
          <span class="hint">共 {{ steps.length }} 步</span>
        </div>
        <StepCompare :steps="steps" :error-step-no="verdict.error_step_no" />
      </div>

      <!-- 知识点 -->
      <div class="card">
        <div class="card-head">
          <h2>知识点标签</h2>
          <span class="hint">按置信度降序，最多 3 个</span>
        </div>
        <KnowledgeTags :points="knowledgePoints" />
      </div>

      <!-- 相似题：为空时整块隐藏（契约 §3 降级规则） -->
      <div v-if="similarQuestions.length" class="card">
        <div class="card-head">
          <h2>相似练习</h2>
          <span class="hint">同考点，暂不提供答案</span>
        </div>
        <SimilarQuestions :questions="similarQuestions" />
      </div>

      <p class="mono" style="margin-top: 16px">
        模型 {{ meta.model || '—' }} · 耗时 {{ meta.latency_ms || 0 }}ms · 提示词
        {{ meta.prompt_version || '—' }} · {{ meta.created_at || '' }}
      </p>

      <div class="actions" style="margin-top: 20px">
        <RouterLink to="/" class="btn btn-primary" style="text-decoration: none">再诊断一道</RouterLink>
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
