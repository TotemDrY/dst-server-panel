import router from './router'

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

function detailToString(detail) {
  if (!detail) return ''
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail.map(d => `${(d.loc || []).join('.')}: ${d.msg}`).join('；')
  }
  return JSON.stringify(detail)
}

export async function api(path, { method = 'GET', body, formData, timeout } = {}) {
  const opts = { method, headers: {}, credentials: 'same-origin' }
  const controller = timeout ? new AbortController() : null
  const timeoutId = timeout ? setTimeout(() => controller.abort(), timeout) : null
  if (controller) opts.signal = controller.signal
  if (body !== undefined) {
    opts.headers['Content-Type'] = 'application/json'
    opts.body = JSON.stringify(body)
  } else if (formData !== undefined) {
    opts.body = formData
  }
  let resp
  try {
    resp = await fetch('/api' + path, opts)
  } catch (error) {
    if (error.name === 'AbortError') {
      throw new ApiError('连接面板服务超时，请检查服务状态后重试', 0)
    }
    throw new ApiError('网络错误，无法连接面板服务', 0)
  } finally {
    clearTimeout(timeoutId)
  }
  if (resp.status === 401 && path !== '/auth/me' && router.currentRoute.value.path !== '/login') {
    const { useAuthStore } = await import('./store')
    useAuthStore().user = null
    router.push('/login')
    throw new ApiError('登录已过期', 401)
  }
  let data = {}
  try { data = await resp.json() } catch { /* 空响应 */ }
  if (!resp.ok) {
    throw new ApiError(detailToString(data.detail) || `请求失败 (${resp.status})`, resp.status)
  }
  return data
}

export function downloadUrl(path) {
  return '/api' + path
}
