<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ApiError, diagnose } from '../api/client'
import { diagnosisStore } from '../store/diagnosis'

const router = useRouter()

const QUESTION_MAX = 2000
const ANSWER_MAX = 3000

const restored = diagnosisStore.lastInput || {}

const form = reactive({
  question: restored.question || '',
  answer: restored.answer || '',
})

const loading = ref(false)
const error = ref(null)
const elapsed = ref(0)

const questionOver = computed(() => form.question.length > QUESTION_MAX)
const answerOver = computed(() => form.answer.length > ANSWER_MAX)
const canSubmit = computed(
  () =>
    !loading.value &&
    form.question.trim().length > 0 &&
    form.answer.trim().length > 0 &&
    !questionOver.value &&
    !answerOver.value,
)

let timer = null

/**
 * 输入一变化就落 sessionStorage，防抖 300ms。
 *
 * 之前只有 submit() 里写，导致「填到一半刷新」整页内容丢失——解法通常要写几分钟，
 * 这是录入页最贵的一次误操作（#78）。
 *
 * 两个约束：
 * 1. 超长内容不写：超限本来就提交不了，也没必要把 2000+ 字塞进 sessionStorage；
 * 2. 清空要写：用户删光两栏后刷新应保持为空，不能把上一次的旧内容回填回来。
 */
const INPUT_DEBOUNCE_MS = 300
let inputTimer = null

function flushInput() {
  if (inputTimer) {
    clearTimeout(inputTimer)
    inputTimer = null
  }
  if (questionOver.value || answerOver.value) return
  diagnosisStore.setInput({ question: form.question, answer: form.answer })
}

watch([() => form.question, () => form.answer], () => {
  if (inputTimer) clearTimeout(inputTimer)
  inputTimer = setTimeout(flushInput, INPUT_DEBOUNCE_MS)
})

// 刷新/关页时防抖可能还没到点，最后一笔输入会丢；pagehide 兜一次同步写入
function onPageHide() {
  flushInput()
}

window.addEventListener('pagehide', onPageHide)
onBeforeUnmount(() => {
  window.removeEventListener('pagehide', onPageHide)
  flushInput()
})

function startTimer() {
  elapsed.value = 0
  timer = setInterval(() => {
    elapsed.value += 1
  }, 1000)
}

function stopTimer() {
  if (timer) clearInterval(timer)
  timer = null
}

function fillSample() {
  form.question = '求函数 f(x)=x^3-3x^2+2 在区间 [-1,4] 上的最大值与最小值。'
  form.answer =
    "f'(x)=3x^2-6x，令 f'(x)=0 得 x=0 或 x=2。f(0)=2，f(2)=-2，所以最大值是 2，最小值是 -2。"
  error.value = null
}

async function submit() {
  if (!canSubmit.value) return

  loading.value = true
  error.value = null
  diagnosisStore.setInput({ question: form.question, answer: form.answer })
  startTimer()

  try {
    const question = form.question.trim()
    const answer = form.answer.trim()
    const result = await diagnose({
      // 失败后重试复用同一 request_id，命中契约 §1 的幂等缓存，不重复计费
      request_id: diagnosisStore.requestIdFor(`${question}\u0000${answer}`),
      question: { text: question, subject: 'math', source: 'user_input' },
      student_answer: { text: answer },
      options: { need_similar_questions: true, similar_count: 3 },
    })
    diagnosisStore.clearPending()
    diagnosisStore.setResult(result)
    router.push('/report')
  } catch (e) {
    error.value =
      e instanceof ApiError
        ? e
        : new ApiError('UNKNOWN', '提交失败，请稍后重试。', true)
  } finally {
    stopTimer()
    loading.value = false
  }
}
</script>

<template>
  <section>
    <h1 class="page-title">录入错题</h1>
    <p class="page-desc">
      粘贴原题与你的完整解法。诊断会指出第一个出错的步骤，而不是只给标准答案。
    </p>

    <div v-if="error" class="banner banner-danger">
      <div class="banner-body">
        <strong>{{ error.message }}</strong>
        <span class="banner-code">{{ error.code }}</span>
        <div v-if="error.retryable" style="margin-top: 6px; font-size: 13px">
          输入内容已为你保留，可直接重试。
        </div>
        <div v-else style="margin-top: 6px; font-size: 13px">
          <template
            v-if="error.code === 'INVALID_REQUEST' || error.code === 'TEXT_TOO_LONG'"
          >
            请修改题面或解法后重新提交。
          </template>
          <template v-else>请稍后再试，或联系管理员。</template>
        </div>
      </div>
      <button
        v-if="error.retryable"
        class="btn btn-ghost"
        type="button"
        @click="submit"
      >
        重试
      </button>
    </div>

    <form class="card" @submit.prevent="submit">
      <label class="field">
        <span class="field-label">
          <span>原题</span>
          <span class="counter" :class="{ over: questionOver }">
            {{ form.question.length }} / {{ QUESTION_MAX }}
          </span>
        </span>
        <textarea
          v-model="form.question"
          :class="{ over: questionOver }"
          placeholder="把题目原文粘贴进来，包含所有已知条件。"
          rows="4"
        ></textarea>
      </label>

      <label class="field">
        <span class="field-label">
          <span>你的解法</span>
          <span class="counter" :class="{ over: answerOver }">
            {{ form.answer.length }} / {{ ANSWER_MAX }}
          </span>
        </span>
        <textarea
          v-model="form.answer"
          :class="{ over: answerOver }"
          placeholder="写下你的完整解题过程——包括每一步推导，而不是只写最终答案。诊断质量取决于这里的信息量。"
          rows="7"
        ></textarea>
        <span class="field-tip">只写最终答案时，很难判断是思路错了还是计算笔误。</span>
      </label>

      <div class="actions">
        <button class="btn btn-primary" type="submit" :disabled="!canSubmit">
          <span v-if="loading" class="spinner"></span>
          {{ loading ? `诊断中… ${elapsed}s` : '开始诊断' }}
        </button>
        <button class="btn btn-ghost" type="button" :disabled="loading" @click="fillSample">
          填入示例
        </button>
        <span v-if="loading" class="mono">模型推理通常需要 5–20 秒，最长约 60 秒，请勿关闭页面</span>
      </div>
    </form>
  </section>
</template>
