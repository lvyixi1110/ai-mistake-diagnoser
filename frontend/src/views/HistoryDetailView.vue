<script setup>
/**
 * 错题详情：按 id 重新拉取那一次诊断，复用报告组件的渲染。
 *
 * 不复用 store 里的结果——从列表点进来时，store 里可能是另一道题。
 */
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import DiagnosisReport from '../components/DiagnosisReport.vue'
import { ApiError, deleteHistory, getHistory } from '../api/client'
import { formatTime } from '../utils/format'

const route = useRoute()
const router = useRouter()

const result = ref(null)
const loading = ref(true)
const missing = ref(false)
const error = ref(null)
const removing = ref(false)

// 从列表进来时带着 ?page=N，返回和删除后都要回到那一页
const backTarget = computed(() => {
  const n = Number(route.query.page)
  return Number.isInteger(n) && n > 1
    ? { path: '/history', query: { page: String(n) } }
    : { path: '/history' }
})

async function load(id) {
  loading.value = true
  missing.value = false
  error.value = null
  result.value = null
  try {
    result.value = await getHistory(id)
  } catch (e) {
    if (e instanceof ApiError && (e.code === 'NOT_FOUND' || e.status === 404)) {
      missing.value = true
    } else {
      error.value =
        e instanceof ApiError ? e : new ApiError('UNKNOWN', '加载失败，请稍后重试。', true)
    }
  } finally {
    loading.value = false
  }
}

async function remove() {
  if (!result.value) return
  if (!window.confirm('删除这道错题？删除后不再出现在错题本里。')) return

  removing.value = true
  try {
    await deleteHistory(result.value.diagnosis_id)
    router.push(backTarget.value)
  } catch (e) {
    error.value =
      e instanceof ApiError ? e : new ApiError('UNKNOWN', '删除失败，请稍后重试。', true)
    removing.value = false
  }
}

onMounted(() => load(route.params.id))
watch(
  () => route.params.id,
  (id) => {
    if (id && route.name === 'history-detail') load(id)
  },
)
</script>

<template>
  <section>
    <div class="actions" style="margin-bottom: 14px">
      <RouterLink :to="backTarget" class="btn btn-ghost btn-sm" style="text-decoration: none">
        ← 返回错题本
      </RouterLink>
      <span v-if="result" class="mono">{{ formatTime(result.meta && result.meta.created_at) }}</span>
    </div>

    <div v-if="loading" class="card state">
      <span class="spinner"></span>
      <p style="margin-top: 10px">加载中…</p>
    </div>

    <div v-else-if="missing" class="card state">
      <h3>这条记录不存在</h3>
      <p>可能已被删除，或链接复制时丢了字符。</p>
      <RouterLink :to="backTarget" class="btn btn-primary" style="text-decoration: none">
        回到错题本
      </RouterLink>
    </div>

    <div v-else-if="error" class="banner banner-danger">
      <div class="banner-body">
        <strong>{{ error.message }}</strong>
        <span class="banner-code">{{ error.code }}</span>
      </div>
      <button class="btn btn-ghost btn-sm" type="button" @click="load(route.params.id)">重试</button>
    </div>

    <template v-else-if="result">
      <h1 class="page-title">诊断详情</h1>
      <p class="page-desc">这是一次历史诊断，内容按当时的结果原样展示。</p>

      <DiagnosisReport :result="result" />

      <div class="actions" style="margin-top: 20px">
        <RouterLink :to="backTarget" class="btn btn-ghost" style="text-decoration: none">
          返回列表
        </RouterLink>
        <button class="btn btn-ghost" type="button" :disabled="removing" @click="remove">
          {{ removing ? '删除中…' : '删除这条记录' }}
        </button>
      </div>
    </template>
  </section>
</template>
