<script setup>
/**
 * 诊断报告的渲染主体：结论 / 分步对照 / 知识点 / 相似题 / 元信息。
 *
 * 抽成组件的原因：报告页（刚诊断完，数据来自 store）和错题详情页（从 /api/history/{id}
 * 重新拉取）要显示同一份东西。契约里的「降级规则」集中在这里实现，两处不会各写一套、
 * 也不会慢慢跑偏。
 */
import { computed } from 'vue'
import KnowledgeTags from './KnowledgeTags.vue'
import SimilarQuestions from './SimilarQuestions.vue'
import StepCompare from './StepCompare.vue'
import { errorTypeLabel } from '../constants/diagnosis'

const props = defineProps({
  result: { type: Object, required: true },
})

const verdict = computed(() => props.result.verdict || {})
const steps = computed(() => props.result.steps || [])
const knowledgePoints = computed(() => props.result.knowledge_points || [])
const similarQuestions = computed(() => props.result.similar_questions || [])
const meta = computed(() => props.result.meta || {})

const secondaryLabels = computed(() =>
  (verdict.value.secondary_types || []).map((t) => errorTypeLabel(t)),
)
</script>

<template>
  <div>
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
      <StepCompare :steps="steps" :error-step-no="verdict.error_step_no ?? null" />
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
  </div>
</template>
