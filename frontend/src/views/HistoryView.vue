<script setup>
/**
 * 错题本：按时间倒序的错题列表 + 简版个人报告（错因分布 / Top 知识点）。
 *
 * 数据全部来自已有接口：GET /api/history、GET /api/report/summary。
 * 契约 §4 把这两个接口标为「待细化」，字段以实际返回为准（client.js 已封装）。
 */
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { ApiError, deleteHistory, getSummary, listHistory } from '../api/client'
import { errorTypeLabel } from '../constants/diagnosis'
import { formatTime } from '../utils/format'

const PAGE_SIZE = 10

const items = ref([])
const total = ref(0)
const page = ref(1)
const summary = ref(null)
const loading = ref(true)
const removing = ref('')
const error = ref(null)

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / PAGE_SIZE)))
const errorDistribution = computed(() => {
  const dist = (summary.value && summary.value.error_type_distribution) || {}
  return Object.entries(dist).map(([code, count]) => ({
    code,
    label: errorTypeLabel(code),
    count,
  }))
})
const topPoints = computed(() => (summary.value && summary.value.top_knowledge_points) || [])

async function load() {
  loading.value = true
  error.value = null
  try {
    const [list, stats] = await Promise.all([
      listHistory(page.value, PAGE_SIZE),
      getSummary(),
    ])
    items.value = list.items || []
    total.value = list.total || 0
    summary.value = stats
  } catch (e) {
    error.value =
      e instanceof ApiError ? e : new ApiError('UNKNOWN', '加载失败，请稍后重试。', true)
  } finally {
    loading.value = false
  }
}

async function go(nextPage) {
  if (nextPage < 1 || nextPage > totalPages.value || loading.value) return
  page.value = nextPage
  await load()
}

async function remove(item) {
  const ok = window.confirm(
    `删除这道错题？\n\n${item.question_preview || ''}\n\n删除后不再出现在列表中。`,
  )
  if (!ok) return

  removing.value = item.diagnosis_id
  try {
    await deleteHistory(item.diagnosis_id)
    // 删掉当前页最后一条时往前翻一页，避免停在空页
    if (items.value.length === 1 && page.value > 1) page.value -= 1
    await load()
  } catch (e) {
    error.value =
      e instanceof ApiError ? e : new ApiError('UNKNOWN', '删除失败，请稍后重试。', true)
  } finally {
    removing.value = ''
  }
}

onMounted(load)
</script>

<template>
  <section>
    <h1 class="page-title">错题本</h1>
    <p class="page-desc">
      按时间倒序归档。看到某道题反复出现同一个错因，那大概就是真正要补的洞。
    </p>

    <div v-if="error" class="banner banner-danger">
      <div class="banner-body">
        <strong>{{ error.message }}</strong>
        <span class="banner-code">{{ error.code }}</span>
      </div>
      <button class="btn btn-ghost btn-sm" type="button" @click="load">重试</button>
    </div>

    <!-- 简版个人报告 -->
    <div v-if="summary" class="card">
      <div class="card-head">
        <h2>简版报告</h2>
        <span class="hint">基于全部未删除记录</span>
      </div>

      <div class="stat-grid">
        <div class="stat">
          <div class="stat-value">{{ summary.total }}</div>
          <div class="stat-label">累计错题</div>
        </div>
        <div class="stat stat-wide">
          <div class="stat-label">错因分布</div>
          <div v-if="errorDistribution.length" class="chip-row">
            <span v-for="d in errorDistribution" :key="d.code" class="tag tag-danger">
              {{ d.label }} · {{ d.count }}
            </span>
          </div>
          <p v-else class="stat-empty">暂无数据</p>
        </div>
        <div class="stat stat-wide">
          <div class="stat-label">高频知识点</div>
          <div v-if="topPoints.length" class="chip-row">
            <span v-for="p in topPoints" :key="p.name" class="tag">
              {{ p.name }} · {{ p.count }}
            </span>
          </div>
          <p v-else class="stat-empty">暂无数据</p>
        </div>
      </div>
    </div>

    <!-- 列表 -->
    <div class="card">
      <div class="card-head">
        <h2>全部记录</h2>
        <span class="hint">共 {{ total }} 条</span>
      </div>

      <div v-if="loading" class="empty">
        <span class="spinner"></span>
        <span style="margin-left: 8px">加载中…</span>
      </div>

      <ul v-else-if="items.length" class="record-list">
        <li v-for="item in items" :key="item.diagnosis_id" class="record">
          <div class="record-body">
            <p class="record-question">{{ item.question_preview || '（无题面）' }}</p>
            <div class="record-meta">
              <span class="tag" :class="item.is_correct ? 'tag-success' : 'tag-danger'">
                {{ item.error_type ? errorTypeLabel(item.error_type) : item.is_correct ? '解法正确' : '未归类' }}
              </span>
              <span class="mono">{{ formatTime(item.created_at) }}</span>
              <span v-if="item.summary" class="record-summary">{{ item.summary }}</span>
            </div>
          </div>
          <div class="record-actions">
            <RouterLink
              :to="`/history/${item.diagnosis_id}`"
              class="btn btn-ghost btn-sm"
              style="text-decoration: none"
            >
              查看
            </RouterLink>
            <button
              class="btn btn-ghost btn-sm"
              type="button"
              :disabled="removing === item.diagnosis_id"
              @click="remove(item)"
            >
              {{ removing === item.diagnosis_id ? '删除中…' : '删除' }}
            </button>
          </div>
        </li>
      </ul>

      <div v-else class="state" style="padding: 8px 0">
        <h3>还没有错题记录</h3>
        <p>诊断过的题会自动归档到这里，方便复盘同一个错因。</p>
        <RouterLink to="/" class="btn btn-primary" style="text-decoration: none">
          去录入错题
        </RouterLink>
      </div>

      <div v-if="!loading && total > 0" class="pager">
        <button class="btn btn-ghost btn-sm" type="button" :disabled="page <= 1" @click="go(page - 1)">
          上一页
        </button>
        <span class="mono">第 {{ page }} / {{ totalPages }} 页</span>
        <button
          class="btn btn-ghost btn-sm"
          type="button"
          :disabled="page >= totalPages"
          @click="go(page + 1)"
        >
          下一页
        </button>
      </div>
    </div>
  </section>
</template>
