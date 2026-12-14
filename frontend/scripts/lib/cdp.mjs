/**
 * 最小 Chrome DevTools Protocol 驱动（UI 回归用，零依赖）。
 *
 * 只做四件事：起一个无头 Chrome、拿页面 target 的 WebSocket、`Runtime.evaluate`、导航。
 * 需要 Node ≥ 22（内置全局 WebSocket）；Node 18/20 会明确报错而不是静默失败。
 *
 * 为什么不用 Playwright：本仓库的 CI 只跑 `npm ci && npm run build`，装浏览器会在
 * 演示前把构建时间翻几倍；UI 回归是手工清单的补充，按需在本地跑即可（见 #83）。
 */
import { spawn } from 'node:child_process'
import { existsSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'

const CANDIDATES = [
  process.env.CHROME_PATH,
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
  `${process.env.LOCALAPPDATA || ''}/Google/Chrome/Application/chrome.exe`,
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  '/usr/bin/google-chrome',
  '/usr/bin/chromium',
  '/usr/bin/chromium-browser',
]

function findChrome() {
  for (const p of CANDIDATES) {
    if (p && existsSync(p)) return p
  }
  throw new Error(
    '找不到 Chrome/Edge。设置 CHROME_PATH 指向可执行文件，例如\n' +
      '  CHROME_PATH="C:/Program Files/Google/Chrome/Application/chrome.exe"',
  )
}

export class CDP {
  constructor(proc, profile, ws) {
    this.proc = proc
    this.profile = profile
    this.ws = ws
    this._id = 0
    this._pending = new Map()
    ws.addEventListener('message', (ev) => {
      const msg = JSON.parse(typeof ev.data === 'string' ? ev.data : ev.data.toString())
      if (msg.id && this._pending.has(msg.id)) {
        const { resolve, reject } = this._pending.get(msg.id)
        this._pending.delete(msg.id)
        if (msg.error) reject(new Error(`${msg.error.message} (${msg.error.code})`))
        else resolve(msg.result)
      }
    })
  }

  /** @param {string} url 起始页 */
  static async open(url, { width = 1280, height = 900, port = 0 } = {}) {
    if (typeof WebSocket === 'undefined') {
      throw new Error(`本脚本需要 Node ≥ 22（内置全局 WebSocket），当前 ${process.version}`)
    }
    const chrome = findChrome()
    const profile = mkdtempSync(join(tmpdir(), 'cdp-prof-'))
    const dbgPort = port || 9300 + Math.floor(Math.random() * 600)
    const args = [
      `--remote-debugging-port=${dbgPort}`,
      `--user-data-dir=${profile}`,
      '--headless=new',
      '--no-first-run',
      '--no-default-browser-check',
      '--disable-gpu',
      '--disable-extensions',
      '--hide-scrollbars',
      `--window-size=${width},${height}`,
      url,
    ]
    const proc = spawn(chrome, args, { stdio: 'ignore' })
    let target = null
    for (let i = 0; i < 100 && !target; i++) {
      await sleep(150)
      try {
        const res = await fetch(`http://127.0.0.1:${dbgPort}/json/list`)
        const list = await res.json()
        target = list.find((t) => t.type === 'page' && t.webSocketDebuggerUrl) || null
      } catch {
        /* Chrome 还没起来 */
      }
    }
    if (!target) {
      proc.kill()
      try {
        rmSync(profile, { recursive: true, force: true })
      } catch {
        /* 清不掉就算了，报错信息比临时目录重要 */
      }
      throw new Error('CDP 连接失败：Chrome 没在 5 秒内暴露 /json/list')
    }
    const ws = new WebSocket(target.webSocketDebuggerUrl)
    await new Promise((resolve, reject) => {
      ws.addEventListener('open', resolve, { once: true })
      ws.addEventListener('error', () => reject(new Error('WebSocket 连接失败')), { once: true })
    })
    const cdp = new CDP(proc, profile, ws)
    await cdp.call('Page.enable')
    await cdp.call('Runtime.enable')
    return cdp
  }

  call(method, params = {}) {
    const id = ++this._id
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        if (this._pending.delete(id)) reject(new Error(`${method} 超时（40s）`))
      }, 40_000)
      this._pending.set(id, {
        resolve: (v) => {
          clearTimeout(timer)
          resolve(v)
        },
        reject: (e) => {
          clearTimeout(timer)
          reject(e)
        },
      })
      this.ws.send(JSON.stringify({ id, method, params }))
    })
  }

  /** 在页面里求值；awaitPromise=true 时等 Promise 落地 */
  async js(expression, { awaitPromise = false } = {}) {
    const r = await this.call('Runtime.evaluate', {
      expression,
      returnByValue: true,
      awaitPromise,
      userGesture: true,
    })
    if (r.exceptionDetails) {
      const d = r.exceptionDetails
      throw new Error(`页面脚本异常: ${d.text} ${(d.exception && d.exception.description) || ''}`.trim())
    }
    return r.result.value
  }

  async goto(url, waitMs = 1200) {
    await this.call('Page.navigate', { url })
    await sleep(waitMs)
  }

  async waitFor(expression, { timeoutMs = 12_000, intervalMs = 150 } = {}) {
    const end = Date.now() + timeoutMs
    while (Date.now() < end) {
      try {
        if (await this.js(expression)) return true
      } catch {
        /* 页面还在导航 */
      }
      await sleep(intervalMs)
    }
    return false
  }

  async close() {
    try {
      this.ws.close()
    } catch {
      /* ignore */
    }
    try {
      this.proc.kill()
    } catch {
      /* ignore */
    }
    await sleep(200)
    // Windows 上 Chrome 退出后可能还短暂占着 profile 目录（EBUSY/EPERM）。
    // 清理失败不该把一次全通过的回归变成失败——重试几次，最后只打警告。
    for (let i = 0; i < 3; i++) {
      try {
        rmSync(this.profile, { recursive: true, force: true })
        return
      } catch (e) {
        if (i === 2) {
          console.warn(`警告：临时 profile 没删掉（${e.code || e.message}），不影响结果，可手动删：${this.profile}`)
          return
        }
        await sleep(300)
      }
    }
  }
}
