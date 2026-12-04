import { reactive } from 'vue'

const RESULT_KEY = 'aimd:result'
const INPUT_KEY = 'aimd:input'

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

  setResult(result) {
    this.result = result
    write(RESULT_KEY, result)
  },

  setInput(input) {
    this.lastInput = input
    write(INPUT_KEY, input)
  },

  clearResult() {
    this.result = null
    write(RESULT_KEY, null)
  },
})
