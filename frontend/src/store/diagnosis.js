import { reactive } from 'vue'
import { createRequestId } from '../api/client'

const RESULT_KEY = 'aimd:result'
const INPUT_KEY = 'aimd:input'
const PENDING_KEY = 'aimd:pending'

function read(key) {
  try {
    const raw = sessionStorage.getItem(key)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

function write(key, value) {
  try {
    if (value === null || value === undefined) sessionStorage.removeItem(key)
    else sessionStorage.setItem(key, JSON.stringify(value))
  } catch {
    /* 隐私模式下 sessionStorage 不可用，降级为纯内存 */
  }
}

/**
 * 诊断结果跨页面传递。
 * 刷新报告页时从 sessionStorage 恢复，避免白屏。
 */
export const diagnosisStore = reactive({
  result: read(RESULT_KEY),
  lastInput: read(INPUT_KEY),
  pending: read(PENDING_KEY),

  setResult(result) {
    this.result = result
    write(RESULT_KEY, result)
  },

  setInput(input) {
    this.lastInput = input
    write(INPUT_KEY, input)
  },

  /**
   * 同一份输入在「失败后重试」时复用同一个 request_id。
   *
   * 契约 §1 的幂等就是为这个场景写的：同一 request_id 在 10 分钟内返回既有结果。
   * 而超时的真实原因是「服务端还在跑，客户端先放弃了」——每次都换新 id，
   * 等于让一次超时变成两次真实模型调用：双倍计费，还可能落两条重复错题。
   *
   * 输入变了就换新 id（用户改的是题，不是重试）；成功出结果后清空，
   * 这样「再诊断一道」即使是同样的文本，也会是一次全新的诊断。
   */
  requestIdFor(key) {
    if (this.pending && this.pending.key === key && this.pending.requestId) {
      return this.pending.requestId
    }
    const requestId = createRequestId()
    this.pending = { key, requestId }
    write(PENDING_KEY, this.pending)
    return requestId
  },

  clearPending() {
    this.pending = null
    write(PENDING_KEY, null)
  },

  clearResult() {
    this.result = null
    write(RESULT_KEY, null)
  },
})
