/**
 * 接口层：字段口径见 docs/api-contract.md。
 * 所有错误统一抛 ApiError，页面只需关心 code 与 message。
 */

/**
 * 诊断接口的客户端超时。
 *
 * 一次诊断最多两次串行调用（verdict + steps），服务端每次 30s 超时且**不在内部重试**
 * （见 ai/errors.py 的 LLMTimeoutError），所以最坏 ≈ 61s。
 * 留 4s 余量给网络与服务端组装，65s 掐断——比服务端先放弃就等于替它做了个假超时：
 * 用户看到「诊断超时」，后端其实还在跑，那次 token 也白烧了。
 */
const DEFAULT_TIMEOUT = 65000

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
      // 网关/代理层的 5xx 没有契约错误体（只有 text/plain 或 HTML），说明请求根本没到
      // 诊断服务：按「连不上」提示，而不是把 HTTP_502 甩给用户（#81，dev 代理与反代都命中）。
      // 只兜这三种网关码，且必须「解析不出 JSON」——后端真实的 500 / 503 一定带
      // {"error":{...}}（契约 §2），那时应当显示它自己的 code，不能被这条吃掉。
      if (!data && (res.status === 502 || res.status === 503 || res.status === 504)) {
        throw new ApiError(
          'NETWORK_ERROR',
          '无法连接诊断服务，请确认后端已启动。',
          true,
          res.status,
        )
      }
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
