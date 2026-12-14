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
        <strong>当前为演示（假数据）模式</strong>：没有可用的模型密钥，下面的结论与分步解析是
        <strong>固定示例、与您提交的题目无关</strong>，仅用于界面联调。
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

    <!-- 相似题：为空时也要保留区块并说明原因（契约 §3 降级规则）。
         早先整块隐藏，结果是「五大功能之一」在多数题上静默消失——用户以为报告
         就是这些内容，验收也看不出第 4 项功能其实没出结果。 -->
    <div class="card">
      <div class="card-head">
        <h2>相似练习</h2>
        <span class="hint">{{ similarQuestions.length ? '相关练习，暂不提供答案' : '暂无匹配' }}</span>
      </div>
      <SimilarQuestions v-if="similarQuestions.length" :questions="similarQuestions" />
      <p v-else class="empty">
        这道题暂未匹配到相关练习题（题库仍在扩充）。可先按上面的分步对照复盘，
        再把这道题存进错题本，等同类题出现时对比着看。
      </p>
    </div>

    <p class="mono" style="margin-top: 16px">
      模型 {{ meta.model || '—' }} · 耗时 {{ meta.latency_ms || 0 }}ms · 提示词
      {{ meta.prompt_version || '—' }} · {{ meta.created_at || '' }}
    </p>
  </div>
</template>
