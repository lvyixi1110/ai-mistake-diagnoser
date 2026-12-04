/**
 * 接口层：字段口径见 docs/api-contract.md。
 * 所有错误统一抛 ApiError，页面只需关心 code 与 message。
 */

const DEFAULT_TIMEOUT = 35000

export class ApiError extends Error {
  constructor(code, message, retryable = false, status = 0) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.retryable = retryable
    this.status = status
  }
}

async function request(path, { method = 'GET', body, timeout = DEFAULT_TIMEOUT } = {}) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeout)
  try {
    const res = await fetch(path, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
    })

    if (res.status === 204) return null

    const data = await res.json().catch(() => null)
    if (!res.ok) {
      const err = data && data.error ? data.error : {}
      throw new ApiError(
        err.code || `HTTP_${res.status}`,
        err.message || '请求失败，请稍后重试。',
        err.retryable !== undefined ? err.retryable : res.status >= 500,
        res.status,
      )
    }
    return data
  } catch (e) {
    if (e.name === 'AbortError') {
      throw new ApiError('LLM_TIMEOUT', '诊断耗时过长，已超时。请稍后重试。', true, 504)
    }
    if (e instanceof ApiError) throw e
    throw new ApiError('NETWORK_ERROR', '无法连接诊断服务，请确认后端已启动。', true, 0)
  } finally {
    clearTimeout(timer)
  }
}

export function createRequestId() {
  if (typeof crypto !== 'undefined' && crypto.randomUUID) return crypto.randomUUID()
  return `req-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`
}

export function diagnose(payload) {
  return request('/api/diagnose', { method: 'POST', body: payload })
}

export function listHistory(page = 1, pageSize = 20) {
  return request(`/api/history?page=${page}&page_size=${pageSize}`)
}

export function getHistory(diagnosisId) {
  return request(`/api/history/${encodeURIComponent(diagnosisId)}`)
}

export function deleteHistory(diagnosisId) {
  return request(`/api/history/${encodeURIComponent(diagnosisId)}`, { method: 'DELETE' })
}

export function getSummary() {
  return request('/api/report/summary')
}
