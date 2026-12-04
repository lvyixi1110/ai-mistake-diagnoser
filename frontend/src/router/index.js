import { createRouter, createWebHistory } from 'vue-router'
import InputView from '../views/InputView.vue'
import ReportView from '../views/ReportView.vue'
import HistoryView from '../views/HistoryView.vue'
import HistoryDetailView from '../views/HistoryDetailView.vue'

const routes = [
  { path: '/', name: 'input', component: InputView, meta: { title: '录入错题' } },
  { path: '/report', name: 'report', component: ReportView, meta: { title: '诊断报告' } },
  { path: '/history', name: 'history', component: HistoryView, meta: { title: '错题本' } },
  {
    path: '/history/:id',
    name: 'history-detail',
    component: HistoryDetailView,
    meta: { title: '诊断详情' },
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.afterEach((to) => {
  document.title = to.meta.title ? `${to.meta.title} · AI 错题诊断器` : 'AI 错题 · 解题诊断器'
})

export default router
