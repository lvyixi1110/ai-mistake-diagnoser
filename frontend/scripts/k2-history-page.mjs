/**
 * K2 复验脚本：历史页页码越界时一次退到最后一页并同步 URL（清单 §五 K2 / 第 22 条）。
 *
 * 跑法（需要一个**空库 + 假数据模式**的后端，且 `frontend/dist` 是最新构建）：
 *
 *   cd backend && DATABASE_URL=sqlite:///./data/k2.db uvicorn app.main:app --port 8010
 *   cd frontend && npm run build && npm run test:ui:k2
 *
 * 环境变量：
 *   UI_BASE   后端地址，默认 http://127.0.0.1:8010
 *   CHROME_PATH  浏览器可执行文件（不设则按常见路径找 Chrome/Edge）
 *
 * 前置条件不满足会**直接退出**（不满库、不是假数据模式），不会把 11 条真实诊断打出去。
 * 跑完库里会多 11 条记录——请用一次性库（如上 `data/k2.db`），别指向 `data/app.db`。
 */
import { CDP } from './lib/cdp.mjs'

const BASE = (process.env.UI_BASE || 'http://127.0.0.1:8010').replace(/\/$/, '')

/** 请求计数：排除脚本自己造的 `page_size=10&_` 探针请求 */
const HIST_REQS =
  "performance.getEntriesByType('resource').filter(e=>e.name.includes('/api/history')&&!e.name.includes('page_size=10&_')).length"
const ITEMS = "document.querySelectorAll('.record-list .record').length"
const EMPTY_TEXT = "(document.querySelector('.state h3')||{}).textContent||''"
const PAGER = "(document.querySelector('.pager .mono')||{}).textContent||''"

const results = []
function rec(no, name, ok, detail = '') {
  results.push({ no, name, ok, detail })
  const line = `${ok ? 'PASS' : 'FAIL'} ${String(no).padStart(2)} ${name}`
  console.log(detail ? `${line} | ${detail}` : line)
}

async function preflight() {
  let health
  try {
    health = await (await fetch(`${BASE}/api/health`)).json()
  } catch (e) {
    throw new Error(`连不上 ${BASE}/api/health：${e.message}（后端起了吗？）`)
  }
  if (health.status !== 'ok') throw new Error(`/api/health 返回 ${JSON.stringify(health)}`)

  // 先判模式，再决定要不要发探针：契约 §4.1 写明 health 的 fake_mode 是「此刻会不会返回演示数据」
  // 的权威来源（与 /api/diagnose 的说法不一致时以它为准）。顺序反了的话，误把 UI_BASE 指向配了真
  // key 的实例，这一发探针就是一次真模型调用，而且会在真库里留一条「探针」记录。
  if (health.fake_mode !== true) {
    throw new Error(
      `后端不是假数据模式（/api/health 的 fake_mode 不为 true，pipeline_ready=${health.pipeline_ready}），` +
        '已拒绝发探针、未写入任何记录。\n' +
        '本脚本会灌 11 条诊断，真链路下等于 11 次模型调用——请清空 LLM_API_KEY 后再跑。',
    )
  }

  const hist = await (await fetch(`${BASE}/api/history?page=1&page_size=10`)).json()
  if ((hist.total || 0) !== 0) {
    throw new Error(
      `库里已有 ${hist.total} 条记录，K2 复验要求空库（第 1–4 条断言基于空库）。\n` +
        '换一个一次性库：DATABASE_URL=sqlite:///./data/k2.db uvicorn app.main:app --port 8010',
    )
  }

  // 探针：二次确认 /api/diagnose 的实际返回值也标了 fake_mode（契约要求两处一致）
  const probe = await (
    await fetch(`${BASE}/api/diagnose`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        request_id: 'k2-probe-0001',
        question: { text: '探针：1+1 等于几' },
        student_answer: { text: '3' },
      }),
    })
  ).json()
  const fake = probe && probe.meta && probe.meta.fake_mode
  if (!fake) {
    // health 说假数据、diagnose 说真数据：契约要求以 health 为准排查配置，但这条就别留在库里
    if (probe.diagnosis_id) {
      await fetch(`${BASE}/api/history/${probe.diagnosis_id}`, { method: 'DELETE' }).catch(() => {})
    }
    throw new Error(
      'health 说 fake_mode=true，但 /api/diagnose 返回的不是演示数据（两处不一致，见契约 §4.1）。' +
        '已尝试删掉探针记录，请先排查配置再跑。',
    )
  }
  // 探针记录留在库里，下面从「灌入 11 条」起 total 会是 12，故先删掉它
  if (probe.diagnosis_id) {
    await fetch(`${BASE}/api/history/${probe.diagnosis_id}`, { method: 'DELETE' })
  }
}

async function waitReady(c) {
  const ok = await c.waitFor("document.querySelector('h1') && !document.querySelector('.spinner')", {
    timeoutMs: 15_000,
  })
  await new Promise((r) => setTimeout(r, 500))
  return ok
}

async function main() {
  await preflight()

  const c = await CDP.open(`${BASE}/history?page=3`)
  try {
    // ---------- A. 空库：?page=3 应回落到 ?page=1 ----------
    await waitReady(c)
    let q = await c.js('location.search')
    rec(1, '空库 ?page=3 → URL 回落到 ?page=1', q === '?page=1', q)

    const empty = await c.js(EMPTY_TEXT)
    rec(2, '空库空态照常显示', empty.includes('还没有错题记录'), empty)

    let reqs = await c.js(HIST_REQS)
    rec(3, '空库只发 2 次 history 请求（不是逐页回退）', reqs === 2, `requests=${reqs}`)

    let pager = await c.js(PAGER)
    rec(4, '空库不显示分页器（totalPages=1）', pager === '', JSON.stringify(pager))

    // ---------- 造数据：11 条 → 2 页 ----------
    const made = await c.js(
      `(async () => {
        for (let i = 1; i <= 11; i++) {
          await fetch('/api/diagnose', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
              request_id: 'k2run-' + String(i).padStart(4, '0'),
              question: {text: '第' + i + '题：求 f(x)=x^2 在 [0,1] 上的最小值'},
              student_answer: {text: '最小值是 1'},
            }),
          })
        }
        const r = await fetch('/api/history?page=1&page_size=10')
        return (await r.json()).total
      })()`,
      { awaitPromise: true },
    )
    // request_id 必须 ≥ 8 字符：曾经的夹具用 k2-1…k2-11 全被 400 拒，见 manual-test-20261214.md §三.3
    rec(5, '灌入 11 条记录（total 应为 11）', made === 11, `total=${made}`)

    // ---------- B. 非空：?page=5 应退到最后一页（第 2 页） ----------
    await c.goto(`${BASE}/history?page=5`, 1600)
    await waitReady(c)
    q = await c.js('location.search')
    rec(6, '非空 ?page=5 → URL 退到 ?page=2', q === '?page=2', q)

    let n = await c.js(ITEMS)
    rec(7, '第 2 页显示剩余 1 条（不是空列表）', n === 1, `items=${n}`)

    reqs = await c.js(HIST_REQS)
    rec(8, '?page=5 只发 2 次请求（不是 5 次以上）', reqs === 2, `requests=${reqs}`)

    pager = await c.js(PAGER)
    rec(9, '分页器显示「第 2 / 2 页」', pager.includes('2 / 2'), pager)

    // ---------- C. 极端越界：?page=99 也只发 2 次 ----------
    await c.goto(`${BASE}/history?page=99`, 1600)
    await waitReady(c)
    q = await c.js('location.search')
    reqs = await c.js(HIST_REQS)
    rec(10, '?page=99 → 同样退到 ?page=2', q === '?page=2', q)
    rec(11, '?page=99 只发 2 次请求（原实现会发 98 次）', reqs === 2, `requests=${reqs}`)

    // ---------- D. 合法页码不受影响 ----------
    await c.goto(`${BASE}/history?page=2`, 1200)
    await waitReady(c)
    q = await c.js('location.search')
    reqs = await c.js(HIST_REQS)
    n = await c.js(ITEMS)
    rec(12, '合法 ?page=2 保持不动', q === '?page=2', q)
    rec(13, '合法 ?page=2 只发 1 次请求（没被多拉一次）', reqs === 1, `requests=${reqs}`)
    rec(14, '合法 ?page=2 仍是 1 条', n === 1, `items=${n}`)

    // ---------- E. 不带 page 参数 ----------
    await c.goto(`${BASE}/history`, 1200)
    await waitReady(c)
    q = await c.js('location.search')
    n = await c.js(ITEMS)
    rec(15, '无 page 参数不写 URL', q === '', JSON.stringify(q))
    rec(16, '第 1 页 10 条', n === 10, `items=${n}`)

    // ---------- F. 点「下一页」 ----------
    await c.js("document.querySelectorAll('.pager button')[1].click()")
    await new Promise((r) => setTimeout(r, 1200))
    q = await c.js('location.search')
    n = await c.js(ITEMS)
    rec(17, '点下一页 → ?page=2', q === '?page=2', q)
    rec(18, '点下一页后显示 1 条', n === 1, `items=${n}`)
  } finally {
    await c.close()
  }

  const ok = results.filter((r) => r.ok).length
  console.log(`\n汇总：${ok}/${results.length} 通过`)
  for (const r of results) {
    if (!r.ok) console.log(`  ❌ ${r.no} ${r.name} | ${r.detail}`)
  }
  if (ok !== results.length) process.exitCode = 1
}

main().catch((e) => {
  console.error(`\n中断：${e.message}`)
  process.exitCode = 1
})
